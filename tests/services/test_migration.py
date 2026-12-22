"""Upgrading a database written by M1."""

import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

from app import create_app, services
from app.cli import ROOT, init_db
from app.models import Base
from tests.services import helpers as h

M1 = """
INSERT INTO meta VALUES ('mode', 'local');
INSERT INTO projects (id, name, key) VALUES (1, 'Swordster', 'SWD');
INSERT INTO builds (id, project_id, number, branch, commit_hash, platform, configuration,
                    release_notes, created_at, revision) VALUES
  (1, 1, 1047, 'develop', 'a1b2c3d', 'Linux', 'Debug', 'Controllers', '2026-12-20 09:00:00', 2),
  (2, 1, 1048, 'fix/pause', NULL, 'Linux', 'Debug', NULL, '2026-12-20 09:10:00', 1);
INSERT INTO checklist_items (id, build_id, case_code, title, priority, required) VALUES
  (1, 1, 'TC-005', 'Attack before and after pausing', 'Critical', 1),
  (2, 2, 'TC-005', 'Attack before and after pausing', 'Critical', 1);
INSERT INTO attempts (id, item_id, sequence, result, notes, recorded_at) VALUES
  (1, 1, 1, 'Fail', 'Attack ignored after pause.', '2026-12-20 09:05:00'),
  (2, 2, 1, 'Pass', '', '2026-12-20 09:15:00'),
  (3, 1, 2, 'Pass', 'Retested.', '2026-12-20 09:20:00');
INSERT INTO approvals (id, build_id, revision, approved_at) VALUES
  (1, 1, 2, '2026-12-20 09:25:00');
"""


def migrate(app, action, revision):
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    with app.extensions["buildguard.engine"].connect() as connection:
        config.attributes["connection"] = connection
        action(config, revision)
        connection.commit()


def rows(path, query):
    with sqlite3.connect(path) as connection:
        return connection.execute(query).fetchall()


@pytest.fixture
def m1(tmp_path):
    """(app, database path) for an M1 database that has not been upgraded."""
    path = tmp_path / "m1.sqlite"
    app = create_app({"MODE": "local", "DATABASE": str(path)}, instance_path=str(tmp_path / "m1"))
    migrate(app, command.upgrade, "0001")
    with sqlite3.connect(path) as connection:
        connection.executescript(M1)
    with app.app_context():
        yield app, path
    app.extensions["buildguard.engine"].dispose()


OLD_TABLES = {
    "builds": "SELECT id, number, branch, commit_hash, release_notes, created_at, revision "
    "FROM builds",
    "items": "SELECT id, build_id, case_code, title, required FROM checklist_items",
    "attempts": "SELECT * FROM attempts",
    "approvals": "SELECT * FROM approvals",
}


def test_upgrading_preserves_records_and_fills_the_activity_log_in_order(m1):
    _app, path = m1
    before = {name: rows(path, query) for name, query in OLD_TABLES.items()}
    init_db()
    assert {name: rows(path, query) for name, query in OLD_TABLES.items()} == before
    events = list(reversed(services.activity().events))
    assert [(f"{e.at:%H:%M}", e.type, e.title, e.build.number) for e in events] == [
        ("09:00", "build", "Build 1047 registered", 1047),
        ("09:05", "result", "TC-005 recorded as Fail", 1047),
        ("09:10", "build", "Build 1048 registered", 1048),
        ("09:15", "result", "TC-005 recorded as Pass", 1048),
        ("09:20", "result", "TC-005 retested as Pass", 1047),
        ("09:25", "signoff", "QA sign-off approved for Build 1047", 1047),
    ]
    init_db()
    assert services.activity().total == 6, "repeating init-db adds nothing"


def test_upgraded_builds_keep_their_decisions_and_accept_new_work(m1):
    init_db()
    assert (h.readiness(1), h.signed_off(1), h.signed_off(2)) == ("Ready", True, False)
    assert h.report(1) == "SWD-0001"
    assert not h.signed_off(1)
    assert h.readiness(2) == "Blocked"


def test_downgrading_returns_to_m1_and_can_be_upgraded_again(m1):
    app, path = m1
    before = rows(path, "SELECT name, sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")
    names = {name for name, _ in before}
    init_db()
    original = h.report(1)
    h.close_as(h.report(1), "Duplicate", duplicate_of=original)
    h.correct(1, notes="Amended.")
    attempts = rows(path, "SELECT * FROM attempts")
    migrate(app, command.downgrade, "0001")
    left = rows(path, "SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")
    assert {name for (name,) in left} == names
    assert rows(path, "SELECT * FROM attempts") == attempts
    init_db()
    assert services.activity().total == 6


def test_migrations_produce_the_schema_the_models_describe(app):
    engine = app.extensions["buildguard.engine"]
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": True})
        assert compare_metadata(context, Base.metadata) == []
        # Autogenerate ignores check constraints and AUTOINCREMENT.
        inspector = inspect(connection)
        for table in Base.metadata.sorted_tables:
            declared = {
                c.name
                for c in table.constraints
                if c.__visit_name__ in ("check_constraint", "table_or_column_check_constraint")
            }
            migrated = {c["name"] for c in inspector.get_check_constraints(table.name)}
            assert migrated == declared, table.name
        events = connection.scalar(text("SELECT sql FROM sqlite_master WHERE name = 'events'"))
        assert "AUTOINCREMENT" in events
