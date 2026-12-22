from __future__ import annotations

from selenium.webdriver.common.by import By

from tests.ui.pages.base import BasePage, squeeze


class BuildPage(BasePage):
    """One build: its summary, checklist and sign-off."""

    def open(self, build_id: int, query: str = ""):
        return super().open(f"/builds/{build_id}{query}")

    # ------------------------------------------------------------ summary

    def id(self) -> int:
        return int(self.css("#view").get_attribute("data-build"))

    def number(self) -> str:
        return self.text("build-number")

    def readiness(self) -> str:
        return self.text("readiness")

    def revision(self) -> int:
        return int(self.find("revision").get_property("textContent"))

    def reasons(self) -> list[tuple[str, str]]:
        """What stands in the way of sign-off, as (kind, check or defect) pairs."""
        return [
            (r.get_attribute("data-kind"), r.get_attribute("data-code"))
            for r in self.all('[data-testid="reason"]')
        ]

    def reason_text(self) -> str:
        return self.text("reasons")

    # ------------------------------------------------------------ checklist

    def codes(self) -> list[str]:
        return [c.get_attribute("data-code") for c in self.all('[data-testid^="item-"]')]

    def result(self, code: str) -> str:
        return self.text(f"result-{code}")

    def results(self) -> dict[str, str]:
        return {code: self.result(code) for code in self.codes()}

    def pass_check(self, code: str) -> None:
        """One click on a pending check."""
        self.write(lambda: self.click(f'[data-testid="pass-{code}"]'))

    def start(self, code: str, result: str) -> None:
        """Open the note form of a pending check with Fail or Blocked chosen."""
        self.click(f'[data-testid="{result.lower()}-{code}"]')

    def type_note(self, code: str, note: str) -> None:
        self.type_into(self._note(code), note)

    def add_to_note(self, code: str, text: str) -> None:
        self.css(self._note(code)).send_keys(text)

    def is_note_open(self, code: str) -> bool:
        return self.css(self._note(code)).is_displayed()

    def note(self, code: str) -> str:
        return self.css(self._note(code)).get_property("value")

    def save(self, code: str) -> None:
        self.write(lambda: self.click(f'[data-testid="save-{code}"]'))

    def record(self, code: str, result: str, note: str) -> None:
        self.start(code, result)
        self.type_note(code, note)
        self.save(code)

    def retest(self, code: str, result: str, note: str) -> None:
        self.click(f"#check-{code}-retest")
        self.choose(self._form(code), "result", result)
        self.type_note(code, note)
        self.save(code)

    def history(self, code: str) -> list[tuple[str, str]]:
        """Open the check and read its attempts, oldest first, as (result, note) pairs."""
        self._show_details(code)
        attempts = self.all(f'[data-testid="history-{code}"] > li')
        return [
            (self._within(a, "attempt-result"), self._within(a, "attempt-notes")) for a in attempts
        ]

    def attempt_text(self, code: str, sequence: int) -> str:
        self._show_details(code)
        return self.text(f"attempt-{code}-{sequence}")

    def correct(self, code: str, sequence: int, result: str, note: str, reason: str) -> None:
        form = f'[data-testid="correct-{code}-{sequence}"]'
        self._open_amend(code, sequence)
        self.choose(form, "result", result)
        self.type_into(f'{form} [name="notes"]', note)
        self.type_into(f'{form} [name="reason"]', reason)
        self.write(lambda: self.click(f'{form} button[type="submit"]'))

    def attach(self, code: str, sequence: int, path) -> None:
        self._open_amend(code, sequence)
        chooser = self.css(f'[data-testid="attempt-{code}-{sequence}"] input[type="file"]')
        self.write(lambda: chooser.send_keys(str(path)))

    def draft_label(self, code: str) -> str:
        return squeeze(self.css(f"#check-{code} [data-draft-state]").text)

    def report_failure(self, code: str) -> None:
        self.follow(f"#report-{code}", '[data-testid="defect-form"]')

    def _show_details(self, code: str) -> None:
        title = self.css(f"#check-{code}-title")
        if title.get_attribute("aria-expanded") == "false":
            title.click()
        self.wait(
            lambda: self.css(f"#check-{code}-detail").is_displayed(),
            f"the details of {code} never opened",
        )

    def _open_amend(self, code: str, sequence: int) -> None:
        self._show_details(code)
        self.click(f'[data-testid="attempt-{code}-{sequence}"] details.amend > summary')

    @staticmethod
    def _within(element, testid: str) -> str:
        return squeeze(element.find_element(By.CSS_SELECTOR, f'[data-testid="{testid}"]').text)

    @staticmethod
    def _form(code: str) -> str:
        return f'[data-testid="attempt-form-{code}"]'

    def _note(self, code: str) -> str:
        return f'{self._form(code)} [name="notes"]'

    # ------------------------------------------------------------ sign-off

    def can_sign_off(self) -> bool:
        return self.find("approve").is_enabled()

    def is_signed_off(self) -> bool:
        return self.has("approval")

    def acknowledge_warnings(self) -> None:
        self.click('[data-testid="acknowledge"]')

    def warnings(self) -> str:
        return self.text("warnings")

    def sign_off(self) -> None:
        self.write(lambda: self.click('[data-testid="approve"]'))

    def revoke(self, reason: str) -> None:
        self.click("#revoke > summary")
        self.type_into('#revoke [name="reason"]', reason)
        self.write(lambda: self.click('[data-testid="revoke"]'))

    def earlier_signoffs(self) -> str:
        self.click("#past-signoffs > summary")
        return squeeze(self.css("#past-signoffs ul").text)

    # ------------------------------------------------------------ live updates

    def banner(self) -> str:
        return squeeze(self.css("#banner").text)
