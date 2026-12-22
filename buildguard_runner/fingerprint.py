"""Deterministic SHA-256 fingerprint of an exported game directory (ADR 0003).

The digest covers every regular file's relative path, size and contents in sorted
order. Timestamps, permissions and location are ignored, so an untouched copy of
the export has the same fingerprint. Empty folders are not
counted. Symbolic links are refused because their targets sit outside what was
fingerprinted.
"""

from __future__ import annotations

import hashlib
import os
import stat
from dataclasses import dataclass
from pathlib import Path


class FingerprintError(Exception):
    """The export can't be identified. The message is safe to show a tester."""


@dataclass(frozen=True)
class Fingerprint:
    root: str
    sha256: str
    files: int
    bytes: int


def _walk(root: Path):
    def fail(error: OSError):
        raise FingerprintError(f"Can’t read {error.filename}: {error.strerror}.")

    for folder, folders, names in os.walk(root, onerror=fail):
        for name in folders + names:
            path = Path(folder, name)
            try:
                mode = path.lstat().st_mode
            except OSError as exc:
                fail(exc)
            if stat.S_ISLNK(mode):
                raise FingerprintError(
                    f"{path.relative_to(root)} is a symbolic link. Exports must be self-contained."
                )
            if not stat.S_ISDIR(mode) and not stat.S_ISREG(mode):
                raise FingerprintError(f"{path.relative_to(root)} is not a regular file.")
        for name in names:
            yield Path(folder, name)


def fingerprint(directory: str | os.PathLike) -> Fingerprint:
    try:
        root = Path(directory).expanduser()
    except RuntimeError as exc:
        raise FingerprintError("Use the full path of the export folder.") from exc
    if not root.is_absolute():
        raise FingerprintError("Use the full path of the export folder.")
    if not root.is_dir():
        raise FingerprintError(f"{root} is not a folder.")
    root = root.resolve()
    entries = sorted((path.relative_to(root).as_posix(), path) for path in _walk(root))
    if not entries:
        raise FingerprintError(f"{root} has no files.")
    digest = hashlib.sha256(b"buildguard-export-v1\n")
    total = 0
    for name, path in entries:
        try:
            with path.open("rb") as handle:
                contents = hashlib.file_digest(handle, "sha256").hexdigest()
                size = os.fstat(handle.fileno()).st_size
        except OSError as exc:
            raise FingerprintError(f"Can’t read {name}: {exc.strerror}.") from exc
        total += size
        # Length-prefixed so no file name can imitate another entry.
        encoded = os.fsencode(name)
        digest.update(b"%d:%s %d %s\n" % (len(encoded), encoded, size, contents.encode()))
    return Fingerprint(str(root), digest.hexdigest(), len(entries), total)
