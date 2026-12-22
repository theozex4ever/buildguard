"""The two-build journey from plan section 2, one service call at a time."""

import pytest

from app import services
from app.services import Conflict
from tests.services import helpers as h


def refused(build_id):
    with pytest.raises(Conflict) as caught:
        h.approve(build_id)
    assert caught.value.status == 409
    assert services.get_build(build_id).approvals == ()
    return caught.value


def test_two_build_journey():
    b1047 = h.register(1047)
    h.record(b1047, "TC-005", "Fail", "Attack ignored after pause.")
    key = h.report(b1047, case_code="TC-005")
    assert key == "SWD-0001"
    assert "SWD-0001 is an unresolved Critical defect" in refused(b1047).message
    assert services.get_defect(key).origin_attempt == 1

    b1048 = h.register(1048)
    page = services.get_build(b1048)
    assert page.decision.counts.pending == 9
    assert [(s.defect.key, s.standing.carried) for s in page.standings] == [(key, True)]
    assert page.action.kind == "verify"
    h.move(key, "Ready for Verification", claimed_build_id=b1048)
    assert h.readiness(b1048) == "Blocked"

    h.record(b1048, "TC-005", "Pass")
    assert h.readiness(b1048) == "Blocked", "a passing check alone cannot resolve the defect"
    h.observe(key, b1048)
    assert h.defect(key).status == "Verified"
    assert h.readiness(b1048) == "Testing"
    assert refused(b1048).code == "not-eligible"

    h.pass_all(b1048, [c for c in h.REQUIRED if c != "TC-005"])
    comparison = services.compare(b1047, b1048)
    assert [r.code for r in comparison.group("fixed").rows] == ["TC-005"]
    assert [r.code for r in comparison.group("untested").rows] == ["TC-009"]
    assert [(c.defect.key, c.changed) for c in comparison.defects] == [(key, True)]

    assert h.approve(b1048, acknowledge=False).created
    assert h.signed_off(b1048)
    assert h.readiness(b1047) == "Blocked"
    old = services.get_build(b1047).item("TC-005")
    assert (old.result, old.attempts[0].notes) == ("Fail", "Attack ignored after pause.")


def test_closing_an_exploratory_defect_cannot_clear_the_build_that_has_it():
    """Every check passes, so no failed item can mask a history bug."""
    b1047 = h.passing(1047)
    key = h.report(b1047)
    b1048 = h.passing(1048)
    h.observe(key, b1048)
    h.move(key, "Closed")
    assert [r.code for r in h.decision(b1047).reasons] == [key]
    assert refused(b1047).code == "not-eligible"
    assert h.readiness(b1048) == "Ready"
