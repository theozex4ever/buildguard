# BuildGuard | Game build verification and Selenium automation

**Plan v2.0 · Theo Garcia · Scope frozen · M1 decision verified locally**

BuildGuard is a local game QA tool for a single operator. A reviewer can reproduce the two-build workflow with synthetic Swordster data. A tester with trusted exports can verify startup automatically and record gameplay observations manually. QA sign-off records an assessment of one build. It cannot authorize deployment or establish the operator's identity.

This plan replaces v1.0. See the [glossary](GLOSSARY.md), [decision history](docs/design-review.md) and [M0 brief](docs/prototype.md). All case descriptions are synthetic examples.

## 1. Execution boundary

Planning is complete. On an implementation request, start with M0 only unless the user specifies another boundary. Inspect the repository, instructions and existing changes. List the milestone checks and smallest likely file set before editing. Reuse working components, test the main journey early and update the handoff at each stop.

- Work on one milestone at a time. Each change must satisfy an agreed check or remove a demonstrated prerequisite. Preserve failing evidence. Never weaken assertions, retry indiscriminately or silently skip a browser.
- Stop at the requested boundary. For a blocked check, record the command, observed cause and recovery step. Keep the milestone open until evidence is reproducible. Mark unavailable hosted checks unverified.
- No additions without explicit scope change. Defer authentication, permissions, project management screens, custom checklist editing, Kanban, video uploads, external storage, PostgreSQL, Docker, Allure, cloud hosting, analytics, notifications, Jira, AI triage and additional game automation. Publishing, infrastructure changes and production release decisions are outside this assignment.

## 2. Milestones and evidence

These are planning ranges for hands-on, AI-assisted work, including tests and handoff. They assume usable exports, a detectable startup signal and a Linux browser environment. Game development, waiting for exports and exceptional environment debugging are excluded. Reforecast from actual effort after each milestone. Hours are not deadlines.

| ID | Hours | Deliverable | Evidence to close |
|---|---:|---|---|
| M0 | 8–12 | Interactive synthetic prototype | Walk the flagship journey, review responsive themes, keyboard use and recovery states against the prototype brief. Keep reusable HTML, CSS and JS. |
| M1 | 6–9 | One complete decision | Start with a failing rule test. Add packaging, app factory, health, migrations, isolated demo storage, registration, TC-005, attempts and sign-off. Run the scenario below twice, direct rejection test, Ruff and minimal PR checks. Document setup. |
| M2 | 8–12 | Persistent verification workspace | Integrate M0 templates, full checklist, overview, build list and filters. Verify validation, reload, isolation, warnings, corrections, approval invalidation and revocation. |
| M3 | 4–6 | Selenium infrastructure | Independent fixtures and page objects, explicit waits, clean teardown and a labelled failure capture followed by a passing rerun. |
| M4 | 12–18 | Defects, comparison and activity | Complete the flagship Chrome journey and independent regression checks. Verify dispositions, evidence validation, carry-forward, historical accuracy and warnings. |
| M5 | 8–12 | Shared API and OpenAPI | Verify parity with UI, rule combinations, conflicts, rollback, repeat approvals and browser visibility of API-created records. |
| M6 | 5–8 | CI and reporting | Run smoke and regression commands, inspect failure artifacts, verify failure propagation and record Firefox results. |
| M7 | 8–14 | Local export verification | Verify fingerprints and demo isolation. Record two playable exports, real startup success, controlled launch failure and manual gameplay fix verification. |
| M8 | 4–6 | Portfolio readiness | Clean checkout walkthrough, demo, matrix, evidence and limitations reviewed against section 7. |

**Total estimate: 63–97 hours.** M7 and M8 exchange their v1.0 roles so the showcase follows real verification. M0–M6 use isolated synthetic data. Reserve claims about actual game behaviour for M7 evidence.

### Flagship journey

1. Register Swordster 1047. Record a gameplay failure on TC-005, file a linked Critical defect and prove that approval fails in the UI and on the server.
2. Register corrected 1048. Confirm a fresh checklist and the applicable unresolved blocker. A claimed fix leaves approval blocked.
3. Pass TC-005 and explicitly verify the defect on 1048. With the other eight required checks pending, expect Testing and HTTP 409 on approval. A passing check alone cannot resolve the defect.
4. Complete the required regression checklist. Compare both builds. Approve 1048, reload and verify that 1047 retains its failure and remains blocked. Exercise this in Selenium with synthetic observations. Repeat with human gameplay observations in local verification.

### M1 same-build retest

