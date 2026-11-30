# Agent Review Log

> Stub. Role 2 Task 2.6 fills in the review protocol. Each role appends **real** entries as defects
> are caught. Never fabricate entries.

| Entry ID | Owner Role | Task / PR | What the Agent Proposed | Defect / Risk Caught | Action Taken (Refused / Revised) | Guardrail / Test Added |
|---|---|---|---|---|---|---|

## Role 1 — Domain, Schemas, Data & Pitch
[PENDING ROLE 1 INPUT]

## Role 2 — Repair Engine, Config & Agent Governance

| Entry ID | Owner Role | Task / PR | What the Agent Proposed | Defect / Risk Caught | Action Taken (Refused / Revised) | Guardrail / Test Added |
|---|---|---|---|---|---|---|
| R2-001 | Role 2 | Task 2.1 | Hook scripts and guardrail verifier as first drafted | `ruff check .` failed with 34 errors (E501 long lines; S603/S607 subprocess warnings), caught by running the CLAUDE.md "before done" commands, not by reading the code | Revised: reformatted with `ruff format`. S603/S607 ignored **only** for `.claude/hooks/**` and `scripts/**` (fixed executables, repo-controlled args), with a comment in `pyproject.toml`; `src/` stays strict | `.githooks/pre-commit` and `post_edit_check.py` run ruff; CI ruff step (Task 4.2) |
| R2-002 | Role 2 | Task 2.1 | Deny rule `Read(./.env.*)` to block all env files | Claude Code deny rules override allow rules, so this would also have blocked `.env.example`, which Role 4 (Task 4.1) must create and edit | Revised: deny explicit env filenames, and `secret_guard.py` allow-lists `.env.example` by name | `tests/test_agent_guardrails.py::test_secret_guard[allow Read .env.example]` |
| R2-003 | Role 2 | Task 2.1 | Guardrail tests with literal fake credentials (AWS key, GitHub token, PEM header) | The test file itself would trip the secret scanner in pre-commit and CI, pushing someone to weaken the scanner or add a blanket exclusion | Revised: credential-shaped strings are assembled at runtime in `scripts/verify_agent_guardrails.py` | Pre-commit run on the staged Task 2.1 change set passes clean, and a staged fake credential is blocked (exit 1) |

**Known limitations (Task 2.1):** The Bash patterns in `secret_guard.py` are a backstop, not a sandbox:
an obfuscated command could get past them. The "push to main" pattern also matches branch names
that contain the word `main` (for example `fix/main-menu`); use different branch names. GitHub branch
protection is the real control.

## Role 3 — MCP Gateway, Idempotency, API & UI
[PENDING ROLE 3 INPUT]

## Role 4 — CI Gate, Security, Deploy & Rollback
[PENDING ROLE 4 INPUT]

## Residual Risks & Explicit System Refusals
[PENDING]
