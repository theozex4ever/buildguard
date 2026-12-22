"""Defect applicability, sign-off invalidation, status, duplicates and reopening."""

import random

import pytest

from app import services
from app.services import Conflict, NotFound, ServiceError, ValidationError, evidence
from tests.services import helpers as h


def test_a_critical_defect_stays_within_its_platform_and_configuration():
    key = h.report(h.register(1047))
    expected = {
        h.register(1048): "Blocked",
        h.register(1048, "Windows"): "Pending",
        h.register(1048, "Linux", "Release"): "Pending",
        h.register(1046): "Pending",  # registered later, but an earlier build
    }
    assert {b: h.readiness(b) for b in expected} == expected
    assert [s.defect.key for s in services.carried_blockers("Swordster", "Linux", "Debug")] == [key]
    assert services.carried_blockers("Swordster", "Windows", "Debug") == []
    assert services.carried_blockers("Swordster", "Linux", "Debug", 1047) == []


def test_seeing_a_defect_on_another_platform_blocks_that_line_until_verified_there():
    linux, windows = h.passing(1047), h.passing(1047, "Windows")
    key = h.report(linux)
    h.link(key, windows)
    fixed_linux, fixed_windows = h.passing(1048), h.passing(1048, "Windows")
    h.observe(key, fixed_linux)
    assert h.readiness(fixed_linux) == "Ready"
    assert h.readiness(fixed_windows) == "Blocked"


# ---------------------------------------------------- sign-off invalidation


@pytest.fixture
def signed():
    """Two signed-off builds, and defects around the first of them."""

    class World:
        earlier = h.register(1047)
        target = h.passing(1048)
        windows = h.passing(1048, "Windows")

    w = World()
    w.old = h.report(w.earlier, "Minor", title="Only on 1047")
    w.here = h.report(w.target, "Minor", title="On 1048")
    w.dismissed = h.report(w.target, "Cosmetic", title="Dismissed on 1048")
    h.close_as(w.dismissed)
    h.approve(w.target)
    h.approve(w.windows)
    return w


INVALIDATING = {
    "report here": lambda w: h.report(w.target, "Cosmetic"),
    "critical report on an earlier build": lambda w: h.report(w.earlier),
    "link here": lambda w: h.link(w.old, w.target),
    "same defect seen here again": lambda w: h.link(w.here, w.target),
    "verification here": lambda w: h.observe(w.old, w.target),
    "still reproduces here": lambda w: h.observe(w.here, w.target, "reproduced"),
    "severity here": lambda w: h.edit(w.here, severity="Major"),
    "severity makes an older defect carry": lambda w: h.edit(w.old, severity="Critical"),
    "disposition": lambda w: h.close_as(w.here),
    "withdrawn disposition": lambda w: h.reopen(w.dismissed),
}
PRESERVING = {
    "minor report on an earlier build": lambda w: h.report(w.earlier, "Minor"),
    "editorial change": lambda w: h.edit(w.here, title="Clearer title", steps="Better steps."),
    "priority change": lambda w: h.edit(w.here, priority="Urgent"),
    "claimed fix": lambda w: h.move(w.here, "Ready for Verification", claimed_build_id=w.target),
    "evidence": lambda w: evidence.attach("run.log", b"ok", defect_key=w.here),
    "disposition of an unrelated defect": lambda w: h.close_as(w.old),
    "later build registered": lambda w: h.register(1049),
}


@pytest.mark.parametrize("change", INVALIDATING.values(), ids=INVALIDATING.keys())
def test_material_defect_changes_invalidate_only_affected_sign_offs(signed, change):
    change(signed)
    assert not h.signed_off(signed.target)
    assert h.signed_off(signed.windows)


@pytest.mark.parametrize("change", PRESERVING.values(), ids=PRESERVING.keys())
def test_immaterial_or_unrelated_changes_preserve_the_sign_off(signed, change):
    change(signed)
    assert h.signed_off(signed.target)
    assert h.signed_off(signed.windows)


