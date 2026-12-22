/* Keeps the page in step around htmx: focus, open rows, drafts, shortcuts and live updates.
 * Every link and form also works without this file. */
(function (root) {
  'use strict';
  const BG = root.BG;
  const { $, $$, prefs, drafts, announce, focusOn } = BG;
  const { htmx } = root;
  const docEl = document.documentElement;
  const main = $('#main');
  const view = () => $('#view');

  /* ---------- Checklist rows ---------- */
  const row = (code) => $(`#check-${code}`);
  const codes = () => $$('.check').map((el) => el.dataset.code);
  const titleOf = (code) => $(`#check-${code}-title`);
  function setOpen(code, open) {
    const detail = $(`#check-${code}-detail`);
    if (!detail) return;
    detail.hidden = !open;
    titleOf(code).setAttribute('aria-expanded', String(open));
    if (!open) $('.record', detail).hidden = true;
  }
  const isOpen = (code) => !$(`#check-${code}-detail`).hidden;
  const recordForm = (code) => $('.record', row(code));

  function openRecord(code, result) {
    const form = recordForm(code);
    setOpen(code, true);
    form.hidden = false;
    if (result) {
      const radio = $(`input[name="result"][value="${result}"]`, form);
      radio.checked = true;
      drafts.capture(form);
      showDrafts();
    }
    if ($('input[name="result"]:checked', form)) focusOn($('textarea', form));
    else focusOn($('input[name="result"]', form));
  }
  function closeRecord(code) {
    const form = recordForm(code);
    const kept = $('textarea', form).value.trim();
    if (!kept) discard(form);
    setOpen(code, false);
    focusOn(titleOf(code));
    if (kept) announce(`${code} draft kept, not saved.`);
  }
  function discard(form) {
    drafts.drop(form.dataset.draft);
    form.reset();
    const alert = $('[role="alert"]', form);
    if (alert) alert.remove();
    showDrafts();
  }
  function toggle(code) {
    const open = !isOpen(code);
    setOpen(code, open);
    if (open && drafts.get(recordForm(code).dataset.draft)) recordForm(code).hidden = false;
  }
  function pass(code) {
    const quick = $(`#check-${code}-pass`);
    if (!quick || drafts.get(recordForm(code).dataset.draft)) openRecord(code, 'Pass');
    else quick.click();
  }
  function reveal(code) {
    if ('attempted' in row(code).dataset) setOpen(code, true);
    focusOn(titleOf(code), 'center');
  }
  function nextPending(after) {
    const all = codes();
    const start = after ? all.indexOf(after) + 1 : 0;
    return [...all.slice(start), ...all.slice(0, start)].find((code) => row(code).dataset.result === 'Pending');
  }
  const focusSignoff = () => focusOn('.signoff input[type="checkbox"]', 'center') || focusOn('#signoff-button', 'center') || focusOn('#signoff-title', 'center');

  /* ---------- Drafts ---------- */
  function showDrafts() {
    const unsaved = [];
    $$('form[data-draft]', main).forEach((form) => {
      const key = form.dataset.draft;
      const draft = drafts.get(key);
      const note = $(`[data-draft-note="${key}"]`);
      if (note) note.hidden = !draft;
      const state = $(`[data-draft-state="${key}"]`);
      if (state) {
        state.hidden = !draft;
        if (draft) { $('span', state).textContent = `Unsaved ${draft.result || 'note'}`; unsaved.push(form.dataset.code); }
      }
    });
    const summary = $('#save-summary');
    if (summary) {
      summary.classList.toggle('is-draft', unsaved.length > 0);
      summary.textContent = unsaved.length ? `${unsaved.length} unsaved ${unsaved.length === 1 ? 'entry' : 'entries'}: ${unsaved.join(', ')}` : summary.dataset.saved;
    }
  }
  function restoreDrafts(reopen) {
    $$('form[data-draft]', main).forEach((form) => {
      if (!drafts.restore(form)) return;
      if (reopen && form.classList.contains('record')) { setOpen(form.dataset.code, true); form.hidden = false; }
      const details = form.closest('details');
      if (reopen && details) details.open = true;
    });
    showDrafts();
  }

  /* ---------- Swaps ---------- */
  root.Idiomorph.defaults.callbacks.beforeAttributeUpdated = (name, node) => {
    // Whoever is reading decides what stays open; the server decides everything else.
    if (name === 'open' && node.tagName === 'DETAILS') return false;
    if (name === 'hidden' && node.matches('.check-detail, .record, [data-draft-note], [data-draft-state]')) return false;
    if (name === 'aria-expanded' && node.matches('.check-title')) return false;
    // An answer to an earlier search must not erase what was typed while it was on its way.
    if (name === 'value' && node.type === 'search' && node === document.activeElement) return false;
    return true;
  };

  const draftText = (key) => JSON.stringify(key ? drafts.get(key) : null);
  let submitted = null; // the write being saved, for focus afterwards
  let swaps = 0;
  document.body.addEventListener('htmx:configRequest', ({ detail }) => {
    if (detail.verb !== 'get') return;
    [...detail.formData.keys()].forEach((name) => { if (detail.formData.get(name) === '') detail.formData.delete(name); });
  });
  document.body.addEventListener('htmx:beforeRequest', ({ detail }) => {
    if (detail.requestConfig.verb === 'get') return;
    const form = detail.requestConfig.elt;
    const data = detail.requestConfig.formData;
    submitted = { form: form.id, draft: form.dataset.draft, code: form.dataset.code, quick: 'quick' in form.dataset, typed: draftText(form.dataset.draft), later: false, result: data.get('result'), key: docEl.dataset.input === 'key' };
  });
  document.body.addEventListener('htmx:beforeSwap', ({ detail }) => {
    if (detail.target !== main) return;
    const saved = detail.requestConfig.verb !== 'get' && detail.xhr.status < 400;
    if (saved && submitted) {
      // Anything typed since the request left was not saved, so it stays a draft.
      submitted.later = draftText(submitted.draft) !== submitted.typed;
      if (submitted.draft && !submitted.later) drafts.drop(submitted.draft);
      if (detail.requestConfig.path.endsWith('/demo/scenario')) drafts.clear();
    }
    const failedWrite = detail.xhr.status >= 400 && detail.requestConfig.verb !== 'get';
    const to = new URL(detail.xhr.responseURL || location.href);
    detail.samePage = failedWrite || to.pathname === location.pathname;
    // Morphing between two builds would carry one build's open rows to the other.
    if (!detail.samePage) detail.swapOverride = 'innerHTML';
    page.same = detail.samePage;
    page.wrote = detail.requestConfig.verb !== 'get';
    page.ok = detail.xhr.status < 400;
    swaps += 1;
  });
  const page = { same: false, wrote: false, ok: true };
  document.body.addEventListener('htmx:beforeHistoryUpdate', ({ detail }) => {
    const { history: update, pathInfo } = detail;
    const path = update.path || pathInfo.finalRequestPath;
    if (update.type === 'push' && path) {
      remember();
      if (new URL(path, location.href).pathname === location.pathname && page.wrote) update.type = 'replace';
    }
  });
  document.body.addEventListener('htmx:afterSettle', ({ detail }) => {
    if (detail.target !== main && !main.contains(detail.target)) return;
    if (detail.target === main) settled();
  });

  function settled() {
    syncShell();
    restoreDrafts(!page.same);
    applyPrefs();
    contextForBuild();
    setBanner(false);
    const message = $$('[data-announce]', main).map((el) => el.textContent.trim()).join(' ');
    const write = page.wrote ? submitted : null;
    if (page.wrote) submitted = null;
    if (!page.ok) return showProblem(message);
    if (write && write.later && page.same) return keepTyping(write);
    if (write && write.code && page.same) return afterRecord(write);
    if (message) announce(message);
    if (!page.same) return arrive();
    if (write) {
      const heading = $('.signoff.is-approved h3');
      focusOn(write.form === 'signoff' && heading ? heading : $('h1', main), write.form === 'signoff' ? 'nearest' : 'center');
    }
    return undefined;
  }
  function showProblem() {
    const alert = $('[role="alert"]', main);
    if (!alert) {
      // A refused file has only its field error, beside the button that was just used.
      const problem = $('.field-error', main);
      if (problem) announce(problem.textContent.trim());
      return;
    }
    const check = alert.closest('.check');
    if (check) {
      setOpen(check.dataset.code, true);
      if (alert.closest('.record')) recordForm(check.dataset.code).hidden = false;
    }
    const details = alert.closest('details');
    if (details) details.open = true;
    const form = alert.closest('form');
    const invalid = form && $('[aria-invalid="true"], .has-error input', form);
    const save = form && $('button[type="submit"]:not([disabled])', form);
    focusOn(invalid || save || $('h1', main), 'center');
  }
  function keepTyping({ draft, code }) {
    const form = $(`form[data-draft="${draft}"]`, main);
    if (code && form) { setOpen(code, true); form.hidden = false; }
    if (form && !form.contains(document.activeElement)) focusOn($('textarea', form));
    announce('Saved. What you typed since then is kept as a draft, not saved.');
  }
  function afterRecord({ code, result, quick, key }) {
    const failed = result === 'Fail';
    if (!quick) { recordForm(code).hidden = true; if (!failed) setOpen(code, false); }
    const next = quick && key && prefs.values.advance ? nextPending(code) : null;
    const report = failed && $(`#report-${code}`);
    if (report) { setOpen(code, true); focusOn(report); }
    else if (next) focusOn(titleOf(next));
    else if (quick && key && prefs.values.advance && $('#signoff-button:not([disabled])')) focusSignoff();
    else focusOn(titleOf(code));
    announce(`${code} ${result} saved. Build is ${$('[data-testid="readiness"]').textContent}, ${$('.verdict p').textContent.trim()}`);
  }

  /* Where to look on a page that was just opened. */
  function arrive() {
    const query = new URLSearchParams(location.search);
    const code = query.get('check');
    if (code && row(code)) {
      const picked = query.get('result') && !recordForm(code).hidden;
      return focusOn(picked ? $('textarea', recordForm(code)) : titleOf(code), 'center');
    }
    if (query.get('focus') === 'signoff') return focusSignoff();
    if (query.get('verify') && focusOn('#verify h2', 'start')) return true;
    const heading = $('h1', main);
    if (heading) heading.focus({ preventScroll: true });
    scrollTo(0, 0);
    return true;
  }

  /* ---------- History ---------- */
  const scrolls = new Map();
  const remember = () => scrolls.set(location.pathname + location.search, scrollY);
  let leaving = 0;
  addEventListener('scroll', () => { if (!leaving) remember(); }, { passive: true });
  addEventListener('popstate', () => { leaving = 1; });
  document.body.addEventListener('htmx:historyRestore', () => {
    page.same = false;
    syncShell();
    restoreDrafts(true);
    applyPrefs();
    contextForBuild();
    scrollTo(0, scrolls.get(location.pathname + location.search) || 0);
    leaving = 0;
    $('h1', main).focus({ preventScroll: true });
  });

  /* ---------- Shell ---------- */
  function syncShell() {
    const { section, critical } = view().dataset;
    $$('[data-nav]').forEach((link) => {
      if (link.dataset.nav === section) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    const badge = $('#nav-critical');
    badge.replaceChildren();
    if (Number(critical)) {
      const number = document.createElement('span');
      number.setAttribute('aria-hidden', 'true');
      number.textContent = critical;
      const text = document.createElement('span');
      text.className = 'sr-only';
      text.textContent = `, ${critical} unresolved Critical`;
      badge.append(number, text);
    }
    if (!page.same) closeNav();
  }
  const narrowNav = matchMedia('(max-width: 47.49rem)');
  const midWidth = matchMedia('(max-width: 75rem)');
  const stacked = matchMedia('(max-width: 67.49rem)');
  const lightScheme = matchMedia('(prefers-color-scheme: light)');
  function applyTheme() {
    const { theme } = prefs.values;
    docEl.dataset.theme = theme === 'system' ? (lightScheme.matches ? 'light' : 'dark') : theme;
    $('meta[name="theme-color"]').content = docEl.dataset.theme === 'light' ? '#F3F3F8' : '#181A20';
  }
  function applySidebar() {
    const collapsed = (prefs.values.sidebar || (midWidth.matches ? 'collapsed' : 'open')) === 'collapsed' && !narrowNav.matches;
    docEl.dataset.sidebar = collapsed ? 'collapsed' : 'open';
    const button = $('#sidebar-toggle');
    button.setAttribute('aria-expanded', String(!collapsed));
    button.setAttribute('aria-label', collapsed ? 'Expand sidebar' : 'Collapse sidebar');
  }
  function applyPrefs() {
    docEl.toggleAttribute('data-no-shortcuts', !prefs.values.shortcuts);
    $$('[data-pref]').forEach((el) => {
      const value = prefs.values[el.dataset.pref];
      el.checked = el.type === 'radio' ? el.value === value : Boolean(value);
    });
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

  /* The check result shown beside a fix verification follows the chosen build. */
  function contextForBuild() {
    const select = $('[data-testid="observe-form"] select[name="build_id"]');
    if (select) $$('[data-build-context]').forEach((el) => { el.hidden = el.dataset.buildContext !== select.value; });
  }

  /* ---------- Live updates ---------- */
  function setBanner(kind) {
    const banner = $('#banner');
    if (!kind) { if (banner.firstChild) banner.replaceChildren(); return; }
    if (banner.dataset.kind === kind && banner.firstChild) return;
    banner.dataset.kind = kind;
    const box = document.createElement('div');
    box.className = `banner is-${kind}`;
    const text = document.createElement('p');
    text.textContent = kind === 'offline'
      ? 'BuildGuard isn’t responding. Nothing you type is lost; saving will work once the server is back.'
      : 'Records changed since this page loaded. Your unsaved text is safe.';
    box.append(text);
    if (kind === 'changed') {
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'button is-small';
      button.id = 'banner-refresh';
      button.dataset.action = 'refresh';
      button.textContent = 'Refresh';
      box.append(button);
    }
    banner.replaceChildren(box);
  }
  const refresh = () => htmx.ajax('GET', location.pathname + location.search, { target: '#main', swap: 'morph:innerHTML', source: '#main' });
  const isTyping = (el) => el.isContentEditable || el.matches('textarea, select') || (el.matches('input') && !['radio', 'checkbox', 'button'].includes(el.type));
  const busy = () => {
    const el = document.activeElement;
    return Boolean($('dialog[open]')) || (el && main.contains(el) && isTyping(el)) || $$('form[data-draft]', main).some((f) => drafts.get(f.dataset.draft))
      || $$('details.amend[open], .record:not([hidden])', main).length > 0 || $$('.htmx-request').length > 0;
  };
  async function poll() {
    if (document.hidden) return;
    const before = swaps;
    try {
      const response = await fetch('/state', { signal: AbortSignal.timeout(5000) });
      if (!response.ok) return;
      const { version } = await response.json();
      if ($('#banner').dataset.kind === 'offline') setBanner(false);
      if (before !== swaps || String(version) === view().dataset.version || !('live' in view().dataset)) return;
      if (busy()) setBanner('changed');
      else refresh();
    } catch (_) { setBanner('offline'); }
  }
  setInterval(poll, 4000);
  document.addEventListener('visibilitychange', poll);
  document.body.addEventListener('htmx:sendError', () => {
    submitted = null;
    setBanner('offline');
    announce('Not saved. BuildGuard isn’t responding. Your text is kept.');
  });
  document.body.addEventListener('htmx:timeout', () => setBanner('offline'));

  /* ---------- Actions ---------- */
  const ACTIONS = {
    'toggle-check': (el, event) => { event.preventDefault(); toggle(el.dataset.code); },
    record: (el, event) => { event.preventDefault(); openRecord(el.dataset.code, el.dataset.result); },
    reveal: (el, event) => { event.preventDefault(); reveal(el.dataset.code); },
    discard(el) {
      const form = $(`form[data-draft="${el.dataset.formKey}"]`);
      discard(form);
      if (el.dataset.code) { setOpen(el.dataset.code, false); focusOn(titleOf(el.dataset.code)); }
      else focusOn($('input:not([type="hidden"]), textarea', form));
      announce('Draft discarded.');
    },
    refresh,
    palette: () => { closeNav(); BG.openPalette(); },
    shortcuts: () => $('#shortcuts').showModal(),
    'close-dialog': (el) => el.closest('dialog').close(),
    'nav-open': openNav,
    'nav-close': closeNav,
    'sidebar-toggle'() { prefs.set('sidebar', docEl.dataset.sidebar === 'collapsed' ? 'open' : 'collapsed'); applySidebar(); },
    dismiss(el) {
      prefs.set('dismissed', [...new Set([...prefs.values.dismissed, el.dataset.key])]);
      docEl.setAttribute(`data-dismissed-${el.dataset.key}`, '');
      focusOn($('h1', main));
    },
    print: () => root.print(),
    async copy(el) {
      const source = $(el.dataset.copy);
      let copied = true;
      try { await navigator.clipboard.writeText(source.value); } catch (_) { source.select(); copied = document.execCommand('copy'); }
      const label = $('span', el);
      const before = label.textContent;
      label.textContent = copied ? 'Copied' : 'Couldn’t copy';
      announce(label.textContent);
      setTimeout(() => { label.textContent = before; }, 1600);
    },
    async 'direct-approval'(el) {
      const path = `/api/builds/${el.dataset.build}/approvals`;
      const body = JSON.stringify({ revision: Number(el.dataset.revision) });
      const response = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body });
      const exchange = $('#exchange');
      exchange.hidden = false;
      exchange.textContent = `POST ${path}\n${body}\n\n${response.status} ${response.statusText}\n${JSON.stringify(await response.json(), null, 2)}`;
      announce(`Server answered ${response.status}.`);
      poll();
    },
  };

  document.addEventListener('click', (event) => {
    if (event.ctrlKey || event.metaKey || event.shiftKey) return;
    const el = event.target.closest('[data-action]');
    if (el && ACTIONS[el.dataset.action]) ACTIONS[el.dataset.action](el, event);
  }, true);
  // Rows open in place, so htmx must not also follow the link that serves no-JavaScript readers.
  document.body.addEventListener('htmx:confirm', (event) => {
    if (event.detail.elt.matches('a[data-action]')) event.preventDefault();
  });
  document.addEventListener('input', ({ target }) => {
    const form = target.closest('form[data-draft]');
    if (form) { drafts.capture(form); showDrafts(); }
    if (target.name === 'build_id') contextForBuild();
    const field = target.closest('.has-error');
    if (field) {
      field.classList.remove('has-error');
      $$('.field-error', field).forEach((el) => el.remove());
      target.removeAttribute('aria-invalid');
    }
    const pref = target.dataset.pref;
    if (pref) { prefs.set(pref, target.type === 'radio' ? target.value : target.checked); applyTheme(); applyPrefs(); }
  });

  /* ---------- Evidence: choose, drop or paste ---------- */
  function upload(form, files) {
    if (!files.length) return;
    const input = $('input[type="file"]', form);
    if (input.files !== files) {
      const transfer = new DataTransfer();
      const file = files[0];
      // Pasted screenshots all arrive as image.png.
      const named = file.name && file.name !== 'image.png' ? file : new File([file], `screenshot-${new Date().toISOString().slice(0, 19).replace(/[:T]/g, '-')}.png`, { type: file.type });
      transfer.items.add(named);
      input.files = transfer.files;
    }
    form.requestSubmit();
  }
  const uploadNear = (el) => (el.closest('.attempt') ? $('[data-upload]', el.closest('.attempt')) : $('.defect-main [data-upload]'));
  document.addEventListener('change', ({ target }) => {
    const form = target.type === 'file' && target.closest('[data-upload]');
    if (form) upload(form, target.files);
  });
  document.addEventListener('dragover', (event) => {
    const form = event.dataTransfer.types.includes('Files') && uploadNear(event.target);
    if (form) { event.preventDefault(); form.classList.add('is-over'); }
  });
  document.addEventListener('dragleave', () => $$('.upload.is-over').forEach((el) => el.classList.remove('is-over')));
  document.addEventListener('drop', (event) => {
    const form = event.dataTransfer.files.length && uploadNear(event.target);
    if (form) { event.preventDefault(); form.classList.remove('is-over'); upload(form, event.dataTransfer.files); }
  });
  document.addEventListener('paste', (event) => {
    const form = event.clipboardData.files.length && event.target instanceof Element && uploadNear(event.target);
    if (form) { event.preventDefault(); upload(form, event.clipboardData.files); }
  });

  /* ---------- Keyboard ---------- */
  const GO = { o: '/', b: '/builds', d: '/defects', c: '/compare', a: '/activity', s: '/settings' };
  let goUntil = 0;
  document.addEventListener('pointerdown', () => { docEl.dataset.input = 'pointer'; }, { passive: true });
  document.addEventListener('keydown', (event) => {
    docEl.dataset.input = 'key';
    const el = event.target instanceof Element ? event.target : document.body;
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') { event.preventDefault(); BG.openPalette(); return; }
    if ($('dialog[open]')) return;
    if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && el.form) { event.preventDefault(); el.form.requestSubmit(); return; }
    const record = el.closest('.record');
    if (event.key === 'Escape') {
      if (record) { event.preventDefault(); closeRecord(record.dataset.code); } else closeNav();
      return;
    }
    if ((event.key === ' ') && el.matches('a[role="button"]')) { event.preventDefault(); el.click(); return; }
    if (event.ctrlKey || event.metaKey || event.altKey || isTyping(el) || !prefs.values.shortcuts || event.key.length !== 1) return;
    const key = event.key.toLowerCase();
    if (Date.now() < goUntil && GO[key]) { goUntil = 0; event.preventDefault(); BG.visit(GO[key]); return; }
    goUntil = 0;
    if (globalKey(key) || checklistKey(key, el)) event.preventDefault();
  });
  function globalKey(key) {
    if (key === 'g') { goUntil = Date.now() + 1500; return true; }
    if (key === 'n') { BG.visit('/builds/new'); return true; }
    if (key === '?') { $('#shortcuts').showModal(); return true; }
    if (key === '/') { if (!focusOn('#filter-q')) BG.openPalette(); return true; }
    return false;
  }
  function checklistKey(key, el) {
    if (!$('.checks') || !'jkupfbha'.includes(key)) return false;
    if (key === 'a') return focusSignoff();
    const all = codes();
    const within = el.closest('.check');
    const at = within ? all.indexOf(within.dataset.code) : -1;
    if (key === 'j' || key === 'k') {
      const to = key === 'j' ? Math.min(at + 1, all.length - 1) : Math.max(at - 1, 0);
      return focusOn(titleOf(all[to]));
    }
    if (key === 'u' || at < 0) {
      // Result keys never act on a check that isn't focused.
      const next = nextPending(within && within.dataset.code) || (key === 'u' ? null : all[0]);
      if (!next) { announce('No pending checks.'); return true; }
      focusOn(titleOf(next));
      if (key !== 'u') announce(`${next} selected. Press the key again to record.`);
      return true;
    }
    const code = all[at];
    if (key === 'p') pass(code);
    if (key === 'f') openRecord(code, 'Fail');
    if (key === 'b') openRecord(code, 'Blocked');
    if (key === 'h') { toggle(code); focusOn(titleOf(code)); }
    return true;
  }

  /* ---------- Start ---------- */
  addEventListener('storage', (event) => {
    if (event.key === prefs.key) { prefs.reload(); applyTheme(); applySidebar(); applyPrefs(); }
  });
  [narrowNav, midWidth].forEach((q) => q.addEventListener('change', () => { if (!narrowNav.matches) closeNav(); applySidebar(); }));
  lightScheme.addEventListener('change', applyTheme);
  if (stacked.matches) $$('#build-facts, #build-timeline').forEach((el) => { el.open = false; });
  applyTheme();
  applySidebar();
  applyPrefs();
  restoreDrafts(true);
  contextForBuild();
  if (location.search) arrive();
  docEl.dataset.ready = '';
})(window);
