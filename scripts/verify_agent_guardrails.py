#!/usr/bin/env python3
"""Prove the agent guardrails work end to end.

1. settings.json: the required Read/Edit/Bash/PowerShell deny rules exist; there are no no-op
   Write(...) rules; every Read-denied path is also Edit-denied; the hooks are pinned to Git Bash
   and cover both shell tools.
2. Hook logic: block/allow cases for secret paths, credentials, PII and dangerous commands.
3. Configured hook commands: each one runs exactly as Claude Code would run it (Git Bash,
   CLAUDE_PROJECT_DIR set). A hook that cannot start makes Claude Code FAIL OPEN, so this catches
   a missing `python` on PATH or a broken path.
4. The post-edit hook flags a ruff violation.

Usage:  python scripts/verify_agent_guardrails.py    (exit 0 = no FAIL; a SKIP is reported)

Credential- and email-shaped test strings are assembled at runtime so this file never trips the
secret/PII scanner itself.
"""

from __future__ import annotations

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
    "Edit(**/.env)",
    "Edit(**/*.pem)",
    "Edit(**/*.key)",
    "Edit(**/secrets/**)",
    "Bash(rm -rf:*)",
    "Bash(git push --force:*)",
    "Bash(git commit --no-verify:*)",
    "Bash(gh pr merge:*)",
    "PowerShell(Remove-Item *-Recurse*)",
    "PowerShell(git push --force*)",
    "PowerShell(gh pr merge*)",
]
REQUIRED_PRE_TOOLS = {"Read", "Edit", "Write", "Grep", "Bash", "PowerShell"}

FAKE_AWS = "AKIA" + "Q" * 16
FAKE_GH = "ghp" + "_" + "a1B2" * 9
FAKE_PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
FAKE_ASSIGN = 'api_key = "' + "zq81" * 5 + '"'
FAKE_EMAIL = "jane.doe" + "@" + "gmail.com"


def ev(tool: str, **tool_input: str) -> dict:
    return {"tool_name": tool, "tool_input": tool_input}


# (description, hook event, expected exit code: 2 = blocked, 0 = allowed)
GUARD_CASES: list[tuple[str, dict, int]] = [
    # Secret paths
    ("deny Read .env", ev("Read", file_path=".env"), 2),
    ("deny Read nested .env.local", ev("Read", file_path="src/.env.local"), 2),
    ("deny Read .envrc", ev("Read", file_path=".envrc"), 2),
    ("deny Read *.pem", ev("Read", file_path="certs/server.pem"), 2),
    ("deny Read secrets/**", ev("Read", file_path="secrets/tokens.json"), 2),
    ("deny Write .env", ev("Write", file_path=".env", content="X=1"), 2),
    ("deny Grep glob .env*", ev("Grep", pattern="TOKEN", glob=".env*"), 2),
    ("allow Read .env.example", ev("Read", file_path=".env.example"), 0),
    ("allow Read source file", ev("Read", file_path="src/engine/router.py"), 0),
    ("allow Grep *.py", ev("Grep", pattern="def ", glob="**/*.py"), 0),
    # Credentials
    ("deny Write AWS key", ev("Write", file_path="src/a.py", content=FAKE_AWS), 2),
    ("deny Edit GitHub token", ev("Edit", file_path="src/a.py", new_string=FAKE_GH), 2),
    ("deny Write private key", ev("Write", file_path="docs/a.md", content=FAKE_PEM), 2),
    ("deny hardcoded credential", ev("Write", file_path="src/a.py", content=FAKE_ASSIGN), 2),
    (
        "allow env-var credential",
        ev("Write", file_path="src/a.py", content='token = os.environ["MCP_SUBMIT_TOKEN"]'),
        0,
    ),
    (
        "allow placeholder in example",
        ev("Write", file_path=".env.example", content='API_KEY="changeme"'),
        0,
    ),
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
    # Bash
    ("deny cat .env", ev("Bash", command="cat .env"), 2),
    ("allow cat .env.example", ev("Bash", command="cat .env.example"), 0),
    ("allow venv activate", ev("Bash", command="source .venv/Scripts/activate"), 0),
    ("deny rm -rf", ev("Bash", command="rm -rf src"), 2),
    ("deny chained rm -rf", ev("Bash", command="cd src && rm -rf engine"), 2),
    ("deny git reset --hard", ev("Bash", command="git reset --hard HEAD~1"), 2),
    ("deny git clean", ev("Bash", command="git clean -fdx"), 2),
    ("deny force push", ev("Bash", command="git push --force origin r2/x"), 2),
    ("deny +refspec force push", ev("Bash", command="git push origin +r2/x"), 2),
    ("deny push to main", ev("Bash", command="git push origin main"), 2),
    ("deny push HEAD:main", ev("Bash", command="git push origin HEAD:main"), 2),
    ("allow branch named *main*", ev("Bash", command="git push -u origin fix/main-menu"), 0),
    ("deny --no-verify", ev("Bash", command="git commit --no-verify -m x"), 2),
    ("deny hooksPath change", ev("Bash", command="git config core.hooksPath /dev/null"), 2),
    ("deny gh pr merge", ev("Bash", command="gh pr merge 1 --squash"), 2),
    (
        "deny gh api protection PUT",
        ev("Bash", command="gh api -X PUT repos/o/r/branches/main/protection"),
        2,
    ),
    ("allow gh pr create", ev("Bash", command="gh pr create --fill"), 0),
    ("allow feature push", ev("Bash", command="git push -u origin r2/task-2.1-standards"), 0),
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
    ("deny PS force push", ev("PowerShell", command="git push -f origin r2/x"), 2),
    ("allow PS read .env.example", ev("PowerShell", command="Get-Content .env.example"), 0),
    ("allow PS Get-ChildItem -Recurse", ev("PowerShell", command="Get-ChildItem src -Recurse"), 0),
]


