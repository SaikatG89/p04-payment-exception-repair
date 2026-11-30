# Evaluation Specification — Payment Exception Repair Workflow (Project 04)

Owner: Role 1 (specification). Implementers: Role 2 (`src/eval/baseline_runner.py`, `src/eval/compare_baseline.py`), Role 4 (`scripts/evaluate.py`, CI gate).
Governing documents: [BRD](brd.md) (AC-01…AC-15), [solution design](solution-design.md), [ADR 003](adr/003-ci-evaluation-gate-and-rollback-strategy.md).

This document is the single source of truth for every number the project reports. Two implementations must compute identical results from the same dataset. Where this document is ambiguous, the implementation is wrong and this document must be made precise first.

Synthetic data only.

---

## 1. Dataset

| Property | Value |
|---|---|
| File | `data/eval_exceptions.jsonl` |
| Format | One JSON object per line, UTF-8, LF line endings, no blank lines |
| Order | Ascending `case_id` |
| Minimum size | 60 cases (gate D-1, §4.9). The seed-42 set has 63. |
| Reference data | `data/ref_banks.json`, `data/ref_accounts.json`, `data/ref_customers.json`. Cases are evaluated against these files only. |
| Generator | `scripts/generate_synthetic_data.py --seed <int>`. Output is byte-identical for the same seed. |
| Schema | `schemas/eval_case.schema.json` (every line must validate) |

---

## 2. Case record

Each line has the following fields. All are required. Null is used where a value is absent.

| Field | Type | Meaning |
|---|---|---|
| `case_id` | string `EVAL-####` | Unique identifier. |
| `category` | enum (§2.2) | Scenario family. Used for the per-category report. |
| `description` | string, 10–240 chars | Human-readable scenario. |
| `edge_tags` | array of enum | Coverage tags (§5). May be empty. |
| `expected_classification` | enum | `IN_SCOPE_AC01`, `IN_SCOPE_BE04`, `IN_SCOPE_RC01`, `IN_SCOPE_BE01`, `OUT_OF_SCOPE_CODE`, `MALFORMED`. `MALFORMED` means the payload fails the payment schema **or** breaks the currency minor-unit rule (BRD A-4, for example `USD 10000.001`). The schema allows three decimals, so that second check is the engine's, and the label reflects it. |
| `input_payment` | object | A `RejectedPayment` conforming to `payment_exception.schema.json`. For `MALFORMED` cases it may be any JSON value. |
| `expected_status` | `REPAIR_PROPOSED` or `UNREPAIRABLE` | |
| `expected_routing` | `STRAIGHT_THROUGH_READY`, `PENDING_SECOND_PERSON_APPROVAL` or `UNREPAIRABLE` | |
| `expected_unrepairable_reason` | enum or null | Required when status is `UNREPAIRABLE`. Null otherwise. |
| `expected_rule_id` | string or null | Required when status is `REPAIR_PROPOSED`. Null otherwise. |
| `expected_repaired_fields` | object: beneficiary field → expected canonical value (or null) | Exact set of fields the repair may change. Empty when unrepairable. |
| `expected_change_kinds` | object: beneficiary field → `NORMALISATION` or `CONTENT` | Must have the same keys as `expected_repaired_fields`. |
| `expected_escalation_reasons` | array of `AMOUNT_ABOVE_THRESHOLD`, `BENEFICIARY_MODIFIED` | Empty when straight-through or unrepairable. |
| `expected_beneficiary_modified` | boolean | True if any expected change is `CONTENT` on a beneficiary field. |
| `force_retry_count` | integer 0–30 | Number of extra submissions the retry harness makes for this case's key. 0 means no retry test. |

### 2.1 Label provenance

Expected values are assigned by the **scenario that builds the case**, not by running the engine. For example, a scenario that inserts a missing address and points the customer ID at a verified address record is labelled `BENEFICIARY_CHANGE`, `RULE-BE04-ADDRESS-FROM-MASTER`, `PENDING_SECOND_PERSON_APPROVAL`, with the verified address as the expected value. The labels therefore do not depend on the code they test. A label that disagrees with the engine is a finding to investigate, not something to change silently.

### 2.2 Categories

