/* Preferences, drafts and announcements shared by the page scripts. */
(function (root) {
  'use strict';
  const BG = (root.BG = {});
  const $ = (BG.$ = (selector, scope) => (scope || document).querySelector(selector));
  BG.$$ = (selector, scope) => [...(scope || document).querySelectorAll(selector)];

  const storage = {
    get(key) { try { return JSON.parse(localStorage.getItem(key)); } catch (_) { return null; } },
    set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch (_) { return false; } },
    remove(key) { try { localStorage.removeItem(key); } catch (_) { /* storage may be blocked */ } },
    keys() { try { return Object.keys(localStorage); } catch (_) { return []; } },
  };

  const PREFS = 'buildguard.prefs';
  BG.prefs = {
    key: PREFS,
    values: { theme: 'dark', shortcuts: true, advance: true, sidebar: null, dismissed: [], ...storage.get(PREFS) },
    set(name, value) { this.values[name] = value; storage.set(PREFS, this.values); },
    reload() { Object.assign(this.values, storage.get(PREFS)); },
  };

  /* Drafts: typed text survives errors, reloads and a stopped server. */
  const DRAFT = 'buildguard.draft.';
  const fieldsOf = (form) => [...form.elements].filter((el) => el.name && !['hidden', 'file', 'submit', 'button'].includes(el.type));
  const read = (form) => {
    const values = {};
    fieldsOf(form).forEach((el) => {
      if (el.type === 'radio' || el.type === 'checkbox') { if (el.checked) values[el.name] = el.value; } else values[el.name] = el.value;
    });
    return values;
  };
  const isDefault = (form) => fieldsOf(form).every((el) => {
    if (el.type === 'radio' || el.type === 'checkbox') return el.checked === el.defaultChecked;
    if (el.tagName === 'SELECT') return [...el.options].every((o) => o.selected === o.defaultSelected || !o.value);
    return el.value === el.defaultValue;
  });
  BG.drafts = {
    get: (key) => storage.get(DRAFT + key),
    keys: () => storage.keys().filter((k) => k.startsWith(DRAFT)).map((k) => k.slice(DRAFT.length)),
    drop: (key) => storage.remove(DRAFT + key),
    clear() { this.keys().forEach(this.drop); },
    capture(form) {
      const key = form.dataset.draft;
      // After an error the typed text is the form's default, so keep its draft.
      if (isDefault(form) && !$('[role="alert"]', form)) this.drop(key);
      else storage.set(DRAFT + key, read(form));
    },
    restore(form) {
      const draft = this.get(form.dataset.draft);
      if (!draft) return false;
      fieldsOf(form).forEach((el) => {
        if (el.type === 'radio' || el.type === 'checkbox') el.checked = draft[el.name] === el.value;
        else if (draft[el.name] !== undefined && el.value !== draft[el.name]) el.value = draft[el.name];
      });
      return true;
    },
  };

  let timer;
  BG.announce = (message) => {
    const live = $('#live');
    live.textContent = '';
    clearTimeout(timer);
    timer = setTimeout(() => { live.textContent = message; }, 60);
  };

  BG.focusOn = (target, block) => {
    const element = typeof target === 'string' ? $(target) : target;
    if (!element) return false;
    element.focus({ preventScroll: true });
    element.scrollIntoView({ block: block || 'nearest' });
    return document.activeElement === element;
  };

  BG.visit = (url) => {
    const link = document.createElement('a');
    link.href = url;
    link.hidden = true;
    document.body.append(link);
    root.htmx.process(link);
    link.click();
    link.remove();
  };
})(window);
