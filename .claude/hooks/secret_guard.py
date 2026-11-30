#!/usr/bin/env python3
"""Secret and sensitive-path guard.

Two modes, stdlib only so it runs without the project venv:

* Claude Code PreToolUse hook (default): reads the hook JSON from stdin and blocks
  (exit 2, reason on stderr) when a tool call would
    - read/edit/write a secret file (.env*, *.pem, *.key, secrets/**), except .env.example
    - write content containing a credential-like pattern
    - run a destructive or secret-reading shell command
* Git pre-commit (``--staged``): scans staged file paths and contents the same way.

Exit codes: 0 allow, 2 block (Claude Code feeds stderr back to the agent), 1 for git mode.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import PurePosixPath

# --- Sensitive paths -------------------------------------------------------------------------
ALLOWED_ENV_FILES = {".env.example"}


def is_sensitive_path(path: str) -> bool:
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    if name in ALLOWED_ENV_FILES:
        return False
    if name == ".env" or name.startswith(".env."):
        return True
    if p.suffix.lower() in {".pem", ".key", ".p12", ".pfx"}:
        return True
    if "secrets" in (part.lower() for part in p.parts[:-1]):
        return True
    return name in {"id_rsa", "id_ed25519", "credentials.json"}


# --- Credential-like content -----------------------------------------------------------------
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
            r"""(?ix)
            \b(?:api[_-]?key|secret|token|password|passwd|client[_-]?secret)\b
            \s*[:=]\s*
            ['"](?!\s*$)(?!(?:changeme|placeholder|example|dummy|test|xxx+|<[^>]*>|\$\{[^}]*\}))
            [^'"\s]{12,}['"]
            """
        ),
    ),
]


def find_secrets(text: str) -> list[str]:
    return [label for label, pattern in SECRET_PATTERNS if pattern.search(text)]


# --- Shell commands --------------------------------------------------------------------------
BLOCKED_COMMANDS: list[tuple[str, re.Pattern[str]]] = [
    (
        "recursive force delete",
        re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f|\brm\s+-[a-zA-Z]*f[a-zA-Z]*r"),
    ),
    ("force push", re.compile(r"\bgit\s+push\b.*(?:--force\b|--force-with-lease\b|\s-f\b)")),
    ("push to main", re.compile(r"\bgit\s+push\b.*\b(?:origin\s+)?(?:HEAD:)?main\b")),
    ("hook bypass", re.compile(r"--no-verify\b")),
    (
        "reading an env/secret file",
        re.compile(r"(?:^|[\s<'\"/])\.env(?!\.example)(?:\.[\w.-]+)?(?=$|[\s'\";|&>])"),
    ),
    (
        "production deployment",
        re.compile(r"\b(?:deploy[_-]?prod(?!\w*nonprod)|--env[= ]prod(?:uction)?\b)"),
    ),
]


def blocked_command_reason(command: str) -> str | None:
    for label, pattern in BLOCKED_COMMANDS:
        if pattern.search(command):
            return label
    return None


# --- Claude Code hook mode -------------------------------------------------------------------
def _written_text(tool_input: dict) -> str:
    parts = [str(tool_input.get(k, "")) for k in ("content", "new_string")]
    for edit in tool_input.get("edits", []) or []:
        parts.append(str(edit.get("new_string", "")))
    return "\n".join(parts)


def check_tool_call(event: dict) -> str | None:
    """Return a block reason, or None to allow."""
    tool = event.get("tool_name", "")
    tool_input = event.get("tool_input", {}) or {}

    if tool == "Bash":
        reason = blocked_command_reason(str(tool_input.get("command", "")))
        return (
            f"Blocked shell command ({reason}). See docs/agent-boundaries.md." if reason else None
        )

    path = str(
        tool_input.get("file_path")
        or tool_input.get("notebook_path")
        or tool_input.get("path")
        or ""
    )
    if path and is_sensitive_path(path):
        return f"Blocked: '{path}' is a secret/sensitive path. Secrets stay out of agent context."

    if tool in {"Write", "Edit", "MultiEdit", "NotebookEdit"}:
        hits = find_secrets(_written_text(tool_input))
        if hits:
            return (
                f"Blocked write: content looks like a credential ({', '.join(hits)}). "
                "Load secrets via src/security/secrets_provider.py and env vars instead."
            )
    return None


def run_hook() -> int:
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0  # Not a hook payload; never break the agent on malformed input.
    reason = check_tool_call(event)
    if reason:
        print(reason, file=sys.stderr)
        return 2
    return 0


# --- Git pre-commit mode ---------------------------------------------------------------------
def run_staged() -> int:
    names = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    problems: list[str] = []
    for name in names:
        if is_sensitive_path(name):
            problems.append(f"{name}: secret/sensitive file must not be committed")
            continue
        blob = subprocess.run(["git", "show", f":{name}"], capture_output=True, check=False).stdout
        try:
            text = blob.decode("utf-8")
        except UnicodeDecodeError:
            continue  # binary file
        hits = find_secrets(text)
        if hits:
            problems.append(f"{name}: possible credential ({', '.join(hits)})")
    for p in problems:
        print(f"[secret-guard] {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(run_staged() if "--staged" in sys.argv[1:] else run_hook())
