from __future__ import annotations

import io

import pytest

from app import create_app
from app.cli import init_db
from tests.api import contract

BUILD_1047 = {
    "project": "Swordster",
    "build_number": 1047,
    "branch": "develop",
    "commit_hash": "a1b2c3d",
    "platform": "Linux",
    "configuration": "Debug",
    "release_notes": "Controller regression check",
}
REPORT = {
    "title": "Attack input is lost after resuming",
    "steps": "Attack, pause, resume, attack",
    "expected": "The second attack lands",
    "actual": "Nothing happens",
    "severity": "Critical",
    "priority": "Low",
}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
CASES = [f"TC-{n:03d}" for n in range(1, 11)]
OPTIONAL = "TC-009"


class Api:
    """A client that holds every response to the OpenAPI document."""

    def __init__(self, client):
        self.client = client

    def request(self, method: str, path: str, expect: int, **kwargs):
        response = self.client.open(f"/api{path}", method=method, **kwargs)
        assert response.status_code == expect, response.get_data(as_text=True)
        contract.check(method, f"/api{path}", response)
        return response

    def get(self, path: str, expect: int = 200) -> dict:
        return self.request("GET", path, expect).get_json()

    def post(self, path: str, body, expect: int = 201) -> dict:
        return self.request("POST", path, expect, json=body).get_json()

    def patch(self, path: str, body, expect: int = 200) -> dict:
        return self.request("PATCH", path, expect, json=body).get_json()

    def upload(self, path: str, name: str, content: bytes, expect: int = 201) -> dict:
        data = {"file": (io.BytesIO(content), name)}
        return self.request("POST", path, expect, data=data).get_json()

    def error(self, method: str, path: str, status: int, body=None) -> dict:
        kwargs = {} if body is None else {"json": body}
        return self.request(method, path, status, **kwargs).get_json()["error"]

    # Setup shortcuts

    def register(self, **overrides) -> dict:
        return self.post("/builds", {**BUILD_1047, **overrides})

    def revision(self, build_id: int) -> int:
        return self.get(f"/builds/{build_id}")["revision"]

    def attempt(self, build_id: int, code: str, result: str = "Pass", notes: str = "") -> dict:
        body = {"revision": self.revision(build_id), "result": result, "notes": notes}
        return self.post(f"/builds/{build_id}/items/{code}/attempts", body)

    def pass_all(self, build_id: int, skip: tuple[str, ...] = (OPTIONAL,)) -> dict:
        for code in CASES:
            if code not in skip:
                state = self.attempt(build_id, code)
        return state

    def approve(self, build_id: int, expect: int = 201, **extra) -> dict:
        body = {"revision": self.revision(build_id), **extra}
        return self.post(f"/builds/{build_id}/approvals", body, expect)

    def report(self, build_id: int, **overrides) -> dict:
        return self.post("/defects", {**REPORT, "build_id": build_id, **overrides})


@pytest.fixture
def api(app):
    return Api(app.test_client())


@pytest.fixture
def local_api(tmp_path):
    """The API in local mode, where exports can be attached."""
    app = create_app(
        {"MODE": "local", "DATABASE": str(tmp_path / "local.sqlite")}, instance_path=str(tmp_path)
    )
    with app.app_context():
        init_db()
    yield Api(app.test_client())
    app.extensions["buildguard.engine"].dispose()


@pytest.fixture
def build(api) -> dict:
    return api.register()


def writes(api) -> int:
    """Every write appends an event, so an unchanged total means nothing was saved."""
    return api.get("/activity")["total"]
