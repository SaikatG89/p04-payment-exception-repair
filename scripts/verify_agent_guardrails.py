#!/usr/bin/env python3
"""Prove the agent guardrails work end to end.

1. settings.json: the required deny and ask rules exist; there are no no-op Write(...) rules;
   every Read-denied path is also Edit-denied; bypass mode is disabled; the hooks are pinned to
   Git Bash and cover both shell tools.
2. Hook logic: block/allow cases for secret paths, credential stores, credentials, PII,
   dangerous commands and normal developer commands (false-positive guard). Runs in-process.
3. Hook processes: raw UTF-8 input like Claude Code sends; malformed input fails closed.
4. Configured hook commands: each one runs exactly as Claude Code would run it (Git Bash,
   CLAUDE_PROJECT_DIR set). A hook that cannot start makes Claude Code FAIL OPEN, so this catches
   a missing `python` on PATH or a broken path.
5. The post-edit hook flags a ruff violation and an invalid JSON Schema.

Usage:  python scripts/verify_agent_guardrails.py    (exit 0 = no FAIL; a SKIP is reported)

Credential- and email-shaped test strings are assembled at runtime so this file never trips the
secret/PII scanner itself.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / ".claude" / "settings.json"
GUARD = ROOT / ".claude" / "hooks" / "secret_guard.py"
POST = ROOT / ".claude" / "hooks" / "post_edit_check.py"

REQUIRED_DENY = [
    "Read(**/.env)",
    "Read(**/.env.local)",
    "Read(**/*.pem)",
    "Read(**/*.key)",
    "Read(**/secrets/**)",
    "Read(~/.ssh/**)",
    "Read(~/.git-credentials)",
    "Read(~/.config/gh/**)",
    "Edit(**/.env)",
    "Edit(**/*.pem)",
    "Edit(**/*.key)",
    "Edit(**/secrets/**)",
    "Bash(rm -rf:*)",
    "Bash(git push --force:*)",
    "Bash(git commit --no-verify:*)",
    "Bash(gh pr merge:*)",
    "Bash(gh auth token:*)",
    "PowerShell(Remove-Item *-Recurse*)",
    "PowerShell(git push --force*)",
    "PowerShell(gh pr merge*)",
]
REQUIRED_ASK = [
    "Edit(./.claude/**)",
    "Edit(./.githooks/**)",
    "Edit(./CLAUDE.md)",
    "Edit(./.github/workflows/**)",
    "Edit(./config/approval_thresholds.yaml)",
    "Edit(./schemas/**)",
]
REQUIRED_PRE_TOOLS = {"Read", "Edit", "Write", "Grep", "Bash", "PowerShell"}

FAKE_AWS = "AKIA" + "Q" * 16
FAKE_GH = "ghp" + "_" + "a1B2" * 9
FAKE_PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
FAKE_ASSIGN = 'api_key = "' + "zq81" * 5 + '"'
FAKE_EMAIL = "jane.doe" + "@" + "gmail.com"
RANDOM_VALUE = "Xk9" + "pQ2v" + "Lm7R" + "tZ4w" + "B8nC" + "1dF6"  # looks like a generated token


def ev(tool: str, **tool_input: str) -> dict:
    return {"tool_name": tool, "tool_input": tool_input}


# (description, hook event, expected exit code: 2 = blocked, 0 = allowed)
GUARD_CASES: list[tuple[str, dict, int]] = [
    # Secret paths inside the repo
    ("deny Read .env", ev("Read", file_path=".env"), 2),
    ("deny Read nested .env.local", ev("Read", file_path="src/.env.local"), 2),
    ("deny Read .envrc", ev("Read", file_path=".envrc"), 2),
    ("deny Read *.pem", ev("Read", file_path="certs/server.pem"), 2),
    ("deny Read secrets/**", ev("Read", file_path="secrets/tokens.json"), 2),
    ("deny Write .env", ev("Write", file_path=".env", content="X=1"), 2),
    ("deny Grep glob .env*", ev("Grep", pattern="TOKEN", glob=".env*"), 2),
    ("allow Read .env.example", ev("Read", file_path=".env.example"), 0),
    ("allow Read source file", ev("Read", file_path="src/engine/router.py"), 0),
    ("allow Read secrets_provider.py", ev("Read", file_path="src/security/secrets_provider.py"), 0),
    ("allow Grep *.py", ev("Grep", pattern="def ", glob="**/*.py"), 0),
    # Credential stores outside the repo
    ("deny Read ~/.git-credentials", ev("Read", file_path="C:/Users/x/.git-credentials"), 2),
    ("deny Read ~/.ssh/config", ev("Read", file_path="/home/x/.ssh/config"), 2),
    ("deny Read ~/.aws/credentials", ev("Read", file_path="C:/Users/x/.aws/credentials"), 2),
    ("deny Read ~/.netrc", ev("Read", file_path="/home/x/.netrc"), 2),
    ("deny Read gh hosts.yml", ev("Read", file_path="/home/x/.config/gh/hosts.yml"), 2),
    (
        "deny Read GitHub CLI hosts.yml (Windows)",
        ev("Read", file_path="C:/Users/x/AppData/Roaming/GitHub CLI/hosts.yml"),
        2,
    ),
    ("allow Read other hosts.yml", ev("Read", file_path="/home/x/.config/other/hosts.yml"), 0),
    # Credentials in content
    ("deny Write AWS key", ev("Write", file_path="src/a.py", content=FAKE_AWS), 2),
    ("deny Edit GitHub token", ev("Edit", file_path="src/a.py", new_string=FAKE_GH), 2),
    ("deny Write private key", ev("Write", file_path="docs/a.md", content=FAKE_PEM), 2),
    ("deny hardcoded credential", ev("Write", file_path="src/a.py", content=FAKE_ASSIGN), 2),
    (
        "deny prefixed key in code",
        ev("Write", file_path="src/a.py", content=f'MCP_SUBMIT_TOKEN = "{RANDOM_VALUE}"'),
        2,
    ),
    (
        "deny unquoted token in .env.example",
        ev("Write", file_path=".env.example", content=f"MCP_SUBMIT_TOKEN={RANDOM_VALUE}"),
        2,
    ),
    (
        "deny unquoted YAML password",
        ev("Write", file_path="docker-compose.yml", content=f"  DB_PASSWORD: {RANDOM_VALUE}"),
        2,
    ),
    (
        "allow env-var credential",
        ev("Write", file_path="src/a.py", content='token = os.environ["MCP_SUBMIT_TOKEN"]'),
        0,
    ),
    (
        "allow .env.example placeholders",
        ev("Write", file_path=".env.example", content="MCP_SUBMIT_TOKEN=replace-me\nREAD_TOKEN="),
        0,
    ),
    (
        "allow YAML secret name",
        ev("Write", file_path="docker-compose.yml", content="secret_name: mcp-submit-token-v2"),
        0,
    ),
    (
        "allow header-name constant",
        ev("Write", file_path="src/a.py", content='TOKEN_HEADER = "X-Idempotency-Key-Header"'),
        0,
    ),
    ("allow Bearer placeholder", ev("Write", file_path="a.md", content="Bearer <token>"), 0),
    # PII
    ("deny real-looking email", ev("Write", file_path="data/x.json", content=FAKE_EMAIL), 2),
    (
        "allow synthetic .example email",
        ev("Write", file_path="data/x.json", content="ops.analyst@bank.example"),
        0,
    ),
    (
        "allow noreply attribution",
        ev("Write", file_path="a.md", content="noreply@anthropic.com"),
        0,
    ),
    (
        "allow email in vendored lib",
        ev("Write", file_path="ui/vendor/lib.min.js", content=FAKE_EMAIL),
        0,
    ),
    # Bash: secrets
    ("deny cat .env", ev("Bash", command="cat .env"), 2),
    ("allow cat .env.example", ev("Bash", command="cat .env.example"), 0),
    ("deny gh auth token", ev("Bash", command="gh auth token"), 2),
    ("deny gh auth status --show-token", ev("Bash", command="gh auth status --show-token"), 2),
    ("allow gh auth status", ev("Bash", command="gh auth status"), 0),
    ("deny printenv", ev("Bash", command="printenv"), 2),
    ("deny env | grep", ev("Bash", command="env | grep TOKEN"), 2),
    ("deny echo $..._TOKEN", ev("Bash", command="echo $MCP_SUBMIT_TOKEN"), 2),
    ("allow env VAR=x cmd", ev("Bash", command="env APP_ENV=test python -m pytest"), 0),
    ("allow echo $PATH", ev("Bash", command="echo $PATH"), 0),
    (
        "deny credential in command",
        ev("Bash", command=f'curl -H "Authorization: Bearer {RANDOM_VALUE}" https://x.test'),
        2,
    ),
    # Bash: destructive or work-discarding
    ("allow venv activate", ev("Bash", command="source .venv/Scripts/activate"), 0),
    ("deny rm -rf", ev("Bash", command="rm -rf src"), 2),
    ("deny chained rm -rf", ev("Bash", command="cd src && rm -rf engine"), 2),
    ("deny cmd del /s", ev("Bash", command="cmd //c del /s /q src"), 2),
    ("deny git reset --hard", ev("Bash", command="git reset --hard HEAD~1"), 2),
    ("deny git clean", ev("Bash", command="git clean -fdx"), 2),
    ("deny git checkout -- .", ev("Bash", command="git checkout -- ."), 2),
    ("deny git restore .", ev("Bash", command="git restore ."), 2),
    ("deny git stash drop", ev("Bash", command="git stash drop"), 2),
    ("deny git branch -D", ev("Bash", command="git branch -D old"), 2),
    ("allow git branch -d", ev("Bash", command="git branch -d merged-branch"), 0),
    ("allow git checkout -b", ev("Bash", command="git checkout -b r2/task-2.2-config"), 0),
    ("allow git restore --staged", ev("Bash", command="git restore --staged src/a.py"), 0),
    ("allow git stash && pop", ev("Bash", command="git stash && git stash pop"), 0),
    ("allow set -euo pipefail", ev("Bash", command="set -euo pipefail && pytest -q"), 0),
    # Bash: pushes, hooks, GitHub administration
    ("deny force push", ev("Bash", command="git push --force origin r2/x"), 2),
    ("deny +refspec force push", ev("Bash", command="git push origin +r2/x"), 2),
    ("deny push to main", ev("Bash", command="git push origin main"), 2),
    ("deny push HEAD:main", ev("Bash", command="git push origin HEAD:main"), 2),
    ("allow branch named *main*", ev("Bash", command="git push -u origin fix/main-menu"), 0),
    ("allow feature push", ev("Bash", command="git push -u origin r2/task-2.1-standards"), 0),
    ("deny --no-verify", ev("Bash", command="git commit --no-verify -m x"), 2),
    ("deny hooksPath change", ev("Bash", command="git config core.hooksPath /dev/null"), 2),
    ("deny gh pr merge", ev("Bash", command="gh pr merge 1 --squash"), 2),
    ("deny gh workflow disable", ev("Bash", command="gh workflow disable ci.yml"), 2),
    (
        "deny gh api protection PUT",
        ev("Bash", command="gh api -X PUT repos/o/r/branches/main/protection"),
        2,
    ),
    ("deny gh api -f (implicit POST)", ev("Bash", command="gh api repos/o/r/hooks -f name=web"), 2),
    ("deny gh api --input", ev("Bash", command="gh api repos/o/r/keys --input key.json"), 2),
    (
        "deny gh api graphql mutation",
        ev("Bash", command="gh api graphql -f query='mutation { x }'"),
        2,
    ),
    (
        "allow gh api graphql query",
        ev("Bash", command="gh api graphql -f query='query { viewer { login } }'"),
        0,
    ),
    ("allow gh api GET", ev("Bash", command="gh api repos/o/r/pulls -q '.[].title'"), 0),
    ("allow gh pr create", ev("Bash", command="gh pr create --fill"), 0),
    ("allow pytest", ev("Bash", command="pytest -q"), 0),
    # PowerShell (separate tool on Windows; Bash rules do not cover it)
    (
        "deny PS Remove-Item -Recurse",
        ev("PowerShell", command="Remove-Item -Recurse -Force src"),
        2,
    ),
    ("deny PS rm -r alias", ev("PowerShell", command="rm -r -fo .\\src"), 2),
    ("deny PS Get-Content .env", ev("PowerShell", command="Get-Content .env"), 2),
    ("deny PS Get-Content .\\.env", ev("PowerShell", command="Get-Content .\\.env"), 2),
    ("deny PS Get-ChildItem env:", ev("PowerShell", command="Get-ChildItem env:"), 2),
    ("deny PS $env:..._TOKEN", ev("PowerShell", command="Write-Output $env:MCP_SUBMIT_TOKEN"), 2),
    ("deny PS force push", ev("PowerShell", command="git push -f origin r2/x"), 2),
    ("allow PS read .env.example", ev("PowerShell", command="Get-Content .env.example"), 0),
    ("allow PS Get-ChildItem -Recurse", ev("PowerShell", command="Get-ChildItem src -Recurse"), 0),
    ("allow PS $env:PATH", ev("PowerShell", command="Write-Output $env:PATH"), 0),
    ("allow PS Set-Location", ev("PowerShell", command="Set-Location src"), 0),
]


def load_guard() -> object:
    spec = importlib.util.spec_from_file_location("secret_guard", GUARD)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def guard_code(guard: object, event: dict) -> tuple[int, str]:
    reason = guard.check_tool_call(event)
    return (2, reason) if reason else (0, "")


def run_hook(script: Path, payload: bytes) -> tuple[int, str]:
    """Run a hook script as a process, feeding raw bytes on stdin like Claude Code does."""
    proc = subprocess.run(
        [sys.executable, str(script)], input=payload, capture_output=True, cwd=ROOT, check=False
    )
    return proc.returncode, proc.stderr.decode("utf-8", errors="replace").strip()


def utf8(event: dict) -> bytes:
    return json.dumps(event, ensure_ascii=False).encode("utf-8")


def load_settings() -> dict:
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def check_settings() -> list[str]:
    failures: list[str] = []
    settings = load_settings()
    permissions = settings.get("permissions", {})
    deny = permissions.get("deny", [])
    ask = permissions.get("ask", [])
    failures += [f"missing deny rule {rule}" for rule in REQUIRED_DENY if rule not in deny]
    failures += [f"missing ask rule {rule}" for rule in REQUIRED_ASK if rule not in ask]
    failures += [
        f"{rule} is a no-op: Write(...) rules never match in Claude Code; use Edit(...)"
        for rule in deny + ask
        if rule.startswith("Write(")
    ]
    read_paths = {r[len("Read(") : -1] for r in deny if r.startswith("Read(")}
    edit_paths = {r[len("Edit(") : -1] for r in deny if r.startswith("Edit(")}
    failures += [
        f"Read-denied path {p} is not also Edit-denied" for p in sorted(read_paths - edit_paths)
    ]
    if permissions.get("disableBypassPermissionsMode") != "disable":
        failures.append("bypassPermissions mode is not disabled")

    hooks = settings.get("hooks", {})
    covered = {t for b in hooks.get("PreToolUse", []) for t in b.get("matcher", "").split("|")}
    failures += [
        f"PreToolUse hook does not cover {t}" for t in sorted(REQUIRED_PRE_TOOLS - covered)
    ]
    for event_name in ("PreToolUse", "PostToolUse"):
        for block in hooks.get(event_name, []):
            for hook in block.get("hooks", []):
                if hook.get("shell") != "bash":
                    failures.append(f"{event_name} hook is not pinned to Git Bash (shell: bash)")
    wired = json.dumps(hooks)
    failures += [
        f"settings.json does not wire {name}"
        for name in ("secret_guard.py", "post_edit_check.py")
        if name not in wired
    ]
    return failures


def check_hook_process() -> tuple[str, str]:
    """Real process: raw UTF-8 input (emoji, accents) and fail-closed on malformed input."""
    problems = []
    emoji_doc = ev("Write", file_path="docs/a.md", content="Status \u274c failed \u2013 \u010d")
    if run_hook(GUARD, utf8(emoji_doc))[0] != 0:
        problems.append("non-ASCII content was wrongly blocked")
    emoji_secret = ev("Write", file_path="docs/a.md", content="\u274c " + FAKE_ASSIGN)
    if run_hook(GUARD, utf8(emoji_secret))[0] != 2:
        problems.append("credential next to non-ASCII text was not blocked")
    if run_hook(GUARD, b"{not json")[0] != 2:
        problems.append("malformed input did not fail closed")
    if run_hook(GUARD, b'{"tool_name": "Write", "tool_input": "oops"}')[0] != 2:
        problems.append("unexpected input shape did not fail closed")
    if problems:
        return "FAIL", "hook process: " + "; ".join(problems)
    return "PASS", "hook process handles raw UTF-8 input and fails closed on bad input"


def find_git_bash() -> str | None:
    """Locate the bash Claude Code uses: Git Bash on Windows, system bash elsewhere."""
    override = os.environ.get("CLAUDE_CODE_GIT_BASH_PATH")
    if override and Path(override).exists():
        return override
    if os.name == "nt":
        try:
            exec_path = subprocess.run(
                ["git", "--exec-path"], capture_output=True, text=True, check=True
            ).stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            exec_path = ""
        if exec_path:  # <Git>/mingw64/libexec/git-core -> <Git>/bin/bash.exe
            candidate = Path(exec_path).parents[2] / "bin" / "bash.exe"
            if candidate.exists():
                return str(candidate)
        return None  # don't fall back to WSL's bash.exe; Claude Code doesn't use it
    return shutil.which("bash")


def configured_commands(event_name: str) -> list[str]:
    blocks = load_settings().get("hooks", {}).get(event_name, [])
    return [h["command"] for b in blocks for h in b.get("hooks", []) if h.get("type") == "command"]


def run_configured(bash: str, command: str, event: dict) -> tuple[int, str]:
    """Run a hook command string the way Claude Code does: through bash, project dir in env."""
    proc = subprocess.run(
        [bash, "-c", command],
        input=utf8(event),
        capture_output=True,
        cwd=ROOT,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)},
        check=False,
    )
    return proc.returncode, proc.stderr.decode("utf-8", errors="replace").strip()


def check_configured_hooks() -> tuple[str, str]:
    """Return (PASS|FAIL|SKIP, detail) for the PreToolUse hook as configured in settings.json."""
    bash = find_git_bash()
    if not bash:
        return "SKIP", "Git Bash not found; Claude Code on Windows needs Git for Windows"
    problems: list[str] = []
    for command in configured_commands("PreToolUse"):
        code, err = run_configured(bash, command, ev("Read", file_path=".env"))
        if code != 2 or "Blocked" not in err:
            problems.append(f"did not block a .env read (exit {code}: {err[:160]!r})")
        code, err = run_configured(bash, command, ev("Read", file_path="README.md"))
        if code != 0:
            problems.append(f"errored on a harmless call (exit {code}: {err[:160]!r})")
    if problems:
        return "FAIL", "configured hook " + "; ".join(problems) + " -> Claude Code would FAIL OPEN"
    return "PASS", f"configured hooks start and block correctly via {bash}"


def venv_python() -> str | None:
    """The interpreter the post-edit hook lints with: the repo's .venv, or nothing."""
    for candidate in (ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return None


def _post_edit(path: Path) -> tuple[int, str]:
    event = ev("Write", file_path=str(path))
    bash, commands = find_git_bash(), configured_commands("PostToolUse")
    if bash and commands:
        return run_configured(bash, commands[0], event)
    return run_hook(POST, utf8(event))


def check_post_edit() -> tuple[str, str]:
    """The PostToolUse hook must flag a ruff violation and an invalid JSON Schema."""
    venv = venv_python()
    if venv is None:
        return "SKIP", "no .venv in the repo, so the post-edit hook cannot lint (create the venv)"
    tools = subprocess.run(
        [venv, "-c", "import ruff, jsonschema"], capture_output=True, check=False
    )
    if tools.returncode != 0:
        return "SKIP", "dev tools not installed in the venv (pip install -e '.[dev]')"
    problems = []
    probe_py = ROOT / "tests" / f"_guardrail_probe_{os.getpid()}.py"
    probe_schema = ROOT / "schemas" / f"_guardrail_probe_{os.getpid()}.json"
    probe_py.write_text("import os\n", encoding="utf-8")  # unused import -> ruff F401
    probe_schema.write_text('{"type": "objekt"}', encoding="utf-8")  # invalid type name
    try:
        code, err = _post_edit(probe_py)
        if not (code == 2 and "F401" in err):
            problems.append(f"ruff violation not flagged (exit {code}: {err[:120]!r})")
        code, err = _post_edit(probe_schema)
        if not (code == 2 and "Invalid JSON Schema" in err):
            problems.append(f"invalid JSON Schema not flagged (exit {code}: {err[:120]!r})")
    finally:
        probe_py.unlink(missing_ok=True)
        probe_schema.unlink(missing_ok=True)
    if problems:
        return "FAIL", "post-edit hook: " + "; ".join(problems)
    return "PASS", "post-edit hook flags ruff violations and invalid JSON Schemas"


def main() -> int:
    results: list[tuple[str, str]] = []
    settings_failures = check_settings()
    results.append(("FAIL" if settings_failures else "PASS", "settings.json rules and hook wiring"))
    results += [("FAIL", f"  {f}") for f in settings_failures]
    guard = load_guard()
    for desc, event, expected in GUARD_CASES:
        code, reason = guard_code(guard, event)
        detail = f"{desc} (expected {expected}, got {code})" + (f": {reason}" if reason else "")
        results.append(("PASS" if code == expected else "FAIL", detail))
    results.append(check_hook_process())
    results.append(check_configured_hooks())
    results.append(check_post_edit())

    for status, detail in results:
        print(f"[{status}] {detail}")
    counts = {s: sum(1 for r, _ in results if r == s) for s in ("PASS", "FAIL", "SKIP")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