def run_hook(script: Path, event: dict) -> tuple[int, str]:
    """Run a hook script directly with this interpreter."""
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    return proc.returncode, proc.stderr.strip()


def load_settings() -> dict:
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def check_settings() -> list[str]:
    failures: list[str] = []
    settings = load_settings()
    deny = settings.get("permissions", {}).get("deny", [])
    failures += [f"missing deny rule {rule}" for rule in REQUIRED_DENY if rule not in deny]
    failures += [
        f"{rule} is a no-op: Write(...) rules never match in Claude Code; use Edit(...)"
        for rule in deny
        if rule.startswith("Write(")
    ]
    read_paths = {r[len("Read(") : -1] for r in deny if r.startswith("Read(")}
    edit_paths = {r[len("Edit(") : -1] for r in deny if r.startswith("Edit(")}
    failures += [
        f"Read-denied path {p} is not also Edit-denied" for p in sorted(read_paths - edit_paths)
    ]

    hooks = settings.get("hooks", {})
    covered = {
        t for block in hooks.get("PreToolUse", []) for t in block.get("matcher", "").split("|")
    }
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
        f"settings.json does not wire {n}"
        for n in ("secret_guard.py", "post_edit_check.py")
        if n not in wired
    ]
    return failures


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
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=ROOT,
        env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)},
        check=False,
    )
    return proc.returncode, proc.stderr.strip()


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


def hook_python() -> str:
    for candidate in (ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def check_post_edit() -> tuple[str, str]:
    """The PostToolUse hook must flag a ruff violation (runs the configured command if possible)."""
    ruff = subprocess.run(
        [hook_python(), "-m", "ruff", "--version"], capture_output=True, check=False
    )
    if ruff.returncode != 0:
        return "SKIP", "ruff not installed in the venv (pip install -e '.[dev]')"
    probe = ROOT / "tests" / f"_guardrail_probe_{os.getpid()}.py"
    probe.write_text("import os\n", encoding="utf-8")  # unused import -> ruff F401
    event = ev("Write", file_path=str(probe))
    try:
        bash = find_git_bash()
        commands = configured_commands("PostToolUse")
        if bash and commands:
            code, err = run_configured(bash, commands[0], event)
        else:
            code, err = run_hook(POST, event)
    finally:
        probe.unlink(missing_ok=True)
    if code == 2 and "F401" in err:
        return "PASS", "post-edit hook flags ruff violations"
    return "FAIL", f"post-edit hook did not flag a ruff violation (exit {code}: {err[:160]!r})"


def main() -> int:
    results: list[tuple[str, str]] = []
    settings_failures = check_settings()
    results.append(
        ("FAIL" if settings_failures else "PASS", "settings.json deny rules and hook wiring")
    )
    results += [("FAIL", f"  {f}") for f in settings_failures]
    for desc, event, expected in GUARD_CASES:
        code, err = run_hook(GUARD, event)
        detail = f"{desc} (expected {expected}, got {code})" + (f": {err}" if err and code else "")
        results.append(("PASS" if code == expected else "FAIL", detail))
    results.append(check_configured_hooks())
    results.append(check_post_edit())

    for status, detail in results:
        print(f"[{status}] {detail}")
    counts = {s: sum(1 for r, _ in results if r == s) for s in ("PASS", "FAIL", "SKIP")}
    print(f"\n{counts['PASS']} passed, {counts['FAIL']} failed, {counts['SKIP']} skipped")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    sys.exit(main())
