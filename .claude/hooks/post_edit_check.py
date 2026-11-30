#!/usr/bin/env python3
"""Claude Code PostToolUse hook: lint and validate whatever file the agent just changed.

* ``*.py``            -> ``ruff check <file>``
* ``config/*.yaml``   -> YAML syntax check, then full validation through
                         ``python -m src.config.loader --check`` once that module exists (Task 2.2)
* ``schemas/*.json``  -> valid JSON and a valid JSON Schema (Draft 2020-12)

On failure it exits 2 so Claude Code shows the output to the agent, which must fix it before
moving on. Tools run with the project ``.venv`` interpreter when one exists. The edit has already
happened by the time this runs, so the hook only advises: its own errors never block anything.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
YAML_CHECK = "import sys, yaml; yaml.safe_load(open(sys.argv[1], encoding='utf-8'))"
SCHEMA_CHECK = (
    "import json, sys; from jsonschema import Draft202012Validator as V; "
    "V.check_schema(json.load(open(sys.argv[1], encoding='utf-8')))"
)


def venv_python() -> str:
    for candidate in (ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv" / "bin" / "python"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def run(args: list[str]) -> tuple[int, str]:
    proc = subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)
    return proc.returncode, (proc.stdout + proc.stderr).strip()


def check_python(path: Path, rel: Path) -> str | None:
    code, out = run([venv_python(), "-m", "ruff", "check", str(path)])
    if code == 0 or "No module named ruff" in out:
        return None  # venv not set up yet; CI still enforces ruff
    return f"ruff failed on {rel}:\n{out}"


def check_config(path: Path, rel: Path) -> str | None:
    code, out = run([venv_python(), "-c", YAML_CHECK, str(path)])
    if code != 0 and "No module named 'yaml'" not in out:
        return f"Invalid YAML in {rel}:\n{out}"
    if (ROOT / "src" / "config" / "loader.py").exists():
        code, out = run([venv_python(), "-m", "src.config.loader", "--check"])
        if code != 0:
            return f"Config validation failed (python -m src.config.loader --check):\n{out}"
    return None


def check_schema(path: Path, rel: Path) -> str | None:
    code, out = run([venv_python(), "-c", SCHEMA_CHECK, str(path)])
    if code != 0 and "No module named 'jsonschema'" not in out:
        return f"Invalid JSON Schema in {rel}:\n{out[-1500:]}"
    return None


def main() -> int:
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", errors="replace"))
        raw = (event.get("tool_input") or {}).get("file_path")
    except (ValueError, AttributeError):
        return 0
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

    top = rel.parts[0] if rel.parts else ""
    problem = None
    if path.suffix == ".py":
        problem = check_python(path, rel)
    elif top == "config" and path.suffix in {".yaml", ".yml"}:
        problem = check_config(path, rel)
    elif top == "schemas" and path.suffix == ".json":
        problem = check_schema(path, rel)

    if problem:
        print(problem, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
