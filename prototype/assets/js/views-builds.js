/* Overview, build list, registration and the build workspace. */
(function (root) {
  'use strict';
  const BG = root.BG;
  const { html, attr, icon, stamp, format, rules: R, ui: U, ops: O } = BG;
  const views = (BG.views = BG.views || {});

  const newestFirst = (a, b) => b.createdAt.localeCompare(a.createdAt) || b.id - a.id;
  const comparable = (build, db) =>
    db.builds.filter((b) => b.id !== build.id && R.sameTarget(b, build) && b.number < build.number).sort((a, b) => b.number - a.number);
  const passed = (verdict) => `${verdict.counts.passed} of ${verdict.counts.required} required checks passed`;

  /* The single most useful thing to do on a build right now. */
  function nextAction(build, db) {
    const verdict = R.evaluate(build, db);
    const defect = verdict.blockers.find((b) => b.kind === 'defect');
    if (defect && defect.standing.carried) {
      return { label: `Verify ${defect.defect.id} on this build`, why: `Carried from ${U.buildName(defect.standing.from)}. It blocks sign-off until someone verifies the fix here.`, href: U.href.defect(defect.defect, build) };
    }
    const failed = verdict.blockers.find((b) => b.item);
    if (failed) return { label: `Review ${failed.item.code}`, why: `${failed.item.title} is ${R.resultOf(failed.item)}.`, href: U.href.build(build, failed.item.code) };
    if (defect) return { label: `Review ${defect.defect.id}`, why: `${defect.defect.title}.`, href: U.href.defect(defect.defect) };
    if (verdict.pendingItems.length) {
      const item = verdict.pendingItems[0];
      return { label: `Continue with ${item.code}`, why: `${item.title} is the next required check without a result.`, href: U.href.build(build, item.code) };
    }
    if (verdict.eligible && !R.currentApproval(build)) {
      return { label: 'Review sign-off', why: verdict.warnings.length ? `${format.plural(verdict.warnings.length, 'warning')} to acknowledge first.` : 'Every required check has passed.', href: `#/builds/${build.slug}?focus=signoff` };
    }
    return { label: 'Open build', why: 'This build is signed off at its current revision.', href: U.href.build(build) };
  }

  /* ---------- Overview ---------- */
  views.overview = (route, db) => {
    const builds = [...db.builds].sort(newestFirst);
    if (!builds.length) {
      return {
        title: 'Overview',
        body: html`<header class="page-head"><h1 tabindex="-1">Overview</h1>${U.registerButton()}</header>
          ${U.empty('No builds yet', 'Register the first Swordster build to get its checklist. Every check starts as Pending.', U.registerButton(false))}`,
      };
    }
    const latest = builds[0];
    const verdict = R.evaluate(latest, db);
    const action = nextAction(latest, db);
    const stack = [latest, ...comparable(latest, db).slice(0, 4)];
    const judged = builds.map((build) => ({ build, verdict: R.evaluate(build, db) }));
    const critical = db.defects.filter((d) => d.severity === 'Critical' && (!['Verified', 'Closed'].includes(d.status)) && !R.isDispositioned(d));
    const waiting = judged.filter((j) => j.verdict.readiness === 'Pending' || j.verdict.readiness === 'Testing');
    const eligible = judged.filter((j) => j.verdict.eligible && !R.currentApproval(j.build));
    const events = [...db.events].reverse().slice(0, 7);

    return {
      title: 'Overview',
      body: html`
        <header class="page-head"><h1 tabindex="-1">Overview</h1>${U.registerButton()}</header>
        <section class="panel latest" aria-labelledby="latest-title">
          <div class="latest-summary">
            <p class="latest-kind">Latest build</p>
            <h2 id="latest-title"><a class="link is-quiet" href="${U.href.build(latest)}">${latest.number}</a></h2>
            <div class="latest-state">${U.readiness(verdict.readiness)}${R.currentApproval(latest) ? U.signoff(latest) : ''}</div>
            <p class="latest-count">${passed(verdict)}${verdict.counts.pending ? `, ${verdict.counts.pending} pending` : ''}.</p>
            <dl class="facts"><div><dt>Target</dt><dd>${U.target(latest)}</dd></div><div><dt>Branch</dt><dd class="id">${latest.branch}</dd></div></dl>
            <a class="button" id="next-action" href="${action.href}">${action.label}${icon('next')}</a>
            <p class="hint">${action.why}</p>
          </div>
          <div class="latest-trail">
            <h3>${U.target(latest)} results by check</h3>
            ${U.trail(stack, latest)}
            <p class="legend">${['Pass', 'Fail', 'Blocked', 'Pending'].map((s) => html`<span><span class="cell is-${s.toLowerCase()}">${icon(U.RESULT_STYLE[s][1])}</span>${s}</span>`)}</p>
          </div>
        </section>
        <div class="overview-grid">
          <section class="panel queue" aria-labelledby="queue-title">
            <h2 id="queue-title" class="panel-title">Needs attention</h2>
            <h3 class="queue-head">Critical defects <span class="count">${critical.length}</span></h3>
            ${critical.length
              ? html`<ul class="rows">${critical.map((d) => {
                  const origin = db.builds.find((b) => b.id === d.originBuildId);
                  return html`<li data-key="crit-${d.id}"><a class="row" href="${U.href.defect(d)}"><span class="id">${d.id}</span><span class="row-main">${d.title}<span class="row-sub">Found on ${U.buildName(origin)}, ${U.target(origin)}</span></span><span class="status">${d.status}</span></a></li>`;
                })}</ul>`
              : html`<p class="none">No unresolved Critical defects in the project.</p>`}
            <h3 class="queue-head">Awaiting verification <span class="count">${waiting.length}</span></h3>
            ${waiting.length
              ? html`<ul class="rows">${waiting.map(({ build, verdict: v }) => html`<li data-key="wait-${build.id}"><a class="row" href="${U.href.build(build, v.pendingItems[0] && v.pendingItems[0].code)}"><span class="num">${build.number}</span><span class="row-main">${U.target(build)}<span class="row-sub">${format.plural(v.counts.pending, 'required check')} pending</span></span>${U.readiness(v.readiness)}</a></li>`)}</ul>`
              : html`<p class="none">Every registered build has been worked through.</p>`}
            <h3 class="queue-head">Eligible for approval <span class="count">${eligible.length}</span></h3>
            ${eligible.length
              ? html`<ul class="rows">${eligible.map(({ build, verdict: v }) => html`<li data-key="elig-${build.id}"><a class="row" href="#/builds/${build.slug}?focus=signoff"><span class="num">${build.number}</span><span class="row-main">${U.target(build)}<span class="row-sub">${v.warnings.length ? `${format.plural(v.warnings.length, 'warning')} to acknowledge` : 'All required checks passed'}</span></span>${U.readiness(v.readiness)}</a></li>`)}</ul>`
              : html`<p class="none">No build is waiting for sign-off.</p>`}
          </section>
          <section class="panel" aria-labelledby="activity-title">
            <div class="panel-head"><h2 id="activity-title" class="panel-title">Recent activity</h2><a class="link" href="#/activity">All activity</a></div>
            <ol class="timeline">${events.map((e) => U.event(e, db))}</ol>
          </section>
        </div>`,
    };
  };

  /* ---------- Build list ---------- */
  views.builds = (route, db) => {
    const q = route.query;
    const term = (q.q || '').trim().toLowerCase();
    const all = [...db.builds].sort(newestFirst).map((build) => ({ build, verdict: R.evaluate(build, db) }));
    const rows = all.filter(
      ({ build, verdict }) =>
        (!term || String(build.number).includes(term) || build.branch.toLowerCase().includes(term)) &&
        (!q.platform || build.platform === q.platform) &&
        (!q.readiness || verdict.readiness === q.readiness)
    );
    const filtered = Boolean(term || q.platform || q.readiness);
    return {
      title: 'Builds',
      status: filtered ? `${format.plural(rows.length, 'build')} shown` : '',
      body: html`
        <header class="page-head"><h1 tabindex="-1">Builds</h1>${U.registerButton()}</header>
        ${all.length
          ? html`<form class="filters" data-form="filters" role="search" aria-label="Filter builds">
              ${U.search('Number or branch', q.q)}
              ${U.filter('platform', 'Platform', q.platform, R.PLATFORMS)}
              ${U.filter('readiness', 'Readiness', q.readiness, R.READINESS)}
              ${filtered ? html`<button type="button" class="button is-quiet" id="clear-filters" data-action="clear-filters">Clear filters</button>` : ''}
              <p class="filter-count">${filtered ? `${rows.length} of ${all.length} builds` : format.plural(all.length, 'build')}, newest first</p>
            </form>`
          : ''}
        ${!all.length
          ? U.empty('No builds yet', 'Register the first Swordster build to get its checklist.', U.registerButton(false))
          : !rows.length
          ? U.empty('No builds match', 'Try another number or branch, or clear the filters.', html`<button type="button" class="button" id="clear-empty" data-action="clear-filters">Clear filters</button>`)
          : html`<div class="panel is-flush"><table class="table builds" role="table">
              <thead role="rowgroup"><tr role="row">${['Build', 'Target', 'Branch', 'Required passed', 'Readiness', 'QA sign-off', 'Registered'].map((h) => html`<th scope="col" role="columnheader">${h}</th>`)}</tr></thead>
              <tbody role="rowgroup">${rows.map(({ build, verdict }) => html`<tr role="row" data-key="build-${build.id}">
                <th scope="row" role="rowheader" class="cell-build"><a class="link num is-cover" href="${U.href.build(build)}" aria-label="Build ${build.number}, ${U.target(build)}">${build.number}</a></th>
                <td role="cell" class="cell-target">${U.target(build)}</td>
                <td role="cell" class="cell-branch"><span class="id clip" title="${build.branch}">${build.branch}</span></td>
                <td role="cell" class="cell-checks">${U.strip(build)}<span class="muted small">${verdict.counts.passed} of ${verdict.counts.required}<span class="sr-only"> required passed</span></span></td>
                <td role="cell" class="cell-ready">${U.readiness(verdict.readiness)}</td>
                <td role="cell" class="cell-sign">${U.signoff(build)}</td>
                <td role="cell" class="cell-date muted">${stamp(build.createdAt)}</td>
              </tr>`)}</tbody></table></div>`}`,
    };
  };

  /* ---------- Register ---------- */
  views.register = (route, db, state) => {
    const form = 'register';
    const draft = BG.drafts.get(form) || {};
    const s = state.form(form);
    const errors = s.error && s.error.fields;
    const value = { project: db.projects[0].key, platform: 'Linux', configuration: 'Debug', ...draft };
    const probe = { id: -1, project: value.project, platform: value.platform, configuration: value.configuration, number: Number(value.number) || Infinity };
    const carried = db.defects
      .map((d) => ({ d, s: R.standing(d, probe, [...db.builds, probe]) }))
      .filter((x) => x.s && x.s.unresolved);
    const branches = [...new Set(db.builds.map((b) => b.branch))];
    const common = { form, errors };
    return {
      title: 'Register build',
      body: html`
        <header class="page-head"><div><a class="back" href="#/builds">${icon('back')}Builds</a><h1 tabindex="-1">Register build</h1></div></header>
        <div class="form-layout">
          <form class="panel form" data-form="register" novalidate>
            ${U.saveError(form, s.error, { context: 'The workspace' })}
            ${s.error && s.error.existing ? html`<p class="hint"><a class="link" href="#/builds/${s.error.existing}">Open the existing build</a></p>` : ''}
            ${U.select({ ...common, name: 'project', label: 'Project', value: value.project, choices: db.projects.map((p) => ({ value: p.key, label: p.key })) })}
            <div class="field-row">
              ${U.input({ ...common, name: 'number', label: 'Build number', value: value.number, inputmode: 'numeric' })}
              ${U.input({ ...common, name: 'commit', label: 'Commit', optional: true, mono: true, value: value.commit, hint: '7 to 40 hexadecimal characters.' })}
            </div>
            ${U.input({ ...common, name: 'branch', label: 'Branch', mono: true, value: value.branch, list: 'branches' })}
            <datalist id="branches">${branches.map((b) => html`<option value="${b}"></option>`)}</datalist>
            <div class="field-row">
              ${U.choice({ ...common, name: 'platform', label: 'Platform', value: value.platform, choices: R.PLATFORMS })}
              ${U.choice({ ...common, name: 'configuration', label: 'Configuration', value: value.configuration, choices: R.CONFIGURATIONS })}
            </div>
            ${U.textarea({ ...common, name: 'notes', label: 'Release notes', optional: true, value: value.notes, rows: 3 })}
            <div class="form-actions">${U.submit({ form, saving: s.saving, label: 'Register build' })}<a class="button is-quiet" href="#/builds">Cancel</a>${U.draftNote(form)}</div>
          </form>
          <aside class="side-notes" aria-label="What registration does">
            <h2>What this build starts with</h2>
            <p>A fresh Swordster checklist: ${O.CHECKLIST.length} checks, ${O.CHECKLIST.filter((c) => c.required).length} required, all Pending. Results from earlier builds don’t carry over.</p>
            <h3>Carried-over blockers</h3>
            <div role="status">${carried.length
              ? html`<p>These unresolved Critical defects apply to ${value.platform} ${value.configuration} and will block sign-off until verified here.</p>
                <ul class="plain">${carried.map(({ d, s: st }) => html`<li>${U.defectLink(d)} ${d.title}. <span class="muted">Last seen on ${U.buildName(st.from)}.</span></li>`)}</ul>`
              : html`<p>None for ${value.platform} ${value.configuration}.</p>`}</div>
          </aside>
        </div>`,
    };
  };

  /* ---------- Build workspace ---------- */
  function reasons(build, verdict) {
    const quote = (text) => (text ? html`<span class="quote">“${text}”</span>` : '');
    const list = verdict.blockers.map((b) => {
      if (b.kind === 'defect') {
        const { defect, standing } = b;
        return html`<li data-key="reason-${defect.id}">
          <p><strong>${defect.id} is unresolved</strong></p>
          <p>${defect.title}. ${standing.carried ? html`Carried from ${U.buildName(standing.from)}.` : `Seen on this build.`}${defect.status === 'Ready for Verification' ? ' A fix is claimed but not verified.' : ['Verified', 'Closed'].includes(defect.status) ? ' It was verified on a later build, which doesn’t clear this one.' : ''}</p>
          <p class="links">${standing.carried ? html`<a class="link" id="verify-${defect.id}" href="${U.href.defect(defect, build)}">Verify on this build</a><a class="link" href="${U.href.build(standing.from, defect.code)}">See original failure</a>` : html`<a class="link" href="${U.href.defect(defect)}">Open ${defect.id}</a>`}</p></li>`;
      }
      const attempt = R.current(b.item);
      return html`<li data-key="reason-${b.item.code}"><p><strong>${b.item.code} ${b.kind === 'fail' ? 'failed' : 'is blocked'}</strong></p><p>${quote(attempt.notes)}</p>
        <p class="links"><a class="link" href="${U.href.build(build, b.item.code)}" data-action="reveal" data-code="${b.item.code}">Go to ${b.item.code}</a></p></li>`;
    });
    if (verdict.counts.pending) {
      const first = verdict.pendingItems[0];
      const verified = verdict.defects.filter((d) => !d.standing.unresolved && d.standing.latest.outcome === 'verified');
      list.push(html`<li data-key="reason-pending"><p><strong>${format.plural(verdict.counts.pending, 'required check')} pending</strong></p>
        <p>${verified.length ? `${verified.map((d) => d.defect.id).join(', ')} is verified here, but a fix doesn’t stand in for the checklist. ` : ''}Each required check needs a Pass on this build.</p>
        <p class="links"><a class="link" id="next-pending" href="${U.href.build(build, first.code)}" data-action="reveal" data-code="${first.code}">Go to ${first.code}</a></p></li>`);
    }
    return list;
  }

  function signoffBlock(build, verdict, state) {
    const form = `signoff-${build.id}`;
    const s = state.form(form);
    const approval = R.currentApproval(build);
    const past = build.approvals.filter((a) => a !== approval);
    const acknowledged = (BG.drafts.get(form) || {}).ack === build.revision;
    const pastList = past.length
      ? html`<details class="past" data-key="past"><summary>${format.plural(past.length, 'earlier sign-off')}</summary><ul class="plain">${past.map((a) => html`<li>${stamp(a.at)}, revision ${a.revision}. ${a.revoked ? html`Revoked: ${a.revoked.reason}` : 'No longer applies because the build’s evidence changed.'}</li>`)}</ul></details>`
      : '';
    if (approval) {
      return html`<section class="signoff is-approved" aria-labelledby="signoff-title">
        <h3 id="signoff-title" tabindex="-1">${icon('check')}QA sign-off approved</h3>
        <p>${stamp(approval.at)}, at revision ${approval.revision}. Any new result or defect change will make it out of date.</p>
        ${approval.warnings.length ? html`<p>Acknowledged warnings:</p><ul class="plain">${approval.warnings.map((w) => html`<li>${w}</li>`)}</ul>` : ''}${pastList}</section>`;
    }
    const ready = verdict.eligible && (!verdict.needsAcknowledgement || acknowledged);
    const why = !verdict.eligible
      ? verdict.readiness === 'Blocked' ? 'Unavailable while something blocks this build.' : 'Unavailable until every required check passes.'
      : ready ? 'Records your assessment of this build. It doesn’t authorize a release.' : 'Acknowledge the warnings to enable sign-off.';
    return html`<form class="signoff" data-form="signoff" data-build="${build.id}" aria-labelledby="signoff-title">
      <h3 id="signoff-title">QA sign-off</h3>
      ${U.saveError(form, s.error, { context: U.buildName(build), signoff: true })}
      ${verdict.needsAcknowledgement
        ? html`<ul class="plain warnings">${verdict.warnings.map((w) => html`<li>${w.kind === 'defect' ? html`${U.defectLink(w.defect)} ${w.defect.title} <span class="muted">(${w.defect.severity})</span>` : html`<a class="link id" href="${U.href.build(build, w.item.code)}" data-action="reveal" data-code="${w.item.code}">${w.item.code}</a> ${w.item.title} <span class="muted">(optional, ${R.resultOf(w.item)})</span>`}</li>`)}</ul>
          <label class="check-label"><input type="checkbox" id="${form}-ack" data-action="acknowledge" data-form-key="${form}" data-revision="${build.revision}"${attr('checked', acknowledged)}><span>I’ve reviewed ${verdict.warnings.length === 1 ? 'this warning' : `these ${verdict.warnings.length} warnings`}</span></label>`
        : ''}
      <button type="submit" class="button is-primary is-wide" id="signoff-button" aria-describedby="signoff-why"${attr('aria-disabled="true"', !ready || s.saving)}>${s.saving ? html`<span class="spinner" aria-hidden="true"></span>Saving…` : `Approve Build ${build.number}`}</button>
      <p class="hint" id="signoff-why">${why}</p>${pastList}</form>`;
  }

  function attemptEntry(attempt, index, total) {
    const e = R.effective(attempt);
    const isCurrent = index === total - 1;
    return html`<li class="attempt ${isCurrent ? 'is-current' : ''}" data-key="attempt-${attempt.seq}">
      <div class="attempt-head"><span class="attempt-seq">Attempt ${attempt.seq}</span>${U.result(e.result)}${isCurrent ? html`<span class="muted">Current result</span>` : ''}<span class="muted">${stamp(attempt.at)}</span></div>
      ${e.notes ? html`<p>${e.notes}</p>` : html`<p class="muted">No note.</p>`}
      ${attempt.corrections.map((c) => html`<p class="correction">Corrected ${stamp(c.at, true)}: ${c.reason} <span class="muted">First recorded as ${attempt.result}${attempt.notes ? `, “${attempt.notes}”` : ''}</span></p>`)}
    </li>`;
  }

  function recordForm(build, item, state) {
    const key = `${build.id}:${item.code}`;
    const form = `record-${build.id}-${item.code}`;
    const s = state.form(form);
    const draft = BG.drafts.get(form) || {};
    const errors = s.error && s.error.fields;
    const noteLabel = { Fail: 'What happened?', Blocked: 'What stopped the test?' }[draft.result] || 'Note';
    return html`<form class="record" data-form="record" data-build="${build.id}" data-code="${item.code}" data-key="form-${key}" novalidate aria-label="Record a result for ${item.code}">
      ${U.saveError(form, s.error, { context: U.buildName(build), what: 'result and note' })}
      ${U.choice({ form, name: 'result', label: item.attempts.length ? 'Retest result' : 'Result', value: draft.result, errors, choices: [{ value: 'Pass', icon: 'check', tone: 'pass' }, { value: 'Fail', icon: 'cross', tone: 'fail' }, { value: 'Blocked', icon: 'halt', tone: 'halt' }] })}
      ${U.textarea({ form, name: 'notes', label: noteLabel, optional: draft.result !== 'Fail' && draft.result !== 'Blocked', value: draft.notes, errors, rows: 2, hint: draft.result === 'Fail' ? 'Record what you saw. You can report a defect next.' : draft.result === 'Blocked' ? 'Blocked means the check couldn’t be run, not that it failed.' : '' })}
      <div class="form-actions">${U.submit({ form, saving: s.saving, label: s.error && s.error.status !== 422 ? `Save ${draft.result || 'result'} again` : `Save ${draft.result || 'result'}` })}
        <button type="button" class="button is-quiet" data-action="discard" data-form-key="${form}" data-code="${item.code}" id="${form}-discard">Discard</button>
        ${BG.prefs.values.shortcuts ? html`<span class="hint keys-hint"><kbd>Ctrl</kbd> <kbd>Enter</kbd> saves, <kbd>Esc</kbd> keeps the draft and closes</span>` : ''}</div>
    </form>`;
  }

  const standingOn = (d, build, db) => {
    const s = R.standing(d, build, db.builds);
    return !s ? d.status : s.unresolved ? 'unresolved on this build' : s.dispositioned ? d.disposition.kind : 'verified on this build';
  };

  /* Reports tied to this check by an observation on this build. */
  const linkedDefects = (build, item, db) => db.defects.filter((d) => d.observations.some((o) => o.buildId === build.id && o.code === item.code));

  function afterFailure(build, item, db, state) {
    if (R.resultOf(item) !== 'Fail') return '';
    if (linkedDefects(build, item, db).some((d) => R.standing(d, build, db.builds).unresolved)) return '';
    const form = `link-${build.id}-${item.code}`;
    const s = state.form(form);
    const open = db.defects.filter((d) => d.project === build.project && !d.disposition);
    const draft = BG.drafts.get(form) || {};
    return html`<div class="after-fail" data-key="after-${item.code}">
      <p><strong>No defect is linked to this failure.</strong> Report it with the details filled in, or link one that’s already known.</p>
      <a class="button" id="report-${item.code}" href="${U.href.report(build, item.code)}">${icon('defect')}Report defect</a>
      ${open.length ? html`<form class="link-form" data-form="link" data-build="${build.id}" data-code="${item.code}" novalidate>
        ${U.saveError(form, s.error, { context: U.buildName(build) })}
        ${U.select({ form, name: 'defectId', label: 'Existing defect', value: draft.defectId, errors: s.error && s.error.fields, placeholder: 'Choose a defect', choices: open.map((d) => ({ value: d.id, label: `${d.id} ${d.title}` })) })}
        <button type="submit" class="button" id="${form}-submit"${attr('aria-disabled="true"', s.saving)}>${s.saving ? 'Saving…' : 'Link defect'}</button></form>` : ''}
    </div>`;
  }

  function checkRow(build, item, db, state) {
    const key = `${build.id}:${item.code}`;
    const row = state.row(key);
    const form = `record-${build.id}-${item.code}`;
    const s = state.form(form);
    const draft = BG.drafts.get(form);
    const hasDraft = Boolean(draft && (draft.result || (draft.notes || '').trim()));
    const latest = R.current(item);
    const outcome = R.resultOf(item);
    const earlier = comparable(build, db)
      .map((b) => ({ b, item: b.items.find((i) => i.code === item.code) }))
      .filter((x) => x.item && R.current(x.item))
      .slice(0, 4);
    const defects = db.defects.filter((d) => (d.code === item.code && R.standing(d, build, db.builds)) || linkedDefects(build, item, db).includes(d));
    const id = `check-${item.code}`;
    return html`<li class="check ${row.open ? 'is-open' : ''}" id="${id}" data-code="${item.code}" data-result="${outcome}">
      <div class="check-row">
        <span class="id check-code">${item.code}</span>
        <div class="check-main">
          <h3><button type="button" class="check-title" id="${id}-title" data-action="toggle-check" data-code="${item.code}" aria-expanded="${row.open ? 'true' : 'false'}" aria-controls="${id}-detail">${item.title}</button>${item.required ? '' : html`<span class="optional">Optional</span>`}</h3>
          ${latest ? html`<p class="observation">${latest.notes ? html`<span>${latest.notes}</span>` : ''}<span class="muted">${stamp(latest.at)}${item.attempts.length > 1 ? `, attempt ${latest.seq}` : ''}${latest.corrected ? ', corrected' : ''}</span></p>` : ''}
        </div>
        <div class="check-result">${U.result(outcome)}${s.saving ? html`<span class="save-state"><span class="spinner" aria-hidden="true"></span>Saving…</span>` : hasDraft ? html`<span class="save-state is-draft">${icon('draft')}Unsaved ${draft.result || 'note'}</span>` : row.saved ? html`<span class="save-state is-saved">${icon('check')}Saved</span>` : ''}</div>
        <div class="check-actions">${latest
          ? html`<button type="button" class="button is-small" id="${id}-retest" data-action="record" data-code="${item.code}" aria-label="Retest ${item.code}">Retest</button>
             <button type="button" class="button is-small is-quiet" id="${id}-history" data-action="history" data-code="${item.code}" aria-label="History of ${item.code}" aria-expanded="${row.open ? 'true' : 'false'}" aria-controls="${id}-detail">History</button>`
          : html`<button type="button" class="button is-small is-pass" id="${id}-pass" data-action="pass" data-code="${item.code}" aria-label="Pass ${item.code}"${attr('aria-disabled="true"', s.saving)}>Pass</button>
             <button type="button" class="button is-small is-fail" id="${id}-fail" data-action="record" data-result="Fail" data-code="${item.code}" aria-label="Fail ${item.code}">Fail</button>
             <button type="button" class="button is-small is-halt" id="${id}-blocked" data-action="record" data-result="Blocked" data-code="${item.code}" aria-label="Blocked ${item.code}">Blocked</button>`}</div>
      </div>
      ${row.open ? html`<div class="check-detail" id="${id}-detail">
        ${row.recording ? recordForm(build, item, state) : ''}
        ${afterFailure(build, item, db, state)}
        <div class="detail-grid">
          <section><h4>How to check</h4><p>${item.steps}</p><p class="muted">Expect: ${item.expected}</p><p class="muted">${item.priority} priority, ${item.required ? 'required' : 'optional'}.</p>
            ${row.recording ? '' : html`<button type="button" class="button is-small" data-action="record" data-code="${item.code}" id="${id}-note">${latest ? 'Retest with a note' : 'Record with a note'}</button>`}</section>
          <section><h4>History on this build</h4>${item.attempts.length ? html`<ol class="attempts">${item.attempts.map((a, i) => attemptEntry(a, i, item.attempts.length))}</ol>` : html`<p class="muted">Pending. No attempt recorded on Build ${build.number}.</p>`}
            ${defects.length ? html`<p class="linked">Linked: ${defects.map((d, i) => html`${i ? ', ' : ''}${U.defectLink(d)} <span class="muted">${standingOn(d, build, db)}</span>`)}</p>` : ''}</section>
          ${earlier.length ? html`<section><h4>On earlier builds</h4><ul class="earlier">${earlier.map(({ b, item: i }) => html`<li><a class="link num" href="${U.href.build(b, i.code)}">${b.number}</a>${U.result(R.resultOf(i))}<span class="earlier-note">${R.current(i).notes || ''}</span></li>`)}</ul><p class="hint">For comparison only. These don’t count here.</p></section>` : ''}
        </div></div>` : ''}
    </li>`;
  }

  const linkedLine = ({ defect, standing }) =>
    html`<li>${U.defectLink(defect)} ${defect.title} <span class="muted">${defect.severity}, ${standing.unresolved ? 'unresolved' : standing.dispositioned ? defect.disposition.kind : 'verified on this build'}</span></li>`;

  views.build = (route, db, state) => {
    const build = db.builds.find((b) => b.slug === route.params.slug);
    if (!build) return views.missing('Build not found', 'It may not exist in this scenario. Pick another from the build list.', '#/builds', 'Open Builds');
    const verdict = R.evaluate(build, db);
    const previous = comparable(build, db)[0];
    const unsaved = build.items.filter((i) => {
      const d = BG.drafts.get(`record-${build.id}-${i.code}`);
      return d && (d.result || (d.notes || '').trim());
    });
    const events = db.events.filter((e) => e.buildId === build.id).reverse();
    const shown = state.more ? events : events.slice(0, 8);
    const quiet = verdict.defects.filter((d) => !(d.standing.unresolved && d.defect.severity === 'Critical'));
    const blockedBy = reasons(build, verdict);
    return {
      title: `Build ${build.number}, ${U.target(build)}`,
      body: html`
        <header class="page-head build-head">
          <div><a class="back" href="#/builds">${icon('back')}Builds</a>
            <h1 tabindex="-1">Build ${build.number}</h1>
            <p class="build-meta"><span>${U.target(build)}</span><span class="id">${build.branch}</span></p></div>
          <div class="head-actions"><a class="button" href="${U.href.report(build)}">${icon('defect')}Report defect</a>${previous ? html`<a class="button" href="${U.href.compare(previous, build)}">${icon('compare')}Compare with ${previous.number}</a>` : ''}</div>
        </header>
        ${state.notice ? html`<p class="notice">${icon('check')}<span>${state.notice}</span></p>` : ''}
        <div class="build-layout">
          <aside class="summary panel" aria-label="Build summary">
            <div class="verdict is-${U.READINESS_STYLE[verdict.readiness][0]}">
              <h2>${icon(U.READINESS_STYLE[verdict.readiness][1])}${verdict.readiness}</h2>
              <p>${verdict.counts.required ? `${passed(verdict)}.` : 'This checklist has no required checks. Fix the template before testing.'}</p>
              ${U.strip(build)}
            </div>
            ${blockedBy.length ? html`<section class="why"><h3>Why sign-off is unavailable</h3><ul class="reasons">${blockedBy}</ul></section>` : ''}
            ${signoffBlock(build, verdict, state)}
            <details class="build-facts" data-key="facts"${attr('open', !state.narrow)}><summary>Build details</summary>
              ${quiet.length ? html`<h4>Linked defects</h4><ul class="plain">${quiet.slice(0, 5).map(linkedLine)}</ul>${quiet.length > 5 ? html`<details class="past" data-key="more-defects"><summary>${quiet.length - 5} more</summary><ul class="plain">${quiet.slice(5).map(linkedLine)}</ul></details>` : ''}` : ''}
              <dl class="facts is-stacked"><div><dt>Commit</dt><dd>${build.commit ? html`<span class="id">${build.commit}</span>` : html`<span class="muted">Not given</span>`}</dd></div>
              <div><dt>Registered</dt><dd>${stamp(build.createdAt)}</dd></div><div><dt>Revision</dt><dd>${build.revision}</dd></div>${build.notes ? html`<div><dt>Notes</dt><dd>${build.notes}</dd></div>` : ''}</dl></details>
          </aside>
          <section class="checklist" aria-labelledby="checklist-title">
            <div class="checklist-head"><h2 id="checklist-title">Checklist</h2>
              <p class="save-summary ${unsaved.length ? 'is-draft' : ''}">${unsaved.length ? html`${icon('draft')}${format.plural(unsaved.length, 'unsaved entry', 'unsaved entries')}: ${unsaved.map((i) => i.code).join(', ')}` : `All entries saved at revision ${build.revision}`}</p>
              ${BG.prefs.values.shortcuts ? html`<p class="keys keys-hint"><span><kbd>J</kbd> <kbd>K</kbd> move</span><span><kbd>P</kbd> Pass</span><span><kbd>F</kbd> Fail</span><span><kbd>B</kbd> Blocked</span><span><kbd>H</kbd> History</span><span><kbd>?</kbd> all keys</span></p>` : ''}</div>
            <ol class="checks panel is-flush">${build.items.map((item) => checkRow(build, item, db, state))}</ol>
            <details class="build-timeline" data-key="timeline"${attr('open', !state.narrow)}><summary><h2>Build timeline</h2></summary>
              <ol class="timeline">${shown.map((e) => U.event(e, db, { hideBuild: true }))}</ol>
              ${events.length > shown.length ? html`<button type="button" class="button is-small" id="more-events" data-action="more">Show ${events.length - shown.length} earlier</button>` : ''}</details>
          </section>
        </div>`,
    };
  };

  views.missing = (title, text, link, label) => ({
    title,
    body: html`<header class="page-head"><h1 tabindex="-1">${title}</h1></header><div class="empty"><p>${text}</p><a class="button" href="${link}">${label}</a></div>`,
  });
  BG.comparable = comparable;
  BG.newestFirst = newestFirst;
})(window);
