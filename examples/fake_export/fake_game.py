#!/usr/bin/env python3
"""SYNTHETIC stand-in for a game. This is not Swordster and proves nothing about it.

Usage: fake_game.py [MODE] [--delay S], where MODE is one of the names in MODES below.
"""

import argparse
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

MODES = (
    "healthy",
    "crash",
    "segfault",
    "hang",
    "ready-then-crash",
    "child",
    "stubborn",
    "log",
    "buffered",
)
READY = "SYNTHETIC GAME: title screen ready"


def say(text):
    print(text, flush=True)


def run_forever():
    while True:
        time.sleep(1)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", nargs="?", default="healthy", choices=MODES)
    parser.add_argument("--delay", type=float, default=0.0)
    parser.add_argument("--pid-file", type=Path, help="where to write process IDs, for tests")
    options = parser.parse_args()
    mode = options.mode
    pids = [os.getpid()]

    say(f"SYNTHETIC GAME: starting in {mode} mode")
    if mode == "stubborn":
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
    if mode in ("child", "stubborn"):
        # Inherits an ignored SIGTERM, like a helper that will not quit when asked.
        pids.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"]).pid)
    if options.pid_file:
        options.pid_file.write_text("\n".join(map(str, pids)))
    time.sleep(options.delay)

    if mode == "crash":
        print("SYNTHETIC GAME: fatal error, renderer unavailable", file=sys.stderr)
        sys.exit(3)
    if mode == "segfault":
        os.kill(os.getpid(), signal.SIGSEGV)
    if mode == "log":
        Path("Saved").mkdir(exist_ok=True)
        Path("Saved/game.log").write_text(READY + "\n")
    elif mode == "buffered":
        # Like a Godot release build: coloured, and held back unless a terminal is listening.
        print(f"\x1b[1m{READY}\x1b[0m")
    elif mode != "hang":
        say(READY)
    if mode == "ready-then-crash":
        time.sleep(0.1)
        sys.exit(4)
    run_forever()


if __name__ == "__main__":
    main()
