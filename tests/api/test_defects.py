"""Defect reports, observations, moves and their effect on builds."""

import pytest

from tests.api.conftest import REPORT, writes


@pytest.fixture
def defect(api, build):
    return api.report(build["id"])


@pytest.fixture
def later(api, defect):
    return api.register(build_number=1048)


def test_report_from_a_failed_check(api, build):
    api.attempt(build["id"], "TC-005", "Fail", "Attack ignored")
    body = {**REPORT, "build_id": build["id"], "case_code": "TC-005"}
    response = api.request("POST", "/defects", 201, json=body)
    created = response.get_json()
    assert created["key"] == "SWD-0001"
    assert response.headers["Location"] == "/api/defects/SWD-0001"
    assert (created["origin_build_id"], created["origin_attempt"]) == (build["id"], 1)
    assert created["observations"][0]["notes"] == REPORT["actual"]
    assert api.get("/defects/SWD-0001") == created


def test_critical_report_blocks_its_build_whatever_the_priority(api, build):
    api.pass_all(build["id"])
    api.approve(build["id"])
    api.report(build["id"], priority="Low")
    read = api.get(f"/builds/{build['id']}")
    assert (read["readiness"], read["current_approval"]) == ("Blocked", None)
    assert read["defects"][0]["key"] == "SWD-0001"
    assert read["defects"][0]["standing"]["unresolved"] is True


def test_invalid_reports_save_nothing(api, build):
    before = writes(api)
    fields = api.error("POST", "/defects", 422, {})["fields"]
    assert set(fields) == {*REPORT, "build_id"}
    body = {**REPORT, "build_id": 99}
    assert list(api.error("POST", "/defects", 422, body)["fields"]) == ["build_id"]
    body = {**REPORT, "build_id": build["id"], "case_code": "TC-999"}
    assert api.error("POST", "/defects", 404, body)["code"] == "item-not-found"
    assert (writes(api), api.get("/defects")["defects"]) == (before, [])
    assert api.report(build["id"])["key"] == "SWD-0001"  # no key was used up


def test_list_filters(api, build, defect, later):
    minor = api.report(later["id"], title="Typo in credits", severity="Minor", priority="High")

    def keys(query=""):
        return [d["key"] for d in api.get(f"/defects{query}")["defects"]]

    assert keys() == [minor["key"], defect["key"]]
    assert keys("?q=credits") == [minor["key"]]
    assert keys("?q=swd-0001") == [defect["key"]]
    assert keys("?severity=Critical") == [defect["key"]]
    assert keys("?priority=High") == [minor["key"]]
    assert keys(f"?build={later['id']}") == [minor["key"]]
    assert keys("?status=Closed") == []
    assert keys("?status=unresolved&severity=Minor") == [minor["key"]]
    fields = api.error("GET", "/defects?status=Done&severity=1&priority=x&build=one", 422)["fields"]
    assert set(fields) == {"status", "severity", "priority", "build"}


def test_edit_keeps_omitted_fields(api, build, defect):
    revision = api.revision(build["id"])
    edited = api.patch("/defects/SWD-0001", {"revision": 0, "title": "Second attack is lost"})
    assert (edited["title"], edited["revision"]) == ("Second attack is lost", 1)
    for name in REPORT.keys() - {"title"}:
        assert edited[name] == REPORT[name]
    assert api.revision(build["id"]) == revision  # editorial changes don't touch the build


def test_severity_edit_changes_readiness(api, build, defect):
    api.pass_all(build["id"])
    api.patch("/defects/SWD-0001", {"revision": 0, "severity": "Minor"})
    assert api.get(f"/builds/{build['id']}")["readiness"] == "Ready with warnings"


def test_refused_edits(api, defect):
    path = "/defects/SWD-0001"
    assert "title" in api.error("PATCH", path, 422, {"revision": 0, "title": " "})["fields"]
    assert "title" in api.error("PATCH", path, 422, {"revision": 0, "title": None})["fields"]
    assert "status" in api.error("PATCH", path, 422, {"revision": 0, "status": "Closed"})["fields"]
    assert "revision" in api.error("PATCH", path, 422, {"title": "x"})["fields"]
    api.patch(path, {"revision": 0, "title": "New"})
    error = api.error("PATCH", path, 409, {"revision": 0, "title": "Old"})
    assert (error["code"], error["revision"]) == ("stale-revision", 1)
    assert api.get(path)["title"] == "New"


def test_claimed_fix_then_verification_on_the_later_build_only(api, build, defect, later):
    assert api.get(f"/builds/{later['id']}")["defects"][0]["standing"]["carried"] is True
    claimed = api.post(
        "/defects/SWD-0001/status",
        {"revision": 0, "status": "Ready for Verification", "claimed_build_id": later["id"]},
        200,
    )
    assert claimed["claimed_build_id"] == later["id"]
    assert api.get(f"/builds/{later['id']}")["readiness"] == "Blocked"

    body = {"revision": 1, "build_id": later["id"], "outcome": "verified", "notes": "Ten attacks"}
    verified = api.post("/defects/SWD-0001/observations", body)
    assert verified["status"] == "Verified"
    assert {b["build_number"]: b["standing"]["unresolved"] for b in verified["builds"]} == {
        1047: True,
        1048: False,
    }
    closed = api.post("/defects/SWD-0001/status", {"revision": 2, "status": "Closed"}, 200)
    assert closed["allowed_statuses"] == []
    assert api.get(f"/builds/{build['id']}")["readiness"] == "Blocked"