1. In a fresh browser register Swordster build 1047, Linux, develop, Debug, commit a1b2c3d. Expect Pending.
2. Record TC-005 as Fail with the note “Attack ignored after pause.” Expect Blocked, a visible reason and disabled approval.
3. Attempt approval directly against the server at the current revision. Expect HTTP 409 and no approval record.
4. Reload. Confirm the failure and note remain. Record Pass with “Retested after resetting controller bindings.” Expect Ready.
5. Approve once. Reload and verify the sign-off, both attempts in order and exactly one current passing result.
6. Run the same test again with fresh fixtures. It must pass without relying on the prior run.

In M2, pass every other required item before step 4. Add a separate test where another required item remains pending after the retest. Expect Testing. If the executable changes, register a new build and retain the original failure on the old build.

## 3. Product and data contract

Follow the [prototype brief](docs/prototype.md) for navigation, presentation and interaction checks. Use frontend design and interaction reviews at M0 and template integration. Preserve typed notes on errors, keyboard focus, non-colour status cues and reduced motion preferences.

- Overview prioritizes actionable builds and defects. Builds shows number, project, branch, platform, current counts, readiness and sign-off. Search by number or branch, filter by platform and readiness, order newest first with ID tie-breaker. Include empty and no-match states.
- Registration retains valid input on errors and links to the created build. Support multiple projects in storage with only Swordster configured.
- Show notes, UTC times, required flags, history and reasons beside the checklist. Allow immediate Pass with optional notes. Require reasons for Fail and Blocked. A failure is observed incorrect behaviour. Blocked means unable to execute. Pending means no attempt.
- Compare matching case codes within one project, platform and configuration. A change from Fail to Pass describes the check. Defect verification has its own evidence. Keep the original observations accessible.

### Reference checklist for M2

| ID | Check | Priority | Required |
|---|---|---|---|
| TC-001 | Launch the game without a crash | Critical | Yes |
| TC-002 | Reach the main menu | Critical | Yes |
| TC-003 | Start a new session | Critical | Yes |
| TC-004 | Move the player | Critical | Yes |
| TC-005 | Attack before and after pausing | Critical | Yes |
| TC-006 | Pause and resume | High | Yes |
| TC-007 | Save the session | Critical | Yes |
| TC-008 | Load the saved session | Critical | Yes |
| TC-009 | Persist audio settings across restart | Medium | No |
| TC-010 | Exit gracefully | High | Yes |

Assign required explicitly. Snapshot the checklist at registration so future template changes preserve older builds. Keep the M1 one-item template available as a test fixture.

### Storage and validation

| Entity | Minimum fields and constraints |
|---|---|
| Build | Integer ID, project, positive number, branch, optional commit, platform, configuration, optional release notes, created_at UTC, revision initially 0. Unique project + number + platform + configuration. Attach directory and fingerprint for local exports. |
| Checklist item | Build ID, case code, title, priority, required flag. Unique build + code. |
| Attempt | Item ID, sequence, result, notes, recorded_at UTC. Unique item + sequence. Append only. |
| Approval | Build ID, approved revision, approved_at UTC, acknowledged warning snapshot. Unique build + revision. Retain revocation reason and time. |
| Defect | Permanent project key, originating build, optional attempt, title, steps, expected, actual, severity, priority, status, applicable builds and observation history. |

Trim text. Require project and branch. Normalize supplied commits to lowercase and validate 7–40 hexadecimal characters. Accept Windows or Linux and Debug or Release. Reject blank required fields and unsupported values. Escape templates and parameterize queries. Keep generated databases, reports, private exports and evidence out of Git.

Create build and checklist atomically. Count the highest sequence per item with any applicable correction. Append corrections with mandatory reasons, preserving superseded evidence without inventing another execution. Retesting creates a new attempt. Never inherit passing results.

### Defects and evidence

- Track [project-level defects](docs/adr/0005-project-defects.md) with permanent identifiers such as SWD-0042. Require an originating build and retain observations across builds. Carry unresolved Critical defects forward automatically where platform and configuration apply.
- Support Open, In Progress, Ready for Verification, Verified, Reopened and Closed. A claimed fix remains unverified. Reopen a persistent or recurring problem.
- Allow independent exploratory reports. On failed attempts offer a prefilled report with build, check, observed behaviour and available evidence, or link an existing defect. Never file automatically.
- Support size-limited PNG, JPEG, TXT and LOG evidence with safe local storage. Defer video and external storage.
- Group applicable unresolved defects by severity in the release summary. Critical defects block until verified or legitimately dispositioned. Other unresolved defects require acknowledgement before sign-off.
- Invalidate affected approvals on reports, reopening, resolution, severity changes, new associations and test result corrections. Preserve approval for purely editorial changes.
- Require explanations for Duplicate, As Designed, Cannot Reproduce and Environment Issue. Duplicate requires an original defect link. A Critical report marked Cannot Reproduce remains a blocker.

