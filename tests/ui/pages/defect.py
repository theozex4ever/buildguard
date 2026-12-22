from __future__ import annotations

from tests.ui.pages.base import BasePage, squeeze

REPORT = '[data-testid="defect-form"]'
OBSERVE = '[data-testid="observe-form"]'
CLOSE = '[data-testid="disposition-form"]'
CHOICES = ("severity", "priority")


class DefectPage(BasePage):
    """The report form and the page of one defect."""

    def open(self, key: str, query: str = ""):
        return super().open(f"/defects/{key}{query}")

    # ------------------------------------------------------------ reporting

    def open_report_form(self, query: str = ""):
        return super().open(f"/defects/new{query}")

    def fill(self, **fields: str) -> None:
        for name, value in fields.items():
            if name in CHOICES:
                self.choose(REPORT, name, value)
            else:
                self.type_into(f'{REPORT} [name="{name}"]', value)

    def value(self, name: str) -> str:
        return self.css(f'{REPORT} [name="{name}"]').get_property("value")

    def submit_report(self) -> None:
        self.write(lambda: self.click('[data-testid="defect-submit"]'))

    # ------------------------------------------------------------ one defect

    def key(self) -> str:
        return squeeze(self.css("h1 .id").text)

    def status(self) -> str:
        return self.text("defect-status")

    def claim_fix(self, build: str) -> None:
        self.select('.status-form [name="claimed_build_id"]', build)
        self.write(lambda: self.click("#move-ready-for-verification"))

    def observe(self, build: str, outcome: str, notes: str) -> None:
        """Record what was seen on a build. ``outcome`` is ``verified`` or ``reproduced``."""
        self.select(f'{OBSERVE} [name="build_id"]', build)
        self.choose(OBSERVE, "outcome", outcome)
        self.type_into(f'{OBSERVE} [name="notes"]', notes)
        self.write(lambda: self.click('[data-testid="observe-submit"]'))

    def close_without_fix(self, assessment: str, reason: str) -> None:
        self.click("#disposition > summary")
        self.select(f'{CLOSE} [name="disposition"]', assessment)
        self.type_into(f'{CLOSE} [name="reason"]', reason)
        self.write(lambda: self.click(f'{CLOSE} button[type="submit"]'))

    def observations(self) -> list[str]:
        """What was seen on each build, oldest first."""
        return [squeeze(o.text) for o in self.all('[data-testid="observations"] > li')]

    def effects(self) -> dict[str, str]:
        """Build number to the effect this defect has on it."""
        return {
            row.find_element("css selector", "a").text: row.find_element(
                "css selector", ".state"
            ).text
            for row in self.all('[data-testid="effects"] > li')
        }

    def origin_link(self) -> str:
        """Address of the check this defect was first reported from."""
        return self.css(".defect-side .facts a.id").get_attribute("href").removeprefix(self.server)

    def attach(self, path) -> None:
        self.write(lambda: self.css(".defect-main .upload input").send_keys(str(path)))

    def evidence(self) -> list[str]:
        return [squeeze(f.text) for f in self.all(".defect-main .log")]
