"""CI-enforced checks that the agent guardrails (deny/ask rules and hooks) keep working."""

import importlib.util
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "verify_agent_guardrails.py"
_spec = importlib.util.spec_from_file_location("verify_agent_guardrails", SCRIPT)
guardrails = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = guardrails
_spec.loader.exec_module(guardrails)
GUARD = guardrails.load_guard()


def test_settings_rules_and_hook_wiring() -> None:
    assert guardrails.check_settings() == []


@pytest.mark.parametrize(
    ("desc", "event", "expected"),
    guardrails.GUARD_CASES,
    ids=[case[0] for case in guardrails.GUARD_CASES],
)
def test_secret_guard_logic(desc: str, event: dict, expected: int) -> None:
    code, reason = guardrails.guard_code(GUARD, event)
    assert code == expected, f"{desc}: {reason}"


def test_hook_process_handles_utf8_and_fails_closed() -> None:
    status, detail = guardrails.check_hook_process()
    assert status == "PASS", detail


def test_configured_hook_commands_really_run() -> None:
    status, detail = guardrails.check_configured_hooks()
    if status == "SKIP":
        pytest.skip(detail)
    assert status == "PASS", detail


def test_post_edit_hook_flags_lint_and_schema_errors() -> None:
    status, detail = guardrails.check_post_edit()
    if status == "SKIP":
        pytest.skip(detail)
    assert status == "PASS", detail


def test_staged_scan_reads_utf16_and_skips_binary() -> None:
    secret = 'api_key = "' + "zq81" * 5 + '"'
    text = GUARD._decode_blob(secret.encode("utf-16"))  # PowerShell 5.1 writes UTF-16
    assert text is not None and GUARD.check_content("script.ps1", text)
    assert GUARD._decode_blob(b"\x00\x01\x02binary") is None


def test_launcher_fails_closed_without_python() -> None:
    status, detail = guardrails.check_launcher_fails_closed()
    if status == "SKIP":
        pytest.skip(detail)
    assert status == "PASS", detail


def test_pre_commit_hook_is_enabled_in_this_clone() -> None:
    status, detail = guardrails.check_git_hooks_enabled()
    if status == "SKIP":
        pytest.skip(detail)
    assert status == "PASS", detail