Severity measures impact (Critical, Major, Minor, Cosmetic). Priority measures urgency (Urgent, High, Medium, Low) and cannot change eligibility. Record verification against a specific build. A fix verified on 1048 cannot clear 1047, even if the project issue is subsequently closed. Test this independently with an exploratory defect and all checks passing so a failed checklist item cannot mask a history bug.

### Release decision

Evaluate current evidence in one pure function. Return readiness and all applicable reasons. The first matching row determines readiness.

| Condition | Readiness | QA sign-off |
|---|---|---|
| Empty checklist or no required checks | Configuration error | Disabled |
| Applicable unresolved Critical defect or current required Fail or Blocked | Blocked | Disabled |
| No attempts | Pending | Disabled |
| Any required item pending | Testing | Disabled |
| All required pass with optional Fail or Blocked or unresolved non-Critical defects | Ready with warnings | Require explicit acknowledgement of current warnings |
| All required pass without warnings, including optional Pending | Ready | Eligible |

Re-evaluate on the server inside the approval transaction. For local exports also require a matching artifact before approval. Never allow overrides. Keep approval separate from readiness.

Use conditional revision writes. Atomically advance affected build revisions on attempts (even repeated Pass), corrections, material defect changes and explicit revocation. Preserve old sign-offs. Revocation requires a reason and timestamp. Only an unrevoked matching revision is current. Repeating approval of that revision returns the same record. A stale write returns HTTP 409 without partial changes. A stale tab must refresh before resubmitting.

## 4. Engineering contract

Use Python 3.12, pytest, Selenium WebDriver, Requests, Ruff and GitHub Actions. Pin the dependency set after a successful clean installation. Serve frontend assets locally without a build system.

- Keep Python, Flask, Jinja, SQLAlchemy, pytest and Selenium. Use SQLite with Alembic migrations. Avoid database-specific assumptions where practical. PostgreSQL remains deferred.
- Carry M0 HTML, CSS and JavaScript into reusable Jinja components. Use custom CSS tokens in place of Bootstrap, locally served HTMX for partial updates and small JavaScript modules for shortcuts, theme preferences and local interactions. No frontend build step.
- Keep one Flask application. HTML and REST handlers share services for builds, verification, release decisions, defects, comparisons, evidence and activity. Keep release evaluation pure.
- Document the core REST operations in OpenAPI, including corrections, revocations, defects, comparisons and evidence metadata. Exercise the shared rules through both interfaces.
- Use the [local runner and isolated demo](docs/adr/0006-runner-and-demo.md) for real and synthetic verification respectively. Keep demo records separate from local records. Label all simulated evidence and require no game files in demo mode.
- Add models, services, routes, api, templates and static under app as needed. Keep buildguard_runner, migrations, scripts and docs at the repository root. Organize tests by unit, integration, API, UI and runner coverage as each becomes relevant.

### Target command contract

These commands are implementation requirements. Verify them before documenting them as working. Assume Linux, Python 3.12, Chrome and a compatible WebDriver available locally. Document browser installation and any first-run driver download. Firefox is required for the manual matrix.

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[test]'
python -m flask --app app init-db
python -m flask --app app seed-demo
python -m flask --app app run
~~~

Make init-db safe to repeat. Seed only synthetic records and preserve existing user data. Provide one local demo command such as make demo after dependency setup. Tests must start their own server on an available loopback port.

~~~bash
python -m ruff check .
python -m pytest tests/unit
python -m pytest tests/api
python -m pytest tests/ui -m smoke --browser chrome
python -m pytest tests/ui --browser chrome
python -m pytest tests/ui --browser firefox --headed
~~~

Implement browser and headed options in pytest configuration. Default to headless Chrome. Register smoke and regression markers. Stage commands alongside their milestones.

### HTTP contract

M1 may use HTML forms with POST and redirect after success. Use GET /health for readiness. Add the JSON endpoints in M5. IDs below are database IDs except case_code.

| Method and path | Expected behaviour |
|---|---|
| POST /api/builds | 201 with ID, revision and initial readiness. Duplicate returns 409 |
| GET /api/builds | 200 with current counts and dashboard filters |
| GET /api/builds/{id} | 200 with items, attempts, readiness, reasons and current approval |
| POST /api/builds/{id}/items/{case_code}/attempts | 201 with updated revision and readiness |
| POST /api/builds/{id}/approvals | 201 on first approval, 200 on repeat, 409 if stale or ineligible |

