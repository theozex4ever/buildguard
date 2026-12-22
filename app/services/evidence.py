"""Size-limited evidence files kept beside the database.

Contents decide the type, never the file name or the browser's claim. Files are
stored under their SHA-256, outside the static folder, and served as attachments
or inert images. Uploading evidence never changes a release decision.
"""

from __future__ import annotations

import hashlib
import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from flask import current_app
from sqlalchemy import func, select

from app.clock import now
from app.db import reading, transaction
from app.models import Attempt, Build, ChecklistItem, Evidence
from app.services.common import Conflict, NotFound, ValidationError, log, storable
from app.services.defects import get_defect_row

MAX_BYTES = 5 * 1024 * 1024
MAX_FILES = 10
EXTENSIONS = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
TEXT_EXTENSIONS = (".txt", ".log")
ALLOWED = "PNG, JPEG, TXT or LOG"


@dataclass(frozen=True)
class EvidenceView:
    id: int
    filename: str
    media_type: str
    size: int
    sha256: str
    simulated: bool
    created_at: object
    preview: str | None = None  # start of a text file

    @property
    def is_image(self) -> bool:
        return self.media_type.startswith("image/")


def _root() -> Path:
    return Path(current_app.config["EVIDENCE_DIR"])


def _invalid(message: str) -> ValidationError:
    return ValidationError({"file": message})


def _safe_name(filename: str) -> str:
    name = re.split(r"[\\/]", filename or "")[-1]
    name = re.sub(r"[^\w.\- ()]", "_", name).strip(" .")
    stem, extension = os.path.splitext(name)
    return f"{stem[:100]}{extension.lower()}" if stem else ""


def _inspect(filename: str, content: bytes) -> tuple[str, str]:
    name = _safe_name(filename)
    extension = os.path.splitext(name)[1]
    if not name or (extension not in EXTENSIONS and extension not in TEXT_EXTENSIONS):
        raise _invalid(f"Choose a {ALLOWED} file.")
    if not content:
        raise _invalid("The file is empty.")
    if len(content) > MAX_BYTES:
        raise _invalid(f"Use a file of {MAX_BYTES // 1024 // 1024} MB or less.")
    if extension in TEXT_EXTENSIONS:
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise _invalid("The file isn’t UTF-8 text.") from None
        if "\x00" in text:
            raise _invalid("The file isn’t plain text.")
        return name, "text/plain"
    media_type = None
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        media_type = "image/png"
    elif content.startswith(b"\xff\xd8\xff"):
        media_type = "image/jpeg"
    if media_type != EXTENSIONS[extension]:
        raise _invalid(f"The contents don’t match {extension}. Choose a {ALLOWED} file.")
    return name, media_type


def _store(content: bytes) -> str:
    digest = hashlib.sha256(content).hexdigest()
    root = _root()
    root.mkdir(parents=True, exist_ok=True)
    target = root / digest
    if not target.exists():
        fd, temporary = tempfile.mkstemp(dir=root, prefix=".upload-")
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(content)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, target)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise
    return digest


def attach(
    filename: str,
    content: bytes,
    *,
    defect_key: str | None = None,
    attempt: tuple[int, str, int] | None = None,
    simulated: bool = False,
) -> int:
    """Attach a file to a defect, or to an attempt given as (build ID, case code, sequence)."""
    name, media_type = _inspect(filename, content)
    with transaction() as session:
        if defect_key:
            defect = get_defect_row(session, defect_key)
            owner = {"defect_id": defect.id}
            subject = defect_key
            refs = {"defect_id": defect.id, "build_id": defect.origin_build_id}
        else:
            build_id, code, sequence = attempt
            attempt_id = None
            if storable(build_id, sequence):
                attempt_id = session.scalar(
                    select(Attempt.id)
                    .join(ChecklistItem, ChecklistItem.id == Attempt.item_id)
                    .join(Build, Build.id == ChecklistItem.build_id)
                    .where(
                        Build.id == build_id,
                        ChecklistItem.case_code == code,
                        Attempt.sequence == sequence,
                    )
                )
            if attempt_id is None:
                raise NotFound(
                    "attempt-not-found", f"Build {build_id} has no {code} attempt {sequence}."
                )
            owner = {"attempt_id": attempt_id}
            subject = f"{code} attempt {sequence}"
            refs = {"build_id": build_id, "case_code": code}
        column, value = next(iter(owner.items()))
        count = session.scalar(
            select(func.count()).select_from(Evidence).where(getattr(Evidence, column) == value)
        )
        if count >= MAX_FILES:
            raise Conflict("evidence-limit", f"{subject} already has {MAX_FILES} files.")
        record = Evidence(
            filename=name,
            media_type=media_type,
            size=len(content),
            sha256=_store(content),
            simulated=simulated,
            created_at=now(),
            **owner,
        )
        session.add(record)
        log(
            session,
            "defect" if defect_key else "result",
            f"Evidence added to {subject}",
            name,
            **refs,
        )
        session.flush()
        return record.id


def view(record: Evidence, preview: bool = False) -> EvidenceView:
    text = None
    if preview and record.media_type == "text/plain":
        try:
            with (_root() / record.sha256).open("rb") as handle:
                text = handle.read(4000).decode("utf-8", errors="ignore")
        except OSError:
            text = None
    return EvidenceView(
        record.id,
        record.filename,
        record.media_type,
        record.size,
        record.sha256,
        record.simulated,
        record.created_at,
        text,
    )


def for_owner(session, *, defect_id=None, attempt_ids=()) -> dict[int, list[EvidenceView]]:
    """Evidence grouped by defect or attempt ID."""
    column = Evidence.defect_id if defect_id else Evidence.attempt_id
    ids = [defect_id] if defect_id else list(attempt_ids)
    grouped: dict[int, list[EvidenceView]] = {}
    if ids:
        for record in session.scalars(
            select(Evidence).where(column.in_(ids)).order_by(Evidence.id)
        ):
            owner = record.defect_id or record.attempt_id
            grouped.setdefault(owner, []).append(view(record, preview=True))
    return grouped


def open_file(evidence_id: int) -> tuple[EvidenceView, Path]:
    with reading() as session:
        record = session.get(Evidence, evidence_id) if storable(evidence_id) else None
        if record is None:
            raise NotFound("evidence-not-found", f"Evidence {evidence_id} does not exist.")
        found = view(record)
    path = _root() / found.sha256
    if not path.is_file():
        raise NotFound("evidence-missing", f"The stored file for {found.filename} is missing.")
    return found, path
