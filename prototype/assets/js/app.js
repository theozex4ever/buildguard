/* Router, saving, shortcuts and the prototype controls. */
(function (root) {
  'use strict';
  const BG = root.BG;
  const { html, attr, icon, update, format, rules: R, ui: U, store, drafts, prefs, views } = BG;
  const { ApiError } = BG.ops;
  const $ = (selector, scope) => (scope || document).querySelector(selector);
  const main = $('#main');
  const docEl = document.documentElement;

  const state = {
    forms: {}, rows: {}, notice: null, more: false, narrow: false, behind: false, elsewhere: null,
    form(key) { return (state.forms[key] = state.forms[key] || { saving: false, error: null }); },
    row(key) { return (state.rows[key] = state.rows[key] || { open: false, recording: false, saved: false }); },
  };
  let route = null;

  /* ---------- Routing ---------- */
  const ROUTES = [
    [/^\/?$/, 'overview'], [/^\/overview$/, 'overview'], [/^\/builds$/, 'builds'], [/^\/builds\/new$/, 'register'],
    [/^\/builds\/([\w-]+)$/, 'build', 'slug'], [/^\/defects$/, 'defects'], [/^\/defects\/new$/, 'report'],
    [/^\/defects\/([\w-]+)$/, 'defect', 'id'], [/^\/compare$/, 'compare'], [/^\/activity$/, 'activity'], [/^\/settings$/, 'settings'],
  ];
  const SECTION = { register: 'builds', build: 'builds', report: 'defects', defect: 'defects' };
  function parse() {
    const [path, search] = location.hash.replace(/^#/, '').split('?');
    const query = Object.fromEntries(new URLSearchParams(search || ''));
    for (const [pattern, name, param] of ROUTES) {
      const match = path.match(pattern);
      if (match) return { name, path, query, params: param ? { [param]: match[1] } : {} };
    }
    return { name: 'missing', path, query, params: {} };
  }
  const buildKey = (build, code) => `${build.id}:${code}`;
  const currentBuild = () => (route.name === 'build' ? store.db.builds.find((b) => b.slug === route.params.slug) : null);

  function navigate(hash, notice) {
    state.pendingNotice = notice || null;
    if (location.hash === hash) onRoute();
    else location.hash = hash;
  }

  const scrolls = {};
  let entry = 0;
  history.scrollRestoration = 'manual';
  addEventListener('scroll', () => { scrolls[entry] = scrollY; }, { passive: true });

  function onRoute(initial) {
    const known = history.state && typeof history.state.n === 'number';
    const returning = known && !initial;
    if (known) entry = history.state.n;
    else {
      entry = Date.now();
      history.replaceState({ n: entry }, '');
    }
    const restore = returning ? scrolls[entry] || 0 : 0;
    const previousPath = route && route.path;
    route = parse();
    const samePath = previousPath === route.path;
    if (!samePath) {
      state.more = false;
      Object.values(state.rows).forEach((r) => { r.saved = false; });
    }
    state.notice = state.pendingNotice || null;
    state.pendingNotice = null;
    const build = currentBuild();
    const linked = build && build.items.find((i) => i.code === route.query.check);
    if (linked && linked.attempts.length) state.row(buildKey(build, linked.code)).open = true;
    closeNav();
    render({ fresh: !samePath });
    if (initial && !location.hash) return;
    if (linked) return focusOn(`#check-${linked.code}-title`, 'center');
    if (route.query.focus === 'signoff') return focusSignoff();
    if (route.query.verify && !returning) return focusOn(`#observe-${CSS.escape(route.params.id)}-title`, 'center');
    if (initial) return;
    const heading = $('h1', main);
    if (heading) heading.focus({ preventScroll: true });
    scrollTo(0, restore);
  }

  /* ---------- Rendering ---------- */
  function render(options) {
    const view = (views[route.name] && route.name !== 'missing'
      ? views[route.name](route, store.db, state)
      : views.missing('Page not found', 'The address doesn’t match a page in this prototype.', '#/overview', 'Open Overview'));
    const active = document.activeElement;
    const row = active && main.contains(active) && active.closest('.check');
    const inMain = active && active !== main && main.contains(active);
    if (options && options.fresh) main.replaceChildren();
    update(main, view.body);
    document.title = `${view.title} | BuildGuard`;
    if (inMain && !main.contains(document.activeElement) && !(options && options.fresh)) {
      const again = active.id && document.getElementById(active.id);
      const fallback = again || (row && document.getElementById(`${row.id}-title`)) || $('h1', main);
      if (fallback) fallback.focus({ preventScroll: true });
    }
    const section = SECTION[route.name] || route.name;
    document.querySelectorAll('[data-nav]').forEach((link) => {
      if (link.dataset.nav === section) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    const critical = store.db.defects.filter((d) => d.severity === 'Critical' && !['Verified', 'Closed'].includes(d.status)).length;
    update($('#nav-critical'), critical ? html`<span aria-hidden="true">${critical}</span><span class="sr-only">, ${critical} unresolved Critical</span>` : '');
    update($('#banner'), state.behind ? html`<div class="banner">${icon('refresh')}<p>This workspace changed in another tab. Unsaved text here is safe.</p><button type="button" class="button is-small" id="banner-refresh" data-action="refresh">Refresh</button></div>` : '');
    renderControls();
    if (view.status && view.status !== state.lastStatus) announce(view.status);
    state.lastStatus = view.status;
  }

  let announceTimer;
  function announce(message) {
    const live = $('#live');
    live.textContent = '';
    clearTimeout(announceTimer);
    announceTimer = setTimeout(() => { live.textContent = message; }, 60);
  }

  function focusOn(target, block) {
    const element = typeof target === 'string' ? $(target) : target;
    if (!element) return false;
    element.focus({ preventScroll: true });
    element.scrollIntoView({ block: block || 'nearest' });
    return true;
  }
  const focusSignoff = () => focusOn('.signoff input[type="checkbox"]', 'center') || focusOn('#signoff-button', 'center') || focusOn('#signoff-title', 'center');

  /* ---------- Saving ---------- */
  function collect(formElement) {
    const values = {};
    formElement.querySelectorAll('[data-draft]').forEach((field) => {
      const name = field.dataset.name || field.name;
      if (field.type === 'radio') { if (field.checked) values[name] = field.value; } else values[name] = field.value;
    });
    return values;
  }

  /* Field rules run locally first, so mistakes show before a request. */
  function validate(operation, input) {
    try {
      BG.ops[operation](JSON.parse(JSON.stringify(store.db)), input, new Date().toISOString());
      return null;
    } catch (error) {
      if (error instanceof ApiError && error.status === 422) return error;
      if (error instanceof ApiError) return null;
      throw error;
    }
  }

  async function save({ form, operation, input, scope, saving, onSaved, onFailed }) {
    const f = state.form(form);
    if (f.saving) return;
    const fail = (error) => {
      f.saving = false;
      f.error = error;
      if (onFailed) onFailed(error);
      render();
      const fields = error.fields && Object.keys(error.fields);
      if (fields && fields.length) focusFirstInvalid(form, fields);
      else focusOn(error.code === 'stale_revision' ? `#${CSS.escape(form)}-refresh` : `#${CSS.escape(form)}-submit`, 'center');
    };
    const problem = validate(operation, input);
    if (problem) return fail(problem);
    f.saving = saving || true;
    state.notice = null;
    f.error = null;
    const submitted = JSON.stringify(drafts.get(form));
    render();
    try {
      const result = await store.save(operation, input, scope);
      f.saving = false;
      // Keep anything typed while the request was in flight.
      if (JSON.stringify(drafts.get(form)) === submitted) drafts.drop(form);
      state.behind = false;
      onSaved(result);
    } catch (error) {
      if (!(error instanceof ApiError)) { f.saving = false; render(); throw error; }
      fail(error);
    }
  }
  function focusFirstInvalid(form, fields) {
    const all = fields.map((name) => document.getElementById(`${form}-${name}`)).filter(Boolean);
    all.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    if (all[0]) focusOn(all[0], 'center');
    announce(`Not saved. ${format.plural(all.length, 'field needs', 'fields need')} attention.`);
  }

  function refresh(returnForm) {
    const before = store.db;
    store.load();
    const changes = before.stamp !== store.db.stamp
      ? ['The demo data was reset in another tab.']
      : store.db.events.filter((e) => e.id >= before.nextEvent).map((e) => {
          const build = store.db.builds.find((b) => b.id === e.buildId);
          return `${e.title}${build && e.type === 'result' ? ` on Build ${build.number}` : ''}`;
        });
    Object.values(state.forms).forEach((f) => {
      if (f.error && f.error.code === 'stale_revision') f.error = { code: 'refreshed', status: 409, changes };
    });
    state.behind = false;
    state.elsewhere = null;
    render();
    announce(changes.length ? `Refreshed. ${changes.join('. ')}` : 'Refreshed. Nothing else changed.');
    if (returnForm) focusOn(`#${CSS.escape(returnForm)}-submit`, 'center') || focusSignoff();
  }

  function verdictText(build) {
    const v = R.evaluate(build, store.db);
    return `Build ${build.number} is ${v.readiness}, ${U.tally(v)}.`;
  }

  function recordResult(build, code, input, quick) {
    const form = `record-${build.id}-${code}`;
    const row = state.row(buildKey(build, code));
    save({
      form, operation: 'recordAttempt', scope: { buildId: build.id }, input: { ...input, buildId: build.id, code },
      onFailed() {
        // A quick Pass becomes a draft, so nothing looks recorded when it isn't.
        if (quick) drafts.set(form, 'result', input.result);
        row.open = true;
        row.recording = true;
      },
      onSaved(attempt) {
        const focused = document.activeElement && document.activeElement.closest(`#check-${code}`);
        Object.values(state.rows).forEach((r) => { r.saved = false; });
        row.saved = true;
        row.recording = false;
        if (attempt.result === 'Fail') row.open = true;
        else if (!quick) row.open = false;
        render();
        const saved = currentBuild();
        if (focused) (attempt.result === 'Fail' && focusOn(`#report-${code}`)) || focusOn(`#check-${code}-title`);
        announce(`${code} ${attempt.result} saved. ${verdictText(saved || store.db.builds.find((b) => b.id === build.id))}`);
      },
    });
  }

  const SUBMIT = {
    filters() {},
    register(form) {
      save({
        form: 'register', operation: 'registerBuild', input: collect(form), scope: {},
        onSaved(build) {
          const carried = R.defectsOn(build, store.db).filter((d) => d.standing.unresolved).length;
          const notice = `Build ${build.number} registered with a fresh checklist.${carried ? ` ${format.plural(carried, 'unresolved Critical defect')} carried over.` : ''}`;
          navigate(U.href.build(build), notice);
          announce(notice);
        },
      });
    },
    record(form) {
      const build = currentBuild();
      recordResult(build, form.dataset.code, collect(form), false);
    },
    link(form) {
      const build = currentBuild();
      const code = form.dataset.code;
      const item = build.items.find((i) => i.code === code);
      const key = `link-${build.id}-${code}`;
      const { defectId } = collect(form);
      save({
        form: key, operation: 'linkDefect', scope: { buildId: build.id, defectId },
        input: { defectId, buildId: build.id, code, notes: R.current(item).notes },
        onSaved(defect) { render(); focusOn(`#check-${code}-title`); announce(`${defect.id} linked to ${code}. ${verdictText(currentBuild())}`); },
      });
    },
    report(form) {
      const key = form.dataset.formKey;
      const source = Number(form.dataset.source) || null;
      const values = collect(form);
      const buildId = source || Number(values.buildId);
      save({
        form: key, operation: 'fileDefect', scope: { buildId }, input: { ...values, buildId, code: form.dataset.code || null },
        onSaved(defect) {
          const build = store.db.builds.find((b) => b.id === defect.originBuildId);
          const notice = `${defect.id} reported on Build ${build.number}. ${defect.severity === 'Critical' ? 'It blocks sign-off on that build and later comparable builds.' : 'It shows as a warning on that build.'}`;
          navigate(U.href.defect(defect), notice);
          announce(notice);
        },
      });
    },
    observe(form) {
      const defectId = form.dataset.defect;
      const values = collect(form);
      save({
        form: `observe-${defectId}`, operation: 'observeDefect', scope: { defectId, buildId: values.buildId }, input: { ...values, defectId },
        onSaved() {
          const build = store.db.builds.find((b) => b.id === Number(values.buildId));
          state.notice = values.outcome === 'verified'
            ? `${defectId} verified on Build ${build.number}. ${verdictText(build)}`
            : `${defectId} reopened. It still reproduces on Build ${build.number}.`;
          render();
          $('h1', main).focus({ preventScroll: true });
          scrollTo(0, 0);
          announce(state.notice);
        },
      });
    },
    status(form, submitter) {
      const defectId = form.dataset.defect;
      const status = submitter ? submitter.value : $('button[name="status"]', form).value;
      save({
        form: `status-${defectId}`, operation: 'setStatus', scope: { defectId }, saving: status, input: { ...collect(form), defectId, status },
        onSaved() {
          state.notice = `${defectId} moved to ${status}.${status === 'Ready for Verification' ? ' A claimed fix doesn’t unblock any build.' : ''}`;
          render();
          $('h1', main).focus({ preventScroll: true });
          announce(state.notice);
        },
      });
    },
    signoff(form) {
      const build = currentBuild();
      const button = $('#signoff-button', form);
      if (button.getAttribute('aria-disabled') === 'true') {
        announce(`Sign-off not available. ${$('#signoff-why').textContent}`);
        return;
      }
      const key = `signoff-${build.id}`;
      const ack = drafts.get(key);
      save({
        form: key, operation: 'approve', scope: { buildId: build.id },
        input: { buildId: build.id, acknowledged: Boolean(ack && ack.ack === build.revision) },
        onFailed(error) { if (error.code === 'save_failed') setTimeout(() => focusOn('#signoff-button'), 0); },
        onSaved() { render(); focusOn('#signoff-title'); announce(`QA sign-off approved for Build ${build.number}.`); },
      });
    },
  };

  /* ---------- Checklist actions ---------- */
  function openRecord(build, code, result) {
    const form = `record-${build.id}-${code}`;
    const row = state.row(buildKey(build, code));
    row.open = true;
    row.recording = true;
    if (result) {
      drafts.set(form, 'result', result);
      const f = state.form(form);
      if (f.error && f.error.status === 422) f.error = null;
    }
    render();
    const chosen = (drafts.get(form) || {}).result;
    focusOn(chosen ? `#${form}-notes` : `#${form}-result`, 'nearest');
  }
  function pass(build, code) {
    const item = build.items.find((i) => i.code === code);
    const draft = drafts.get(`record-${build.id}-${code}`);
    if (item.attempts.length || draft) openRecord(build, code, 'Pass');
    else recordResult(build, code, { result: 'Pass', notes: '' }, true);
  }
  function closeRecord(build, code) {
    const form = `record-${build.id}-${code}`;
    const draft = drafts.get(form);
    const kept = draft && (draft.notes || '').trim();
    if (!kept) { drafts.drop(form); state.form(form).error = null; }
    const row = state.row(buildKey(build, code));
    row.recording = false;
    row.open = false;
    render();
    focusOn(`#check-${code}-title`);
    if (kept) announce(`${code} draft kept, not saved.`);
  }
  function toggleCheck(build, code) {
    const row = state.row(buildKey(build, code));
    row.open = !row.open;
    if (row.open) row.recording = Boolean(drafts.get(`record-${build.id}-${code}`));
    else row.recording = false;
    render();
  }
  function reveal(build, code) {
    if (build.items.find((i) => i.code === code).attempts.length) {
      state.row(buildKey(build, code)).open = true;
      render();
    }
    focusOn(`#check-${code}-title`, 'center');
  }

  function applyFilter(control) {
    const query = { ...route.query };
    const value = control.type === 'checkbox' ? (control.checked ? control.value : '') : control.value;
    if (value) query[control.dataset.filter] = value;
    else delete query[control.dataset.filter];
    if (control.dataset.filter === 'target') delete query.base;
    state.more = false;
    setQuery(query);
  }
  function setQuery(query) {
    const search = new URLSearchParams(query).toString();
    history.replaceState(history.state, '', `#${route.path || '/overview'}${search ? `?${search}` : ''}`);
    route = parse();
    render();
  }

  const ACTIONS = {
    'toggle-check': (el) => toggleCheck(currentBuild(), el.dataset.code),
    history: (el) => toggleCheck(currentBuild(), el.dataset.code),
    pass: (el) => { if (el.getAttribute('aria-disabled') !== 'true') pass(currentBuild(), el.dataset.code); },
    record: (el) => openRecord(currentBuild(), el.dataset.code, el.dataset.result),
    reveal: (el, event) => { event.preventDefault(); reveal(currentBuild(), el.dataset.code); },
    discard(el) {
      const form = el.dataset.formKey;
      drafts.drop(form);
      state.form(form).error = null;
      const build = currentBuild();
      if (el.dataset.code && build) return closeRecord(build, el.dataset.code);
      render();
      const first = $(`[data-draft="${form}"]`);
      if (first) first.focus();
      announce('Draft discarded.');
    },
    acknowledge(el) {
      if (el.checked) drafts.set(el.dataset.formKey, 'ack', Number(el.dataset.revision));
      else drafts.drop(el.dataset.formKey);
      render();
    },
    refresh: (el) => refresh(el.dataset.return),
    'clear-filters'() { setQuery({}); focusOn('[data-filter]'); },
    more() { state.more = true; render(); },
    'nav-open': openNav,
    'nav-close': closeNav,
    'sidebar-toggle'() { prefs.set('sidebar', docEl.dataset.sidebar === 'collapsed' ? 'open' : 'collapsed'); applySidebar(); },
    shortcuts: openShortcuts,
    'close-dialog': () => $('#shortcuts').close(),
    controls: () => toggleControls(),
    'controls-close': () => toggleControls(false),
    'fail-next'(el) { store.demo.failNext = el.checked; renderControls(); },
    elsewhere() {
      const build = controlBuild();
      const revision = store.writeElsewhere(build.id);
      state.elsewhere = { build: build.number, revision, had: build.revision };
      renderControls();
    },
    'direct-approval'() {
      const exchange = store.approveDirectly(controlBuild().id);
      render();
      announce(`Server answered ${exchange.status}.`);
    },
    'load-scenario'() {
      const chosen = $('#controls input[name="scenario"]:checked');
      store.reset(chosen.value);
      store.demo.lastExchange = null;
      store.demo.failNext = false;
      Object.assign(state, { forms: {}, rows: {}, elsewhere: null, behind: false, notice: null });
      const title = BG.seed.SCENARIOS[chosen.value].title;
      if (location.hash === '#/overview') render({ fresh: true });
      else navigate('#/overview');
      announce(`${title} loaded.`);
    },
  };

  /* ---------- Prototype controls ---------- */
  const controls = $('#controls');
  function controlBuild() {
    const db = store.db;
    const slug = route.params.slug || route.query.verify || route.query.build || route.query.target;
    return db.builds.find((b) => b.slug === slug) || [...db.builds].sort(BG.newestFirst)[0] || null;
  }
  function renderControls() {
    if (controls.hidden) return;
    const build = controlBuild();
    const picked = $('input[name="scenario"]:checked', controls);
    const scenario = picked ? picked.value : store.db.scenario;
    const { lastExchange: x, failNext } = store.demo;
    update($('#controls-body'), html`
      <section><h3>Recovery</h3>
        <label class="switch is-row"><span>Fail the next save</span><input type="checkbox" role="switch" id="fail-next" data-action="fail-next"${attr('checked', failNext)}><span class="switch-track" aria-hidden="true"></span></label>
        ${build ? html`<button type="button" class="button is-small" id="elsewhere" data-action="elsewhere">Change Build ${build.number} in another tab</button>
        <p class="hint" role="status">${state.elsewhere ? `Build ${state.elsewhere.build} is now at revision ${state.elsewhere.revision}. This page still holds ${state.elsewhere.had}, so its next save will conflict.` : 'Adds a TC-009 result behind this page, so its next save conflicts.'}</p>` : ''}</section>
      ${build ? html`<section><h3>Server check</h3>
        <button type="button" class="button is-small" id="direct-approval" data-action="direct-approval">Request approval of Build ${build.number} directly</button>
        ${x ? html`<pre tabindex="0" aria-label="Simulated HTTP exchange">${x.request}\n\n<b class="${x.ok ? 'is-ok' : 'is-bad'}">${x.status}</b>\n${x.body}</pre>` : html`<p class="hint">Skips the page and calls the same rule. An eligible build will be signed off.</p>`}</section>` : ''}
      <section><h3 id="scenario-title">Demo data</h3>
        <div role="radiogroup" aria-labelledby="scenario-title" class="scenarios">${Object.entries(BG.seed.SCENARIOS).map(([id, s]) => html`<label class="scenario"><input type="radio" name="scenario" value="${id}"${attr('checked', id === scenario)}><span><strong>${s.title}</strong><span>${s.detail}</span></span></label>`)}</div>
        <button type="button" class="button is-small" id="load-scenario" data-action="load-scenario">Load this data</button>
        <p class="hint">Replaces everything recorded in this browser, drafts included.</p></section>`);
  }
  let controlsOpener = null;
  function toggleControls(open) {
    const show = open === undefined ? controls.hidden : open;
    if (show) {
      controlsOpener = document.activeElement;
      closeNav();
      controls.hidden = false;
      renderControls();
      $('#controls-title').focus();
    } else if (!controls.hidden) {
      const hadFocus = controls.contains(document.activeElement);
      controls.hidden = true;
      if (hadFocus) (controlsOpener && controlsOpener.isConnected && controlsOpener.offsetParent ? controlsOpener : $('#main')).focus({ preventScroll: true });
    }
    document.querySelectorAll('[data-action="controls"]').forEach((b) => b.setAttribute('aria-expanded', String(!controls.hidden)));
  }

  /* ---------- Shell ---------- */
  const narrowNav = matchMedia('(max-width: 47.49rem)');
  const midWidth = matchMedia('(max-width: 75rem)');
  const stacked = matchMedia('(max-width: 67.49rem)');
  const lightScheme = matchMedia('(prefers-color-scheme: light)');
  function applySidebar() {
    const choice = prefs.values.sidebar || (midWidth.matches ? 'collapsed' : 'open');
    const collapsed = choice === 'collapsed' && !narrowNav.matches;
    docEl.dataset.sidebar = collapsed ? 'collapsed' : 'open';
    const toggle = $('#sidebar-toggle');
    toggle.setAttribute('aria-expanded', String(!collapsed));
    toggle.setAttribute('aria-label', collapsed ? 'Expand sidebar' : 'Collapse sidebar');
  }
  function applyTheme() {
    const theme = prefs.values.theme === 'system' ? (lightScheme.matches ? 'light' : 'dark') : prefs.values.theme;
    docEl.dataset.theme = theme;
    $('meta[name="theme-color"]').content = theme === 'light' ? '#F3F3F8' : '#181A20';
  }
  function openNav() {
    docEl.dataset.nav = 'open';
    [$('#topbar'), $('#page')].forEach((el) => { el.inert = true; });
    $('#nav-open').setAttribute('aria-expanded', 'true');
    $('#nav-close').focus();
  }
  function closeNav() {
    if (docEl.dataset.nav !== 'open') return;
    delete docEl.dataset.nav;
    [$('#topbar'), $('#page')].forEach((el) => { el.inert = false; });
    $('#nav-open').setAttribute('aria-expanded', 'false');
    $('#nav-open').focus({ preventScroll: true });
  }
  function openShortcuts() {
    update($('#shortcuts-body'), html`${BG.shortcutList()}`);
    $('#shortcuts').showModal();
  }

  /* ---------- Events ---------- */
  document.addEventListener('click', (event) => {
    const el = event.target.closest('[data-action]');
    if (el && ACTIONS[el.dataset.action]) ACTIONS[el.dataset.action](el, event);
  });
  document.addEventListener('submit', (event) => {
    const form = event.target.closest('[data-form]');
    if (!form) return;
    event.preventDefault();
    const submitter = event.submitter;
    if (submitter && submitter.getAttribute('aria-disabled') === 'true' && form.dataset.form !== 'signoff') return;
    SUBMIT[form.dataset.form](form, submitter);
  });
  document.addEventListener('input', (event) => {
    const el = event.target;
    if (el.dataset.draft) {
      const name = el.dataset.name || el.name;
      drafts.set(el.dataset.draft, name, el.value);
      const f = state.form(el.dataset.draft);
      if (f.error && f.error.status === 422) {
        delete f.error.fields[name];
        // Changing the result changes whether a note is needed.
        if (name === 'result') delete f.error.fields.notes;
      }
      render();
    } else if (el.dataset.filter) applyFilter(el);
    else if (el.dataset.pref === 'theme') { prefs.set('theme', el.value); applyTheme(); render(); }
    else if (el.dataset.pref === 'shortcuts') { prefs.set('shortcuts', el.checked); render(); }
  });

  const isTyping = (el) => el.isContentEditable || el.matches('textarea, select') || (el.matches('input') && !['radio', 'checkbox', 'button'].includes(el.type));
  const GO = { o: 'overview', b: 'builds', d: 'defects', c: 'compare', a: 'activity', s: 'settings' };
  let goUntil = 0;
  document.addEventListener('keydown', (event) => {
    docEl.dataset.input = 'key';
    const el = event.target instanceof Element ? event.target : document.body;
    const recordForm = el.closest('form[data-form="record"]');
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && el.form && el.dataset.draft) {
      event.preventDefault();
      el.form.requestSubmit();
      return;
    }
    if (event.key === 'Escape' && !$('#shortcuts').open) {
      if (recordForm) { event.preventDefault(); return closeRecord(currentBuild(), recordForm.dataset.code); }
      if (docEl.dataset.nav === 'open') return closeNav();
      if (!controls.hidden) return toggleControls(false);
      return;
    }
    if (event.ctrlKey || event.metaKey || event.altKey || isTyping(el) || !prefs.values.shortcuts || $('#shortcuts').open) return;
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
    if (Date.now() < goUntil && GO[key]) {
      goUntil = 0;
      event.preventDefault();
      navigate(`#/${GO[key]}`);
      return;
    }
    goUntil = 0;
    const handled = globalKey(key) || checklistKey(key, el);
    if (handled) event.preventDefault();
  });

  function globalKey(key) {
    if (key === 'g') { goUntil = Date.now() + 1500; return true; }
    if (key === 'n') { navigate('#/builds/new'); return true; }
    if (key === '?') { openShortcuts(); return true; }
    if (key === '.') { toggleControls(); return true; }
    if (key === '/') return focusOn('#filter-q');
    return false;
  }
  function checklistKey(key, el) {
    const build = currentBuild();
    if (!build || !'jkupfbha'.includes(key) || key.length !== 1) return false;
    if (controls.contains(el)) return false;
    if (key === 'a') return focusSignoff();
    const codes = build.items.map((i) => i.code);
    const within = el.closest('.check');
    const at = within ? codes.indexOf(within.dataset.code) : -1;
    const go = (code) => focusOn(`#check-${code}-title`);
    if (key === 'j') return go(codes[Math.min(at + 1, codes.length - 1)]);
    if (key === 'k') return go(codes[Math.max(at - 1, 0)]);
    const pendingFrom = (start) => {
      const order = [...codes.slice(start), ...codes.slice(0, start)];
      return order.find((code) => R.resultOf(build.items[codes.indexOf(code)]) === 'Pending');
    };
    if (key === 'u' || at < 0) {
      // Result keys never act on a check that isn't focused.
      const next = pendingFrom(at + 1) || (key === 'u' ? null : codes[0]);
      if (!next) { announce('No pending checks.'); return true; }
      go(next);
      if (key !== 'u') announce(`${next} selected. Press the key again to record.`);
      return true;
    }
    const code = codes[at];
    if (key === 'p') pass(build, code);
    if (key === 'f') openRecord(build, code, 'Fail');
    if (key === 'b') openRecord(build, code, 'Blocked');
    if (key === 'h') { toggleCheck(build, code); go(code); }
    return true;
  }
  document.addEventListener('pointerdown', () => { docEl.dataset.input = 'pointer'; }, { passive: true });

  addEventListener('hashchange', () => onRoute());
  addEventListener('storage', (event) => {
    if (event.key === store.KEYS.db && store.isBehind()) { state.behind = true; render(); announce('This workspace changed in another tab.'); }
    if (event.key === store.KEYS.prefs && event.newValue) { prefs.values = { ...prefs.values, ...JSON.parse(event.newValue) }; applyTheme(); applySidebar(); render(); }
  });
  [narrowNav, midWidth].forEach((q) => q.addEventListener('change', () => { if (!narrowNav.matches) closeNav(); applySidebar(); }));
  lightScheme.addEventListener('change', applyTheme);
  stacked.addEventListener('change', () => { state.narrow = stacked.matches; });

  store.load();
  // Reopen rows whose unsaved text survived a reload.
  Object.entries(drafts.all).forEach(([key, value]) => {
    const match = key.match(/^record-(\d+)-(TC-\d+)$/);
    if (match && value) Object.assign(state.row(`${match[1]}:${match[2]}`), { open: true, recording: true });
  });
  state.narrow = stacked.matches;
  applyTheme();
  applySidebar();
  onRoute(true);
})(window);
