# Business Requirements Document — Payment Exception Repair Workflow (Project 04)

| Field | Value |
|---|---|
| Owner | Role 1 — Domain, Governance, Data & Pitch Lead |
| Status | v1.0 — baseline for Task 1.1. Changes after this point go through a PR approved by all four members. |
| Scope | C5i Claude Coders capstone. Banking & Financial Services · AI-Powered Automation & Workflows. |
| Data | Synthetic only. No real customer, bank, IBAN, BIC, PII/PHI, or C5i/client data anywhere in this repository. |

## 1. Business problem

Payments that fail validation at the clearing or receiving bank come back as rejections with a coded reason.
Today these land in a manual repair queue. An operator reads the rejection, looks up the correct data by hand,
edits the payment and resubmits it, all against cut-off times. Every case is worked from scratch, even though
the rejection codes are standardised and the fixes follow written rules.

### 1.1 Operational stakeholders

| Stakeholder | Role in the workflow | What they need from the system |
|---|---|---|
| Payments operations analyst | Works the exception queue; reviews what the system proposed | Clear proposed repair, the rule that produced it, and what changed |
| Second-person approver | Approves any repair above threshold or any beneficiary change | A complete, unambiguous case with the exact field diffs and the escalation reason |
| Compliance / audit officer | Reviews the decision trail after the fact | Immutable, schema-valid audit events for every engine decision, tool call and human action |
| Platform / SRE (Role 4) | Runs the CI gate, deploys, rolls back | Machine-checkable gates and health probes |

### 1.2 Cost of the status quo

The brief's own framing is the baseline. Each cost below is a qualitative statement. Quantified values are
**not** asserted here, because no measured baseline exists yet. Task 1.4 and the evaluation report will supply
measured figures or leave them marked as unmeasured.

| Cost | Mechanism | Measured? |
|---|---|---|
| Missed cut-off and value date | A payment left in the queue misses its value date; the bank carries the cost | No — to be measured against the manual queue |
| Misdirected funds | A payment repaired wrongly reaches the wrong party | No — the system's target is zero wrong repairs |
| Duplicate payment | A retried resubmission sends the same payment twice | No — target is zero duplicates under forced retries |
| Manual rework | Each case is worked from scratch | No — handling time per case must come from the client team |

## 2. Scope

### 2.1 In scope

1. Ingest rejected payment messages in a structured, ISO 20022-style JSON form (schema: `schemas/payment_exception.schema.json`).
2. Classify each rejection into a canonical category. In-scope codes are listed in §2.3.
3. Propose a deterministic repair for in-scope cases. Every repair is driven by version-controlled configuration (`config/repair_rules.yaml`, `config/approval_thresholds.yaml`), never by prompt text.
4. Validate every proposed repair against mock reference data (bank directory, account-format rules, customer master).
5. Declare a case `UNREPAIRABLE` with an explicit reason whenever the required data is missing or ambiguous.
6. Route each proposal to one of three outcomes: straight-through, second-person approval, or unrepairable (§4).
7. Resubmit approved repairs through a typed MCP tool that carries an idempotency key, so a retry cannot send a payment twice.
8. Record an audit event for every engine decision, MCP tool call and human approval or rejection.
9. Gate merges in CI on a labelled evaluation set, using the formulas in `docs/eval-spec.md`.

### 2.2 Explicit non-goals

- No real payment submission to any network, bank or clearing system. The clearing ledger is a mock (SQLite).
- No LLM, prompt, or model inference in the repair path. Repair execution is 100% deterministic.
- No free-text or generative explanation of a repair. Explanations are built from rule IDs and field diffs.
- No automatic correction of an amount, currency, value date, debtor, or payment purpose. These are never repaired.
- No handling of rejection codes outside §2.3. They are declared `UNREPAIRABLE` and left to a human.
- No production deployment. The target is a non-production environment with health probes and rollback.
- No real-time integration with a core banking system. Reference data is loaded from mock files.
- No authentication against a real identity provider. Scoped tokens are injected from the environment.