def test_refused_observations(api, build, defect, later):
    path = "/defects/SWD-0001/observations"
    good = {"revision": 0, "build_id": later["id"], "outcome": "reproduced", "notes": "Again"}
    for change, field in (
        ({"outcome": "reported"}, "outcome"),
        ({"notes": ""}, "notes"),
        ({"build_id": 99}, "build_id"),
        ({"outcome": "verified", "build_id": build["id"]}, "build_id"),
    ):
        assert list(api.error("POST", path, 422, {**good, **change})["fields"]) == [field]
    assert api.get("/defects/SWD-0001")["revision"] == 0
    assert api.post(path, good)["status"] == "Reopened"
    assert api.error("POST", path, 409, good)["revision"] == 1


def test_status_moves(api, defect):
    path = "/defects/SWD-0001/status"
    assert defect["allowed_statuses"] == ["In Progress", "Ready for Verification"]
    refused = api.error("POST", path, 409, {"revision": 0, "status": "Verified"})
    assert refused["code"] == "status-not-allowed"
    assert "status" in api.error("POST", path, 422, {"revision": 0, "status": "Done"})["fields"]
    body = {"revision": 0, "status": "Ready for Verification", "claimed_build_id": 99}
    assert "claimed_build_id" in api.error("POST", path, 422, body)["fields"]
    assert api.post(path, {"revision": 0, "status": "In Progress"}, 200)["revision"] == 1
    assert api.error("POST", path, 409, {"revision": 0, "status": "In Progress"})["revision"] == 1


def test_link_another_sighting(api, defect, later):
    path = "/defects/SWD-0001/links"
    linked = api.post(path, {"build_id": later["id"], "case_code": "TC-005"})
    sighting = linked["observations"][-1]
    assert (sighting["build_number"], sighting["outcome"]) == (1048, "reproduced")
    before = writes(api)
    assert "build_id" in api.error("POST", path, 422, {"build_id": 99})["fields"]
    missing = {"build_id": later["id"], "case_code": "TC-999"}
    assert api.error("POST", path, 404, missing)["code"] == "item-not-found"
    assert writes(api) == before


def test_duplicate_disposition_and_reopen(api, build, defect):
    copy = api.report(build["id"])["key"]
    path = f"/defects/{copy}"
    body = {"revision": 0, "disposition": "Duplicate", "reason": "Same input"}
    assert "duplicate_of" in api.error("POST", f"{path}/disposition", 422, body)["fields"]
    closed = api.post(f"{path}/disposition", {**body, "duplicate_of": "SWD-0001"}, 200)
    assert (closed["status"], closed["duplicate_of"]) == ("Closed", "SWD-0001")
    assert api.get("/defects/SWD-0001")["duplicates"] == [copy]

    again = {"revision": 1, "disposition": "As Designed", "reason": "No"}
    for action, sent in (
        ("disposition", again),
        ("links", {"build_id": build["id"]}),
        (
            "observations",
            {"revision": 1, "build_id": build["id"], "outcome": "reproduced", "notes": "Seen"},
        ),
    ):
        error = api.error("POST", f"{path}/{action}", 409, sent)
        assert error["code"] == "defect-dispositioned"

    assert "reason" in api.error("POST", f"{path}/reopen", 422, {"revision": 1})["fields"]
    reopened = api.post(f"{path}/reopen", {"revision": 1, "reason": "Different cause"}, 200)
    assert (reopened["status"], reopened["disposition"]) == ("Reopened", None)
    refused = api.error("POST", f"{path}/reopen", 409, {"revision": 2, "reason": "Again"})
    assert refused["code"] == "status-not-allowed"


def test_critical_cannot_reproduce_still_blocks(api, build, defect):
    body = {"revision": 0, "disposition": "Cannot Reproduce", "reason": "Ten tries"}
    api.post("/defects/SWD-0001/disposition", body, 200)
    assert api.get(f"/builds/{build['id']}")["readiness"] == "Blocked"


@pytest.mark.parametrize(
    ("method", "action", "body"),
    [
        ("GET", "", None),
        ("PATCH", "", {"revision": 0}),
        (
            "POST",
            "/observations",
            {"revision": 0, "build_id": 1, "outcome": "verified", "notes": "x"},
        ),
        ("POST", "/links", {"build_id": 1}),
        ("POST", "/status", {"revision": 0, "status": "Closed"}),
        ("POST", "/disposition", {"revision": 0, "disposition": "As Designed", "reason": "x"}),
        ("POST", "/reopen", {"revision": 0, "reason": "x"}),
    ],
)
def test_unknown_defect_is_404(api, build, method, action, body):
    error = api.error(method, f"/defects/SWD-9999{action}", 404, body)
    assert error["code"] == "defect-not-found"
