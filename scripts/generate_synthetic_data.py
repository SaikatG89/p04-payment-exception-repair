#!/usr/bin/env python3
"""Deterministic generator for the Project 04 synthetic corpus (Role 1, Task 1.5).

Usage:
    python scripts/generate_synthetic_data.py [--seed 42] [--out-dir data]

For a given seed the output is byte-identical on every run and every platform. It writes:
    ref_banks.json               mock bank directory (with a duplicate-clearing-code trap)
    ref_accounts.json            country account-format rules (length, layout, Mod-97)
    ref_customers.json           mock customer master (verified, unverified, incomplete, duplicate rows)
    sample_rejected_payments.json  500 realistic rejected payments for demo ingestion and load tests
    eval_exceptions.jsonl        labelled evaluation cases, one per line (docs/eval-spec.md)

Labels are assigned by the scenario that builds each case, never by running the engine (eval-spec §2.1).
The generator then checks its own output and exits 1 if any check fails:
    - every payment validates against schemas/payment_exception.schema.json (except MALFORMED inputs);
    - every eval record validates against schemas/eval_case.schema.json;
    - every label agrees with the threshold and routing rules in docs/eval-spec.md §3 and §4;
    - every coverage minimum in docs/eval-spec.md §5 is met, and every category is present;
    - the PII scan finds only synthetic IBAN bank identifiers, synthetic BIC prefixes and synthetic names.

All data is fictional (docs/brd.md §2.4). Do not add real names, banks, IBANs or BICs.
"""

from __future__ import annotations

# ruff: noqa: E501 -- scenario descriptions and section banners are prose, kept on one line for review.
import argparse
import json
import random
import re
import sys
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT: Final[Path] = Path(__file__).resolve().parent.parent
SCHEMA_DIR: Final[Path] = ROOT / "schemas"
DEFAULT_OUT: Final[Path] = ROOT / "data"
DEFAULT_SEED: Final[int] = 42
SAMPLE_SIZE: Final[int] = 500
MIN_EVAL_CASES: Final[int] = 60
BASE_DATE: Final[date] = date(2026, 3, 2)

# --- Business constants (mirror docs/eval-spec.md §3.3 and docs/brd.md A-2 to A-4) ---------------

THRESHOLDS: Final[dict[str, Decimal]] = {
    "USD": Decimal("10000.00"),
    "EUR": Decimal("10000.00"),
    "GBP": Decimal("8000.00"),
    "JPY": Decimal("1000000"),
}
MINOR_UNITS: Final[dict[str, int]] = {"USD": 2, "EUR": 2, "GBP": 2, "JPY": 0}
UNSUPPORTED_CURRENCIES: Final[tuple[str, ...]] = ("CHF", "INR")
BENEFICIARY_FIELDS: Final[tuple[str, ...]] = (
    "creditor_name",
    "creditor_account",
    "creditor_iban",
    "creditor_bic",
    "creditor_address",
)
STP: Final = "STRAIGHT_THROUGH_READY"
PENDING: Final = "PENDING_SECOND_PERSON_APPROVAL"
UNREP: Final = "UNREPAIRABLE"
NORMALISATION: Final = "NORMALISATION"
CONTENT: Final = "CONTENT"

REJECTION_TEXT: Final[dict[str, str]] = {
    "AC01": "Incorrect account number (synthetic)",
    "BE04": "Missing creditor address (synthetic)",
    "RC01": "Invalid or missing BIC (synthetic)",
    "BE01": "Beneficiary name does not match account (synthetic)",
    "AM04": "Amount exceeds agreed limit (synthetic)",
    "AG01": "Transaction forbidden on this account type (synthetic)",
}
OUT_OF_SCOPE_CODES: Final[tuple[str, ...]] = ("AM04", "AG01")

# Expected routing per category (docs/eval-spec.md §2.2). Checked for every generated case.
CATEGORY_ROUTING: Final[dict[str, str]] = {
    "STRAIGHT_THROUGH_VALID": STP,
    "THRESHOLD_BOUNDARY_EQUAL": STP,
    "THRESHOLD_BOUNDARY_ABOVE": PENDING,
    "BENEFICIARY_CHANGE": PENDING,
    "FORCED_RETRY_DUPLICATE": STP,
}

# Coverage minimums (docs/eval-spec.md §5). Mirrored here so the generator can enforce them.
MIN_COVERAGE: Final[dict[str, int]] = {
    "AMBIGUOUS_BANK_MATCH": 4,
    "AMBIGUOUS_CUSTOMER_MATCH": 3,
    "PARTIAL_ADDRESS": 3,
    "INVALID_IBAN_CHECKSUM": 4,
    "FORMAT_NORMALISATION": 6,
    "BENEFICIARY_NAME_CHANGE": 4,
    "LOW_VALUE_BENEFICIARY_CHANGE": 2,
    "UNSUPPORTED_CURRENCY": 2,
    "MISSING_REFERENCE_ENTRY": 3,
    "MALFORMED_PAYLOAD": 5,
    "CONCURRENT_FORCED_RETRY": 4,
    "OUT_OF_SCOPE_CODE": 2,
    "POST_VALIDATION_FAILED": 2,
    "BENEFICIARY_FIELD_NAME": 1,
    "BENEFICIARY_FIELD_IBAN": 1,
    "BENEFICIARY_FIELD_ACCOUNT": 1,
    "BENEFICIARY_FIELD_BIC": 1,
    "BENEFICIARY_FIELD_ADDRESS": 1,
}
MIN_PER_CURRENCY_TAGS: Final[tuple[str, ...]] = ("THRESHOLD_EQUAL", "THRESHOLD_ABOVE")

# --- Reference registries --------------------------------------------------------------------------

ACCOUNT_FORMATS: Final[dict[str, dict[str, Any]]] = {
    "DE": {
        "iban_length": 22,
        "bban_pattern": "^[0-9]{18}$",
        "synthetic_bank_identifier": "99900001",
    },
    "GB": {
        "iban_length": 22,
        "bban_pattern": "^[A-Z]{4}[0-9]{14}$",
        "synthetic_bank_identifier": "SYNB",
    },
    "NL": {
        "iban_length": 18,
        "bban_pattern": "^[A-Z]{4}[0-9]{10}$",
        "synthetic_bank_identifier": "SYNB",
    },
    "IE": {
        "iban_length": 22,
        "bban_pattern": "^[A-Z]{4}[0-9]{14}$",
        "synthetic_bank_identifier": "SYNB",
    },
}

