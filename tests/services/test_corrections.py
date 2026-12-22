"""Corrections amend the record without inventing another execution."""

import pytest

from app import services
from app.services import Conflict, NotFound, ValidationError
from tests.services import helpers as h


def test_a_correction_changes_the_result_and_keeps_the_original():
    b = h.passing()
    h.record(b, "TC-005", "Fail", "Wrong check.")
    h.correct(b, sequence=2, result="Pass", notes="Works.", reason="Noted on the wrong check.")
    assert h.readiness(b) == "Ready"
    attempts = services.get_build(b).item("TC-005").attempts
    assert len(attempts) == 2, "no execution is added"
    amended = attempts[1]
    assert (amended.recorded_result, amended.recorded_notes) == ("Fail", "Wrong check.")
    assert (amended.result, amended.notes) == ("Pass", "Works.")
    assert amended.corrections[0].reason == "Noted on the wrong check."


def test_the_latest_of_several_corrections_is_effective():
    b = h.passing()
    h.correct(b, result="Fail", notes="It does fail.")
    h.correct(b, result="Blocked", notes="No controller.")
    current = h.build(b).item("TC-005").current
    assert (current.result, current.notes, current.corrected) == ("Blocked", "No controller.", True)


def test_correcting_an_older_attempt_leaves_the_current_result():
    b = h.passing()
    h.record(b, "TC-005", "Fail", "Broken again.")
    before = h.revision(b)
    h.correct(b, sequence=1, result="Blocked", notes="Never ran.")
    assert h.build(b).item("TC-005").result == "Fail"
    assert h.revision(b) == before + 1


def test_a_correction_invalidates_the_sign_off():
    b = h.passing()
    h.approve(b)
    h.correct(b, result="Pass", notes="Clearer note.")
    assert not h.signed_off(b)
    assert len(services.get_build(b).approvals) == 1


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"reason": " \n"}, "reason"),
        ({"result": "Fail", "notes": ""}, "notes"),
        ({"result": "Pending"}, "result"),
        ({"result": "Pass", "notes": "Observed."}, "result"),  # same as recorded
    ],
)
def test_incomplete_or_empty_corrections_are_refused(changes, field):
    b = h.passing()
    before = h.dump()
    with pytest.raises(ValidationError) as caught:
        h.correct(b, **changes)
    assert field in caught.value.errors
    assert h.dump() == before


def test_an_attempt_that_never_happened_cannot_be_corrected():
    b = h.passing()
    with pytest.raises(NotFound):
        h.correct(b, sequence=2)


def test_a_stale_correction_is_refused():
    b = h.passing()
    data = {"revision": h.revision(b), "result": "Fail", "notes": "x", "reason": "y"}
    h.record(b)
    with pytest.raises(Conflict) as caught:
        services.correct_attempt(b, "TC-005", 1, data)
    assert caught.value.code == "stale-revision"
    assert h.readiness(b) == "Ready"
