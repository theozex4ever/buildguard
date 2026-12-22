from __future__ import annotations

from selenium.webdriver.common.keys import Keys

from tests.ui.pages.base import BasePage, squeeze


class Palette(BasePage):
    """The search box that Ctrl+K opens on any page."""

    def summon(self) -> None:
        self.press_with(Keys.CONTROL, "k")
        self.wait_for_focus("palette-input")

    def is_open(self) -> bool:
        return bool(self.all("#palette[open]"))

    def search(self, words: str) -> None:
        self.type_into("#palette-input", words)

    def options(self) -> list[str]:
        return [squeeze(o.text) for o in self.all("#palette-list [role=option]")]

    def selected(self) -> str:
        return squeeze(self.css('#palette-list [aria-selected="true"]').text)
