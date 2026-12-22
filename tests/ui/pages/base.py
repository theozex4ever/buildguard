from __future__ import annotations

from collections.abc import Callable

from selenium.common.exceptions import NoSuchElementException, StaleElementReferenceException
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait

TIMEOUT = 10
REFUSED = '[data-testid="error-alert"], .field-error'
BUSY = ".htmx-request, .htmx-swapping, .htmx-settling"
# early.js marks the page before it renders; app.js adds data-ready when it has started.
READY = "html[data-ready], html:not(.js)"


def squeeze(text: str) -> str:
    return " ".join(text.split())


class BasePage:
    """Locators and waits every screen shares.

    htmx replaces the page content in place, so elements are looked up on every use and
    waits look for a state, never for time to pass."""

    def __init__(self, driver, server: str):
        self.driver = driver
        self.server = server

    # ------------------------------------------------------------ finding

    def css(self, selector: str):
        return self.driver.find_element(By.CSS_SELECTOR, selector)

    def all(self, selector: str) -> list:
        return self.driver.find_elements(By.CSS_SELECTOR, selector)

    def find(self, testid: str):
        return self.css(f'[data-testid="{testid}"]')

    def has(self, testid: str) -> bool:
        return bool(self.all(f'[data-testid="{testid}"]'))

    def text(self, testid: str) -> str:
        """Text as a reader sees it. Some parts fade in, and hidden text reads as empty."""
        self.wait(lambda: self.find(testid).is_displayed(), f"{testid} never became visible")
        return squeeze(self.find(testid).text)

    # ------------------------------------------------------------ waiting

    def wait(self, condition: Callable, message: str):
        """Return the first truthy result. Elements may be replaced while we look."""
        ignored = (NoSuchElementException, StaleElementReferenceException)
        waiter = WebDriverWait(self.driver, TIMEOUT, 0.05, ignored_exceptions=ignored)
        return waiter.until(lambda _driver: condition(), message)

    def is_idle(self) -> bool:
        return bool(self.all(READY)) and not self.all(BUSY)

    def wait_for_focus(self, element_id: str) -> None:
        self.wait(lambda: self.focused_id() == element_id, f"focus never reached #{element_id}")

    # ------------------------------------------------------------ acting

    def open(self, path: str):
        self.driver.get(self.server + path)
        self.wait(self.is_idle, f"{path} never became ready")
        return self

    def reload(self) -> None:
        self.driver.refresh()
        self.wait(self.is_idle, "the page never became ready after a reload")

    def back(self) -> None:
        self.driver.back()

    def click(self, selector: str) -> None:
        def clicked():
            self.css(selector).click()
            return True

        self.wait(clicked, f"{selector} never became clickable")

    def follow(self, selector: str, arrived: str) -> None:
        """Click a link and wait for an element that only the next page has."""
        self.click(selector)
        self.wait(lambda: self.all(arrived) and self.is_idle(), f"{arrived} never appeared")

    def write(self, action: Callable[[], None]) -> None:
        """Do something that saves, then wait until the page shows newer records or a refusal."""
        version = self.records_version()
        refused_before = bool(self.all(REFUSED))
        action()

        def answered():
            refused = self.all(REFUSED) and not refused_before
            return (refused or self.records_version() != version) and self.is_idle()

        self.wait(answered, "the page never showed the outcome of the write")

    def press(self, *keys: str) -> None:
        ActionChains(self.driver).send_keys(*keys).perform()

    def press_with(self, modifier: str, key: str) -> None:
        ActionChains(self.driver).key_down(modifier).send_keys(key).key_up(modifier).perform()

    def type_into(self, selector: str, value: str) -> None:
        control = self.css(selector)
        control.clear()
        control.send_keys(value)

    def choose(self, form: str, name: str, value: str) -> None:
        """Pick one option of a segmented radio group."""
        self.click(f'{form} label:has(input[name="{name}"][value="{value}"])')

    def select(self, selector: str, label: str) -> None:
        Select(self.css(selector)).select_by_visible_text(label)

    # ------------------------------------------------------------ reading

    def path(self) -> str:
        return self.driver.current_url.removeprefix(self.server)

    def heading(self) -> str:
        return squeeze(self.css("h1").text)

    def notice(self) -> str:
        return self.text("notice")

    def records_version(self) -> str:
        """Which records the page was rendered from."""
        return self.css("#view").get_attribute("data-version")

    def focused_id(self) -> str:
        return self.driver.switch_to.active_element.get_attribute("id")

    def announcement(self) -> str:
        """What a screen reader was last told."""
        return squeeze(self.css("#live").get_property("textContent"))

    def error_code(self) -> str | None:
        return self.find("error-alert").get_attribute("data-error-code")

    def field_errors(self) -> dict[str, str]:
        found = self.all('.field-error[data-testid^="error-"]')
        return {
            e.get_attribute("data-testid").removeprefix("error-"): squeeze(e.text) for e in found
        }

    def sideways_overflow(self) -> int:
        """How many pixels the page can be scrolled sideways."""
        return self.driver.execute_script(
            "const page = document.documentElement; return page.scrollWidth - page.clientWidth"
        )
