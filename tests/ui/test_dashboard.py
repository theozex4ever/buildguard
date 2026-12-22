"""The builds list, its filters and the command palette (DASH-01 to DASH-04, API-08)."""

from threading import Event

import pytest
from selenium.webdriver.common.keys import Keys

from app import demo, services
from tests.services import helpers as records

ALL_BUILDS = [
    ("1048", "Linux Debug"),
    ("1047", "Windows Debug"),
    ("1047", "Linux Debug"),
    ("1046", "Windows Debug"),
    ("1046", "Linux Release"),
    ("1046", "Windows Release"),
    ("1046", "Linux Debug"),
    ("1045", "Windows Release"),
    ("1044", "Linux Debug"),
    ("1043", "Linux Debug"),
    ("1042", "Linux Debug"),
]


@pytest.fixture
def studio(dashboard):
    """The builds list with eleven builds in different states."""
    demo.load_scenario("studio")
    return dashboard.open()


@pytest.mark.smoke
def test_dash_01_search_finds_a_number_or_a_branch(studio):
    studio.search("1045")
    assert studio.builds() == [("1045", "Windows Release")]
    assert studio.count().startswith("1 of 11 builds")

    studio.search("autosave")
    assert [row["branch"] for row in studio.rows()] == [
        "fix/autosave-atomic-write",
        "feature/autosave",
    ]


def test_a_slow_answer_does_not_erase_what_was_typed_since(studio, monkeypatch):
    asked, answer = Event(), Event()
    list_builds = services.list_builds

    def slow_for_auto(q="", **filters):
        if q == "auto":
            asked.set()
            answer.wait(timeout=10)
        return list_builds(q=q, **filters)

    monkeypatch.setattr(services, "list_builds", slow_for_auto)
    field = studio.css("#filter-q")
    field.send_keys("auto")
    assert asked.wait(timeout=10)

    field.send_keys("save-atomic")
    answer.set()

    studio.wait(lambda: "q=autosave-atomic" in studio.path(), "the full word was never searched")
    studio.wait(lambda: len(studio.rows()) == 1, "the list never showed the only match")
    assert studio.filter_value("q") == "autosave-atomic"


def test_dash_02_filters_combine(studio):
    studio.filter("platform", "Linux")
    studio.filter("readiness", "Blocked")

    assert studio.builds() == [("1047", "Linux Debug"), ("1043", "Linux Debug")]

    studio.search("develop")
    assert studio.builds() == [("1047", "Linux Debug")]


def test_dash_03_newest_registration_comes_first(studio):
    assert studio.builds() == ALL_BUILDS

    # Registration time decides, not the build number.
    records.register(900)
    studio.reload()
    assert studio.builds() == [("900", "Linux Debug"), *ALL_BUILDS]


def test_dash_04_no_match_explains_itself_and_resets(studio):
    studio.search("no-such-branch")
    assert studio.rows() == []
    assert "No builds match" in studio.text("empty")
    assert studio.count().startswith("0 of 11 builds")

    studio.clear_filters()
    assert studio.builds() == ALL_BUILDS
    assert studio.filter_value("q") == ""


def test_an_empty_workspace_offers_registration(dashboard):
    dashboard.open()
    assert "No builds yet" in dashboard.text("empty")
    dashboard.follow('[data-testid="empty"] a', '[data-testid="register-form"]')


def test_filters_live_in_the_address_and_come_back_with_back(studio, build_page):
    studio.search("develop")
    studio.filter("platform", "Windows")
    filtered = [("1047", "Windows Debug"), ("1046", "Windows Debug")]
    assert studio.builds() == filtered

    studio.follow('[data-testid="builds-table"] tbody a', '[data-testid="build-number"]')
    assert build_page.number() == "1047"
    studio.back()

    studio.wait(lambda: studio.builds() == filtered, "Back never restored the filtered list")
    assert studio.filter_value("q") == "develop"
    assert studio.filter_value("platform") == "Windows"

    studio.reload()
    assert studio.builds() == filtered


@pytest.mark.smoke
def test_api_08_build_created_by_the_api_appears_in_the_dashboard(
    server, browser, dashboard, build_page
):
    created = browser.post(
        f"{server}/api/builds",
        json={
            "project": "Swordster",
            "build_number": 1047,
            "branch": "develop",
            "commit_hash": "a1b2c3d",
            "platform": "Linux",
            "configuration": "Debug",
        },
    )
    assert created.status_code == 201
    build_id = created.json()["id"]

    dashboard.open()

    assert dashboard.row(build_id) == {
        "number": "1047",
        "target": "Linux Debug",
        "branch": "develop",
        "readiness": "Pending",
        "signoff": "Not signed off",
    }
    dashboard.open_build(build_id)
    assert build_page.id() == build_id


def test_palette_jumps_to_a_build(studio, palette, build_page):
    palette.summon()
    palette.search("1047 windows")
    palette.wait(lambda: palette.selected().startswith("Build 1047"), "1047 was never offered")
    assert len(palette.options()) == 1

    palette.press(Keys.ENTER)

    palette.wait(lambda: palette.has("build-number"), "the build never opened")
    assert build_page.number() == "1047"
    assert "Windows Debug" in build_page.css(".build-meta").text
    assert not palette.is_open()


def test_palette_closes_with_escape_and_returns_focus(studio, palette):
    studio.css("#filter-q").click()
    palette.summon()

    palette.press(Keys.ESCAPE)

    palette.wait(lambda: not palette.is_open(), "the palette never closed")
    palette.wait_for_focus("filter-q")
