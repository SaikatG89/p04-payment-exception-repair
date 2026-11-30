"""Contract tests for the canonical JSON Schemas (Role 1, Task 1.2).

These tests pin the contracts that every other role depends on. A schema change that
weakens one of the negative assertions below is a contract break and must go through
the team's PR review (docs/team-conventions.md).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"

PAYMENT_ID = "https://p04.example.com/schemas/payment_exception/1.0.0"
PROPOSAL_ID = "https://p04.example.com/schemas/repair_proposal/1.0.0"
AUDIT_ID = "https://p04.example.com/schemas/audit_event/1.0.0"


def _load(name: str) -> dict[str, Any]:
    return json.loads((SCHEMA_DIR / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def schemas() -> dict[str, dict[str, Any]]:
    return {
        "payment": _load("payment_exception.schema.json"),
        "proposal": _load("repair_proposal.schema.json"),
        "audit": _load("audit_event.schema.json"),
    }


@pytest.fixture(scope="module")
def registry(schemas: dict[str, dict[str, Any]]) -> Registry:
    reg: Registry = Registry()
    for schema in schemas.values():
        resource = Resource.from_contents(schema, default_specification=DRAFT202012)
        reg = reg.with_resource(schema["$id"], resource)
    return reg


def _validator(schema: dict[str, Any], registry: Registry) -> Draft202012Validator:
    return Draft202012Validator(
        schema,
        registry=registry,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


@pytest.fixture(scope="module")
def payment_v(schemas, registry) -> Draft202012Validator:
    return _validator(schemas["payment"], registry)


@pytest.fixture(scope="module")
def proposal_v(schemas, registry) -> Draft202012Validator:
    return _validator(schemas["proposal"], registry)


@pytest.fixture(scope="module")
def audit_v(schemas, registry) -> Draft202012Validator:
    return _validator(schemas["audit"], registry)


def _valid_payment() -> dict[str, Any]:
    return {
        "payment_id": "PAY-00000002",
        "message_type": "pacs.008.001.08",
        "rejection_code": "BE04",
        "rejection_reason_raw": "Missing creditor address (synthetic)",
        "value_date": "2026-03-02",
        "currency": "USD",
        "amount": "250.00",
        "debtor": "Synthetic Debtor Gamma",
        "creditor_name": "Synthetic Creditor Delta",
        "creditor_iban": "GB81SYNB60161331926819",
        "creditor_account": None,
        "creditor_bic": "SYNBGB2L",
        "creditor_address": None,
        "customer_ref_id": "CUST-000002",
        "clearing_code": "600000",
    }


def _valid_straight_through() -> dict[str, Any]:
    repaired = _valid_payment()
    repaired["rejection_code"] = "AC01"
    repaired["creditor_iban"] = "GB81SYNB60161331926819"
    return {
        "contract_version": "1.0.0",
        "payment_id": "PAY-00000002",
        "status": "REPAIR_PROPOSED",
        "routing_decision": "STRAIGHT_THROUGH_READY",
        "rule_id": "RULE-AC01-IBAN-NORMALISE",
        "rule_version": "1.0.0",
        "config_hash": "a" * 64,
        "field_diffs": [
            {
                "field": "creditor_iban",
                "original": "gb81 syn b601 6133 1926 819",
                "proposed": "GB81SYNB60161331926819",
                "change_kind": "NORMALISATION",
            }
        ],
        "beneficiary_modified": False,
        "escalation_reasons": [],
        "unrepairable_reason": None,
        "idempotency_key": "b" * 64,
        "repaired_payload": repaired,
    }


def _valid_pending() -> dict[str, Any]:
    proposal = _valid_straight_through()
    proposal["routing_decision"] = "PENDING_SECOND_PERSON_APPROVAL"
    proposal["rule_id"] = "RULE-BE04-ADDRESS-FROM-MASTER"
    proposal["field_diffs"] = [
        {
            "field": "creditor_address",
            "original": None,
            "proposed": "1 Example Street, Testville, 10001",
            "change_kind": "CONTENT",
        }
    ]
    proposal["beneficiary_modified"] = True
    proposal["escalation_reasons"] = ["BENEFICIARY_MODIFIED"]
    proposal["repaired_payload"]["creditor_address"] = "1 Example Street, Testville, 10001"
    proposal["repaired_payload"]["rejection_code"] = "BE04"
    return proposal


def _valid_unrepairable() -> dict[str, Any]:
    return {
        "contract_version": "1.0.0",
        "payment_id": "PAY-00000003",
        "status": "UNREPAIRABLE",
        "routing_decision": "UNREPAIRABLE",
        "rule_id": None,
        "rule_version": None,
        "config_hash": "a" * 64,
        "field_diffs": [],
        "beneficiary_modified": False,
        "escalation_reasons": [],
        "unrepairable_reason": "AMBIGUOUS_REFERENCE_MATCH",
        "idempotency_key": None,
        "repaired_payload": None,
    }


def _errors(validator: Draft202012Validator, instance: Any) -> list[str]:
    return [e.message for e in validator.iter_errors(instance)]


# --- Meta-validation and examples -------------------------------------------------


@pytest.mark.parametrize("name", ["payment", "proposal", "audit"])
def test_schema_is_valid_draft_2020_12(schemas, name) -> None:
    Draft202012Validator.check_schema(schemas[name])


def test_payment_examples_validate(payment_v, schemas) -> None:
    for example in schemas["payment"]["examples"]:
        assert _errors(payment_v, example) == []


def test_audit_examples_validate(audit_v, schemas) -> None:
    for example in schemas["audit"]["examples"]:
        assert _errors(audit_v, example) == []


def test_example_iban_is_synthetic_and_mod97_valid(schemas) -> None:
    iban = schemas["payment"]["examples"][0]["creditor_iban"].replace(" ", "").upper()
    rearranged = iban[4:] + iban[:4]
    assert int("".join(str(int(c, 36)) for c in rearranged)) % 97 == 1
    # Bank code must use the synthetic SYN-or-reserved range, not a registered bank code.
    assert iban[4:12] == "99900001"


# --- Payment contract -----------------------------------------------------------


def test_valid_payment_accepted(payment_v) -> None:
    assert _errors(payment_v, _valid_payment()) == []


def test_payment_accepts_raw_lower_case_iban_for_engine_normalisation(payment_v) -> None:
    payment = _valid_payment()
    payment["creditor_iban"] = "gb81 syn b6 0161 3319 2681 9"
    assert _errors(payment_v, payment) == []


@pytest.mark.parametrize(
    "field",
    ["payment_id", "amount", "currency", "customer_ref_id", "creditor_name", "value_date"],
)
def test_payment_rejects_missing_required_field(payment_v, field) -> None:
    payment = _valid_payment()
    del payment[field]
    assert _errors(payment_v, payment)


def test_payment_rejects_unknown_field(payment_v) -> None:
    payment = _valid_payment()
    payment["internal_note"] = "not in contract"
    assert _errors(payment_v, payment)


def test_payment_rejects_amount_as_json_number(payment_v) -> None:
    """Money must never be a binary float (A-4)."""
    payment = _valid_payment()
    payment["amount"] = 250.0
    assert _errors(payment_v, payment)


@pytest.mark.parametrize("amount", ["-5.00", "1,000.00", "12.3456", "01.00", ""])
def test_payment_rejects_malformed_amount(payment_v, amount) -> None:
    payment = _valid_payment()
    payment["amount"] = amount
    assert _errors(payment_v, payment)


@pytest.mark.parametrize("bad_id", ["PAY-1234567", "pay-00000001", "PAY-000000012"])
def test_payment_rejects_bad_payment_id(payment_v, bad_id) -> None:
    payment = _valid_payment()
    payment["payment_id"] = bad_id
    assert _errors(payment_v, payment)


def test_payment_rejects_unknown_message_type(payment_v) -> None:
    payment = _valid_payment()
    payment["message_type"] = "pain.001.001.09"
    assert _errors(payment_v, payment)


def test_payment_allows_null_address_and_clearing_code(payment_v) -> None:
    payment = _valid_payment()
    payment["clearing_code"] = None
    payment["creditor_address"] = None
    assert _errors(payment_v, payment) == []


# --- Repair proposal contract ---------------------------------------------------


def test_valid_proposals_accepted(proposal_v) -> None:
    for proposal in (_valid_straight_through(), _valid_pending(), _valid_unrepairable()):
        assert _errors(proposal_v, proposal) == [], proposal["status"]


def test_proposal_rejects_repair_to_amount(proposal_v) -> None:
    """R-2: amounts, currencies, value dates and debtors can never be repaired."""
    proposal = _valid_straight_through()
    proposal["field_diffs"] = [
        {"field": "amount", "original": "250.00", "proposed": "25.00", "change_kind": "CONTENT"}
    ]
    assert _errors(proposal_v, proposal)


@pytest.mark.parametrize("field", ["currency", "value_date", "debtor", "payment_id"])
def test_proposal_rejects_repair_to_non_beneficiary_field(proposal_v, field) -> None:
    proposal = _valid_straight_through()
    proposal["field_diffs"] = [
        {"field": field, "original": "x", "proposed": "y", "change_kind": "CONTENT"}
    ]
    assert _errors(proposal_v, proposal)


def test_unrepairable_cannot_claim_straight_through(proposal_v) -> None:
    proposal = _valid_unrepairable()
    proposal["routing_decision"] = "STRAIGHT_THROUGH_READY"
    assert _errors(proposal_v, proposal)


def test_unrepairable_must_carry_a_reason(proposal_v) -> None:
    proposal = _valid_unrepairable()
    proposal["unrepairable_reason"] = None
    assert _errors(proposal_v, proposal)


def test_unrepairable_must_not_carry_an_idempotency_key(proposal_v) -> None:
    proposal = _valid_unrepairable()
    proposal["idempotency_key"] = "c" * 64
    assert _errors(proposal_v, proposal)


def test_repair_proposed_requires_idempotency_key_and_rule(proposal_v) -> None:
    proposal = _valid_straight_through()
    proposal["idempotency_key"] = None
    assert _errors(proposal_v, proposal)
    proposal = _valid_straight_through()
    proposal["rule_id"] = None
    assert _errors(proposal_v, proposal)


def test_straight_through_cannot_have_escalation_reasons(proposal_v) -> None:
    proposal = _valid_straight_through()
    proposal["escalation_reasons"] = ["AMOUNT_ABOVE_THRESHOLD"]
    assert _errors(proposal_v, proposal)


def test_pending_requires_an_escalation_reason(proposal_v) -> None:
    proposal = _valid_pending()
    proposal["escalation_reasons"] = []
    assert _errors(proposal_v, proposal)


def test_straight_through_cannot_modify_beneficiary(proposal_v) -> None:
    proposal = _valid_straight_through()
    proposal["beneficiary_modified"] = True
    assert _errors(proposal_v, proposal)


def test_repaired_payload_must_be_a_valid_payment(proposal_v) -> None:
    proposal = _valid_straight_through()
    proposal["repaired_payload"]["amount"] = 250.0
    assert _errors(proposal_v, proposal)


def test_config_hash_must_be_sha256_hex(proposal_v) -> None:
    proposal = _valid_straight_through()
    proposal["config_hash"] = "not-a-hash"
    assert _errors(proposal_v, proposal)


def test_contract_version_is_pinned(proposal_v) -> None:
    proposal = _valid_straight_through()
    proposal["contract_version"] = "2.0.0"
    assert _errors(proposal_v, proposal)


# --- Audit event contract -------------------------------------------------------


def _valid_audit() -> dict[str, Any]:
    return copy.deepcopy(
        {
            "contract_version": "1.0.0",
            "event_id": "3f2b8c1e-9a4d-4e7b-8c2a-1d5e6f7a8b9c",
            "occurred_at": "2026-03-02T09:15:00Z",
            "event_type": "MCP_TOOL_CALL",
            "actor": {"actor_type": "MCP_CLIENT", "actor_id": "svc-workflow-01"},
            "payment_id": "PAY-00000001",
            "tool_name": "submit_repaired_payment",
            "required_scope": "payments:submit",
            "outcome": "DENIED",
            "rule_id": None,
            "config_hash": None,
            "idempotency_key": None,
            "approval_record_id": None,
            "masked_account": "****0130",
            "detail_code": "APPROVAL_RECORD_REQUIRED",
        }
    )


def test_valid_audit_event_accepted(audit_v) -> None:
    assert _errors(audit_v, _valid_audit()) == []


def test_audit_rejects_full_account_number(audit_v) -> None:
    """AC-14: an unmasked account identifier cannot be written."""
    event = _valid_audit()
    event["masked_account"] = "GB81SYNB60161331926819"
    assert _errors(audit_v, event)


@pytest.mark.parametrize("masked", ["***0130", "*****0130", "****013", "****01301"])
def test_audit_masked_account_shows_exactly_four_characters(audit_v, masked) -> None:
    """AC-14 says 'last four characters': exactly four visible, always four stars."""
    event = _valid_audit()
    event["masked_account"] = masked
    assert _errors(audit_v, event)


def test_audit_rejects_free_text_field(audit_v) -> None:
    event = _valid_audit()
    event["message"] = "Payee was Synthetic Creditor Delta"
    assert _errors(audit_v, event)


def test_audit_rejects_non_utc_timestamp(audit_v) -> None:
    event = _valid_audit()
    event["occurred_at"] = "2026-03-02T09:15:00+01:00"
    assert _errors(audit_v, event)


def test_audit_rejects_actor_id_with_spaces(audit_v) -> None:
    """Actor IDs are pseudonymous codes, never a person's name."""
    event = _valid_audit()
    event["actor"]["actor_id"] = "Synthetic Approver"
    assert _errors(audit_v, event)


def test_audit_rejects_unknown_tool(audit_v) -> None:
    event = _valid_audit()
    event["tool_name"] = "drop_all_payments"
    assert _errors(audit_v, event)
