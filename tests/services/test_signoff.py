"""Approval, acknowledgement and revocation."""

import pytest

from app import services
from app.services import Conflict, ValidationError
from tests.services import helpers as h


def test_repeating_an_approval_returns_the_same_record():
    b = h.passing()
    first, second = h.approve(b), h.approve(b)
    assert (first.created, second.created) == (True, False)
    assert first.approval_id == second.approval_id
    assert services.activity(b, "signoff").total == 1


def test_a_stale_approval_is_refused_even_when_the_build_is_ready():
    b = h.passing()
    stale = h.revision(b)
    h.record(b)
    with pytest.raises(Conflict) as caught:
        services.approve(b, {"revision": stale})
    assert caught.value.code == "stale-revision"
    assert not h.signed_off(b)


@pytest.mark.parametrize("value", [None, False, "", "false", "off", 0])
def test_warnings_need_an_explicit_acknowledgement(value):
    b = h.passing()
    h.record(b, h.OPTIONAL, "Fail", "Music resets.")
    with pytest.raises(Conflict) as caught:
        h.approve(b, acknowledge=value)
    assert caught.value.code == "acknowledgement-required"
    assert not h.signed_off(b)


def test_the_acknowledged_warnings_are_frozen_in_the_sign_off():
    b = h.passing()
    h.record(b, h.OPTIONAL, "Fail", "Music resets.")
    key = h.report(b, "Minor", title="Dust lingers")
    h.approve(b)
    h.edit(key, title="Renamed later")
    h.record(b, h.OPTIONAL, "Pass")
    h.close_as(key)
    (approval,) = services.get_build(b).approvals
    assert not approval.current
    assert approval.acknowledged_warnings == [
        "Optional check TC-009 is Fail",
        f"{key} is unresolved: Dust lingers (Minor)",
    ]


def test_revocation_keeps_its_reason_and_allows_a_new_sign_off():
    b = h.passing()
    first = h.approve(b)
    h.revoke(b, "Audio was checked on the wrong export.")
    assert not h.signed_off(b)
    second = h.approve(b)
    assert second.created and second.approval_id != first.approval_id
    old, new = services.get_build(b).approvals
    assert old.revocation_reason == "Audio was checked on the wrong export."
    assert old.revoked_at is not None
    assert (old.current, new.current) == (False, True)


def test_revocation_needs_a_reason():
    b = h.passing()
    h.approve(b)
    with pytest.raises(ValidationError) as caught:
        h.revoke(b, "  ")
    assert "reason" in caught.value.errors
    assert h.signed_off(b)


def test_a_second_or_stale_revocation_changes_nothing():
    b = h.passing()
    h.approve(b)
    stale = h.revision(b)
    h.revoke(b)
    before = h.dump()
    for revision, code in ((stale, "stale-revision"), (stale + 1, "not-signed-off")):
        with pytest.raises(Conflict) as caught:
            services.revoke(b, {"revision": revision, "reason": "Again."})
        assert caught.value.code == code
    assert h.dump() == before


def test_a_superseded_sign_off_cannot_be_revoked():
    b = h.passing()
    h.approve(b)
    h.record(b)
    with pytest.raises(Conflict) as caught:
        h.revoke(b)
    assert caught.value.code == "not-signed-off"
