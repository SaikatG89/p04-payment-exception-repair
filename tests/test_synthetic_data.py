"""Tests for the synthetic corpus generator and the committed data (Role 1, Task 1.5).

These tests check that the generator is deterministic, that its synthetic-only guards actually fire,
and that the committed data/ directory is exactly what the generator produces for the default seed.
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "generate_synthetic_data.py"
DATA = ROOT / "data"
FILES = [
    "ref_banks.json",
    "ref_accounts.json",
    "ref_customers.json",
    "sample_rejected_payments.json",
    "eval_exceptions.jsonl",
]


@pytest.fixture(scope="module")
def gen() -> ModuleType:
    spec = importlib.util.spec_from_file_location("generate_synthetic_data", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def built(gen):
    files, _, customers, samples, banks, cases = gen.build(gen.DEFAULT_SEED)
    return {
        "files": files,
        "customers": customers,
        "samples": samples,
        "banks": banks,
        "cases": cases,
    }


def _run(out_dir: Path, seed: int) -> subprocess.CompletedProcess:
    # Fixed argv list, no shell, and only this repository's own script.
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), "--seed", str(seed), "--out-dir", str(out_dir)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_generator_verifies_clean_for_default_seed(gen, built) -> None:
    errors, _ = gen.verify(built["customers"], built["banks"], built["samples"], built["cases"])
    assert errors == []


def test_same_seed_gives_byte_identical_output(tmp_path: Path) -> None:
    first, second = tmp_path / "a", tmp_path / "b"
    assert _run(first, 42).returncode == 0
    assert _run(second, 42).returncode == 0
    for name in FILES:
        assert (first / name).read_bytes() == (second / name).read_bytes(), name


def test_different_seed_changes_the_sample(tmp_path: Path) -> None:
    assert _run(tmp_path / "s42", 42).returncode == 0
    assert _run(tmp_path / "s7", 7).returncode == 0
    assert (tmp_path / "s42" / "sample_rejected_payments.json").read_bytes() != (
        tmp_path / "s7" / "sample_rejected_payments.json"
    ).read_bytes()


def test_committed_data_matches_generator_output(built) -> None:
    """data/ must be exactly what `generate_synthetic_data.py --seed 42` produces."""
    for name in FILES:
        committed = (DATA / name).read_bytes().decode("utf-8")
        assert committed == built["files"][name], f"{name} is stale; regenerate with the generator"


def test_sample_has_500_schema_valid_payments(gen, built) -> None:
    samples = built["samples"]
    assert len(samples) == gen.SAMPLE_SIZE == 500
    validators = gen._schema_validators()
    for payment in samples:
        assert list(validators["payment_exception"].iter_errors(payment)) == []


def test_eval_set_meets_minimum_size_and_ids_are_unique(gen, built) -> None:
    cases = built["cases"]
    assert len(cases) >= gen.MIN_EVAL_CASES
    ids = [c["case_id"] for c in cases]
    assert ids == sorted(ids) and len(set(ids)) == len(ids)


def test_eval_inputs_have_unique_payment_ids(built) -> None:
    """Regression guard for review finding R1-15: malformed cases once shared PAY-00000147."""
    ids = [c["input_payment"].get("payment_id") for c in built["cases"]]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    assert duplicates == []


def test_eval_lines_are_one_json_object_each(built) -> None:
    lines = built["files"]["eval_exceptions.jsonl"].splitlines()
    assert len(lines) == len(built["cases"])
    for line in lines:
        json.loads(line)


def test_routing_labels_follow_spec_rules(gen, built) -> None:
    """Routing re-derived from eval-spec §4, independently of the generator."""
    for case in built["cases"]:
        if case["expected_status"] == "UNREPAIRABLE":
            assert case["expected_routing"] == "UNREPAIRABLE"
            assert case["expected_rule_id"] is None and case["expected_repaired_fields"] == {}
            continue
        kinds = case["expected_change_kinds"]
        assert set(case["expected_repaired_fields"]) == set(kinds)
        beneficiary = any(kind == "CONTENT" for kind in kinds.values())
        payment = case["input_payment"]
        above = Decimal(payment["amount"]) > gen.THRESHOLDS[payment["currency"]]
        expected = (
            "PENDING_SECOND_PERSON_APPROVAL" if (beneficiary or above) else "STRAIGHT_THROUGH_READY"
        )
        assert case["expected_routing"] == expected, case["case_id"]
        assert case["expected_beneficiary_modified"] == beneficiary, case["case_id"]


def test_low_value_beneficiary_change_routes_for_approval(built) -> None:
    low = [c for c in built["cases"] if "LOW_VALUE_BENEFICIARY_CHANGE" in c["edge_tags"]]
    assert len(low) >= 2
    for case in low:
        assert case["input_payment"]["amount"] in ("1.00",)
        assert case["expected_routing"] == "PENDING_SECOND_PERSON_APPROVAL"
        assert case["expected_escalation_reasons"] == ["BENEFICIARY_MODIFIED"]


def test_retry_cases_include_the_maximum_of_thirty(built) -> None:
    counts = [c["force_retry_count"] for c in built["cases"] if c["force_retry_count"] > 0]
    assert max(counts) == 30
    assert all(
        c["expected_routing"] == "STRAIGHT_THROUGH_READY"
        for c in built["cases"]
        if c["force_retry_count"]
    )


def test_spaced_lower_case_iban_still_gets_bic_and_clearing(built) -> None:
    """Regression guard for review-log R1-06: country is read after IBAN normalisation."""
    case = next(c for c in built["cases"] if c["case_id"] == "EVAL-0001")
    payment = case["input_payment"]
    assert payment["creditor_iban"] == "de24 9990 0001 0000 0123 45"
    assert payment["creditor_bic"] == "SYNBDEFF"
    assert payment["clearing_code"] == "99900001"


def test_ambiguity_trap_is_present_in_bank_directory(built) -> None:
    shared = [
        b for b in built["banks"] if b["clearing_code"] == "55500001" and b["status"] == "VERIFIED"
    ]
    assert len(shared) == 2 and {b["country"] for b in shared} == {"DE"}


def test_unverified_customer_has_no_verified_iban(built) -> None:
    rows = [r for r in built["customers"] if r["customer_ref_id"] == "CUST-000006"]
    assert all(not (r["status"] == "VERIFIED" and r["iban"]) for r in rows)


def test_pii_scan_flags_non_synthetic_bank_identifier(gen) -> None:
    """A structurally valid IBAN with a registered-looking bank code must be rejected."""
    planted = [
        {
            "creditor_iban": gen.make_iban("DE", "37040044" + "0532013000"),
            "creditor_name": "Synthetic X",
        }
    ]
    errors = gen.pii_scan(planted, "test")
    assert any("non-synthetic bank identifier" in e for e in errors)


def test_pii_scan_flags_an_email_address(gen) -> None:
    errors = gen.pii_scan([{"note": "contact someone@example.com"}], "test")
    assert any("email" in e for e in errors)


def test_verify_flags_a_real_looking_name(gen, built) -> None:
    """Names are checked in verify(): every customer name must carry the Synthetic marker."""
    customers = [dict(row) for row in built["customers"]]
    customers[0] = dict(customers[0], legal_name="Jane Doe")
    errors, _ = gen.verify(customers, built["banks"], built["samples"], built["cases"])
    assert any("customer name is not synthetic" in e for e in errors)


def test_iban_helpers_round_trip(gen) -> None:
    valid = gen.iban("GB", 31926819, "601613")
    assert gen.is_valid_iban(valid)
    assert not gen.is_valid_iban(gen.corrupt_check_digits(valid))
    assert gen.is_valid_iban(
        gen.messy(valid)
    )  # spaced, lower-case form normalises to the same value
