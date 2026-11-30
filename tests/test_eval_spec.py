"""Consistency tests between docs/eval-spec.md and the schemas it governs (Role 1, Task 1.4).

These tests stop the specification from drifting from the contracts:
- the sample records in §8 must validate against eval_case.schema.json;
- the rule-ID registry in §3.2 must equal the enum in the case schema;
- the sample's expected repair must be what the stated normalisation produces.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "docs" / "eval-spec.md"
SCHEMA_DIR = ROOT / "schemas"

PAYMENT_ID = "https://p04.example.com/schemas/payment_exception/1.0.0"
EVAL_ID = "https://p04.example.com/schemas/eval_case/1.0.0"


def _load(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def eval_validator() -> Draft202012Validator:
    payment = _load("payment_exception.schema.json")
    case = _load("eval_case.schema.json")
    registry = Registry().with_resources(
        [
            (payment["$id"], Resource.from_contents(payment, default_specification=DRAFT202012)),
            (case["$id"], Resource.from_contents(case, default_specification=DRAFT202012)),
        ]
    )
    return Draft202012Validator(
        case, registry=registry, format_checker=Draft202012Validator.FORMAT_CHECKER
    )


def _spec_text() -> str:
    return SPEC.read_text(encoding="utf-8")


def _sample_records() -> list[dict[str, Any]]:
    match = re.search(r"```jsonl\n(.*?)```", _spec_text(), flags=re.DOTALL)
    assert match, "docs/eval-spec.md must contain one ```jsonl sample block"
    lines = [line for line in match.group(1).splitlines() if line.strip()]
    return [json.loads(line) for line in lines]


def test_sample_block_covers_three_outcome_classes() -> None:
    records = _sample_records()
    assert len(records) == 3
    routings = {r["expected_routing"] for r in records}
    assert routings == {"STRAIGHT_THROUGH_READY", "PENDING_SECOND_PERSON_APPROVAL", "UNREPAIRABLE"}


def test_sample_records_validate_against_case_schema(eval_validator) -> None:
    for record in _sample_records():
        errors = [e.message for e in eval_validator.iter_errors(record)]
        assert errors == [], f"{record['case_id']}: {errors}"


def test_rule_registry_in_spec_matches_schema_enum() -> None:
    case = _load("eval_case.schema.json")
    schema_rules = set(case["properties"]["expected_rule_id"]["enum"]) - {None}
    section = _spec_text().split("### 3.2", 1)[1].split("Notes:", 1)[0]
    spec_rules = set(re.findall(r"`(RULE-[A-Z0-9]+(?:-[A-Z0-9]+)*)`", section))
    assert spec_rules == schema_rules


def test_sample_straight_through_repair_is_the_normalised_iban() -> None:
    """RULE-AC01-IBAN-NORMALISE: remove spaces and upper-case, nothing else."""
    record = _sample_records()[0]
    raw = record["input_payment"]["creditor_iban"]
    normalised = raw.replace(" ", "").upper()
    assert record["expected_repaired_fields"]["creditor_iban"] == normalised
    assert record["expected_change_kinds"]["creditor_iban"] == "NORMALISATION"


def test_sample_iban_passes_mod97() -> None:
    iban = _sample_records()[0]["expected_repaired_fields"]["creditor_iban"]
    rearranged = iban[4:] + iban[:4]
    assert int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1


def test_spec_declares_every_gate_metric() -> None:
    text = _spec_text()
    for metric in [
        "classification_accuracy",
        "repair_accuracy",
        "wrong_repair_rate",
        "unrepairable_recall",
        "unrepairable_reason_accuracy",
        "dual_approval_routing_accuracy",
        "duplicate_submission_rate",
        "idempotency_conflict_detection",
        "determinism_rate",
        "idempotency_key_stability",
        "contract_conformance",
        "audit_conformance",
        "log_pii_scan",
    ]:
        assert f"`{metric}`" in text, metric


def test_spec_exit_codes_are_documented() -> None:
    text = _spec_text()
    for code in ("| 0 |", "| 1 |", "| 2 |", "| 3 |"):
        assert code in text
