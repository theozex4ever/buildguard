"""Evidence uploads and metadata."""

import hashlib
import io

import pytest

from app.services.evidence import MAX_BYTES, MAX_FILES
from tests.api.conftest import PNG, writes


@pytest.fixture
def defect(api, build):
    return api.report(build["id"])


def test_evidence_on_a_defect(api, defect):
    data = {"file": (io.BytesIO(PNG), "../shots/after pause.PNG")}
    response = api.request("POST", "/defects/SWD-0001/evidence", 201, data=data)
    saved = response.get_json()
    assert response.headers["Location"] == f"/api/evidence/{saved['id']}"
    assert (saved["filename"], saved["media_type"]) == ("after pause.png", "image/png")
    assert (saved["size"], saved["sha256"]) == (len(PNG), hashlib.sha256(PNG).hexdigest())
    assert api.get(f"/evidence/{saved['id']}") == saved
    assert api.get("/defects/SWD-0001")["evidence"] == [saved]


def test_evidence_on_an_attempt_leaves_the_revision_alone(api, build):
    api.attempt(build["id"], "TC-005", "Fail", "Attack ignored")
    path = f"/builds/{build['id']}/items/TC-005/attempts/1/evidence"
    saved = api.upload(path, "game.log", b"input dropped\n")
    read = api.get(f"/builds/{build['id']}")
    item = next(i for i in read["items"] if i["case_code"] == "TC-005")
    assert item["attempts"][0]["evidence"] == [saved]
    assert read["revision"] == 1


def test_evidence_needs_an_existing_owner(api, build):
    path = f"/builds/{build['id']}/items/TC-005/attempts/1/evidence"
    assert api.upload(path, "a.txt", b"x", 404)["error"]["code"] == "attempt-not-found"
    assert (
        api.upload("/defects/SWD-9999/evidence", "a.txt", b"x", 404)["error"]["code"]
        == "defect-not-found"
    )
    assert api.error("GET", "/evidence/99", 404)["code"] == "evidence-not-found"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("clip.mp4", b"video"),
        ("empty.txt", b""),
        ("fake.png", b"not a picture"),
        ("photo.jpg", PNG),
        ("binary.log", b"\xff\xfe\x00"),
    ],
)
def test_unsupported_files_are_refused(api, defect, name, content):
    before = writes(api)
    error = api.upload("/defects/SWD-0001/evidence", name, content, 422)["error"]
    assert list(error["fields"]) == ["file"]
    assert writes(api) == before


@pytest.mark.parametrize("size", [MAX_BYTES + 1, 7 * 1024 * 1024])
def test_oversized_files_are_413(api, defect, size):
    """One is over the file limit, the other over the limit for a whole request."""
    error = api.upload("/defects/SWD-0001/evidence", "big.txt", b"x" * size, 413)["error"]
    assert error["code"] == "too-large"
    assert api.get("/defects/SWD-0001")["evidence"] == []


def test_a_file_of_exactly_the_limit_is_accepted(api, defect):
    saved = api.upload("/defects/SWD-0001/evidence", "big.txt", b"x" * MAX_BYTES)
    assert saved["size"] == MAX_BYTES


def test_file_count_limit(api, defect):
    for number in range(MAX_FILES):
        api.upload("/defects/SWD-0001/evidence", f"{number}.txt", b"x")
    error = api.upload("/defects/SWD-0001/evidence", "extra.txt", b"x", 409)["error"]
    assert error["code"] == "evidence-limit"


@pytest.mark.parametrize("fields", [[], ["other"], ["file", "file"], ["file", "other"]])
def test_exactly_one_file_field(api, defect, fields):
    data = {"note": "x"}
    for name in fields:
        data.setdefault(name, []).append((io.BytesIO(b"x"), "a.txt"))
    response = api.request(
        "POST",
        "/defects/SWD-0001/evidence",
        422,
        data=data,
        content_type="multipart/form-data",
    )
    assert "file" in response.get_json()["error"]["fields"]


def test_json_is_the_wrong_type_for_an_upload(api, defect):
    error = api.error("POST", "/defects/SWD-0001/evidence", 415, {"file": "a.txt"})
    assert "multipart/form-data" in error["message"]
