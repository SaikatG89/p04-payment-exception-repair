"""The task tracker must stay machine-readable, and the dependency gate must block correctly."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_task_deps", ROOT / "scripts" / "check_task_deps.py"
)
deps = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = deps  # dataclasses resolve annotations via sys.modules
_spec.loader.exec_module(deps)

TASKS = deps.parse_tracker((ROOT / "docs" / "tasks" / "README.md").read_text(encoding="utf-8"))


def test_tracker_lists_all_25_tasks() -> None:
    assert len(TASKS) == 25
    assert {t.split(".")[0] for t in TASKS} == {"1", "2", "3", "4"}


def test_tracker_is_consistent() -> None:
    assert deps.validate(TASKS) == []


def test_dependencies_match_the_role_guides() -> None:
    assert TASKS["2.1"].depends_on == ()
    assert set(TASKS["2.2"].depends_on) == {"2.1", "1.1", "1.2"}
    assert set(TASKS["2.3"].depends_on) == {"2.2", "1.2", "1.5"}
    assert set(TASKS["1.5"].depends_on) == {"1.2", "1.4", "2.2"}
    assert set(TASKS["1.7"].depends_on) == set(TASKS) - {"1.7"}


def test_gate_requires_merged_status_and_outputs() -> None:
    task = TASKS["2.2"]
    all_outputs = {
        o for t in TASKS.values() for o in t.outputs if "*" not in o and not o.endswith("/")
    }
    files = all_outputs | {".claude/skills/x/SKILL.md", ".claude/hooks/h.py"}
    merged = {"2.1": "Merged", "1.1": "Merged", "1.2": "Merged"}
    assert all(r["result"] == "OK" for r in deps.dependency_report(task, TASKS, merged, files))
    # Status not Merged on main -> blocked even though files exist (e.g. Day-0 stubs)
    blocked = deps.dependency_report(task, TASKS, {**merged, "1.2": "In progress"}, files)
    assert [r["dep"] for r in blocked if r["result"] == "MISSING"] == ["1.2"]
    # Merged but an output missing on main -> blocked
    no_schema = files - {"schemas/audit_event.schema.json"}
    assert any(
        r["result"] == "MISSING" for r in deps.dependency_report(task, TASKS, merged, no_schema)
    )


def test_folder_outputs_ignore_gitkeep() -> None:
    assert not deps.output_present("ui/", {"ui/.gitkeep"})
    assert deps.output_present("ui/", {"ui/.gitkeep", "ui/index.html"})
    assert deps.output_present("docs/adr/001-*.md", {"docs/adr/001-config-rules.md"})