Include the current revision on attempts and approvals, plus explicit acknowledgement when warnings apply. Document defect operations, corrections, revocation, comparison and evidence metadata alongside these endpoints in OpenAPI.

Example demo registration follows.

~~~json
{
  "project": "Swordster",
  "build_number": 1047,
  "branch": "develop",
  "commit_hash": "a1b2c3d",
  "platform": "Linux",
  "configuration": "Debug",
  "release_notes": "Controller regression check"
}
~~~

Example attempt body follows.

~~~json
{"revision": 0, "result": "Fail", "notes": "Attack ignored after pause"}
~~~

Return 400 for malformed JSON, 422 for invalid fields and 404 for unknown resources. Use a stable error code and readable message. Reject cross-build item references. Roll back partial writes. After a lost response, read the latest revision before resubmitting.

## 5. Test strategy

Count distinct risks once across browsers. Preserve the baseline IDs and extend the matrix only for agreed acceptance checks.

| IDs | Layer | Cases in ID order |
|---|---|---|
| REG-01 to 05 | UI | Valid registration, missing field, duplicate, malformed hash, same number on another platform |
| DASH-01 to 04 | UI | Search, combined filters, newest-first ordering, no matches and reset |
| EXEC-01 to 05 | UI | Partial reload, blocked reason, failure note, retest history, isolation between builds |
| DEF-01 to 04 | UI | Create from failure, reject incomplete report, verify, reopen with original link |
| REL-01 to 04 | UI | M1 journey, incomplete retest, warning approval, new failure invalidates sign-off |
| API-01 to 08 | API | Create and read, duplicate rollback, invalid payload, missing case, blocked approval, simultaneous edits, repeat approval, API-created build visible in dashboard via Selenium |
| RULE-01 to 10 | Unit | Empty checklist, zero required, untouched, partial, failure before pending, required blocked, all pass, optional failure or block, optional pending, newest attempt wins |

For API-06, submit two different results against the same revision using independent clients. Expect one success, one conflict and one new attempt. Run API-08 in the browser job because it needs Selenium. Check malformed JSON and invalid field cases with parameterization. Give each case a risk, precondition, expected result and implementation link in the final matrix.

### Selenium conventions

- Keep browser mechanics in DashboardPage, BuildPage and DefectPage. Keep business assertions in tests. Extract a base page only for shared behaviour.
- Use stable IDs or data-testid attributes. Locate rows by case code. Use explicit waits for a revision change or saved result. Avoid fixed sleeps and positional selectors.
- Provide function-scoped browser and database fixtures. Use a temporary SQLite file shared by the test server and setup code. Wait for health, then quit the driver and stop the server even on failure.
- Create setup data through services or the API unless the test covers registration. Exercise the operation under test through the browser. Test real persistence after reload.
- On failure, capture evidence before browser teardown. Use distinct paths per test and browser. Preserve the original failure if evidence collection also fails.

Verify the screenshot hook with a controlled local assertion failure. Restore the assertion, rerun and retain a labelled example. Add independent coverage for corrections, revocation and reapproval, warning acknowledgement, defect applicability and dispositions, evidence limits, comparison, activity, demo isolation and changed artifacts. Include integration and runner tests in the non-browser checks as they become available. CI uses synthetic fixtures.

## 6. CI and cost control

| Trigger | Checks |
|---|---|
| Pull request | Ruff, unit, API without browser, Chrome smoke |
| Push to main | Ruff, unit, API and full Chrome regression including API-08 |
| Manual dispatch | Full Chrome and Firefox matrix |
| Local | Any selection, headed debugging available |

Start M1 with the checks that exist. Use standard Linux runners, read-only repository permissions, cancellation of superseded branch runs, 10-minute smoke and 20-minute regression job timeouts. Keep failure artifacts for three days. Avoid scheduled runs and duplicate push/PR runs. A workflow cannot guarantee a zero bill. Respect the owner's existing spending settings. If hosted runs are unavailable, record local evidence and mark hosted CI unverified.

Capture screenshot, HTML, URL, browser logs where supported, traceback, expected versus actual and duration. Emit JUnit XML. Upload available failure evidence even when pytest exits nonzero. Keep reports free of credentials and personal data. Confirm a failed test makes the job fail.

## 7. Portfolio release checklist