def test_verifying_on_a_later_build_leaves_the_original_build_untouched(signed):
    before = h.revision(signed.earlier)
    h.observe(signed.old, signed.target)
    assert h.revision(signed.earlier) == before


# --------------------------------------------------------------- verification


def test_a_fix_cannot_be_verified_on_a_build_that_has_or_predates_the_problem():
    older, seen, other = h.register(1046), h.register(1047), h.register(1049, "Windows")
    key = h.report(seen)
    before = h.dump()
    for b in (older, seen, other):
        with pytest.raises(ValidationError) as caught:
            h.observe(key, b)
        assert "build_id" in caught.value.errors
    assert h.dump() == before


def test_verification_moves_past_the_newest_build_with_the_problem():
    b1047, b1048, b1049 = (h.register(n) for n in (1047, 1048, 1049))
    key = h.report(b1047)
    h.observe(key, b1048)
    h.observe(key, b1048, "reproduced")
    assert h.defect(key).status == "Reopened"
    with pytest.raises(ValidationError):
        h.observe(key, b1048)
    h.observe(key, b1049)
    assert [h.readiness(b) for b in (b1047, b1048, b1049)] == ["Blocked", "Blocked", "Pending"]


def test_verifying_a_defect_does_not_turn_a_failed_check_into_a_pass():
    key = h.report(h.register(1047))
    b = h.passing(1048)
    h.record(b, "TC-005", "Fail", "Another cause.")
    h.observe(key, b)
    assert [(r.kind, r.code) for r in h.decision(b).reasons] == [("fail", "TC-005")]


# --------------------------------------------------------------------- status


def test_only_listed_status_moves_are_allowed():
    b1047, b1048 = h.register(1047), h.register(1048)
    allowed = {
        "Open": {"In Progress", "Ready for Verification"},
        "In Progress": {"Ready for Verification"},
        "Ready for Verification": {"In Progress"},
        "Verified": {"Closed"},
        "Reopened": {"In Progress", "Ready for Verification"},
        "Closed": set(),
    }

    def reach(status):
        key = h.report(b1047, "Minor")
        if status in ("In Progress", "Ready for Verification"):
            h.move(key, status)
        elif status in ("Verified", "Closed"):
            h.observe(key, b1048)
            if status == "Closed":
                h.move(key, "Closed")
        elif status == "Reopened":
            h.observe(key, b1047, "reproduced")
        assert h.defect(key).status == status
        return key

    for start, targets in allowed.items():
        for target in allowed:
            key = reach(start)
            if target in targets:
                h.move(key, target)
                assert h.defect(key).status == target
            else:
                with pytest.raises(Conflict) as caught:
                    h.move(key, target)
                assert caught.value.code == "status-not-allowed"


@pytest.mark.parametrize("status", ["Ready for Verification", "Verified", "Closed"])
def test_seeing_a_supposedly_fixed_defect_again_reopens_it(status):
    b1047, b1048 = h.register(1047), h.register(1048)
    key = h.report(b1047)
    if status == "Ready for Verification":
        h.move(key, status)
    else:
        h.observe(key, b1048)
        if status == "Closed":
            h.move(key, status)
    h.link(key, b1048)
    assert h.defect(key).status == "Reopened"
    assert h.defect(key).origin_build_id == b1047
    assert h.readiness(b1048) == "Blocked"


# ------------------------------------------------- dispositions and duplicates


def test_critical_cannot_reproduce_is_closed_but_still_blocks_here_and_later():
    b1047, b1048 = h.passing(1047), h.passing(1048)
    key = h.report(b1047)
    h.close_as(key, "Cannot Reproduce")
    assert h.defect(key).status == "Closed"
    assert h.readiness(b1047) == h.readiness(b1048) == "Blocked"
    assert [d.key for d in services.overview().critical] == [key]
    h.edit(key, severity="Major")
    assert h.readiness(b1047) == h.readiness(b1048) == "Ready"