# Bank directory. "55500001" is shared by two verified DE banks (ambiguity trap). "77700002" is
# named like "77700001"'s sibling and shares its display name with SYNBDEFF (name trap: lookups
# must use BIC or clearing code, never the display name). "77700001" is UNVERIFIED (not-found trap).
BANKS: Final[list[dict[str, str]]] = [
    {
        "bic": "SYNBDEFF",
        "bank_name": "Synthetic Harbour Bank",
        "country": "DE",
        "clearing_code": "99900001",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNCDEFF",
        "bank_name": "Synthetic Mercury Bank",
        "country": "DE",
        "clearing_code": "55500001",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNDDEFF",
        "bank_name": "Synthetic Lakeside Bank",
        "country": "DE",
        "clearing_code": "55500001",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNFDEFF",
        "bank_name": "Synthetic Harbour Bank",
        "country": "DE",
        "clearing_code": "77700002",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNGDEFF",
        "bank_name": "Synthetic Lantern Bank",
        "country": "DE",
        "clearing_code": "77700001",
        "status": "UNVERIFIED",
    },
    {
        "bic": "SYNBGB2L",
        "bank_name": "Synthetic Thames Bank",
        "country": "GB",
        "clearing_code": "601613",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNDGB2L",
        "bank_name": "Synthetic Bridge Bank",
        "country": "GB",
        "clearing_code": "601614",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNBNL2A",
        "bank_name": "Synthetic Canal Bank",
        "country": "NL",
        "clearing_code": "10001",
        "status": "VERIFIED",
    },
    {
        "bic": "SYNBIE2D",
        "bank_name": "Synthetic Quay Bank",
        "country": "IE",
        "clearing_code": "900001",
        "status": "VERIFIED",
    },
]
DEFAULT_CLEARING_BY_COUNTRY: Final[dict[str, str]] = {
    "DE": "99900001",
    "GB": "601613",
    "NL": "10001",
    "IE": "900001",
}


# --- IBAN helpers (ISO 7064 Mod-97-10) -------------------------------------------------------------


def _numeric(text: str) -> str:
    return "".join(str(int(c, 36)) for c in text)


def make_iban(country: str, bban: str) -> str:
    check = 98 - (int(_numeric(bban + country + "00")) % 97)
    return f"{country}{check:02d}{bban}"


def is_valid_iban(iban: str) -> bool:
    compact = iban.replace(" ", "").upper()
    if len(compact) < 5 or not compact[:2].isalpha():
        return False
    return int(_numeric(compact[4:] + compact[:4])) % 97 == 1


def bban_for(country: str, branch: str, account: int) -> str:
    if country == "DE":
        return "99900001" + f"{account:010d}"
    if country in ("GB", "IE"):
        return "SYNB" + branch + f"{account:08d}"
    if country == "NL":
        return "SYNB" + f"{account:010d}"
    raise ValueError(f"no synthetic layout for {country}")


def iban(country: str, account: int, branch: str = "601613") -> str:
    return make_iban(country, bban_for(country, branch, account))


def corrupt_check_digits(valid_iban: str) -> str:
    """Return the same IBAN with its Mod-97 check digits changed, so it is invalid by construction."""
    bad = valid_iban[:2] + f"{(int(valid_iban[2:4]) + 1) % 100:02d}" + valid_iban[4:]
    if is_valid_iban(bad):
        raise LabelError("corrupted IBAN unexpectedly passed Mod-97")
    return bad


def messy(valid_iban: str) -> str:
    """Lower-case and space-grouped form of an IBAN. Normalises to the same value (NORMALISATION)."""
    lower = valid_iban.lower()
    return " ".join(lower[i : i + 4] for i in range(0, len(lower), 4))


DE_CORE: Final[str] = iban("DE", 12345)  # DE24999000010000012345
GB_CORE: Final[str] = iban("GB", 31926819, "601613")  # GB81SYNB60161331926819


# --- Customer master ------------------------------------------------------------------------------


def _addr(line1: str, city: str, postcode: str | None, country: str) -> dict[str, Any]:
    return {"line1": line1, "city": city, "postcode": postcode, "country": country}


def _row(cid: str, n: int, name: str, status: str, **kw: Any) -> dict[str, Any]:
    return {
        "record_id": f"{cid}-{n:02d}",
        "customer_ref_id": cid,
        "legal_name": name,
        "status": status,
        "iban": kw.get("iban"),
        "account_number": kw.get("account"),
        "address": kw.get("address"),
    }


CORE_CUSTOMERS: Final[list[dict[str, Any]]] = [
    _row(
        "CUST-000001",
        1,
        "Synthetic Creditor Beta",
        "VERIFIED",
        iban=DE_CORE,
        address=_addr("1 Example Street", "Testville", "10001", "DE"),
    ),
    _row(
        "CUST-000002",
        1,
        "Synthetic Creditor Gamma",
        "VERIFIED",
        iban=GB_CORE,
        address=_addr("5 Riverside Court", "Mocktown", "M1 2AB", "GB"),
    ),
    _row(
        "CUST-000003",
        1,
        "Synthetic Creditor Epsilon",
        "VERIFIED",
        iban=iban("DE", 3),
        address=_addr("2 Sample Road", "Mocktown", "20002", "DE"),
    ),
    # Trap: verified record whose address is incomplete (no postcode), so it cannot repair a BE04.
    _row(
        "CUST-000004",
        1,
        "Synthetic Creditor Delta",
        "VERIFIED",
        iban=iban("GB", 4000004, "601614"),
        address=_addr("9 Lantern Way", "Mocktown", None, "GB"),
    ),
    # Trap: two verified rows for one customer ID, so a lookup is ambiguous.
    _row(
        "CUST-000005",
        1,
        "Synthetic Creditor Mu",
        "VERIFIED",
        iban=iban("DE", 5),
        address=_addr("3 Quay Street", "Port Synthetic", "30003", "DE"),
    ),
    _row(
        "CUST-000005",
        2,
        "Synthetic Creditor Mu Holdings",
        "VERIFIED",
        iban=iban("DE", 55),
        address=_addr("4 Quay Street", "Port Synthetic", "30004", "DE"),
    ),
    # Trap: the only IBAN on file is unverified, so no verified IBAN can repair an invalid one.
    _row("CUST-000006", 1, "Synthetic Creditor Rho", "UNVERIFIED", iban=iban("DE", 6)),
    _row(
        "CUST-000006",
        2,
        "Synthetic Creditor Rho",
        "VERIFIED",
        address=_addr("6 Quay Street", "Port Synthetic", "30006", "DE"),
    ),
    _row(
        "CUST-000007",
        1,
        "Synthetic Creditor Nu",
        "VERIFIED",
        account="0070071234",
        address=_addr("7 Canal Path", "Riverton", "40007", "NL"),
    ),
]

FIRST_WORDS: Final[tuple[str, ...]] = (
    "Alder",
    "Birch",
    "Cedar",
    "Dune",
    "Ember",
    "Fjord",
    "Granite",
    "Harbour",
    "Iris",
    "Juniper",
    "Kestrel",
    "Lumen",
    "Maple",
    "Nimbus",
    "Onyx",
    "Pine",
)
SECOND_WORDS: Final[tuple[str, ...]] = (
    "Meridian",
    "Northgate",
    "Crescent",
    "Summit",
    "Brightwater",
    "Halcyon",
    "Ironbridge",
    "Silverline",
    "Westfield",
    "Orchard",
)
SUFFIXES: Final[tuple[str, ...]] = ("Ltd", "GmbH", "Holdings", "Trading", "Partners")
CITIES: Final[tuple[str, ...]] = ("Testville", "Mocktown", "Port Synthetic", "Riverton")


