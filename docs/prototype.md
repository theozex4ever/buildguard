# BuildGuard prototype

## Agreed scope

Use synthetic Swordster builds 1047 and 1048 to walk through the flagship journey in the [design review](design-review.md). Validate the workflow before implementing Flask persistence or Selenium automation.

- Use a desktop-first studio tool layout with compact tables, restrained purple accents and charcoal surfaces. Default to dark and offer light and system settings. Adapt for tablets and keep mobile readable.
- Provide a collapsible sidebar with a project selector, Overview, Builds, Defects, Compare, Activity and Settings.
- Lead Overview with the latest build, its readiness and the next action. Surface Critical defects, builds awaiting verification, builds eligible for approval, recent activity and Register build. Defer analytics.
- Keep checklist execution and history beside a persistent summary of build metadata, progress, blockers, linked defects and sign-off. Pass saves immediately. Fail and Blocked expand required fields. Provide Retest, History, shortcuts and visible save feedback.
- Provide a filterable defect table showing severity, priority, status, origin build, latest observation and last update. Open a dedicated detail view. Defer Kanban.
- Compare differences by default. Group fixed, new and persistent failures, newly blocked checks and untested checks. Show unchanged passes when viewing all. Include defect changes.
- Filter chronological activity by build and event type. Include contextual timelines on build and defect pages.
- Pair state text with grey for Pending, blue for Testing, red for Blocked, amber for Ready with warnings and green for Ready. Show approval separately with a green check and text.

## Proposed visual and interaction details for M0

Use charcoal #181A20, raised surface #22252D, divider #383C48, primary text #F3F4FA, secondary text #B8BDCC and violet #B6A0FF. Try IBM Plex Sans for controls and prose with IBM Plex Mono for hashes and identifiers. Verify contrast in each theme.

Give the checklist the most space. Left-align observations and align result controls across rows. Replace generic metric cards with a summary that links each blocker to its evidence.

```text
Swordster    Build 1048    Linux Debug                  Compare builds
             Checklist                                  Testing
             TC-001  Launch                 Pass         2 of 9 required passed
             TC-002  Main menu              Pending      7 pending · View next
             …                                          QA sign-off unavailable
             TC-005  Attack after pause     Pass         View SWD-0042 verification
```

On a narrow screen, put the summary above the checklist and keep secondary history expandable. Preserve focus and scroll position when evidence opens or a result saves. Use immediate keyboard feedback and short, interruptible pointer transitions. Respect reduced motion.

## Prototype review

- Complete the two-build journey with keyboard alone. Check focus visibility, accessible feedback and shortcut behaviour while typing a note.
- Simulate a failed save and a stale tab. Keep typed observations recoverable and distinguish unsaved edits from recorded results.
- Check that a tester can locate the original failure from the corrected build and explain why sign-off is unavailable after fix verification alone.
- Inspect light, dark and system modes, narrow screens, zoomed text, long branch names, empty results and crowded defect lists.
