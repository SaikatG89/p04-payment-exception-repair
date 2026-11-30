# Solution Design — Payment Exception Repair Workflow (Project 04)

Owner: Role 1 (contracts and design). Implementers: Role 2 (engine, config, baseline), Role 3 (MCP gateway, idempotency, API, console), Role 4 (CI, security, deployment).
Governing documents: [BRD](brd.md) · [ADR 001](adr/001-config-driven-rules-over-prompts.md) · [ADR 002](adr/002-idempotency-and-dual-approval-boundaries.md) · [ADR 003](adr/003-ci-evaluation-gate-and-rollback-strategy.md) · [Evaluation spec](eval-spec.md).

Synthetic data only. Every identifier, name, bank code and account in this document is fictional.

## 1. Context

A rejected payment message arrives with one reason code. The workflow classifies it, proposes a deterministic repair from versioned configuration, checks the proposal against mock reference data, and then either submits it (straight-through), holds it for a second person (dual approval), or declares it unrepairable. Every outcome is audited. Resubmission is idempotent.

## 2. Component boundaries

```mermaid
flowchart LR
    subgraph Inputs
        R[(Rejected payments<br/>JSON per payment_exception schema)]
        CFG[(config/repair_rules.yaml<br/>config/approval_thresholds.yaml)]
        REF[(Reference data<br/>ref_banks · ref_accounts · ref_customers)]
    end

    subgraph Engine [Role 2 · src/engine]
        CLS[classifier.py<br/>schema + code classification]
        RS[reference_store.py<br/>verified lookups, NOT_FOUND / AMBIGUOUS]
        RE[repair_engine.py<br/>deterministic rules, post-validation]
        RT[router.py<br/>routing + escalation reasons]
        ORC[orchestrator.py<br/>only place idempotency_key is computed]
    end

    subgraph Gateway [Role 3 · src/mcp_gateway and src/api]
        MCP[server.py<br/>typed MCP tools + scope checks]
        AUTH[auth.py<br/>scoped tokens from environment]
        IDEM[(idempotency.py<br/>SQLite BEGIN IMMEDIATE)]
        LED[(Mock clearing ledger<br/>data/submitted_ledger.db)]
        API[app.py FastAPI<br/>four-eyes approval]
        UI[ui/ operations console]
    end

    subgraph Assurance [Role 4 and Role 1]
        EVAL[scripts/evaluate.py<br/>gates from eval-spec]
        CI[.github/workflows/ci.yml<br/>merge gate]
        AUD[(audit_event log<br/>logs/mcp_tool_audit.jsonl)]
    end

    R --> CLS --> RE
    CFG --> RE
    REF --> RS --> RE
    RE --> RT --> ORC
    ORC --> API
    API --> MCP
    AUTH --> MCP
    MCP --> IDEM --> LED
    MCP --> AUD
    API --> AUD
    UI --> API
    EVAL --> CI
    R --> EVAL
```

### 2.1 Boundary rules

| Boundary | Rule | Why |
|---|---|---|
| Engine → Gateway | The engine returns a `repair_proposal`. It never calls a submission endpoint. | Only the gateway can move money, so only the gateway enforces scope and approval. |
| API → Gateway | The API passes the orchestrator's `idempotency_key` through unchanged. | ADR 002. Regenerating the key would break duplicate protection. |
| Gateway → Ledger | Every write goes through `IdempotencyStore.acquire_or_replay` first. | AC-12. |
| Gateway → Config | `submit_repaired_payment` re-checks thresholds and beneficiary changes against config. It does not trust the caller's flags. | Defence in depth (ADR 002). |
| Anything → Logs | Only `audit_event`-shaped records are written. No free text, no raw account numbers. | AC-14. |
| Prompt text → Repair | No repair logic lives in any prompt, skill or instruction file. | AC-03, ADR 001. |

## 3. Data contracts

The three contracts are locked in `schemas/`. Each one has `additionalProperties: false` and a pinned `contract_version`. A change to a contract is a breaking change and needs a version bump plus approval from all four members.

| Contract | File | Produced by | Consumed by |
|---|---|---|---|
| `RejectedPayment` | `schemas/payment_exception.schema.json` | Upstream operations system (mock) | Classifier, eval generator |
| `RepairProposal` | `schemas/repair_proposal.schema.json` | Engine (`orchestrator.py`) | API, MCP gateway, UI, eval |
| `AuditEvent` | `schemas/audit_event.schema.json` | Engine, gateway, API | Log store, CI log scan, audit officer |

