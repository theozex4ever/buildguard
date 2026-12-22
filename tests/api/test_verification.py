"""Attempts, corrections and QA sign-off."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
import requests

from tests.api.conftest import writes


def item(api, build_id, code):
    items = api.get(f"/builds/{build_id}")["items"]
    return next(i for i in items if i["case_code"] == code)


def test_attempt_returns_the_state_it_produced(api, build):
    path = f"/builds/{build['id']}/items/TC-005/attempts"
    failed = api.post(path, {"revision": 0, "result": "Fail", "notes": "Attack ignored"})
    assert failed["attempt"]["sequence"] == failed["revision"] == 1
    assert failed["readiness"] == "Blocked"
    assert failed["reasons"][0]["code"] == "TC-005"

    retest = api.post(path, {"revision": 1, "result": "Pass"})
    assert (retest["attempt"]["sequence"], retest["revision"]) == (2, 2)
    assert retest["readiness"] == "Testing"
    assert [a["result"] for a in item(api, build["id"], "TC-005")["attempts"]] == ["Fail", "Pass"]


def test_api_04_missing_case_is_404_and_saves_nothing(api, build):
    before = writes(api)
    body = {"revision": 0, "result": "Pass"}
    missing = api.error("POST", f"/builds/{build['id']}/items/TC-999/attempts", 404, body)
    assert missing["code"] == "item-not-found"
    assert (
        api.error("POST", "/builds/99/items/TC-001/attempts", 404, body)["code"]
        == "build-not-found"
    )
    assert (api.revision(build["id"]), writes(api)) == (0, before)


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"revision": 0, "result": "Fail"}, "notes"),
        ({"revision": 0, "result": "Blocked", "notes": "  "}, "notes"),
        ({"revision": 0, "result": "Pending"}, "result"),
        ({"revision": 0}, "result"),
        ({"revision": -1, "result": "Pass"}, "revision"),
        ({"result": "Pass"}, "revision"),
        ({"revision": 0, "result": "Pass", "notes": "x" * 5001}, "notes"),
    ],
)
def test_invalid_attempts_leave_the_revision_alone(api, build, body, field):
    path = f"/builds/{build['id']}/items/TC-005/attempts"
    assert list(api.error("POST", path, 422, body)["fields"]) == [field]
    assert api.revision(build["id"]) == 0


def test_stale_attempt_reports_the_current_revision(api, build):
    api.attempt(build["id"], "TC-001")
    path = f"/builds/{build['id']}/items/TC-002/attempts"
    error = api.error("POST", path, 409, {"revision": 0, "result": "Pass"})
    assert (error["code"], error["revision"]) == ("stale-revision", 1)
    assert item(api, build["id"], "TC-002")["attempts"] == []


def test_correction_keeps_the_original_and_adds_no_attempt(api, build):
    api.attempt(build["id"], "TC-005", "Fail", "Attack ignored")
    path = f"/builds/{build['id']}/items/TC-005/attempts/1/corrections"
    body = {"revision": 1, "result": "Pass", "notes": "", "reason": "Clicked the wrong button"}
    state = api.post(path, body)
    assert (state["revision"], state["readiness"]) == (2, "Testing")
    attempt = state["attempt"]
    assert (attempt["result"], attempt["recorded_result"]) == ("Pass", "Fail")
    assert attempt["recorded_notes"] == "Attack ignored"
    assert [c["reason"] for c in attempt["corrections"]] == ["Clicked the wrong button"]
    assert item(api, build["id"], "TC-005")["attempts"] == [attempt]


def test_refused_corrections(api, build):
    api.attempt(build["id"], "TC-005")
    base = f"/builds/{build['id']}/items/TC-005/attempts"
    body = {"revision": 1, "result": "Fail", "notes": "Missed it", "reason": "Misread"}
    assert api.error("POST", f"{base}/7/corrections", 404, body)["code"] == "attempt-not-found"
    no_reason = {**body, "reason": ""}
    assert "reason" in api.error("POST", f"{base}/1/corrections", 422, no_reason)["fields"]
    unchanged = {**body, "result": "Pass", "notes": ""}
    assert "result" in api.error("POST", f"{base}/1/corrections", 422, unchanged)["fields"]
    stale = {**body, "revision": 0}
    assert api.error("POST", f"{base}/1/corrections", 409, stale)["revision"] == 1


def test_api_05_blocked_build_cannot_be_signed_off(api, build):
    api.pass_all(build["id"])
    revision = api.attempt(build["id"], "TC-005", "Fail", "Attack ignored")["revision"]
    path = f"/builds/{build['id']}/approvals"
    error = api.error("POST", path, 409, {"revision": revision, "acknowledge_warnings": True})
    assert error["code"] == "not-eligible"
    assert "TC-005" in error["message"]
    assert api.get(f"/builds/{build['id']}")["approvals"] == []


def test_api_06_simultaneous_attempts_save_exactly_one(server):
    base = f"{server}/api/builds"
    body = {
        "project": "Swordster",
        "build_number": 1047,
        "branch": "develop",
        "platform": "Linux",
        "configuration": "Debug",
    }
    build_id = requests.post(base, json=body, timeout=10).json()["id"]
    barrier = Barrier(2)

    def submit(result):
        with requests.Session() as client:
            barrier.wait(timeout=10)
            return client.post(
                f"{base}/{build_id}/items/TC-005/attempts",
                json={"revision": 0, "result": result, "notes": f"{result} from its own client"},
                timeout=20,
            )

    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(submit, ("Pass", "Fail")))

    won, lost = sorted(responses, key=lambda r: r.status_code)
    assert (won.status_code, lost.status_code) == (201, 409)
    assert (lost.json()["error"]["code"], lost.json()["error"]["revision"]) == (
        "stale-revision",
        1,
    )
    read = requests.get(f"{base}/{build_id}", timeout=10).json()
    attempts = next(i for i in read["items"] if i["case_code"] == "TC-005")["attempts"]
    assert read["revision"] == 1
    assert attempts == [won.json()["attempt"]]


def test_api_07_repeating_a_sign_off_returns_the_same_record(api, build):
    api.pass_all(build["id"])
    first = api.approve(build["id"])
    before = writes(api)
    assert api.approve(build["id"], expect=200) == first
    assert writes(api) == before
    read = api.get(f"/builds/{build['id']}")
    assert read["signed_off"] is True
    assert read["approvals"] == [first] == [read["current_approval"]]


def test_warnings_need_acknowledgement(api, build):
    api.pass_all(build["id"], skip=())
    api.attempt(build["id"], "TC-009", "Fail", "Volume reset")
    path = f"/builds/{build['id']}/approvals"
    revision = api.revision(build["id"])
    for body in ({"revision": revision}, {"revision": revision, "acknowledge_warnings": False}):
        assert api.error("POST", path, 409, body)["code"] == "acknowledgement-required"
    approval = api.approve(build["id"], acknowledge_warnings=True)
    assert approval["acknowledged_warnings"] == ["Optional check TC-009 is Fail"]


def test_stale_sign_off_is_refused(api, build):
    revision = api.pass_all(build["id"])["revision"]
    body = {"revision": revision - 1}
    error = api.error("POST", f"/builds/{build['id']}/approvals", 409, body)
    assert (error["code"], error["revision"]) == ("stale-revision", revision)


def test_a_new_attempt_ends_the_sign_off_but_keeps_its_record(api, build):
    api.pass_all(build["id"])
    api.approve(build["id"])
    api.attempt(build["id"], "TC-001")
    read = api.get(f"/builds/{build['id']}")
    assert read["current_approval"] is None
    assert [a["current"] for a in read["approvals"]] == [False]


def test_revocation_then_new_sign_off(api, build):
    revision = api.pass_all(build["id"])["revision"]
    api.approve(build["id"])
    path = f"/builds/{build['id']}/revocations"
    assert "reason" in api.error("POST", path, 422, {"revision": revision, "reason": ""})["fields"]
    state = api.post(path, {"revision": revision, "reason": "Wrong export"})
    assert state["revision"] == revision + 1
    assert state["readiness"] == "Ready"
    assert state["approval"]["revocation_reason"] == "Wrong export"
    assert state["approval"]["current"] is False

    again = {"revision": revision + 1, "reason": "Twice"}
    assert api.error("POST", path, 409, again)["code"] == "not-signed-off"
    assert api.revision(build["id"]) == revision + 1  # the refused write rolled back
    stale = {"revision": revision, "reason": "Late"}
    assert api.error("POST", path, 409, stale)["revision"] == revision + 1

    api.approve(build["id"])
    approvals = api.get(f"/builds/{build['id']}")["approvals"]
    assert [a["current"] for a in approvals] == [False, True]


def test_sign_off_on_an_unknown_build(api):
    for action in ("approvals", "revocations"):
        body = {"revision": 0} if action == "approvals" else {"revision": 0, "reason": "x"}
        error = api.error("POST", f"/builds/9/{action}", 404, body)
        assert error["code"] in ("build-not-found",)
