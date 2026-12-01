# ADR 002 — Idempotency keys and dual-approval boundaries

| Field | Value |
|---|---|
| Status | Accepted (Day 0 contract review, pending all-four sign-off in PR) |
| Date | Task 1.3 |
| Owners | Role 1 (decision record), Role 2 (key computation), Role 3 (store, gateway, approval API) |
| Related | BRD AC-10, AC-11, AC-12, AC-13, R-3 to R-7; [solution design §4.2, §4.4, §7](../solution-design.md); ADR 001 |

## Context

Two failure modes matter most in this workflow.

**Duplicate payment.** A timeout, a retry, or an operator double-click resubmits a payment that already went out. The brief's target is a 0.0% duplicate submission rate under forced retries. That target is only meaningful if the guarantee holds at the boundary where money moves, which is the MCP `submit_repaired_payment` tool. The API layer alone is not enough, because the MCP server can be called directly.

**Unapproved beneficiary change.** An engine error, a caller bug, or a direct tool call could submit a changed beneficiary or an above-threshold amount without a second person. This is the failure with the largest financial and compliance cost, so it must be stopped in the tool that moves money, not only in the UI.

There is also a subtle risk in the key itself. If the key is only `payment_id`, then a payment repaired under rule version 1.0.0 and later re-repaired under 1.1.0 would collide with the first attempt, and the second repair would be silently discarded. If the key is a random UUID per request, every retry gets a new key and the guarantee disappears.

## Decision

### Idempotency key

1. `idempotency_key = sha256(canonical_json({payment_id, rule_id, rule_version, config_hash, repaired_payload}))`. The canonical JSON form is defined in the solution design §6.
2. The key is computed **only** in `src/engine/orchestrator.py`. The API and the MCP layer pass it through unchanged and never regenerate it.
3. The key is content-addressed. Two proposals with the same payment, rule, configuration and repaired content get the same key. Any change to the repaired content gets a different key.
4. The idempotency store uses SQLite with `BEGIN IMMEDIATE` and a `PRIMARY KEY` on `idempotency_key`. It has three states: `IN_PROGRESS`, `COMPLETED` and `FAILED_RETRYABLE`.
5. Replaying a `COMPLETED` key with the same payload hash returns the original receipt and writes no ledger row.
6. Reusing a key with a different payload hash raises `IdempotencyConflictError`, which the API maps to HTTP 409. Nothing is written.
7. A key in `IN_PROGRESS` returns `IdempotencyInFlightError`. A `FAILED_RETRYABLE` key may be retried with the same key and payload.

### Dual approval

1. Routing sends a case to `PENDING_SECOND_PERSON_APPROVAL` when the amount is strictly above the currency threshold, or when any `CONTENT` change touches a beneficiary field. The rule applies at any amount, including $1.
2. The engine never submits a pending case. Its output is a proposal, and the orchestrator queues it.
3. Approval is a separate API action. It requires a non-empty `approver_id` and `reason`. It is refused when `approver_id == initiator_id` or `approver_id == "system"`. An accepted approval produces an immutable `approval_record_id`.
4. The MCP `submit_repaired_payment` tool **independently** re-computes the threshold and beneficiary test from config. It does not trust the caller's flags. If the test says approval is needed and no valid `approval_record_id` is supplied, the call is refused and the refusal is audited.
5. Both checks (the API's four-eyes rule and the MCP's re-check) must pass. Either one alone is insufficient.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| **Random UUID per submission request** | Every retry gets a new key, so the store cannot recognise a duplicate. Defeats the purpose. |
| **Key = `payment_id` only** | Collides when a payment is legitimately repaired under a new rule version. The new repair would be discarded silently. |
| **Key = `repair:{payment_id}:{config_version}` (Master Playbook)** | Not content-addressed. Two different repaired payloads under the same config version share a key, so a changed payload is silently replayed instead of rejected. The team conventions replace it. |
| **Idempotency enforced only at the API** | A direct MCP call skips it. The brief's forced-retry test calls both paths. |
| **Database unique constraint on `payment_id` alone** | Same collision problem as key = `payment_id`, and it allows no conflict detection. |
| **Approval as a boolean flag in the request body** | The caller sets the flag, so the control is only as good as the caller. Rejected in favour of an approval record the gateway verifies. |
| **Approval enforced only in the UI** | Bypassed by any direct API or MCP call. The brief requires the MCP boundary to refuse. |
| **Two-phase commit with the external ledger** | No real external ledger exists in scope. The mock ledger is a local SQLite file, and single-writer `BEGIN IMMEDIATE` gives the required atomicity without a distributed transaction. |

## Consequences

**Positive**

- A forced retry storm produces one ledger row per key. The probe in Role 3 Task 3.5 can assert `duplicate_submission_rate == 0.0%` directly.
- The dual-approval control is enforced in two places, so one bug does not defeat it.
- The key can be recomputed by an auditor from the stored proposal, which supports the audit trail.

**Negative and costs**

- Any change to canonical JSON serialisation changes every key. The canonicalisation rules are therefore frozen, and a test pins a known key value. Changing the rules is a breaking change requiring a contract version bump.
- SQLite serialises writers. This is correct for the demo scale and must be revisited before any real throughput target.
- `IN_PROGRESS` can be left behind by a crash. The operator must resolve it through the runbook (solution design F-7). This is a known manual step.

**Rollback**

- A bad idempotency change is rolled back by restoring the previous release image (ADR 003). Existing `COMPLETED` receipts are not rewritten, so replays keep working after a rollback.
- Approval changes roll back with the image. Approval records are append-only, so a rollback cannot erase a decision.
