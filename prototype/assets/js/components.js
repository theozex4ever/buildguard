/* Shared presentational pieces. Each maps to one Jinja macro in M2. */
(function (root) {
  'use strict';
  const BG = root.BG;
  const { html, attr, icon, stamp, format, rules: R } = BG;

  const READINESS_STYLE = {
    Pending: ['pending', 'pending'],
    Testing: ['testing', 'testing'],
    Blocked: ['blocked', 'stop'],
    'Ready with warnings': ['warn', 'warning'],
    Ready: ['ready', 'ready'],
    'Configuration error': ['blocked', 'warning'],
  };
  const RESULT_STYLE = {
    Pass: ['ready', 'check'],
    Fail: ['blocked', 'cross'],
    Blocked: ['halt', 'halt'],
    Pending: ['pending', 'pending'],
  };

  const href = {
    build: (b, code) => `#/builds/${b.slug}${code ? `?check=${code}` : ''}`,
    defect: (d, build) => `#/defects/${d.id}${build ? `?verify=${build.slug}` : ''}`,
    report: (b, code) => `#/defects/new?build=${b.slug}${code ? `&check=${code}` : ''}`,
    compare: (base, target) => `#/compare?base=${base.slug}&target=${target.slug}`,
  };
  const target = (b) => `${b.platform} ${b.configuration}`;
  const buildName = (b) => `Build ${b.number}`;
  const buildLink = (b, code) => html`<a class="link" href="${href.build(b, code)}">${buildName(b)}</a>`;
  const defectLink = (d, build) => html`<a class="link id" href="${href.defect(d, build)}">${d.id}</a>`;

  const readiness = (state) => html`<span class="state is-${READINESS_STYLE[state][0]}">${icon(READINESS_STYLE[state][1])}<span>${state}</span></span>`;
  const result = (state) => html`<span class="state is-${RESULT_STYLE[state][0]}">${icon(RESULT_STYLE[state][1])}<span>${state}</span></span>`;
  const severity = (name) => html`<span class="severity is-${name.toLowerCase()}">${name}</span>`;
  const signoff = (build) =>
    R.currentApproval(build)
      ? html`<span class="state is-approved">${icon('check')}<span>Signed off</span></span>`
      : html`<span class="muted">${build.approvals.length ? 'Out of date' : 'Not signed off'}</span>`;
  const defectStatus = (d) =>
    html`<span class="status">${d.status}${d.disposition ? html`<span class="muted">, ${d.disposition.kind}</span>` : ''}</span>`;

  const tally = (verdict) => `${verdict.counts.passed} of ${verdict.counts.required} required passed`;

  /* Compact run of check results. Shape and text carry state, not colour. */
  function strip(build) {
    const summary = build.items.map((i) => `${i.code} ${R.resultOf(i)}`).join(', ');
    return html`<span class="strip" role="img" aria-label="${summary}">${build.items.map(
      (i) => html`<span class="cell is-${R.resultOf(i).toLowerCase()} ${i.required ? '' : 'is-optional'}">${icon(RESULT_STYLE[R.resultOf(i)][1])}</span>`
    )}</span>`;
  }

  /* Comparable builds stacked by check, so a failure and its fix line up. */
  function trail(builds, focusBuild) {
    const checks = builds[0].items;
    return html`<div class="trail-scroll" tabindex="0" role="region" aria-label="Check trail, scrollable">
      <table class="trail">
        <caption class="sr-only">Current result of each check on recent comparable builds</caption>
        <thead><tr><th scope="col"><span class="sr-only">Build</span></th>${checks.map(
          (c) => html`<th scope="col"><span class="trail-code" aria-hidden="true">${c.code.slice(-2)}</span><abbr title="${c.code} ${c.title}">${c.short}</abbr>${c.required ? '' : html`<span class="trail-optional">optional</span>`}</th>`
        )}</tr></thead>
        <tbody>${builds.map(
          (b) => html`<tr data-key="trail-${b.id}" class="${b === focusBuild ? 'is-focus' : ''}">
            <th scope="row"><a class="link" href="${href.build(b)}">${b.number}</a></th>
            ${b.items.map((i) => {
              const state = R.resultOf(i);
              const note = R.current(i);
              return html`<td><a class="cell is-${state.toLowerCase()} ${i.required ? '' : 'is-optional'}" href="${href.build(b, i.code)}"
                aria-label="${i.code} on Build ${b.number}: ${state}" title="${i.code} ${state}${note && note.notes ? `: ${note.notes}` : ''}">${icon(RESULT_STYLE[state][1])}</a></td>`;
            })}
          </tr>`
        )}</tbody>
      </table>
    </div>`;
  }

  /* Save problems stay next to the work until they are resolved. */
  function saveError(key, error, options) {
    const { what, context, signoff } = options || {};
    if (!error || error.status === 422) return '';
    if (error.code === 'stale_revision') {
      return html`<div class="alert is-warn" role="alert" id="${key}-error">${icon('warning')}<div>
        <p><strong>Not saved. This page is out of date.</strong> ${context || 'It'} changed in another tab. ${signoff ? 'Refresh and review the current evidence before you approve it.' : `Your ${what || 'entries'} are kept here. Refresh, check what changed, then save again.`}</p>
        <button type="button" class="button" id="${key}-refresh" data-action="refresh" data-return="${key}">${icon('refresh')}Refresh this page</button></div></div>`;
    }
    if (error.code === 'refreshed') {
      return html`<div class="alert is-info" role="status" id="${key}-error">${icon('refresh')}<div>
        <p><strong>${signoff ? 'Refreshed. Nothing was signed off.' : `Refreshed. Your ${what || 'entries'} are still unsaved.`}</strong></p>
        ${error.changes.length ? html`<ul>${error.changes.map((c) => html`<li>${c}</li>`)}</ul>` : ''}
        <p>${signoff ? 'Review the evidence, then approve if it still holds.' : 'Save again if they still hold.'}</p></div></div>`;
    }
    if (error.code === 'save_failed') {
      return html`<div class="alert is-error" role="alert" id="${key}-error">${icon('warning')}<div>
        <p><strong>Not saved.</strong> ${error.message} ${signoff ? 'The build isn’t signed off. Try again.' : `Your ${what || 'entries'} are kept here, even if you reload.`}</p></div></div>`;
    }
    return html`<div class="alert is-error" role="alert" id="${key}-error">${icon('warning')}<div><p><strong>Not saved.</strong> ${error.message}</p></div></div>`;
  }

  function fieldShell(o, control) {
    const error = o.errors && o.errors[o.name];
    return html`<div class="field ${o.className || ''} ${error ? 'has-error' : ''}" data-key="field-${o.name}">
      <label for="${o.form}-${o.name}">${o.label}${o.optional ? html` <span class="muted">optional</span>` : ''}</label>
      ${control}
      ${o.hint ? html`<p class="hint" id="${o.form}-${o.name}-hint">${o.hint}</p>` : ''}
      ${error ? html`<p class="field-error" id="${o.form}-${o.name}-error">${icon('warning')}${error}</p>` : ''}
    </div>`;
  }
  const describe = (o) => {
    const ids = [o.hint && `${o.form}-${o.name}-hint`, o.errors && o.errors[o.name] && `${o.form}-${o.name}-error`].filter(Boolean).join(' ');
    return html`${ids ? html` aria-describedby="${ids}"` : ''}${attr('aria-invalid="true"', o.errors && o.errors[o.name])}${attr('aria-required="true"', !o.optional)}`;
  };
  const input = (o) =>
    fieldShell(o, html`<input class="control ${o.mono ? 'is-mono' : ''}" id="${o.form}-${o.name}" name="${o.name}" data-draft="${o.form}" type="text" autocomplete="off"
      ${o.inputmode ? html`inputmode="${o.inputmode}"` : ''} ${o.mono ? html`spellcheck="false"` : ''} ${o.list ? html`list="${o.list}"` : ''} value="${o.value || ''}"${describe(o)}>`);
  const textarea = (o) =>
    fieldShell(o, html`<textarea class="control" id="${o.form}-${o.name}" name="${o.name}" data-draft="${o.form}" rows="${o.rows || 3}"${describe(o)}>${o.value || ''}</textarea>`);
  const select = (o) =>
    fieldShell(o, html`<span class="select"><select class="control" id="${o.form}-${o.name}" name="${o.name}" data-draft="${o.form}"${describe(o)}>
      ${o.placeholder ? html`<option value="">${o.placeholder}</option>` : ''}
      ${o.choices.map((c) => html`<option value="${c.value}"${attr('selected', String(c.value) === String(o.value || ''))}>${c.label}</option>`)}
    </select>${icon('chevron')}</span>`);
  /* Segmented radio group. Native radios keep arrow-key behaviour. */
  function choice(o) {
    const error = o.errors && o.errors[o.name];
    return html`<fieldset class="field choice ${error ? 'has-error' : ''}" data-key="field-${o.name}">
      <legend>${o.label}</legend>
      <div class="segments">${o.choices.map((c, i) => {
        const value = c.value || c;
        return html`<label class="segment ${c.tone ? `is-${c.tone}` : ''}"><input type="radio" id="${o.form}-${o.name}${i ? `-${i}` : ''}" name="${o.form}-${o.name}" data-name="${o.name}" data-draft="${o.form}" value="${value}"${attr('checked', o.value === value)}${error ? html` aria-describedby="${o.form}-${o.name}-error"` : ''}><span>${c.icon ? icon(c.icon) : ''}${c.label || value}</span></label>`;
      })}</div>
      ${o.hint ? html`<p class="hint">${o.hint}</p>` : ''}
      ${error ? html`<p class="field-error" id="${o.form}-${o.name}-error">${icon('warning')}${error}</p>` : ''}
    </fieldset>`;
  }
  const submit = (o) =>
    html`<button type="submit" class="button is-primary" id="${o.form}-submit"${attr('aria-disabled="true"', o.saving)}>${o.saving ? html`<span class="spinner" aria-hidden="true"></span>Saving…` : o.label}</button>`;

  const draftNote = (form) =>
    BG.drafts.get(form) ? html`<span class="draft-note">${icon('draft')}Unsaved draft, kept in this browser <button type="button" class="link" id="${form}-discard" data-action="discard" data-form-key="${form}">Discard</button></span>` : '';

  /* Filter control for list pages. State lives in the URL. */
  const filter = (name, label, value, choices) =>
    html`<div class="filter"><label for="filter-${name}">${label}</label><span class="select"><select class="control" id="filter-${name}" data-filter="${name}">
      <option value="">All</option>${choices.map((c) => html`<option value="${c.value || c}"${attr('selected', (c.value || c) === value)}>${c.label || c}</option>`)}
    </select>${icon('chevron')}</span></div>`;
  const search = (label, value) =>
    html`<div class="filter is-search"><label for="filter-q">${label}</label><span class="search">${icon('search')}<input class="control" id="filter-q" type="search" data-filter="q" autocomplete="off" spellcheck="false" value="${value || ''}"></span></div>`;

  const empty = (title, text, action) => html`<div class="empty"><h2>${title}</h2><p>${text}</p>${action || ''}</div>`;
  const registerButton = (primary) => html`<a class="button ${primary === false ? '' : 'is-primary'}" href="#/builds/new">${icon('plus')}Register build</a>`;

  const EVENT_ICON = { build: 'build', result: 'list', defect: 'defect', signoff: 'check' };
  function event(e, db, options) {
    const build = db.builds.find((b) => b.id === e.buildId);
    const to = e.defectId ? `#/defects/${e.defectId}` : build ? href.build(build, e.code) : null;
    const tone = e.result === 'Fail' || e.result === 'Blocked' ? 'is-blocked' : e.type === 'signoff' ? 'is-ready' : '';
    return html`<li class="event" data-key="event-${e.id}">
      <span class="event-icon ${tone}">${icon(e.result ? RESULT_STYLE[e.result][1] : EVENT_ICON[e.type])}</span>
      <div class="event-body">
        <p class="event-title">${to ? html`<a class="link is-quiet" href="${to}">${e.title}</a>` : e.title}</p>
        ${e.detail ? html`<p class="event-detail">${e.detail}</p>` : ''}
        <p class="event-meta">${options && options.hideBuild ? '' : build ? html`<span>${buildName(build)}, ${target(build)}</span>` : ''}<time datetime="${e.at}">${options && options.timeOnly ? `${format.time(e.at)} UTC` : format.when(e.at)}</time></p>
      </div>
    </li>`;
  }

  BG.ui = {
    href, target, buildName, buildLink, defectLink, readiness, result, severity, signoff, defectStatus, tally, strip, trail, saveError,
    input, textarea, select, choice, submit, draftNote, filter, search, empty, registerButton, event, READINESS_STYLE, RESULT_STYLE, stamp,
  };
})(window);
