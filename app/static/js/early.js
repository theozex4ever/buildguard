/* Runs before first paint so theme and sidebar never flash. */
(function () {
  'use strict';
  const root = document.documentElement;
  root.classList.add('js');
  let prefs = {};
  try { prefs = JSON.parse(localStorage.getItem('buildguard.prefs')) || {}; } catch (_) { /* storage may be blocked */ }
  const light = matchMedia('(prefers-color-scheme: light)').matches;
  root.dataset.theme = prefs.theme === 'system' ? (light ? 'light' : 'dark') : prefs.theme || 'dark';
  const narrow = matchMedia('(max-width: 75rem)').matches;
  root.dataset.sidebar = prefs.sidebar || (narrow ? 'collapsed' : 'open');
  (prefs.dismissed || []).forEach((key) => root.setAttribute(`data-dismissed-${key}`, ''));
})();
