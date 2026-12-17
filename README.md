<img src="assets/icon.svg" width="64" height="64" alt="">

# BuildGuard

BuildGuard helps game testers track smoke checks, investigate failures and decide whether a build is ready for QA sign-off. The M0 prototype uses synthetic Swordster data. It runs locally without a game export, backend or package installation.

## M0 walkthrough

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