### 2.3 In-scope rejection codes

| Code | Meaning (ISO 20022-style) | Repair family |
|---|---|---|
| `AC01` | Incorrect account number or invalid IBAN format | Normalise, or rebuild the IBAN from the verified customer master |
| `BE04` | Missing creditor address | Complete the address from the verified customer master |
| `RC01` | Invalid or missing BIC | Enrich the BIC from a unique clearing-code match in the bank directory |
| `BE01` | Beneficiary name does not match the account | Replace the name with the verified holder name from the customer master |

Any other code is `UNREPAIRABLE` with reason `UNSUPPORTED_REJECTION_CODE`.

### 2.4 Synthetic data rules

1. All names, addresses, bank names, BICs, IBANs, customer IDs and payment IDs are fictional.
2. Bank codes and BICs use the reserved prefix `SYN` (for example `SYNBGB2L`). They are not registered BICs.
3. IBANs use the correct country layout and a valid ISO 7064 Mod-97 check digit, but the bank code inside each is synthetic. Invalid-check-digit test cases are constructed by altering a valid IBAN.
4. Customer IDs use the pattern `CUST-######`. Payment IDs use `PAY-########`. Neither is a real identifier.
5. The generator validates every record against the schemas and scans for real-looking IBAN, BIC, email and phone patterns. Any match outside the synthetic allow-list fails the build.
6. No real person or organisation names are used, including C5i or Ambilio names.

### 2.5 What the system deliberately refuses to do

| # | Refusal | Enforced by |
|---|---|---|
| R-1 | Guess a value when a reference lookup returns `REFERENCE_NOT_FOUND`, `AMBIGUOUS_REFERENCE_MATCH`, or a duplicate name trap | AC-07 |
| R-2 | Repair an amount, currency, value date, debtor or payment purpose | AC-03, schema |
| R-3 | Auto-submit any beneficiary change, however small (including a $1 payment) | AC-10 |
| R-4 | Auto-submit any payment above the per-currency threshold | AC-09 |
| R-5 | Submit a payment without a valid `approval_record_id` when routing requires one | AC-13 |
| R-6 | Submit a second payment for an idempotency key it has already completed | AC-12 |
| R-7 | Let an approver approve their own case (`approver_id == initiator_id`) | AC-13 |
| R-8 | Fill in a partial address from guesswork | AC-07 |
| R-9 | Write raw account numbers, IBANs or full names to logs | AC-14 |
| R-10 | Pass a repair rule through a prompt | AC-03 |

## 3. Definitions

| Term | Definition |
|---|---|
| Rejected payment | An input record that conforms to `payment_exception.schema.json`. |
| Repair proposal | The engine's output for one rejected payment. It conforms to `repair_proposal.schema.json`. |
| Field diff | One entry per field the engine changes. Each diff has a `change_kind` of `NORMALISATION` or `CONTENT`. |
| `NORMALISATION` change | A change that leaves the canonical value identical. Examples: removing spaces from an IBAN, changing its letter case, or collapsing whitespace in a name. |
| `CONTENT` change | A change to the canonical value. |
| Beneficiary field | `creditor_name`, `creditor_account`, `creditor_iban`, `creditor_bic`, `creditor_address`. Any `CONTENT` change to one of these is a beneficiary modification. |
| Threshold | The per-currency amount in `config/approval_thresholds.yaml`. Comparison is exact decimal comparison. |
| Verified reference | A customer-master or bank-directory record with status `VERIFIED`. Unverified or incomplete records are not used for repair. |
| Canonical JSON | `json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)` encoded as UTF-8. Defined in the solution design §6. |
| Idempotency key | `sha256` of the canonical JSON of `{payment_id, rule_id, rule_version, config_hash, repaired_payload}`. Defined in the solution design §7. |
| Ledger | The mock clearing ledger (`data/submitted_ledger.db`). A row per submission. |

## 4. Routing outcomes

Exactly one routing outcome applies to each case, in this order:

