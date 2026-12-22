"""M1 same-build retest (plan section 2), end to end against a live server.

Each run uses its own database, server and client, so repeating the test
proves it does not rely on an earlier run.
"""

import pytest

from tests.integration.helpers import (
    approval_count,
    approve,
    build_id_from,
    open_build,
    record,
    register,
    revision,
)


def signoff_button_disabled(page):
    button = page.one("approve")
    return "disabled" in button["attrs"] and button["attrs"].get("aria-disabled") == "true"


@pytest.mark.smoke
@pytest.mark.usefixtures("one_check")
def test_m1_same_build_retest(app, server, browser):
    # 1. Register Swordster 1047, Linux, develop, Debug, a1b2c3d. Expect Pending.
    response, page = register(browser, server)
    assert response.status_code == 200 and response.history[0].status_code == 303
    build_id = build_id_from(response.url)
    assert page.text("build-number") == "1047"
    assert page.text("readiness") == "Pending"
    assert signoff_button_disabled(page)

    # 2. Fail TC-005 with a note. Expect Blocked, a visible reason and disabled approval.
    response, page = record(
        browser, server, build_id, revision(page), "Fail", "Attack ignored after pause."
    )
    assert response.status_code == 200
    assert page.text("readiness") == "Blocked"
    assert [r["attrs"]["data-kind"] for r in page.all("reason")] == ["fail"]
    assert page.text("reason").startswith("Required check TC-005 failed")
    assert signoff_button_disabled(page)

    # 3. Approve directly against the server at the current revision: 409, no record.
    current = revision(page)
    rejected = approve(browser, server, build_id, current)
    assert rejected.status_code == 409
    assert "Blocked" in rejected.text
    assert approval_count(app, build_id) == 0
    page = open_build(browser, server, build_id)
    assert not page.has("approval")
    assert revision(page) == current

    # 4. Reload: the failure and note remain. Retest with Pass. Expect Ready.
    assert page.text("result-TC-005") == "Fail"
    assert page.text("attempt-TC-005-1").startswith("Attempt 1Fail")
    assert "Attack ignored after pause." in page.text("attempt-TC-005-1")
    response, page = record(
        browser,
        server,
        build_id,
        revision(page),
        "Pass",
        "Retested after resetting controller bindings.",
    )
    assert response.status_code == 200
    assert page.text("readiness") == "Ready"
    assert not signoff_button_disabled(page)

    # 5. Approve once. Reload: sign-off, both attempts in order, one current Pass.
    approved = approve(browser, server, build_id, revision(page))
    assert approved.status_code == 200 and approved.history[0].status_code == 303
    assert approval_count(app, build_id) == 1
    page = open_build(browser, server, build_id)
    assert page.has("approval")
    assert page.one("approval")["attrs"]["data-approval-id"]
    attempts = page.all("attempt-result")
    assert [" ".join(a["text"].split()) for a in attempts] == ["Fail", "Pass"]
    assert [" ".join(n["text"].split()) for n in page.all("attempt-notes")] == [
        "Attack ignored after pause.",
        "Retested after resetting controller bindings.",
    ]
    assert page.text("result-TC-005") == "Pass"
    assert page.text("readiness") == "Ready"
