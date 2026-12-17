/* Write operations shared by the seed data and the simulated server.
 * Each one validates, then mutates the database it is given. The caller passes
 * a copy, so a thrown ApiError never leaves a partial write behind. */
(function (root) {
  'use strict';
  const BG = (root.BG = root.BG || {});
  const R = BG.rules;

  class ApiError extends Error {
    constructor(status, code, message, extra) {
      super(message);
      this.status = status;
      this.code = code;
      Object.assign(this, extra || {});
    }
  }

  const CHECKLIST = [
    ['TC-001', 'Launch the game without a crash', 'Launch', 'Critical', true, 'Start the export from a clean folder and wait for the title screen.', 'The title screen appears and the process keeps running.'],
    ['TC-002', 'Reach the main menu', 'Main menu', 'Critical', true, 'Press any key on the title screen.', 'The main menu opens with every option selectable.'],
    ['TC-003', 'Start a new session', 'New session', 'Critical', true, 'Choose New session from the main menu.', 'The first arena loads with the player at the gate.'],
    ['TC-004', 'Move the player', 'Movement', 'Critical', true, 'Move in all four directions with keyboard and controller.', 'The player follows the input with no drift.'],
    ['TC-005', 'Attack before and after pausing', 'Attack after pause', 'Critical', true, 'Attack once. Pause, resume, then attack again.', 'Both attacks land and play their animation.'],
    ['TC-006', 'Pause and resume', 'Pause', 'High', true, 'Pause during combat, wait ten seconds, then resume.', 'Enemies, timers and music hold, then continue.'],
    ['TC-007', 'Save the session', 'Save', 'Critical', true, 'Save at a shrine after clearing one arena.', 'The save slot shows the new time and arena.'],
    ['TC-008', 'Load the saved session', 'Load', 'Critical', true, 'Restart the game and load the slot from TC-007.', 'Position, health and cleared arenas match the save.'],
    ['TC-009', 'Persist audio settings across restart', 'Audio settings', 'Medium', false, 'Set music to 40%, restart, then open Settings.', 'Music is still at 40%.'],
    ['TC-010', 'Exit gracefully', 'Exit', 'High', true, 'Choose Exit from the main menu.', 'The process ends within five seconds with no error.'],
  ].map(([code, title, short, priority, required, steps, expected]) => ({ code, title, short, priority, required, steps, expected }));

  const text = (value) => String(value == null ? '' : value).trim();
  const slug = (b) => `${b.number}-${b.platform}-${b.configuration}`.toLowerCase();
  const label = (b) => `Build ${b.number}`;

  function getBuild(db, id) {
    const build = db.builds.find((b) => b.id === id);
    if (!build) throw new ApiError(404, 'build_not_found', 'This build no longer exists. Open Builds to pick another.');
    return build;
  }
  function getDefect(db, id) {
    const defect = db.defects.find((d) => d.id === id);
    if (!defect) throw new ApiError(404, 'defect_not_found', 'This defect no longer exists. Open Defects to pick another.');
    return defect;
  }
  function invalid(fields) {
    throw new ApiError(422, 'invalid_fields', 'Some fields need attention.', { fields });
  }
  function log(db, at, type, entry) {
    db.events.push({ id: db.nextEvent++, at, type, ...entry });
  }

  /* Advance the revision of every build whose assessment a defect write
   * changed. Editorial and claimed-fix updates leave revisions alone. */
  function withDefectImpact(db, defectId, observedBuildId, change) {
    const snapshot = () => {
      const defect = db.defects.find((d) => d.id === defectId);
      return new Map(
        db.builds.map((b) => {
          const s = defect && R.standing(defect, b, db.builds);
          return [b.id, s ? `${s.unresolved}:${defect.severity}` : 'none'];
        })
      );
    };
    const before = snapshot();
    const result = change();
    const after = snapshot();
    db.builds.forEach((b) => {
      if (b.id === observedBuildId || before.get(b.id) !== after.get(b.id)) b.revision += 1;
    });
    return result;
  }

  function registerBuild(db, input, at) {
    const fields = {};
    const project = text(input.project);
    const number = text(input.number);
    const branch = text(input.branch);
    const commit = text(input.commit).toLowerCase();
    if (!db.projects.some((p) => p.key === project)) fields.project = 'Choose a project.';
    if (!number) fields.number = 'Enter the build number.';
    else if (!/^[1-9]\d{0,8}$/.test(number)) fields.number = 'Use a whole number above zero, such as 1049.';
    if (!branch) fields.branch = 'Enter the branch this build came from.';
    if (commit && !/^[0-9a-f]{7,40}$/.test(commit)) fields.commit = 'Use 7 to 40 characters from 0–9 and a–f, or leave it blank.';
    if (!R.PLATFORMS.includes(input.platform)) fields.platform = 'Choose a platform.';
    if (!R.CONFIGURATIONS.includes(input.configuration)) fields.configuration = 'Choose a configuration.';
    if (Object.keys(fields).length) invalid(fields);

    const build = {
      id: 0, project, number: Number(number), branch, commit: commit || null,
      platform: input.platform, configuration: input.configuration, notes: text(input.notes) || null,
      createdAt: at, revision: 0, approvals: [],
      items: CHECKLIST.map((c) => ({ ...c, attempts: [] })),
    };
    const twin = db.builds.find((b) => b.number === build.number && R.sameTarget(b, build));
    if (twin) {
      throw new ApiError(409, 'duplicate_build', `${label(twin)} for ${twin.platform} ${twin.configuration} is already registered.`, {
        fields: { number: `${label(twin)} ${twin.platform} ${twin.configuration} already exists. Change the number, platform or configuration.` },
        existing: slug(twin),
      });
    }
    build.id = db.nextBuild++;
    build.slug = slug(build);
    db.builds.push(build);
    log(db, at, 'build', { buildId: build.id, title: `${label(build)} registered`, detail: build.notes });
    return build;
  }

  function recordAttempt(db, input, at) {
    const build = getBuild(db, input.buildId);
    const item = build.items.find((i) => i.code === input.code);
    if (!item) throw new ApiError(404, 'check_not_found', `${input.code} is not on this build’s checklist.`);
    const notes = text(input.notes);
    const fields = {};
    if (!R.RESULTS.includes(input.result)) fields.result = 'Choose Pass, Fail or Blocked.';
    if (input.result === 'Fail' && !notes) fields.notes = 'Describe what happened before saving a Fail.';
    if (input.result === 'Blocked' && !notes) fields.notes = 'Say what stopped the test before saving Blocked.';
    if (Object.keys(fields).length) invalid(fields);
    const attempt = { seq: item.attempts.length + 1, result: input.result, notes, at, corrections: [] };
    item.attempts.push(attempt);
    build.revision += 1;
    log(db, at, 'result', {
      buildId: build.id, code: item.code, result: attempt.result,
      title: `${item.code} ${attempt.seq > 1 ? 'retested' : 'recorded'} as ${attempt.result}`, detail: notes || null,
    });
    return attempt;
  }

  function correctAttempt(db, input, at) {
    const build = getBuild(db, input.buildId);
    const item = build.items.find((i) => i.code === input.code);
    const attempt = item.attempts.find((a) => a.seq === input.seq);
    attempt.corrections.push({ result: input.result, notes: text(input.notes), reason: text(input.reason), at });
    build.revision += 1;
    log(db, at, 'result', {
      buildId: build.id, code: item.code, result: input.result,
      title: `${item.code} attempt ${attempt.seq} corrected to ${input.result}`, detail: text(input.reason),
    });
  }

  function approve(db, input, at) {
    const build = getBuild(db, input.buildId);
    const existing = R.currentApproval(build);
    if (existing) return existing;
    const verdict = R.evaluate(build, db);
    if (!verdict.eligible) {
      throw new ApiError(409, 'build_not_eligible', `${label(build)} is ${verdict.readiness}. QA sign-off was not recorded.`, { verdict });
    }
    if (verdict.needsAcknowledgement && !input.acknowledged) {
      throw new ApiError(409, 'warnings_not_acknowledged', 'Review and acknowledge the warnings before signing off.', { verdict });
    }
    const approval = {
      revision: build.revision, at, revoked: null,
      warnings: verdict.warnings.map((w) =>
        w.kind === 'defect' ? `${w.defect.id} ${w.defect.title} (${w.defect.severity})` : `${w.item.code} ${w.item.title} (${R.resultOf(w.item)})`
      ),
    };
    build.approvals.push(approval);
    log(db, at, 'signoff', {
      buildId: build.id, title: `QA sign-off approved for ${label(build)}`,
      detail: approval.warnings.length ? `${approval.warnings.length} ${approval.warnings.length === 1 ? 'warning' : 'warnings'} acknowledged` : null,
    });
    return approval;
  }

  function revoke(db, input, at) {
    const build = getBuild(db, input.buildId);
    R.currentApproval(build).revoked = { reason: text(input.reason), at };
    build.revision += 1;
    log(db, at, 'signoff', { buildId: build.id, title: `QA sign-off revoked for ${label(build)}`, detail: text(input.reason) });
  }

  function fileDefect(db, input, at) {
    const fields = {};
    const values = {};
    ['title', 'steps', 'expected', 'actual'].forEach((name) => { values[name] = text(input[name]); });
    if (!values.title) fields.title = 'Give the defect a short title.';
    if (!values.steps) fields.steps = 'List the steps that lead to the problem.';
    if (!values.expected) fields.expected = 'Say what should have happened.';
    if (!values.actual) fields.actual = 'Say what happened instead.';
    if (!R.SEVERITIES.includes(input.severity)) fields.severity = 'Choose a severity.';
    if (!R.PRIORITIES.includes(input.priority)) fields.priority = 'Choose a priority.';
    const build = db.builds.find((b) => b.id === Number(input.buildId));
    if (!build) fields.buildId = 'Choose the build where you saw this.';
    if (Object.keys(fields).length) invalid(fields);

    const item = input.code ? build.items.find((i) => i.code === input.code) : null;
    const attempt = item && item.attempts[item.attempts.length - 1];
    const project = db.projects.find((p) => p.key === build.project);
    const id = `${project.prefix}-${String(project.nextDefect).padStart(4, '0')}`;
    return withDefectImpact(db, id, build.id, () => {
      project.nextDefect += 1;
      const defect = {
        id, project: build.project, ...values, severity: input.severity, priority: input.priority, status: 'Open',
        originBuildId: build.id, code: item ? item.code : null, attemptSeq: attempt ? attempt.seq : null,
        claimedBuildId: null, disposition: null, evidence: input.evidence || [],
        observations: [{ buildId: build.id, code: item ? item.code : null, outcome: 'reported', notes: values.actual, at }],
        createdAt: at, updatedAt: at, revision: 0,
      };
      db.defects.push(defect);
      log(db, at, 'defect', { buildId: build.id, defectId: id, title: `${id} reported as ${defect.severity}`, detail: defect.title });
      return defect;
    });
  }

  function touch(defect, at) {
    defect.updatedAt = at;
    defect.revision += 1;
  }

  /* Associate an existing report with a failure seen on this build. */
  function linkDefect(db, input, at) {
    if (!text(input.defectId)) invalid({ defectId: 'Choose the defect you saw again.' });
    const defect = getDefect(db, input.defectId);
    const build = getBuild(db, input.buildId);
    return withDefectImpact(db, defect.id, build.id, () => {
      defect.observations.push({ buildId: build.id, code: input.code, outcome: 'reproduced', notes: text(input.notes) || `Seen on ${input.code}.`, at });
      if (['Ready for Verification', 'Verified', 'Closed'].includes(defect.status)) defect.status = 'Reopened';
      touch(defect, at);
      log(db, at, 'defect', { buildId: build.id, defectId: defect.id, title: `${defect.id} linked to ${input.code}`, detail: text(input.notes) || null });
      return defect;
    });
  }

  function setStatus(db, input, at) {
    const defect = getDefect(db, input.defectId);
    const allowed = {
      'In Progress': ['Open', 'Reopened'],
      'Ready for Verification': ['Open', 'Reopened', 'In Progress'],
      Closed: ['Verified'],
    }[input.status];
    if (!allowed || !allowed.includes(defect.status)) {
      throw new ApiError(409, 'status_not_allowed', `${defect.id} is ${defect.status}, so it can’t move to ${input.status}.`);
    }
    defect.status = input.status;
    if (input.status === 'Ready for Verification') defect.claimedBuildId = input.claimedBuildId ? Number(input.claimedBuildId) : null;
    touch(defect, at);
    const claimed = defect.claimedBuildId && input.status === 'Ready for Verification' ? db.builds.find((b) => b.id === defect.claimedBuildId) : null;
    log(db, at, 'defect', {
      buildId: claimed ? claimed.id : defect.originBuildId, defectId: defect.id,
      title: `${defect.id} moved to ${input.status}`, detail: claimed ? `Fix claimed in ${label(claimed)}. QA has not verified it.` : text(input.notes) || null,
    });
    return defect;
  }

  /* Highest build where the problem was seen, on the same target as `build`. */
  function lastSeen(db, defect, build) {
    return defect.observations
      .filter((o) => o.outcome !== 'verified')
      .map((o) => db.builds.find((b) => b.id === o.buildId))
      .filter((b) => b && (!build || R.sameTarget(b, build)))
      .sort((a, b) => b.number - a.number)[0] || null;
  }

  /* Fix verification on a later build, or evidence that the problem persists. */
  function observeDefect(db, input, at) {
    const defect = getDefect(db, input.defectId);
    const fields = {};
    const build = db.builds.find((b) => b.id === Number(input.buildId));
    const notes = text(input.notes);
    if (!build) fields.buildId = 'Choose the build you tested.';
    if (!['verified', 'reproduced'].includes(input.outcome)) fields.outcome = 'Choose what you saw.';
    if (!notes) fields.notes = 'Describe how you tested it. This is the evidence for your decision.';
    if (build && input.outcome === 'verified') {
      const seen = lastSeen(db, defect, build);
      if (!seen || build.number <= seen.number) {
        fields.buildId = `Choose a build newer than ${seen ? seen.number : 'the one it was found on'}. A fix can’t be verified on a build that has the problem.`;
      }
    }
    if (Object.keys(fields).length) invalid(fields);
    return withDefectImpact(db, defect.id, build.id, () => {
      defect.observations.push({ buildId: build.id, code: defect.code, outcome: input.outcome, notes, at });
      defect.status = input.outcome === 'verified' ? 'Verified' : 'Reopened';
      touch(defect, at);
      log(db, at, 'defect', {
        buildId: build.id, defectId: defect.id, detail: notes,
        title: input.outcome === 'verified' ? `${defect.id} verified fixed on ${label(build)}` : `${defect.id} still reproduces on ${label(build)}`,
      });
      return defect;
    });
  }

  function dispositionDefect(db, input, at) {
    const defect = getDefect(db, input.defectId);
    return withDefectImpact(db, defect.id, null, () => {
      defect.disposition = { kind: input.kind, reason: text(input.reason), duplicateOf: input.duplicateOf || null, at };
      defect.status = 'Closed';
      touch(defect, at);
      log(db, at, 'defect', { buildId: defect.originBuildId, defectId: defect.id, title: `${defect.id} closed as ${input.kind}`, detail: text(input.reason) });
    });
  }

  BG.ops = {
    ApiError, CHECKLIST, registerBuild, recordAttempt, correctAttempt, approve, revoke,
    fileDefect, linkDefect, setStatus, observeDefect, dispositionDefect, lastSeen, slug, label,
  };
})(typeof window !== 'undefined' ? window : globalThis);