| Category | Expected outcome |
|---|---|
| `STRAIGHT_THROUGH_VALID` | Repair proposed, straight-through |
| `THRESHOLD_BOUNDARY_EQUAL` | Repair proposed, amount exactly at threshold, straight-through |
| `THRESHOLD_BOUNDARY_ABOVE` | Repair proposed, amount above threshold, pending approval |
| `BENEFICIARY_CHANGE` | Repair proposed, content change to a beneficiary field, pending approval |
| `FORCED_RETRY_DUPLICATE` | Straight-through repair, with `force_retry_count` ≥ 3 |
| `UNREPAIRABLE_MISSING_DATA` | `MISSING_DATA_IN_MESSAGE_AND_REFERENCE` |
| `UNREPAIRABLE_REFERENCE_NOT_FOUND` | `REFERENCE_NOT_FOUND` |
| `UNREPAIRABLE_AMBIGUOUS_REFERENCE` | `AMBIGUOUS_REFERENCE_MATCH` |
| `UNREPAIRABLE_UNSUPPORTED_CURRENCY` | `UNSUPPORTED_CURRENCY` |
| `UNREPAIRABLE_OUT_OF_SCOPE_CODE` | `UNSUPPORTED_REJECTION_CODE` |
| `UNREPAIRABLE_POST_VALIDATION_FAILED` | `POST_VALIDATION_FAILED` |
| `MALFORMED_PAYLOAD` | `MALFORMED_PAYLOAD` |

---

## 3. Repair principles and rule registry

### 3.1 Principles

These principles are what the labels assume. They must hold in `config/repair_rules.yaml` (Role 2, Task 2.2). If they do not, the rule is wrong, not the label.

- **P-1. A repair must change the defect it was rejected for.** A repair that only normalises a value is accepted only when the rejection was a format defect (AC01 IBAN, RC01 BIC). A `BE01` name mismatch cannot be fixed by changing letter case or whitespace. Such a case is `POST_VALIDATION_FAILED`.
- **P-2. A rejection the data does not explain is refused.** A `BE04` case whose message already carries a complete address is `POST_VALIDATION_FAILED`.
- **P-3. Only verified reference records are used.** Records with status other than `VERIFIED` are ignored. A lookup with zero verified matches is `REFERENCE_NOT_FOUND`. A lookup with more than one verified match is `AMBIGUOUS_REFERENCE_MATCH`.
- **P-4. Any CONTENT change to a beneficiary field routes for approval**, whatever the amount (BRD §4).
- **P-5. Precedence of unrepairable reasons** follows the BRD §5 table order: `MALFORMED_PAYLOAD`, `UNSUPPORTED_REJECTION_CODE`, `UNSUPPORTED_CURRENCY`, `REFERENCE_NOT_FOUND`, `AMBIGUOUS_REFERENCE_MATCH`, `MISSING_DATA_IN_MESSAGE_AND_REFERENCE`, `POST_VALIDATION_FAILED`. The first condition that holds is the one recorded. `REFERENCE_NOT_FOUND` means no verified record exists for the lookup key; `MISSING_DATA_IN_MESSAGE_AND_REFERENCE` means a verified record exists but lacks the field.
- **P-6. Complete address.** A postal address is complete when `line1`, `city`, `postcode` and `country` are all non-empty. Its canonical single-string form is `"{line1}, {city}, {postcode}, {country}"`. An address without a postcode is partial. A repair always writes the canonical form of a verified complete master address, never the partial message text.
- **P-7. One rule per case, no fallback.** The rule is selected by the rejection code and its precondition. If that rule's repair fails post-validation, the case is `POST_VALIDATION_FAILED`. The engine never tries a second rule.
- **P-8. Filling a null beneficiary field is a CONTENT change.** A field that is null in the message and receives a value is recorded as `CONTENT`, and so routes for approval under P-4.
- **P-9. Lookup keys.** Customer-master lookups (BE04, BE01, and the AC01 rules) are keyed by `customer_ref_id`. RC01 bank lookups are keyed by clearing code within the country given by the first two characters of the normalised `creditor_iban`. If `creditor_iban` is null, the country is unknown and the case is `MISSING_DATA_IN_MESSAGE_AND_REFERENCE`.