- [ ] A clean checkout can run the demo and automated suite using the documented prerequisites.
- [ ] README opens with the problem, a short silent demo GIF, a real CI badge when available and a dashboard screenshot.
- [ ] Demo shows registration, blocked release, preserved failure, passing retest and sign-off. Include a second build to show isolation.
- [ ] Test matrix links to scenarios. Include a sample defect and failure artifact, labelled synthetic where applicable.
- [ ] Explain why browser tests cover workflows, API tests enforce server behaviour and unit tests cover rule combinations.
- [ ] Record tested browser versions, real pass/fail counts, limitations, deferred items and an accurate AI-assisted development disclosure.
- [ ] Check for generated files, secrets, private build data and stale claims before publication.
- [ ] Show defect verification, comparison and independent approval outcomes. Distinguish synthetic Selenium evidence from real launch diagnostics and manual gameplay findings.

## 8. Real Swordster verification (M7)

Use complete trusted local exports outside the repository. No game source is required. Register via the API and record a deterministic SHA-256 fingerprint covering the exported game files. Identify the exact build by its API ID. Recheck before automated execution and sign-off. Refuse changed contents, show the mismatch and require new registration. Preserve prior evidence. Keep runner diagnostics outside the fingerprinted files.

Run the local CLI separately from Flask. Launch with a timeout and require a deterministic observable startup signal agreed for the supplied export. Process creation alone cannot pass. Capture logs and exit status and post the result to TC-001 using the correct revision. Record unavailable runner prerequisites as Blocked. Demonstrate a healthy launch and a controlled failure, independently of the two playable gameplay builds. If exports or a reliable signal are unavailable, mark real verification unverified.

## 9. Handoff

Update at each stopping point with observed outcomes only. Inspect changes and rerun the last relevant check before resuming.

~~~yaml
milestone: M1
status: complete (hosted CI unverified)
completed_checks:
  - "Release-rule test written first and failing (ModuleNotFoundError: app.rules) before app/rules.py existed; RULE-01 to RULE-10 now pass"
  - "M1 same-build retest passes against a live loopback server: Pending, Blocked with reason and disabled sign-off, direct approval 409 with no record, failure and note persisted after reload, Ready, one sign-off, attempts Fail then Pass"
  - "Scenario run twice in separate pytest processes with fresh database, server and client: both passed"
  - "Direct rejection: pending, blocked and stale-revision approvals return 409 and create no approval"
  - "Repeat approval of one revision returns the same record; a later attempt (even a repeat Pass) supersedes the sign-off and keeps it in history"
  - "Two simultaneous attempts against one revision: one 303, one 409, one stored attempt"
  - "Registration keeps valid input on 422, rejects malformed commits and unsupported values, returns 409 on duplicates and accepts the same number on another platform"
  - "init-db repeatable and preserves records; seed-demo idempotent, refuses local databases; demo database refused in local mode"
  - "Review fixes (GPT-6.2 Sol): mode stamp checked inside every transaction, so a running demo instance gets 503 after its file is initialized as local; non-ASCII and out-of-range build numbers return 422 with input retained; rejection tests count stored approval rows. New tests failed against the previous app code"
  - "Clean copy of tracked files: venv, pip install -e '.[test]', init-db, seed-demo and flask run served /health and the seeded build; make demo verified"
changed_files: [.gitignore, pyproject.toml, alembic.ini, Makefile, app/, migrations/, tests/, .github/workflows/ci.yml, README.md, BuildGuard_AGENT_PLAN.md]
commands_and_results:
  - "python -m ruff check . -> All checks passed"
  - "python -m pytest tests/unit -> 17 passed"
  - "python -m pytest tests/integration -> 27 passed"
  - "python -m pytest tests/integration/test_m1_retest.py (run twice) -> 1 passed, 1 passed"
evidence_paths: [tests/unit/test_release_rules.py, tests/integration/test_m1_retest.py, tests/integration/test_decision_server.py]
blocked_checks:
  - "Hosted PR workflow not run: changes not pushed. Recovery: open a PR and confirm the CI job passes"
decisions:
  - "M1 scenario uses Requests against a real server as the fresh client; Selenium page objects arrive in M3 with Chrome (not installed on this machine)"
  - "Demo and local data use separate SQLite files stamped with their mode at init-db"
  - "Swordster uses the one-item TC-005 template in M1; the reference checklist replaces it in M2"
  - "Flash messages use a per-installation secret in instance/secret_key"
deferred_items: [M0 template integration, full checklist, overview and filters, corrections, revocation, defects, JSON API, Selenium, real exports]
next_action: "On M2 authorization, rerun ruff and pytest, then integrate the M0 templates and switch Swordster to the reference checklist with a test for retest while another required item is pending."
~~~
