"""Record the README images by driving the real app through the flagship journey.

    python scripts/record_demo.py          # needs Chrome and ffmpeg

It starts its own server on a temporary demo database, so nothing local is touched.
Every step asserts what the page shows: a demo that stops being true stops recording.
"""

from __future__ import annotations

import subprocess
import tempfile
import threading
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from werkzeug.serving import make_server

from app import create_app, demo
from app.cli import init_db

IMAGES = Path(__file__).resolve().parents[1] / "docs" / "images"
SIZE = (1280, 800)


class Recorder:
    def __init__(self, base: str, folder: Path):
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--hide-scrollbars")
        options.add_argument(f"--window-size={SIZE[0]},{SIZE[1]}")
        self.driver = webdriver.Chrome(options=options)
        # The outer window includes browser furniture; pin the page itself.
        self.driver.execute_cdp_cmd(
            "Emulation.setDeviceMetricsOverride",
            {"width": SIZE[0], "height": SIZE[1], "deviceScaleFactor": 1, "mobile": False},
        )
        self.base, self.folder = base, folder
        self.frames: list[tuple[Path, float]] = []

    def open(self, path: str) -> None:
        self.driver.get(self.base + path)
        self.until(lambda d: d.find_elements(By.CSS_SELECTOR, "html[data-ready]"))

    def until(self, condition):
        return WebDriverWait(self.driver, 10).until(condition)

    def find(self, selector: str):
        return self.until(lambda d: d.find_element(By.CSS_SELECTOR, selector))

    def click(self, selector: str) -> None:
        element = self.find(selector)
        self.driver.execute_script("arguments[0].scrollIntoView({block: 'nearest'})", element)
        element.click()

    def type(self, selector: str, text: str) -> None:
        element = self.find(selector)
        element.clear()
        element.send_keys(text)

    def key(self, key: str) -> None:
        self.driver.switch_to.active_element.send_keys(key)

    def expect(self, testid: str, text: str) -> None:
        selector = f'[data-testid="{testid}"]'

        def shown(driver):
            # Read in one step: a swap may replace the element between two calls.
            return text in driver.execute_script(
                "const el = document.querySelector(arguments[0]); return el ? el.innerText : ''",
                selector,
            )

        self.until(shown)

    def top(self) -> None:
        self.driver.execute_script("scrollTo(0, 0)")

    def frame(self, seconds: float, still: str | None = None) -> None:
        path = self.folder / f"{len(self.frames):03}.png"
        self.driver.save_screenshot(str(path))
        self.frames.append((path, seconds))
        if still:
            (IMAGES / f"{still}.png").write_bytes(path.read_bytes())

    def write_gif(self, target: Path) -> None:
        listing = self.folder / "frames.txt"
        lines = [f"file '{path}'\nduration {seconds}" for path, seconds in self.frames]
        listing.write_text("\n".join([*lines, f"file '{self.frames[-1][0]}'"]))
        filters = "fps=10,scale=1000:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=96[p]"
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0"]
            + ["-i", str(listing), "-filter_complex"]
            + [f"{filters};[b][p]paletteuse=dither=none:diff_mode=rectangle", str(target)],
            check=True,
        )


def register(r: Recorder, number: int, branch: str, commit: str) -> str:
    r.open("/builds/new")
    r.type('input[name="build_number"]', str(number))
    r.type('input[name="commit_hash"]', commit)
    r.type('input[name="branch"]', branch)
    r.key(Keys.ESCAPE)
    r.frame(1.6)
    r.click('[data-testid="register-submit"]')
    r.expect("build-number", str(number))
    return r.driver.current_url.removeprefix(r.base).split("?")[0]


def journey(r: Recorder) -> None:
    # A gameplay failure on 1047.
    first = register(r, 1047, "develop", "a1b2c3d")
    r.expect("readiness", "Pending")
    r.frame(1.4)
    r.click('[data-testid="fail-TC-005"]')
    r.type("#check-TC-005 textarea", "Attack ignored after pause.")
    r.frame(1.8)
    r.click('[data-testid="save-TC-005"]')
    r.expect("readiness", "Blocked")
    r.frame(2.2)

    # Reported from the failure, with the details already filled in.
    r.click("#report-TC-005")
    r.expect("defect-form", "Severity")
    r.type('input[name="title"]', "Attack is ignored after pausing")
    r.click('input[name="severity"][value="Critical"]')
    r.click('input[name="priority"][value="Urgent"]')
    r.top()
    r.frame(2.2)
    r.click('[data-testid="defect-submit"]')
    r.expect("defect-status", "Open")
    defect = r.driver.current_url.removeprefix(r.base).split("?")[0]
    r.frame(1.6)

    # A new build starts fresh, and inherits the blocker.
    second = register(r, 1048, "fix/input-map-after-pause", "4e8d21f")
    r.expect("readiness", "Blocked")
    r.top()
    r.frame(2.4)

    # The fix is verified against 1048.
    r.open(f"{defect}?verify={second.rsplit('/', 1)[1]}")
    r.click('input[name="outcome"][value="verified"]')
    r.type('[data-testid="observe-form"] textarea', "Paused and resumed 20 times in combat.")
    r.frame(2.2)
    r.click('[data-testid="observe-submit"]')
    r.expect("defect-status", "Verified")
    r.top()
    r.frame(1.8, still="defect")

    # Regression from the keyboard: P passes a check and moves to the next pending one.
    r.open(second)
    r.expect("readiness", "Pending")
    r.find("body").send_keys("u")
    for number in range(1, 11):
        code = f"TC-{number:03}"
        r.until(lambda d, c=code: d.switch_to.active_element.get_attribute("data-code") == c)
        r.key("p")
        r.expect(f"result-{code}", "Pass")
        r.frame(0.45)
    r.expect("readiness", "Ready")
    r.frame(1.4)

    r.click('[data-testid="approve"]')
    r.expect("approval", "QA sign-off recorded")
    r.top()
    r.frame(2.4)

    r.open(f"/compare?target={second.rsplit('/', 1)[1]}")
    r.expect("comparison", "Fixed checks")
    r.frame(2.4, still="compare")

    # Fixing it later never rewrites what was found on 1047.
    r.open(first)
    r.expect("readiness", "Blocked")
    r.frame(2.6)


def main() -> None:
    IMAGES.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        app = create_app(
            {"MODE": "demo", "DATABASE": f"{folder}/demo.sqlite"}, instance_path=folder
        )
        with app.app_context():
            init_db()
            demo.load_scenario("studio")
        server = make_server("127.0.0.1", 0, app, threaded=True)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        recorder = Recorder(f"http://127.0.0.1:{server.server_port}", Path(folder))
        try:
            recorder.open("/")
            recorder.click('[data-action="dismiss"]')
            recorder.frame(0, still="overview")
            recorder.open("/builds")
            build = "//tr[contains(., '1047') and contains(., 'Linux')]//a"
            recorder.driver.find_element(By.XPATH, build).click()
            recorder.expect("build-number", "1047")
            recorder.frame(0, still="build")
            recorder.frames.clear()
            with app.app_context():
                demo.load_scenario("journey")
            journey(recorder)
            recorder.write_gif(IMAGES / "demo.gif")
        finally:
            recorder.driver.quit()
            server.shutdown()
    for path in sorted(IMAGES.iterdir()):
        print(f"{path.name}: {path.stat().st_size / 1024:.0f} KB")


if __name__ == "__main__":
    main()