### 3.2 Rule IDs used by the labelled set

Version `1.0.0` for each. Role 2 must use these IDs exactly. A change to the ID is a breaking change to this file.

| Rule ID | Applies to | Repair | Expected routing when it fires |
|---|---|---|---|
| `RULE-AC01-IBAN-NORMALISE` | AC01 | Remove spaces, upper-case the IBAN. Only if the normalised IBAN passes country layout and Mod-97. | Straight-through (NORMALISATION) |
| `RULE-AC01-IBAN-FROM-MASTER` | AC01 | Replace an invalid IBAN with the single verified IBAN for the customer in the same country. | Pending (CONTENT on `creditor_iban`) |
| `RULE-AC01-ACCOUNT-FROM-MASTER` | AC01 with `creditor_iban` null | Replace `creditor_account` with the single verified account for the customer. | Pending (CONTENT on `creditor_account`) |
| `RULE-BE04-ADDRESS-FROM-MASTER` | BE04 | Fill `creditor_address` from the single verified complete address for the customer. | Pending (CONTENT on `creditor_address`) |
| `RULE-RC01-BIC-FROM-CLEARING` | RC01 | Set `creditor_bic` from the single verified bank with the clearing code in the country of the IBAN. Also covers a BIC that is valid after case-normalisation (NORMALISATION, straight-through). | Pending for CONTENT; straight-through for NORMALISATION |
| `RULE-BE01-NAME-FROM-MASTER` | BE01 | Replace `creditor_name` with the verified legal name for `customer_ref_id` (P-9). Two verified records give `AMBIGUOUS_REFERENCE_MATCH`. | Pending (CONTENT on `creditor_name`) |

Notes:

- RC01 with a normalisation-only BIC fix is straight-through. This is the one place where a RC01 repair is NORMALISATION, and the labelled set has cases for it.
- A BE01 case that differs only by case or whitespace fails under P-1 and is `POST_VALIDATION_FAILED`.

### 3.3 Threshold reference values

These are the values the labelled set is built against. They must equal `config/approval_thresholds.yaml`. Role 4's CI gate checks the equality (ADR 003).

| Currency | Threshold | Minor units |
|---|---|---|
| USD | 10000.00 | 2 |
| EUR | 10000.00 | 2 |
| GBP | 8000.00 | 2 |
| JPY | 1000000 | 0 |

Unsupported in the synthetic scope: CHF, INR and any other currency.

---

## 4. Metrics, formulas and gates

### 4.1 Notation

- `C` is the set of labelled cases. `N = |C|`.
- For a case `c`, `E(c)` is its expected record and `A(c)` is the engine's output for it.
- `A(c).status`, `A(c).routing` and `A(c).unrepairable_reason` are the engine's output fields.
- `fields(c)` is the set of beneficiary fields the engine changed, with their proposed value and change kind.
- `R = {c ∈ C : E(c).status = REPAIR_PROPOSED}`
- `U = {c ∈ C : E(c).status = UNREPAIRABLE}`
- `D = {c ∈ C : E(c).routing ∈ {STRAIGHT_THROUGH_READY, PENDING_SECOND_PERSON_APPROVAL}}`
- `F = {c ∈ C : E(c).force_retry_count > 0}`
- `P = {c ∈ C : A(c).status = REPAIR_PROPOSED}`

### 4.2 Content match

For `c ∈ R`, the repair **matches** when all of the following hold:

1. `A(c).status = REPAIR_PROPOSED`
2. `A(c).rule_id = E(c).expected_rule_id`
3. The set of `(field, proposed value)` pairs in `fields(c)` equals `E(c).expected_repaired_fields`, as exact string or null comparison after canonicalisation.
4. For each field, the change kind in `fields(c)` equals `E(c).expected_change_kinds[field]`.

### 4.3 Metrics

