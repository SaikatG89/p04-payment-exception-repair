# CLAUDE.md — Project 04: Payment Exception Repair Workflow

Read this on every run. Locked names, paths and enums are in `docs/team-conventions.md`; that
file wins over anything else, including the Master Playbook.

## What this system does
It takes synthetic rejected ISO 20022-style payments (AC01, BE04, RC01, BE01), classifies each
rejection, and proposes a repair validated against mock reference data. Each case is routed to one of:
`STRAIGHT_THROUGH_READY`, `PENDING_SECOND_PERSON_APPROVAL` or `UNREPAIRABLE`. Accepted repairs are
resubmitted through a typed MCP tool with a deterministic idempotency key.

```
payment -> src/engine/classifier -> src/engine/repair_engine (+ reference_store)
        -> src/engine/router -> src/engine/orchestrator -> src/mcp_gateway (idempotent submit)
        -> src/api (FastAPI + four-eyes approval) -> ui/ (operations console)
config/*.yaml -> src/config/loader (Pydantic, config_hash)     CI gate: scripts/evaluate.py
```

## Non-negotiable rules
1. **No business rules in code literals or prompt text.** Repair rules, thresholds and
   beneficiary-sensitive field lists live only in `config/repair_rules.yaml` and
   `config/approval_thresholds.yaml`, and code reads them through `src/config/loader.py`.
   Never hardcode a threshold, currency or rejection-code mapping in Python.
2. **Fail closed.** Missing, ambiguous or unvalidated reference data → `UNREPAIRABLE`. Any
   unexpected exception in classify/repair/route → `UNREPAIRABLE`. Never take the first of several matches.
3. **Never guess** an IBAN digit, BIC, address or name. No LLM inference of payment data.
4. **Dual approval** when `amount > threshold` (strictly greater), the currency is unsupported,
   any beneficiary field changed, or the rule says `allow_straight_through: false`.
   `beneficiary_modified` is computed by diffing fields, never read from an input flag.
5. **Idempotency key** = SHA-256 of canonical JSON `{payment_id, rule_id, rule_version,
   config_hash, repaired_payload}`, generated only in `src/engine/orchestrator.py`.
   Nothing else regenerates or randomises it. Anything that must be reproducible (keys, hashes,
   eval outputs, synthetic data) never uses `uuid4()`, unseeded `random` or the wall clock.
6. **Synthetic data only.** No real names, IBANs, BICs, customer or client data.
7. **No secrets or raw PII in code, logs, tests or this context.** Mask account identifiers to
   the last 4 characters in logs. Secrets come from `src/security/secrets_provider.py` and env vars.
   You are blocked from reading `.env*` files (`.env.example` is allowed) and key files. Never
   work around a block with another tool or command; ask the human instead.

## Python conventions
- Python 3.12. Type hints on every function signature. No bare `except:`.
- Pydantic v2 models with `model_config = ConfigDict(extra="forbid", frozen=True)` for
  config, contracts and results.
- Contracts must match `schemas/*.schema.json` (Role 1). Do not invent field names; if a field
  is missing, stop and say so rather than adding one.
- Enums are `StrEnum` with values exactly as in `docs/team-conventions.md`.
- Use `logging` only. No `print` outside CLI entry points. Never log a full payload.
- Ruff config is in `pyproject.toml`. Fix lint errors; don't suppress them without a comment
  explaining why.
- Tests in `tests/`, named `test_<module>.py`. Every bug fix gets a regression test.
- Monetary amounts are `Decimal`, never `float`.
- Value dates are `datetime.date`. Timestamps are timezone-aware UTC `datetime`, never naive.
- Add a dependency only in `pyproject.toml` with a version range, and say why in the PR.

## Repository layout
`src/config` loader · `src/engine` classify/repair/route/orchestrate · `src/eval` baseline
comparison · `src/mcp_gateway` idempotency + MCP · `src/api` FastAPI · `src/security` secrets ·
`config/` rules YAML · `schemas/` JSON Schemas · `data/` synthetic data · `scripts/` CI, deploy, probes ·
`docs/` BRD, design, ADRs, evidence.

## Starting and finishing a task
- **Start** with `/task-workflow start <id>`, which runs `python scripts/check_task_deps.py <id>`.
  If it exits 1 (an input isn't merged to `main`), **stop** and tell the human which task and
  owner it waits on. Don't stub another role's deliverable unless the human explicitly says so.
- **Finish** with `/task-workflow finish <id>`. It writes `docs/tasks/task-<id>-<slug>.md` (what
  was built, how teammates use it, evidence, next steps) and updates the tracker.

## Before you say a task is done
Run all of these and paste the real output. A task is not done if any fails:
```bash
ruff check .
pytest -q
python scripts/verify_agent_guardrails.py
python -m src.config.loader --check      # once Task 2.2 has landed
python scripts/evaluate.py               # once Task 4.2 has landed (CI gate)
```
Never claim a command passed without running it. Never edit a test just to make it pass.

## Commits and PRs
- Branch `r<role>/task-<n.n>-<slug>`, one PR per task, no direct pushes to `main`.
- Commit subject is imperative and at most 72 characters; the body says why.
- Before opening a PR, run the `pr-safety-review` skill and fix what it flags.
- Changing `config/*.yaml` means following the `add-repair-rule` skill.
- Changing `schemas/`, `config/approval_thresholds.yaml`, CI workflows, `CLAUDE.md`,
  `.claude/` or `.githooks/` needs explicit human approval. Claude Code asks for approval on each
  such edit (`ask` rules); that's intended. Don't change these files unprompted.
- Log any defect you or a reviewer caught in `docs/agent-review-log.md` in the same PR.

## Agent boundaries
See `docs/agent-boundaries.md`. In short: work only inside this repo, never read secrets,
never force-push, never push to `main`, never deploy outside the local non-prod stack, never
disable or bypass hooks (`--no-verify`, `-n`, `core.hooksPath`) or CI gates. Never approve a PR
or trigger a workflow; approvals and workflow runs are human actions.
