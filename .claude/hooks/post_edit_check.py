#!/usr/bin/env python3
"""Claude Code PostToolUse hook: lint and validate whatever file the agent just changed.

* ``*.py``           -> ``ruff check <file>``
* ``config/*.yaml``  -> YAML syntax check, then full schema validation through
                        ``python -m src.config.loader --check`` once that module exists (Task 2.2)

On failure, exits 2 so Claude Code shows the output to the agent, which must fix it before
moving on. Tools are run with the project ``.venv`` interpreter when one exists.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def venv_python() -> str:
    for candidate in (ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def check_python(path: Path) -> str | None:
    code, out = run([venv_python(), "-m", "ruff", "check", str(path)])
    if code == 0:
        return None
    if "No module named ruff" in out:
        return None  # venv not set up yet; CI still enforces ruff
    return f"ruff failed on {path.relative_to(ROOT)}:\n{out}"


def check_config(path: Path) -> str | None:
    code, out = run(
        [
            venv_python(),
            "-c",
            "import sys, yaml; yaml.safe_load(open(sys.argv[1], encoding='utf-8'))",
            str(path),
        ]
    )
    if code != 0 and "No module named 'yaml'" not in out:
        return f"Invalid YAML in {path.relative_to(ROOT)}:\n{out}"
    if (ROOT / "src" / "config" / "loader.py").exists():
        code, out = run([venv_python(), "-m", "src.config.loader", "--check"])
        if code != 0:
            return f"Config schema validation failed (src.config.loader --check):\n{out}"
    return None


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except json.JSONDecodeError:
        return 0
    raw = (event.get("tool_input") or {}).get("file_path")
    if not raw:
        return 0
    path = Path(raw)
    if not path.is_absolute():
        path = ROOT / path
    try:
        rel = path.resolve().relative_to(ROOT)
    except ValueError:
        return 0  # outside the repo
    if not path.exists():
        return 0

    problem = None
    if path.suffix == ".py":
        problem = check_python(path)
    elif rel.parts[0] == "config" and path.suffix in {".yaml", ".yml"}:
        problem = check_config(path)

    if problem:
        print(problem, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
