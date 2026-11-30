"""CI-enforced checks that the agent guardrails (deny rules and hooks) keep working."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_agent_guardrails.py"
_spec = importlib.util.spec_from_file_location("verify_agent_guardrails", SCRIPT)
guardrails = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guardrails)


def test_settings_deny_rules_and_hook_wiring() -> None:
    assert guardrails.check_settings() == []


@pytest.mark.parametrize(
    ("desc", "event", "expected"),
    guardrails.GUARD_CASES,
    ids=[case[0] for case in guardrails.GUARD_CASES],
)
def test_secret_guard(desc: str, event: dict, expected: int) -> None:
    code, err = guardrails.run_hook(guardrails.GUARD, event)
    assert code == expected, f"{desc}: {err}"


def test_configured_hook_commands_really_run() -> None:
    status, detail = guardrails.check_configured_hooks()
    if status == "SKIP":
        pytest.skip(detail)
    assert status == "PASS", detail


def test_post_edit_hook_flags_lint_errors() -> None:
    status, detail = guardrails.check_post_edit()
    if status == "SKIP":
        pytest.skip(detail)
    assert status == "PASS", detail
