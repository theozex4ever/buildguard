# Serve reads from one cached snapshot, and extend the frozen interface scope

**Snapshot.** Readiness depends on every check, correction, sign-off and carried defect, so each page needs most of the database. Reading it piecemeal gave each page its own slightly different query. Reads now share one immutable snapshot of the workspace, reused until the newest activity event changes. Rules stay pure functions over that snapshot, and writes never use the cache.

- Every write must append an activity event, or readers keep the old snapshot. A test drives every public write service and fails when a new one is not listed.
- SQLite runs in WAL mode so reading never waits for a save. Writes start with `BEGIN IMMEDIATE` and check the revision inside the transaction.
- The whole workspace must fit in memory. This suits a local tool with hundreds of builds. A shared server with many projects would need per-project snapshots.

**Scope.** Plan v2.0 froze the scope at the M0 interface. The owner then asked for M2 to M8 plus a better interface. These additions are deliberate: command palette, keyboard regression with automatic advance, live updates across tabs, evidence by drop or paste, printable and Markdown build reports, and a guided demo. Everything the plan defers stays deferred, including authentication, custom checklists, analytics and hosting.

**Duplicates.** A report can be closed as Duplicate only when the original is unresolved on every build this report affects, and is Critical if this report is. Otherwise closing a Critical Windows report against a Linux-only original would make the Windows build Ready with nothing verified there. The original keeps speaking for its duplicates afterwards. Its fix can be verified only on a build newer than the last one where any of them saw the problem, and a severity edit is refused when it would leave a Critical duplicate relying on a milder original, or a duplicate's build with no unresolved defect.
