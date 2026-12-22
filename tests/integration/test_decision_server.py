"""Server-side enforcement around attempts and sign-off."""

import threading

import pytest
import requests

from tests.conftest import Page
from tests.integration.helpers import (
    approval_count,
    approve,
    build_id_from,
    open_build,
    record,
    register,
    revision,
)


def new_build(browser, server, **overrides):
    response, page = register(browser, server, **overrides)
    assert response.status_code == 200
    return build_id_from(response.url), page


def test_health_reports_ready(server):
    response = requests.get(f"{server}/health", timeout=5)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_direct_approval_is_rejected_for_pending_and_blocked_builds(app, server, browser):
    build_id, page = new_build(browser, server)
    pending = approve(browser, server, build_id, revision(page))
    assert pending.status_code == 409
    assert Page(pending.text).one("error-alert")["attrs"]["data-error-code"] == "not-eligible"
    assert approval_count(app, build_id) == 0

    response, page = record(
        browser, server, build_id, revision(page), "Blocked", "Controller not detected"
    )
    blocked = approve(browser, server, build_id, revision(page))
    assert blocked.status_code == 409
    assert approval_count(app, build_id) == 0
    assert not open_build(browser, server, build_id).has("approval")


def test_stale_approval_is_rejected_and_records_nothing(app, server, browser):
    build_id, page = new_build(browser, server)
    stale = revision(page)
    record(browser, server, build_id, stale, "Pass")
    response = approve(browser, server, build_id, stale)
    assert response.status_code == 409
    assert Page(response.text).one("error-alert")["attrs"]["data-error-code"] == "stale-revision"
    assert approval_count(app, build_id) == 0
    assert not open_build(browser, server, build_id).has("approval")


@pytest.mark.usefixtures("one_check")
def test_repeat_approval_returns_the_same_record(app, server, browser):
    build_id, page = new_build(browser, server)
    _, page = record(browser, server, build_id, revision(page), "Pass")
    rev = revision(page)
    first = approve(browser, server, build_id, rev)
    approval_id = Page(first.text).one("approval")["attrs"]["data-approval-id"]
    second = approve(browser, server, build_id, rev)
    assert second.status_code == 200
    page = Page(second.text)
    assert page.one("approval")["attrs"]["data-approval-id"] == approval_id
    assert "already signed off" in page.text("notice")
    assert approval_count(app, build_id) == 1


@pytest.mark.usefixtures("one_check")
def test_new_attempt_invalidates_sign_off_but_keeps_it(server, browser):
    build_id, page = new_build(browser, server)
    _, page = record(browser, server, build_id, revision(page), "Pass")
    approve(browser, server, build_id, revision(page))
    _, page = record(
        browser,
        server,
        build_id,
        revision(open_build(browser, server, build_id)),
        "Pass",
        "Repeat pass",
    )
    assert not page.has("approval")
    assert "revision 1. Superseded" in page.text("past-signoffs")


def test_stale_attempt_conflicts_and_keeps_the_typed_note(server, browser):
    build_id, page = new_build(browser, server)
    stale = revision(page)
    record(browser, server, build_id, stale, "Pass", "Other tab")
    response, page = record(browser, server, build_id, stale, "Fail", "Typed in the stale tab")
    assert response.status_code == 409
    assert page.one("error-alert")["attrs"]["data-error-code"] == "stale-revision"
    assert "Typed in the stale tab" in page.text("attempt-form-TC-005")
    assert len(page.all("attempt-result")) == 1


def test_fail_and_blocked_require_a_reason(server, browser):
    build_id, page = new_build(browser, server)
    for result in ("Fail", "Blocked"):
        response, page = record(browser, server, build_id, revision(page), result, "   ")
        assert response.status_code == 422
        assert page.has("error-notes")
    assert not page.has("attempt-result")


def test_unknown_build_and_case_return_404(server, browser):
    build_id, page = new_build(browser, server)
    assert browser.get(f"{server}/builds/9999").status_code == 404
    response, _ = record(browser, server, build_id, revision(page), "Pass", case_code="TC-404")
    assert response.status_code == 404


def test_simultaneous_attempts_on_one_revision_produce_one_success(server, browser):
    build_id, page = new_build(browser, server)
    rev = revision(page)
    barrier = threading.Barrier(2)
    statuses = []

    def submit(result, notes):
        with requests.Session() as client:
            barrier.wait()
            response = client.post(
                f"{server}/builds/{build_id}/items/TC-005/attempts",
                data={"revision": rev, "result": result, "notes": notes},
                allow_redirects=False,
            )
            statuses.append(response.status_code)

    threads = [
        threading.Thread(target=submit, args=("Pass", "")),
        threading.Thread(target=submit, args=("Fail", "Attack ignored after pause.")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert sorted(statuses) == [303, 409]
    page = open_build(browser, server, build_id)
    assert len(page.all("attempt-result")) == 1
    assert revision(page) == rev + 1
