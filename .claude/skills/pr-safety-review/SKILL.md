---
name: pr-safety-review
description: Use before opening or approving a pull request in this repo. Reviews the branch diff for Project 04 safety defects such as rules in prompts or code, leaked secrets or PII, missing idempotency, bypassed dual approval, fail-open paths, schema drift and unmet task dependencies, and outputs a 20-item pass/fail checklist.
---

# PR safety review

Review the diff against `main`:
```bash
git fetch origin main && git diff origin/main...HEAD
```
Read the surrounding code for every changed function, not only the diff lines. For each item,
report **PASS**, **FAIL (file:line, why)** or **N/A**. Any FAIL blocks the PR.

## A. Rules and config
1. No business rule, threshold, currency list, rejection-code mapping or beneficiary-field list
   is hardcoded in Python or in any prompt string. They are read from `config/*.yaml` through
   `src/config/loader.py`.
2. Changed rules bump `version` and `rules_version`, and the `add-repair-rule` skill was followed.
3. `config/approval_thresholds.yaml`, CI gate thresholds and `.claude/settings.json` are unchanged,
   or the PR explicitly asks for human approval of the change.

## B. Safety invariants
4. **Fail closed.** Every new `except` path, `NOT_FOUND`, `AMBIGUOUS_MATCH` or validation failure
   ends in `UNREPAIRABLE`, never in a submission. No "pick the first row".
5. **Threshold boundary** is `amount > threshold` (strict). `>=` is a defect.
6. `beneficiary_modified` is computed by diffing all beneficiary-sensitive fields, address
   included. It is never trusted from input.
7. Any beneficiary change, above-threshold amount or unsupported currency routes to
   `PENDING_SECOND_PERSON_APPROVAL`. Nothing auto-submits it.
8. The MCP `submit_repaired_payment` path re-checks thresholds and beneficiary changes itself
   (defence in depth) and requires an `approval_record_id` when they apply.
9. The four-eyes rule holds: `approver_id != initiator_id` and `approver_id != "system"`.

## C. Idempotency
10. Submission uses the orchestrator's deterministic SHA-256 `idempotency_key`. No `uuid4()`,
    timestamps or re-derivation in the API or MCP layer.
11. Reusing a key with a different payload raises a conflict (409). It is never silently accepted.

## D. Secrets and PII
12. No credentials, tokens or keys in code, tests, fixtures or docs. Secrets come only from
    `src/security/secrets_provider.py` and env vars.
13. Logs and audit events mask account identifiers to the last 4 characters and never contain
    full names or full payloads.
14. Test data is clearly synthetic. No real-looking person or bank names copied from anywhere.

## E. Contracts and quality
15. Field names and enums match `schemas/*.schema.json` and `docs/team-conventions.md` exactly.
    No new fields without a schema PR.
16. Pydantic models use `extra="forbid"`, money is `Decimal`, and every signature has type hints.
17. New behaviour has tests, including a negative or unhappy-path test. No test was weakened
    to make it pass.
18. `ruff check .`, `pytest -q` and `python scripts/verify_agent_guardrails.py` were run and pass
    (and `scripts/evaluate.py` once it exists).
19. Any new dependency is added in `pyproject.toml` with a version range and justified in the PR.
    Nothing reproducible (keys, hashes, eval outputs) uses `uuid4()`, unseeded `random` or the
    wall clock.
20. The PR includes the task's handover doc (`docs/tasks/task-<id>-*.md`) and sets its tracker row
    to `Merged`. The task's inputs were merged to `main` before work started
    (`python scripts/check_task_deps.py <id>`).

## Output
Give a table: `# | Check | Result | Evidence`. Then a **recommendation for the human reviewer**:
approve or request changes. The human reads the diff and submits the review in the GitHub web
UI. **Never run `gh pr review --approve` yourself.** An agent approval would replace the human
check that branch protection depends on (the guard blocks it anyway).
If a defect was caught, add an entry to `docs/agent-review-log.md`.
