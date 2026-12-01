#!/usr/bin/env python3
"""Secret, PII and dangerous-command guard.

Two modes, stdlib only so it runs without the project venv:

* Claude Code PreToolUse hook (default): reads the hook JSON from stdin and blocks the call
  (exit 2, reason on stderr) when it would
    - read, edit, write or search a secret file or folder: .env* (.env.example is allowed),
      .envrc, keys, secrets/, or a local credential store (~/.ssh, ~/.aws, .git-credentials,
      GitHub CLI config), whether by tool, shell argument, wildcard or recursive search
    - write content containing a credential-like value or a real-looking email address
    - edit git internals, or modify git hooks or the agent's guardrails from the shell
    - run a Bash/PowerShell command that is destructive, discards uncommitted work, prints
      credentials or environment secrets, contains a credential, approves a PR, triggers a
      workflow, writes through the GitHub API, or skips or rewires git hooks
* Git pre-commit (``--staged``): scans staged file paths and contents the same way.

Shell commands are split into simple commands (outside quotes, after joining line
continuations), so chained and multi-line commands are checked piece by piece.

Exit codes: 0 allow; 2 block (Claude Code feeds stderr back to the agent); git mode uses 1.
Claude Code treats any other exit code as a non-blocking error, so the call goes ahead (fail
open). This script therefore catches its own errors and blocks (fail closed), and the hooks run
through run_hook.sh, which also blocks when no Python can be found.
"""

from __future__ import annotations

import fnmatch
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
# Names a wildcard could expand to. Only distinctive secret names, so "*.json" or "*" don't count.
SECRET_SAMPLES = (
    ".env",
    ".env.local",
    ".env.production",
    ".envrc",
    "x.pem",
    "x.key",
    "x.p12",
    "x.pfx",
    "id_rsa",
    "id_ed25519",
    ".git-credentials",
    ".netrc",
)
GLOB_CHARS = frozenset("*?[{")


def _name_and_parents(path: str) -> tuple[str, list[str]]:
    """Lower-cased file name and parent folders.

    Windows quirks are normalised because they open the same file: an NTFS stream suffix
    (".env::$DATA") and trailing dots or spaces (".env ").
    """
    p = PurePosixPath(path.replace("\\", "/"))
    name = p.name.lower().split(":", 1)[0].rstrip(" .")
    return name, [part.lower() for part in p.parts[:-1]]


def is_sensitive_path(path: str) -> bool:
    name, parents = _name_and_parents(path)
    if name in ALLOWED_ENV_FILES:
        return False
    if name == ".env" or name.startswith(".env.") or name in SECRET_NAMES:
        return True
    if PurePosixPath(name).suffix in SECRET_SUFFIXES:
        return True
    if name == "hosts.yml" and parents and parents[-1] in GH_CLI_DIRS:
        return True
    return any(part in SECRET_DIRS for part in parents)


def is_sensitive_target(path: str) -> bool:
    """A secret file, or a folder that holds secrets (Grep paths, shell arguments)."""
    return is_sensitive_path(path) or _name_and_parents(path)[0] in SECRET_DIRS


def _expand_braces(pattern: str) -> list[str]:
    match = re.search(r"\{([^{}]*)\}", pattern)
    if not match:
        return [pattern]
    head, tail = pattern[: match.start()], pattern[match.end() :]
    return [v for alt in match.group(1).split(",") for v in _expand_braces(head + alt + tail)]


def glob_targets_secrets(pattern: str) -> bool:
    """True when a wildcard (Grep glob or shell argument) could expand to a secret file."""
    if not GLOB_CHARS & set(pattern):
        return False
    for variant in _expand_braces(pattern.replace("\\", "/")):
        folder, _, last = variant.rpartition("/")
        if folder and is_sensitive_target(folder.replace("*", "x")):
            return True
        if last in {"*", "**", "*.*"}:  # too generic; shells skip dotfiles in a bare "*"
            continue
        if any(fnmatch.fnmatchcase(sample, last.lower()) for sample in SECRET_SAMPLES):
            return True
    return False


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


