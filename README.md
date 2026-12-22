<img src="assets/icon.svg" width="64" height="64" alt="">

# BuildGuard

[![CI](https://github.com/theozex4ever/buildguard/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/theozex4ever/buildguard/actions/workflows/ci.yml)

**Is this build ready, and how do we know?**

BuildGuard is a QA workspace for game builds. Testers record smoke checks, report defects and verify fixes against specific builds. BuildGuard works out whether a build is ready for QA sign-off, and shows the evidence behind every answer.

![One defect from failure to verified fix and sign-off](docs/images/demo.gif)

*Every record shown is synthetic. [How this was recorded](scripts/record_demo.py).*

## The problem it solves

Spreadsheets lose the details that decide a release. Which build was that tested on? Did anyone verify the fix, or did a developer just say it was done? Was the sign-off given before or after the last failure?

- **A fix is verified against a build.** An unresolved Critical defect carries into every later build on the same platform and configuration until someone tests the fix there. Verifying it on 1048 never clears 1047.
- **A sign-off belongs to its evidence.** Any new result or defect change makes it out of date. It stays in the history.
- **History is append-only.** A retest adds an attempt. Correcting a typo keeps the original and asks why.
- **The server decides.** The page, the API and the command line runner share the same rules, checked inside the same transaction as the write.
- **Two testers can't overwrite each other.** A stale save is refused, shows what changed and keeps the typed note.

## Try it

You need Linux, Python 3.12 and nothing else. There is no build step, no account and no network access at runtime.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
make demo
```

Open http://127.0.0.1:5000 and choose **Start the walkthrough**. It takes about a minute, and ends with ways to try to break it.

| Overview | Build |
|---|---|
| ![Latest builds and what needs attention](docs/images/overview.png) | ![Checklist beside the release decision](docs/images/build.png) |
| **Compare** | **Defect** |
| ![What changed between two builds](docs/images/compare.png) | ![One defect across builds](docs/images/defect.png) |

### Built for repeated work

- Run a regression pass from the keyboard: `U` finds the next pending check, `P` passes it and moves on, `F` opens a note. `?` lists every key.
- `Ctrl K` jumps to any build, defect or action.
- Drop a file or paste a screenshot to attach evidence.
- Notes survive reloads, conflicts and a stopped server.
- Open pages update when someone else records a result.
- Copy a build report as Markdown for a ticket or chat ([sample](docs/samples/build-1047-report.md)).

## How it works

```text
Browser (HTML, htmx)     Scripts (JSON API)     buildguard-runner
         \                      |                      /
          routes.py          api.py  <-----------------
                 \            /
                  app/services      one transaction per write
                       |
                  app/rules.py      pure functions, no I/O
                       |
                     SQLite
```

- [`app/rules.py`](app/rules.py) is the release decision: evidence in, readiness and reasons out.
- [`app/services/`](app/services) holds every write, its validation and its revision check. HTML and JSON handlers only translate.
- [`buildguard_runner/`](buildguard_runner) launches a game export, waits for a readiness signal and records the result as TC-001. See [Verify a local export](docs/runner.md).
- The API reference is at `/api/docs` in the running app. API tests check every response against the [OpenAPI document](app/openapi.py).

The [glossary](GLOSSARY.md) defines the terms. The [decision records](docs/adr) explain the trade-offs, starting with [reads from one snapshot](docs/adr/0007-snapshot-and-scope.md).

## Tests

```bash
make check                        # lint, then every test that needs no browser
make smoke                        # six browser tests
make test-ui BROWSER=firefox      # the full browser suite, in chrome or firefox
```

| Suite | Tests | Covers |
|---|---:|---|
| Unit, services, API, integration, runner | 669 | Rules, storage, races, HTTP contract, security, export launches |
| Browser (Selenium) | 48 | Workflows, keyboard, drafts, conflicts, phone width, no JavaScript |

Last local run, 22 December 2026: 717 passed with Chrome 159 in 2 min 54 s. The browser suite in Firefox 162 passed 46 and skipped 2, which cover Chrome-only features.

The [test matrix](docs/test-matrix.md) links each risk to its test. A failing browser test saves a screenshot, page, console and server log ([sample](docs/samples)). Selenium downloads a driver on first use, and a browser if none is installed.

## Settings

| Variable | Default | Use |
|---|---|---|
| `BUILDGUARD_MODE` | `demo` | `local` keeps real records in a separate database and allows exports |
| `BUILDGUARD_DATABASE` | `instance/buildguard-<mode>.sqlite` | Another database file |
| `BUILDGUARD_HOSTS` | `127.0.0.1,localhost,[::1]` | Host names the server answers to |

`make demo` runs `init-db`, `seed-demo` and `run`. `init-db` is safe to repeat. `seed-demo` fills an empty database and leaves existing records alone. Each database is stamped with its mode, and the app refuses to open one in the other mode.

## Limitations

- **Only startup has been checked on a real game.** One Linux Swordster build was launched [by hand](docs/runner.md#verified-with-a-real-game); the automated tests use a synthetic script. The runner launches on Linux only.
- It is a local tool for one operator. There are no accounts, so records don't say who tested.
- The checklist is fixed in code, and Swordster is the only project configured.
- Hosted CI runs on Linux with Chrome. Firefox runs locally or when the workflow is started by hand.
- QA sign-off records an assessment. It doesn't authorize a release.

## About

Built by Theo Garcia, a tool developer moving into software QA. It was developed with AI assistance: AI agents wrote most of the code and tests under a [written plan](BuildGuard_AGENT_PLAN.md) with recorded decisions and acceptance checks. The original clickable prototype is still in [`prototype/`](prototype/index.html).
