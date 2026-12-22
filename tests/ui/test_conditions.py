"""The same pages under other conditions: a phone, no JavaScript, a clean console."""

import pytest

from app import demo, services
from tests.services import helpers as records
from tests.ui.conftest import browser_name, start_browser
from tests.ui.evidence import unexpected_errors
from tests.ui.pages.base import BasePage
from tests.ui.pages.build import BuildPage
from tests.ui.pages.register import RegisterPage


@pytest.fixture
def every_page() -> list[str]:
    """Addresses of every page, filled with long names and crowded tables."""
    demo.load_scenario("crowded")
    snap = services.workspace()
    crowded = snap.newest_builds[0]
    builds = {(b.number, b.target): b.id for b in snap.builds.values()}
    blocked = builds[1047, "Linux Debug"]
    fixed = builds[1048, "Linux Debug"]
    attack = next(d.key for d in snap.defects.values() if d.origin_build_id == blocked)
    longest = max(snap.defects.values(), key=lambda d: len(d.title.split()[0])).key
    return [
        "/",
        "/builds",
        "/builds/new",
        f"/builds/{crowded.id}",
        f"/builds/{blocked}?check=TC-005",
        f"/builds/{blocked}/report",
        "/defects",
        f"/defects/new?build={blocked}&check=TC-005",
        f"/defects/{attack}",
        f"/defects/{longest}",
        f"/defects/{attack}/edit",
        f"/compare?base={blocked}&target={fixed}&show=all",
        "/activity",
        "/settings",
        "/demo",
        "/api/docs",
    ]


def test_no_page_scrolls_sideways_on_a_phone(phone, server, every_page):
    page = BasePage(phone, server)
    overflow = {}
    for path in every_page:
        page.open(path)
        if pixels := page.sideways_overflow():
            overflow[path] = pixels

    assert phone.execute_script("return window.innerWidth") == 390
    assert overflow == {}


def test_pages_open_without_browser_errors(request, driver, server, every_page):
    if browser_name(request.config) != "chrome":
        pytest.skip("Only Chrome exposes its console to WebDriver")
    page = BasePage(driver, server)
    for path in every_page:
        page.open(path)

    assert unexpected_errors(driver) == []


@pytest.fixture
def plain_driver(request):
    """A separate browser with JavaScript turned off."""
    if browser_name(request.config) != "chrome":
        pytest.skip("Firefox can't be driven with JavaScript turned off")
    setting = {"profile.managed_default_content_settings.javascript": 2}
    driver = start_browser(request.config, **setting)
    yield driver
    driver.quit()


def test_works_without_javascript(plain_driver, server):
    register_page = RegisterPage(plain_driver, server)
    build_page = BuildPage(plain_driver, server)
    register_page.register(build_number="1047", branch="develop")
    assert not build_page.all("html.js"), "JavaScript was running"
    build_id = build_page.id()

    build_page.pass_check("TC-001")
    build_page.record("TC-005", "Fail", "Attack ignored after pause.")
    assert build_page.readiness() == "Blocked"
    assert ("fail", "TC-005") in build_page.reasons()

    records.pass_all(build_id)
    build_page.open(build_id)
    build_page.sign_off()
    assert build_page.is_signed_off()
