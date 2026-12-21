"""RULE-01 to RULE-10: release decision combinations, evaluated without storage."""

import pytest

from app.rules import ItemEvidence, evaluate


def item(code, required=True, *results):
    return ItemEvidence(code=code, required=required, results=tuple(results))


def test_rule_01_empty_checklist_is_a_configuration_error():
    decision = evaluate([])
    assert decision.readiness == "Configuration error"
    assert not decision.eligible
    assert [r.kind for r in decision.reasons] == ["no-checks"]


def test_rule_02_checklist_without_required_checks_is_a_configuration_error():
    decision = evaluate([item("TC-009", False, "Pass")])
    assert decision.readiness == "Configuration error"
    assert not decision.eligible
    assert [r.kind for r in decision.reasons] == ["no-required-checks"]


def test_rule_03_untouched_checklist_is_pending():
    decision = evaluate([item("TC-001"), item("TC-005")])
    assert decision.readiness == "Pending"
    assert not decision.eligible
    assert [(r.kind, r.code) for r in decision.reasons] == [
        ("pending", "TC-001"),
        ("pending", "TC-005"),
    ]


def test_rule_04_partially_tested_checklist_is_testing():
    decision = evaluate([item("TC-001", True, "Pass"), item("TC-005")])
    assert decision.readiness == "Testing"
    assert not decision.eligible
    assert [(r.kind, r.code) for r in decision.reasons] == [("pending", "TC-005")]


def test_rule_05_required_failure_blocks_before_pending_checks():
    decision = evaluate([item("TC-001"), item("TC-005", True, "Fail")])
    assert decision.readiness == "Blocked"
    assert not decision.eligible
    assert ("fail", "TC-005") in [(r.kind, r.code) for r in decision.reasons]
    assert ("pending", "TC-001") in [(r.kind, r.code) for r in decision.reasons]


def test_rule_06_required_blocked_check_blocks():
    decision = evaluate([item("TC-001", True, "Pass"), item("TC-005", True, "Blocked")])
    assert decision.readiness == "Blocked"
    assert not decision.eligible
    assert [(r.kind, r.code) for r in decision.reasons] == [("blocked", "TC-005")]


def test_rule_07_all_required_passing_is_ready():
    decision = evaluate([item("TC-001", True, "Pass"), item("TC-005", True, "Pass")])
    assert decision.readiness == "Ready"
    assert decision.eligible
    assert not decision.needs_acknowledgement
    assert decision.reasons == ()


@pytest.mark.parametrize("optional_result", ["Fail", "Blocked"])
def test_rule_08_optional_failure_or_block_needs_acknowledgement(optional_result):
    decision = evaluate([item("TC-005", True, "Pass"), item("TC-009", False, optional_result)])
    assert decision.readiness == "Ready with warnings"
    assert decision.eligible
    assert decision.needs_acknowledgement
    assert [(r.kind, r.code) for r in decision.reasons] == [
        (f"optional-{optional_result.lower()}", "TC-009")
    ]


def test_rule_09_optional_pending_does_not_prevent_ready():
    decision = evaluate([item("TC-005", True, "Pass"), item("TC-009", False)])
    assert decision.readiness == "Ready"
    assert decision.eligible
    assert decision.reasons == ()


@pytest.mark.parametrize(
    ("results", "readiness"),
    [(("Fail", "Pass"), "Ready"), (("Pass", "Fail"), "Blocked"), (("Pass", "Blocked"), "Blocked")],
)
def test_rule_10_newest_attempt_wins(results, readiness):
    decision = evaluate([item("TC-005", True, *results)])
    assert decision.readiness == readiness


def test_reasons_are_readable():
    decision = evaluate([item("TC-005", True, "Fail")])
    assert decision.reasons[0].message == "Required check TC-005 failed"


@pytest.mark.parametrize("bad", ["pass", "Pending", ""])
def test_unknown_results_are_rejected(bad):
    with pytest.raises(ValueError):
        evaluate([item("TC-005", True, bad)])