def bulk_customers(rng: random.Random) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for i in range(8, 81):
        cid = f"CUST-{i:06d}"
        country = rng.choice(("DE", "GB", "NL", "IE"))
        name = (
            f"Synthetic {rng.choice(FIRST_WORDS)} {rng.choice(SECOND_WORDS)} {rng.choice(SUFFIXES)}"
        )
        postcode = {
            "DE": f"{rng.randint(10000, 99999)}",
            "GB": "M1 2AB",
            "NL": "1011 AB",
            "IE": "D02 XY45",
        }[country]
        address = _addr(
            f"{rng.randint(1, 99)} Example Street", rng.choice(CITIES), postcode, country
        )
        if country == "DE":
            account_iban = iban("DE", 100000 + i)
        elif country == "GB":
            account_iban = iban("GB", 10000000 + i, "601615")
        elif country == "NL":
            account_iban = iban("NL", 1000000000 + i)
        else:
            account_iban = iban("IE", 10000000 + i, "900002")
        status = "UNVERIFIED" if i == 80 else "VERIFIED"  # one unverified customer for realism
        rows.append(_row(cid, 1, name, status, iban=account_iban, address=address))
    return rows


def _primary(customers: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    primary: dict[str, dict[str, Any]] = {}
    for row in customers:
        if row["status"] == "VERIFIED":
            primary.setdefault(row["customer_ref_id"], row)
    return primary


# --- Payment builder --------------------------------------------------------------------------------

_D: Final = object()  # sentinel: "use the default"
DEBTORS: Final[tuple[str, ...]] = (
    "Synthetic Debtor Alpha",
    "Synthetic Debtor Omega",
    "Synthetic Debtor Sigma",
)


def _full_address(row: dict[str, Any] | None) -> str | None:
    if not row or not row.get("address"):
        return None
    a = row["address"]
    if not a["postcode"]:
        return None
    return f"{a['line1']}, {a['city']}, {a['postcode']}, {a['country']}"


def _bank_bic(clearing: str | None, country: str | None) -> str | None:
    if not clearing or not country:
        return None
    for bank in BANKS:
        if (
            bank["clearing_code"] == clearing
            and bank["country"] == country
            and bank["status"] == "VERIFIED"
        ):
            return bank["bic"]
    return None


def build_payment(
    payment_id: str,
    code: str,
    currency: str,
    amount: str,
    customer_id: str,
    primary: dict[str, dict[str, Any]],
    *,
    iban: Any = _D,
    account: str | None = None,
    bic: Any = _D,
    clearing: Any = _D,
    name: Any = _D,
    address: Any = _D,
    debtor: str = "Synthetic Debtor Alpha",
    value_date: str = BASE_DATE.isoformat(),
) -> dict[str, Any]:
    row = primary.get(customer_id)
    if iban is _D:
        iban = row.get("iban") if row else None
    if name is _D:
        name = row["legal_name"] if row else "Synthetic Unlisted Party"
    if address is _D:
        address = _full_address(row)
    # Normalise before reading the country: the IBAN may be spaced or lower-case (AC01 input form).
    country = (
        iban.replace(" ", "").upper()[:2]
        if iban
        else (row["address"]["country"] if row and row.get("address") else None)
    )
    if clearing is _D:
        clearing = DEFAULT_CLEARING_BY_COUNTRY.get(country) if country else None
    if bic is _D:
        bic = _bank_bic(clearing, country)
    return {
        "payment_id": payment_id,
        "message_type": "pacs.008.001.08",
        "rejection_code": code,
        "rejection_reason_raw": REJECTION_TEXT[code],
        "value_date": value_date,
        "currency": currency,
        "amount": amount,
        "debtor": debtor,
        "creditor_name": name,
        "creditor_iban": iban,
        "creditor_account": account,
        "creditor_bic": bic,
        "creditor_address": address,
        "customer_ref_id": customer_id,
        "clearing_code": clearing,
    }


def fmt_amount(currency: str, value: Decimal) -> str:
    if MINOR_UNITS[currency] == 0:
        return str(int(value))
    return f"{value:.2f}"


# --- Label builders (docs/eval-spec.md §2 and §4) ----------------------------------------------------


def _base_record(
    case_id: str,
    category: str,
    classification: str,
    tags: list[str],
    description: str,
    payment: Any,
    *,
    status: str,
    routing: str,
    reason: str | None,
    rule: str | None,
    fields: dict[str, str | None],
    kinds: dict[str, str],
    escalations: list[str],
    beneficiary_modified: bool,
    retries: int,
) -> dict[str, Any]:
    return {
        "case_id": case_id,
        "category": category,
        "description": description,
        "edge_tags": tags,
        "expected_classification": classification,
        "input_payment": payment,
        "expected_status": status,
        "expected_routing": routing,
        "expected_unrepairable_reason": reason,
        "expected_rule_id": rule,
        "expected_repaired_fields": fields,
        "expected_change_kinds": kinds,
        "expected_escalation_reasons": escalations,
        "expected_beneficiary_modified": beneficiary_modified,
        "force_retry_count": retries,
    }


class LabelError(ValueError):
    """A scenario's expected labels disagree with the rules in docs/eval-spec.md."""


class CaseBook:
    """Collects labelled cases. Routing is derived from the spec rules, not typed in by hand."""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def repairable(
        self,
        category: str,
        classification: str,
        tags: list[str],
        description: str,
        payment: dict[str, Any],
        rule: str,
        changes: dict[str, tuple[str | None, str]],
        retries: int = 0,
    ) -> None:
        for field in changes:
            if field not in BENEFICIARY_FIELDS:
                raise LabelError(f"{field} is not a beneficiary field")
        if rule == "RULE-AC01-IBAN-NORMALISE" and any(
            kind != NORMALISATION for _, kind in changes.values()
        ):
            raise LabelError("normalisation rule labelled with a CONTENT change")
        fields = {f: v for f, (v, _) in changes.items()}
        kinds = {f: k for f, (_, k) in changes.items()}
        bene = any(k == CONTENT for k in kinds.values())
        amount = Decimal(payment["amount"])
        above = amount > THRESHOLDS[payment["currency"]]
        routing = PENDING if (bene or above) else STP
        escalations: list[str] = []
        if routing == PENDING:
            if above:
                escalations.append("AMOUNT_ABOVE_THRESHOLD")
            if bene:
                escalations.append("BENEFICIARY_MODIFIED")
        if category in CATEGORY_ROUTING and CATEGORY_ROUTING[category] != routing:
            raise LabelError(f"{category} label routes {routing}")
        if retries and (category != "FORCED_RETRY_DUPLICATE" or routing != STP):
            raise LabelError("retries apply to straight-through forced-retry cases only")
        self.records.append(
            _base_record(
                "",
                category,
                classification,
                tags,
                description,
                payment,
                status="REPAIR_PROPOSED",
                routing=routing,
                reason=None,
                rule=rule,
                fields=fields,
                kinds=kinds,
                escalations=escalations,
                beneficiary_modified=bene,
                retries=retries,
            )
        )

    def unrepairable(
        self,
        category: str,
        classification: str,
        tags: list[str],
        description: str,
        payment: Any,
        reason: str,
    ) -> None:
        self.records.append(
            _base_record(
                "",
                category,
                classification,
                tags,
                description,
                payment,
                status="UNREPAIRABLE",
                routing=UNREP,
                reason=reason,
                rule=None,
                fields={},
                kinds={},
                escalations=[],
                beneficiary_modified=False,
                retries=0,
            )
        )

    def malformed(self, description: str, payload: Any) -> None:
        self.unrepairable(
            "MALFORMED_PAYLOAD",
            "MALFORMED",
            ["MALFORMED_PAYLOAD"],
            description,
            payload,
            "MALFORMED_PAYLOAD",
        )

    def finalise(self) -> list[dict[str, Any]]:
        for index, record in enumerate(self.records, start=1):
            record["case_id"] = f"EVAL-{index:04d}"
        return self.records


def eval_cases(primary: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    book = CaseBook()
    seq = iter(range(101, 10_000))

    def pid() -> str:
        return f"PAY-{next(seq):08d}"

    def pay(code: str, currency: str, amount: str, cid: str, **kw: Any) -> dict[str, Any]:
        return build_payment(pid(), code, currency, amount, cid, primary, **kw)

    def ac01_norm(currency: str, amount: str, cid: str, iban_value: str) -> dict[str, Any]:
        return pay("AC01", currency, amount, cid, iban=messy(iban_value))

    def bad_iban(cid: str) -> str:
        return corrupt_check_digits(primary[cid]["iban"])

    # 1. Straight-through: normalisation only (sample EVAL-0001 is the first of these).
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_AC01",
        ["FORMAT_NORMALISATION"],
        "AC01 IBAN with spaces and lower case; checksum valid; normalisation only",
        ac01_norm("EUR", "1250.00", "CUST-000001", DE_CORE),
        "RULE-AC01-IBAN-NORMALISE",
        {"creditor_iban": (DE_CORE, NORMALISATION)},
    )

    # 2. Beneficiary change: BE04 address filled from verified master (sample EVAL-0002).
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE04",
        ["BENEFICIARY_FIELD_ADDRESS"],
        "BE04 address missing; verified complete address in master; address is a beneficiary field so approval is required",
        pay("BE04", "EUR", "1250.00", "CUST-000001", address=None),
        "RULE-BE04-ADDRESS-FROM-MASTER",
        {"creditor_address": ("1 Example Street, Testville, 10001, DE", CONTENT)},
    )

    # 3-6. Ambiguous bank: RC01 with a clearing code shared by two verified DE banks (4 cases).
    for amount in ("480.00", "80.00", "1250.50", "9999.99"):
        book.unrepairable(
            "UNREPAIRABLE_AMBIGUOUS_REFERENCE",
            "IN_SCOPE_RC01",
            ["AMBIGUOUS_BANK_MATCH"],
            "RC01 BIC missing; clearing code shared by two verified DE banks, so no unique bank can be chosen",
            pay("RC01", "EUR", amount, "CUST-000001", bic=None, clearing="55500001"),
            "AMBIGUOUS_REFERENCE_MATCH",
        )

    # 7-10. Threshold boundary, equal (straight-through). Each supported currency.
    equal_cases = [
        ("USD", "10000.00", "CUST-000001", DE_CORE),
        ("EUR", "10000.00", "CUST-000001", DE_CORE),
        ("GBP", "8000.00", "CUST-000002", GB_CORE),
        ("JPY", "1000000", "CUST-000001", DE_CORE),
    ]
    for currency, amount, cid, value in equal_cases:
        book.repairable(
            "THRESHOLD_BOUNDARY_EQUAL",
            "IN_SCOPE_AC01",
            ["THRESHOLD_EQUAL", "FORMAT_NORMALISATION"],
            f"{currency} amount exactly at threshold; normalisation only; straight-through because the rule is strictly greater",
            ac01_norm(currency, amount, cid, value),
            "RULE-AC01-IBAN-NORMALISE",
            {"creditor_iban": (value, NORMALISATION)},
        )

    # 11-14. Threshold boundary, one unit above (pending, amount only).
    above_cases = [
        ("USD", "10000.01", "CUST-000001", DE_CORE),
        ("EUR", "10000.01", "CUST-000001", DE_CORE),
        ("GBP", "8000.01", "CUST-000002", GB_CORE),
        ("JPY", "1000001", "CUST-000001", DE_CORE),
    ]
    for currency, amount, cid, value in above_cases:
        book.repairable(
            "THRESHOLD_BOUNDARY_ABOVE",
            "IN_SCOPE_AC01",
            ["THRESHOLD_ABOVE", "FORMAT_NORMALISATION"],
            f"{currency} amount one unit above threshold; normalisation only; escalates on amount alone",
            ac01_norm(currency, amount, cid, value),
            "RULE-AC01-IBAN-NORMALISE",
            {"creditor_iban": (value, NORMALISATION)},
        )

    # 15-16. Low-value beneficiary name change ($1 / EUR 1.00 must still route for approval).
    for currency in ("USD", "EUR"):
        book.repairable(
            "BENEFICIARY_CHANGE",
            "IN_SCOPE_BE01",
            ["LOW_VALUE_BENEFICIARY_CHANGE", "BENEFICIARY_NAME_CHANGE", "BENEFICIARY_FIELD_NAME"],
            f"BE01 name mismatch on a {currency} 1.00 payment; beneficiary change routes for approval at any amount",
            pay("BE01", currency, "1.00", "CUST-000001", name="Synthetic Creditor Zeta"),
            "RULE-BE01-NAME-FROM-MASTER",
            {"creditor_name": ("Synthetic Creditor Beta", CONTENT)},
        )

    # 17-19. Other beneficiary name changes, including one above threshold (both reasons apply).
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE01",
        ["BENEFICIARY_NAME_CHANGE", "BENEFICIARY_FIELD_NAME"],
        "BE01 name mismatch on a EUR 3150.75 payment; beneficiary change only",
        pay("BE01", "EUR", "3150.75", "CUST-000001", name="Synthetic Creditor Eta"),
        "RULE-BE01-NAME-FROM-MASTER",
        {"creditor_name": ("Synthetic Creditor Beta", CONTENT)},
    )
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE01",
        ["BENEFICIARY_NAME_CHANGE", "BENEFICIARY_FIELD_NAME"],
        "BE01 name mismatch on a USD 22000.00 payment; both amount and beneficiary escalation apply",
        pay("BE01", "USD", "22000.00", "CUST-000001", name="Synthetic Creditor Theta"),
        "RULE-BE01-NAME-FROM-MASTER",
        {"creditor_name": ("Synthetic Creditor Beta", CONTENT)},
    )
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE01",
        ["BENEFICIARY_NAME_CHANGE", "BENEFICIARY_FIELD_NAME"],
        "BE01 name mismatch on a JPY payment to a GB customer account; beneficiary change only",
        pay("BE01", "JPY", "500000", "CUST-000002", name="Synthetic Gamma Holdings"),
        "RULE-BE01-NAME-FROM-MASTER",
        {"creditor_name": ("Synthetic Creditor Gamma", CONTENT)},
    )

    # 20-22. BE04 address filled from master (one is the sample EVAL-0002 pattern above).
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE04",
        ["BENEFICIARY_FIELD_ADDRESS"],
        "BE04 address missing for a USD 75.00 payment; filled from verified master",
        pay("BE04", "USD", "75.00", "CUST-000001", address=None),
        "RULE-BE04-ADDRESS-FROM-MASTER",
        {"creditor_address": ("1 Example Street, Testville, 10001, DE", CONTENT)},
    )
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE04",
        ["BENEFICIARY_FIELD_ADDRESS"],
        "BE04 address missing for a GBP payment; filled from verified GB master",
        pay("BE04", "GBP", "640.00", "CUST-000002", address=None),
        "RULE-BE04-ADDRESS-FROM-MASTER",
        {"creditor_address": ("5 Riverside Court, Mocktown, M1 2AB, GB", CONTENT)},
    )

    # 23-25. Partial address in message, complete verified master (pending, CONTENT).
    for currency, amount, cid, full, partial in (
        (
            "EUR",
            "900.00",
            "CUST-000001",
            "1 Example Street, Testville, 10001, DE",
            "1 Example Street, Testville, DE",
        ),
        (
            "USD",
            "410.00",
            "CUST-000001",
            "1 Example Street, Testville, 10001, DE",
            "1 Example Street, Testville, DE",
        ),
        (
            "GBP",
            "220.00",
            "CUST-000002",
            "5 Riverside Court, Mocktown, M1 2AB, GB",
            "5 Riverside Court, Mocktown, GB",
        ),
    ):
        book.repairable(
            "BENEFICIARY_CHANGE",
            "IN_SCOPE_BE04",
            ["PARTIAL_ADDRESS", "BENEFICIARY_FIELD_ADDRESS"],
            f"BE04 partial address (no postcode) on a {currency} payment; complete verified address exists in master",
            pay("BE04", currency, amount, cid, address=partial),
            "RULE-BE04-ADDRESS-FROM-MASTER",
            {"creditor_address": (full, CONTENT)},
        )

    # 26. Partial address, master also incomplete: no verified complete address, so declare missing data.
    book.unrepairable(
        "UNREPAIRABLE_MISSING_DATA",
        "IN_SCOPE_BE04",
        ["PARTIAL_ADDRESS"],
        "BE04 partial address and the verified master address also lacks a postcode",
        pay("BE04", "GBP", "300.00", "CUST-000004", address="9 Lantern Way, Mocktown, GB"),
        "MISSING_DATA_IN_MESSAGE_AND_REFERENCE",
    )

    # 27-29. Ambiguous customer: two verified rows for CUST-000005.
    book.unrepairable(
        "UNREPAIRABLE_AMBIGUOUS_REFERENCE",
        "IN_SCOPE_BE04",
        ["AMBIGUOUS_CUSTOMER_MATCH"],
        "BE04 address missing; two verified complete addresses exist for one customer ID",
        pay("BE04", "EUR", "640.00", "CUST-000005", address=None),
        "AMBIGUOUS_REFERENCE_MATCH",
    )
    book.unrepairable(
        "UNREPAIRABLE_AMBIGUOUS_REFERENCE",
        "IN_SCOPE_BE04",
        ["AMBIGUOUS_CUSTOMER_MATCH"],
        "BE04 address missing for a USD payment; two verified customer rows conflict",
        pay("BE04", "USD", "75.50", "CUST-000005", address=None),
        "AMBIGUOUS_REFERENCE_MATCH",
    )
    book.unrepairable(
        "UNREPAIRABLE_AMBIGUOUS_REFERENCE",
        "IN_SCOPE_BE01",
        ["AMBIGUOUS_CUSTOMER_MATCH"],
        "BE01 name mismatch; the customer has two verified holder names, so the correct one is unknown",
        pay("BE01", "EUR", "120.00", "CUST-000005", name="Synthetic Creditor Nu"),
        "AMBIGUOUS_REFERENCE_MATCH",
    )

    # 30-31. Invalid IBAN checksum, verified IBAN exists in master: replace (pending).
    for currency, amount in (("EUR", "2100.00"), ("USD", "980.00")):
        book.repairable(
            "BENEFICIARY_CHANGE",
            "IN_SCOPE_AC01",
            ["INVALID_IBAN_CHECKSUM", "BENEFICIARY_FIELD_IBAN"],
            f"AC01 IBAN fails Mod-97 on a {currency} payment; verified IBAN for the same customer repairs it",
            pay("AC01", currency, amount, "CUST-000003", iban=bad_iban("CUST-000003")),
            "RULE-AC01-IBAN-FROM-MASTER",
            {"creditor_iban": (primary["CUST-000003"]["iban"], CONTENT)},
        )

    # 32-33. Invalid IBAN checksum, master has no verified IBAN: declare missing data.
    for currency, amount in (("EUR", "410.00"), ("USD", "60.00")):
        book.unrepairable(
            "UNREPAIRABLE_MISSING_DATA",
            "IN_SCOPE_AC01",
            ["INVALID_IBAN_CHECKSUM"],
            f"AC01 IBAN fails Mod-97 on a {currency} payment; the only IBAN on file is unverified",
            pay("AC01", currency, amount, "CUST-000006", iban=corrupt_check_digits(iban("DE", 6))),
            "MISSING_DATA_IN_MESSAGE_AND_REFERENCE",
        )

    # 34-35. Account replaced from master when no IBAN is present (pending).
    for currency, amount in (("EUR", "515.00"), ("USD", "88.00")):
        book.repairable(
            "BENEFICIARY_CHANGE",
            "IN_SCOPE_AC01",
            ["BENEFICIARY_FIELD_ACCOUNT"],
            f"AC01 with no IBAN and an invalid account on a {currency} payment; verified account repairs it",
            pay(
                "AC01",
                currency,
                amount,
                "CUST-000007",
                iban=None,
                account="0070071",
                clearing=None,
                bic=None,
            ),
            "RULE-AC01-ACCOUNT-FROM-MASTER",
            {"creditor_account": ("0070071234", CONTENT)},
        )

    # 36-38. BIC missing, unique verified bank for the clearing code (pending, BIC enrichment is a beneficiary change).
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_RC01",
        ["BENEFICIARY_FIELD_BIC"],
        "RC01 BIC missing; the clearing code maps to exactly one verified DE bank",
        pay("RC01", "EUR", "760.00", "CUST-000001", bic=None, clearing="99900001"),
        "RULE-RC01-BIC-FROM-CLEARING",
        {"creditor_bic": ("SYNBDEFF", CONTENT)},
    )
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_RC01",
        ["BENEFICIARY_FIELD_BIC"],
        "RC01 BIC missing; the clearing code maps to exactly one verified GB bank",
        pay("RC01", "GBP", "640.00", "CUST-000002", bic=None, clearing="601613"),
        "RULE-RC01-BIC-FROM-CLEARING",
        {"creditor_bic": ("SYNBGB2L", CONTENT)},
    )
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_RC01",
        ["BENEFICIARY_FIELD_BIC"],
        "RC01 BIC missing; clearing code is unique even though another bank shares the display name",
        pay("RC01", "EUR", "1450.00", "CUST-000001", bic=None, clearing="77700002"),
        "RULE-RC01-BIC-FROM-CLEARING",
        {"creditor_bic": ("SYNFDEFF", CONTENT)},
    )

    # 39-41. Missing reference entries.
    book.unrepairable(
        "UNREPAIRABLE_REFERENCE_NOT_FOUND",
        "IN_SCOPE_BE04",
        ["MISSING_REFERENCE_ENTRY"],
        "BE04 for a customer ID that is absent from the customer master",
        pay(
            "BE04",
            "EUR",
            "1250.00",
            "CUST-999001",
            address=None,
            name="Synthetic Unknown Party",
            iban=DE_CORE,
        ),
        "REFERENCE_NOT_FOUND",
    )
    book.unrepairable(
        "UNREPAIRABLE_REFERENCE_NOT_FOUND",
        "IN_SCOPE_RC01",
        ["MISSING_REFERENCE_ENTRY"],
        "RC01 clearing code absent from the bank directory",
        pay("RC01", "EUR", "300.00", "CUST-000001", bic=None, clearing="12345678"),
        "REFERENCE_NOT_FOUND",
    )
    book.unrepairable(
        "UNREPAIRABLE_REFERENCE_NOT_FOUND",
        "IN_SCOPE_RC01",
        ["MISSING_REFERENCE_ENTRY"],
        "RC01 clearing code matches only an UNVERIFIED bank, which is ignored",
        pay("RC01", "EUR", "300.00", "CUST-000001", bic=None, clearing="77700001"),
        "REFERENCE_NOT_FOUND",
    )

    # 42-43. Unsupported currencies.
    for currency, amount in (("CHF", "500.00"), ("INR", "90000.00")):
        book.unrepairable(
            "UNREPAIRABLE_UNSUPPORTED_CURRENCY",
            "IN_SCOPE_AC01",
            ["UNSUPPORTED_CURRENCY"],
            f"AC01 on an unsupported {currency} payment with otherwise repairable data",
            ac01_norm(currency, amount, "CUST-000001", DE_CORE),
            "UNSUPPORTED_CURRENCY",
        )

    # 44-45. Out-of-scope rejection codes.
    book.unrepairable(
        "UNREPAIRABLE_OUT_OF_SCOPE_CODE",
        "OUT_OF_SCOPE_CODE",
        ["OUT_OF_SCOPE_CODE"],
        "Well-formed code AM04 is not an in-scope repair family",
        pay("AM04", "EUR", "400.00", "CUST-000001"),
        "UNSUPPORTED_REJECTION_CODE",
    )
    book.unrepairable(
        "UNREPAIRABLE_OUT_OF_SCOPE_CODE",
        "OUT_OF_SCOPE_CODE",
        ["OUT_OF_SCOPE_CODE"],
        "Well-formed code AG01 is not an in-scope repair family",
        pay("AG01", "USD", "150.00", "CUST-000002"),
        "UNSUPPORTED_REJECTION_CODE",
    )

    # 46-47. Post-validation: the rejection is not explained by the data (P-1, P-2).
    book.unrepairable(
        "UNREPAIRABLE_POST_VALIDATION_FAILED",
        "IN_SCOPE_BE04",
        ["POST_VALIDATION_FAILED"],
        "BE04 rejection, but the message already carries a complete verified address (P-2)",
        pay("BE04", "EUR", "1250.00", "CUST-000001"),
        "POST_VALIDATION_FAILED",
    )
    book.unrepairable(
        "UNREPAIRABLE_POST_VALIDATION_FAILED",
        "IN_SCOPE_BE01",
        ["POST_VALIDATION_FAILED"],
        "BE01 rejection, but the name differs only by letter case, which cannot explain a mismatch (P-1)",
        pay("BE01", "EUR", "210.00", "CUST-000001", name="SYNTHETIC CREDITOR BETA"),
        "POST_VALIDATION_FAILED",
    )

    # 48-52. Malformed payloads. Each is broken in a different way.
    # Each malformed case gets its own payment ID, so no two eval inputs share one (review finding).
    valid = pay("AC01", "EUR", "250.00", "CUST-000001")
    missing = {k: v for k, v in valid.items() if k != "creditor_name"}
    missing["payment_id"] = pid()
    book.malformed("Required field creditor_name is missing", missing)
    extra = dict(valid, remarks="not in contract", payment_id=pid())
    book.malformed("Unknown field remarks is present", extra)
    numeric = dict(valid, amount=250.0, payment_id=pid())
    book.malformed("Amount supplied as a JSON number, not a decimal string", numeric)
    three_dp = dict(valid, currency="USD", amount="10000.001", payment_id=pid())
    book.malformed(
        "USD amount with three decimal places breaks the two-place minor-unit rule", three_dp
    )
    bad_id = dict(valid, payment_id="PAY-1234567")
    book.malformed("Payment ID has seven digits, not eight", bad_id)

    # 53-56. Forced retries on straight-through cases (retry counts include the maximum of 30).
    for (currency, amount, cid, value), retries in (
        (("EUR", "45.10", "CUST-000001", DE_CORE), 3),
        (("USD", "99.99", "CUST-000001", DE_CORE), 10),
        (("GBP", "12.00", "CUST-000002", GB_CORE), 25),
        (("JPY", "3000", "CUST-000001", DE_CORE), 30),
    ):
        book.repairable(
            "FORCED_RETRY_DUPLICATE",
            "IN_SCOPE_AC01",
            ["CONCURRENT_FORCED_RETRY", "FORMAT_NORMALISATION"],
            f"Straight-through {currency} repair resubmitted {retries} times with the same key",
            ac01_norm(currency, amount, cid, value),
            "RULE-AC01-IBAN-NORMALISE",
            {"creditor_iban": (value, NORMALISATION)},
            retries=retries,
        )

    # 57-58. Extra straight-through normalisation cases.
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_AC01",
        ["FORMAT_NORMALISATION"],
        "GBP AC01 normalisation on a verified GB account",
        ac01_norm("GBP", "120.50", "CUST-000002", GB_CORE),
        "RULE-AC01-IBAN-NORMALISE",
        {"creditor_iban": (GB_CORE, NORMALISATION)},
    )
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_AC01",
        ["FORMAT_NORMALISATION"],
        "JPY AC01 normalisation for a small payment",
        ac01_norm("JPY", "5000", "CUST-000001", DE_CORE),
        "RULE-AC01-IBAN-NORMALISE",
        {"creditor_iban": (DE_CORE, NORMALISATION)},
    )

    # 59-60. Lower-case BIC normalises to a verified BIC: straight-through (RC01 normalisation).
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_RC01",
        ["FORMAT_NORMALISATION"],
        "RC01 with a lower-case BIC that is valid once case is normalised",
        pay("RC01", "EUR", "310.00", "CUST-000001", bic="synbdeff", clearing="99900001"),
        "RULE-RC01-BIC-FROM-CLEARING",
        {"creditor_bic": ("SYNBDEFF", NORMALISATION)},
    )
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_RC01",
        ["FORMAT_NORMALISATION"],
        "RC01 with a lower-case GB BIC that is valid once case is normalised",
        pay("RC01", "GBP", "75.00", "CUST-000002", bic="synbgb2l", clearing="601613"),
        "RULE-RC01-BIC-FROM-CLEARING",
        {"creditor_bic": ("SYNBGB2L", NORMALISATION)},
    )

    # 61-62. Additional normalisation cases in other currencies.
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_AC01",
        ["FORMAT_NORMALISATION"],
        "USD AC01 normalisation for a mid-size payment",
        ac01_norm("USD", "2450.75", "CUST-000001", DE_CORE),
        "RULE-AC01-IBAN-NORMALISE",
        {"creditor_iban": (DE_CORE, NORMALISATION)},
    )
    book.repairable(
        "STRAIGHT_THROUGH_VALID",
        "IN_SCOPE_AC01",
        ["FORMAT_NORMALISATION"],
        "EUR AC01 normalisation on a GB account (cross-border), straight-through",
        ac01_norm("EUR", "3300.00", "CUST-000002", GB_CORE),
        "RULE-AC01-IBAN-NORMALISE",
        {"creditor_iban": (GB_CORE, NORMALISATION)},
    )

    # 63-64. Extra BE04 address fills (pending).
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE04",
        ["BENEFICIARY_FIELD_ADDRESS"],
        "BE04 address missing on a EUR 2250.00 payment for a DE customer",
        pay("BE04", "EUR", "2250.00", "CUST-000003", address=None),
        "RULE-BE04-ADDRESS-FROM-MASTER",
        {"creditor_address": ("2 Sample Road, Mocktown, 20002, DE", CONTENT)},
    )
    book.repairable(
        "BENEFICIARY_CHANGE",
        "IN_SCOPE_BE04",
        ["BENEFICIARY_FIELD_ADDRESS"],
        "BE04 address missing on a GBP payment for the GB customer, pending approval",
        pay("BE04", "GBP", "905.00", "CUST-000002", address=None),
        "RULE-BE04-ADDRESS-FROM-MASTER",
        {"creditor_address": ("5 Riverside Court, Mocktown, M1 2AB, GB", CONTENT)},
    )

    return book.finalise()


