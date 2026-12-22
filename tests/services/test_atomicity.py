"""Partial writes, stale writes, real races and reads during a write."""

import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app import services
from app.db import transaction
from app.models import Build
from app.services import Conflict, defects, evidence, verification
from tests.services import helpers as h
from tests.services.writes import WRITES, workspace


@pytest.mark.parametrize("name", WRITES)
def test_a_failure_late_in_a_write_leaves_nothing_behind(name, monkeypatch):
    """Activity is logged after the main changes, so failing there shows the rollback.

    The comparison covers build and defect revisions and the next defect number."""
    w = workspace()
    before = h.dump()

    def fail(session, *_args, **_refs):
        session.flush()
        raise RuntimeError("disk trouble")

    for module in (verification, defects, evidence):
        monkeypatch.setattr(module, "log", fail)
    with pytest.raises(RuntimeError, match="disk trouble"):
        WRITES[name](w)
    assert h.dump() == before


def test_a_duplicate_registration_leaves_no_second_checklist():
    h.register(1047)
    before = h.dump()
    with pytest.raises(Conflict) as caught:
        h.register(1047)
    assert caught.value.code == "duplicate-build"
    assert h.dump() == before


def test_stale_defect_writes_change_nothing():
    b1047, b1048 = h.register(1047), h.register(1048)
    key, closed = h.report(b1047), h.report(b1047)
    h.close_as(closed)
    stale = {"revision": h.defect(key).revision}
    h.move(key, "In Progress")
    before = h.dump()
    writes = [
        lambda: services.set_status(key, {**stale, "status": "Ready for Verification"}),
        lambda: services.observe_defect(
            key, {**stale, "build_id": b1048, "outcome": "verified", "notes": "Works."}
        ),
        lambda: services.edit_defect(key, {**h.REPORT, **stale}),
        lambda: services.disposition_defect(
            key, {**stale, "disposition": "As Designed", "reason": "Meant."}
        ),
        lambda: services.reopen_defect(closed, {**stale, "reason": "Again."}),
    ]
    for write in writes:
        with pytest.raises(Conflict) as caught:
            write()
        assert caught.value.code == "stale-revision"
    assert h.dump() == before


def race(app, *calls):
    """Start every call at once in its own thread; return results or service errors."""
    gate = threading.Barrier(len(calls))

    def run(call):
        with app.app_context():
            gate.wait(timeout=10)
            try:
                return call()
            except Conflict as exc:
                return exc.code

    with ThreadPoolExecutor(len(calls)) as pool:
        return list(pool.map(run, calls))


def test_two_threads_on_one_revision_store_one_attempt(app):
    b = h.register()
    outcomes = race(
        app,
        *(
            lambda r=r: services.record_attempt(
                b, "TC-005", {"revision": 0, "result": r, "notes": "Raced."}
            )
            for r in ("Pass", "Fail")
        ),
    )
    assert outcomes.count("stale-revision") == 1
    (saved,) = (o for o in outcomes if o != "stale-revision")
    assert [a.result for a in services.get_build(b).item("TC-005").attempts] == [saved.result]
    assert h.revision(b) == 1


def test_simultaneous_approvals_share_one_record(app):
    b = h.passing()
    at = {"revision": h.revision(b)}
    outcomes = race(app, *[lambda: services.approve(b, at)] * 4)
    assert len({o.approval_id for o in outcomes}) == 1
    assert sorted(o.created for o in outcomes) == [False, False, False, True]


def test_simultaneous_reports_get_different_numbers(app):
    b = h.register()
    keys = race(app, *[lambda: h.report(b)] * 4)
    assert sorted(keys) == ["SWD-0001", "SWD-0002", "SWD-0003", "SWD-0004"]


def test_reads_neither_wait_for_nor_see_an_open_write(app):
    b = h.register()

    def read():
        with app.app_context():
            return services.workspace().builds[b].revision

    with ThreadPoolExecutor(1) as pool, transaction():
        h.record(b)
        assert pool.submit(read).result(timeout=5) == 0
    assert h.revision(b) == 1


def test_services_composed_in_one_transaction_see_each_others_revisions():
    """A caller may hold a build row while nested services advance its revision."""
    b = h.passing()
    with transaction() as session:
        row = session.scalar(select(Build).where(Build.id == b))
        outcome = h.record(b, "TC-005")
        assert services.approve(b, {"revision": outcome.revision}).created
        assert row.id == b
    assert h.signed_off(b)
