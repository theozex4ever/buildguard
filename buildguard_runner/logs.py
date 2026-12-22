"""Bounded capture of game output and detection of the readiness signal."""

from __future__ import annotations

import os
import re
import stat
from pathlib import Path

HEAD_BYTES = 128 * 1024
TAIL_BYTES = 384 * 1024
MAX_PENDING_LINE = 64 * 1024
READ_SIZE = 64 * 1024
ANCHOR_BYTES = 1024
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def printable(text: str) -> str:
    text = ANSI_RE.sub("", text)
    return "".join(char if char.isprintable() or char in "\t\n" else "�" for char in text)


class Capture:
    """One output stream: keeps its start and end, and searches every line of it."""

    def __init__(self, label: str, pattern: re.Pattern):
        self.label = label
        self.matched_line: str | None = None
        self._pattern = pattern
        self._head = bytearray()
        self._tail = bytearray()
        self._pending = b""
        self.total = 0

    def feed(self, data: bytes) -> None:
        self.total += len(data)
        room = HEAD_BYTES - len(self._head)
        self._head += data[:room]
        self._tail += data[room:]
        if len(self._tail) > TAIL_BYTES:
            del self._tail[:-TAIL_BYTES]
        if self.matched_line is None:
            *lines, pending = (self._pending + data).split(b"\n")
            self._pending = pending[-MAX_PENDING_LINE:]
            for line in lines:
                self._search(line)

    def idle(self) -> None:
        """Search an unfinished line, once the game has stopped adding to it."""
        if self._pending:
            self._search(self._pending)

    def _search(self, line: bytes) -> None:
        text = ANSI_RE.sub("", line.decode("utf-8", "replace").rstrip("\r"))
        if self.matched_line is None and self._pattern.search(text):
            self.matched_line = printable(text)

    def text(self) -> str:
        dropped = self.total - len(self._head) - len(self._tail)
        if dropped:
            gap = f"\n[... {dropped} bytes left out ...]\n".encode()
            raw = bytes(self._head) + gap + bytes(self._tail)
        else:
            raw = bytes(self._head + self._tail)
        text = ANSI_RE.sub("", raw.decode("utf-8", "replace"))
        return text.replace("\r\n", "\n").replace("\x00", "�")

    def last_lines(self, count: int = 5, width: int = 200) -> list[str]:
        lines = [line.strip() for line in printable(self.text()).splitlines()]
        return [line[:width] for line in lines if line][-count:]


class LogFollower:
    """Reads what a game appends to its own log file.

    Text already present before launch belongs to an earlier run and must never
    count as this run's readiness signal.
    """

    def __init__(self, path: Path, capture: Capture):
        self.path = path
        self.capture = capture
        self._inode: int | None = None
        self._offset = 0
        self._anchor = b""  # the bytes before the offset, to notice a rewritten file
        self._skip_existing()

    def _open(self):
        try:
            # O_NONBLOCK: a pipe at this path must not hang the runner.
            handle = os.fdopen(os.open(self.path, os.O_RDONLY | os.O_NONBLOCK), "rb", buffering=0)
        except OSError:
            return None
        if stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            return handle
        handle.close()
        return None

    def _skip_existing(self) -> None:
        if handle := self._open():
            with handle:
                info = os.fstat(handle.fileno())
                self._inode, self._offset = info.st_ino, info.st_size
                start = max(0, self._offset - ANCHOR_BYTES)
                self._anchor = os.pread(handle.fileno(), self._offset - start, start)

    def _rewritten(self, handle) -> bool:
        info = os.fstat(handle.fileno())
        if info.st_ino != self._inode or info.st_size < self._offset:
            return True
        start = self._offset - len(self._anchor)
        return os.pread(handle.fileno(), len(self._anchor), start) != self._anchor

    def poll(self) -> bool:
        """Read one chunk; return whether there was anything new."""
        handle = self._open()
        if handle is None:
            return False
        with handle:
            if self._rewritten(handle):
                self._inode = os.fstat(handle.fileno()).st_ino
                self._offset, self._anchor = 0, b""
            data = os.pread(handle.fileno(), READ_SIZE, self._offset)
        if not data:
            return False
        self._offset += len(data)
        self._anchor = (self._anchor + data)[-ANCHOR_BYTES:]
        self.capture.feed(data)
        return True