@pytest.mark.parametrize("kind", ["Duplicate", "As Designed", "Cannot Reproduce", "Other"])
def test_dispositions_need_a_known_kind_and_an_explanation(kind):
    key = h.report(h.register())
    with pytest.raises(ValidationError) as caught:
        h.close_as(key, kind, reason="", duplicate_of="")
    assert "reason" in caught.value.errors
    assert ("disposition" in caught.value.errors) == (kind == "Other")
    assert ("duplicate_of" in caught.value.errors) == (kind == "Duplicate")
    assert h.defect(key).disposition is None


def test_a_duplicate_must_name_an_original():
    b = h.register()
    original, copy, third = h.report(b), h.report(b), h.report(b)
    h.close_as(copy, "Duplicate", duplicate_of=original.lower())
    assert h.defect(copy).duplicate_of_id == h.defect(original).id
    assert [d.key for d in services.get_defect(original).duplicates] == [copy]
    for target in (third, copy, "SWD-9999"):
        with pytest.raises(ValidationError) as caught:
            h.close_as(third, "Duplicate", duplicate_of=target)
        assert "duplicate_of" in caught.value.errors
    assert h.readiness(b) == "Blocked", "the original still blocks"


@pytest.mark.parametrize("severity", ["Critical", "Minor"])
def test_a_duplicate_never_clears_a_build_the_original_does_not_affect(severity):
    linux, windows = h.passing(1047), h.passing(1047, platform="Windows")
    original, copy = h.report(linux, severity), h.report(windows, severity)
    before = h.readiness(windows)
    with pytest.raises(ValidationError) as caught:
        h.close_as(copy, "Duplicate", duplicate_of=original)
    assert "Windows Debug" in caught.value.errors["duplicate_of"]
    assert h.readiness(windows) == before

    h.observe(original, windows, "reproduced")
    h.close_as(copy, "Duplicate", duplicate_of=original)
    assert h.readiness(windows) == before, "the original carries the block"


def test_a_duplicate_is_refused_when_the_original_was_already_verified_there():
    b1047, b1048 = h.passing(1047), h.passing(1048)
    original = h.report(b1047)
    h.observe(original, b1048)
    copy = h.report(b1048)
    with pytest.raises(ValidationError):
        h.close_as(copy, "Duplicate", duplicate_of=original)
    assert h.readiness(b1048) == "Blocked"


def test_a_critical_report_is_not_a_duplicate_of_a_milder_one():
    b = h.passing()
    copy = h.report(b)
    with pytest.raises(ValidationError) as caught:
        h.close_as(copy, "Duplicate", duplicate_of=h.report(b, "Minor"))
    assert "Minor" in caught.value.errors["duplicate_of"]
    assert h.readiness(b) == "Blocked"


def test_an_original_stays_critical_while_a_critical_report_relies_on_it():
    b1047, b1048 = h.passing(1047), h.passing(1048)
    original, copy = h.report(b1047), h.report(b1047)
    h.close_as(copy, "Duplicate", duplicate_of=original)

    with pytest.raises(ValidationError) as caught:
        h.edit(original, severity="Minor")
    assert copy in caught.value.errors["severity"]
    assert h.defect(original).severity == "Critical"
    assert h.readiness(b1048) == "Blocked", "nobody verified a fix"

    h.edit(original, title="Clearer title")
    h.edit(copy, severity="Minor")
    h.edit(original, severity="Minor")
    assert h.readiness(b1048) == "Ready", "both reports were reassessed"


def test_a_duplicate_cannot_become_critical_before_its_original():
    b = h.passing()
    original, copy = h.report(b, "Minor"), h.report(b, "Minor")
    h.close_as(copy, "Duplicate", duplicate_of=original)

    with pytest.raises(ValidationError) as caught:
        h.edit(copy, severity="Critical")
    assert original in caught.value.errors["severity"]

    h.edit(original, severity="Critical")
    h.edit(copy, severity="Critical")
    assert h.readiness(b) == "Blocked"