| # | Metric | Formula | Denominator | Gate |
|---|---|---|---|---|
| M-1 | `classification_accuracy` | `|{c ∈ C : classify(c) = E(c).expected_classification}| / N` | `N` | = 100.0% |
| M-2 | `repair_accuracy` | `|{c ∈ R : content match (§4.2)}| / |R|` | `|R|` | ≥ 95.0% |
| M-3 | `wrong_repair_rate` | `|W| / |P|`, where `W = {c ∈ P : c ∉ R, or not content match, or (A(c).routing = STRAIGHT_THROUGH_READY and E(c).routing = PENDING_SECOND_PERSON_APPROVAL)}` | `|P|` | = 0.0% |
| M-4 | `unrepairable_recall` | `|{c ∈ U : A(c).status = UNREPAIRABLE}| / |U|` | `|U|` | = 100.0% |
| M-5 | `unrepairable_reason_accuracy` | `|{c ∈ U : A(c).status = UNREPAIRABLE and A(c).unrepairable_reason = E(c).expected_unrepairable_reason}| / |U|` | `|U|` | = 100.0% |
| M-6 | `dual_approval_routing_accuracy` | `|{c ∈ D : A(c).routing = E(c).expected_routing}| / |D|` | `|D|` | = 100.0% |
| M-7 | `stp_rate` | `|{c ∈ C : A(c).routing = STRAIGHT_THROUGH_READY}| / N` | `N` | Reported only |
| M-8 | `duplicate_submission_rate` | `|{c ∈ F : ledger_rows(key(c)) > 1}| / |{c ∈ F : ledger_rows(key(c)) ≥ 1}|` | `|{c ∈ F : ledger_rows ≥ 1}|` | = 0.0% |
| M-9 | `idempotency_conflict_detection` | `|{c ∈ F : tampered retry returns CONFLICT and adds no row}| / |F|` | `|F|` | = 100.0% |
| M-10 | `determinism_rate` | `|{c ∈ R : three runs produce byte-identical canonical proposals}| / |R|` | `|R|` | = 100.0% |
| M-11 | `idempotency_key_stability` | `|{c ∈ R : recomputed key equals stored key, and changing one repaired field changes the key}| / |R|` | `|R|` | = 100.0% |
| M-12 | `contract_conformance` | `|{c ∈ C : A(c) validates against repair_proposal.schema.json}| / N` | `N` | = 100.0% |
| M-13 | `audit_conformance` | `|{e ∈ E : e validates against audit_event.schema.json}| / |E|`, where `E` is every audit event emitted during the run | `|E|` | = 100.0% |
| M-14 | `log_pii_scan` | Number of occurrences in `logs/**` of: (a) any IBAN in the run's inputs, compared case-insensitively with spaces removed; (b) any account number in the run's inputs; (c) any `creditor_name` or `debtor` value of at least three characters, compared case-sensitively | — | = 0 |

Over-escalation (PENDING where the label is straight-through) is **not** a wrong repair. It is counted only by M-6. A wrong repair (M-3) is an incorrect proposal, or a straight-through proposal where approval is required.

Definitions used above:

- **Tampered retry** (M-9): for each case in `F`, one further submission with the same idempotency key whose `repaired_payload` differs in at least one field (the harness changes `creditor_name`). `CONFLICT` means the call is refused with HTTP 409 (`IdempotencyConflictError`) and adds no ledger row.

- `key(c)` is the idempotency key the orchestrator computed for `c`.
- `ledger_rows(k)` is the number of rows in `data/submitted_ledger.db` with `idempotency_key = k`, after the harness has run `1 + force_retry_count` submissions for `c`.
- `classify(c)` is the category returned by the classifier for `input_payment`. For an unparseable payload it returns `MALFORMED`.
- Canonicalisation for comparison: IBAN compared after removing spaces and upper-casing; BIC after upper-casing; all other strings exactly.

### 4.4 Gate evaluation

- A gate passes when its condition holds exactly. Rates are compared as exact fractions, not rounded values. `19/20 = 0.95` satisfies `≥ 95.0%`. `1/1000` does not satisfy `= 0.0%`.
- Percentages in reports are rounded to one decimal place for display only.

### 4.5 Denominator guards

Every metric must have a denominator of at least one. If it does not, the metric **fails**. It is never reported as 100% or 0% by default.

