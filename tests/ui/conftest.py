"""Browser fixtures: one browser process per run, one empty profile per test.

Every test gets its own database and server (``app`` and ``server`` in tests/conftest.py) and
its own user context, which works like a new private window: no cookies, storage or cache from
any other test. Choose the browser with ``--browser chrome|firefox`` and watch it with
``--headed``.
"""

from __future__ import annotations

import logging

import pytest
from jinja2 import FileSystemBytecodeCache
from selenium import webdriver

from tests.ui import evidence
from tests.ui.pages.build import BuildPage
from tests.ui.pages.compare import ComparePage
from tests.ui.pages.dashboard import DashboardPage
from tests.ui.pages.defect import DefectPage
from tests.ui.pages.palette import Palette
from tests.ui.pages.register import RegisterPage

DESKTOP = {"width": 1440, "height": 900}
PHONE = {"width": 390, "height": 844}


def pytest_addoption(parser):
    group = parser.getgroup("browser")
    group.addoption("--browser", choices=("chrome", "firefox"), default="chrome")
    group.addoption("--headed", action="store_true", help="Show the browser window.")


def pytest_collection_modifyitems(items):
    """Everything here that isn't in the smoke set belongs to the regression set."""
    for item in items:
        if item.path.is_relative_to(evidence.HERE) and not item.get_closest_marker("smoke"):
            item.add_marker(pytest.mark.regression)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """Capture a failure here, while its browser and server are still running."""
    report = yield
    driver = getattr(item, "funcargs", {}).get("driver")
    if report.failed and driver is not None and call.when != "teardown":
        folder = evidence.save(item, report, driver, browser_name(item.config))
        report.sections.append(("Failure evidence", str(folder)))
    return report


def browser_name(config) -> str:
    # A bare `pytest` finds this file too late to parse its options, so the defaults apply.
    return config.getoption("--browser", default="chrome")


def start_browser(config, **preferences):
    """Selenium Manager uses the installed browser, or downloads one when there is none."""
    headed = config.getoption("--headed", default=False)
    if browser_name(config) == "firefox":
        options = webdriver.FirefoxOptions()
        options.enable_bidi = True
        if not headed:
            options.add_argument("-headless")
        return webdriver.Firefox(options=options)
    options = webdriver.ChromeOptions()
    options.enable_bidi = True
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    options.add_experimental_option("prefs", preferences)
    if not headed:
        options.add_argument("--headless=new")
    return webdriver.Chrome(options=options)


@pytest.fixture(scope="session")
def browser_process(request, record_testsuite_property):
    driver = start_browser(request.config)
    version = f"{driver.capabilities['browserName']} {driver.capabilities['browserVersion']}"
    record_testsuite_property("browser", version)
    logging.getLogger(__name__).info("Testing with %s", version)
    yield driver
    driver.quit()


@pytest.fixture
def driver(browser_process):
    """The browser with a new, empty user context, closed again after the test."""
    driver = browser_process
    home = driver.current_window_handle
    profile = driver.browser.create_user_context()
    tab = driver.browsing_context.create(type="tab", user_context=profile)
    driver.switch_to.window(tab)
    driver.browsing_context.set_viewport(context=tab, viewport=DESKTOP)
    evidence.console_lines(driver)  # drop what earlier tests logged
    yield driver
    driver.browser.remove_user_context(profile)
    driver.switch_to.window(home)


@pytest.fixture
def phone(driver):
    """The same browser at phone size."""
    driver.browsing_context.set_viewport(context=driver.current_window_handle, viewport=PHONE)
    return driver


@pytest.fixture(scope="session")
def compiled_templates(tmp_path_factory):
    """Every test makes a new app. Sharing compiled templates saves about a seventh of a run."""
    return FileSystemBytecodeCache(str(tmp_path_factory.mktemp("templates")))


@pytest.fixture(autouse=True)
def context(app, compiled_templates):
    """Lets tests arrange records through the services, in this test's own database."""
    app.jinja_env.bytecode_cache = compiled_templates
    with app.app_context():
        yield


@pytest.fixture
def dashboard(driver, server):
    return DashboardPage(driver, server)


@pytest.fixture
def register_page(driver, server):
    return RegisterPage(driver, server)


@pytest.fixture
def build_page(driver, server):
    return BuildPage(driver, server)


@pytest.fixture
def defect_page(driver, server):
    return DefectPage(driver, server)


@pytest.fixture
def compare_page(driver, server):
    return ComparePage(driver, server)


@pytest.fixture
def palette(driver, server):
    return Palette(driver, server)