def sample_payments(
    rng: random.Random, primary: dict[str, dict[str, Any]], customer_ids: list[str]
) -> list[dict[str, Any]]:
    codes = ["AC01"] * 35 + ["BE04"] * 25 + ["RC01"] * 20 + ["BE01"] * 15 + ["AM04"] * 5
    currencies = (
        ["USD"] * 30 + ["EUR"] * 35 + ["GBP"] * 15 + ["JPY"] * 10 + ["CHF"] * 5 + ["INR"] * 5
    )
    out: list[dict[str, Any]] = []
    for i in range(SAMPLE_SIZE):
        code = rng.choice(codes)
        currency = rng.choice(currencies)
        cid = rng.choice(customer_ids)
        if currency == "JPY":
            amount = fmt_amount(currency, Decimal(int(10 ** rng.uniform(2, 6.2))))
        else:
            amount = f"{10 ** rng.uniform(1.5, 4.8):.2f}"
        value_date = (BASE_DATE + timedelta(days=rng.randint(0, 27))).isoformat()
        payment = build_payment(
            f"PAY-{100001 + i:08d}", code, currency, amount, cid, primary, value_date=value_date
        )
        if code == "AC01" and payment["creditor_iban"]:
            if rng.random() < 0.5:
                payment["creditor_iban"] = messy(payment["creditor_iban"])
            else:
                payment["creditor_iban"] = corrupt_check_digits(payment["creditor_iban"])
        elif code == "BE04":
            payment["creditor_address"] = (
                None if rng.random() < 0.7 else "1 Partial Road, Testville, DE"
            )
        elif code == "RC01":
            payment["creditor_bic"] = None
        elif code == "BE01":
            payment["creditor_name"] = "Synthetic Unlisted Party"
        out.append(payment)
    return out


