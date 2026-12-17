# GitHub Issues

Track development tickets and specifications in [theozex4ever/buildguard](https://github.com/theozex4ever/buildguard/issues). Game defects recorded inside BuildGuard stay in the application.

## Conventions

Before filing, verify that `gh repo view --json nameWithOwner` returns `theozex4ever/buildguard`. Specify `--repo theozex4ever/buildguard` if the checkout points elsewhere.

- Publish a ticket with `gh issue create --title "..." --body-file -`, supplying the body on standard input.
- Fetch a ticket with `gh issue view <number> --json number,title,body,labels,comments`.
- List open tickets with `gh issue list --state open`. Filter by `--label` using the [triage labels](triage-labels.md).
- Change triage state with `gh issue edit <number> --remove-label <old> --add-label <new>`.
- Record the resolution with `gh issue comment <number> --body "..."` before running `gh issue close <number>`.

**PRs as a request surface: no.**

## Wayfinding

Use one issue as the map and link individual tickets as sub-issues. Record dependencies using GitHub issue blockers. If those relationships are unavailable, list children in the map and include `Part of #<map>` and any `Blocked by: #<number>` references in each ticket.

Pick the first open, unassigned ticket in map order whose blockers are all closed. Claim it with `gh issue edit <number> --add-assignee @me`. After resolution, add a summary and link under Decisions so far in the map.