def test_a_fix_is_verified_only_after_the_last_build_a_duplicate_was_seen_on():
    b1047, b1048 = h.passing(1047), h.passing(1048)
    original, copy = h.report(b1047), h.report(b1048)
    h.close_as(copy, "Duplicate", duplicate_of=original)
    assert services.get_defect(original).last_seen.number == 1048

    with pytest.raises(ValidationError) as caught:
        h.observe(original, b1048)
    assert "newer than 1048" in caught.value.errors["build_id"]
    assert h.readiness(b1048) == "Blocked"

    b1049 = h.passing(1049)
    h.observe(original, b1049)
    assert (h.readiness(b1048), h.readiness(b1049)) == ("Blocked", "Ready")


def test_duplicates_of_a_duplicate_count_too():
    b1047, b1048 = h.passing(1047), h.passing(1048)
    root, middle, last = h.report(b1047), h.report(b1047), h.report(b1048)
    h.close_as(last, "Duplicate", duplicate_of=middle)
    h.close_as(middle, "Duplicate", duplicate_of=root)
    with pytest.raises(ValidationError):
        h.observe(root, b1048)
    assert h.readiness(b1048) == "Blocked"


def test_a_downgrade_cannot_drop_the_warning_a_duplicate_left_on_a_later_build():
    b1047, b1048 = h.passing(1047), h.passing(1048)
    original, copy = h.report(b1047), h.report(b1048, "Minor")
    h.close_as(copy, "Duplicate", duplicate_of=original)

    # A Minor defect is not carried, so nothing would be left on 1048.
    with pytest.raises(ValidationError) as caught:
        h.edit(original, severity="Minor")
    assert "Build 1048" in caught.value.errors["severity"]

    h.observe(original, b1048, "reproduced")
    h.edit(original, severity="Minor")
    assert [w.code for w in h.decision(b1048).warnings] == [original]


@pytest.mark.parametrize("seed", range(6))
def test_no_sequence_of_changes_hides_what_a_duplicate_saw(seed):
    rng = random.Random(seed)
    builds = [h.register(n) for n in (1, 2, 3, 4)]
    keys = [h.report(rng.choice(builds), rng.choice(["Critical", "Minor"])) for _ in range(4)]
    actions = [
        lambda k, b: h.link(k, b, notes="Seen."),
        lambda k, b: h.observe(k, b, rng.choice(["verified", "reproduced"])),
        lambda k, b: h.edit(k, severity=rng.choice(["Critical", "Minor"])),
        lambda k, b: h.close_as(k, "Duplicate", duplicate_of=rng.choice(keys)),
        lambda k, b: h.close_as(k, "As Designed"),
        lambda k, b: h.reopen(k),
    ]
    checked = 0
    for _ in range(150):
        try:
            rng.choices(actions, weights=(3, 3, 3, 8, 1, 2))[0](
                rng.choice(keys), rng.choice(builds)
            )
        except ServiceError:
            continue
        snap = services.workspace()
        for copy in snap.defects.values():
            root = copy
            while root.duplicate_of_id is not None:
                root = snap.defects_by_id[root.duplicate_of_id]
            if root is copy or root.disposition:
                continue
            assert not (copy.severity == "Critical" != root.severity)
            latest = {o.build_id: o.outcome for o in copy.observations}
            for build_id in (b for b, outcome in latest.items() if outcome != "verified"):
                found = snap.standing(root, snap.builds[build_id])
                assert found and found.standing.unresolved, (seed, copy.key, root.key, build_id)
                checked += 1
    assert checked > 20


