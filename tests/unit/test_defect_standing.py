"""Which builds a defect applies to, and how two results compare."""

from itertools import product

import pytest

from app.rules import MOVES, STATUSES, comparison_group, standing


def unresolved(severity, observations, number, disposition=None):
    found = standing(severity, disposition, observations, number)
    return None if found is None else found.unresolved


def test_a_fix_verified_on_1048_never_clears_1047():
    seen = [(1047, "reported"), (1048, "verified")]
    assert unresolved("Critical", seen, 1047) is True
    assert unresolved("Critical", seen, 1048) is False
    assert unresolved("Critical", seen, 1049) is None


def test_only_critical_defects_carry_forward():
    seen = [(1047, "reported")]
    carried = standing("Critical", None, seen, 1050)
    assert (carried.carried, carried.from_number, carried.unresolved) == (True, 1047, True)
    for severity in ("Major", "Minor", "Cosmetic"):
        assert standing(severity, None, seen, 1050) is None
        assert unresolved(severity, seen, 1047) is True


def test_a_regression_after_verification_blocks_from_that_build_on():
    seen = [(1047, "reported"), (1048, "verified"), (1050, "reproduced")]
    assert [unresolved("Critical", seen, n) for n in (1047, 1048, 1049, 1050, 1051)] == [
        True,
        False,
        None,
        True,
        True,
    ]


def test_the_newest_observation_on_one_build_wins():
    assert unresolved("Critical", [(1047, "verified"), (1047, "reproduced")], 1047) is True
    assert unresolved("Critical", [(1047, "reproduced"), (1047, "verified")], 1047) is False


def test_late_evidence_from_an_older_build_does_not_override_a_newer_build():
    seen = [(1048, "reported"), (1050, "verified"), (1049, "reproduced")]
    assert unresolved("Critical", seen, 1050) is False
    assert unresolved("Critical", seen, 1051) is None
    assert unresolved("Critical", seen, 1049) is True


def test_a_build_with_a_lower_number_never_inherits_a_later_problem():
    """Registration order is irrelevant: 1046 registered after 1047 predates the defect."""
    assert standing("Critical", None, [(1047, "reported")], 1046) is None


@pytest.mark.parametrize(
    ("severity", "disposition", "blocks"),
    [
        ("Critical", "Cannot Reproduce", True),
        ("Critical", "Duplicate", False),
        ("Critical", "As Designed", False),
        ("Critical", "Environment Issue", False),
        ("Major", "Cannot Reproduce", False),
    ],
)
def test_dispositions_resolve_except_critical_cannot_reproduce(severity, disposition, blocks):
    seen = [(1047, "reported")]
    here = standing(severity, disposition, seen, 1047)
    assert (here.unresolved, here.dispositioned) == (blocks, not blocks)
    assert (standing(severity, disposition, seen, 1048) is not None) == blocks


def reference_standing(severity, disposition, observations, number):
    """The prototype's rule, restated: sort what was seen up to this build, take the last."""
    seen = sorted(
        (build, order, outcome)
        for order, (build, outcome) in enumerate(observations)
        if build <= number
    )
    if not seen:
        return None
    build, _, outcome = seen[-1]
    closed = bool(disposition) and (severity, disposition) != ("Critical", "Cannot Reproduce")
    if build != number and (severity != "Critical" or outcome == "verified" or closed):
        return None
    return build != number, build, not closed and outcome != "verified"


def test_every_short_history_matches_the_prototype_rule():
    steps = list(product((1, 2, 3), ("reproduced", "verified")))
    for size in range(4):
        for history in product(steps, repeat=size):
            for severity, disposition, number in product(
                ("Critical", "Major"), (None, "Cannot Reproduce", "Duplicate"), (1, 2, 3, 4)
            ):
                got = standing(severity, disposition, history, number)
                got = got and (got.carried, got.from_number, got.unresolved)
                want = reference_standing(severity, disposition, history, number)
                assert got == want, (severity, disposition, history, number)


@pytest.mark.parametrize(
    ("before", "groups"),
    [
        # after:    Pending     Pass             Fail           Blocked
        ("Pending", ("untested", "newly-passing", "new-failure", "newly-blocked")),
        ("Pass", ("untested", "unchanged", "new-failure", "newly-blocked")),
        ("Fail", ("untested", "fixed", "persistent", "newly-blocked")),
        ("Blocked", ("untested", "newly-passing", "new-failure", "still-blocked")),
    ],
)
def test_comparison_groups(before, groups):
    results = ("Pending", "Pass", "Fail", "Blocked")
    assert tuple(comparison_group(before, after) for after in results) == groups


def test_no_status_move_claims_verification_or_reopening_without_an_observation():
    assert set(MOVES) == set(STATUSES)
    reachable = {status for moves in MOVES.values() for status in moves}
    assert reachable == {"In Progress", "Ready for Verification", "Closed"}
    assert [status for status, moves in MOVES.items() if "Closed" in moves] == ["Verified"]
