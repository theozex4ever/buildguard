"""The cached read model always equals what the database holds."""

import subprocess
import sys

import pytest

from app import create_app, demo, services
from app.db import reading, transaction
from app.services import snapshot
from tests.services import helpers as h
from tests.services.writes import READS, WRITES, workspace


def uncached():
    with reading() as session:
        return snapshot._build(session, 0)


def test_the_table_covers_every_public_write():
    public = {n for n in services.__all__ if n.islower()}
    assert public - READS - {"ensure_projects"} == set(WRITES) - {"attach"}


@pytest.mark.parametrize("name", WRITES)
def test_every_write_is_visible_immediately(name):
    w = workspace()
    before = services.workspace()
    WRITES[name](w)
    after = services.workspace()
    assert after.version > before.version
    assert h.describe(after) == h.describe(uncached())
    if name != "attach":  # evidence is metadata outside the snapshot
        assert h.describe(after) != h.describe(before)


def test_the_snapshot_is_reused_until_something_changes():
    b = h.register()
    first = services.workspace()
    services.get_build(b)
    assert services.workspace() is first
    key = h.report(b)
    second = services.workspace()
    h.edit(key)  # saving an unchanged report writes nothing
    assert services.workspace() is second


def test_a_rolled_back_write_never_reaches_the_cache():
    """The next commit reuses the rolled-back event ID, so a poisoned cache would be served."""
    b = h.register()
    before = services.workspace()
    with pytest.raises(RuntimeError), transaction():
        h.record(b, "TC-005", "Fail", "Never happened.")
        inside = services.workspace()
        assert inside.builds[b].item("TC-005").result == "Fail"
        raise RuntimeError
    assert services.workspace() is before
    h.record(b, "TC-001", "Pass")
    after = services.workspace()
    assert after.version == inside.version
    assert (after.builds[b].item("TC-005").result, after.builds[b].item("TC-001").result) == (
        "Pending",
        "Pass",
    )


def test_a_second_app_on_the_same_file_sees_each_write(app):
    other = create_app(
        {"MODE": "demo", "DATABASE": app.config["DATABASE"]}, instance_path=app.instance_path
    )
    b = h.register()

    def elsewhere():
        with other.app_context():
            return h.build(b).item("TC-005").result

    assert elsewhere() == "Pending"
    h.record(b, "TC-005", "Fail", "Broken.")
    assert elsewhere() == "Fail"
    with other.app_context():
        h.record(b, "TC-005", "Pass")
    assert h.build(b).item("TC-005").result == "Pass"
    other.extensions["buildguard.engine"].dispose()


def test_a_write_by_another_process_is_seen(app):
    b = h.register()
    assert h.readiness(b) == "Pending"
    script = (
        "import sys; from app import create_app, services\n"
        "app = create_app({'MODE': 'demo', 'DATABASE': sys.argv[1]}, instance_path=sys.argv[2])\n"
        "with app.app_context():\n"
        f"    services.record_attempt({b}, 'TC-005', "
        "{'revision': 0, 'result': 'Fail', 'notes': 'Elsewhere.'})\n"
    )
    subprocess.run(
        [sys.executable, "-c", script, app.config["DATABASE"], app.instance_path],
        check=True,
        timeout=60,
    )
    assert h.readiness(b) == "Blocked"


def test_replacing_the_demo_records_replaces_the_snapshot():
    """Build IDs start again after a reset, so a stale snapshot would look plausible."""
    versions = set()
    for name in ("studio", "journey", "empty", "studio"):
        demo.load_scenario(name)
        snap = services.workspace()
        assert h.describe(snap) == h.describe(uncached())
        versions.add(snap.version)
    assert len(versions) == 4
