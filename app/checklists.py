"""Checklist templates and configured projects.

A build snapshots its project's template at registration, so later template
changes never alter older builds. M1 uses the one-item template; M2 switches
Swordster to the reference checklist.
"""

from typing import NamedTuple


class Check(NamedTuple):
    code: str
    title: str
    priority: str
    required: bool


M1_TEMPLATE = (Check("TC-005", "Attack before and after pausing", "Critical", True),)

# name -> (permanent defect key prefix, checklist template)
PROJECTS = {"Swordster": ("SWD", M1_TEMPLATE)}
