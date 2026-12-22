/* Command palette: jump to any build, defect or action from the keyboard. */
(function (root) {
  'use strict';
  const BG = root.BG;
  const { $ } = BG;
  const dialog = $('#palette');
  const input = $('#palette-input');
  const list = $('#palette-list');
  const LIMIT = { Actions: 8, Builds: 6, Defects: 6 };
  let data = null;
  let shown = [];
  let active = 0;

  const PAGES = [
    ['Overview', '/', 'home'], ['Builds', '/builds', 'list'], ['Defects', '/defects', 'list bugs'], ['Compare builds', '/compare', 'diff'],
    ['Activity', '/activity', 'history log'], ['Settings', '/settings', 'theme preferences'],
    ['Register build', '/builds/new', 'new create'], ['Report defect', '/defects/new', 'new bug create'],
    ['Unresolved defects', '/defects?status=unresolved', 'open bugs'], ['Blocked builds', '/builds?readiness=Blocked', ''],
  ];

  function actions() {
    const view = $('#view');
    const found = [];
    const id = view.dataset.build;
    if (id) {
      const number = $('[data-testid="build-number"]').textContent;
      found.push([`Report a defect on Build ${number}`, `/defects/new?build=${id}`, 'bug this'], [`Open the Build ${number} report`, `/builds/${id}/report`, 'share export markdown this'],
        [`Go to sign-off on Build ${number}`, `/builds/${id}?focus=signoff`, 'approve this']);
    }
    return [...found, ...PAGES].map(([title, url, words]) => ({ title, url, words }));
  }

  /* Every word must appear. Earlier and whole-start matches rank first. */
  function score(item, words) {
    const title = item.title.toLowerCase();
    const rest = `${item.detail || ''} ${item.state || ''} ${item.words || ''}`.toLowerCase();
    let total = 0;
    for (const word of words) {
      const at = title.indexOf(word);
      if (at === 0) total += 4;
      else if (at > 0) total += /\W/.test(title[at - 1]) ? 3 : 1;
      else if (rest.includes(word)) total += 0.5;
      else return 0;
    }
    return total;
  }

  function search() {
    const words = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    const groups = { Actions: actions(), Builds: data ? data.builds : [], Defects: data ? data.defects : [] };
    let sections = Object.entries(groups).map(([name, items]) => {
      const ranked = words.length
        ? items.map((item, order) => ({ item, order, rank: score(item, words) })).filter((x) => x.rank).sort((a, b) => b.rank - a.rank || a.order - b.order)
        : items.map((item) => ({ item, rank: 1 }));
      return { name, best: ranked.length ? ranked[0].rank : 0, items: ranked.slice(0, words.length ? LIMIT[name] : 4).map((x) => x.item) };
    }).filter((s) => s.items.length);
    if (words.length) sections = sections.sort((a, b) => b.best - a.best);
    shown = sections.flatMap((s) => s.items);
    active = 0;
    draw(sections);
  }

  function element(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text) el.textContent = text;
    return el;
  }

  function draw(sections) {
    const content = document.createDocumentFragment();
    let index = 0;
    sections.forEach((section) => {
      const group = element('div', 'palette-group');
      group.setAttribute('role', 'group');
      group.setAttribute('aria-label', section.name);
      group.append(element('p', 'palette-heading', section.name));
      section.items.forEach((item) => {
        const option = element('div', 'palette-option');
        option.id = `palette-${index}`;
        option.dataset.index = index;
        option.setAttribute('role', 'option');
        option.append(element('span', 'palette-title', item.title));
        if (item.state) option.append(element('span', 'palette-state', item.state));
        if (item.detail) option.append(element('span', 'palette-detail', item.detail));
        group.append(option);
        index += 1;
      });
      content.append(group);
    });
    if (!shown.length) content.append(element('p', 'palette-empty', data ? 'Nothing matches. Try a build number, a defect ID or a word from its title.' : 'Loading…'));
    list.replaceChildren(content);
    mark();
  }

  function mark() {
    BG.$$('.palette-option', list).forEach((option, i) => option.setAttribute('aria-selected', String(i === active)));
    const current = $(`#palette-${active}`);
    if (current) {
      input.setAttribute('aria-activedescendant', current.id);
      current.scrollIntoView({ block: 'nearest' });
    } else input.removeAttribute('aria-activedescendant');
  }

  function choose(index) {
    const item = shown[index];
    if (!item) return;
    dialog.close();
    BG.visit(item.url);
  }

  BG.openPalette = async () => {
    if (dialog.open) return dialog.close();
    if ($('dialog[open]')) return undefined;
    input.value = '';
    dialog.showModal();
    search();
    const version = $('#view').dataset.version;
    if (data && String(data.version) === version) return undefined;
    try {
      const response = await fetch('/palette.json');
      if (response.ok) { data = await response.json(); search(); }
    } catch (_) { /* Pages still work from the static list. */ }
    return undefined;
  };

  input.addEventListener('input', search);
  dialog.addEventListener('keydown', (event) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step && shown.length) { event.preventDefault(); active = (active + step + shown.length) % shown.length; mark(); }
    if (event.key === 'Enter') { event.preventDefault(); choose(active); }
  });
  list.addEventListener('pointermove', (event) => {
    const option = event.target.closest('.palette-option');
    if (option && Number(option.dataset.index) !== active) { active = Number(option.dataset.index); mark(); }
  });
  dialog.addEventListener('click', (event) => {
    const option = event.target.closest('.palette-option');
    if (option) choose(Number(option.dataset.index));
    else if (event.target === dialog) dialog.close();
  });
})(window);
