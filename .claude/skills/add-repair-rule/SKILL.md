---
name: add-repair-rule
description: Use when adding, changing or removing a payment repair rule in config/repair_rules.yaml, or a threshold or beneficiary field in config/approval_thresholds.yaml. Enforces schema validation, mandatory tests and the zero-wrong-repair check.
---

# Add or change a repair rule

Repair logic lives **only** in `config/repair_rules.yaml`. Thresholds and beneficiary-sensitive
fields live only in `config/approval_thresholds.yaml`. Never put a rule in Python literals or
prompt text.

## 1. Before editing
- [ ] Read the current rule (if any) and `docs/brd.md` for the rejection code.
- [ ] Confirm the rejection code is one of the codes in `docs/team-conventions.md`, or that
      the BRD has been updated to add it.
- [ ] Changing `approval_thresholds.yaml` or relaxing any safety flag needs explicit human
      approval. Stop and ask before doing it.

## 2. Edit the YAML
- [ ] New rule: give it a new unique `rule_id` and `version: 1`.
      Changed rule: keep the `rule_id` and **bump `version`**. Also bump the top-level `rules_version`.
- [ ] Fill every required field: `rejection_code`, `description`, `required_message_fields`,
      `reference_sources`, `validation_checks`, `repair_action`, `modifies_beneficiary_flag`,
      `allow_straight_through`, `unrepairable_when`.
- [ ] `unrepairable_when` must cover missing reference data **and** ambiguous (multi-row) matches.
- [ ] A rule that can change any beneficiary-sensitive field (`creditor_name`, `creditor_iban`,
      `creditor_account`, `creditor_id`, `creditor_address`) must set
      `modifies_beneficiary_flag: true` and `allow_straight_through: false`.
- [ ] `description` is plain English for auditors. No LLM instructions.

## 3. Tests (mandatory, same PR)
Add to `tests/test_repair_engine.py` (and `tests/test_routing_guardrails.py` if routing changes)
at least:
- [ ] one happy-path repair with the expected `field_diffs`, `rule_id` and `rule_version`
- [ ] one `UNREPAIRABLE` case where the data is missing
- [ ] one `UNREPAIRABLE` case where the reference match is ambiguous
- [ ] a routing assertion: beneficiary rules always go to `PENDING_SECOND_PERSON_APPROVAL`

## 4. Verify (paste the real output into the PR)
```bash
python -m src.config.loader --check     # schema and duplicate rule_id validation
ruff check .
pytest -q
python scripts/evaluate.py              # CI gate: wrong_repair_rate must be 0.0%
```
- [ ] `wrong_repair_rate == 0.0%` and `unrepairable_recall == 100%`. If either regresses, do
      not merge, and do not "fix" it by editing the eval set.
- [ ] `config_hash` changed. Mention the new hash in the PR description.

## 5. Record
- [ ] Log in `docs/agent-review-log.md` anything the agent got wrong while drafting the rule.
