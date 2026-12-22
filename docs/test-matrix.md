# Test matrix

Each risk is tested once, at the lowest layer that can catch it.

- **Unit tests** cover rule combinations, where every case costs microseconds.
- **Service tests** cover storage: races, rollback, migration, history and which builds a defect affects.
- **API tests** prove the server enforces the rules without the page, and check each response against the OpenAPI document.
- **Browser tests** cover what only a browser can show: focus, drafts, live updates, layout and the whole journey.

IDs come from the [implementation plan](../BuildGuard_AGENT_PLAN.md). Test names carry the ID, so `pytest -k rel_04` runs one case.

## Browser

Every case starts from an empty database and a new browser profile. The test arranges earlier records through the services, then does the step under test in the browser.

| ID | Risk | Starting point | Expected | Test |
|---|---|---|---|---|
| REG-01 | A build can't be registered, or starts with results | No builds | Opens as Pending with ten pending checks | [registration](../tests/ui/test_registration.py) |
| REG-02 | An error loses what was typed | Form without a branch | The branch is refused and the rest is kept | [registration](../tests/ui/test_registration.py) |
| REG-03 | One build recorded twice splits its evidence | 1047 exists | Refused with a link to the existing build | [registration](../tests/ui/test_registration.py) |
| REG-04 | A bad commit makes a build untraceable | Malformed hash | Refused on that field | [registration](../tests/ui/test_registration.py) |
| REG-05 | Platforms get mixed up | 1047 Linux exists | 1047 Windows is a separate build | [registration](../tests/ui/test_registration.py) |
| DASH-01 | Testers can't find a build | Several builds | Search matches number or branch | [dashboard](../tests/ui/test_dashboard.py) |
| DASH-02 | Filters replace each other | Mixed builds | Platform and readiness combine | [dashboard](../tests/ui/test_dashboard.py) |
| DASH-03 | Someone tests an old build | Several builds | The newest registration is first | [dashboard](../tests/ui/test_dashboard.py) |
| DASH-04 | An empty list looks like missing data | Filter with no match | Explains itself and resets | [dashboard](../tests/ui/test_dashboard.py) |
| EXEC-01 | Partial work is lost | Some checks recorded | Results survive a reload | [execution](../tests/ui/test_execution.py) |
| EXEC-02 | Blocked is recorded without a cause | Pending check | A reason is required and shown | [execution](../tests/ui/test_execution.py) |
| EXEC-03 | A failure loses its detail | Pending check | The note stays with the failure | [execution](../tests/ui/test_execution.py) |
| EXEC-04 | A retest hides the failure | Failed check | Both attempts are listed in order | [execution](../tests/ui/test_execution.py) |
| EXEC-05 | A result leaks into another build | Two builds | The other build stays pending | [execution](../tests/ui/test_execution.py) |
| DEF-01 | Reports lose their link to the evidence | Failed check | The report is prefilled and linked | [defects](../tests/ui/test_defects.py) |
| DEF-02 | Vague reports are accepted | Incomplete report | Refused and the text is kept | [defects](../tests/ui/test_defects.py) |
| DEF-03 | A fix clears the build that had the bug | Defect on 1047, fix on 1048 | Only 1048 is cleared | [defects](../tests/ui/test_defects.py) |
| DEF-04 | A returning bug starts a new history | Verified defect | Reopened with its original link | [defects](../tests/ui/test_defects.py) |
| REL-01 | The basic decision is wrong | Failed check, others passed | Blocked, then Ready after a retest, then signed off | [release](../tests/ui/test_release.py) |
| REL-02 | One retest releases an untested build | Another check pending | Testing, sign-off unavailable | [release](../tests/ui/test_release.py) |
| REL-03 | Warnings go unread | Unresolved Minor defect | Sign-off needs an acknowledgement | [release](../tests/ui/test_release.py) |
| REL-04 | An old sign-off covers a new failure | Signed-off build | The sign-off stops counting and stays in history | [release](../tests/ui/test_release.py) |
| API-08 | The API and page disagree | Build created by the API | It appears in the dashboard | [dashboard](../tests/ui/test_dashboard.py) |
| Journey | The parts work but the workflow doesn't | Earlier builds only | 1048 is signed off and 1047 is still Blocked | [journey](../tests/ui/test_journey.py) |

Further browser tests cover keyboard-only regression, drafts, stale saves, live updates, slow search answers, the command palette, evidence upload, corrections, revocation, phone width, browser errors and pages without JavaScript.

## API

| ID | Risk | Expected | Test |
|---|---|---|---|
| API-01 | A created build can't be read back | 201, then the same build | [builds](../tests/api/test_builds.py) |
| API-02 | A refused duplicate leaves records behind | 409 and nothing saved | [builds](../tests/api/test_builds.py) |
| API-03 | Bad input is stored or crashes | 400 or 422 naming the field | [builds](../tests/api/test_builds.py), [requests](../tests/api/test_requests.py) |
| API-04 | A result lands on a missing check | 404 and nothing saved | [verification](../tests/api/test_verification.py) |
| API-05 | A script skips the disabled button | 409 and no sign-off | [verification](../tests/api/test_verification.py) |
| API-06 | Two testers save at once | One success, one conflict, one attempt | [verification](../tests/api/test_verification.py) |
| API-07 | A retried sign-off is recorded twice | 200 with the same record | [verification](../tests/api/test_verification.py) |

## Rules

| ID | Evidence | Readiness |
|---|---|---|
| RULE-01 | Empty checklist | Configuration error |
| RULE-02 | No required checks | Configuration error |
| RULE-03 | Nothing recorded | Pending |
| RULE-04 | Some required checks passed | Testing |
| RULE-05 | A required failure with others pending | Blocked |
| RULE-06 | A required check blocked | Blocked |
| RULE-07 | Every required check passed | Ready |
| RULE-08 | An optional failure or block | Ready with warnings |
| RULE-09 | An optional check pending | Ready |
| RULE-10 | Several attempts | The newest decides |

These are in [`test_release_rules.py`](../tests/unit/test_release_rules.py). The [decision table](../tests/unit/test_decision_table.py) covers wider combinations.

## Other suites

| Suite | Covers |
|---|---|
| [`tests/services`](../tests/services) | Races, rollback, migration both ways, defect standing, snapshot freshness, input limits and query counts |
| [`tests/integration`](../tests/integration) | The M1 retest, every page in every demo scenario, cross-site writes, untrusted hosts, inert evidence and demo isolation |
| [`tests/runner`](../tests/runner) | Fingerprints, launch outcomes, timeouts, cleanup and resubmission, using a synthetic export |
