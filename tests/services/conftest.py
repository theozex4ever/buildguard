from __future__ import annotations

import pytest

from app import create_app
from app.cli import init_db


@pytest.fixture(autouse=True)
def context(app):
    with app.app_context():
        yield app


@pytest.fixture
def local_app(tmp_path):
    """An app in local mode with its own database. Tests push its context themselves."""
    home = tmp_path / "local"
    app = create_app(
        {"MODE": "local", "DATABASE": str(home / "local.sqlite")}, instance_path=str(home)
    )
    with app.app_context():
        init_db()
    yield app
    app.extensions["buildguard.engine"].dispose()