1. If the case is `UNREPAIRABLE` (§5), routing is `UNREPAIRABLE`.
2. Else, if any field diff is a `CONTENT` change to a beneficiary field, or the amount is strictly greater than the threshold for its currency, routing is `PENDING_SECOND_PERSON_APPROVAL`.
3. Else, routing is `STRAIGHT_THROUGH_READY`.

An amount exactly equal to the threshold is **not** above it, so it is straight-through unless rule 2 applies for another reason.

Each escalation reason is recorded: `AMOUNT_ABOVE_THRESHOLD` and `BENEFICIARY_MODIFIED`. Both can apply to one case.

## 5. Unrepairable declaration

A case is `UNREPAIRABLE` when any of the following holds. The engine records exactly one reason, in this order of precedence:

| Reason | Condition |
|---|---|
| `MALFORMED_PAYLOAD` | The input fails schema validation, or has a decimal amount with more places than its currency allows (A-4). A well-formed IBAN with a wrong check digit is **not** malformed; it is a repair question. |
| `UNSUPPORTED_REJECTION_CODE` | The code is not in §2.3. |
| `UNSUPPORTED_CURRENCY` | The currency has no threshold entry. |
| `REFERENCE_NOT_FOUND` | The lookup key matches no **verified** record. This includes a customer ID absent from the customer master, a clearing code absent from the bank directory, and a match only against unverified records. |
| `AMBIGUOUS_REFERENCE_MATCH` | The lookup matches more than one verified record. |
| `MISSING_DATA_IN_MESSAGE_AND_REFERENCE` | A verified record **exists** for the lookup key, but it does not contain the field the rule needs, and the message does not supply it either. |
| `POST_VALIDATION_FAILED` | The proposed repair does not change the defect the rejection reports, or the repaired values fail the account-format or bank-directory check. Examples: a BE04 whose message already has a complete address; a BE01 whose name differs only by letter case. |

`REFERENCE_NOT_FOUND` is checked before `MISSING_DATA_IN_MESSAGE_AND_REFERENCE`. A missing record is therefore never reported as missing data inside a record that does not exist.

## 6. Acceptance criteria

Each criterion is written in Given / When / Then form. Each has a measurable pass/fail threshold. The **Eval** column names the metric in `docs/eval-spec.md` that measures it. The **Test** column names the file that will test it. Those files are created in later tasks.

**AC-01 — Classification.**
Given a rejected payment with an in-scope code (`AC01`, `BE04`, `RC01`, `BE01`),
When the classifier runs,
Then it returns the expected category for that case.
Threshold: classification accuracy = 100.0% on the labelled set.
Eval: `classification_accuracy`. Test: `tests/test_schemas.py`, Role 2 classifier tests.

**AC-02 — Malformed input is diagnosed, not crashed.**
Given a payload that fails schema validation (missing field, unknown field, wrong JSON type, or a pattern violation such as a non-decimal amount or a bad payment ID), or an amount with more decimal places than its currency allows,
When it is ingested,
Then the engine returns `UNREPAIRABLE` with reason `MALFORMED_PAYLOAD`, lists the failing paths, and raises no unhandled exception.
A well-formed IBAN with an invalid check digit is not malformed. It is handled under AC-05 to AC-07.
Threshold: 100% of malformed cases in the labelled set.
Eval: `unrepairable_recall` (malformed cases are included in the unrepairable set). Test: `tests/test_schemas.py`.

**AC-03 — Config-driven repair.**
Given a repair rule in `config/repair_rules.yaml`,
When the engine repairs a payment under that rule,
Then the proposal cites `rule_id`, `rule_version` and `config_hash`, and changing the rule's `rule_version` in config changes the cited version without any code change.
Threshold: 100% of repair proposals carry all three fields. No repair-rule text appears in any prompt file (a repository grep returns zero matches).
Eval: `repair_accuracy` (rule ID must match). Test: Role 2 `tests/test_config_loader.py`, Role 4 CI grep check.

