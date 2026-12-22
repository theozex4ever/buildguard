"""Bodies of the wrong shape, type or size, and errors outside any endpoint."""

import json

import pytest

from app import create_app
from app.openapi import SCHEMAS
from tests.api import contract
from tests.api.conftest import BUILD_1047, REPORT, Api, writes

JSON_WRITES = [
    ("POST", "/builds", "Registration"),
    ("POST", "/builds/1/items/TC-005/attempts", "AttemptRequest"),
    ("POST", "/builds/1/items/TC-005/attempts/1/corrections", "CorrectionRequest"),
    ("POST", "/builds/1/approvals", "ApprovalRequest"),
    ("POST", "/builds/1/revocations", "RevocationRequest"),
    ("POST", "/defects", "DefectReport"),
    ("PATCH", "/defects/SWD-0001", "DefectEdit"),
    ("POST", "/defects/SWD-0001/observations", "ObservationRequest"),
    ("POST", "/defects/SWD-0001/links", "LinkRequest"),
    ("POST", "/defects/SWD-0001/status", "StatusRequest"),
    ("POST", "/defects/SWD-0001/disposition", "DispositionRequest"),
    ("POST", "/defects/SWD-0001/reopen", "ReopenRequest"),
]
WRONG = {
    "string": [True, 1, 1.5, ["Pass"], {"a": 1}],
    "integer": [True, 1.5, "1", [1], {"a": 1}, 10**30, float("nan")],
    "boolean": ["true", 1, [True], {"a": True}],
}


def wrong_values():
    for method, path, name in JSON_WRITES:
        for field, schema in SCHEMAS[name]["properties"].items():
            kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
            for value in [*WRONG[kinds[0]], *([] if "null" in kinds else [None])]:
                yield pytest.param(method, path, name, field, value, id=f"{name}-{field}-{value}")


@pytest.fixture
def workspace(api, build):
    """Records behind every address in JSON_WRITES, so a wrong type is the only problem."""
    api.attempt(build["id"], "TC-005", "Fail", "Attack ignored")
    api.report(build["id"], **REPORT)
    return api


def test_every_json_write_is_covered():
    documented = {
        (method.upper(), op["requestBody"]["content"]["application/json"]["schema"]["$ref"])
        for methods in contract.DOCUMENT["paths"].values()
        for method, op in methods.items()
        if "application/json" in op.get("requestBody", {}).get("content", {})
    }
    assert documented == {(m, f"#/components/schemas/{name}") for m, _path, name in JSON_WRITES}


def test_api_03_no_field_accepts_another_json_type(workspace):
    """One workspace for all cases: none of them may change it."""
    api = workspace
    before = writes(api)
    for case in wrong_values():
        method, path, name, field, value = case.values
        example = SCHEMAS[name]["examples"][0]
        error = api.error(method, path, 422, {**example, field: value})
        assert list(error["fields"]) == [field], case.id
    assert writes(api) == before


@pytest.mark.parametrize(("method", "path", "name"), JSON_WRITES)
@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "malformed-json"),
        (b"{", "malformed-json"),
        (b'{"revision": 0,}', "malformed-json"),
        (b"\xff\xfe", "malformed-json"),
        (b"[" * 200_000, "malformed-json"),
        (b"[]", "not-an-object"),
        (b"null", "not-an-object"),
        (b'"text"', "not-an-object"),
        (b"3", "not-an-object"),
    ],
)
def test_api_03_malformed_bodies_are_400(api, method, path, name, data, code):
    response = api.request(method, path, 400, data=data, content_type="application/json")
    assert response.get_json()["error"]["code"] == code


@pytest.mark.parametrize(("method", "path", "name"), JSON_WRITES)
def test_other_content_types_are_415(api, method, path, name):
    for kwargs in (
        {"data": BUILD_1047},
        {"data": json.dumps(BUILD_1047), "content_type": "text/plain"},
        {},
    ):
        response = api.request(method, path, 415, **kwargs)
        assert response.get_json()["error"]["code"] == "unsupported-media-type"


def test_json_with_a_charset_is_accepted(api):
    api.request(
        "POST",
        "/builds",
        201,
        data=json.dumps(BUILD_1047),
        content_type="application/json; charset=utf-8",
    )


def test_unpaired_surrogates_are_refused(api):
    """Valid JSON, but text that SQLite and UTF-8 responses cannot hold."""
    for data in ('{"branch": "\\ud800"}', '{"\\ud800": 1}'):
        response = api.request("POST", "/builds", 422, data=data, content_type="application/json")
        assert response.get_json()["error"]["fields"]


def test_text_is_stored_exactly(api):
    notes = "Ünïcode ✓ <script>alert('x')</script>\n{{ 7 * 7 }}"
    assert api.register(release_notes=notes)["release_notes"] == notes


def test_large_bodies_are_413(api):
    body = {**BUILD_1047, "release_notes": "x" * (7 * 1024 * 1024)}
    assert api.error("POST", "/builds", 413, body)["code"] == "too-large"


@pytest.mark.parametrize("path", ["", "/", "/nope", "/builds/", "/builds/abc", "/builds/1/nope"])
def test_unknown_api_routes_are_json_404(api, path):
    assert api.error("GET", path, 404)["code"] == "not-found"


def test_wrong_method_is_json_405_with_allow(api):
    response = api.request("DELETE", "/builds", 405)
    assert response.get_json()["error"]["code"] == "method-not-allowed"
    assert {"GET", "POST"} <= set(response.headers["Allow"].split(", "))


@pytest.mark.parametrize("path", ["/nope", "/apiary", "/health/api/x"])
def test_other_routes_keep_their_own_errors(app, path):
    """Checked before rendering, so this does not depend on the error pages."""
    with app.test_request_context(path) as context:
        assert context.request.routing_exception.code == 404
        assert app.preprocess_request() is None


def test_unexpected_errors_are_json(app, api, monkeypatch):
    app.config["PROPAGATE_EXCEPTIONS"] = False

    def fail(**_filters):
        raise ZeroDivisionError("private detail")

    monkeypatch.setattr("app.services.list_builds", fail)
    response = app.test_client().get("/api/builds")
    assert response.status_code == 500
    assert response.get_json()["error"]["code"] == "internal-error"
    assert "private detail" not in response.get_data(as_text=True)


def test_uninitialized_storage_is_503(tmp_path):
    app = create_app(
        {"MODE": "demo", "DATABASE": str(tmp_path / "empty.sqlite")}, instance_path=str(tmp_path)
    )
    api = Api(app.test_client())
    assert api.error("GET", "/builds", 503)["code"] == "storage-unavailable"
    assert api.error("POST", "/builds", 503, BUILD_1047)["code"] == "storage-unavailable"
    api.get("/openapi.json")


def test_cross_site_writes_are_refused(api):
    headers = {"Origin": "https://example.com"}
    response = api.request("POST", "/builds", 403, json=BUILD_1047, headers=headers)
    assert response.get_json()["error"]["code"] == "cross-site-request"
    assert api.get("/builds")["builds"] == []


def test_untrusted_hosts_get_json(app):
    response = app.test_client().get("/api/builds", headers={"Host": "rebind.example"})
    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "bad-request"
