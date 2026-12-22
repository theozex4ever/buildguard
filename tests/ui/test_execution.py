"""Working through a checklist (EXEC-01 to EXEC-05) and recovering from interruptions."""

from threading import Event

import pytest
from selenium.webdriver.common.keys import Keys

from app import services
from tests.services import helpers as records

FAILURE = "Attack ignored after pause."


@pytest.fixture
def b1047() -> int:
    return records.register(1047)


def test_exec_01_partial_results_survive_a_reload(build_page, b1047):
    build_page.open(b1047)
    build_page.pass_check("TC-001")
    build_page.pass_check("TC-002")
    assert build_page.readiness() == "Testing"

    build_page.reload()

    results = build_page.results()
    assert [code for code, result in results.items() if result == "Pass"] == ["TC-001", "TC-002"]
    assert list(results.values()).count("Pending") == 8
    assert build_page.readiness() == "Testing"
    assert build_page.revision() == 2


def test_exec_02_blocked_needs_a_reason_and_shows_it(build_page, b1047):
    build_page.open(b1047)
    build_page.start("TC-007", "Blocked")
    build_page.save("TC-007")
    assert "notes" in build_page.field_errors()
    assert build_page.result("TC-007") == "Pending"

    build_page.type_note("TC-007", "No arena can be cleared without attacking.")
    build_page.save("TC-007")

    assert build_page.result("TC-007") == "Blocked"
    assert build_page.readiness() == "Blocked"
    assert ("blocked", "TC-007") in build_page.reasons()
    assert "No arena can be cleared without attacking." in build_page.reason_text()


def test_exec_03_failure_keeps_its_note(build_page, b1047):
    build_page.open(b1047)
    build_page.record("TC-005", "Fail", FAILURE)

    build_page.reload()

    assert build_page.result("TC-005") == "Fail"
    assert build_page.history("TC-005") == [("Fail", FAILURE)]
    assert build_page.reasons()[0] == ("fail", "TC-005")
    assert not build_page.can_sign_off()


def test_exec_04_retest_adds_to_the_history(build_page, b1047):
    records.record(b1047, "TC-005", "Fail", FAILURE)
    build_page.open(b1047)

    build_page.retest("TC-005", "Pass", "Retested after resetting controller bindings.")

    assert build_page.result("TC-005") == "Pass"
    assert build_page.history("TC-005") == [
        ("Fail", FAILURE),
        ("Pass", "Retested after resetting controller bindings."),
    ]


def test_exec_05_results_stay_on_their_own_build(build_page, b1047):
    b1048 = records.register(1048)
    build_page.open(b1047)
    build_page.record("TC-005", "Fail", FAILURE)

    build_page.open(b1048)

    assert set(build_page.results().values()) == {"Pending"}
    assert build_page.readiness() == "Pending"
    assert build_page.revision() == 0


def test_correction_replaces_the_result_and_keeps_the_original(build_page, b1047):
    records.record(b1047, "TC-006", "Fail", "Enemies stop near the stairs.")
    build_page.open(b1047)

    build_page.correct(
        "TC-006", 1, "Pass", "Pause and resume both work.", "Recorded against the wrong check."
    )

    assert build_page.result("TC-006") == "Pass"
    text = build_page.attempt_text("TC-006", 1)
    assert "Recorded against the wrong check." in text
    assert "First recorded as Fail, “Enemies stop near the stairs.”" in text
    assert len(build_page.history("TC-006")) == 1


def test_evidence_can_be_attached_to_an_attempt(build_page, b1047, tmp_path):
    log = tmp_path / "attack-after-pause.log"
    log.write_text("input map=menu after resume\n")
    records.record(b1047, "TC-005", "Fail", FAILURE)
    build_page.open(b1047)

    build_page.attach("TC-005", 1, log)

    text = build_page.attempt_text("TC-005", 1)
    assert "attack-after-pause.log" in text
    assert "input map=menu after resume" in text


# ------------------------------------------------------------------ keyboard


def test_keyboard_alone_completes_a_checklist_and_signs_off(build_page, b1047):
    """P saves and moves on, so a clean run is one key per check."""
    build_page.open(b1047)
    build_page.press("u")
    build_page.wait_for_focus("check-TC-001-title")

    codes = build_page.codes()
    for code, following in zip(codes, codes[1:], strict=False):
        build_page.write(lambda: build_page.press("p"))
        assert build_page.result(code) == "Pass"
        build_page.wait_for_focus(f"check-{following}-title")
    build_page.write(lambda: build_page.press("p"))
    assert build_page.readiness() == "Ready"

    build_page.wait_for_focus("signoff-button")
    build_page.write(lambda: build_page.press(Keys.ENTER))
    assert build_page.is_signed_off()