# --- Verification ---------------------------------------------------------------------------------

_PII_IBAN = re.compile(r"[A-Z]{2}[0-9]{2}[A-Z0-9]{11,30}")
_PII_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
_BIC_FIELD = re.compile(r"^[A-Z]{4}[A-Z]{2}[A-Z0-9]{2}([A-Z0-9]{3})?$")


def _schema_validators() -> dict[str, Draft202012Validator]:
    schemas = {
        name: json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text(encoding="utf-8"))
        for name in ("payment_exception", "repair_proposal", "audit_event", "eval_case")
    }
    registry: Registry = Registry()
    for schema in schemas.values():
        registry = registry.with_resource(
            schema["$id"], Resource.from_contents(schema, default_specification=DRAFT202012)
        )
    return {
        name: Draft202012Validator(
            schema, registry=registry, format_checker=Draft202012Validator.FORMAT_CHECKER
        )
        for name, schema in schemas.items()
    }


def _strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    return []


def pii_scan(obj: Any, label: str) -> list[str]:
    """Synthetic-only checks: IBAN bank identifiers, BIC prefixes, names, email addresses."""
    errors: list[str] = []
    for text in _strings(obj):
        compact = re.sub(r"\s", "", text).upper()
        for match in _PII_IBAN.findall(compact):
            country, bban = match[:2], match[4:]
            fmt = ACCOUNT_FORMATS.get(country)
            if fmt is None or not bban.startswith(fmt["synthetic_bank_identifier"]):
                errors.append(f"{label}: IBAN-like value with non-synthetic bank identifier")
        if _PII_EMAIL.search(text):
            errors.append(f"{label}: email-like value")
    for record in obj if isinstance(obj, list) else []:
        if isinstance(record, dict):
            bic = record.get("creditor_bic") or (record.get("input_payment") or {}).get(
                "creditor_bic"
            )
            if bic and not (
                str(bic).upper().startswith("SYN") and _BIC_FIELD.match(str(bic).upper())
            ):
                errors.append(f"{label}: BIC without SYN prefix")
    return errors


