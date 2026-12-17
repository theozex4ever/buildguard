/* Simulated server, tab snapshot, drafts and preferences.
 * localStorage stands in for the database, so a second tab is a real second
 * client. If storage is unavailable the prototype runs from memory. */
(function (root) {
  'use strict';
  const BG = (root.BG = root.BG || {});
  const { ApiError } = BG.ops;

  const KEYS = { db: 'buildguard.m0.db', drafts: 'buildguard.m0.drafts', prefs: 'buildguard.m0.prefs' };
  const memory = {};
  const storage = {
    get(key) {
      try {
        const raw = localStorage.getItem(key);
        if (raw !== null) return raw;
      } catch (_) { /* storage blocked: fall through to memory */ }
      return key in memory ? memory[key] : null;
    },
    set(key, value) {
      memory[key] = value;
      try { localStorage.setItem(key, value); } catch (_) { /* keep the in-memory copy */ }
    },
  };
  const readJson = (key, fallback) => {
    try {
      const parsed = JSON.parse(storage.get(key));
      return parsed === null ? fallback : parsed;
    } catch (_) {
      return fallback;
    }
  };

  const SAVE_DELAY = 240;
  const demo = { failNext: false, lastExchange: null };
  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  const server = {
    read() {
      const db = readJson(KEYS.db, null);
      if (db && db.version === 1) return db;
      return server.reset('studio');
    },
    reset(scenario) {
      const db = BG.seed.seed(scenario, Date.now());
      // Revisions restart on reset. The stamp keeps an old tab from matching.
      db.stamp = `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
      storage.set(KEYS.db, JSON.stringify(db));
      return db;
    },
    /* Conditional write. `expected` holds the revisions this client last read. */
    write(operation, input, expected) {
      const db = server.read();
      const stale =
        (expected.stamp && expected.stamp !== db.stamp) ||
        Object.entries(expected.builds || {}).some(([id, rev]) => {
          const build = db.builds.find((b) => b.id === Number(id));
          return !build || build.revision !== rev;
        }) ||
        Object.entries(expected.defects || {}).some(([id, rev]) => {
          const defect = db.defects.find((d) => d.id === id);
          return !defect || defect.revision !== rev;
        });
      if (stale) throw new ApiError(409, 'stale_revision', 'This page is out of date. Refresh it, then save again.');
      const result = BG.ops[operation](db, input, new Date().toISOString());
      storage.set(KEYS.db, JSON.stringify(db));
      return result;
    },
  };

  const store = {
    KEYS,
    demo,
    db: null,
    load() {
      store.db = server.read();
      return store.db;
    },
    isBehind() {
      const latest = server.read();
      return latest.stamp !== store.db.stamp || latest.nextEvent !== store.db.nextEvent;
    },
    reset(scenario) {
      store.db = server.reset(scenario);
      drafts.clear();
      return store.db;
    },
    expected(buildId, defectId) {
      const expected = { stamp: store.db.stamp, builds: {}, defects: {} };
      const build = store.db.builds.find((b) => b.id === Number(buildId));
      const defect = store.db.defects.find((d) => d.id === defectId);
      if (build) expected.builds[build.id] = build.revision;
      if (defect) expected.defects[defect.id] = defect.revision;
      return expected;
    },
    /* Saves run one at a time so quick keyboard entry never races itself. */
    save(operation, input, scope) {
      const run = async () => {
        await wait(SAVE_DELAY);
        if (demo.failNext) {
          demo.failNext = false;
          throw new ApiError(503, 'save_failed', 'The save didn’t reach the server. Nothing was recorded.');
        }
        const result = server.write(operation, input, store.expected((scope || {}).buildId, (scope || {}).defectId));
        store.load();
        return result;
      };
      const next = store.queue.then(run, run);
      store.queue = next.catch(() => {});
      return next;
    },
    queue: Promise.resolve(),
    /* Writes behind this tab's back, as a second client would. */
    writeElsewhere(buildId) {
      const build = server.read().builds.find((b) => b.id === buildId);
      server.write('recordAttempt', { buildId, code: 'TC-009', result: 'Pass', notes: 'Recorded in another tab (simulated).' }, {});
      return build.revision + 1;
    },
    /* Calls the approval rule with no UI in front of it. */
    approveDirectly(buildId) {
      const build = store.db.builds.find((b) => b.id === buildId);
      const request = `POST /api/builds/${buildId}/approvals\n${JSON.stringify({ revision: build.revision })}`;
      const had = BG.rules.currentApproval(server.read().builds.find((b) => b.id === buildId) || build);
      try {
        const approval = server.write('approve', { buildId }, store.expected(buildId));
        store.load();
        demo.lastExchange = { request, ok: true, status: had ? '200 OK' : '201 Created', body: JSON.stringify({ revision: approval.revision, approved_at: approval.at }, null, 2) };
      } catch (error) {
        if (!(error instanceof ApiError)) throw error;
        const body = { error: error.code, message: error.message };
        if (error.verdict) {
          body.readiness = error.verdict.readiness;
          body.reasons = [
            ...error.verdict.blockers.map((b) => (b.kind === 'defect' ? `${b.defect.id} unresolved` : `${b.item.code} ${BG.rules.resultOf(b.item)}`)),
            ...(error.verdict.counts.pending ? [`${error.verdict.counts.pending} required pending`] : []),
            ...error.verdict.warnings.map((w) => `${w.ref} not acknowledged`),
          ];
        }
        demo.lastExchange = { request, ok: false, status: `${error.status} ${error.status === 409 ? 'Conflict' : 'Error'}`, body: JSON.stringify(body, null, 2) };
      }
      return demo.lastExchange;
    },
  };

  /* Unsaved text, kept per form so a failed save or a reload loses nothing. */
  const drafts = {
    all: readJson(KEYS.drafts, {}),
    get(key) { return drafts.all[key] || null; },
    set(key, name, value) {
      drafts.all[key] = { ...(drafts.all[key] || {}), [name]: value };
      drafts.persist(key);
    },
    drop(key) {
      delete drafts.all[key];
      drafts.persist(key);
    },
    clear() {
      drafts.all = {};
      storage.set(KEYS.drafts, '{}');
    },
    /* Merge one key so two tabs don't erase each other's drafts. */
    persist(key) {
      const saved = readJson(KEYS.drafts, {});
      if (drafts.all[key]) saved[key] = drafts.all[key];
      else delete saved[key];
      storage.set(KEYS.drafts, JSON.stringify(saved));
    },
  };

  const prefs = {
    values: { theme: 'dark', shortcuts: true, sidebar: null, ...readJson(KEYS.prefs, {}) },
    set(name, value) {
      prefs.values[name] = value;
      storage.set(KEYS.prefs, JSON.stringify(prefs.values));
    },
  };

  BG.store = store;
  BG.drafts = drafts;
  BG.prefs = prefs;
})(typeof window !== 'undefined' ? window : globalThis);