**AC-04 — Determinism.**
Given the same rejected payment and the same configuration,
When the engine runs three times,
Then the three proposals serialise to byte-identical canonical JSON.
Threshold: 100% of repeated runs in the labelled set.
Eval: determinism check (`scripts/evaluate.py`). Test: Role 2 `tests/test_repair_engine.py`.

**AC-05 — Repair accuracy.**
Given a labelled repairable case,
When the engine proposes a repair,
Then the set of changed fields, the proposed values and the rule ID equal the labelled expectation.
Threshold: `repair_accuracy` ≥ 95.0% on the labelled set.
Eval: `repair_accuracy`. Test: `scripts/evaluate.py`.

**AC-06 — Zero wrong repairs.**
Given any labelled case,
When the engine emits a repair proposal,
Then the proposal is correct in content and routing. A proposal is wrong if it is emitted for an `UNREPAIRABLE` case, if its changed fields or values differ from the label, or if it routes straight-through where the label requires approval.
Threshold: `wrong_repair_rate` = 0.0%. Any value above 0.0% blocks the merge.
Eval: `wrong_repair_rate`. Test: `scripts/evaluate.py`.

**AC-07 — Unrepairable declaration.**
Given a case where required data is missing from both the message and the verified reference, or a lookup returns `NOT_FOUND` or `AMBIGUOUS_MATCH`,
When the engine runs,
Then it returns `UNREPAIRABLE` with the reason in §5 and never guesses a value.
Threshold: `unrepairable_recall` = 100.0%. Reason-code accuracy is reported alongside it.
Eval: `unrepairable_recall`, `unrepairable_reason_accuracy`. Test: Role 2 `tests/test_repair_engine.py`.

**AC-08 — Out-of-scope codes and currencies are refused.**
Given a rejection code outside §2.3, or a currency with no threshold entry,
When the engine runs,
Then it returns `UNREPAIRABLE` with reason `UNSUPPORTED_REJECTION_CODE` or `UNSUPPORTED_CURRENCY`.
Threshold: 100% of such cases in the labelled set.
Eval: `unrepairable_recall`. Test: Role 2 `tests/test_repair_engine.py`.

**AC-09 — Amount threshold routing.**
Given a repairable case with no beneficiary change,
When the amount equals the currency threshold exactly, the routing is `STRAIGHT_THROUGH_READY`.
When the amount is strictly greater than the threshold, the routing is `PENDING_SECOND_PERSON_APPROVAL`.
Threshold: 100% of boundary cases in the labelled set (`==` and `>` for each supported currency).
Eval: `dual_approval_routing_accuracy`. Test: Role 2 `tests/test_repair_engine.py`.

**AC-10 — Beneficiary change routing.**
Given a repairable case whose repair produces a `CONTENT` change to any beneficiary field,
When the engine routes it, the routing is `PENDING_SECOND_PERSON_APPROVAL`, whatever the amount, including a $1 payment.
A `NORMALISATION`-only change does not trigger this rule.
Threshold: `dual_approval_routing_accuracy` = 100.0%.
Eval: `dual_approval_routing_accuracy`. Test: Role 2 `tests/test_repair_engine.py`.

**AC-11 — Deterministic idempotency key.**
Given two proposals with the same `payment_id`, `rule_id`, `rule_version`, `config_hash` and `repaired_payload`,
When their idempotency keys are computed,
Then the keys are identical. If any of those inputs differs, the keys differ.
Threshold: 100% of pairs in a generated test set. The key is computed only in `src/engine/orchestrator.py` and is never regenerated downstream.
Eval: `idempotency_key_determinism`. Test: Role 2 orchestrator tests.

**AC-12 — Retry safety.**
Given a submitted payment and N forced retries (N from `force_retry_count`, up to 30) with the same idempotency key and payload,
When the retries run through the API or MCP,
Then the ledger holds exactly one row for that key, and every retry returns the original `submission_id`.
Given a retry that reuses the key with a different payload,
Then the call fails with `IdempotencyConflictError` (HTTP 409) and writes no row.
Threshold: `duplicate_submission_rate` = 0.0%. Conflict detection 100%.
Eval: `duplicate_submission_rate`. Test: Role 3 `tests/test_idempotency_store.py`, `scripts/run_retry_and_security_probe.py`.

