#!/usr/bin/env python3
"""Secret, PII and dangerous-command guard.

Two modes, stdlib only so it runs without the project venv:

* Claude Code PreToolUse hook (default): reads the hook JSON from stdin and blocks the call
  (exit 2, reason on stderr) when it would
    - read, edit, write or grep a secret file: .env* (.env.example is allowed), .envrc, keys,
      secrets/, or a local credential store (~/.ssh, ~/.aws, .git-credentials, GitHub CLI config)
    - write content containing a credential-like value or a real-looking email address
    - run a Bash/PowerShell command that is destructive, discards uncommitted work, prints
      credentials or environment secrets, contains a credential, writes through the GitHub API,
      or bypasses hooks and review
* Git pre-commit (``--staged``): scans staged file paths and contents the same way.

Exit codes: 0 allow; 2 block (Claude Code feeds stderr back to the agent); git mode uses 1.
Claude Code treats any other exit code as a non-blocking error, so the call goes ahead (fail
open). This script therefore catches its own errors and blocks (fail closed), and
scripts/verify_agent_guardrails.py checks that the *configured* hook command really starts.
"""

from __future__ import annotations

import json
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import PurePosixPath

SHELL_TOOLS = {"Bash", "PowerShell"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

# --- Sensitive paths -------------------------------------------------------------------------
ALLOWED_ENV_FILES = {".env.example"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
SECRET_NAMES = {
    ".envrc",
    "id_rsa",
    "id_ed25519",
    "credentials.json",
    ".git-credentials",
    ".netrc",
    "_netrc",
    ".pypirc",
    ".npmrc",
}
SECRET_DIRS = {"secrets", ".ssh", ".aws", ".azure", ".gnupg", ".kube"}
GH_CLI_DIRS = {"gh", "github cli"}  # ~/.config/gh/hosts.yml, %AppData%/GitHub CLI/hosts.yml
SENSITIVE_GLOB = re.compile(r"\.env(?!\.example)|\.envrc|\.pem\b|\.key\b|\bsecrets\b", re.I)


def is_sensitive_path(path: str) -> bool:
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    parents = [part.lower() for part in p.parts[:-1]]
    if name in ALLOWED_ENV_FILES:
        return False
    if name == ".env" or name.startswith(".env.") or name in SECRET_NAMES:
        return True
    if p.suffix.lower() in SECRET_SUFFIXES:
        return True
    if name == "hosts.yml" and parents and parents[-1] in GH_CLI_DIRS:
        return True
    return any(part in SECRET_DIRS for part in parents)


def is_vendored(path: str) -> bool:
    """Third-party files (minified/vendored libs) carry author emails in licence headers."""
    p = "/" + path.replace("\\", "/").lower()
    return any(s in p for s in ("/vendor/", "/node_modules/")) or p.endswith(
        (".min.js", ".min.css", ".lock")
    )


# --- Credential-like content -----------------------------------------------------------------
PLACEHOLDER = (
    r"(?:changeme|change-me|replace-me|placeholder|example|dummy|test|xxx+"
    r"|<[^>]*>|\$\{[^}]*\})"
)
SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("AWS access key id", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    (
        "GitHub token",
        re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b"),
    ),
    ("Anthropic/OpenAI API key", re.compile(r"\bsk-(?:ant-)?[A-Za-z0-9_\-]{30,}\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    (
        "hardcoded credential assignment",
        re.compile(
            r"\b(?:api[_-]?key|secret|token|password|passwd|client[_-]?secret)\b\s*[:=]\s*"
            r"['\"](?!" + PLACEHOLDER + r")[^'\"\s]{12,}['\"]",
            re.I,
        ),
    ),
]
# Keys with prefixes/suffixes (MCP_SUBMIT_TOKEN, DB_PASSWORD) and bearer tokens. These count only
# when the value looks random, so secret *names* such as "mcp-submit-token" are not flagged.
_KEY = r"[\w.-]*(?:api[_-]?key|secret|token|password|passwd)[\w.-]*"
QUOTED_KEYED = re.compile(r"\b" + _KEY + r"\s*[:=]\s*['\"]([^'\"\s]{20,})['\"]", re.I)
BEARER = re.compile(r"\bBearer\s+([A-Za-z0-9\-._~+/]{20,}=*)")
# Unquoted KEY=value / key: value lines, checked only in config-like files
CONFIG_SUFFIXES = (".env", ".yml", ".yaml", ".ini", ".cfg", ".toml", ".properties", ".conf")
UNQUOTED_KEYED = re.compile(
    r"^[ \t]*(?:export[ \t]+)?"
    + _KEY
    + r"[ \t]*[:=][ \t]*([A-Za-z0-9_\-+/=.]{20,})[ \t]*(?:#.*)?$",
    re.I | re.M,
)


def _entropy(value: str) -> float:
    counts = Counter(value)
    return -sum(n / len(value) * math.log2(n / len(value)) for n in counts.values())


def _looks_random(value: str) -> bool:
    """Heuristic for generated credentials: long, letters and digits, not kebab/snake words."""
    if len(value) < 20 or not (re.search(r"[A-Za-z]", value) and re.search(r"\d", value)):
        return False
    if re.fullmatch(r"[a-z0-9]+(?:[-_.][a-z0-9]+)+", value):
        return False
    return _entropy(value) >= 3.5


def _is_config_like(path: str) -> bool:
    name = PurePosixPath(path.replace("\\", "/")).name.lower()
    return name.startswith(".env") or name.endswith(CONFIG_SUFFIXES)


def find_secrets(text: str, path: str = "") -> list[str]:
    hits = [label for label, pattern in SECRET_PATTERNS if pattern.search(text)]
    if any(_looks_random(v) for v in QUOTED_KEYED.findall(text)):
        hits.append("credential-looking value")
    if any(_looks_random(v) for v in BEARER.findall(text)):
        hits.append("bearer token")
    if _is_config_like(path) and any(_looks_random(v) for v in UNQUOTED_KEYED.findall(text)):
        hits.append("unquoted credential value")
    return hits


# --- PII: real-looking email addresses -------------------------------------------------------
EMAIL = re.compile(r"\b([A-Za-z0-9._%+-]+)@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})\b")
# Synthetic data must use reserved domains (RFC 2606/6761): example.com/.net/.org, *.example,
# *.test, *.invalid, *.localhost. noreply/git local parts cover attribution lines and SSH remotes.
RESERVED_DOMAINS = ("example.com", "example.net", "example.org", "noreply.github.com")
RESERVED_TLDS = (".example", ".test", ".invalid", ".localhost")
ALLOWED_LOCAL_PARTS = {"noreply", "no-reply", "git"}


def find_real_email_domains(text: str) -> set[str]:
    """Return the domains of real-looking emails. Domains only, never the full address."""
    domains: set[str] = set()
    for local, domain in EMAIL.findall(text):
        domain = domain.lower()
        if local.lower() in ALLOWED_LOCAL_PARTS or domain.endswith(RESERVED_TLDS):
            continue
        if any(domain == d or domain.endswith("." + d) for d in RESERVED_DOMAINS):
            continue
        domains.add(domain)
    return domains


# --- Shell commands (Bash and PowerShell) ----------------------------------------------------
_SEG = r"[^|;&\n]*"  # stay within one command of a chained command line
_VAR_NAME_HINTS = r"\w*(?:token|secret|password|passwd|api_?key|credential)\w*"
BLOCKED_COMMANDS: list[tuple[str, re.Pattern[str]]] = [
    ("recursive delete", re.compile(r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r", re.I)),
    (
        "recursive delete",
        re.compile(
            r"\b(?:remove-item|ri|rm|del|erase|rd|rmdir)\b" + _SEG + r"\s-r(?:ecurse)?\b", re.I
        ),
    ),
    ("recursive delete", re.compile(r"\b(?:del|erase|rd|rmdir)\b" + _SEG + r"\s/s\b", re.I)),
    ("git clean (deletes untracked files)", re.compile(r"\bgit\s+clean\b", re.I)),
    ("hard reset", re.compile(r"\bgit\s+reset\b" + _SEG + r"--hard\b", re.I)),
    (
        "discarding uncommitted work",
        re.compile(
            r"\bgit\s+checkout\b" + _SEG + r"\s--(?:\s|$)"
            r"|\bgit\s+checkout\s+\.(?:\s|$)"
            r"|\bgit\s+(?:checkout|switch)\b" + _SEG + r"(?:--discard-changes|--force\b|\s-f\b)"
            r"|\bgit\s+restore\b(?!" + _SEG + r"--staged)"
            r"|\bgit\s+stash\s+(?:drop|clear)\b",
            re.I,
        ),
    ),
    (
        "deleting an unmerged branch",  # case-sensitive: -D forces, -d is the safe delete
        re.compile(r"\bgit\s+branch\b" + _SEG + r"\s(?:-D\b|--delete\s+--force\b)"),
    ),
    (
        "force push",
        re.compile(
            r"\bgit\s+push\b" + _SEG + r"(?:--force\b|--force-with-lease\b|\s-f\b|\s\+\S)", re.I
        ),
    ),
    ("push to main", re.compile(r"\bgit\s+push\b" + _SEG + r"[\s:]main(?=\s|$|[;&|])", re.I)),
    ("hook bypass or hook reconfiguration", re.compile(r"--no-verify\b|\bcore\.hookspath\b", re.I)),
    (
        "printing credentials",
        re.compile(
            r"\bgh\s+auth\s+token\b"
            r"|\bgh\s+auth\s+status\b" + _SEG + r"(?:--show-token|\s-t\b)"
            r"|\bgit\s+credential\b",
            re.I,
        ),
    ),
    (
        "dumping environment variables",
        re.compile(
            r"\bprintenv\b"
            r"|(?:^|[;&|(]\s*)(?:env|set|export\s+-p|declare\s+-[px])\s*(?=$|[;&|)])"
            r"|\b(?:get-childitem|gci|ls|dir|get-item|gi)\s+env:"
            r"|\$env:" + _VAR_NAME_HINTS + r"|\[environment\]::getenvironmentvariable"
            r"|\b(?:echo|printf)\b" + _SEG + r"\$\{?" + _VAR_NAME_HINTS,
            re.I,
        ),
    ),
    (
        "merge, repo settings, secrets or workflows via gh",
        re.compile(
            r"\bgh\s+(?:pr\s+merge|repo\s+(?:delete|edit|archive|rename|transfer)|secret|variable"
            r"|workflow\s+disable|release\s+delete)\b",
            re.I,
        ),
    ),
    (
        "GitHub API write call",
        re.compile(
            r"\bgh\s+api\b" + _SEG + r"(?:-X|--method)[\s=]*(?:PUT|PATCH|POST|DELETE)\b"
            r"|\bgh\s+api\s+(?!graphql\b)" + _SEG + r"\s(?:-f|-F|--field|--raw-field|--input)\b"
            r"|\bgh\s+api\s+graphql\b.*\bmutation\b",
            re.I,
        ),
    ),
    (
        "reading or writing an env/secret file",
        re.compile(r"(?:^|[\s<'\"/\\=:])\.env(?!\.example)(?:\.[\w.-]+)?(?=$|[\s'\";|&>)])", re.I),
    ),
    (
        "production deployment",
        re.compile(r"\b(?:deploy[_-]?prod(?!\w*nonprod)|--env[= ]prod(?:uction)?\b)", re.I),
    ),
    (
        "pushing images or changing infrastructure",
        re.compile(r"\b(?:docker\s+push|kubectl|terraform\s+apply)\b", re.I),
    ),
]


def blocked_command_reason(command: str) -> str | None:
    for label, pattern in BLOCKED_COMMANDS:
        if pattern.search(command):
            return label
    if find_secrets(command):
        return "the command line contains a credential"
    return None


# --- Claude Code hook mode -------------------------------------------------------------------
def _written_text(tool_input: dict) -> str:
    parts = [str(tool_input.get(k, "")) for k in ("content", "new_string", "new_source")]
    for edit in tool_input.get("edits", []) or []:
        if isinstance(edit, dict):
            parts.append(str(edit.get("new_string", "")))
    return "\n".join(parts)


def check_content(path: str, text: str) -> str | None:
    hits = find_secrets(text, path)
    if hits:
        return (
            f"content looks like a credential ({', '.join(hits)}). "
            "Load secrets via src/security/secrets_provider.py and env vars instead."
        )
    if not is_vendored(path):
        domains = find_real_email_domains(text)
        if domains:
            return (
                f"real-looking email address at {', '.join(sorted(domains))} (possible PII). "
                "Synthetic data must use reserved domains such as bank.example or example.com."
            )
    return None


def check_tool_call(event: dict) -> str | None:
    """Return a block reason, or None to allow."""
    tool = str(event.get("tool_name", ""))
    tool_input = event.get("tool_input") or {}
    if not isinstance(tool_input, dict):
        return "Blocked: unexpected hook input (tool_input is not an object)."

    if tool in SHELL_TOOLS:
        reason = blocked_command_reason(str(tool_input.get("command", "")))
        return (
            f"Blocked {tool} command ({reason}). See docs/agent-boundaries.md." if reason else None
        )

    path = str(
        tool_input.get("file_path")
        or tool_input.get("notebook_path")
        or tool_input.get("path")
        or ""
    )
    if path and is_sensitive_path(path):
        return f"Blocked: '{path}' is a secret/sensitive path. Secrets stay out of agent context."
    if tool == "Grep" and SENSITIVE_GLOB.search(str(tool_input.get("glob", ""))):
        return "Blocked: this Grep glob targets secret files. Secrets stay out of agent context."
    if tool in WRITE_TOOLS:
        problem = check_content(path, _written_text(tool_input))
        if problem:
            return f"Blocked write: {problem}"
    return None


def run_hook() -> int:
    """Fail closed: any error inside the guard blocks the call instead of letting it through."""
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace"))
        if not isinstance(event, dict):
            raise ValueError("hook input is not a JSON object")
        reason = check_tool_call(event)
    except Exception as exc:  # noqa: BLE001 - deliberately broad: a guard must not fail open
        reason = f"Blocked: secret_guard could not check this call ({type(exc).__name__}: {exc})."
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


# --- Git pre-commit mode ---------------------------------------------------------------------
def _decode_blob(blob: bytes) -> str | None:
    """Decode a staged file, or return None for binary content."""
    if blob.startswith((b"\xff\xfe", b"\xfe\xff")):  # UTF-16, e.g. PowerShell 5.1 output
        return blob.decode("utf-16", errors="replace")
    if b"\0" in blob[:8000]:
        return None
    return blob.decode("utf-8", errors="replace")


def run_staged() -> int:
    names = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    problems: list[str] = []
    for name in names:
        if is_sensitive_path(name):
            problems.append(f"{name}: secret/sensitive file must not be committed")
            continue
        blob = subprocess.run(["git", "show", f":{name}"], capture_output=True, check=False).stdout
        text = _decode_blob(blob)
        if text is None:
            continue
        problem = check_content(name, text)
        if problem:
            problems.append(f"{name}: {problem}")
    for p in problems:
        print(f"[secret-guard] {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(run_staged() if "--staged" in sys.argv[1:] else run_hook())