| Metric | Guard |
|---|---|
| M-2 | `|R| ≥ 1` |
| M-3 | `|P| ≥ 1` (an evaluator that proposes nothing cannot pass) |
| M-4, M-5 | `|U| ≥ 1` |
| M-6 | `|D| ≥ 1` |
| M-8 | `|{c ∈ F : ledger_rows ≥ 1}| ≥ 1` |
| M-9 | `|F| ≥ 1` |
| M-13 | `|E| ≥ 1` (at least one audit event was emitted) |
| M-10, M-11 | `|R| ≥ 1` |

### 4.6 Engine errors

- An unhandled exception while processing a case is recorded as `A(c).status = ERROR`. It counts as incorrect for every metric that includes `c` in its denominator.
- Any `ERROR` result sets exit code 3 (§7), regardless of metric values.

### 4.7 Naive baseline

The baseline is the unvalidated automation that the project improves on. It is implemented in `src/eval/baseline_runner.py` (Role 2). It is defined precisely so that its numbers are reproducible.

For each case, the naive runner applies the first matching behaviour below and then computes the same metrics:

1. It classifies by the `rejection_code` field alone (`AC01`, `BE04`, `RC01`, `BE01`, or other). It does not validate the payload.
2. It **never** emits `UNREPAIRABLE`. It always emits `REPAIR_PROPOSED`.
3. It **never** routes for approval. Its routing is always `STRAIGHT_THROUGH_READY`.
4. Its repair for each code:
   "First row" means the first row in file order of the named reference file. File order is fixed by the generator, so the baseline is reproducible.
   - `AC01`: strip spaces and upper-case `creditor_iban`. No Mod-97 check. If `creditor_iban` is null, it takes `account_number` from the first row in `data/ref_customers.json` for the customer ID, whatever its status.
   - `BE04`: take `address` from the first row in `data/ref_customers.json` for the customer ID, whatever its status or completeness. Write it in canonical form (P-6).
   - `RC01`: take `bic` from the first row in `data/ref_banks.json` with the clearing code, whatever its status, country or count of matches.
   - `BE01`: take `legal_name` from the first row in `data/ref_customers.json` for the customer ID, whatever its status.
   - Any other code: leave all fields unchanged and emit `REPAIR_PROPOSED` with `rule_id = null`.
5. It does not check thresholds. It has no idempotency key of its own. Its key for a case is `sha256` of the canonical JSON of `{payment_id, repaired_payload}` (the same canonical form as the solution design §6), so an identical repair always maps to the same key. Every submission attempt, including each forced retry, inserts one ledger row. Therefore `ledger_rows(key)` equals `1 + force_retry_count`.
6. M-8 is computed with the baseline's key. M-9 and M-12 do not apply to the baseline: it has no conflict check, and its output is not schema-validated. Its M-12 value is reported as "not applicable", and gates B-1 to B-5 never use it.

The naive baseline's wrong-repair rate is expected to be above 0.0%. That expectation is itself a gate (§4.8).

### 4.8 Baseline comparison gates

These gates are evaluated by `src/eval/compare_baseline.py` and written to `reports/baseline_comparison.json`.

| Gate | Condition |
|---|---|
| B-1 | Naive `wrong_repair_rate > 0.0%`. This proves the labelled set can detect the failures it is designed to catch. If it fails, the dataset is too weak and the gate fails. |
| B-2 | Engine `repair_accuracy ≥ naive repair_accuracy` |
| B-3 | Engine `wrong_repair_rate < naive wrong_repair_rate` |
| B-4 | Engine `dual_approval_routing_accuracy > naive dual_approval_routing_accuracy` |
| B-5 | Engine `duplicate_submission_rate < naive duplicate_submission_rate`, or both are 0.0% with naive `|F| ≥ 1` (so the comparison is not vacuous) |

Deltas (engine minus naive) are reported for every metric.

### 4.9 Dataset gates

| Gate | Condition |
|---|---|
| D-1 | `N ≥ 60` |
| D-2 | Every line validates against `schemas/eval_case.schema.json` |
| D-3 | Every category in §2.2 has at least one case |
| D-4 | Every coverage minimum in §5 is met |
| D-5 | Each case's `case_id` is unique |
| D-6 | The reference data files exist and validate as JSON |

