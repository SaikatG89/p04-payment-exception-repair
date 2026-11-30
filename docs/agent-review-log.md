# Agent Review Log

Each role appends **real** entries as defects are caught. Never fabricate entries. An entry records what the agent (Claude Code) produced, what the human reviewer found wrong with it, and the guardrail that now prevents a repeat.

Entries are grouped by the role whose task caught them. Commit references are the commits on the task branches (`r1/task-<n.n>-<slug>`).

| Entry ID | Owner Role | Task / PR | What the Agent Proposed | Defect / Risk Caught | Action Taken (Refused / Revised) | Guardrail / Test Added |
|---|---|---|---|---|---|---|
| R1-01 | Role 1 | 1.2 · `612ba64` | Example `creditor_iban` in `schemas/payment_exception.schema.json` set to `DE89 3704 0044 0532 0130 00` | That is a real, publicly documented bank IBAN, which breaks the synthetic-only rule (BRD §2.4) | Replaced with a Mod-97-valid synthetic IBAN `de24 9990 0001 0000 0123 45`, using the reserved bank identifier `99900001` | `tests/test_schemas.py::test_example_iban_is_synthetic_and_mod97_valid` |
| R1-02 | Role 1 | 1.2 · `612ba64` | Hand-typed test IBAN `GB82SYNB60161331926819` | Check digits were wrong, so the fixture failed Mod-97 | Computed the correct value (`GB81SYNB60161331926819`) with a checker and corrected every occurrence | Test fixtures are Mod-97-checked; generator `verify()` rejects any invalid reference IBAN |
| R1-03 | Role 1 | 1.4 · `34b8f22` | `schemas/eval_case.schema.json`: `expected_repaired_fields` declared `additionalProperties` twice | In JSON the second key silently replaces the first, so the field restriction was dropped | Removed the duplicate. The key restriction is still enforced by the `propertyNames` enum | **No direct test yet.** Open item for Role 4: add a duplicate-key check to the CI JSON lint |
| R1-04 | Role 1 | 1.4 · `34b8f22` | Hand-written sample JSONL in `docs/eval-spec.md` §8. Sample 3 named a customer and address the generator never produced | The documented example and the evaluated data disagreed | Replaced the sample block with the first three generated records | `tests/test_eval_spec.py` validates every sample line against `eval_case.schema.json` |
| R1-05 | Role 1 | 1.4 · `511577d` | Defined `MALFORMED` as "fails the payment schema" | A USD amount with three decimal places passes the schema, which allows up to three, so the label would have been wrong | Spec §2 now defines `MALFORMED` as a schema failure **or** a minor-unit breach | Generator `verify()` requires each `MALFORMED` label to be justified by one of the two |
| R1-06 | Role 1 | 1.5 · `dc41b09` | Generator's default BIC and clearing code read the country from the raw IBAN prefix | A spaced, lower-case IBAN (`de24 …`) gave `null` for both, so `EVAL-0001` carried no bank data | Normalise the IBAN before reading its country | `tests/test_synthetic_data.py::test_spaced_lower_case_iban_still_gets_bic_and_clearing` |
| R1-07 | Role 1 | 1.5 · `dc41b09` | Synthetic-name guard was case-sensitive | It would reject the intentional case-only trap `SYNTHETIC CREDITOR BETA`, which is a test input and not a real name | Made the prefix check case-insensitive | `verify()` name rule; `tests/test_synthetic_data.py::test_verify_flags_a_real_looking_name` |
| R1-08 | Role 1 | 1.5 · `dc41b09` | Label checks written as `assert` statements in the generator | Removed under `python -O`, and flagged by bandit rule S101 | Replaced with a `LabelError` exception that always runs | Generator exits 1 on any label error; ruff S101 is clean |
| R1-09 | Role 1 | 1.5 · `dc41b09` | One scenario description said GBP where the payment was JPY | Wrong prose in the labelled set | Corrected the description | None automated (prose). Caught in diff review |
| R1-10 | Role 1 | 1.5 · `dc41b09` | Spec target stated as 64 cases; the generator produced 63 | Spec and data disagreed | Spec now reads "at least 60; the seed-42 set has 63" | Gate D-1 (`N ≥ 60`) in the generator |
| R1-11 | Role 1 | 1.5 · `dc41b09` | Test code had a helper with a no-op assertion (`assert … if False else True`), a name-check test that asserted the opposite of its name, and an inline `__import__` workaround | Tests that passed without proving anything | Rewritten with direct assertions | `tests/test_synthetic_data.py` (the routing re-derivation test now uses the generator's own threshold table) |
| R1-12 | Role 1 | 1.5 · `6c67720` | Generator and tests produced 140 ruff findings: 133 line length, 5 S101, 1 S603, 1 S311 | The CI lint gate would have failed | Formatted; converted asserts to `LabelError`; justified S311 and S603 inline; file-level E501 exemption in the generator, with the reason stated, because scenario descriptions are prose | `ruff check scripts tests` exits 0 |
| R1-14 | Role 1 | 1.7 · `32c9e5b` | Generator wrote LF-exact data files, but `.gitattributes` (`* text=auto`) with `core.autocrlf=true` checked them out as CRLF on Windows | A fresh clone's data bytes differed from the generator's, so the byte-identity test failed and the evaluation report's dataset SHA-256 would depend on the checkout machine | Marked `data/**` and `reports/**` as `-text` (binary-exact) in `.gitattributes` | `tests/test_synthetic_data.py::test_committed_data_matches_generator_output` run in a fresh clone; dataset SHA-256 identical clone vs main |
| R1-13 | Role 1 | 1.3 · `f1b5507` | Master Playbook naming: `AUTO_REPAIR`, `DUAL_APPROVAL_REQUIRED`, `PENDING_APPROVAL`, and the key `repair:{payment_id}:{config_version}` | Conflicts with `docs/team-conventions.md`. The key is not content-addressed, so a changed payload under the same config version would be replayed silently | **Rejected** in favour of the Role-guide enum names and the SHA-256 key | ADR 002 "Alternatives rejected"; schema enums |

## Role 1 — Domain, Schemas, Data & Pitch

Entries R1-01 to R1-13 above. Role 1 has not yet caught a defect in Roles 2–4 code, because that code does not exist yet.

## Role 2 — Repair Engine, Config & Agent Governance
[PENDING ROLE 2 INPUT]

## Role 3 — MCP Gateway, Idempotency, API & UI
[PENDING ROLE 3 INPUT]

## Role 4 — CI Gate, Security, Deploy & Rollback
[PENDING ROLE 4 INPUT]

## Residual Risks & Explicit System Refusals
Stated in full in [docs/pitch/one-page-summary.md](pitch/one-page-summary.md) (sections "Residual risks" and "What the system deliberately refuses to do"). Those sections are the team's public statement and must be kept in step with this file.
