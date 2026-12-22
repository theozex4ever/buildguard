"""The release decision with defects, checked against an independent reading of the plan."""

from itertools import product

import pytest

from app.rules import DefectEvidence, ItemEvidence, evaluate

MINOR = DefectEvidence("SWD-0001", "Dust lingers", "Minor")
MAJOR = DefectEvidence("SWD-0002", "Bindings reset", "Major")
CRITICAL = DefectEvidence("SWD-0003", "Save is truncated", "Critical")


def oracle(items, defects):
    """Plan section 3, "Release decision", transcribed row by row without app code.

    ``items`` are (required, current result) pairs and ``defects`` are severities."""
    required = [result for needed, result in items if needed]
    optional = [result for needed, result in items if not needed]
    if not required:
        return "Configuration error"
    if "Critical" in defects or "Fail" in required or "Blocked" in required:
        return "Blocked"
    if all(result == "Pending" for _, result in items):
        return "Pending"
    if "Pending" in required:
        return "Testing"
    if "Fail" in optional or "Blocked" in optional or defects:
        return "Ready with warnings"
    return "Ready"


def expected_reasons(items, defects):
    found = {("critical-defect" if d.severity == "Critical" else "defect", d.key) for d in defects}
    for index, (required, result) in enumerate(items):
        if required and result != "Pass":
            found.add((result.lower(), f"TC-{index}"))
        elif not required and result in ("Fail", "Blocked"):
            found.add((f"optional-{result.lower()}", f"TC-{index}"))
    if not items:
        found.add(("no-checks", None))
    elif not any(required for required, _ in items):
        found.add(("no-required-checks", None))
    return found


@pytest.mark.parametrize(
    "defects", [(), (MINOR,), (CRITICAL,), (MINOR, CRITICAL)], ids=["none", "minor", "crit", "both"]
)
def test_every_small_checklist_matches_the_plan(defects):
    states = list(product((True, False), ("Pending", "Pass", "Fail", "Blocked")))
    for size in range(4):
        for items in product(states, repeat=size):
            evidence = [
                ItemEvidence(f"TC-{i}", required, () if result == "Pending" else (result,))
                for i, (required, result) in enumerate(items)
            ]
            decision = evaluate(evidence, defects)
            want = oracle(items, [d.severity for d in defects])
            assert decision.readiness == want, (items, defects)
            assert decision.eligible == (want in ("Ready", "Ready with warnings"))
            assert decision.needs_acknowledgement == (want == "Ready with warnings")
            reasons = [(r.kind, r.code) for r in decision.reasons]
            assert len(reasons) == len(set(reasons))
            assert set(reasons) == expected_reasons(items, defects), (items, defects)


def test_reasons_list_critical_defects_then_failures_then_pending_then_warnings():
    decision = evaluate(
        [
            ItemEvidence("TC-001", True),
            ItemEvidence("TC-002", True, ("Blocked",)),
            ItemEvidence("TC-003", False, ("Fail",)),
            ItemEvidence("TC-004", True, ("Fail",)),
            ItemEvidence("TC-005", True, ("Pass",)),
        ],
        [MINOR, CRITICAL, MAJOR],
    )
    assert [(r.kind, r.code) for r in decision.reasons] == [
        ("critical-defect", "SWD-0003"),
        ("fail", "TC-004"),
        ("blocked", "TC-002"),
        ("pending", "TC-001"),
        ("optional-fail", "TC-003"),
        ("defect", "SWD-0001"),
        ("defect", "SWD-0002"),
    ]
    assert [r.code for r in decision.blockers] == ["SWD-0003", "TC-004", "TC-002"]
    assert [r.code for r in decision.pending] == ["TC-001"]
    assert [r.code for r in decision.warnings] == ["TC-003", "SWD-0001", "SWD-0002"]


def test_counts_describe_only_required_checks():
    counts = evaluate(
        [
            ItemEvidence("TC-001", True, ("Fail", "Pass")),
            ItemEvidence("TC-002", True, ("Fail",)),
            ItemEvidence("TC-003", True, ("Blocked",)),
            ItemEvidence("TC-004", True),
            ItemEvidence("TC-005", False, ("Fail",)),
        ]
    ).counts
    assert (counts.required, counts.passed, counts.failed, counts.blocked, counts.pending) == (
        4,
        1,
        1,
        1,
        1,
    )


def test_an_unknown_severity_is_rejected_instead_of_treated_as_a_warning():
    with pytest.raises(ValueError):
        evaluate(
            [ItemEvidence("TC-001", True, ("Pass",))], [DefectEvidence("X-1", "x", "critical")]
        )
