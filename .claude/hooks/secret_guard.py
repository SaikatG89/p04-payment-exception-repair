#!/usr/bin/env python3
"""Secret, PII and dangerous-command guard.

Two modes, stdlib only so it runs without the project venv:

* Claude Code PreToolUse hook (default): reads the hook JSON from stdin and blocks the call
  (exit 2, reason on stderr) when it would
    - read, edit, write or grep a secret file (.env*, .envrc, *.pem, *.key, secrets/**).
      .env.example is allowed.
    - write content containing a credential-like pattern or a real-looking email address
    - run a destructive, secret-reading or oversight-bypassing Bash or PowerShell command
* Git pre-commit (``--staged``): scans staged file paths and contents the same way.

Exit codes: 0 allow; 2 block (Claude Code feeds stderr back to the agent); git mode uses 1.
Claude Code treats any other exit code as a non-blocking error, so the call goes ahead (fail
open). scripts/verify_agent_guardrails.py therefore checks that the *configured* hook command
really starts.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import PurePosixPath

SHELL_TOOLS = {"Bash", "PowerShell"}
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}

# --- Sensitive paths -------------------------------------------------------------------------
ALLOWED_ENV_FILES = {".env.example"}
SECRET_SUFFIXES = {".pem", ".key", ".p12", ".pfx"}
SECRET_NAMES = {".envrc", "id_rsa", "id_ed25519", "credentials.json"}
SENSITIVE_GLOB = re.compile(r"\.env(?!\.example)|\.envrc|\.pem\b|\.key\b|\bsecrets\b", re.I)


def is_sensitive_path(path: str) -> bool:
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower()
    if name in ALLOWED_ENV_FILES:
        return False
    if name == ".env" or name.startswith(".env.") or name in SECRET_NAMES:
        return True
    if p.suffix.lower() in SECRET_SUFFIXES:
        return True
    return "secrets" in (part.lower() for part in p.parts[:-1])


def is_vendored(path: str) -> bool:
    """Third-party files (minified/vendored libs) carry author emails in licence headers."""
    p = path.replace("\\", "/").lower()
    return any(s in p for s in ("/vendor/", "node_modules/")) or p.endswith(
        (".min.js", ".min.css", ".lock")
    )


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
            ['"](?!(?:changeme|placeholder|example|dummy|test|xxx+|<[^>]*>|\$\{[^}]*\}))
            [^'"\s]{12,}['"]
            """
        ),
    ),
]


def find_secrets(text: str) -> list[str]:
    return [label for label, pattern in SECRET_PATTERNS if pattern.search(text)]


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
BLOCKED_COMMANDS: list[tuple[str, re.Pattern[str]]] = [
    ("recursive delete", re.compile(r"\brm\s+-[a-z]*r[a-z]*f|\brm\s+-[a-z]*f[a-z]*r", re.I)),
    (
        "recursive delete",
        re.compile(
            r"\b(?:remove-item|ri|rm|del|erase|rd|rmdir)\b" + _SEG + r"\s-r(?:ecurse)?\b", re.I
        ),
    ),
    ("git clean (deletes untracked files)", re.compile(r"\bgit\s+clean\b", re.I)),
    ("hard reset", re.compile(r"\bgit\s+reset\b" + _SEG + r"--hard\b", re.I)),
    (
        "force push",
        re.compile(
            r"\bgit\s+push\b" + _SEG + r"(?:--force\b|--force-with-lease\b|\s-f\b|\s\+\S)", re.I
        ),
    ),
    ("push to main", re.compile(r"\bgit\s+push\b" + _SEG + r"[\s:]main(?=\s|$|[;&|])", re.I)),
    ("hook bypass or hook reconfiguration", re.compile(r"--no-verify\b|\bcore\.hookspath\b", re.I)),
    (
        "merge or repo/secret administration via gh",
        re.compile(r"\bgh\s+(?:pr\s+merge|repo\s+(?:delete|edit)|secret)\b", re.I),
    ),
    (
        "GitHub API write call",
        re.compile(
            r"\bgh\s+api\b" + _SEG + r"(?:-X|--method)[\s=]*(?:PUT|PATCH|POST|DELETE)\b", re.I
        ),
    ),
    (
        "reading an env/secret file",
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
    return None


# --- Claude Code hook mode -------------------------------------------------------------------
def _written_text(tool_input: dict) -> str:
    parts = [str(tool_input.get(k, "")) for k in ("content", "new_string", "new_source")]
    for edit in tool_input.get("edits", []) or []:
        parts.append(str(edit.get("new_string", "")))
    return "\n".join(parts)


def check_content(path: str, text: str) -> str | None:
    hits = find_secrets(text)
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
    ).stdout.splitlines()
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
        problem = check_content(name, text)
        if problem:
            problems.append(f"{name}: {problem}")
    for p in problems:
        print(f"[secret-guard] {p}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(run_staged() if "--staged" in sys.argv[1:] else run_hook())
