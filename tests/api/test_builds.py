"""Registration, reading, filters and the export check."""

import pytest

from tests.api.conftest import BUILD_1047, CASES, writes


def test_api_01_created_build_reads_back(api):
    response = api.request("POST", "/builds", 201, json=BUILD_1047)
    created = response.get_json()
    assert response.headers["Location"] == f"/api/builds/{created['id']}"
    assert (created["revision"], created["readiness"]) == (0, "Pending")

    read = api.get(f"/builds/{created['id']}")
    assert read == created
    assert {name: read[name] for name in BUILD_1047} == BUILD_1047
    assert [i["case_code"] for i in read["items"]] == CASES
    assert [i["case_code"] for i in read["items"] if not i["required"]] == ["TC-009"]
    assert read["counts"] == {"required": 9, "passed": 0, "failed": 0, "blocked": 0, "pending": 9}
    assert [r["kind"] for r in read["reasons"]] == ["pending"] * 9
    assert read["current_approval"] is read["artifact"] is None


def test_api_02_duplicate_is_refused_and_rolled_back(api, build):
    before = writes(api)
    error = api.error("POST", "/builds", 409, {**BUILD_1047, "branch": "other"})
    assert error["code"] == "duplicate-build"
    assert writes(api) == before
    assert [b["branch"] for b in api.get("/builds")["builds"]] == ["develop"]


def test_same_number_on_another_platform_is_a_different_build(api, build):
    assert api.register(platform="Windows")["id"] != build["id"]


@pytest.mark.parametrize(
    ("change", "field"),
    [
        ({"project": ""}, "project"),
        ({"project": "Unknown"}, "project"),
        ({"build_number": 0}, "build_number"),
        ({"build_number": -1}, "build_number"),
        ({"build_number": 2**31}, "build_number"),
        ({"build_number": 10**30}, "build_number"),
        ({"branch": "   "}, "branch"),
        ({"branch": "x" * 201}, "branch"),
        ({"commit_hash": "zzzzzzz"}, "commit_hash"),
        ({"platform": "macOS"}, "platform"),
        ({"configuration": "Profile"}, "configuration"),
        ({"release_notes": "x" * 5001}, "release_notes"),
        ({"artifact_path": "/srv/export"}, "artifact_path"),  # demo mode
        ({"build_nunber": 3}, "build_nunber"),
    ],
)
def test_api_03_invalid_registration_names_the_field_and_saves_nothing(api, change, field):
    error = api.error("POST", "/builds", 422, {**BUILD_1047, **change})
    assert error["code"] == "invalid-fields"
    assert list(error["fields"]) == [field]
    assert api.get("/builds")["builds"] == []


def test_every_missing_field_is_named(api):
    fields = api.error("POST", "/builds", 422, {})["fields"]
    assert set(fields) == {"project", "build_number", "branch", "platform", "configuration"}


def test_optional_fields_accept_null(api):
    build = api.register(commit_hash=None, release_notes=None, artifact_path=None)
    assert build["commit_hash"] is build["release_notes"] is None


def test_list_filters_and_order(api, build):
    windows = api.register(platform="Windows", branch="release/1.0")
    newer = api.register(build_number=1048)
    api.attempt(newer["id"], "TC-001", "Fail", "Crashed")

    def ids(query=""):
        return [b["id"] for b in api.get(f"/builds{query}")["builds"]]

    assert ids() == [newer["id"], windows["id"], build["id"]]
    assert ids("?q=1048") == [newer["id"]]
    assert ids("?q=RELEASE") == [windows["id"]]
    assert ids("?platform=Linux") == [newer["id"], build["id"]]
    assert ids("?readiness=Blocked") == [newer["id"]]
    assert ids("?platform=Windows&readiness=Blocked") == []
    assert ids("?platform=&q=") == ids()
    assert api.get("/builds?q=1048")["builds"][0]["counts"]["failed"] == 1


def test_unknown_filter_values_are_refused(api):
    fields = api.error("GET", "/builds?platform=Mac&readiness=Fine", 422)["fields"]
    assert set(fields) == {"platform", "readiness"}


def test_unknown_build_is_404(api):
    assert api.error("GET", "/builds/999", 404)["code"] == "build-not-found"
    assert api.error("GET", "/builds/999/artifact", 404)["code"] == "build-not-found"
    assert api.error("GET", f"/builds/{10**30}", 404)["code"] == "not-found"


def test_artifact_check_follows_the_export(local_api, tmp_path):
    export = tmp_path / "export"
    export.mkdir()
    (export / "game.bin").write_bytes(b"one")
    build = local_api.register(artifact_path=str(export))
    assert build["artifact"]["files"] == 1
    path = f"/builds/{build['id']}/artifact"
    match = local_api.get(path)
    assert match["status"] == "match"
    assert match["actual_fingerprint"] == build["artifact"]["fingerprint"]

    local_api.pass_all(build["id"])
    (export / "game.bin").write_bytes(b"two")
    assert local_api.get(path)["status"] == "changed"
    body = {"revision": local_api.revision(build["id"])}
    error = local_api.error("POST", f"/builds/{build['id']}/approvals", 409, body)
    assert error["code"] == "artifact-changed"

    (export / "game.bin").unlink()
    assert local_api.get(path)["status"] == "missing"


def test_artifact_check_without_an_export(api, build):
    assert api.get(f"/builds/{build['id']}/artifact")["status"] == "none"


def test_an_unreadable_export_registers_nothing(local_api, tmp_path):
    body = {**BUILD_1047, "artifact_path": str(tmp_path / "nowhere")}
    assert "artifact_path" in local_api.error("POST", "/builds", 422, body)["fields"]
    assert local_api.get("/builds")["builds"] == []
