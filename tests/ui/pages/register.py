from __future__ import annotations

from tests.ui.pages.base import BasePage

FORM = '[data-testid="register-form"]'
CHOICES = ("platform", "configuration")


class RegisterPage(BasePage):
    def open(self):
        return super().open("/builds/new")

    def fill(self, **fields: str) -> None:
        for name, value in fields.items():
            if name in CHOICES:
                self.choose(FORM, name, value)
            else:
                self.type_into(f"#register-{name}", value)

    def value(self, name: str) -> str:
        if name in CHOICES:
            return self.css(f'{FORM} input[name="{name}"]:checked').get_attribute("value")
        return self.css(f"#register-{name}").get_property("value")

    def submit(self) -> None:
        self.write(lambda: self.click('[data-testid="register-submit"]'))

    def register(self, **fields: str) -> None:
        self.open()
        self.fill(**fields)
        self.submit()

    def carried_blockers(self) -> list[str]:
        return [link.text for link in self.all("#carried li a")]
