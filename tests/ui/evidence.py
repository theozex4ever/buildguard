"""What a failed browser test leaves behind in test-artifacts/<browser>/<test-id>/."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

HERE = Path(__file__).resolve().parent


def console_lines(driver) -> list[str]:
    """Browser log since the last call. Only Chrome exposes one to WebDriver."""
    if driver.capabilities["browserName"] != "chrome":
        return []
    return [f"{entry['level']} {entry['message']}" for entry in driver.get_log("browser")]


def unexpected_errors(driver) -> list[str]:
    """Severe console lines, without the refusals (409, 422) that a test provoked.

    Chrome logs each one itself, and htmx adds a line of its own."""
    refusal = re.compile(r"status of (409|422) |Response Status Error Code (409|422) from ")
    return [
        line
        for line in console_lines(driver)
        if line.startswith("SEVERE") and not refusal.search(line)
    ]


def save(item, report, driver, browser: str) -> Path:
    """Write what is available. A part that fails is noted and never hides the test's failure."""
    test_id = re.sub(r"[^\w.-]+", "_", item.nodeid.removeprefix("tests/ui/"))
    folder = item.config.rootpath / "test-artifacts" / browser / test_id
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    server_log = "\n".join(
        f"--- {title}\n{text}" for title, text in report.sections if "log" in title
    )
    parts = {
        "traceback.txt": lambda: f"{report.longreprtext}\n\nDuration: {report.duration:.2f} s\n",
        "server.log": lambda: re.sub(r"\x1b\[\d+m", "", server_log),  # without colour codes
        "url.txt": lambda: driver.current_url,
        "page.html": lambda: driver.page_source,
        "console.log": lambda: "\n".join(console_lines(driver)) or f"Nothing from {browser}.",
        "screenshot.png": driver.get_screenshot_as_png,
    }
    for name, read in parts.items():
        try:
            content = read()
        except Exception as problem:
            name, content = f"{name}.missing.txt", repr(problem)
        if isinstance(content, str):
            content = content.encode()
        (folder / name).write_bytes(content)
    return folder