# --- Shell command parsing -------------------------------------------------------------------
_CONTINUATION = re.compile(r"[\\`]\r?\n")  # bash "\" and PowerShell "`" line continuations
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_WRAPPERS = {"sudo", "command", "exec", "nohup", "time", "env"}
_GIT_OPTS_WITH_VALUE = {"-c", "-C", "--git-dir", "--work-tree", "--namespace"}
# Free-text values (commit messages, PR titles and bodies) are not flags or paths.
_TEXT_FLAGS = {"git": {"-m", "--message"}, "gh": {"-t", "--title", "-b", "--body", "--subject"}}


def split_commands(command: str) -> list[str]:
    """Split a command line into simple commands at ; & && | || and newlines outside quotes.

    Line continuations are joined first, so a command written over several lines is checked as
    one command, while a quoted multi-line argument (a GraphQL query) stays inside its command.
    """
    text = _CONTINUATION.sub(" ", command)
    segments: list[str] = []
    current: list[str] = []
    quote = ""
    i = 0
    while i < len(text):
        ch = text[i]
        if quote:
            current.append(ch)
            if ch == "\\" and quote == '"' and i + 1 < len(text):
                current.append(text[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = ""
            i += 1
            continue
        if ch == "\\" and text[i + 1 : i + 2] in {";", "&", "|"}:
            current.append(text[i : i + 2])
            i += 2
            continue
        if ch in "'\"":
            quote = ch
        elif ch in ";|\n" or (ch == "&" and text[i - 1 : i] != ">" and text[i + 1 : i + 2] != ">"):
            segments.append("".join(current))
            current = []
            i += 2 if text[i : i + 2] in {"&&", "||"} else 1
            continue
        current.append(ch)
        i += 1
    segments.append("".join(current))
    return [s.strip() for s in segments if s.strip()]


def tokenize(command: str) -> list[str]:
    """Split one simple command into words outside quotes.

    Quotes are removed; backslashes are kept because they are path separators on Windows.
    """
    tokens: list[str] = []
    current: list[str] = []
    quote = ""
    started = False
    for ch in command:
        if quote:
            if ch == quote:
                quote = ""
            else:
                current.append(ch)
        elif ch in "'\"":
            quote, started = ch, True
        elif ch.isspace():
            if started:
                tokens.append("".join(current))
                current, started = [], False
        else:
            current.append(ch)
            started = True
    if started:
        tokens.append("".join(current))
    return tokens


def program_and_args(tokens: list[str]) -> tuple[str, list[str]]:
    """Skip VAR=value prefixes and wrappers (sudo, env, ...) to find the program and its args."""
    i = 0
    while i < len(tokens) and (_ASSIGNMENT.match(tokens[i]) or tokens[i].lower() in _WRAPPERS):
        i += 1
    if i >= len(tokens):
        return "", []
    program = PurePosixPath(tokens[i].replace("\\", "/")).name.lower()
    return program.removesuffix(".exe"), tokens[i + 1 :]


def _drop_text_values(program: str, args: list[str]) -> list[str]:
    flags = _TEXT_FLAGS.get(program, set())
    kept: list[str] = []
    skip_next = False
    for arg in args:
        if skip_next:
            skip_next = False
        elif arg in flags:
            skip_next = True
        elif not any(arg.startswith(f + "=") for f in flags if f.startswith("--")):
            kept.append(arg)
    return kept


def _git_subcommand(args: list[str]) -> tuple[str, list[str]]:
    """Skip git's global options (-C dir, -c key=value, --no-pager, ...) to find the subcommand."""
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in _GIT_OPTS_WITH_VALUE else 1
    if i >= len(args):
        return "", []
    return args[i].lower(), args[i + 1 :]


# --- Command rules ---------------------------------------------------------------------------
_SEG = r"[^|;&\n]*"  # stay within one simple command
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
            r"|^(?:env|set|export\s+-p|declare\s+-[px])\s*$"
            r"|\b(?:get-childitem|gci|ls|dir|get-item|gi)\s+env:"
            r"|\$env:" + _VAR_NAME_HINTS + r"|\[environment\]::getenvironmentvariable"
            r"|\b(?:echo|printf)\b" + _SEG + r"\$\{?" + _VAR_NAME_HINTS,
            re.I,
        ),
    ),
    (
        "approving a PR (approvals must come from a human)",
        re.compile(r"\bgh\s+pr\s+review\b" + _SEG + r"(?:--approve\b|\s-a\b)", re.I),
    ),
    (
        "merge, repo settings, secrets or workflows via gh",
        re.compile(
            r"\bgh\s+(?:pr\s+merge|repo\s+(?:delete|edit|archive|rename|transfer)|secret|variable"
            r"|workflow\s+(?:disable|run)|release\s+delete)\b",
            re.I,
        ),
    ),
    (
        "GitHub API write call",
        re.compile(
            r"\bgh\s+api\b" + _SEG + r"(?:-X|--method)[\s=]*(?:PUT|PATCH|POST|DELETE)\b"
            r"|\bgh\s+api\s+(?!graphql\b)" + _SEG + r"\s(?:-f|-F|--field|--raw-field|--input)\b"
            r"|\bgh\s+api\s+graphql\b.*\bmutation\b"
            r"|\bgh\s+api\s+graphql\b.*\bquery=@",
            re.I | re.S,
        ),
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

_LISTING = {"ls", "dir", "get-childitem", "gci", "tree", "stat", "file", "du", "wc", "test", "["}
_LISTING |= {"test-path", "get-item", "gi"}
_TEXT_ONLY = {"echo", "printf", "write-output", "write-host"}
_READERS = {"cat", "type", "get-content", "gc", "select-string", "sls", "more", "less"}
_SEARCHERS = {"grep", "egrep", "fgrep", "rg", "ag", "ack", "findstr", "select-string", "sls"}
_FILE_WRITERS = {"cp", "mv", "tee", "rm", "ln", "install", "touch", "chmod", "truncate", "dd"}
_FILE_WRITERS |= {"set-content", "add-content", "out-file", "copy-item", "move-item", "new-item"}
_FILE_WRITERS |= {"remove-item", "ni", "sc", "ac", "cpi", "mi", "copy", "move", "del", "erase"}
_FILE_WRITERS |= {"rd", "rmdir"}
_INTERPRETERS = {"python", "python3", "py", "node", "perl", "ruby", "bash", "sh", "pwsh"}
_INTERPRETERS |= {"powershell"}
_INLINE_CODE_FLAGS = {"-c", "-e", "-command", "-encodedcommand", "--eval"}
_RECURSIVE_FLAG = re.compile(r"-[a-zA-Z]*[rR][a-zA-Z]*|--(?:dereference-)?recursive")
_WHOLE_TREE = {".", "./", "..", "*", "~", "/"}


def _redirect_targets(tokens: list[str]) -> list[str]:
    targets: list[str] = []
    for i, tok in enumerate(tokens):
        if re.fullmatch(r"\d?>>?|&>>?", tok) and i + 1 < len(tokens):
            targets.append(tokens[i + 1])
        elif re.match(r"^\d?>>?[^>&]", tok):  # attached form: >file, >>file, 2>file
            targets.append(tok.lstrip("0123456789>"))
    return targets


def _path_candidates(token: str) -> list[str]:
    """A shell word and the paths inside it (--env-file=.env, HEAD:secrets/x, -Path:.env)."""
    tok = token.strip().strip(";,").lstrip("<>")
    if not tok or "://" in tok:
        return []
    candidates = {tok, *(p for p in tok.split("=")[1:] if p)}
    if ":" in tok and not re.match(r"^[A-Za-z]:[\\/]", tok):
        candidates.update(p for p in tok.split(":")[1:] if p)
    return [c.strip("()") for c in candidates]


def _without_search_pattern(args: list[str]) -> list[str]:
    """Drop the search pattern from grep-like commands: it is text, not a path."""
    pattern_flags = {"-e", "--regexp", "-pattern"}
    if any(a.lower() in pattern_flags for a in args):
        return [a for i, a in enumerate(args) if i == 0 or args[i - 1].lower() not in pattern_flags]
    for i, arg in enumerate(args):
        if not arg.startswith(("-", "/")):
            return args[:i] + args[i + 1 :]
    return args


def _touches_guardrails(token: str) -> bool:
    t = token.replace("\\", "/").lower()
    if ".git/config" in t or ".git/hooks" in t or ".githooks" in t:
        return True
    return bool(re.search(r"(?:^|[^\w.])\.claude(?:/|$)", t))  # also inside inline code


def _git_problem(args: list[str]) -> str | None:
    """Hook bypasses: --no-verify, git commit -n, and any core.hooksPath change."""
    sub, rest = _git_subcommand(args)
    if "--no-verify" in rest:
        return "skipping git hooks (--no-verify)"
    if sub == "commit" and any(re.fullmatch(r"-[a-zA-Z]*n[a-zA-Z]*", a) for a in rest):
        return "skipping git hooks (git commit -n)"
    reads_only = any(a in {"--get", "--get-all", "--list", "-l"} for a in rest)
    if any("hookspath" in a.lower() for a in args) and not reads_only:
        return "reconfiguring git hooks (core.hooksPath)"
    return None


def _recursive_search_problem(program: str, args: list[str]) -> str | None:
    """Recursive searches from the repo root read gitignored secrets such as .env."""
    if program in {"grep", "egrep", "fgrep"} and any(_RECURSIVE_FLAG.fullmatch(a) for a in args):
        paths = [a for a in _without_search_pattern(args) if not a.startswith("-")]
        if not paths or any(p in _WHOLE_TREE or p.startswith("/") for p in paths):
            return "recursive search over the whole repo (it would read .env)"
    if program == "rg" and any(re.fullmatch(r"-u+|--no-ignore\S*", a) for a in args):
        return "search that ignores .gitignore (it would read .env)"
    if program == "findstr" and any(a.lower() == "/s" for a in args):
        return "recursive search over the whole repo (it would read .env)"
    return None


def _segment_problem(segment: str) -> str | None:
    tokens = tokenize(segment)
    program, raw_args = program_and_args(tokens)
    args = _drop_text_values(program, raw_args)
    if program == "git":
        sub, rest = _git_subcommand(args)
        canonical = " ".join(["git", sub, *rest])
    else:
        canonical = " ".join([program, *args]) if program else segment
    for label, pattern in BLOCKED_COMMANDS:
        if pattern.search(canonical):
            return label
    problem = (_git_problem(args) if program == "git" else None) or _recursive_search_problem(
        program, args
    )
    if problem:
        return problem

    # Modifying git hooks, git config or the agent's guardrails from the shell
    redirects = _redirect_targets(tokens)
    writes = program in _FILE_WRITERS or (
        program == "sed" and any(a.startswith("-i") for a in args)
    )
    inline = program in _INTERPRETERS and any(a.lower() in _INLINE_CODE_FLAGS for a in args)
    if any(_touches_guardrails(t) for t in redirects + (args if writes or inline else [])):
        return "modifying git hooks or agent guardrails from the shell"

    # Secret files and folders named in arguments, redirects or wildcards
    if program in _LISTING:
        candidates = redirects  # listing names is fine; writing into a secret file is not
    elif program in _TEXT_ONLY and not re.search(r"\$\(|`|<\(", segment):
        candidates = redirects
    elif program in _SEARCHERS:
        candidates = _without_search_pattern(args) + redirects
    else:
        candidates = args + redirects
    for token in candidates:
        for path in _path_candidates(token):
            if is_sensitive_target(path) or glob_targets_secrets(path):
                return "reading or writing a secret file or folder"
    return None


def blocked_command_reason(command: str) -> str | None:
    segments = split_commands(command)
    for segment in segments:
        problem = _segment_problem(segment)
        if problem:
            return problem
    # PowerShell pipelines: a recursive listing piped into a reader reads every file, .env too
    programs = [program_and_args(tokenize(s)) for s in segments]
    recursive_listing = any(
        prog in {"get-childitem", "gci", "ls", "dir"}
        and any(re.fullmatch(r"-r(?:ec\w*)?", a, re.I) for a in args)
        for prog, args in programs
    )
    if recursive_listing and any(prog in _READERS for prog, _ in programs):
        return "recursive read of every file (it would read .env)"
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
    if path and (is_sensitive_target(path) if tool == "Grep" else is_sensitive_path(path)):
        return f"Blocked: '{path}' is a secret/sensitive path. Secrets stay out of agent context."
    if tool == "Grep" and glob_targets_secrets(str(tool_input.get("glob", ""))):
        return "Blocked: this Grep glob targets secret files. Secrets stay out of agent context."
    if tool in WRITE_TOOLS:
        if ".git" in _name_and_parents(path)[1]:
            return "Blocked: editing git internals (.git/) is not allowed."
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
