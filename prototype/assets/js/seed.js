/* Synthetic Swordster data. Nothing here describes a real build.
 * Seeds replay the same operations the UI uses, so every total, revision and
 * activity entry agrees with the rules. Dates are relative to today (UTC). */
(function (root) {
  'use strict';
  const BG = (root.BG = root.BG || {});
  const O = BG.ops;

  const PASS_NOTES = {
    'TC-001': 'Title screen in 4 s from a clean folder.',
    'TC-004': 'Keyboard and controller both checked.',
    'TC-006': 'Held for ten seconds mid-combat.',
    'TC-008': 'Position, health and cleared arenas match.',
  };
  const ALL = O.CHECKLIST.map((c) => c.code);
  const REQUIRED = O.CHECKLIST.filter((c) => c.required).map((c) => c.code);

  function emptyDb() {
    return {
      version: 1, scenario: 'empty', nextBuild: 1, nextEvent: 1,
      projects: [{ key: 'Swordster', prefix: 'SWD', nextDefect: 1 }],
      builds: [], defects: [], events: [],
    };
  }

  function writer(db, now) {
    const midnight = new Date(now);
    midnight.setUTCHours(0, 0, 0, 0);
    let clock = 0;
    const at = (daysAgo, time) => {
      const [h, m] = time.split(':').map(Number);
      clock = midnight.getTime() - daysAgo * 864e5 + (h * 60 + m) * 6e4;
    };
    const tick = (minutes) => {
      clock += (minutes || 3) * 6e4;
      return new Date(clock).toISOString();
    };
    const w = {
      at,
      build: (number, platform, configuration, branch, commit, notes) =>
        O.registerBuild(db, { project: 'Swordster', number, platform, configuration, branch, commit, notes }, tick()),
      record: (build, code, result, notes) => O.recordAttempt(db, { buildId: build.id, code, result, notes: notes || '' }, tick(4)),
      pass: (build, codes) => codes.forEach((code) => w.record(build, code, 'Pass', build.number % 2 ? '' : PASS_NOTES[code])),
      correct: (build, code, seq, result, notes, reason) => O.correctAttempt(db, { buildId: build.id, code, seq, result, notes, reason }, tick()),
      approve: (build) => O.approve(db, { buildId: build.id, acknowledged: true }, tick()),
      revoke: (build, reason) => O.revoke(db, { buildId: build.id, reason }, tick(40)),
      defect: (build, code, title, severity, priority, steps, expected, actual, evidence) =>
        O.fileDefect(db, { buildId: build.id, code, title, severity, priority, steps, expected, actual, evidence }, tick()),
      status: (defect, status, claimed, notes) =>
        O.setStatus(db, { defectId: defect.id, status, claimedBuildId: claimed && claimed.id, notes }, tick()),
      observe: (defect, build, outcome, notes) => O.observeDefect(db, { defectId: defect.id, buildId: build.id, outcome, notes }, tick()),
      link: (defect, build, code, notes) => O.linkDefect(db, { defectId: defect.id, buildId: build.id, code, notes }, tick()),
      close: (defect, kind, reason, duplicateOf) => O.dispositionDefect(db, { defectId: defect.id, kind, reason, duplicateOf }, tick()),
    };
    return w;
  }

  const without = (...codes) => ALL.filter((c) => !codes.includes(c));
  const log = (name, lines) => ({ name, kind: 'LOG', simulated: true, text: lines.join('\n') });

  function history(db, w) {
    db.projects[0].nextDefect = 31;

    w.at(16, '09:10');
    const b1042 = w.build(1042, 'Linux', 'Debug', 'develop', '7c19e0a', 'Second arena and dodge roll.');
    w.pass(b1042, REQUIRED);
    w.defect(b1042, null, 'Dodge roll dust lingers after landing', 'Minor', 'Low', 'Dodge roll across the sand arena three times.', 'Dust fades within a second.', 'Dust from the first roll stays until the arena unloads.');
    const rebinding = w.defect(b1042, null, 'Controller bindings reset after a restart', 'Major', 'High', 'Rebind attack to the right trigger. Restart. Open Settings.', 'Attack is still bound to the right trigger.', 'Every binding is back to its default.');
    w.approve(b1042);
    w.revoke(b1042, 'Audio was checked on the wrong export.');
    w.record(b1042, 'TC-009', 'Pass', 'Repeated on the registered export. Music stayed at 40%.');
    w.approve(b1042);

    w.at(13, '10:05');
    const b1043 = w.build(1043, 'Linux', 'Debug', 'feature/autosave', 'e41b7d2', 'First build with autosave.');
    w.pass(b1043, ALL.slice(0, 6));
    w.record(b1043, 'TC-007', 'Fail', 'Save slot shows 0 KB after quitting during autosave.');
    w.record(b1043, 'TC-008', 'Blocked', 'No usable save to load. See TC-007.');
    const truncated = w.defect(b1043, 'TC-007', 'Save file is truncated when quitting during autosave', 'Critical', 'Urgent', 'Clear an arena. Quit while the autosave icon is spinning.', 'The previous save is kept, or the new one is complete.', 'The slot is 0 KB and can’t be loaded.', [
      log('autosave-quit.log', ['[10:41:07] autosave: begin slot 1', '[10:41:07] app: quit requested', '[10:41:07] autosave: handle closed with 0 bytes written']),
    ]);
    w.observe(rebinding, b1043, 'verified', 'Rebound attack, restarted twice. The binding stayed.');
    w.status(rebinding, 'Closed');
    w.defect(b1043, null, 'Stamina bar overlaps the boss name at 1280×720', 'Cosmetic', 'Low', 'Set 1280×720. Enter the boss arena.', 'The name and the bar have space between them.', 'The bar covers the last four letters of the name.');
    const duplicate = w.defect(b1043, null, 'Autosave icon freezes and the slot is unusable', 'Critical', 'High', 'Quit during autosave. Start the game again.', 'The slot loads.', 'The icon freezes and the slot is empty.');
    w.close(duplicate, 'Duplicate', 'Same truncated save as the earlier report, seen from the menu.', truncated.id);

    w.at(11, '13:20');
    const b1044 = w.build(1044, 'Linux', 'Debug', 'fix/autosave-atomic-write', '03fd96b', 'Autosave now writes to a temporary file first.');
    w.status(truncated, 'Ready for Verification', b1044);
    w.pass(b1044, REQUIRED);
    w.observe(truncated, b1044, 'verified', 'Quit during autosave ten times. The previous save loaded every time.');
    w.status(truncated, 'Closed');
    const parry = w.defect(b1044, null, 'Parry sound plays twice on slow frames', 'Minor', 'Medium', 'Limit the game to 20 fps. Parry the first enemy.', 'The sound plays once.', 'The sound plays twice, about 50 ms apart.');
    w.status(parry, 'In Progress');
    w.approve(b1044);

    w.at(8, '08:45');
    const r1045 = w.build(1045, 'Windows', 'Release', 'release/0.9', 'b5520ce', 'First 0.9 release candidate.');
    w.pass(r1045, REQUIRED);
    w.record(r1045, 'TC-009', 'Fail', 'Music is back at 100% after a restart.');
    const audio = w.defect(r1045, 'TC-009', 'Audio settings return to 100% after a restart', 'Minor', 'Medium', 'Set music to 40%. Restart. Open Settings.', 'Music is still at 40%.', 'Music is at 100%.');
    w.defect(r1045, null, 'Frame rate drops when three torches light a room', 'Major', 'Medium', 'Enter the crypt and light all three torches.', 'The frame rate stays above 55 fps.', 'It falls to 31 fps until one torch goes out.');
    w.approve(r1045);

    w.at(6, '09:30');
    const b1046 = w.build(1046, 'Linux', 'Debug', 'develop', '9ad04f3', 'Enemy pathing rewrite.');
    w.pass(b1046, ALL.slice(0, 5));
    w.record(b1046, 'TC-006', 'Fail', 'Enemies stop moving near the stairs.');
    w.correct(b1046, 'TC-006', 1, 'Pass', 'Pause and resume both work.', 'Recorded against the wrong check. The stall has nothing to do with pausing.');
    const pathing = w.defect(b1046, null, 'Enemies stall on the east stairs', 'Major', 'High', 'Lead two enemies up the east stairs in the second arena.', 'Both enemies follow the player.', 'They stop on the third step until the player comes back down.');
    w.pass(b1046, ['TC-007', 'TC-008', 'TC-010']);
    w.approve(b1046);

    w.at(5, '11:15');
    const r1046 = w.build(1046, 'Windows', 'Release', 'release/0.9', 'd27a6f1', 'Second 0.9 release candidate.');
    w.pass(r1046, ALL.slice(0, 7));
    w.record(r1046, 'TC-008', 'Fail', 'Crash to desktop when loading a save from 1045.');
    const loadCrash = w.defect(r1046, 'TC-008', 'Crash when loading a save made on Build 1045', 'Critical', 'High', 'Save on Build 1045. Copy the slot to Build 1046. Load it.', 'The save loads, or the game says the version is not supported.', 'The game closes with no message.', [
      log('load-1045-slot.log', ['[11:52:30] load: slot 1, format 8', '[11:52:30] load: expected format 9', '[11:52:30] fatal: index out of range in arena table']),
    ]);
    w.status(loadCrash, 'In Progress');
    const l1046 = w.build(1046, 'Linux', 'Release', 'release/0.9', 'd27a6f1', 'Second 0.9 release candidate.');
    w.pass(l1046, REQUIRED);

    w.at(4, '14:00');
    const d1046 = w.build(1046, 'Windows', 'Debug', 'develop', '9ad04f3', 'Enemy pathing rewrite.');
    w.pass(d1046, REQUIRED);
    w.record(d1046, 'TC-009', 'Fail', 'Same reset as the 1045 release candidate.');
    w.link(audio, d1046, 'TC-009', 'Music back at 100% after one restart.');
    const exit = w.defect(d1046, null, 'Exit prompt ignores the Escape key', 'Cosmetic', 'Low', 'Choose Exit. Press Escape at the prompt.', 'The prompt closes.', 'Nothing happens.');
    w.close(exit, 'As Designed', 'The prompt asks for an explicit choice so a stray Escape can’t close the game.');
    return { pathing, b1046 };
  }

  function current(db, w, past) {
    w.at(2, '09:40');
    const b1047 = w.build(1047, 'Linux', 'Debug', 'develop', 'a1b2c3d', 'Controller regression check.');
    w.status(past.pathing, 'Ready for Verification', b1047);
    w.pass(b1047, ALL.slice(0, 4));
    w.record(b1047, 'TC-005', 'Fail', 'Attack ignored after pause.');
    const attack = w.defect(b1047, 'TC-005', 'Attack is ignored after pausing', 'Critical', 'Urgent', 'Start a session. Attack once. Pause, resume, then attack again.', 'The second attack lands.', 'Attack ignored after pause. Movement and dodge still respond.', [
      log('attack-after-pause.log', ['[10:06:12] input: attack pressed, state=combat', '[10:06:15] game: paused', '[10:06:21] game: resumed, input map=menu', '[10:06:22] input: attack pressed, no binding in map=menu']),
    ]);
    w.record(b1047, 'TC-006', 'Pass', 'Pausing itself works. The fault is in the first attack afterwards.');
    w.record(b1047, 'TC-007', 'Blocked', 'Can’t clear an arena to reach the shrine without attacking.');

    w.at(2, '15:05');
    const d1047 = w.build(1047, 'Windows', 'Debug', 'develop', 'a1b2c3d', 'Controller regression check.');
    w.status(attack, 'In Progress');
    w.defect(d1047, null, 'Sword trail stays on screen after a parry', 'Minor', 'Medium', 'Parry the first enemy, then stand still.', 'The trail fades with the swing.', 'The trail stays until the next swing.');

    w.at(1, '10:20');
    const b1048 = w.build(1048, 'Linux', 'Debug', 'fix/input-map-after-pause', '4e8d21f', 'Restores the combat input map when a paused session resumes.');
    w.status(attack, 'Ready for Verification', b1048);
    w.record(b1048, 'TC-001', 'Pass', 'Title screen in 4 s from a clean folder.');
    w.record(b1048, 'TC-005', 'Pass', 'Attack lands before and after pausing, on keyboard and controller.');
    w.observe(attack, b1048, 'verified', 'Paused and resumed 20 times in combat. Every attack landed.');
  }

  function crowd(db, w) {
    w.at(1, '16:00');
    const build = w.build(1049, 'Linux', 'Release', 'feature/SWORD-2291-rebuild-the-arena-streaming-system-without-blocking-the-main-thread-during-boss-introductions', '4e8d21f9c03b7a65d1ee20f8b94c7a3310de58af', 'Stress data for long names and crowded tables.');
    const where = ['the crypt', 'the east stairs', 'the sand arena', 'the boss gate', 'the shrine', 'the pause menu', 'the shop'];
    const what = ['Torch light flickers in', 'Footsteps go silent near', 'Camera clips through a wall in', 'Enemy health bar stays visible after leaving', 'Subtitles overlap in'];
    const severities = ['Major', 'Minor', 'Cosmetic', 'Minor', 'Minor'];
    for (let i = 0; i < 46; i += 1) {
      const title = i === 5
        ? 'Unbreakable_asset_path_assets/arenas/boss/introduction/sequence_final_v12_really_final/torch_light_controller.prefab_fails_to_load'
        : `${what[i % what.length]} ${where[i % where.length]}${i > 34 ? ' after loading a save that was made with a controller connected and then disconnected' : ''}`;
      w.defect(build, null, title, i === 3 ? 'Critical' : severities[i % severities.length], BG.rules.PRIORITIES[(i * 3) % 4], 'Generated for the crowded view.', 'No visible fault.', 'Fault is visible.');
    }
    w.record(build, 'TC-001', 'Pass', 'Very long observation. '.repeat(12));
  }

  const SCENARIOS = {
    studio: { title: 'Verification in progress', detail: '1047 is blocked. 1048 carries the fix and still needs regression.' },
    journey: { title: 'Before Build 1047', detail: 'Earlier builds only. Register 1047 and 1048 yourself.' },
    crowded: { title: 'Crowded workspace', detail: 'Adds 46 defects and a very long branch name.' },
    empty: { title: 'Empty workspace', detail: 'No builds, defects or activity.' },
  };

  function seed(scenario, now) {
    const db = emptyDb();
    db.scenario = scenario;
    if (scenario === 'empty') return db;
    const w = writer(db, now);
    const past = history(db, w);
    if (scenario !== 'journey') current(db, w, past);
    if (scenario === 'crowded') crowd(db, w);
    return db;
  }

  BG.seed = { SCENARIOS, seed };
})(typeof window !== 'undefined' ? window : globalThis);