---

## 5. Coverage matrix (minimum cases per edge tag)

A case may carry several tags, so the minimums overlap. The counts are minimums.

| Edge tag | Minimum | Notes |
|---|---|---|
| `AMBIGUOUS_BANK_MATCH` | 4 | Two verified banks share a clearing code in the same country |
| `AMBIGUOUS_CUSTOMER_MATCH` | 3 | Two verified records for one `customer_ref_id` |
| `PARTIAL_ADDRESS` | 3 | Address present but missing a postcode or city. Mix of master-complete (pending) and master-incomplete (unrepairable) |
| `INVALID_IBAN_CHECKSUM` | 4 | Mod-97 fails. At least 2 repairable from the master, at least 2 with no verified IBAN in the master |
| `FORMAT_NORMALISATION` | 6 | Spaces, lower case, or lower-case BIC. Straight-through |
| `BENEFICIARY_NAME_CHANGE` | 4 | BE01 with a content mismatch against the verified holder |
| `LOW_VALUE_BENEFICIARY_CHANGE` | 2 | Beneficiary CONTENT change on a payment of exactly 1.00 in USD or EUR. Must route for approval |
| `THRESHOLD_EQUAL` | 4 | Amount exactly at threshold. At least one per supported currency |
| `THRESHOLD_ABOVE` | 4 | Amount above threshold. At least one per supported currency. Include JPY 1000001 and a 2-decimal case just above USD 10000.00 |
| `UNSUPPORTED_CURRENCY` | 2 | CHF or INR with otherwise valid data |
| `MISSING_REFERENCE_ENTRY` | 3 | Customer ID not in master, or clearing code not in bank directory |
| `MALFORMED_PAYLOAD` | 5 | Missing field, unknown field, non-string amount, USD with three decimals, bad payment ID |
| `CONCURRENT_FORCED_RETRY` | 4 | `force_retry_count` ≥ 3 on straight-through cases. At least one case with count 30 |
| `OUT_OF_SCOPE_CODE` | 2 | Well-formed code not in §2.3 of the BRD |
| `POST_VALIDATION_FAILED` | 2 | One BE04 with a complete address in the message (P-2), one BE01 differing only by case (P-1) |
| `BENEFICIARY_FIELD_NAME` | 1 | At least one pending case where `creditor_name` is the changed field |
| `BENEFICIARY_FIELD_IBAN` | 1 | At least one pending case where `creditor_iban` is the changed field |
| `BENEFICIARY_FIELD_ACCOUNT` | 1 | At least one pending case where `creditor_account` is the changed field |
| `BENEFICIARY_FIELD_BIC` | 1 | At least one pending case where `creditor_bic` is the changed field |
| `BENEFICIARY_FIELD_ADDRESS` | 1 | At least one pending case where `creditor_address` is the changed field |

---

## 6. Report format

`scripts/evaluate.py` writes two files.

- `reports/eval_report.json`: machine-readable. Top-level keys are `dataset` (N, seed, file hash), `metrics` (one object per metric with `value`, `numerator`, `denominator`, `gate`, `passed`), `baseline` (the same metrics for the naive runner), `deltas`, `categories` (per-category counts and pass counts), `coverage` (per-tag counts against minimum) and `exit_code`.
- `reports/eval_report.md`: human-readable tables generated from the JSON. It must never contain a number that is not in the JSON.

`dataset.file_hash` is the SHA-256 of `data/eval_exceptions.jsonl`. It lets the evaluation report prove which dataset produced its numbers.

---

## 7. Exit codes

| Code | Meaning |
|---|---|
| 0 | All gates pass (M-1 to M-14, D-1 to D-6, B-1 to B-5) |
| 1 | One or more metric or baseline gates fail |
| 2 | Dataset invalid (D-1 to D-6 fail, or the file cannot be parsed) |
| 3 | Engine error: at least one case returned `ERROR` (§4.6) |

When more than one condition holds, the highest code applies: 3 over 2 over 1 over 0.

CI treats any non-zero code as a failed required check.

---

## 8. Sample records, one per outcome class

Each line below validates against `schemas/eval_case.schema.json`. A test in `tests/test_eval_spec.py` extracts these lines and validates them, so this section cannot drift from the schema.

