"""Migrations, repeatable init-db and demo isolation (ADR 0006)."""

import pytest
from click import ClickException

from app import create_app
from app.cli import init_db, seed_demo
from app.db import StorageModeError
from app.services import list_builds, register_build
from tests.integration.helpers import BUILD_1047


def test_init_db_is_repeatable_and_preserves_records(app):
    with app.app_context():
        register_build(BUILD_1047)
        init_db()
        assert [b.number for b in list_builds()] == [1047]


def test_seed_demo_fills_an_empty_database_once(app):
    with app.app_context():
        assert seed_demo() is True
        seeded = [(b.id, b.revision) for b in list_builds()]
        assert seed_demo() is False
        assert [(b.id, b.revision) for b in list_builds()] == seeded


def test_seed_demo_leaves_existing_records_alone(app):
    with app.app_context():
        register_build(BUILD_1047)
        assert seed_demo() is False
        assert [b.number for b in list_builds()] == [1047]


def test_seed_demo_refuses_a_local_database(tmp_path):
    local = create_app(
        {"MODE": "local", "DATABASE": str(tmp_path / "local.sqlite")}, instance_path=str(tmp_path)
    )
    with local.app_context():
        init_db()
        with pytest.raises(ClickException):
            seed_demo()
        assert list_builds() == []


def test_a_demo_database_cannot_be_opened_in_local_mode(app):
    with pytest.raises(RuntimeError, match="holds demo records"):
        create_app(
            {"MODE": "local", "DATABASE": app.config["DATABASE"]}, instance_path=app.instance_path
        )


def test_modes_use_separate_default_files(tmp_path, monkeypatch):
    monkeypatch.delenv("BUILDGUARD_DATABASE", raising=False)
    demo = create_app({"MODE": "demo"}, instance_path=str(tmp_path))
    local = create_app({"MODE": "local"}, instance_path=str(tmp_path))
    assert demo.config["DATABASE"] != local.config["DATABASE"]
    assert demo.config["DATABASE"].endswith("buildguard-demo.sqlite")


def test_running_demo_instance_cannot_write_a_database_later_initialized_as_local(tmp_path):
    path = str(tmp_path / "shared.sqlite")
    demo = create_app({"MODE": "demo", "DATABASE": path}, instance_path=str(tmp_path))
    client = demo.test_client()
    assert client.get("/health").status_code == 503  # not initialized yet

    local = create_app({"MODE": "local", "DATABASE": path}, instance_path=str(tmp_path))
    with local.app_context():
        init_db()

    response = client.post("/builds", data=BUILD_1047)
    assert response.status_code == 503
    assert b"not initialized for demo mode" in response.data
    with demo.app_context(), pytest.raises(StorageModeError):
        register_build(BUILD_1047)
    with local.app_context():
        assert list_builds() == []