Two design choices make the contracts harder to break:

1. **Repair scope is in the schema.** `field_diffs[].field` is an enum of the five beneficiary fields. A repair to `amount`, `currency`, `value_date`, `debtor` or `payment_id` cannot validate.
2. **Money is a string.** `amount` is a decimal string matched by a regular expression. Minor-unit precision per currency is checked by the engine, because a JSON schema cannot know that JPY has no decimal places.

## 4. Sequence flows

### 4.1 Straight-through repair (AC-05, AC-09 equality, AC-11, AC-12)

```mermaid
sequenceDiagram
    autonumber
    participant Ops as Ingest (API)
    participant Eng as Engine
    participant Ref as Reference store
    participant Orc as Orchestrator
    participant MCP as MCP gateway
    participant Idem as Idempotency store
    participant Led as Ledger
    participant Aud as Audit log

    Ops->>Eng: RejectedPayment (AC01, USD 10000.00)
    Eng->>Eng: validate schema, classify code
    Eng->>Ref: verified lookup (IBAN normalise rule)
    Ref-->>Eng: verified value, single match
    Eng->>Eng: field diff = NORMALISATION only
    Eng->>Eng: amount == threshold, not above, so STRAIGHT_THROUGH_READY
    Eng->>Orc: RepairDecision
    Orc->>Orc: idempotency_key = sha256(canonical JSON)
    Orc->>MCP: submit_repaired_payment(key, payload, approval_record_id=None)
    MCP->>MCP: check scope payments:submit
    MCP->>MCP: re-check threshold and beneficiary (none)
    MCP->>Idem: acquire_or_replay(key, payload_hash)
    Idem-->>MCP: NEW
    MCP->>Led: insert row (one per key)
    MCP->>Idem: complete(submission_id, status 200)
    MCP->>Aud: MCP_TOOL_CALL SUCCESS (masked account)
    MCP-->>Ops: submission_id
```

### 4.2 Dual-approval escalation (AC-09, AC-10, AC-13)

```mermaid
sequenceDiagram
    autonumber
    participant Eng as Engine
    participant Orc as Orchestrator
    participant MCP as MCP gateway
    participant API as FastAPI
    participant Appr as Second-person approver
    participant Idem as Idempotency store
    participant Aud as Audit log

    Eng->>Orc: RepairDecision PENDING_SECOND_PERSON_APPROVAL (BE04 address fill, beneficiary change)
    Orc->>MCP: queue_second_person_approval(payment, diffs, rule, escalation_reasons, key)
    MCP->>Aud: MCP_TOOL_CALL SUCCESS
    MCP-->>API: case stored as PENDING_SECOND_PERSON_APPROVAL
    Appr->>API: POST /approve (approver_id, reason)
    alt approver_id == initiator_id or approver_id == "system"
        API-->>Appr: 403 FOUR_EYES_VIOLATION
        API->>Aud: HUMAN_APPROVAL DENIED SELF_APPROVAL_DENIED
    else valid second person
        API->>API: record signed approval, approval_record_id
        API->>MCP: submit_repaired_payment(original key, payload, approval_record_id)
        MCP->>MCP: verify approval_record_id is valid and matches payment
        MCP->>Idem: acquire_or_replay(key, payload_hash)
        Idem-->>MCP: NEW
        MCP-->>API: submission_id
        API->>Aud: HUMAN_APPROVAL SUCCESS
        API-->>Appr: APPROVED_SUBMITTED
    end
    Note over MCP: Calling submit without approval_record_id returns REJECTED (AC-13)
```

### 4.3 Unrepairable refusal (AC-07, AC-08)

```mermaid
sequenceDiagram
    autonumber
    participant Ops as Ingest (API)
    participant Eng as Engine
    participant Ref as Reference store
    participant Aud as Audit log

    Ops->>Eng: RejectedPayment (RC01, clearing code shared by two banks)
    Eng->>Ref: lookup bank by clearing code and country
    Ref-->>Eng: AMBIGUOUS_MATCH (2 verified records)
    Eng->>Eng: stop, no guess
    Eng-->>Ops: RepairProposal status UNREPAIRABLE, reason AMBIGUOUS_REFERENCE_MATCH
    Eng->>Aud: ENGINE_DECISION SUCCESS detail AMBIGUOUS_REFERENCE_MATCH
    Note over Eng: No idempotency key, no MCP call, no ledger row
```

