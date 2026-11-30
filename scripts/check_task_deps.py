#!/usr/bin/env python3
"""Dependency gate: can a task start, given what is merged on main?

Reads the task table in docs/tasks/README.md (dependency graph and key outputs) and checks each
dependency of the requested task against a git ref (default: origin/main, fetched first).
A dependency is satisfied only when BOTH are true on that ref:
  * its tracker row says `Merged` (each task's PR sets its own row, so it flips at merge time)
  * all of its key outputs exist (a directory counts if it holds a file other than .gitkeep)

Usage:  python scripts/check_task_deps.py 2.2 [--ref origin/main] [--no-fetch]
Exit:   0 = ready to start, 1 = blocked (do not start), 2 = usage or tracker error
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACKER = "docs/tasks/README.md"
ROW = re.compile(r"^\|\s*(\d\.\d)\s*\|")
TASK_ID = re.compile(r"\b\d\.\d\b")
VALID_STATUSES = {"Not started", "In progress", "Merged"}


@dataclass(frozen=True)
class Task:
    task_id: str
    owner: str
    title: str
    depends_on: tuple[str, ...]
    outputs: tuple[str, ...]
    status: str


def parse_tracker(text: str) -> dict[str, Task]:
    """Parse the 'All tasks' table.

    Columns: Task | Owner | Title | Depends on | Notes | Key outputs | Status | Handover.
    """
    rows: dict[str, list[str]] = {}
    for line in text.splitlines():
        if ROW.match(line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            rows[cells[0]] = cells
    tasks: dict[str, Task] = {}
    for task_id, cells in rows.items():
        if len(cells) < 7:
            raise ValueError(f"tracker row {task_id} has {len(cells)} columns, expected 8")
        deps_cell = cells[3].replace("*", "")
        if deps_cell.strip().lower() == "all":
            deps = tuple(t for t in rows if t != task_id)
        else:
            deps = tuple(TASK_ID.findall(deps_cell))
        outputs = tuple(re.findall(r"`([^`]+)`", cells[5]))
        tasks[task_id] = Task(task_id, cells[1], cells[2], deps, outputs, cells[6])
    return tasks


def validate(tasks: dict[str, Task]) -> list[str]:
    """Structural problems in the tracker (unknown or self dependencies, cycles, bad statuses)."""
    problems: list[str] = []
    for t in tasks.values():
        problems += [
            f"{t.task_id} depends on unknown task {d}" for d in t.depends_on if d not in tasks
        ]
        if t.task_id in t.depends_on:
            problems.append(f"{t.task_id} depends on itself")
        if not t.outputs:
            problems.append(f"{t.task_id} lists no key outputs")
        if t.status not in VALID_STATUSES:
            problems.append(f"{t.task_id} has unknown status {t.status!r}")
    # Cycle check (ignore the 'all' audit task, which depends on everything by design)
    graph = {
        k: [d for d in v.depends_on if d in tasks]
        for k, v in tasks.items()
        if len(v.depends_on) < len(tasks) - 1
    }
    state: dict[str, int] = {}

    def visit(node: str, path: list[str]) -> None:
        if state.get(node) == 1:
            problems.append("dependency cycle: " + " -> ".join([*path, node]))
            return
        if state.get(node) == 2 or node not in graph:
            return
        state[node] = 1
        for dep in graph[node]:
            visit(dep, [*path, node])
        state[node] = 2

    for node in graph:
        visit(node, [])
    return problems


def output_present(output: str, files: set[str]) -> bool:
    if output.endswith("/"):
        return any(f.startswith(output) and not f.endswith(".gitkeep") for f in files)
    if "*" in output:
        return any(fnmatch.fnmatch(f, output) for f in files)
    return output in files


def dependency_report(
    task: Task, tasks: dict[str, Task], statuses: dict[str, str], files: set[str]
) -> list[dict[str, str]]:
    report = []
    for dep_id in task.depends_on:
        dep = tasks[dep_id]
        present = sum(output_present(o, files) for o in dep.outputs)
        status = statuses.get(dep_id, "Not started")
        ok = status == "Merged" and present == len(dep.outputs)
        report.append(
            {
                "dep": dep_id,
                "owner": dep.owner,
                "title": dep.title,
                "status": status,
                "outputs": f"{present}/{len(dep.outputs)}",
                "result": "OK" if ok else "MISSING",
            }
        )
    return report


def git(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task_id")
    parser.add_argument("--ref", default="origin/main")
    parser.add_argument("--no-fetch", action="store_true")
    args = parser.parse_args(argv)

    local_text = (ROOT / TRACKER).read_text(encoding="utf-8")
    tasks = parse_tracker(local_text)
    problems = validate(tasks)
    if problems:
        print("Tracker is inconsistent; fix docs/tasks/README.md first:", *problems, sep="\n  - ")
        return 2
    if args.task_id not in tasks:
        print(f"Unknown task {args.task_id!r}. Known: {', '.join(sorted(tasks))}")
        return 2

    note = ""
    if not args.no_fetch:
        fetch = git("fetch", "--quiet", "origin")
        note = "fetched" if fetch.returncode == 0 else "FETCH FAILED, using last known copy"
    if git("rev-parse", "--verify", "--quiet", args.ref).returncode != 0:
        print(f"Ref {args.ref} not found. Is the 'origin' remote set up?")
        return 2
    files = set(git("ls-tree", "-r", "--name-only", args.ref).stdout.splitlines())
    ref_tracker = git("show", f"{args.ref}:{TRACKER}")
    statuses = (
        {k: v.status for k, v in parse_tracker(ref_tracker.stdout).items()}
        if ref_tracker.returncode == 0
        else {}
    )

    task = tasks[args.task_id]
    print(f"Task {task.task_id} - {task.title} ({task.owner})")
    print(f"Checked against {args.ref}{f' ({note})' if note else ''}\n")
    report = dependency_report(task, tasks, statuses, files)
    if not report:
        print("No hard dependencies. READY to start.")
        return 0
    print(f"  {'dep':4} {'owner':7} {'status on main':15} {'outputs':8} result")
    for r in report:
        row = f"  {r['dep']:4} {r['owner']:7} {r['status']:15} {r['outputs']:8} {r['result']}"
        print(f"{row}  ({r['title']})")
    missing = [r for r in report if r["result"] != "OK"]
    if not missing:
        print("\nAll inputs are merged. READY to start.")
        return 0

    print(f"\nBLOCKED: {len(missing)} of {len(report)} inputs are not merged to main.")
    print(f"Don't start {task.task_id} yet.")
    ready = [
        t
        for t in tasks.values()
        if statuses.get(t.task_id, "Not started") != "Merged"
        and all(r["result"] == "OK" for r in dependency_report(t, tasks, statuses, files))
    ]
    if ready:
        print("Tasks that could start now: " + ", ".join(f"{t.task_id} ({t.owner})" for t in ready))
    return 1


if __name__ == "__main__":
    sys.exit(main())