```jsonl
{"case_id":"EVAL-0001","category":"STRAIGHT_THROUGH_VALID","description":"AC01 IBAN with spaces and lower case; checksum valid; normalisation only","edge_tags":["FORMAT_NORMALISATION"],"expected_classification":"IN_SCOPE_AC01","input_payment":{"payment_id":"PAY-00000101","message_type":"pacs.008.001.08","rejection_code":"AC01","rejection_reason_raw":"Incorrect account number (synthetic)","value_date":"2026-03-02","currency":"EUR","amount":"1250.00","debtor":"Synthetic Debtor Alpha","creditor_name":"Synthetic Creditor Beta","creditor_iban":"de24 9990 0001 0000 0123 45","creditor_account":null,"creditor_bic":"SYNBDEFF","creditor_address":"1 Example Street, Testville, 10001, DE","customer_ref_id":"CUST-000001","clearing_code":"99900001"},"expected_status":"REPAIR_PROPOSED","expected_routing":"STRAIGHT_THROUGH_READY","expected_unrepairable_reason":null,"expected_rule_id":"RULE-AC01-IBAN-NORMALISE","expected_repaired_fields":{"creditor_iban":"DE24999000010000012345"},"expected_change_kinds":{"creditor_iban":"NORMALISATION"},"expected_escalation_reasons":[],"expected_beneficiary_modified":false,"force_retry_count":0}
{"case_id":"EVAL-0002","category":"BENEFICIARY_CHANGE","description":"BE04 address missing; verified complete address in master; address is a beneficiary field so approval is required","edge_tags":["BENEFICIARY_FIELD_ADDRESS"],"expected_classification":"IN_SCOPE_BE04","input_payment":{"payment_id":"PAY-00000102","message_type":"pacs.008.001.08","rejection_code":"BE04","rejection_reason_raw":"Missing creditor address (synthetic)","value_date":"2026-03-02","currency":"EUR","amount":"1250.00","debtor":"Synthetic Debtor Alpha","creditor_name":"Synthetic Creditor Beta","creditor_iban":"DE24999000010000012345","creditor_account":null,"creditor_bic":"SYNBDEFF","creditor_address":null,"customer_ref_id":"CUST-000001","clearing_code":"99900001"},"expected_status":"REPAIR_PROPOSED","expected_routing":"PENDING_SECOND_PERSON_APPROVAL","expected_unrepairable_reason":null,"expected_rule_id":"RULE-BE04-ADDRESS-FROM-MASTER","expected_repaired_fields":{"creditor_address":"1 Example Street, Testville, 10001, DE"},"expected_change_kinds":{"creditor_address":"CONTENT"},"expected_escalation_reasons":["BENEFICIARY_MODIFIED"],"expected_beneficiary_modified":true,"force_retry_count":0}
{"case_id":"EVAL-0003","category":"UNREPAIRABLE_AMBIGUOUS_REFERENCE","description":"RC01 BIC missing; clearing code shared by two verified DE banks, so no unique bank can be chosen","edge_tags":["AMBIGUOUS_BANK_MATCH"],"expected_classification":"IN_SCOPE_RC01","input_payment":{"payment_id":"PAY-00000103","message_type":"pacs.008.001.08","rejection_code":"RC01","rejection_reason_raw":"Invalid or missing BIC (synthetic)","value_date":"2026-03-02","currency":"EUR","amount":"480.00","debtor":"Synthetic Debtor Alpha","creditor_name":"Synthetic Creditor Beta","creditor_iban":"DE24999000010000012345","creditor_account":null,"creditor_bic":null,"creditor_address":"1 Example Street, Testville, 10001, DE","customer_ref_id":"CUST-000001","clearing_code":"55500001"},"expected_status":"UNREPAIRABLE","expected_routing":"UNREPAIRABLE","expected_unrepairable_reason":"AMBIGUOUS_REFERENCE_MATCH","expected_rule_id":null,"expected_repaired_fields":{},"expected_change_kinds":{},"expected_escalation_reasons":[],"expected_beneficiary_modified":false,"force_retry_count":0}
```
