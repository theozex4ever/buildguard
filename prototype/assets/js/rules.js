/* BuildGuard release rules.
 * Pure functions only: no DOM, storage or clock. The plan's release decision
 * table lives in evaluate(), so the M1 Python service can mirror it directly. */
(function (root) {
  'use strict';
  const BG = (root.BG = root.BG || {});

  const RESULTS = ['Pass', 'Fail', 'Blocked'];
  const PLATFORMS = ['Linux', 'Windows'];
  const CONFIGURATIONS = ['Debug', 'Release'];
  const SEVERITIES = ['Critical', 'Major', 'Minor', 'Cosmetic'];
  const PRIORITIES = ['Urgent', 'High', 'Medium', 'Low'];
  const STATUSES = ['Open', 'In Progress', 'Ready for Verification', 'Verified', 'Reopened', 'Closed'];
  const READINESS = ['Pending', 'Testing', 'Blocked', 'Ready with warnings', 'Ready'];

  /* A correction supersedes the recorded outcome without adding an execution. */
  function effective(attempt) {
    const corrections = attempt.corrections || [];
    const last = corrections[corrections.length - 1];
    return {
      seq: attempt.seq,
      result: last ? last.result : attempt.result,
      notes: last ? last.notes : attempt.notes,
      at: attempt.at,
      corrected: Boolean(last),
    };
  }

  function current(item) {
    if (!item.attempts.length) return null;
    return effective(item.attempts[item.attempts.length - 1]);
  }

  function resultOf(item) {
    const attempt = current(item);
    return attempt ? attempt.result : 'Pending';
  }

  function sameTarget(a, b) {
    return a.project === b.project && a.platform === b.platform && a.configuration === b.configuration;
  }

  function isDispositioned(defect) {
    if (!defect.disposition) return false;
    // A Critical report that nobody can reproduce is still a blocker.
    return !(defect.disposition.kind === 'Cannot Reproduce' && defect.severity === 'Critical');
  }

  /* How one defect stands on one build, or null when it does not apply.
   * Only evidence from this build or earlier comparable builds counts, so a
   * fix verified on 1048 never clears 1047. */
  function standing(defect, build, builds) {
    const byId = new Map(builds.map((b) => [b.id, b]));
    const seen = defect.observations
      .map((o, index) => ({ ...o, index, build: byId.get(o.buildId) }))
      .filter((o) => o.build && sameTarget(o.build, build) && o.build.number <= build.number)
      .sort((a, b) => a.build.number - b.build.number || a.index - b.index);
    if (!seen.length) return null;

    const onBuild = seen.some((o) => o.buildId === build.id);
    const latest = seen[seen.length - 1];
    const carried = !onBuild;
    if (carried && (defect.severity !== 'Critical' || latest.outcome === 'verified')) return null;

    const dispositioned = isDispositioned(defect);
    if (carried && dispositioned) return null;
    return {
      carried,
      latest,
      from: latest.build,
      dispositioned,
      unresolved: !dispositioned && latest.outcome !== 'verified',
    };
  }

  function defectsOn(build, db) {
    return db.defects
      .map((defect) => ({ defect, standing: standing(defect, build, db.builds) }))
      .filter((entry) => entry.standing)
      .sort(
        (a, b) =>
          Number(b.standing.unresolved) - Number(a.standing.unresolved) ||
          SEVERITIES.indexOf(a.defect.severity) - SEVERITIES.indexOf(b.defect.severity) ||
          a.defect.id.localeCompare(b.defect.id)
      );
  }

  /* Returns readiness plus every applicable reason. First matching row wins. */
  function evaluate(build, db) {
    const items = build.items;
    const required = items.filter((i) => i.required);
    const pick = (list, result) => list.filter((i) => resultOf(i) === result);
    const optional = items.filter((i) => !i.required);

    const defects = defectsOn(build, db);
    const unresolved = defects.filter((d) => d.standing.unresolved);
    const critical = unresolved.filter((d) => d.defect.severity === 'Critical');
    const otherDefects = unresolved.filter((d) => d.defect.severity !== 'Critical');

    const counts = {
      required: required.length,
      passed: pick(required, 'Pass').length,
      failed: pick(required, 'Fail').length,
      blocked: pick(required, 'Blocked').length,
      pending: pick(required, 'Pending').length,
    };

    const blockers = [
      ...critical.map((d) => ({ kind: 'defect', defect: d.defect, standing: d.standing })),
      ...pick(required, 'Fail').map((item) => ({ kind: 'fail', item })),
      ...pick(required, 'Blocked').map((item) => ({ kind: 'blocked', item })),
    ];
    const warnings = [
      ...pick(optional, 'Fail').map((item) => ({ kind: 'fail', item, ref: item.code })),
      ...pick(optional, 'Blocked').map((item) => ({ kind: 'blocked', item, ref: item.code })),
      ...otherDefects.map((d) => ({ kind: 'defect', defect: d.defect, standing: d.standing, ref: d.defect.id })),
    ];
    const pendingItems = pick(required, 'Pending');
    const attempted = items.some((i) => i.attempts.length);

    let readiness;
    if (!required.length) readiness = 'Configuration error';
    else if (blockers.length) readiness = 'Blocked';
    else if (!attempted) readiness = 'Pending';
    else if (pendingItems.length) readiness = 'Testing';
    else if (warnings.length) readiness = 'Ready with warnings';
    else readiness = 'Ready';

    return {
      readiness,
      counts,
      blockers,
      warnings,
      pendingItems,
      defects,
      eligible: readiness === 'Ready' || readiness === 'Ready with warnings',
      needsAcknowledgement: readiness === 'Ready with warnings',
    };
  }

  /* Approval is separate from readiness. Only an unrevoked sign-off on the
   * build's present revision counts. */
  function currentApproval(build) {
    return build.approvals.find((a) => !a.revoked && a.revision === build.revision) || null;
  }

  const COMPARISON_GROUPS = [
    { id: 'new-failure', title: 'New failures', attention: true },
    { id: 'persistent', title: 'Persistent failures', attention: true },
    { id: 'newly-blocked', title: 'Newly blocked', attention: true },
    { id: 'still-blocked', title: 'Still blocked', attention: true },
    { id: 'fixed', title: 'Fixed checks' },
    { id: 'newly-passing', title: 'Newly passing' },
    { id: 'untested', title: 'Untested' },
    { id: 'unchanged', title: 'Unchanged passes', hiddenByDefault: true },
  ];

  function comparisonGroup(before, after) {
    if (after === 'Pending') return 'untested';
    if (after === 'Fail') return before === 'Fail' ? 'persistent' : 'new-failure';
    if (after === 'Blocked') return before === 'Blocked' ? 'still-blocked' : 'newly-blocked';
    if (before === 'Pass') return 'unchanged';
    return before === 'Fail' ? 'fixed' : 'newly-passing';
  }

  function compare(base, target, db) {
    const baseItems = new Map(base.items.map((i) => [i.code, i]));
    const rows = target.items
      .filter((item) => baseItems.has(item.code))
      .map((item) => {
        const before = baseItems.get(item.code);
        return { code: item.code, title: item.title, before, after: item, group: comparisonGroup(resultOf(before), resultOf(item)) };
      });
    const groups = COMPARISON_GROUPS.map((g) => ({ ...g, rows: rows.filter((r) => r.group === g.id) }));

    const defects = db.defects
      .map((defect) => {
        const before = standing(defect, base, db.builds);
        const after = standing(defect, target, db.builds);
        if (!before && !after) return null;
        const key = (s) => (s ? (s.unresolved ? 'unresolved' : 'resolved') : 'none');
        return { defect, before, after, changed: key(before) !== key(after) };
      })
      .filter(Boolean);
    return { groups, defects };
  }

  BG.rules = {
    RESULTS, PLATFORMS, CONFIGURATIONS, SEVERITIES, PRIORITIES, STATUSES, READINESS,
    effective, current, resultOf, sameTarget, standing, defectsOn, evaluate, currentApproval, compare, isDispositioned,
  };
})(typeof window !== 'undefined' ? window : globalThis);
