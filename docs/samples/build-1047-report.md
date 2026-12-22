> Synthetic sample. BuildGuard generated this report from its demo data. No real game was tested.

# Swordster build 1047, Linux Debug

**Blocked.** 5 of 9 required checks passed.

- Branch: `develop` at `a1b2c3d`
- Registered: 2026-12-20 09:43:00 UTC
- Evidence revision: 8
- QA sign-off: none for this revision

## Blocking sign-off

- SWD-0042 is an unresolved Critical defect
- Required check TC-005 failed
- Required check TC-007 is blocked

## Checks

| Check | Required | Result | Attempts | Note |
|---|---|---|---:|---|
| TC-001 Launch the game without a crash | Yes | Pass | 1 | — |
| TC-002 Reach the main menu | Yes | Pass | 1 | — |
| TC-003 Start a new session | Yes | Pass | 1 | — |
| TC-004 Move the player | Yes | Pass | 1 | — |
| TC-005 Attack before and after pausing | Yes | Fail | 1 | Attack ignored after pause. |
| TC-006 Pause and resume | Yes | Pass | 1 | Pausing works. The fault is in the first attack afterwards. |
| TC-007 Save the session | Yes | Blocked | 1 | Can’t clear an arena to reach the shrine without attacking. |
| TC-008 Load the saved session | Yes | Pending | 0 | — |
| TC-009 Persist audio settings across restart | No | Pending | 0 | — |
| TC-010 Exit gracefully | Yes | Pending | 0 | — |

## Defects on this build

- SWD-0042 Attack is ignored after pausing (Critical, unresolved)

_QA sign-off records an assessment of this build. It doesn’t authorize a release._
