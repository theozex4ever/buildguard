# Synthetic export

`fake_game.py` is a synthetic stand-in used to test the runner. It is not Swordster, and a Pass recorded with it says nothing about a real game. It needs `python3` on `PATH`.

Its readiness line is `SYNTHETIC GAME: title screen ready`.

| Mode | Behaviour | Expected result |
|---|---|---|
| `healthy` | Prints the readiness line and keeps running | Pass |
| `child` | As above, with a child process | Pass, both processes stopped |
| `stubborn` | As above, ignoring SIGTERM | Pass, both processes killed |
| `log` | Writes the readiness line only to `Saved/game.log` | Pass with `--log-file Saved/game.log` |
| `buffered` | Prints the readiness line without flushing it, as Godot release builds do | Pass |
| `crash` | Exits with code 3 before it is ready | Fail |
| `segfault` | Dies from SIGSEGV before it is ready | Fail |
| `hang` | Runs without ever becoming ready | Fail after the timeout |
| `ready-then-crash` | Prints the readiness line, then exits with code 4 | Fail |
