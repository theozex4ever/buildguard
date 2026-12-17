/* Defects, comparison, activity and settings. */
(function (root) {
  'use strict';
  const BG = root.BG;
  const { html, attr, icon, stamp, format, rules: R, ui: U, ops: O } = BG;
  const views = BG.views;

  const OUTCOME = { reported: 'Reported', reproduced: 'Still reproduces', verified: 'Fix verified' };
  const settled = (d) => ['Verified', 'Closed'].includes(d.status);
  const buildOf = (db, id) => db.builds.find((b) => b.id === id);

  /* ---------- Defect list ---------- */
  views.defects = (route, db) => {
    const q = route.query;
    const term = (q.q || '').trim().toLowerCase();
    const rows = db.defects
      .filter(
        (d) =>
          (!term || d.id.toLowerCase().includes(term) || d.title.toLowerCase().includes(term)) &&
          (!q.severity || d.severity === q.severity) &&
          (!q.priority || d.priority === q.priority) &&
          (!q.status || (q.status === 'unresolved' ? !settled(d) : d.status === q.status)) &&
          (!q.build || buildOf(db, d.originBuildId).slug === q.build)
      )
      .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt) || b.id.localeCompare(a.id));
    const filtered = Boolean(term || q.severity || q.priority || q.status || q.build);
    const origins = [...new Set(db.defects.map((d) => d.originBuildId))].map((id) => buildOf(db, id)).sort(BG.newestFirst);
    const report = html`<a class="button is-primary" href="#/defects/new">${icon('plus')}Report defect</a>`;
    return {
      title: 'Defects',
      status: filtered ? `${format.plural(rows.length, 'defect')} shown` : '',
      body: html`
        <header class="page-head"><h1 tabindex="-1">Defects</h1>${db.builds.length ? report : ''}</header>
        ${db.defects.length ? html`<form class="filters" data-form="filters" role="search" aria-label="Filter defects">
          ${U.search('ID or title', q.q)}
          ${U.filter('status', 'Status', q.status, [{ value: 'unresolved', label: 'Any unresolved' }, ...R.STATUSES.map((s) => ({ value: s, label: s }))])}
          ${U.filter('severity', 'Severity', q.severity, R.SEVERITIES)}
          ${U.filter('priority', 'Priority', q.priority, R.PRIORITIES)}
          ${U.filter('build', 'Origin build', q.build, origins.map((b) => ({ value: b.slug, label: `${b.number} ${U.target(b)}` })))}
          ${filtered ? html`<button type="button" class="button is-quiet" id="clear-filters" data-action="clear-filters">Clear filters</button>` : ''}
          <p class="filter-count">${filtered ? `${rows.length} of ${db.defects.length} defects` : format.plural(db.defects.length, 'defect')}, last updated first</p></form>` : ''}
        ${!db.defects.length
          ? U.empty('No defects reported', db.builds.length ? 'Report one from a failed check, or on its own while exploring.' : 'Register a build first. Each defect needs the build it was found on.', db.builds.length ? report : U.registerButton(false))
          : !rows.length
          ? U.empty('No defects match', 'Try other words or clear the filters.', html`<button type="button" class="button" id="clear-empty" data-action="clear-filters">Clear filters</button>`)
          : html`<div class="panel is-flush"><table class="table defects" role="table">
            <thead role="rowgroup"><tr role="row">${['Defect', 'Title', 'Severity', 'Priority', 'Status', 'Origin', 'Latest observation', 'Updated'].map((h) => html`<th scope="col" role="columnheader">${h}</th>`)}</tr></thead>
            <tbody role="rowgroup">${rows.map((d) => {
              const last = d.observations[d.observations.length - 1];
              return html`<tr role="row" data-key="defect-${d.id}">
                <th scope="row" role="rowheader" class="cell-id"><a class="link id is-cover" href="${U.href.defect(d)}">${d.id}</a></th>
                <td role="cell" class="cell-title">${d.title}</td>
                <td role="cell" class="cell-sev">${U.severity(d.severity)}</td>
                <td role="cell" class="cell-pri"><span class="sr-label">Priority </span>${d.priority}</td>
                <td role="cell" class="cell-status">${U.defectStatus(d)}</td>
                <td role="cell" class="cell-origin"><span class="sr-label">Origin </span><span class="num">${buildOf(db, d.originBuildId).number}</span></td>
                <td role="cell" class="cell-obs">${OUTCOME[last.outcome]} on <span class="num">${buildOf(db, last.buildId).number}</span></td>
                <td role="cell" class="cell-date muted">${stamp(d.updatedAt)}</td></tr>`;
            })}</tbody></table></div>`}`,
    };
  };

  /* ---------- Report a defect ---------- */
  views.report = (route, db, state) => {
    if (!db.builds.length) return views.missing('Register a build first', 'Each defect needs the build it was found on.', '#/builds/new', 'Register build');
    const source = db.builds.find((b) => b.slug === route.query.build);
    const item = source && source.items.find((i) => i.code === route.query.check);
    const attempt = item && R.current(item);
    const form = `report-${source ? source.id : 'new'}-${item ? item.code : 'exploratory'}`;
    const s = state.form(form);
    const note = attempt ? attempt.notes : '';
    const value = {
      buildId: source ? source.id : '',
      title: item ? note.split(/(?<=[.!?])\s/)[0].replace(/[.]$/, '').slice(0, 90) : '',
      steps: item ? item.steps : '', expected: item ? item.expected : '', actual: note,
      ...(BG.drafts.get(form) || {}),
    };
    const errors = s.error && s.error.fields;
    const common = { form, errors };
    const origin = db.builds.find((b) => b.id === Number(value.buildId));
    return {
      title: 'Report defect',
      body: html`
        <header class="page-head"><div>${source ? html`<a class="back" href="${U.href.build(source, item && item.code)}">${icon('back')}Build ${source.number}</a>` : html`<a class="back" href="#/defects">${icon('back')}Defects</a>`}<h1 tabindex="-1">Report defect</h1></div></header>
        <div class="form-layout">
          <form class="panel form" data-form="report" data-key="${form}" data-form-key="${form}" data-code="${item ? item.code : ''}" data-source="${source ? source.id : ''}" novalidate>
            ${U.saveError(form, s.error, { context: source ? U.buildName(source) : 'The workspace', what: 'report' })}
            ${item
              ? html`<p class="form-context">From ${item.code} on Build ${source.number}, ${U.target(source)}. Check the details before saving.</p>`
              : U.select({ ...common, name: 'buildId', label: 'Found on', value: value.buildId, placeholder: 'Choose a build', choices: [...db.builds].sort(BG.newestFirst).map((b) => ({ value: b.id, label: `Build ${b.number}, ${U.target(b)}` })) })}
            ${U.input({ ...common, name: 'title', label: 'Title', value: value.title })}
            ${U.choice({ ...common, name: 'severity', label: 'Severity, the impact on players', value: value.severity, choices: R.SEVERITIES })}
            ${U.choice({ ...common, name: 'priority', label: 'Priority, how soon to fix it', value: value.priority, choices: R.PRIORITIES })}
            ${U.textarea({ ...common, name: 'steps', label: 'Steps', value: value.steps, rows: 3 })}
            <div class="field-row">
              ${U.textarea({ ...common, name: 'expected', label: 'Expected', value: value.expected, rows: 3 })}
              ${U.textarea({ ...common, name: 'actual', label: 'Actual', value: value.actual, rows: 3 })}
            </div>
            <div class="form-actions">${U.submit({ form, saving: s.saving, label: 'Report defect' })}<a class="button is-quiet" href="${source ? U.href.build(source, item && item.code) : '#/defects'}">Cancel</a>${U.draftNote(form)}</div>
          </form>
          <aside class="side-notes" aria-label="Effect of this report">
            <h2>Effect on sign-off</h2>
            <div role="status"><p>${value.severity === 'Critical'
              ? `Blocks ${origin ? `Build ${origin.number}` : 'the build'} and carries to later ${origin ? `${U.target(origin)} ` : ''}builds until the fix is verified there.`
              : value.severity ? `${value.severity} doesn’t block sign-off. It shows as a warning to acknowledge on this build.` : 'Critical blocks sign-off. Other severities need to be acknowledged.'}</p></div>
            <p>Priority never changes whether a build can be signed off.</p>
            ${attempt ? html`<h3>Linked evidence</h3><p>${item.code}, attempt ${attempt.seq} on Build ${source.number}. Recorded ${stamp(attempt.at, true)}.</p>${U.result(attempt.result)}` : ''}
          </aside>
        </div>`,
    };
  };

  /* ---------- Defect detail ---------- */
  views.defect = (route, db, state) => {
    const d = db.defects.find((x) => x.id === route.params.id);
    if (!d) return views.missing('Defect not found', 'It may not exist in this scenario. Pick another from the list.', '#/defects', 'Open Defects');
    const origin = buildOf(db, d.originBuildId);
    const form = `observe-${d.id}`;
    const s = state.form(form);
    const draft = BG.drafts.get(form) || {};
    const candidates = db.builds.filter((b) => R.sameTarget(b, origin) && b.number >= origin.number || d.observations.some((o) => o.buildId === b.id)).sort(BG.newestFirst);
    const seen = O.lastSeen(db, d, origin);
    const later = candidates.filter((b) => R.sameTarget(b, origin) && b.number > seen.number);
    const from = db.builds.find((b) => b.slug === route.query.verify);
    const buildId = Number(draft.buildId) || (from && from.id) || (later[0] && later[0].id) || '';
    const tested = buildOf(db, buildId);
    const testedItem = tested && d.code && tested.items.find((i) => i.code === d.code);
    const standings = db.builds
      .map((b) => ({ b, st: R.standing(d, b, db.builds) }))
      .filter((x) => x.st)
      .sort((a, b) => a.b.number - b.b.number || a.b.id - b.b.id);
    const statusForm = `status-${d.id}`;
    const st = state.form(statusForm);
    const statusDraft = BG.drafts.get(statusForm) || {};
    const events = db.events.filter((e) => e.defectId === d.id).reverse();
    const moves = {
      Open: ['In Progress', 'Ready for Verification'], Reopened: ['In Progress', 'Ready for Verification'],
      'In Progress': ['Ready for Verification'], Verified: ['Closed'],
    }[d.status] || [];
    const MOVE_LABEL = { 'In Progress': 'Start progress', 'Ready for Verification': 'Mark ready for verification', Closed: 'Close defect' };

    return {
      title: `${d.id} ${d.title}`,
      body: html`
        <header class="page-head defect-head"><div>
          ${from ? html`<a class="back" href="${U.href.build(from)}">${icon('back')}Build ${from.number}</a>` : html`<a class="back" href="#/defects">${icon('back')}Defects</a>`}
          <h1 tabindex="-1"><span class="id">${d.id}</span> ${d.title}</h1>
          <p class="build-meta">${U.severity(d.severity)}<span>${d.priority} priority</span>${U.defectStatus(d)}</p></div></header>
        ${state.notice ? html`<p class="notice">${icon('check')}<span>${state.notice}</span></p>` : ''}
        <div class="defect-layout">
          <div class="defect-main">
            <section class="panel" aria-labelledby="report-title"><h2 id="report-title" class="panel-title">Report</h2>
              <dl class="report"><div><dt>Steps</dt><dd>${d.steps}</dd></div><div><dt>Expected</dt><dd>${d.expected}</dd></div><div><dt>Actual</dt><dd>${d.actual}</dd></div></dl>
              ${d.disposition ? html`<p class="disposition"><strong>${d.disposition.kind}.</strong> ${d.disposition.reason} ${d.disposition.duplicateOf ? html`Original: <a class="link id" href="#/defects/${d.disposition.duplicateOf}">${d.disposition.duplicateOf}</a>` : ''}</p>` : ''}
              ${d.evidence.length ? d.evidence.map((e) => html`<figure class="log"><figcaption><span class="id">${e.name}</span><span class="tag">Simulated evidence</span></figcaption><pre tabindex="0" aria-label="${e.name}">${e.text}</pre></figure>`) : ''}
            </section>
            <section class="panel" aria-labelledby="obs-title"><h2 id="obs-title" class="panel-title">Seen on builds</h2>
              <ol class="observations">${d.observations.map((o, i) => {
                const b = buildOf(db, o.buildId);
                return html`<li data-key="obs-${i}"><span class="event-icon ${o.outcome === 'verified' ? 'is-ready' : 'is-blocked'}">${icon(o.outcome === 'verified' ? 'check' : 'cross')}</span><div><p><strong>${OUTCOME[o.outcome]}</strong> on ${U.buildLink(b, o.code)}, ${U.target(b)}</p><p>${o.notes}</p><p class="muted small">${stamp(o.at)}</p></div></li>`;
              })}</ol></section>
            ${d.disposition ? '' : html`<section class="panel" aria-labelledby="${form}-title"><h2 id="${form}-title" class="panel-title" tabindex="-1">${settled(d) ? 'Record it again' : 'Verify the fix'}</h2>
              ${!later.length && !settled(d)
                ? html`<p>A fix has to be checked on a build newer than ${seen.number}. Register a later ${U.target(origin)} build, then verify it here.</p><a class="button" href="#/builds/new">${icon('plus')}Register build</a>`
                : html`<form class="form" data-form="observe" data-defect="${d.id}" novalidate>
                  ${U.saveError(form, s.error, { context: tested ? `${d.id} or Build ${tested.number}` : d.id, what: 'notes' })}
                  ${U.select({ form, name: 'buildId', label: 'Build you tested', value: buildId, placeholder: 'Choose a build', errors: s.error && s.error.fields, choices: candidates.map((b) => ({ value: b.id, label: `Build ${b.number}, ${U.target(b)}` })) })}
                  ${testedItem ? html`<p class="form-context">${d.code} on Build ${tested.number}: ${U.result(R.resultOf(testedItem))} <span class="muted">${R.current(testedItem) ? R.current(testedItem).notes : 'No attempt yet. You can run it first from the checklist.'}</span></p>` : ''}
                  ${U.choice({ form, name: 'outcome', label: 'What you saw', value: draft.outcome, errors: s.error && s.error.fields, choices: [{ value: 'verified', label: 'Fix verified', icon: 'check', tone: 'pass' }, { value: 'reproduced', label: 'Still reproduces', icon: 'cross', tone: 'fail' }] })}
                  ${U.textarea({ form, name: 'notes', label: 'How you tested it', value: draft.notes, errors: s.error && s.error.fields, rows: 3 })}
                  <div class="form-actions">${U.submit({ form, saving: s.saving, label: draft.outcome === 'reproduced' ? 'Save and reopen' : draft.outcome === 'verified' && tested ? `Verify on Build ${tested.number}` : 'Save observation' })}${U.draftNote(form)}</div>
                  <p class="hint">This doesn’t change any checklist result or any earlier build.</p></form>`}
            </section>`}
          </div>
          <aside class="defect-side" aria-label="Status and effect">
            <section class="panel"><h2 class="panel-title">Status</h2>
              <p class="status-now">${d.status}</p>
              <p class="hint">${{
                Open: 'Nobody has claimed a fix yet.', 'In Progress': 'A fix is being worked on.',
                'Ready for Verification': `${d.claimedBuildId ? `A fix is claimed in Build ${buildOf(db, d.claimedBuildId).number}. ` : 'A fix is claimed. '}It stays unresolved until QA verifies it.`,
                Verified: 'QA confirmed the fix on a specific build.', Reopened: 'The problem was seen again.', Closed: 'Investigation and verification are complete.',
              }[d.status]}</p>
              ${moves.length ? html`<form data-form="status" data-defect="${d.id}" class="status-form" novalidate>
                ${U.saveError(statusForm, st.error, { context: d.id, what: 'choices' })}
                ${moves.includes('Ready for Verification') && later.length ? U.select({ form: statusForm, name: 'claimedBuildId', label: 'Fix claimed in', value: statusDraft.claimedBuildId || later[0].id, choices: later.map((b) => ({ value: b.id, label: `Build ${b.number}` })) }) : ''}
                <div class="form-actions">${moves.map((m) => html`<button type="submit" class="button" id="move-${m.toLowerCase().replace(/ /g, '-')}" name="status" value="${m}"${attr('aria-disabled="true"', st.saving)}>${st.saving === m ? 'Saving…' : MOVE_LABEL[m]}</button>`)}</div></form>` : ''}
            </section>
            <section class="panel"><h2 class="panel-title">Effect on each build</h2>
              <ul class="effects">${standings.map(({ b, st: x }) => html`<li data-key="effect-${b.id}"><a class="link" href="${U.href.build(b)}">${b.number}</a><span class="muted">${U.target(b)}</span>${x.unresolved
                ? html`<span class="state ${d.severity === 'Critical' ? 'is-blocked' : 'is-warn'}">${icon(d.severity === 'Critical' ? 'stop' : 'warning')}<span>${d.severity === 'Critical' ? 'Blocks' : 'Warning'}</span></span>`
                : html`<span class="state is-ready">${icon('check')}<span>${x.dispositioned ? 'No effect' : 'Verified'}</span></span>`}</li>`)}</ul>
              <p class="hint">Verifying a later build never clears an earlier one.</p></section>
            <section class="panel"><h2 class="panel-title">Origin</h2>
              <dl class="facts is-stacked"><div><dt>Build</dt><dd>${U.buildLink(origin, d.code)}, ${U.target(origin)}</dd></div><div><dt>Check</dt><dd>${d.code ? html`<a class="link id" href="${U.href.build(origin, d.code)}">${d.code}</a>, attempt ${d.attemptSeq}` : 'Exploratory'}</dd></div><div><dt>Reported</dt><dd>${stamp(d.createdAt)}</dd></div></dl></section>
            <details class="panel" data-key="defect-timeline"><summary><h2 class="panel-title">Timeline</h2></summary><ol class="timeline">${events.map((e) => U.event(e, db))}</ol></details>
          </aside>
        </div>`,
    };
  };

  /* ---------- Compare ---------- */
  views.compare = (route, db) => {
    const builds = [...db.builds].sort(BG.newestFirst);
    const comparableTargets = builds.filter((b) => BG.comparable(b, db).length);
    const target = builds.find((b) => b.slug === route.query.target) || comparableTargets[0];
    const bases = target ? BG.comparable(target, db) : [];
    const base = bases.find((b) => b.slug === route.query.base) || bases[0];
    const all = route.query.show === 'all';
    const head = html`<header class="page-head"><h1 tabindex="-1">Compare builds</h1></header>`;
    if (!target) {
      return { title: 'Compare', body: html`${head}${U.empty('Nothing to compare yet', 'Comparison needs two builds with the same platform and configuration.', U.registerButton(false))}` };
    }
    const picker = html`<form class="filters" data-form="filters" aria-label="Builds to compare">
      <div class="filter is-wide"><label for="filter-target">Build</label><span class="select"><select class="control" id="filter-target" data-filter="target">${builds.map((b) => html`<option value="${b.slug}"${attr('selected', b === target)}>${b.number}, ${U.target(b)}</option>`)}</select>${icon('chevron')}</span></div>
      <div class="filter is-wide"><label for="filter-base">Compared with</label><span class="select"><select class="control" id="filter-base" data-filter="base"${attr('disabled', !bases.length)}>${bases.length ? bases.map((b) => html`<option value="${b.slug}"${attr('selected', b === base)}>${b.number}, ${U.target(b)}</option>`) : html`<option>No earlier build</option>`}</select>${icon('chevron')}</span></div>
      <label class="check-label filter-toggle"><input type="checkbox" id="filter-show" data-filter="show" value="all"${attr('checked', all)}><span>Show unchanged</span></label></form>`;
    if (!base) {
      return { title: 'Compare', body: html`${head}${picker}${U.empty('No earlier build to compare', `Build ${target.number} is the first ${U.target(target)} build. Only builds with the same platform and configuration are compared.`)}` };
    }
    const result = R.compare(base, target, db);
    const groups = result.groups.filter((g) => g.rows.length && (all || !g.hiddenByDefault));
    const unchanged = result.groups.find((g) => g.id === 'unchanged').rows.length;
    const defects = result.defects.filter((d) => all || d.changed);
    const verdicts = [base, target].map((b) => R.evaluate(b, db));
    const side = (item, build) => {
      const a = R.current(item);
      return html`<div class="side"><div class="side-head">${U.result(R.resultOf(item))}<a class="link small" href="${U.href.build(build, item.code)}">${a ? 'Evidence' : 'Open check'}<span class="sr-only"> for ${item.code} on Build ${build.number}</span></a></div>${a && a.notes ? html`<p>${a.notes}</p>` : ''}</div>`;
    };
    const standingText = (x) => (!x ? html`<span class="muted">Not applicable</span>` : x.unresolved ? html`<span class="state is-blocked">${icon('cross')}<span>Unresolved</span></span>` : html`<span class="state is-ready">${icon('check')}<span>${x.dispositioned ? 'Dispositioned' : 'Verified'}</span></span>`);
    return {
      title: `Compare ${base.number} and ${target.number}`,
      status: `Comparing Build ${target.number} with Build ${base.number}`,
      body: html`${head}${picker}
        <div class="panel is-flush compare">
          <div class="compare-head"><span class="sr-only">Check</span><span></span>${[base, target].map((b, i) => html`<div><a class="link compare-build" href="${U.href.build(b)}">Build ${b.number}</a>${U.readiness(verdicts[i].readiness)}</div>`)}</div>
          ${groups.map((g) => html`<section data-key="group-${g.id}" aria-labelledby="group-${g.id}"><h2 class="group-title" id="group-${g.id}">${g.title} <span class="count">${g.rows.length}</span></h2>
            ${g.id === 'fixed' ? html`<p class="group-note">The check went from Fail to Pass. Defect verification is recorded separately, below.</p>` : ''}
            <ul class="compare-rows">${g.rows.map((r) => html`<li data-key="cmp-${r.code}"><div class="compare-check"><span class="id">${r.code}</span><span>${r.title}</span></div>${side(r.before, base)}${side(r.after, target)}</li>`)}</ul></section>`)}
          ${!groups.length ? html`<p class="none">No check changed between these builds.</p>` : ''}
          ${!all && unchanged ? html`<p class="group-note is-foot">${format.plural(unchanged, 'unchanged pass', 'unchanged passes')} hidden. Turn on Show unchanged to see them.</p>` : ''}
          <section aria-labelledby="group-defects"><h2 class="group-title" id="group-defects">Defect changes <span class="count">${defects.length}</span></h2>
            ${defects.length ? html`<ul class="compare-rows">${defects.map((x) => html`<li data-key="cmp-${x.defect.id}"><div class="compare-check">${U.defectLink(x.defect)}<span>${x.defect.title}</span></div><div class="side">${standingText(x.before)}</div><div class="side">${standingText(x.after)}</div></li>`)}</ul>` : html`<p class="none">No defect changed between these builds.</p>`}</section>
        </div>`,
    };
  };

  /* ---------- Activity ---------- */
  const TYPES = [{ value: 'build', label: 'Registrations' }, { value: 'result', label: 'Results' }, { value: 'defect', label: 'Defects' }, { value: 'signoff', label: 'Sign-offs' }];
  views.activity = (route, db, state) => {
    const q = route.query;
    const build = db.builds.find((b) => b.slug === q.build);
    const events = db.events.filter((e) => (!build || e.buildId === build.id) && (!q.type || e.type === q.type)).reverse();
    const shown = state.more ? events : events.slice(0, 40);
    const days = [];
    shown.forEach((e) => {
      const key = format.dayKey(e.at);
      if (!days.length || days[days.length - 1].key !== key) days.push({ key, at: e.at, events: [] });
      days[days.length - 1].events.push(e);
    });
    const filtered = Boolean(q.build || q.type);
    return {
      title: 'Activity',
      status: filtered ? `${format.plural(events.length, 'event')} shown` : '',
      body: html`<header class="page-head"><h1 tabindex="-1">Activity</h1></header>
        ${db.events.length ? html`<form class="filters" data-form="filters" role="search" aria-label="Filter activity">
          ${U.filter('build', 'Build', q.build, [...db.builds].sort(BG.newestFirst).map((b) => ({ value: b.slug, label: `${b.number} ${U.target(b)}` })))}
          ${U.filter('type', 'Event', q.type, TYPES)}
          ${filtered ? html`<button type="button" class="button is-quiet" id="clear-filters" data-action="clear-filters">Clear filters</button>` : ''}
          <p class="filter-count">${format.plural(events.length, 'event')}, newest first</p></form>` : ''}
        ${!db.events.length ? U.empty('No activity yet', 'Registrations, results, defects and sign-offs will appear here.', U.registerButton(false))
          : !events.length ? U.empty('No events match', 'This build has no events of that type.', html`<button type="button" class="button" id="clear-empty" data-action="clear-filters">Clear filters</button>`)
          : html`<div class="days">${days.map((d) => html`<section data-key="day-${d.key}"><h2 class="day">${format.heading(d.at)}</h2><ol class="timeline">${d.events.map((e) => U.event(e, db, { timeOnly: true }))}</ol></section>`)}</div>
            ${events.length > shown.length ? html`<button type="button" class="button" id="more-events" data-action="more">Show ${events.length - shown.length} earlier</button>` : ''}`}`,
    };
  };

  /* ---------- Settings ---------- */
  const SHORTCUTS = [
    ['Anywhere', [['G then O, B, D, C, A or S', 'Open Overview, Builds, Defects, Compare, Activity or Settings'], ['N', 'Register a build'], ['/', 'Search the list'], ['?', 'Show these shortcuts'], ['.', 'Open prototype controls']]],
    ['On a checklist', [['J or K', 'Next or previous check'], ['U', 'Next pending check'], ['P', 'Pass. A retest opens the note first'], ['F', 'Fail, then describe it'], ['B', 'Blocked, then say why'], ['H', 'Open or close history'], ['A', 'Go to sign-off']]],
    ['In a note', [['Ctrl or Cmd with Enter', 'Save'], ['Esc', 'Close and keep the draft']]],
  ];
  BG.shortcutList = () => SHORTCUTS.map(([title, rows]) => html`<section class="keys-group"><h3>${title}</h3><dl>${rows.map(([k, v]) => html`<div><dt>${k.split(/( then | or | with |, )/).map((p, i) => (i % 2 ? html`<span class="muted">${p}</span>` : html`<kbd>${p}</kbd>`))}</dt><dd>${v}</dd></div>`)}</dl></section>`);
  views.settings = () => {
    const p = BG.prefs.values;
    return {
      title: 'Settings',
      body: html`<header class="page-head"><h1 tabindex="-1">Settings</h1></header>
        <div class="settings">
          <section class="setting"><div><h2 id="theme-title">Theme</h2><p>System follows your device.</p></div>
            <fieldset class="choice" aria-labelledby="theme-title"><div class="segments">${['dark', 'light', 'system'].map((t) => html`<label class="segment"><input type="radio" name="theme" id="theme-${t}" value="${t}" data-pref="theme"${attr('checked', p.theme === t)}><span>${t[0].toUpperCase() + t.slice(1)}</span></label>`)}</div></fieldset></section>
          <section class="setting"><div><h2 id="keys-title">Single-key shortcuts</h2><p>They pause while you type. Turn them off if they clash with a screen reader or speech input.</p></div>
            <label class="switch"><input type="checkbox" role="switch" id="pref-shortcuts" data-pref="shortcuts" aria-labelledby="keys-title"${attr('checked', p.shortcuts)}><span class="switch-track" aria-hidden="true"></span><span aria-hidden="true">${p.shortcuts ? 'On' : 'Off'}</span></label></section>
          <section class="setting is-tall"><h2>Shortcut reference</h2><div class="keys-list">${BG.shortcutList()}</div></section>
        </div>`,
    };
  };
})(window);
