from __future__ import annotations

from tests.ui.pages.base import BasePage, squeeze


class ComparePage(BasePage):
    def open(self, base: int, target: int):
        return super().open(f"/compare?base={base}&target={target}")

    def group(self, name: str) -> list[str]:
        """Rows of one group, such as ``fixed``. Empty when the group isn't shown."""
        return [squeeze(row.text) for row in self.all(f'[data-testid="group-{name}"] li')]

    def defect_change(self, key: str) -> list[str]:
        """How a defect stands on the earlier and the later build."""
        return [squeeze(side.text) for side in self.all(f"#cmp-{key} .side")]
