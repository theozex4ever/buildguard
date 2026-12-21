<img src="assets/icon.svg" width="64" height="64" alt="">

# BuildGuard

BuildGuard helps game testers track smoke checks, investigate failures and decide whether a build is ready for QA sign-off. The M1 Flask application records one complete decision for a build with persistent storage. The M0 prototype shows the full planned workflow with synthetic Swordster data and runs without installation.

## M1 setup

Requires Linux and Python 3.12. No game files, browser driver or network services are needed.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m flask --app app init-db
python -m flask --app app seed-demo
python -m flask --app app run
```

Open http://127.0.0.1:5000. `make demo` runs the last three commands. `init-db` is safe to repeat. `seed-demo` adds one synthetic build, 1046 Windows Release, and leaves existing records alone. `GET /health` returns `{"status": "ok"}` when the database is reachable and initialized for the current mode.

Data stays in `instance/`, which Git ignores. Demo mode is the default and keeps synthetic records in `instance/buildguard-demo.sqlite`. Set `BUILDGUARD_MODE=local` for real verification records in `instance/buildguard-local.sqlite`. `init-db` stamps each database with its mode. Every request checks that stamp inside its transaction, so the app refuses a database in the other mode or one never initialized (HTTP 503). `seed-demo` writes only to demo databases. `BUILDGUARD_DATABASE=/path/file.sqlite` selects a database file explicitly.

### M1 retest

1. Choose **Register build** and enter Swordster 1047, branch `develop`, commit `a1b2c3d`, Linux, Debug. Readiness is **Pending**.
2. Record TC-005 as **Fail** with “Attack ignored after pause.” Readiness is **Blocked**, the summary names the failed check and sign-off is disabled.
3. Reload. The failure and its note remain. Record **Pass** with “Retested after resetting controller bindings.” Readiness is **Ready**.
4. Sign off. Both attempts stay in the history in order.

The server checks readiness and the page revision again when it records a sign-off. A blocked or stale request returns HTTP 409 and records nothing. Every new attempt advances the revision, so an earlier sign-off no longer counts but stays in the history.

### Checks

```bash
python -m ruff check .
python -m pytest tests/unit         # RULE-01 to RULE-10 release decision combinations
python -m pytest tests/integration  # M1 scenario and server rules against a live loopback server
```

`make check` runs all three. Integration tests start their own server on a free loopback port with a temporary database. Selenium coverage begins in M3. `.github/workflows/ci.yml` runs these checks on pull requests.

## M0 prototype walkthrough

Open [the prototype](prototype/index.html) in a desktop browser. The default workspace shows 1047 blocked and 1048 partway through regression. Press `?` for shortcuts.

To replay from registration, press `.` for **Prototype controls**, select **Before Build 1047**, then choose **Load this data**. **Loading a scenario replaces this prototype’s records and drafts in your browser.** Keep Linux and Debug selected for both builds.

1. Press `N` to register build 1047 on branch `develop`. Fail TC-005 with “Attack ignored after pause.” File a linked Critical defect and check that approval is blocked.
2. Register build 1048. Check that its checklist starts fresh and the unresolved defect still blocks approval.
3. Open the carried defect and mark it ready for verification. Return to 1048 and pass TC-005. Verify the fix on 1048. With eight required checks left, readiness should be **Testing**.
4. Pass the remaining required checks. Compare the builds, sign off on 1048 and confirm that 1047 still shows its original failure.

## Check recovery

On a build, press `.` and enable **Fail the next save**. Record a failure with a note. Check that the note survives reload, then retry. To simulate a stale page, use **Change Build … in another tab** before saving. Refresh and review the changed evidence before retrying.

The prototype keeps data in browser storage when available. It treats higher build numbers on the same project, platform and configuration as later builds for fix verification. All results and sign-offs in this prototype are simulated. The [prototype brief](docs/prototype.md) lists the interaction checks. The [implementation plan](BuildGuard_AGENT_PLAN.md) defines later milestones.

Created in [T3 Code](https://t3.codes).