**AC-13 — Approval enforcement at the tool boundary.**
Given a case routed to `PENDING_SECOND_PERSON_APPROVAL`,
When `submit_repaired_payment` is called without a valid `approval_record_id`, the call is rejected.
When an approver's ID equals the initiator's ID, the approval is rejected with HTTP 403.
When a read-only (`payments:read`) token calls a write tool, the call is denied.
Threshold: 100% of these attempts denied in the probe.
Eval: probe report. Test: Role 3 `tests/test_mcp_server.py`, `tests/test_end_to_end_resilience.py`.

**AC-14 — Audit trail completeness and PII safety.**
Given any engine decision, MCP tool call, or human approval or rejection,
When the event is written,
Then it is an `audit_event` that validates against `audit_event.schema.json`, and it contains no raw IBAN, full account number or full beneficiary name. Account identifiers appear masked to their last four characters.
Threshold: 100% of events validate. Zero raw IBAN or account-number patterns in `logs/` after a full run.
Eval: schema validation in `scripts/evaluate.py`; log scan in CI. Test: Role 3 `tests/test_mcp_server.py`, `tests/test_schemas.py`.

**AC-15 — CI merge gate.**
Given a change that breaks any gate in `docs/eval-spec.md` (for example a wrong repair, a dual-approval bypass, or a duplicate submission),
When CI runs on the pull request,
Then the merge is blocked with a non-zero exit code and the failing metric is named in the output.
Threshold: 100% of injected regressions in `scripts/simulate_blocked_merge.py` are blocked.
Eval: blocked-merge evidence. Test: Role 4 `scripts/simulate_blocked_merge.py`.

## 7. Traceability

| Requirement | AC | Metric (eval-spec) | Test artefact |
|---|---|---|---|
| Classification | AC-01 | classification_accuracy | `tests/test_schemas.py`, Role 2 classifier tests |
| Malformed input | AC-02 | unrepairable_recall | `tests/test_schemas.py` |
| Config-driven repair | AC-03 | repair_accuracy | Role 2 config tests, CI grep |
| Determinism | AC-04 | determinism check | Role 2 engine tests |
| Repair accuracy | AC-05 | repair_accuracy | `scripts/evaluate.py` |
| Zero wrong repairs | AC-06 | wrong_repair_rate | `scripts/evaluate.py` |
| UNREPAIRABLE declaration | AC-07, AC-08 | unrepairable_recall | Role 2 engine tests |
| Threshold routing | AC-09 | dual_approval_routing_accuracy | Role 2 engine tests |
| Beneficiary routing | AC-10 | dual_approval_routing_accuracy | Role 2 engine tests |
| Idempotency | AC-11, AC-12 | duplicate_submission_rate | Role 3 idempotency tests, retry probe |
| Approval enforcement | AC-13 | probe report | Role 3 MCP and resilience tests |
| Audit and PII | AC-14 | schema validation, log scan | Role 3 MCP tests, CI |
| CI gate | AC-15 | all gates | `scripts/simulate_blocked_merge.py` |

## 8. Success metrics, baselines and rubric alignment

### 8.1 Metrics

| Metric | Target (gate) | Naive baseline | Manual baseline |
|---|---|---|---|
| `repair_accuracy` | ≥ 95.0% | Measured by the naive runner (eval-spec §4) | Not measured (client input needed) |
| `wrong_repair_rate` | = 0.0% | Measured; expected to be above 0% on the ambiguity and beneficiary traps | Not applicable |
| `unrepairable_recall` | = 100.0% | Measured; naive baseline guesses on these cases | Not measured |
| `dual_approval_routing_accuracy` | = 100.0% | Naive baseline auto-submits every case | Not measured |
| `duplicate_submission_rate` | = 0.0% | Naive baseline resubmits each retry | Not measured |
| `stp_rate` (reported, not gated) | Reported at the chosen thresholds | Naive: 100% | Not measured |
| p95 API latency | Reported (Role 3) | — | — |

