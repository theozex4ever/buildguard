"""Reporting, verifying and reopening defects (DEF-01 to DEF-04)."""

import pytest

from app import services
from tests.services import helpers as records

FAILURE = "Attack ignored after pause."


@pytest.fixture
def b1047() -> int:
    """Build 1047 with a failed attack check."""
    build_id = records.register(1047)
    records.record(build_id, "TC-005", "Fail", FAILURE)
    return build_id


@pytest.mark.smoke
def test_def_01_report_from_a_failure_is_prefilled_and_linked(build_page, defect_page, b1047):
    build_page.open(b1047)
    build_page.history("TC-005")  # opens the check
    build_page.report_failure("TC-005")

    assert defect_page.value("title") == "Attack ignored after pause"
    assert defect_page.value("actual") == FAILURE
    assert defect_page.value("steps") == "Attack once. Pause, resume, then attack again."

    defect_page.fill(severity="Critical", priority="Urgent")
    defect_page.submit_report()

    key = defect_page.key()
    assert defect_page.status() == "Open"
    assert defect_page.effects() == {"1047": "Blocks"}
    assert defect_page.origin_link() == f"/builds/{b1047}?check=TC-005"
    build_page.open(b1047)
    assert build_page.reasons()[:2] == [("critical-defect", key), ("fail", "TC-005")]


def test_def_02_incomplete_report_is_refused_and_keeps_its_text(defect_page, b1047):
    defect_page.open_report_form(f"?build={b1047}")
    defect_page.fill(title="Sword trail stays on screen", severity="Minor")
    defect_page.submit_report()

    assert set(defect_page.field_errors()) == {"priority", "steps", "expected", "actual"}
    assert defect_page.value("title") == "Sword trail stays on screen"
    assert services.workspace().defects == {}


def test_def_03_fix_verified_on_a_later_build_clears_only_that_build(
    build_page, defect_page, b1047
):
    key = records.report(b1047, case_code="TC-005")
    b1048 = records.passing(1048)
    build_page.open(b1048)
    assert build_page.reasons() == [("critical-defect", key)]
    assert "Carried from Build 1047" in build_page.reason_text()

    build_page.follow(".reasons a", '[data-testid="observe-form"]')
    defect_page.observe("Build 1048, Linux Debug", "verified", "Paused twenty times in combat.")

    assert defect_page.status() == "Verified"
    assert defect_page.effects() == {"1047": "Blocks", "1048": "Verified"}
    build_page.open(b1048)
    assert build_page.readiness() == "Ready"
    build_page.open(b1047)
    assert build_page.readiness() == "Blocked"
    assert ("critical-defect", key) in build_page.reasons()


def test_def_04_recurrence_reopens_the_report_with_its_original_link(
    build_page, defect_page, b1047
):
    key = records.report(b1047, case_code="TC-005")
    records.observe(key, records.register(1048))
    b1049 = records.passing(1049)

    defect_page.open(key)
    defect_page.observe("Build 1049, Linux Debug", "reproduced", "Back after the input rewrite.")

    assert defect_page.status() == "Reopened"
    assert defect_page.origin_link() == f"/builds/{b1047}?check=TC-005"
    reported, verified, reproduced = defect_page.observations()
    assert reported.startswith("Reported on Build 1047")
    assert verified.startswith("Fix verified on Build 1048")
    assert reproduced.startswith("Still reproduces on Build 1049")
    assert defect_page.effects() == {"1047": "Blocks", "1048": "Verified", "1049": "Blocks"}
    build_page.open(b1049)
    assert build_page.readiness() == "Blocked"


def test_claimed_fix_does_not_unblock_anything(build_page, defect_page, b1047):
    key = records.report(b1047, case_code="TC-005")
    b1048 = records.passing(1048)

    defect_page.open(key)
    defect_page.claim_fix("Build 1048")

    assert defect_page.status() == "Ready for Verification"
    build_page.open(b1048)
    assert build_page.readiness() == "Blocked"
    assert "A fix is claimed but not verified" in build_page.reason_text()


def test_critical_report_nobody_can_reproduce_still_blocks(build_page, defect_page):
    build_id = records.passing(1047)
    key = records.report(build_id)

    defect_page.open(key)
    defect_page.close_without_fix("Cannot Reproduce", "Tried on three machines.")

    assert defect_page.status() == "Closed"
    assert defect_page.effects() == {"1047": "Blocks"}
    build_page.open(build_id)
    assert build_page.readiness() == "Blocked"


def test_evidence_upload_checks_the_contents(defect_page, b1047, tmp_path):
    key = records.report(b1047)
    log = tmp_path / "session.log"
    log.write_text("resumed with input map=menu\n")
    renamed = tmp_path / "notes.png"
    renamed.write_text("not an image")

    defect_page.open(key)
    defect_page.attach(log)
    assert defect_page.notice() == "Evidence attached."
    assert "session.log" in defect_page.evidence()[0]
    assert "resumed with input map=menu" in defect_page.evidence()[0]

    defect_page.attach(renamed)
    assert "don’t match .png" in defect_page.field_errors()["file"]
    assert len(defect_page.evidence()) == 1
    defect_page.wait(
        lambda: "don’t match .png" in defect_page.announcement(), "the refusal was never announced"
    )
