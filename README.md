# Payment Exception Repair Workflow (Project 04)

C5i Claude Coders Capstone — Banking & Financial Services · AI-Powered Automation & Workflows.

> Stub. The full README (architecture diagram, run commands, evidence index) is Role 4 Task 4.6.

## Quick start (skeleton)

```bash
python -m venv .venv
# Windows (Git Bash): source .venv/Scripts/activate   |  macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks          # pre-commit secret, PII and lint checks
python scripts/verify_agent_guardrails.py    # expect "0 failed"
pytest
```

Requires Python 3.12 and Git for Windows (Git Bash). Always start Claude Code from this folder,
otherwise the project guardrails in `.claude/` don't load.

## Team rules

1. Read [docs/team-conventions.md](docs/team-conventions.md) before your first task.
2. Check [docs/tasks/README.md](docs/tasks/README.md) for task status, dependencies and handover docs.
3. Agent permissions and guardrails: [docs/agent-boundaries.md](docs/agent-boundaries.md).
