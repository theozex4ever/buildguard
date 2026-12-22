"""Checklist templates and configured projects.

A build snapshots its project's template at registration, so later template
changes never alter older builds.
"""

from __future__ import annotations

from typing import NamedTuple


class Check(NamedTuple):
    code: str
    title: str
    priority: str
    required: bool
    short: str = ""
    steps: str = ""
    expected: str = ""


SWORDSTER = (
    Check(
        "TC-001",
        "Launch the game without a crash",
        "Critical",
        True,
        "Launch",
        "Start the export from a clean folder and wait for the title screen.",
        "The title screen appears and the process keeps running.",
    ),
    Check(
        "TC-002",
        "Reach the main menu",
        "Critical",
        True,
        "Main menu",
        "Press any key on the title screen.",
        "The main menu opens with every option selectable.",
    ),
    Check(
        "TC-003",
        "Start a new session",
        "Critical",
        True,
        "New session",
        "Choose New session from the main menu.",
        "The first arena loads with the player at the gate.",
    ),
    Check(
        "TC-004",
        "Move the player",
        "Critical",
        True,
        "Movement",
        "Move in all four directions with keyboard and controller.",
        "The player follows the input with no drift.",
    ),
    Check(
        "TC-005",
        "Attack before and after pausing",
        "Critical",
        True,
        "Attack after pause",
        "Attack once. Pause, resume, then attack again.",
        "Both attacks land and play their animation.",
    ),
    Check(
        "TC-006",
        "Pause and resume",
        "High",
        True,
        "Pause",
        "Pause during combat, wait ten seconds, then resume.",
        "Enemies, timers and music hold, then continue.",
    ),
    Check(
        "TC-007",
        "Save the session",
        "Critical",
        True,
        "Save",
        "Save at a shrine after clearing one arena.",
        "The save slot shows the new time and arena.",
    ),
    Check(
        "TC-008",
        "Load the saved session",
        "Critical",
        True,
        "Load",
        "Restart the game and load the slot from TC-007.",
        "Position, health and cleared arenas match the save.",
    ),
    Check(
        "TC-009",
        "Persist audio settings across restart",
        "Medium",
        False,
        "Audio settings",
        "Set music to 40%, restart, then open Settings.",
        "Music is still at 40%.",
    ),
    Check(
        "TC-010",
        "Exit gracefully",
        "High",
        True,
        "Exit",
        "Choose Exit from the main menu.",
        "The process ends within five seconds with no error.",
    ),
)

# name -> (permanent defect key prefix, checklist template)
PROJECTS = {"Swordster": ("SWD", SWORDSTER)}