def test_keyboard_records_a_failure_with_a_note(build_page, b1047):
    build_page.open(b1047)
    build_page.press("u")
    build_page.wait_for_focus("check-TC-001-title")

    build_page.press("f")
    build_page.wait_for_focus(f"record-{b1047}-TC-001-notes")
    build_page.press("Fails before the menu. Pub build.")  # letters that are also shortcuts
    build_page.write(lambda: build_page.press_with(Keys.CONTROL, Keys.ENTER))

    assert build_page.history("TC-001") == [("Fail", "Fails before the menu. Pub build.")]
    build_page.wait_for_focus("report-TC-001")


# ------------------------------------------------------------------ recovery


def test_unsaved_note_survives_a_reload(build_page, b1047):
    build_page.open(b1047)
    build_page.start("TC-005", "Fail")
    build_page.type_note("TC-005", FAILURE)

    build_page.reload()

    assert build_page.note("TC-005") == FAILURE
    assert build_page.draft_label("TC-005") == "Unsaved Fail"
    assert records.revision(b1047) == 0

    build_page.save("TC-005")
    build_page.reload()
    assert build_page.draft_label("TC-005") == ""
    assert build_page.history("TC-005") == [("Fail", FAILURE)]


def test_text_typed_while_a_note_is_saving_is_kept(build_page, b1047, monkeypatch):
    asked, answer = Event(), Event()
    record_attempt = services.record_attempt

    def slow(*args, **kwargs):
        asked.set()
        answer.wait(timeout=10)
        return record_attempt(*args, **kwargs)

    monkeypatch.setattr(services, "record_attempt", slow)
    build_page.open(b1047)
    build_page.start("TC-005", "Fail")
    build_page.type_note("TC-005", FAILURE)

    def save_and_keep_typing():
        build_page.click('[data-testid="save-TC-005"]')
        assert asked.wait(timeout=10)
        build_page.add_to_note("TC-005", " Also on battery.")
        answer.set()

    build_page.write(save_and_keep_typing)

    assert build_page.note("TC-005") == f"{FAILURE} Also on battery."
    assert build_page.draft_label("TC-005") == "Unsaved Fail"
    assert build_page.is_note_open("TC-005")
    assert build_page.history("TC-005") == [("Fail", FAILURE)]
    build_page.reload()
    assert build_page.note("TC-005") == f"{FAILURE} Also on battery."


def test_stale_save_shows_the_other_change_and_keeps_the_note(server, browser, build_page, b1047):
    build_page.open(b1047)
    build_page.start("TC-005", "Fail")
    build_page.type_note("TC-005", FAILURE)
    other = browser.post(
        f"{server}/api/builds/{b1047}/items/TC-002/attempts",
        json={"revision": 0, "result": "Blocked", "notes": "Menu font is missing."},
    )
    assert other.status_code == 201

    build_page.save("TC-005")

    assert build_page.error_code() == "stale-revision"
    assert "TC-002" in build_page.text("error-alert")
    assert build_page.result("TC-002") == "Blocked"
    assert build_page.result("TC-005") == "Pending"
    assert build_page.note("TC-005") == FAILURE
    assert records.revision(b1047) == 1

    build_page.save("TC-005")
    assert build_page.history("TC-005") == [("Fail", FAILURE)]


def test_page_follows_another_tester_without_a_reload(server, browser, driver, build_page, b1047):
    build_page.open(b1047)
    driver.execute_script("window.sameDocument = true")

    browser.post(
        f"{server}/api/builds/{b1047}/items/TC-005/attempts",
        json={"revision": 0, "result": "Fail", "notes": FAILURE},
    )

    build_page.wait(lambda: build_page.result("TC-005") == "Fail", "the page never caught up")
    assert build_page.readiness() == "Blocked"
    assert driver.execute_script("return window.sameDocument") is True


def test_page_does_not_change_under_someone_who_is_typing(server, browser, build_page, b1047):
    build_page.open(b1047)
    build_page.start("TC-005", "Fail")
    build_page.type_note("TC-005", FAILURE)

    browser.post(
        f"{server}/api/builds/{b1047}/items/TC-002/attempts",
        json={"revision": 0, "result": "Pass"},
    )

    build_page.wait(build_page.banner, "the page never said that records changed")
    assert "Your unsaved text is safe" in build_page.banner()
    assert build_page.result("TC-002") == "Pending"

    build_page.click("#banner-refresh")
    build_page.wait(lambda: build_page.result("TC-002") == "Pass", "Refresh never took effect")
    assert build_page.note("TC-005") == FAILURE
