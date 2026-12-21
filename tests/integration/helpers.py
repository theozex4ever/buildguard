from __future__ import annotations

import re

from sqlalchemy import func, select

from app.db import transaction
from app.models import Approval
from tests.conftest import Page

BUILD_1047 = {
    "project": "Swordster",
    "build_number": "1047",
    "branch": "develop",
    "commit_hash": "a1b2c3d",
    "platform": "Linux",
    "configuration": "Debug",
    "release_notes": "",
}


def register(browser, server, **overrides):
    """Submit the registration form and return (response, page)."""
    response = browser.post(f"{server}/builds", data={**BUILD_1047, **overrides})
    return response, Page(response.text)


def build_id_from(url: str) -> int:
    match = re.search(r"/builds/(\d+)$", url)
    assert match, url
    return int(match.group(1))


def open_build(browser, server, build_id):
    response = browser.get(f"{server}/builds/{build_id}")
    assert response.status_code == 200
    return Page(response.text)


def revision(page: Page) -> int:
    return int(page.text("revision"))


def record(browser, server, build_id, rev, result, notes="", case_code="TC-005"):
    response = browser.post(
        f"{server}/builds/{build_id}/items/{case_code}/attempts",
        data={"revision": rev, "result": result, "notes": notes},
    )
    return response, Page(response.text)


def approve(browser, server, build_id, rev, allow_redirects=True):
    return browser.post(
        f"{server}/builds/{build_id}/approvals",
        data={"revision": rev},
        allow_redirects=allow_redirects,
    )


def approval_count(app, build_id) -> int:
    """Approval rows actually stored for a build, current or not."""
    with app.app_context(), transaction() as session:
        return session.scalar(
            select(func.count()).select_from(Approval).where(Approval.build_id == build_id)
        )
