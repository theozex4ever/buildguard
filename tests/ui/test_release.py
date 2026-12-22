"""QA sign-off in the browser (REL-01 to REL-04)."""

import pytest

from tests.services import helpers as records

FAILURE = "Attack ignored after pause."
OTHER_REQUIRED = [code for code in records.REQUIRED if code != "TC-005"]


@pytest.mark.smoke
def test_rel_01_failed_build_can_be_signed_off_after_a_retest(
    server, browser, register_page, build_page
):
    """The M1 journey, with every other required check already passed."""
    register_page.register(build_number="1047", branch="develop", commit_hash="a1b2c3d")
    build_id = build_page.id()
    records.pass_all(build_id, OTHER_REQUIRED)
    build_page.reload()

    build_page.record("TC-005", "Fail", FAILURE)
    assert build_page.readiness() == "Blocked"
    assert not build_page.can_sign_off()

    refused = browser.post(
        f"{server}/api/builds/{build_id}/approvals", json={"revision": build_page.revision()}
    )
    assert refused.status_code == 409
    build_page.reload()
    assert not build_page.is_signed_off()

    build_page.retest("TC-005", "Pass", "Retested after resetting controller bindings.")
    assert build_page.readiness() == "Ready"
    build_page.sign_off()

    build_page.reload()
    assert build_page.is_signed_off()
    assert build_page.result("TC-005") == "Pass"
    assert [result for result, _note in build_page.history("TC-005")] == ["Fail", "Pass"]


def test_rel_02_retest_with_another_check_pending_is_still_testing(build_page):
    build_id = records.register(1047)
    records.pass_all(build_id, [code for code in OTHER_REQUIRED if code != "TC-010"])
    records.record(build_id, "TC-005", "Fail", FAILURE)
    build_page.open(build_id)

    build_page.retest("TC-005", "Pass", "Works after a restart.")

    assert build_page.readiness() == "Testing"
    assert build_page.reasons() == [("pending", None)]
    assert "TC-010" in build_page.reason_text()
    assert not build_page.can_sign_off()


def test_rel_03_warnings_must_be_acknowledged(build_page):
    build_id = records.passing(1047)
    records.record(build_id, "TC-009", "Fail", "Music is back at 100%.")
    key = records.report(build_id, "Minor")
    build_page.open(build_id)
    assert build_page.readiness() == "Ready with warnings"
    assert "TC-009" in build_page.warnings()
    assert key in build_page.warnings()

    # The browser refuses to send the form while the box is empty.
    build_page.click('[data-testid="approve"]')
    assert build_page.css('[data-testid="acknowledge"]:invalid')
    assert not records.signed_off(build_id)

    build_page.acknowledge_warnings()
    build_page.sign_off()

    assert build_page.is_signed_off()
    assert key in build_page.text("approval")
    assert "TC-009" in build_page.text("approval")


def test_rel_04_new_failure_invalidates_the_sign_off(build_page):
    build_id = records.passing(1047)
    records.approve(build_id)
    build_page.open(build_id)
    assert build_page.is_signed_off()

    build_page.retest("TC-005", "Fail", FAILURE)

    assert not build_page.is_signed_off()
    assert build_page.readiness() == "Blocked"
    assert "Superseded" in build_page.earlier_signoffs()


def test_revoked_sign_off_stays_on_record_and_can_be_given_again(build_page):
    build_id = records.passing(1047)
    build_page.open(build_id)
    build_page.sign_off()

    build_page.revoke("Audio was checked on the wrong export.")

    assert not build_page.is_signed_off()
    assert build_page.can_sign_off()
    assert "Audio was checked on the wrong export." in build_page.earlier_signoffs()
    build_page.sign_off()
    assert build_page.is_signed_off()