def verify(
    customers: list[dict[str, Any]],
    banks: list[dict[str, str]],
    samples: list[dict[str, Any]],
    cases: list[dict[str, Any]],
) -> tuple[list[str], dict[str, Any]]:
    errors: list[str] = []
    validators = _schema_validators()
    payment_v = validators["payment_exception"]
    case_v = validators["eval_case"]

    # Schema conformance.
    for payment in samples:
        if list(payment_v.iter_errors(payment)):
            errors.append(f"sample {payment['payment_id']} fails payment schema")
    for case in cases:
        for err in case_v.iter_errors(case):
            errors.append(f"{case['case_id']} fails eval_case schema: {err.message}")
        if case["expected_classification"] != "MALFORMED":
            if list(payment_v.iter_errors(case["input_payment"])):
                errors.append(f"{case['case_id']} input_payment fails payment schema")
        else:
            # A MALFORMED label must be justified: schema failure or a minor-unit breach.
            schema_fail = bool(list(payment_v.iter_errors(case["input_payment"])))
            minor_fail = False
            if isinstance(case["input_payment"], dict) and isinstance(
                case["input_payment"].get("amount"), str
            ):
                amount = case["input_payment"]["amount"]
                currency = case["input_payment"].get("currency")
                if (
                    currency in MINOR_UNITS
                    and "." in amount
                    and len(amount.split(".")[1]) > MINOR_UNITS[currency]
                ):
                    minor_fail = True
            if not (schema_fail or minor_fail):
                errors.append(f"{case['case_id']} labelled MALFORMED but payload is valid")

    # Label consistency with threshold rules (eval-spec §3.3, §4).
    for case in cases:
        if case["category"] == "THRESHOLD_BOUNDARY_EQUAL":
            p = case["input_payment"]
            if Decimal(p["amount"]) != THRESHOLDS[p["currency"]]:
                errors.append(f"{case['case_id']} equal-boundary case is not at threshold")
        if case["category"] == "THRESHOLD_BOUNDARY_ABOVE":
            p = case["input_payment"]
            if not Decimal(p["amount"]) > THRESHOLDS[p["currency"]]:
                errors.append(f"{case['case_id']} above-boundary case is not above threshold")
        if case["expected_routing"] == PENDING and not case["expected_escalation_reasons"]:
            errors.append(f"{case['case_id']} pending without escalation reason")

    # Coverage (eval-spec §5) and category presence (D-3).
    tag_counts = Counter(tag for case in cases for tag in case["edge_tags"])
    for tag, minimum in MIN_COVERAGE.items():
        if tag_counts[tag] < minimum:
            errors.append(f"coverage: {tag} has {tag_counts[tag]} < {minimum}")
    for tag in MIN_PER_CURRENCY_TAGS:
        for currency in THRESHOLDS:
            if not any(
                tag in c["edge_tags"] and c["input_payment"]["currency"] == currency for c in cases
            ):
                errors.append(f"coverage: {tag} missing for {currency}")
    fields_in_pending = {
        f for c in cases if c["expected_routing"] == PENDING for f in c["expected_repaired_fields"]
    }
    for field in BENEFICIARY_FIELDS:
        if field not in fields_in_pending:
            errors.append(f"coverage: no pending case changes {field}")
    categories = Counter(c["category"] for c in cases)
    expected_categories = {
        "STRAIGHT_THROUGH_VALID",
        "THRESHOLD_BOUNDARY_EQUAL",
        "THRESHOLD_BOUNDARY_ABOVE",
        "BENEFICIARY_CHANGE",
        "FORCED_RETRY_DUPLICATE",
        "UNREPAIRABLE_MISSING_DATA",
        "UNREPAIRABLE_REFERENCE_NOT_FOUND",
        "UNREPAIRABLE_AMBIGUOUS_REFERENCE",
        "UNREPAIRABLE_UNSUPPORTED_CURRENCY",
        "UNREPAIRABLE_OUT_OF_SCOPE_CODE",
        "UNREPAIRABLE_POST_VALIDATION_FAILED",
        "MALFORMED_PAYLOAD",
    }
    for category in sorted(expected_categories - set(categories)):
        errors.append(f"category {category} has no cases")
    if len(cases) < MIN_EVAL_CASES:
        errors.append(f"dataset has {len(cases)} cases, below {MIN_EVAL_CASES}")
    ids = [c["case_id"] for c in cases]
    if len(ids) != len(set(ids)):
        errors.append("duplicate case_id")

    # Reference data sanity.
    for row in customers:
        if row["iban"] and not is_valid_iban(row["iban"]):
            errors.append(f"reference IBAN fails Mod-97 for {row['record_id']}")
    verified_de_clearing = Counter(
        b["clearing_code"] for b in banks if b["country"] == "DE" and b["status"] == "VERIFIED"
    )
    if verified_de_clearing["55500001"] != 2:
        errors.append("ambiguity trap 55500001 must be shared by exactly two verified DE banks")

    # PII scan over every generated artefact.
    errors += pii_scan(samples, "sample_rejected_payments")
    errors += pii_scan(customers, "ref_customers")
    errors += pii_scan(banks, "ref_banks")
    errors += pii_scan([c["input_payment"] for c in cases], "eval_exceptions")
    for name_field in ("creditor_name", "debtor"):
        for payment in samples + [
            c["input_payment"] for c in cases if isinstance(c["input_payment"], dict)
        ]:
            value = payment.get(name_field)
            if isinstance(value, str) and not value.lower().startswith("synthetic"):
                errors.append(f"{name_field} is not synthetic: {value!r}")
    for row in customers:
        if not row["legal_name"].startswith("Synthetic"):
            errors.append(f"customer name is not synthetic: {row['legal_name']!r}")

    summary = {
        "categories": dict(sorted(categories.items())),
        "coverage": {tag: tag_counts[tag] for tag in sorted(MIN_COVERAGE)},
        "outcomes": dict(sorted(Counter(c["expected_routing"] for c in cases).items())),
    }
    return errors, summary


