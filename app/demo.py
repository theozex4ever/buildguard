"""Synthetic Swordster scenarios for demo mode. Nothing here describes a real build.

Scenarios replay the same services the interface uses, so every total, revision and
activity entry agrees with the rules. Dates are relative to today (UTC).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta

from flask import current_app
from sqlalchemy import delete, select, update

from app import clock, services
from app.checklists import SWORDSTER
from app.db import reading, transaction
from app.models import (
    Approval,
    Attempt,
    Build,
    ChecklistItem,
    Correction,
    Defect,
    Event,
    Evidence,
    Observation,
    Project,
)
from app.services import evidence
from app.services.common import Conflict, ValidationError

SCENARIOS = {
    "studio": (
        "Verification in progress",
        "1047 is blocked. 1048 carries the fix and still needs regression.",
    ),
    "journey": ("Before Build 1047", "Earlier builds only. Register 1047 and 1048 yourself."),
    "crowded": ("Crowded workspace", "Adds 46 defects and a very long branch name."),
    "empty": ("Empty workspace", "No builds, defects or activity."),
}

ALL = [c.code for c in SWORDSTER]
REQUIRED = [c.code for c in SWORDSTER if c.required]
PASS_NOTES = {
    "TC-001": "Title screen in 4 s from a clean folder.",
    "TC-004": "Keyboard and controller both checked.",
    "TC-006": "Held for ten seconds mid-combat.",
    "TC-008": "Position, health and cleared arenas match.",
}


def require_demo() -> None:
    if current_app.config["MODE"] != "demo":
        raise Conflict("demo-only", "Demo scenarios are available only in demo mode.")


def is_empty() -> bool:
    with reading() as session:
        return session.scalar(select(Build.id).limit(1)) is None


def load_scenario(name: str) -> None:
    """Replace every demo record with a scenario, or leave everything as it was."""
    require_demo()
    if name not in SCENARIOS:
        raise ValidationError({"scenario": "Choose one of the listed scenarios."})
    with transaction() as session:
        session.execute(update(Defect).values(duplicate_of_id=None))
        for model in (
            Event,
            Evidence,
            Observation,
            Defect,
            Correction,
            Attempt,
            ChecklistItem,
            Approval,
            Build,
        ):
            session.execute(delete(model))
        session.expire_all()
        session.execute(update(Project).values(next_defect=1))
        add_scenario(name)


def add_scenario(name: str) -> None:
    if name == "empty":
        return
    with transaction() as session:
        # Continue numbering as if older reports had been archived.
        session.execute(update(Project).where(Project.next_defect < 31).values(next_defect=31))
        session.expire_all()
        story = _Story()
        past = _history(story)
        if name != "journey":
            _current(story, past)
        if name == "crowded":
            _crowd(story)


class _Story:
    """Writes records a few minutes apart, starting from a day in the past."""

    def __init__(self):
        self.midnight = clock.now().replace(hour=0, minute=0, second=0, microsecond=0)
        self.moment: datetime = self.midnight

    def at(self, days_ago: int, time: str) -> None:
        hours, minutes = map(int, time.split(":"))
        self.moment = (
            self.midnight - timedelta(days=days_ago) + timedelta(hours=hours, minutes=minutes)
        )

    @contextmanager
    def tick(self, minutes: int = 3) -> Iterator[None]:
        self.moment += timedelta(minutes=minutes)
        with clock.at(self.moment):
            yield

    @staticmethod
    def _revision(build_id: int) -> int:
        with transaction() as session:
            return session.scalar(select(Build.revision).where(Build.id == build_id))

    @staticmethod
    def _defect_revision(key: str) -> int:
        with transaction() as session:
            return session.scalar(select(Defect.revision).where(Defect.key == key))

    def build(self, number, platform, configuration, branch, commit, notes) -> int:
        with self.tick():
            return services.register_build(
                {
                    "project": "Swordster",
                    "build_number": number,
                    "platform": platform,
                    "configuration": configuration,
                    "branch": branch,
                    "commit_hash": commit,
                    "release_notes": notes,
                }
            )

    def record(self, build, code, result, notes="") -> None:
        with self.tick(4):
            services.record_attempt(
                build, code, {"revision": self._revision(build), "result": result, "notes": notes}
            )

    def passes(self, build, codes, notes=True) -> None:
        for code in codes:
            self.record(build, code, "Pass", PASS_NOTES.get(code, "") if notes else "")

    def correct(self, build, code, sequence, result, notes, reason) -> None:
        with self.tick():
            services.correct_attempt(
                build,
                code,
                sequence,
                {
                    "revision": self._revision(build),
                    "result": result,
                    "notes": notes,
                    "reason": reason,
                },
            )

    def approve(self, build) -> None:
        with self.tick():
            services.approve(
                build, {"revision": self._revision(build), "acknowledge_warnings": True}
            )

    def revoke(self, build, reason) -> None:
        with self.tick(40):
            services.revoke(build, {"revision": self._revision(build), "reason": reason})

    def defect(
        self, build, code, title, severity, priority, steps, expected, actual, log=None
    ) -> str:
        with self.tick():
            key = services.file_defect(
                {
                    "build_id": build,
                    "case_code": code,
                    "title": title,
                    "severity": severity,
                    "priority": priority,
                    "steps": steps,
                    "expected": expected,
                    "actual": actual,
                }
            )
            if log:
                name, lines = log
                evidence.attach(name, "\n".join(lines).encode(), defect_key=key, simulated=True)
            return key

    def status(self, key, status, claimed=None) -> None:
        with self.tick():
            services.set_status(
                key,
                {
                    "revision": self._defect_revision(key),
                    "status": status,
                    "claimed_build_id": claimed,
                },
            )

    def observe(self, key, build, outcome, notes) -> None:
        with self.tick():
            services.observe_defect(
                key,
                {
                    "revision": self._defect_revision(key),
                    "build_id": build,
                    "outcome": outcome,
                    "notes": notes,
                },
            )

    def link(self, key, build, code, notes) -> None:
        with self.tick():
            services.link_defect(key, {"build_id": build, "case_code": code, "notes": notes})

    def close(self, key, disposition, reason, duplicate_of=None) -> None:
        with self.tick():
            services.disposition_defect(
                key,
                {
                    "revision": self._defect_revision(key),
                    "disposition": disposition,
                    "reason": reason,
                    "duplicate_of": duplicate_of,
                },
            )


def _history(w: _Story) -> dict:
    w.at(16, "09:10")
    b1042 = w.build(1042, "Linux", "Debug", "develop", "7c19e0a", "Second arena and dodge roll.")
    w.passes(b1042, REQUIRED)
    w.defect(
        b1042,
        None,
        "Dodge roll dust lingers after landing",
        "Minor",
        "Low",
        "Dodge roll across the sand arena three times.",
        "Dust fades within a second.",
        "Dust from the first roll stays until the arena unloads.",
    )
    rebinding = w.defect(
        b1042,
        None,
        "Controller bindings reset after a restart",
        "Major",
        "High",
        "Rebind attack to the right trigger. Restart. Open Settings.",
        "Attack is still bound to the right trigger.",
        "Every binding is back to its default.",
    )
    w.approve(b1042)
    w.revoke(b1042, "Audio was checked on the wrong export.")
    w.record(b1042, "TC-009", "Pass", "Repeated on the registered export. Music stayed at 40%.")
    w.approve(b1042)

    w.at(13, "10:05")
    b1043 = w.build(
        1043, "Linux", "Debug", "feature/autosave", "e41b7d2", "First build with autosave."
    )
    w.passes(b1043, ALL[:6], notes=False)
    w.record(b1043, "TC-007", "Fail", "Save slot shows 0 KB after quitting during autosave.")
    w.record(b1043, "TC-008", "Blocked", "No usable save to load. See TC-007.")
    truncated = w.defect(
        b1043,
        "TC-007",
        "Save file is truncated when quitting during autosave",
        "Critical",
        "Urgent",
        "Clear an arena. Quit while the autosave icon is spinning.",
        "The previous save is kept, or the new one is complete.",
        "The slot is 0 KB and can’t be loaded.",
        (
            "autosave-quit.log",
            [
                "[10:41:07] autosave: begin slot 1",
                "[10:41:07] app: quit requested",
                "[10:41:07] autosave: handle closed with 0 bytes written",
            ],
        ),
    )
    w.observe(rebinding, b1043, "verified", "Rebound attack, restarted twice. The binding stayed.")
    w.status(rebinding, "Closed")
    w.defect(
        b1043,
        None,
        "Stamina bar overlaps the boss name at 1280×720",
        "Cosmetic",
        "Low",
        "Set 1280×720. Enter the boss arena.",
        "The name and the bar have space between them.",
        "The bar covers the last four letters of the name.",
    )
    duplicate = w.defect(
        b1043,
        None,
        "Autosave icon freezes and the slot is unusable",
        "Critical",
        "High",
        "Quit during autosave. Start the game again.",
        "The slot loads.",
        "The icon freezes and the slot is empty.",
    )
    w.close(
        duplicate,
        "Duplicate",
        "Same truncated save as the earlier report, seen from the menu.",
        truncated,
    )

    w.at(11, "13:20")
    b1044 = w.build(
        1044,
        "Linux",
        "Debug",
        "fix/autosave-atomic-write",
        "03fd96b",
        "Autosave now writes to a temporary file first.",
    )
    w.status(truncated, "Ready for Verification", b1044)
    w.passes(b1044, REQUIRED)
    w.observe(
        truncated,
        b1044,
        "verified",
        "Quit during autosave ten times. The previous save loaded every time.",
    )
    w.status(truncated, "Closed")
    parry = w.defect(
        b1044,
        None,
        "Parry sound plays twice on slow frames",
        "Minor",
        "Medium",
        "Limit the game to 20 fps. Parry the first enemy.",
        "The sound plays once.",
        "The sound plays twice, about 50 ms apart.",
    )
    w.status(parry, "In Progress")
    w.approve(b1044)

    w.at(8, "08:45")
    r1045 = w.build(
        1045, "Windows", "Release", "release/0.9", "b5520ce", "First 0.9 release candidate."
    )
    w.passes(r1045, REQUIRED, notes=False)
    w.record(r1045, "TC-009", "Fail", "Music is back at 100% after a restart.")
    audio = w.defect(
        r1045,
        "TC-009",
        "Audio settings return to 100% after a restart",
        "Minor",
        "Medium",
        "Set music to 40%. Restart. Open Settings.",
        "Music is still at 40%.",
        "Music is at 100%.",
    )
    w.defect(
        r1045,
        None,
        "Frame rate drops when three torches light a room",
        "Major",
        "Medium",
        "Enter the crypt and light all three torches.",
        "The frame rate stays above 55 fps.",
        "It falls to 31 fps until one torch goes out.",
    )
    w.approve(r1045)

    w.at(6, "09:30")
    b1046 = w.build(1046, "Linux", "Debug", "develop", "9ad04f3", "Enemy pathing rewrite.")
    w.passes(b1046, ALL[:5])
    w.record(b1046, "TC-006", "Fail", "Enemies stop moving near the stairs.")
    w.correct(
        b1046,
        "TC-006",
        1,
        "Pass",
        "Pause and resume both work.",
        "Recorded against the wrong check. The stall has nothing to do with pausing.",
    )
    pathing = w.defect(
        b1046,
        None,
        "Enemies stall on the east stairs",
        "Major",
        "High",
        "Lead two enemies up the east stairs in the second arena.",
        "Both enemies follow the player.",
        "They stop on the third step until the player comes back down.",
    )
    w.passes(b1046, ["TC-007", "TC-008", "TC-010"])
    w.approve(b1046)

    w.at(5, "11:15")
    r1046 = w.build(
        1046, "Windows", "Release", "release/0.9", "d27a6f1", "Second 0.9 release candidate."
    )
    w.passes(r1046, ALL[:7])
    w.record(r1046, "TC-008", "Fail", "Crash to desktop when loading a save from 1045.")
    load_crash = w.defect(
        r1046,
        "TC-008",
        "Crash when loading a save made on Build 1045",
        "Critical",
        "High",
        "Save on Build 1045. Copy the slot to Build 1046. Load it.",
        "The save loads, or the game says the version is not supported.",
        "The game closes with no message.",
        (
            "load-1045-slot.log",
            [
                "[11:52:30] load: slot 1, format 8",
                "[11:52:30] load: expected format 9",
                "[11:52:30] fatal: index out of range in arena table",
            ],
        ),
    )
    w.status(load_crash, "In Progress")
    l1046 = w.build(
        1046, "Linux", "Release", "release/0.9", "d27a6f1", "Second 0.9 release candidate."
    )
    w.passes(l1046, REQUIRED)

    w.at(4, "14:00")
    d1046 = w.build(1046, "Windows", "Debug", "develop", "9ad04f3", "Enemy pathing rewrite.")
    w.passes(d1046, REQUIRED)
    w.record(d1046, "TC-009", "Fail", "Same reset as the 1045 release candidate.")
    w.link(audio, d1046, "TC-009", "Music back at 100% after one restart.")
    prompt = w.defect(
        d1046,
        None,
        "Exit prompt ignores the Escape key",
        "Cosmetic",
        "Low",
        "Choose Exit. Press Escape at the prompt.",
        "The prompt closes.",
        "Nothing happens.",
    )
    w.close(
        prompt,
        "As Designed",
        "The prompt asks for an explicit choice so a stray Escape can’t close the game.",
    )
    return {"pathing": pathing}


def _current(w: _Story, past: dict) -> None:
    w.at(2, "09:40")
    b1047 = w.build(1047, "Linux", "Debug", "develop", "a1b2c3d", "Controller regression check.")
    w.status(past["pathing"], "Ready for Verification", b1047)
    w.passes(b1047, ALL[:4], notes=False)
    w.record(b1047, "TC-005", "Fail", "Attack ignored after pause.")
    attack = w.defect(
        b1047,
        "TC-005",
        "Attack is ignored after pausing",
        "Critical",
        "Urgent",
        "Start a session. Attack once. Pause, resume, then attack again.",
        "The second attack lands.",
        "Attack ignored after pause. Movement and dodge still respond.",
        (
            "attack-after-pause.log",
            [
                "[10:06:12] input: attack pressed, state=combat",
                "[10:06:15] game: paused",
                "[10:06:21] game: resumed, input map=menu",
                "[10:06:22] input: attack pressed, no binding in map=menu",
            ],
        ),
    )
    w.record(
        b1047,
        "TC-006",
        "Pass",
        "Pausing works. The fault is in the first attack afterwards.",
    )
    w.record(
        b1047, "TC-007", "Blocked", "Can’t clear an arena to reach the shrine without attacking."
    )

    w.at(2, "15:05")
    d1047 = w.build(1047, "Windows", "Debug", "develop", "a1b2c3d", "Controller regression check.")
    w.status(attack, "In Progress")
    w.defect(
        d1047,
        None,
        "Sword trail stays on screen after a parry",
        "Minor",
        "Medium",
        "Parry the first enemy, then stand still.",
        "The trail fades with the swing.",
        "The trail stays until the next swing.",
    )

    w.at(1, "10:20")
    b1048 = w.build(
        1048,
        "Linux",
        "Debug",
        "fix/input-map-after-pause",
        "4e8d21f",
        "Restores the combat input map when a paused session resumes.",
    )
    w.status(attack, "Ready for Verification", b1048)
    w.record(b1048, "TC-001", "Pass", PASS_NOTES["TC-001"])
    w.record(
        b1048,
        "TC-005",
        "Pass",
        "Attack lands before and after pausing, on keyboard and controller.",
    )
    w.observe(
        attack, b1048, "verified", "Paused and resumed 20 times in combat. Every attack landed."
    )


def _crowd(w: _Story) -> None:
    w.at(1, "16:00")
    build = w.build(
        1049,
        "Linux",
        "Release",
        "feature/SWORD-2291-rebuild-the-arena-streaming-system-without-blocking-the-main-thread"
        "-during-boss-introductions",
        "4e8d21f9c03b7a65d1ee20f8b94c7a3310de58af",
        "Stress data for long names and crowded tables.",
    )
    places = [
        "the crypt",
        "the east stairs",
        "the sand arena",
        "the boss gate",
        "the shrine",
        "the pause menu",
        "the shop",
    ]
    faults = [
        "Torch light flickers in",
        "Footsteps go silent near",
        "Camera clips through a wall in",
        "Enemy health bar stays visible after leaving",
        "Subtitles overlap in",
    ]
    severities = ["Major", "Minor", "Cosmetic", "Minor", "Minor"]
    priorities = ["Urgent", "High", "Medium", "Low"]
    for i in range(46):
        title = f"{faults[i % 5]} {places[i % 7]}"
        if i > 34:
            title += (
                " after loading a save that was made with a controller connected"
                " and then disconnected"
            )
        if i == 5:
            title = (
                "Unbreakable_asset_path_assets/arenas/boss/introduction/"
                "sequence_final_v12_really_final/torch_light_controller.prefab_fails_to_load"
            )
        w.defect(
            build,
            None,
            title,
            "Critical" if i == 3 else severities[i % 5],
            priorities[(i * 3) % 4],
            "Generated for the crowded view.",
            "No visible fault.",
            "Fault is visible.",
        )
    w.record(build, "TC-001", "Pass", "Very long observation. " * 12)


# ------------------------------------------------------------- walkthrough


@dataclass(frozen=True)
class Step:
    title: str
    text: str
    link: str  # endpoint
    values: dict
    action: str
    done: bool | None = None  # None when viewing is the whole step


def guide(snap) -> list[Step]:
    """The flagship story, with progress read from the records themselves."""

    def linux_debug(number):
        return next(
            (
                b
                for b in snap.builds.values()
                if b.number == number and b.target == "Linux Debug" and b.project == "Swordster"
            ),
            None,
        )

    broken, fixed = linux_debug(1047), linux_debug(1048)
    if not broken or not fixed or not any(i.result == "Fail" for i in broken.items):
        return []
    decision = snap.decision(fixed)
    return [
        Step(
            "Find out why 1047 is blocked",
            "A required check failed and a Critical defect is linked to it. The summary "
            "names each reason and links to its evidence.",
            "main.build_detail",
            {"build_id": broken.id, "check": "TC-005"},
            "Open Build 1047",
        ),
        Step(
            "Finish regression on 1048",
            "The fix is verified here, yet sign-off is unavailable: a fix doesn’t stand in for "
            "the checklist. Press P to pass each check; focus moves to the next pending one.",
            "main.build_detail",
            {"build_id": fixed.id},
            "Open Build 1048",
            done=decision.counts.pending == 0 and decision.eligible,
        ),
        Step(
            "Compare the two builds",
            "See the fixed check beside its original failure, and what happened to the defect.",
            "main.compare",
            {"base": broken.id, "target": fixed.id},
            "Compare 1047 and 1048",
        ),
        Step(
            "Sign off 1048",
            "The server evaluates the rules again inside the same transaction. A later result "
            "makes the sign-off out of date without deleting it.",
            "main.build_detail",
            {"build_id": fixed.id, "focus": "signoff"},
            "Go to sign-off",
            done=fixed.signed_off,
        ),
        Step(
            "Check that 1047 is still blocked",
            "Fixing the problem in a later build never rewrites what was found in this one.",
            "main.build_report",
            {"build_id": broken.id},
            "Open the 1047 report",
        ),
    ]
