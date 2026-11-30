"""CI-enforced check that agent guardrails (deny rules + hooks) keep working."""

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_agent_guardrails.py"
spec = importlib.util.spec_from_file_location("verify_agent_guardrails", SCRIPT)
guardrails = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guardrails)


def test_settings_have_required_deny_rules_and_hooks() -> None:
    assert guardrails.check_settings() == []


@pytest.mark.parametrize(
    ("desc", "event", "expected"),
    guardrails.GUARD_CASES,
    ids=[c[0] for c in guardrails.GUARD_CASES],
)
def test_secret_guard(desc: str, event: dict, expected: int) -> None:
    code, err = guardrails.run_hook(guardrails.GUARD, event)
    assert code == expected, f"{desc}: {err}"


def test_post_edit_hook_flags_lint_errors(tmp_path: Path) -> None:
    assert guardrails.check_post_edit(Path(__file__).parent) == []
