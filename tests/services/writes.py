"""One call of every public write, against a small workspace where each can succeed.

Atomicity and cache tests run over this table. ``test_the_table_covers_every_public_write``
fails when a new service is added without an entry."""

from __future__ import annotations

from types import SimpleNamespace

from app.services import evidence
from tests.services import helpers as h


def workspace() -> SimpleNamespace:
    w = SimpleNamespace(b1047=h.register(1047), b1048=h.register(1048))
    w.signed = h.passing(1047, "Windows")
    h.record(w.b1047, "TC-005", "Fail", "Attack ignored.")
    w.defect = h.report(w.b1047)
    w.dismissed = h.report(w.b1047, "Minor")
    h.close_as(w.dismissed)
    h.approve(w.signed)
    w.ready = h.passing(1047, "Linux", "Release")
    return w


WRITES = {
    "register_build": lambda w: h.register(1049),
    "record_attempt": lambda w: h.record(w.b1047, "TC-005", "Pass"),
    "correct_attempt": lambda w: h.correct(w.b1047),
    "approve": lambda w: h.approve(w.ready),
    "revoke": lambda w: h.revoke(w.signed),
    "file_defect": lambda w: h.report(w.b1048),
    "link_defect": lambda w: h.link(w.defect, w.b1048),
    "set_status": lambda w: h.move(w.defect, "In Progress"),
    "observe_defect": lambda w: h.observe(w.defect, w.b1048),
    "edit_defect": lambda w: h.edit(w.defect, title="Clearer"),
    "disposition_defect": lambda w: h.close_as(w.defect),
    "reopen_defect": lambda w: h.reopen(w.dismissed),
    "attach": lambda w: evidence.attach("run.log", b"ok", defect_key=w.defect),
}
READS = {
    "activity",
    "build_revision",
    "carried_blockers",
    "check_artifact",
    "compare",
    "get_build",
    "get_defect",
    "list_builds",
    "list_defects",
    "next_action",
    "overview",
    "project_names",
    "version",
    "workspace",
}