### 4.4 Forced-retry idempotency (AC-11, AC-12)

```mermaid
sequenceDiagram
    autonumber
    participant Probe as Retry probe / UI button
    participant API as FastAPI /retry
    participant MCP as MCP submit
    participant Idem as Idempotency store
    participant Led as Ledger

    Probe->>API: retry #1 (same key, same payload)
    API->>MCP: submit_repaired_payment(key)
    MCP->>Idem: acquire_or_replay(key, hash)
    Idem-->>MCP: COMPLETED, replay receipt
    MCP-->>API: submission_id X (no ledger write)
    Probe->>API: retry #2 .. #N
    Note over Probe,Led: Ledger rows for key = 1, every submission_id = X
    Probe->>API: retry with tampered payload, same key
    API->>MCP: submit_repaired_payment(key, different payload)
    MCP->>Idem: acquire_or_replay(key, different hash)
    Idem-->>MCP: IdempotencyConflictError
    MCP-->>API: 409 Conflict, no ledger write
```

## 5. Data model

All persistent state is SQLite. No external database service is needed, so a fresh clone runs without one.

| Store | Table | Key | Notes |
|---|---|---|---|
| Case store (`src/api/store.py`) | `cases` | `payment_id` | Original payload, proposal, state, timestamps. State enum: `AUTO_REPAIRED`, `PENDING_SECOND_PERSON_APPROVAL`, `APPROVED_SUBMITTED`, `REJECTED_MANUAL`, `UNREPAIRABLE`. |
| Case store | `approvals` | `approval_record_id` | Approver ID, initiator ID, reason, timestamp. Immutable once written. |
| Idempotency store (`src/mcp_gateway/idempotency.py`) | `idempotency_receipts` | `idempotency_key` (PRIMARY KEY) | `payload_hash`, `state` (`IN_PROGRESS`, `COMPLETED`, `FAILED_RETRYABLE`), `submission_id`, `payment_id`, `status_code`, `response_body`, `submitted_at`. |
| Mock clearing ledger (`data/submitted_ledger.db`) | `ledger` | `submission_id` | One row per accepted submission. `idempotency_key` is indexed. The duplicate check counts rows per key. |
| Audit log (`logs/mcp_tool_audit.jsonl`) | append-only JSONL | `event_id` | One `audit_event` per line. |

State transitions for a case:

```
UNREPAIRABLE                       (terminal)
AUTO_REPAIRED                      (terminal; submitted once)
PENDING_SECOND_PERSON_APPROVAL -> APPROVED_SUBMITTED   (terminal)
                               -> REJECTED_MANUAL      (terminal)
```

## 6. Config and hashing

- `config/repair_rules.yaml` holds the rules. Each rule has an ID, a version, the rejection code it applies to, required inputs, the reference source, transformation steps, preconditions, and `unrepairable_when` conditions.
- `config/approval_thresholds.yaml` holds per-currency thresholds, supported currencies, and the beneficiary field list.
- `config_hash` is the SHA-256 of the canonical JSON of both files as loaded, after parsing. Comments and whitespace do not change it. Any value change does.
- Canonical JSON means `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)`, encoded as UTF-8.
- The config is loaded and validated once at start-up. A malformed or ambiguous rule stops the process (`config_loader.py`).

## 7. Idempotency key

```
idempotency_key = sha256(canonical_json({
    "payment_id":       ...,
    "rule_id":          ...,
    "rule_version":     ...,
    "config_hash":      ...,
    "repaired_payload": { ...full repaired payment... }
}))
```

- Computed only in `src/engine/orchestrator.py`.
- The API and MCP layers pass the key through and never regenerate it.
- Reusing a key with a different payload hash raises `IdempotencyConflictError` (HTTP 409).
- `payload_hash` is the SHA-256 of the canonical JSON of the submitted payload.

This key replaces the Master Playbook's `repair:{payment_id}:{config_version}` format, which is not content-addressed. The team conventions record that decision.

## 8. MCP tool interface

The signatures below follow the Role 3 guide, which is the source of truth for the gateway.

