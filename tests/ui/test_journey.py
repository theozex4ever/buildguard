"""The flagship story: a failure on 1047, its fix on 1048, and two independent decisions."""

import pytest

from tests.services.helpers import REQUIRED
from tests.ui.evidence import unexpected_errors

FAILURE = "Attack ignored after pause."


def request_approval(browser, server, build_page) -> int:
    """Ask the server directly, as a script could, at the revision on screen."""
    url = f"{server}/api/builds/{build_page.id()}/approvals"
    return browser.post(url, json={"revision": build_page.revision()}).status_code


@pytest.mark.smoke
def test_flagship_journey(
    driver, server, browser, register_page, build_page, defect_page, compare_page
):
    # 1. Register 1047, record a failure and report it as Critical.
    register_page.register(build_number="1047", branch="develop", commit_hash="a1b2c3d")
    b1047 = build_page.id()
    build_page.pass_check("TC-001")
    build_page.record("TC-005", "Fail", FAILURE)
    build_page.record("TC-007", "Blocked", "Can’t clear an arena without attacking.")
    build_page.report_failure("TC-005")
    assert defect_page.value("actual") == FAILURE
    defect_page.fill(severity="Critical", priority="Urgent")
    defect_page.submit_report()
    key = defect_page.key()

    # Neither the page nor the server accepts a sign-off.
    build_page.open(b1047)
    assert build_page.readiness() == "Blocked"
    blockers = [("critical-defect", key), ("fail", "TC-005"), ("blocked", "TC-007")]
    assert build_page.reasons()[:3] == blockers
    assert not build_page.can_sign_off()
    assert request_approval(browser, server, build_page) == 409

    # 2. Register 1048. The checklist is fresh and the defect comes along.
    register_page.open()
    assert register_page.carried_blockers() == [key]
    register_page.fill(build_number="1048", branch="fix/input-map", commit_hash="4e8d21f")
    register_page.submit()
    b1048 = build_page.id()
    assert set(build_page.results().values()) == {"Pending"}
    assert build_page.readiness() == "Blocked"
    assert build_page.reasons()[0] == ("critical-defect", key)

    # A claimed fix changes nothing, and neither does a passing check.
    defect_page.open(key)
    defect_page.claim_fix("Build 1048")
    build_page.open(b1048)
    assert build_page.readiness() == "Blocked"
    build_page.pass_check("TC-005")
    assert build_page.readiness() == "Blocked"

    # 3. Verify the fix on 1048. The other checks are still outstanding.
    build_page.follow(".reasons a", '[data-testid="observe-form"]')
    defect_page.observe("Build 1048, Linux Debug", "verified", "Paused twenty times in combat.")
    assert defect_page.status() == "Verified"
    build_page.open(b1048)
    assert build_page.readiness() == "Testing"
    assert not build_page.can_sign_off()
    assert request_approval(browser, server, build_page) == 409

    # 4. Finish regression, compare and sign off.
    for code in REQUIRED:
        if code != "TC-005":
            build_page.pass_check(code)
    assert build_page.readiness() == "Ready"

    compare_page.open(b1047, b1048)
    (fixed,) = compare_page.group("fixed")
    assert fixed.startswith("TC-005")
    assert FAILURE in fixed
    assert compare_page.defect_change(key) == ["Unresolved", "Verified"]

    build_page.open(b1048)
    build_page.sign_off()
    build_page.reload()
    assert build_page.is_signed_off()

    # 1047 keeps its failure and its own decision.
    build_page.open(b1047)
    assert build_page.readiness() == "Blocked"
    assert not build_page.is_signed_off()
    assert build_page.history("TC-005") == [("Fail", FAILURE)]
    assert ("critical-defect", key) in build_page.reasons()

    assert unexpected_errors(driver) == []
