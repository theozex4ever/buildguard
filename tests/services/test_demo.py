"""Synthetic scenarios: complete, repeatable and impossible to mix with real records."""

from datetime import datetime

import click
import pytest
from sqlalchemy import DateTime, func, select

from app import clock, demo, services
from app.cli import seed_demo
from app.db import reading
from app.models import Base
from app.services import Conflict, ValidationError
from tests.services import helpers as h


def by_target():
    return {(b.number, b.target): b for b in services.workspace().builds.values()}


def test_studio_shows_a_blocked_build_and_a_verified_fix():
    demo.load_scenario("studio")
    builds, snap = by_target(), services.workspace()
    assert snap.decision(builds[1047, "Linux Debug"]).readiness == "Blocked"
    fixed = snap.decision(builds[1048, "Linux Debug"])
    assert (fixed.readiness, fixed.counts.passed) == ("Testing", 2)
    # Every kind of record the pages have to show is present.
    seen = {snap.decision(b).readiness for b in builds.values()}
    assert seen == {"Pending", "Testing", "Blocked", "Ready", "Ready with warnings"}
    approvals = services.get_build(builds[1042, "Linux Debug"].id).approvals
    assert [(bool(a.revoked_at), a.current) for a in approvals] == [(True, False), (False, True)]


def test_journey_leaves_1047_and_1048_to_the_visitor():
    demo.load_scenario("journey")
    assert max(number for number, _ in by_target()) == 1046
    assert h.readiness(h.register(1047)) == "Pending"


def test_crowded_adds_46_defects_to_studio():
    demo.load_scenario("studio")
    before = len(services.workspace().defects)
    demo.load_scenario("crowded")
    assert len(services.workspace().defects) == before + 46


def test_empty_removes_everything_and_restarts_numbering():
    demo.load_scenario("studio")
    demo.load_scenario("empty")
    snap = services.workspace()
    assert (snap.builds, snap.defects, services.activity().total) == ({}, {}, 0)
    assert h.report(h.register()) == "SWD-0001"


@pytest.mark.parametrize("name", demo.SCENARIOS)
def test_no_date_is_in_the_future_just_after_midnight(name):
    moment = datetime(2026, 3, 1, 0, 0, 1)
    with clock.at(moment):
        demo.load_scenario(name)
    with reading() as session:
        for table in Base.metadata.sorted_tables:
            for column in table.columns:
                if isinstance(column.type, DateTime):
                    newest = session.scalar(select(func.max(column)))
                    assert newest is None or newest <= moment, column
    times = [e.at for e in services.activity(limit=1000).events]
    assert times == sorted(times, reverse=True), "newest first by date as well as by ID"


def test_a_failed_reset_keeps_the_previous_records(monkeypatch):
    demo.load_scenario("journey")
    before = h.dump()

    def fail(*_args):
        raise RuntimeError("stopped halfway")

    monkeypatch.setattr(demo, "_current", fail)
    with pytest.raises(RuntimeError):
        demo.load_scenario("studio")
    assert h.dump() == before


def test_seeding_never_touches_a_workspace_with_records():
    h.register(7)
    before = h.dump()
    assert seed_demo() is False
    assert h.dump() == before


def test_an_unknown_scenario_changes_nothing():
    h.register()
    before = h.dump()
    with pytest.raises(ValidationError):
        demo.load_scenario("studio2")
    assert h.dump() == before


def test_local_records_cannot_be_replaced_or_seeded(local_app):
    with local_app.app_context():
        h.register()
        before = h.dump()
        with pytest.raises(Conflict) as caught:
            demo.load_scenario("empty")
        assert caught.value.code == "demo-only"
        with pytest.raises(click.ClickException):
            seed_demo()
        reset = local_app.test_cli_runner().invoke(args=["seed-demo", "--reset"])
        assert reset.exit_code != 0
        assert h.dump() == before


def test_seeded_files_are_labelled_simulated():
    demo.load_scenario("studio")
    files = [e for key in services.workspace().defects for e in services.get_defect(key).evidence]
    assert files and all(e.simulated for e in files)