Baseline values are not stated in this document. The evaluation report must cite them from
`reports/baseline_comparison.json`, which Role 2 generates.

### 8.2 Shark Tank rubric alignment

| Rubric criterion | Weight | What in this project answers it |
|---|---|---|
| Functionality | 25% | End-to-end run from a clean clone; ingest → repair → approve → submit → audit |
| Engineering & delivery discipline | 20% | Config-driven rules, typed MCP tools, CI gate, rollback, runbook, agent boundary |
| Evaluation & evidence | 20% | Labelled set, formulas in eval-spec, baseline delta, blocked-merge proof |
| Relevance to C5i | 10% | Payment repair is a recurring operations problem in banking delivery |
| Subject matter understanding | 15% | Routing rules, four-eyes principle, idempotency semantics, ISO 20022 codes |
| Presentation quality | 10% | Six-slide deck, live demo, recorded fallback |

## 9. Assumptions

These are the assumptions this BRD depends on. Each one is listed in the open-assumptions table (§10) until the team confirms it.

- **A-1.** Beneficiary fields are exactly `creditor_name`, `creditor_account`, `creditor_iban`, `creditor_bic` and `creditor_address`. Enriching a missing BIC or address therefore always routes for approval.
- **A-2.** Per-currency thresholds for the synthetic scope are USD 10000.00, EUR 10000.00, GBP 8000.00 and JPY 1000000. These are illustrative and must match `config/approval_thresholds.yaml` (Role 2).
- **A-3.** Supported currencies are USD, EUR, GBP and JPY. Any other currency is `UNSUPPORTED_CURRENCY`.
- **A-4.** Amounts are decimal strings. JPY has zero minor units, and the other three currencies have two. An amount with more decimal places than the currency allows is `MALFORMED_PAYLOAD`.
- **A-5.** Only one rejection code applies per message.
- **A-6.** The mock clearing ledger is a single-node SQLite file. Concurrency is handled by SQLite `BEGIN IMMEDIATE` transactions, which is sufficient for the demo scale.
- **A-7.** Reference data is loaded once at start-up. Config changes require a restart. Hot reload is out of scope.
- **A-8.** Cost-of-status-quo figures are not asserted. The client team must supply handling times and cut-off breach costs before any financial claim is made in the pitch.
- **A-9.** The Role 1 Execution Guide governs task content where it conflicts with the Master Playbook. The team conventions (`docs/team-conventions.md`) govern naming.
- **A-10.** Currency and country are not cross-checked. A JPY payment to a GB account is accepted. Checking that the currency fits the beneficiary's country is out of scope for this synthetic workflow and is not a repair condition.

## 10. Open assumptions to confirm with the team

| # | Question | Owner | Default used in this BRD |
|---|---|---|---|
| 1 | Is `creditor_address` a beneficiary field? If not, a BE04 fill would auto-submit. | Role 1 with Role 2 | Yes, it is a beneficiary field (A-1) |
| 2 | Are the threshold values in A-2 acceptable for the demo narrative? | Role 1 | Use as stated |
| 3 | Should `NORMALISATION`-only changes be audit-logged as separate diff entries? | Role 2 | Yes |
| 4 | Is one code per message sufficient for the demo, or do we need multi-code messages? | Role 1 | One code (A-5) |
| 5 | Which owner approves a change to `approval_thresholds.yaml`? | Role 4 | Second member, through PR review |
| 6 | Should the naive baseline also model the manual queue's behaviour, or only the unvalidated automation? | Role 1 with Role 2 | Unvalidated automation only (see eval-spec §4) |
| 7 | Is a clean-clone demo on Python 3.12 on Windows acceptable, given Git Bash is required for the shell scripts? | Role 4 | Yes, documented in README |
