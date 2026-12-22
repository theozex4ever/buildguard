# Verify a local export

`buildguard-runner` launches a registered export, waits for its readiness signal and records the result as TC-001 with its log. It talks to BuildGuard only through the HTTP API and needs only the Python standard library.

The automated tests use [a synthetic script](../examples/fake_export/README.md). They prove how the runner behaves, not that any game starts. [One real Swordster build](#verified-with-a-real-game) has also been launched by hand.

## Steps

1. Start BuildGuard in local mode. Demo mode refuses exports.

   ```bash
   export BUILDGUARD_MODE=local
   python -m flask --app app init-db
   python -m flask --app app run
   ```

2. Register the export folder from another terminal. Note the build ID it prints, which differs from the build number.

   ```bash
   buildguard-runner register /path/to/export --number 1047 --branch develop \
     --platform Linux --configuration Debug
   ```

3. Check the setup without launching or recording anything, then remove `--dry-run`.

   ```bash
   buildguard-runner launch --build 1 --executable Swordster.sh \
     --ready-pattern 'Title screen ready' --dry-run
   ```

The server address defaults to `http://127.0.0.1:5000`. Change it with `--url` or `BUILDGUARD_URL`. `python -m buildguard_runner` is equivalent. `buildguard-runner fingerprint DIR` identifies an export without a server.

To try it without a game, register `examples/fake_export` and launch `fake_game.py` with the pattern `title screen ready`. This records synthetic results, so use a throwaway database (`BUILDGUARD_DATABASE`).

## Choose a readiness signal

Launch the game by hand and find a line it writes every time the title screen is usable, and never earlier. "Engine initialized" appears before most startup failures, so it is a poor signal.

- The pattern is a case-sensitive Python regular expression, searched one line at a time.
- Standard output and standard error are always watched. Add `--log-file` if the game logs to a file. A relative path is inside the export, such as `Saved/Logs/Game.log`; an absolute path is used as given. Lines already in the file before launch are ignored.
- The runner gives the game a pseudo-terminal, because many engines hold output back when it goes to a pipe. If the signal still appears by hand but not through the runner, turn on unbuffered logging or use the log file.
- Pass game options as `--arg=-windowed`, once per argument. Arguments appear in the uploaded log, so never pass secrets.
- Use `--requires-display` if the game needs a desktop session.

## Verified with a real game

On 22 December 2026, a Linux release export of [Swordster](https://github.com/theozex4ever/Swordster) (commit `faf8627`, Godot 4.7.2) was registered and launched in local mode, on a headless `gamescope` display.

| Export | Recorded | Why |
|---|---|---|
| Complete | Pass | Signal after 1.2 s, still running 2 s later |
| `Swordster.pck` removed | Fail | No signal within 30 s. The saved log holds the engine's error: "Is the .pck file missing?" |

Swordster prints nothing when it is ready and has no Linux export preset. The exported copy added both: a preset, and one `print("Arena ready")` after the first drawn frame. The game's own repository was not changed.

The first attempt recorded a Fail for the complete export. Godot release builds hold back `print` output that goes to a pipe, so the runner never saw the signal. That false Fail is why the runner now uses a pseudo-terminal, and `test_signal_from_a_game_that_buffers_its_output` guards it.

This covers startup only. No gameplay check has been recorded against a real export.

## Results

| Result | When |
|---|---|
| Pass | The signal appeared before `--timeout` (30 s) and the game was still running `--settle` (2 s) later |
| Fail | The game exited or crashed before the signal or during the settle period, or the signal never appeared |
| Blocked | It could not be run here: missing or non-executable file, unsupported format, no display, no space for a copy |

| Exit code | Meaning |
|---:|---|
| 0 | Pass recorded |
| 1 | Fail recorded |
| 2 | Usage error, nothing recorded |
| 3 | Blocked recorded |
| 4 | The export does not match its fingerprint. Nothing was launched or recorded |
| 5 | The server refused or did not confirm something. The message says whether the result was recorded |
| 130 | Interrupted. Before submission starts, nothing is recorded |

With `--dry-run`, codes 0 and 3 mean "ready to launch" and "would be Blocked".

## What the runner guarantees

- **The registered files are the files that run.** It checks the export, copies it to the temporary folder, checks the copy and runs that. The copy is deleted afterwards, so files the game writes beside itself never alter the export. Set `TMPDIR` if the default folder is too small.
- **Nothing keeps running.** The game gets its own process group, which receives SIGTERM and, after 3 seconds, SIGKILL. This also happens on Ctrl+C.
- **One run is one attempt.** Each run has an ID in its notes. After a stale revision or a lost answer, the runner reads the build again and looks for that ID. It resubmits once at most, and only if the build still has the same fingerprint.
- **Diagnostics are kept locally first.** `run.json` and `launch.log` are saved in `~/.local/state/buildguard-runner`, or the folder given with `--diagnostics`, before the result is sent. Long output keeps its first 128 KB and last 384 KB.

## Limitations

- Launching works on Linux only. If your system starts `.exe` files through Wine, a Windows export runs that way and uses your Wine folder. Treat that as a Wine result, not a Windows one.
- This is not a sandbox. Run only exports you trust. The game uses your account, so it can read and write its usual save and settings folders.
- A launch script must stay running as long as the game does. If it starts the game in the background and exits, the run fails.
- A process that moves itself to a new session escapes the process group. Wine's background server can do this. Killing the runner itself with SIGKILL also leaves the game running.
- The fingerprint covers file names and contents. It ignores permissions and empty folders, and refuses symbolic links.
- A missing system library looks like an early exit and is recorded as Fail. Read the log before filing a defect.
- A Pass means the game started. Gameplay checks remain manual.
