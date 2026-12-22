from __future__ import annotations

from tests.ui.pages.base import BasePage, squeeze

COLUMNS = {
    "number": ".cell-build",
    "target": ".cell-target",
    "branch": ".cell-branch",
    "readiness": ".cell-ready",
    "signoff": ".cell-sign",
}


class DashboardPage(BasePage):
    """The builds list with its filters."""

    def open(self, query: str = ""):
        return super().open(f"/builds{query}")

    def rows(self) -> list[dict[str, str]]:
        return [self._read(row) for row in self.all('[data-testid^="build-row-"]')]

    def row(self, build_id: int) -> dict[str, str]:
        return self._read(self.find(f"build-row-{build_id}"))

    @staticmethod
    def _read(row) -> dict[str, str]:
        return {
            name: squeeze(row.find_element("css selector", cell).text)
            for name, cell in COLUMNS.items()
        }

    def builds(self) -> list[tuple[str, str]]:
        return [(row["number"], row["target"]) for row in self.rows()]

    def count(self) -> str:
        return self.text("filter-count")

    def filter_value(self, name: str) -> str:
        return self.css(f"#filter-{name}").get_property("value")

    def search(self, words: str) -> None:
        self._filter(lambda: self.type_into("#filter-q", words), f"q={words}")

    def filter(self, name: str, value: str) -> None:
        self._filter(lambda: self.select(f"#filter-{name}", value), f"{name}={value}")

    def _filter(self, action, query: str) -> None:
        action()
        self.wait(
            lambda: query in self.driver.current_url and self.is_idle(),
            f"the list was never filtered by {query}",
        )

    def clear_filters(self) -> None:
        self.click("#clear-filters")
        self.wait(
            lambda: not self.all("#clear-filters") and self.is_idle(), "filters were never cleared"
        )

    def open_build(self, build_id: int) -> None:
        self.follow(f"#build-{build_id} a", '[data-testid="build-number"]')