| Tool | Scope | Inputs (abridged) | Output |
|---|---|---|---|
| `lookup_reference_data` | `payments:read` | `query_type`, `lookup_key` | Verified record or `NOT_FOUND` / `AMBIGUOUS_MATCH` |
| `queue_second_person_approval` | `payments:queue_approval` | `payment_id`, `original_payload`, `proposed_payload`, `field_diffs`, `rule_id`, `rule_version`, `escalation_reasons`, `idempotency_key` | Case queued |
| `submit_repaired_payment` | `payments:submit` | `idempotency_key`, `payment_id`, `original_payload`, `repaired_payload`, `rule_id`, `rule_version`, `config_hash`, `approval_record_id` or null | `submission_id` and status code |

Every tool input model uses Pydantic v2 with `extra="forbid"`. Every call writes an audit event with `tool_name`, `required_scope` and `outcome`.

## 9. Failure modes

| # | Failure | Detection | Behaviour | Test |
|---|---|---|---|---|
| F-1 | Malformed input | Schema validation | `UNREPAIRABLE` / `MALFORMED_PAYLOAD`, failing paths listed | AC-02 |
| F-2 | Reference lookup returns no verified match | `reference_store` | `UNREPAIRABLE` / `REFERENCE_NOT_FOUND` | AC-07 |
| F-3 | Reference lookup returns several matches | `reference_store` | `UNREPAIRABLE` / `AMBIGUOUS_REFERENCE_MATCH` | AC-07 |
| F-4 | Proposed IBAN fails Mod-97 or country layout after repair | Post-validation | `UNREPAIRABLE` / `POST_VALIDATION_FAILED`, never submitted | AC-07 |
| F-5 | Config file malformed or a rule is ambiguous | Start-up validation | Process exits non-zero before serving | Role 2 config tests |
| F-6 | Forced retry storm | Idempotency store | One ledger row per key; replays return the original receipt | AC-12 |
| F-7 | Process crash mid-submission (`IN_PROGRESS`) | Receipt in `IN_PROGRESS` on restart | Retry returns `IdempotencyInFlightError` until the receipt is resolved; a `FAILED_RETRYABLE` receipt may be retried with the same key | Role 3 idempotency tests |
| F-8 | Approver is the initiator or `system` | API four-eyes check | 403, audit `SELF_APPROVAL_DENIED` | AC-13 |
| F-9 | Caller omits `approval_record_id` for a pending case | MCP boundary | Rejected, audit `APPROVAL_RECORD_REQUIRED` | AC-13 |
| F-10 | Caller holds a read-only token and calls a write tool | MCP scope check | Denied, audit `SCOPE_DENIED` | AC-13 |
| F-11 | Bad release deployed | Health probe / smoke test fails | Rollback to last known-good tag (ADR 003) | Role 4 rollback drill |

## 10. Security and PII boundaries

| Boundary | Control |
|---|---|
| Input data | Synthetic only (BRD §2.4). The generator scans its output for real-looking patterns. |
| Secrets | Scoped tokens are read from environment variables. Nothing is hard-coded. Missing variables fail closed outside tests. |
| Logs and audit | `audit_event` has no free-text field. Account identifiers are masked to four characters. Explanations are machine codes. |
| Agent context | `.claude/settings.json` denies reading `.env*` and secret files (Role 2 and Role 4 to confirm). |
| Least privilege | Three scopes: `payments:read`, `payments:queue_approval`, `payments:submit`. A read-only token cannot write. |
| Dual control | Approval and submission are separate tool calls. The second one re-verifies the approval record. |

## 11. Non-functional targets

| Target | Value | Source |
|---|---|---|
| Determinism | Byte-identical proposals for identical inputs | AC-04 |
| API p95 latency | Measured and reported; no gate value set until a baseline exists | Role 3 |
| Retry probe runtime | Under 15 seconds, isolated temporary database | Role 3 Task 3.5 |
| Blocked-merge demo runtime | Under 15 seconds | Role 4 Task 4.3 |
| Start-up | Config and reference data loaded once | Assumption A-7 |

## 12. Open items

| # | Item | Owner | Status |
|---|---|---|---|
| 1 | Confirm the beneficiary field list (A-1) | Role 1 with Role 2 | Open |
| 2 | Confirm threshold values match `config/approval_thresholds.yaml` | Role 2 | Open until 2.2 lands |
| 3 | Confirm the rule IDs in eval-spec §3 match `config/repair_rules.yaml` | Role 2 | Open until 2.2 lands |
| 4 | Confirm `.claude/settings.json` deny rules cover `.env*` | Role 2 and Role 4 | Open |
