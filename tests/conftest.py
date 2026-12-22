"""Shared fixtures: a temporary SQLite file and a real server on a free loopback port."""

from __future__ import annotations

import threading
import time
from html.parser import HTMLParser

import pytest
import requests
from werkzeug.serving import make_server

from app import checklists, create_app
from app.cli import init_db


@pytest.fixture
def app(tmp_path):
    app = create_app(
        {"MODE": "demo", "DATABASE": str(tmp_path / "buildguard.sqlite")},
        instance_path=str(tmp_path),
    )
    with app.app_context():
        init_db()
    yield app
    app.extensions["buildguard.engine"].dispose()


@pytest.fixture
def one_check(monkeypatch):
    """The M1 checklist: TC-005 alone decides the build."""
    prefix, template = checklists.PROJECTS["Swordster"]
    only = tuple(c for c in template if c.code == "TC-005")
    monkeypatch.setitem(checklists.PROJECTS, "Swordster", (prefix, only))


@pytest.fixture
def server(app):
    """Run the app on 127.0.0.1 with an OS-assigned port; stop it even on failure."""
    httpd = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=httpd.serve_forever, args=(0.02,), daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    deadline = time.monotonic() + 10
    while True:
        try:
            if requests.get(f"{base}/health", timeout=1).status_code == 200:
                break
        except requests.ConnectionError:
            pass
        if time.monotonic() > deadline:
            httpd.shutdown()
            pytest.fail("Test server did not become healthy within 10 s")
        time.sleep(0.05)
    try:
        yield base
    finally:
        httpd.shutdown()
        thread.join(timeout=5)


@pytest.fixture
def browser():
    """A fresh cookie jar per test, standing in for a fresh browser until M3 Selenium."""
    with requests.Session() as session:
        yield session


class Page(HTMLParser):
    """Collects text and attributes of elements carrying data-testid."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.html = html
        self.found: dict[str, list[dict]] = {}
        self._open: list[tuple[str, dict]] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        testid = attrs.get("data-testid")
        if testid:
            record = {"tag": tag, "attrs": attrs, "text": ""}
            self.found.setdefault(testid, []).append(record)
            if tag not in ("input", "img", "br"):
                self._open.append((tag, record))
        for _tag, record in self._open:
            record.setdefault("children", []).append(attrs)

    def handle_endtag(self, tag):
        for index in range(len(self._open) - 1, -1, -1):
            if self._open[index][0] == tag:
                del self._open[index]
                break

    def handle_data(self, data):
        for _tag, record in self._open:
            record["text"] += data

    def all(self, testid: str) -> list[dict]:
        return self.found.get(testid, [])

    def one(self, testid: str) -> dict:
        matches = self.all(testid)
        assert len(matches) == 1, f"expected one [data-testid={testid}], found {len(matches)}"
        return matches[0]

    def text(self, testid: str) -> str:
        return " ".join(self.one(testid)["text"].split())

    def has(self, testid: str) -> bool:
        return bool(self.all(testid))
