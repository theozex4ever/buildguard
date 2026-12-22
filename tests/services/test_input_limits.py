"""Input that SQLite or UTF-8 cannot hold is refused or cleaned, never a server error."""

import pytest

from app import services
from app.db import transaction
from app.models import Project
from app.services import NotFound, ValidationError, evidence
from tests.services import helpers as h

HUGE = 2**63  # one more than SQLite can store


@pytest.mark.parametrize("value", [HUGE, "9" * 30, "9" * 5000, "-1", "1.5", "²", "", None])
def test_an_impossible_build_reference_is_a_field_error(value):
    key = h.report(h.register(), "Minor")
    data = {"revision": 0, "build_id": value, "outcome": "verified", "notes": "Seen."}
    for write in (
        lambda: h.report(value),
        lambda: services.link_defect(key, data),
        lambda: services.observe_defect(key, data),
    ):
        with pytest.raises(ValidationError) as caught:
            write()
        assert "build_id" in caught.value.errors


@pytest.mark.parametrize(
    "call",
    [
        lambda b: services.get_build(HUGE),
        lambda b: services.record_attempt(HUGE, "TC-005", {"revision": 0, "result": "Pass"}),
        lambda b: services.approve(HUGE, {"revision": 0}),
        lambda b: services.revoke(HUGE, {"revision": 0, "reason": "x"}),
        lambda b: h.correct(b, sequence=HUGE),
        lambda b: evidence.open_file(HUGE),
        lambda b: evidence.attach("a.log", b"x", attempt=(b, "TC-005", HUGE)),
        lambda b: evidence.attach("a.log", b"x", attempt=(HUGE, "TC-005", 1)),
    ],
    ids=["read", "attempt", "approve", "revoke", "correct", "open", "attach seq", "attach build"],
)
def test_an_impossible_id_is_not_found(call):
    b = h.register()
    h.record(b)
    with pytest.raises(NotFound):
        call(b)


def test_activity_beyond_any_record_is_empty():
    h.register()
    assert services.activity(build_id=HUGE).total == 0
    beyond = services.activity(offset=HUGE)
    assert (beyond.events, beyond.total) == ([], 1)


def test_text_that_is_not_valid_unicode_is_stored_with_a_placeholder():
    """JSON can carry half of a surrogate pair, which UTF-8 cannot encode."""
    b = h.register(branch="dev\ud800")
    h.record(b, "TC-005", "Fail", "Broken \ud83d here")
    assert h.build(b).branch == "dev?"
    assert h.build(b).item("TC-005").current.notes == "Broken ? here"


@pytest.mark.parametrize(
    "write",
    [
        lambda key, b, text: h.link(key, b, notes=text),
        lambda key, b, text: h.move(key, "In Progress", notes=text),
        lambda key, b, text: h.observe(key, b, "reproduced", text),
        lambda key, b, text: h.record(b, "TC-005", "Pass", text),
        lambda key, b, text: h.correct(b, "TC-001", 1, "Pass", text),
    ],
    ids=["link", "status", "observation", "attempt", "correction"],
)
def test_every_note_has_the_same_length_limit(write):
    b = h.register()
    h.record(b, "TC-001")
    key = h.report(b)
    with pytest.raises(ValidationError) as caught:
        write(key, b, "x" * 5001)
    assert "notes" in caught.value.errors
    write(key, b, "x" * 5000)


def test_a_stored_project_without_a_checklist_cannot_be_registered():
    with transaction() as session:
        session.add(Project(name="Retired", key="OLD"))
    with pytest.raises(ValidationError) as caught:
        h.register(project="Retired")
    assert "project" in caught.value.errors


@pytest.mark.parametrize("value", [None, "", "x", -1, HUGE, True, 1.0, "9" * 5000])
def test_a_missing_or_impossible_revision_is_a_field_error(value):
    b = h.register()
    with pytest.raises(ValidationError) as caught:
        services.record_attempt(b, "TC-005", {"revision": value, "result": "Pass"})
    assert "revision" in caught.value.errors