def test_a_critical_verified_on_one_target_stays_listed_while_it_blocks_another():
    linux, windows = h.passing(1047), h.passing(1047, platform="Windows")
    key = h.report(linux)
    h.observe(key, windows, "reproduced")
    h.observe(key, h.register(1048))
    assert h.defect(key).status == "Verified"
    assert [d.key for d in services.workspace().open_critical] == [key]
    h.observe(key, h.register(1048, platform="Windows"))
    assert services.workspace().open_critical == ()


def test_a_dispositioned_defect_accepts_no_more_evidence_until_reopened():
    b1047, b1048 = h.register(1047), h.register(1048)
    key = h.report(b1047)
    h.close_as(key, "Duplicate", duplicate_of=h.report(b1047))
    for attempt in (
        lambda: h.close_as(key),
        lambda: h.link(key, b1048),
        lambda: h.observe(key, b1048),
    ):
        with pytest.raises(Conflict) as caught:
            attempt()
        assert caught.value.code == "defect-dispositioned"

    h.reopen(key)
    d = h.defect(key)
    assert (d.status, d.disposition, d.disposition_reason, d.duplicate_of_id) == (
        "Reopened",
        None,
        None,
        None,
    )
    assert h.readiness(b1047) == h.readiness(b1048) == "Blocked"


def test_reopening_needs_a_disposition_to_withdraw():
    key = h.report(h.register())
    with pytest.raises(Conflict) as caught:
        h.reopen(key)
    assert caught.value.code == "status-not-allowed"


# -------------------------------------------------------------------- reports


def test_an_incomplete_report_names_every_problem_and_uses_no_number():
    b = h.register()
    with pytest.raises(ValidationError) as caught:
        services.file_defect({"severity": "critical", "priority": "", "title": " "})
    assert set(caught.value.errors) == {*h.REPORT, "build_id"}
    assert h.report(b) == "SWD-0001"


def test_a_report_cannot_reference_a_check_the_build_does_not_have():
    b = h.register()
    with pytest.raises(NotFound):
        h.report(b, case_code="TC-999")
    with pytest.raises(NotFound):
        h.link(h.report(b), b, case_code="TC-999")


# ------------------------------------------------------------------ invariant


@pytest.mark.parametrize("seed", range(4))
def test_no_sequence_of_changes_alters_an_assessment_without_a_new_revision(seed):
    """A sign-off is only as good as this: same revision, same assessment."""
    rng = random.Random(seed)
    builds = [h.register(n, p) for n in (1, 2, 3) for p in ("Linux", "Windows")]
    keys = [h.report(rng.choice(builds), rng.choice(["Critical", "Minor"])) for _ in range(3)]

    def assessment():
        snap = services.workspace()
        return {
            b.id: (
                b.revision,
                snap.decision(b).readiness,
                [(r.kind, r.code) for r in snap.decision(b).reasons],
                [
                    (s.defect.key, s.defect.severity, s.standing.unresolved)
                    for s in snap.standings(b)
                ],
            )
            for b in snap.builds.values()
        }

    actions = [
        lambda k, b: h.link(k, b, notes="Seen."),
        lambda k, b: h.observe(k, b, rng.choice(["verified", "reproduced"])),
        lambda k, b: h.edit(k, severity=rng.choice(["Critical", "Major", "Minor"])),
        lambda k, b: h.close_as(k, rng.choice(["As Designed", "Cannot Reproduce"])),
        lambda k, b: h.close_as(k, "Duplicate", duplicate_of=rng.choice(keys)),
        lambda k, b: h.reopen(k),
        lambda k, b: h.move(k, rng.choice(["In Progress", "Ready for Verification", "Closed"])),
        lambda k, b: h.record(b, "TC-005", rng.choice(["Pass", "Fail"])),
    ]
    applied = 0
    for _ in range(80):
        before = assessment()
        try:
            rng.choice(actions)(rng.choice(keys), rng.choice(builds))
        except ServiceError:
            assert assessment() == before
            continue
        applied += 1
        after = assessment()
        for b in builds:
            if after[b][1:] != before[b][1:]:
                assert after[b][0] > before[b][0]
    assert applied > 20
