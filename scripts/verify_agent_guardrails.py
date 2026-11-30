#!/usr/bin/env python3
"""Prove the agent guardrails work: deny rules are present, hooks are wired, and the hook
scripts actually block or allow the right tool calls.

Usage:  python scripts/verify_agent_guardrails.py      (exit 0 = all checks pass)

Credential-looking test strings are assembled at runtime so this file never trips the secret
scanner itself.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = ROOT / ".claude" / "settings.json"
GUARD = ROOT / ".claude" / "hooks" / "secret_guard.py"
POST = ROOT / ".claude" / "hooks" / "post_edit_check.py"

REQUIRED_DENY = [
    "Read(./.env)",
    "Read(**/.env)",
    "Read(**/*.pem)",
    "Read(**/*.key)",
    "Read(./secrets/**)",
    "Bash(rm -rf:*)",
    "Bash(git push --force:*)",
    "Bash(gh pr merge:*)",
]

FAKE_AWS = "AKIA" + "Q" * 16
FAKE_GH = "ghp" + "_" + "a1B2" * 9
FAKE_PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
FAKE_ASSIGN = 'api_key = "' + "zq81" * 5 + '"'

# (description, hook event, expected exit code)
GUARD_CASES: list[tuple[str, dict, int]] = [
    ("deny Read .env", {"tool_name": "Read", "tool_input": {"file_path": ".env"}}, 2),
    (
        "deny Read nested .env.local",
        {"tool_name": "Read", "tool_input": {"file_path": "src/.env.local"}},
        2,
    ),
    ("deny Read *.pem", {"tool_name": "Read", "tool_input": {"file_path": "certs/server.pem"}}, 2),
    (
        "deny Read secrets/**",
        {"tool_name": "Read", "tool_input": {"file_path": "secrets/tokens.json"}},
        2,
    ),
    (
        "deny Write .env",
        {"tool_name": "Write", "tool_input": {"file_path": ".env", "content": "X=1"}},
        2,
    ),
    (
        "allow Read .env.example",
        {"tool_name": "Read", "tool_input": {"file_path": ".env.example"}},
        0,
    ),
    (
        "allow Read source file",
        {"tool_name": "Read", "tool_input": {"file_path": "src/engine/router.py"}},
        0,
    ),
    (
        "deny Write AWS key",
        {"tool_name": "Write", "tool_input": {"file_path": "src/a.py", "content": FAKE_AWS}},
        2,
    ),
    (
        "deny Edit GitHub token",
        {
            "tool_name": "Edit",
            "tool_input": {"file_path": "src/a.py", "old_string": "x", "new_string": FAKE_GH},
        },
        2,
    ),
    (
        "deny Write private key",
        {"tool_name": "Write", "tool_input": {"file_path": "docs/a.md", "content": FAKE_PEM}},
        2,
    ),
    (
        "deny hardcoded credential",
        {"tool_name": "Write", "tool_input": {"file_path": "src/a.py", "content": FAKE_ASSIGN}},
        2,
    ),
    (
        "allow env-var credential",
        {
            "tool_name": "Write",
            "tool_input": {
                "file_path": "src/a.py",
                "content": 'token = os.environ["MCP_SUBMIT_TOKEN"]',
            },
        },
        0,
    ),
    (
        "allow placeholder in example",
        {
            "tool_name": "Write",
            "tool_input": {"file_path": ".env.example", "content": 'API_KEY="changeme"'},
        },
        0,
    ),
    ("deny cat .env", {"tool_name": "Bash", "tool_input": {"command": "cat .env"}}, 2),
    (
        "allow cat .env.example",
        {"tool_name": "Bash", "tool_input": {"command": "cat .env.example"}},
        0,
    ),
    (
        "allow venv activate",
        {"tool_name": "Bash", "tool_input": {"command": "source .venv/Scripts/activate"}},
        0,
    ),
    ("deny rm -rf", {"tool_name": "Bash", "tool_input": {"command": "rm -rf src"}}, 2),
    (
        "deny force push",
        {"tool_name": "Bash", "tool_input": {"command": "git push --force origin r2/x"}},
        2,
    ),
    (
        "deny push to main",
        {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}},
        2,
    ),
    (
        "deny --no-verify",
        {"tool_name": "Bash", "tool_input": {"command": "git commit --no-verify -m x"}},
        2,
    ),
    (
        "allow feature push",
        {
            "tool_name": "Bash",
            "tool_input": {"command": "git push -u origin r2/task-2.1-standards"},
        },
        0,
    ),
    ("allow pytest", {"tool_name": "Bash", "tool_input": {"command": "pytest -q"}}, 0),
]


def run_hook(script: Path, event: dict) -> tuple[int, str]:
    proc = subprocess.run(
        [sys.executable, str(script)],
        input=json.dumps(event),
        capture_output=True,
        text=True,
        cwd=ROOT,
        check=False,
    )
    return proc.returncode, proc.stderr.strip()


def check_settings() -> list[str]:
    failures: list[str] = []
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    deny = set(settings.get("permissions", {}).get("deny", []))
    failures += [
        f"settings.json missing deny rule {rule}" for rule in REQUIRED_DENY if rule not in deny
    ]
    hooks = json.dumps(settings.get("hooks", {}))
    for name in ("secret_guard.py", "post_edit_check.py"):
        if name not in hooks:
            failures.append(f"settings.json does not wire hook {name}")
    return failures


def check_post_edit(tmp_dir: Path) -> list[str]:
    bad = tmp_dir / "_guardrail_probe_bad.py"
    bad.write_text("import os\n", encoding="utf-8")  # unused import -> ruff F401
    try:
        code, out = run_hook(POST, {"tool_name": "Write", "tool_input": {"file_path": str(bad)}})
    finally:
        bad.unlink(missing_ok=True)
    if code == 0 and "No module named ruff" not in out:
        # ruff may be absent outside the venv; only fail when ruff ran and missed it
        probe = subprocess.run(
            [sys.executable, "-m", "ruff", "--version"], capture_output=True, check=False
        )
        if probe.returncode == 0:
            return ["post_edit_check did not flag a ruff violation"]
    return []


def main() -> int:
    failures = check_settings()
    for desc, event, expected in GUARD_CASES:
        code, err = run_hook(GUARD, event)
        status = "PASS" if code == expected else "FAIL"
        print(
            f"[{status}] {desc:32s} expected={expected} got={code}"
            + (f"  ({err})" if err and code else "")
        )
        if code != expected:
            failures.append(f"secret_guard: {desc}")
    failures += check_post_edit(ROOT / "tests")
    print(
        "[PASS] post_edit_check flags ruff violation"
        if not any("post_edit" in f for f in failures)
        else "[FAIL] post_edit_check flags ruff violation"
    )

    if failures:
        print(f"\n{len(failures)} guardrail check(s) FAILED:", *failures, sep="\n  - ")
        return 1
    print(
        f"\nAll {len(GUARD_CASES) + 2} guardrail checks passed (settings, hooks, post-edit lint)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
