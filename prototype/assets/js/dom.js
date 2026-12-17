/* Escaping templates, in-place updates and formatting. */
(function (root) {
  'use strict';
  const BG = (root.BG = root.BG || {});

  class Raw {
    constructor(value) { this.value = value; }
    toString() { return this.value; }
  }
  const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  const escape = (value) => String(value).replace(/[&<>"']/g, (c) => ESCAPES[c]);
  function serialise(value) {
    if (value === null || value === undefined || value === false || value === true) return '';
    if (value instanceof Raw) return value.value;
    if (Array.isArray(value)) return value.map(serialise).join('');
    return escape(value);
  }
  /* Tagged template. Every interpolation is escaped unless it is itself html``. */
  function html(strings, ...values) {
    let out = '';
    strings.forEach((part, i) => { out += part + (i < values.length ? serialise(values[i]) : ''); });
    return new Raw(out);
  }
  const attr = (name, on) => new Raw(on ? ` ${name}` : '');
  const icon = (name, className) => html`<svg class="icon ${className || ''}" aria-hidden="true" focusable="false"><use href="#i-${name}"></use></svg>`;

  /* Update a tree in place so focus, caret and scroll survive a save. */
  const keyOf = (node) => (node.nodeType === 1 ? node.id || node.getAttribute('data-key') : null);
  function morph(from, to) {
    if (from.nodeType === 3) {
      if (from.data !== to.data) from.data = to.data;
      return;
    }
    if (from.nodeType !== 1) return;
    // Whoever is reading decides whether a disclosure stays open.
    const skip = (name) => name === 'open' && from.nodeName === 'DETAILS';
    for (const { name } of [...from.attributes]) {
      if (!to.hasAttribute(name) && !skip(name)) from.removeAttribute(name);
    }
    for (const { name, value } of [...to.attributes]) {
      if (from.getAttribute(name) !== value && !skip(name)) from.setAttribute(name, value);
    }
    if (from.nodeName === 'TEXTAREA') {
      if (from.value !== to.value) from.value = to.value;
      return;
    }
    morphChildren(from, to);
    if (from.nodeName === 'INPUT') {
      if (from.type === 'checkbox' || from.type === 'radio') from.checked = to.checked;
      else if (from.value !== to.value) from.value = to.value;
    }
    if (from.nodeName === 'SELECT') from.value = to.value;
  }
  function morphChildren(from, to) {
    const wanted = new Set([...to.childNodes].map(keyOf).filter(Boolean));
    const keyed = new Map();
    [...from.childNodes].forEach((node) => {
      const key = keyOf(node);
      if (!key) return;
      if (wanted.has(key)) keyed.set(key, node);
      else node.remove();
    });
    let cursor = from.firstChild;
    [...to.childNodes].forEach((next) => {
      const key = keyOf(next);
      let match = null;
      if (key) {
        match = keyed.get(key) || null;
        if (match && match.nodeName !== next.nodeName) match = null;
        // Drop unkeyed leftovers rather than moving the match, which would blur it.
        while (match && cursor && cursor !== match && !keyOf(cursor)) {
          const gone = cursor;
          cursor = cursor.nextSibling;
          gone.remove();
        }
      } else if (cursor && !keyOf(cursor) && cursor.nodeType === next.nodeType && cursor.nodeName === next.nodeName) {
        match = cursor;
      }
      if (!match) {
        from.insertBefore(next, cursor);
      } else {
        if (match === cursor) cursor = cursor.nextSibling;
        else from.insertBefore(match, cursor);
        morph(match, next);
      }
    });
    while (cursor) {
      const gone = cursor;
      cursor = cursor.nextSibling;
      gone.remove();
    }
  }
  function update(element, content) {
    const template = document.createElement('template');
    template.innerHTML = serialise(content);
    morphChildren(element, template.content);
  }

  const time = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', timeZone: 'UTC', hourCycle: 'h23' });
  const day = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', timeZone: 'UTC' });
  const longDay = new Intl.DateTimeFormat('en-GB', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC' });
  const dayKey = (iso) => iso.slice(0, 10);
  const today = () => new Date().toISOString().slice(0, 10);
  const yesterday = () => new Date(Date.now() - 864e5).toISOString().slice(0, 10);

  const format = {
    dayKey,
    time: (iso) => time.format(new Date(iso)),
    when(iso) {
      const prefix = dayKey(iso) === today() ? 'Today' : dayKey(iso) === yesterday() ? 'Yesterday' : day.format(new Date(iso));
      return `${prefix} ${time.format(new Date(iso))} UTC`;
    },
    heading(iso) {
      const full = longDay.format(new Date(iso));
      return dayKey(iso) === today() ? `Today, ${full}` : dayKey(iso) === yesterday() ? `Yesterday, ${full}` : full;
    },
    plural: (n, one, many) => `${n} ${n === 1 ? one : many || `${one}s`}`,
  };
  /* `inline` is for times inside a sentence. */
  const stamp = (iso, inline) => {
    const when = format.when(iso);
    return html`<time datetime="${iso}">${inline ? when.replace(/^(Today|Yesterday)/, (word) => word.toLowerCase()) : when}</time>`;
  };

  Object.assign(BG, { html, attr, icon, update, format, stamp, Raw });
})(window);