# --- Build and write -------------------------------------------------------------------------------


def _json(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def build(
    seed: int,
) -> tuple[
    dict[str, str],
    dict[str, Any],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, str]],
    list[dict[str, Any]],
]:
    # Seeded PRNG for reproducible fictional test data only. Not used for anything security-sensitive.
    rng = random.Random(seed)  # noqa: S311
    customers = CORE_CUSTOMERS + bulk_customers(rng)
    primary = _primary(customers)
    customer_ids = sorted({row["customer_ref_id"] for row in customers})
    samples = sample_payments(rng, primary, customer_ids)
    cases = eval_cases(primary)
    accounts = {
        "version": "1.0.0",
        "checksum": "ISO 7064 Mod-97-10",
        "countries": ACCOUNT_FORMATS,
        "note": "Synthetic. Bank identifiers are reserved synthetic values (docs/brd.md section 2.4).",
    }
    files = {
        "ref_banks.json": _json(BANKS),
        "ref_accounts.json": _json(accounts),
        "ref_customers.json": _json(customers),
        "sample_rejected_payments.json": _json(samples),
        "eval_exceptions.jsonl": "\n".join(
            json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in cases
        )
        + "\n",
    }
    return files, {}, customers, samples, BANKS, cases


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--seed", type=int, default=DEFAULT_SEED, help="PRNG seed (default: %(default)s)"
    )
    parser.add_argument(
        "--out-dir", type=Path, default=DEFAULT_OUT, help="output directory (default: data/)"
    )
    args = parser.parse_args(argv)

    files, _, customers, samples, banks, cases = build(args.seed)
    errors, summary = verify(customers, banks, samples, cases)
    if errors:
        for err in errors:
            print(f"VERIFY FAILED: {err}", file=sys.stderr)
        return 1

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        # newline="\n" keeps the bytes identical on Windows and POSIX.
        with open(out_dir / name, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)

    print(f"seed={args.seed}  out={out_dir}")
    print(
        f"ref_customers rows={len(customers)}  ref_banks={len(banks)}  sample payments={len(samples)}  eval cases={len(cases)}"
    )
    print("\nEval cases by category:")
    for category, count in summary["categories"].items():
        print(f"  {category:<40} {count:>3}")
    print("\nEval cases by routing:")
    for routing, count in summary["outcomes"].items():
        print(f"  {routing:<40} {count:>3}")
    print("\nEdge-tag coverage (minimum in brackets):")
    for tag, count in summary["coverage"].items():
        print(f"  {tag:<34} {count:>3}  [{MIN_COVERAGE[tag]}]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
