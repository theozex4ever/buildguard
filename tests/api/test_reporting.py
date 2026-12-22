"""Comparisons and the activity log."""

import pytest


def test_comparison_groups_checks_and_defects(api, build):
    api.attempt(build["id"], "TC-005", "Fail", "Attack ignored")
    api.report(build["id"])
    later = api.register(build_number=1048)
    api.attempt(later["id"], "TC-005")
    api.attempt(later["id"], "TC-001", "Fail", "Crashed")

    found = api.get(f"/comparisons?base={build['id']}&target={later['id']}")
    assert (found["base"]["build_number"], found["target"]["build_number"]) == (1047, 1048)
    groups = {g["id"]: [c["case_code"] for c in g["checks"]] for g in found["groups"]}
    assert (groups["fixed"], groups["new-failure"]) == (["TC-005"], ["TC-001"])
    assert sum(len(codes) for codes in groups.values()) == 10
    change = found["defects"][0]
    assert (change["key"], change["changed"]) == ("SWD-0001", False)
    assert (change["before"]["carried"], change["after"]["carried"]) == (False, True)


def test_refused_comparisons(api, build):
    windows = api.register(platform="Windows")
    for target in (windows["id"], build["id"]):
        path = f"/comparisons?base={build['id']}&target={target}"
        assert api.error("GET", path, 409)["code"] == "not-comparable"
    path = f"/comparisons?base={build['id']}&target=99"
    assert api.error("GET", path, 404)["code"] == "build-not-found"
    assert set(api.error("GET", "/comparisons?base=one", 422)["fields"]) == {"base", "target"}


def test_activity_filters_and_pages(api, build):
    api.attempt(build["id"], "TC-001")
    api.report(build["id"])
    other = api.register(platform="Windows")

    everything = api.get("/activity")
    assert (everything["total"], everything["limit"], everything["offset"]) == (4, 40, 0)
    assert [e["type"] for e in everything["events"]] == ["build", "defect", "result", "build"]
    assert everything["events"][1]["defect_key"] == "SWD-0001"

    page = api.get("/activity?limit=2&offset=1")
    assert page["events"] == everything["events"][1:3]
    assert page["total"] == 4
    assert api.get(f"/activity?build={other['id']}")["total"] == 1
    assert api.get(f"/activity?build={build['id']}&type=result")["total"] == 1


def test_activity_limit_is_capped(api):
    assert api.get("/activity?limit=5000")["limit"] == 200


@pytest.mark.parametrize(
    "query", ["limit=0", "limit=-1", "limit=ten", f"offset={10**30}", "build=0", "type=other"]
)
def test_invalid_activity_queries(api, query):
    assert list(api.error("GET", f"/activity?{query}", 422)["fields"]) == [query.split("=")[0]]
