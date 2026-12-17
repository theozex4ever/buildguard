# BuildGuard design review

## Scope freeze

The [v2.0 plan](../BuildGuard_AGENT_PLAN.md) consolidates the seven rounds and governs implementation. Work on one milestone at a time. Each change must satisfy an agreed acceptance check or remove a demonstrated blocker to that check. Keep optional work deferred unless explicitly requested. Effort estimates are forecasts.

## Round 1

Implementation has not started.

- Present BuildGuard as a polished internal studio tool for a Technical QA / SDET portfolio specializing in games.
- Demonstrate Swordster with two distinct builds. Preserve the original failure when a corrected build arrives.
- Include the [real game launch check](adr/0002-verify-a-real-game-export.md) in the core portfolio.
- Keep [QA sign-off local](adr/0001-local-qa-sign-off.md). Revisit authentication and permissions after the product is ready to showcase.
- Use estimates to forecast personal effort. Use the revised milestone ranges in v2.0 without automatic cutoffs or feature cuts.

## Round 2

- Support multiple projects in the data model. Configure Swordster initially and defer project management screens.
- Register [trusted local exports](adr/0003-local-build-identity.md) with an optional Git commit hash. Identify deliveries by project, build number, platform, configuration and artifact fingerprint.
- Give each build a fresh checklist. Keep the M1 same-build retest and add a separate fix verification workflow using two playable Swordster exports. A tester reproduces a gameplay defect in the first and verifies the correction in the second. The runner checks startup independently.
- Fix verification alone cannot authorize QA sign-off. Every required check must have a current Pass on the new build. Prior results provide comparison evidence only.
- Compare matching case codes within the same project, platform and configuration. Show fixed checks, new failures, unchanged results and untested checks.

### Acceptance example

Build 1047 fails TC-005. On 1048 the tester passes TC-005 while the other eight required Swordster checks are pending. Show Testing, disable approval and reject a direct approval request with HTTP 409. Keep 1047 blocked and its failed attempt visible. Assuming the artifact matches and no unresolved Critical defect applies, once the other eight required checks pass, 1048 is eligible for sign-off even if optional TC-009 is pending.

## Round 3

These decisions supersede the optional defect scope and approval rules in v1.0.

- The required checklist constitutes regression coverage. No separate completion confirmation is needed. Production release decisions remain outside BuildGuard and no role can override a QA blocker.
- [Minimal defect tracking is core](adr/0004-critical-defects.md). Severity is Critical, Major, Minor or Cosmetic. Priority is Urgent, High, Medium or Low. Only severity affects defect-based eligibility.
- With all required checks passing and no independent blocker, an optional Fail or Blocked result yields Ready with warnings. Require explicit acknowledgement and preserve the warnings with the sign-off.
- Each new attempt invalidates current approval, including a repeat optional Pass. Preserve prior approvals. Allow explicit revocation with a mandatory reason and timestamp.
- Correct recording errors by superseding the original attempt with a reason. Preserve both entries and distinguish corrections from retests.
- Recheck the export fingerprint before sign-off and automated execution. On mismatch, block both actions, explain the mismatch and require a new registration for changed files. Retain historical evidence against the original fingerprint.
- Re-estimate core work to include defects, corrections, revocations, acknowledgement and artifact validation.

## Round 4

- Track [project-level defects](adr/0005-project-defects.md) with permanent identifiers such as SWD-0042. Require an originating build and retain observations across builds. Carry unresolved Critical defects forward automatically where platform and configuration apply.
- Support Open, In Progress, Ready for Verification, Verified, Reopened and Closed. A claimed fix remains unverified. Reopen a persistent or recurring problem.
- Allow independent exploratory reports. On failed attempts offer a prefilled report with build, check, observed behaviour and available evidence, or link an existing defect. Never file automatically.
- Support size-limited PNG, JPEG, TXT and LOG evidence with safe local storage. Defer video and external storage.
- Group applicable unresolved defects by severity in the release summary. Critical defects block until verified or legitimately dispositioned. Other unresolved defects require acknowledgement before sign-off.
- Invalidate affected approvals on reports, reopening, resolution, severity changes, new associations and test result corrections. Preserve approval for purely editorial changes.
- Require explanations for Duplicate, As Designed, Cannot Reproduce and Environment Issue. Duplicate requires an original defect link. A Critical report marked Cannot Reproduce remains a blocker.
- Flagship Selenium journey: register 1047, record smoke results including a gameplay failure, create a linked Critical defect and confirm blocked approval. Register 1048, verify the fix, complete regression testing, compare builds and sign off on 1048. Retain independent tests for individual risks.

## Round 5

Start with M0, an interactive prototype using synthetic Swordster data before Flask implementation. See the [prototype brief](prototype.md) for the agreed interface and proposed design details. Use frontend design and interaction reviews during M0 and again when integrating the production templates. Include M0 in the revised estimate.

## Round 6

- Keep Python, Flask, Jinja, SQLAlchemy, pytest and Selenium. Use SQLite with Alembic migrations. Avoid database-specific assumptions where practical. PostgreSQL remains deferred.
- Carry M0 HTML, CSS and JavaScript into reusable Jinja components. Use custom CSS tokens in place of Bootstrap, locally served HTMX for partial updates and small JavaScript modules for shortcuts, theme preferences and local interactions. No frontend build step.
- Keep one Flask application. HTML and REST handlers share services for builds, verification, release decisions, defects, comparisons, evidence and activity. Keep release evaluation pure.
- Document the core REST operations in OpenAPI, including corrections, revocations, defects, comparisons and evidence metadata. Exercise the shared rules through both interfaces.
- Use the [local runner and isolated demo](adr/0006-runner-and-demo.md) for real and synthetic verification respectively.
- Add models, services, routes, api, templates and static under app as needed. Keep buildguard_runner, migrations, scripts and docs at the repository root. Organize tests by unit, integration, API, UI and runner coverage as each becomes relevant.

## Round 7

Retain pytest, Selenium, Chrome smoke coverage, Firefox validation, GitHub Actions and failure evidence. Defer Docker and Allure. Verification on a later build preserves each earlier build’s independent assessment. The consolidated v2.0 plan closes the design review. Implementation starts separately at M0.
