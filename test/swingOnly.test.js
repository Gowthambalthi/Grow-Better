'use strict';

/**
 * test/swingOnly.test.js — THE PRODUCT IS SWING-ONLY, AND THAT IS ENFORCED HERE.
 *
 * On 2026-10-31 the operator deleted every intraday and scalping strategy permanently:
 * "remove all files, I only work on swing trade". The intraday engines' own tests went with
 * them (they tested code that no longer exists, and a test for a deleted engine asserts
 * nothing about what ships). What must NOT go with them is the guarantee those tests carried
 * — so it is consolidated here, in one file, instead of being lost.
 *
 * The three facts this file protects:
 *   1. The registry holds exactly the three swing engines and nothing else.
 *   2. None of them may emit a live call (none clears ≥30 trades AND netPF ≥1.5 at 12.5 bps).
 *   3. No intraday key resolves any more — not through BY_KEY, not through liveEnabled() — and
 *      no strategy file is a renamed copy of another (the 2026-10-17 incident).
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const registry = require('../strategy-core/engines');
const { ENGINES, ALL_ENGINES, BY_KEY, liveEnabled, catalogue } = registry;

const ROOT = path.join(__dirname, '..');

test('the backend registers exactly the three swing engines', () => {
  assert.deepEqual(ALL_ENGINES.map((e) => e.key).sort(), ['CODEX', 'SWING', 'SWPT'],
    'ALL_ENGINES must hold the three swing engines and no intraday engine');
  assert.deepEqual(ENGINES.map((e) => e.key).sort(), ['CODEX', 'SWING', 'SWPT']);
  for (const e of ENGINES) {
    assert.equal(e.harness, 'daily', e.key + ' must be a daily engine — intraday is deleted');
  }
});

test('the intraday keys no longer exist anywhere in the registry', () => {
  const gone = ['FVG', 'ORDERFLOW', 'GB06', 'KEYIDEA', 'GROW_SCALPING', 'SWEEP_FVG'];
  for (const key of gone) {
    assert.equal(BY_KEY[key], undefined, key + ' must not resolve — it was deleted, not disarmed');
    assert.equal(liveEnabled(key), true,
      key + ' is unknown now, so liveEnabled() falls back to its documented default (true) '
      + 'rather than speaking for an engine that no longer exists');
    assert.ok(!catalogue().some((e) => e.key === key), key + ' must not be in the catalogue');
  }
});

test('no swing engine may emit a live call — none has proved itself at the real toll', () => {
  const armed = ENGINES.filter((e) => e.enabled !== false).map((e) => e.key);
  assert.deepEqual(armed, [],
    'Institutional Swing Breakout netPF 0.77 over 98 trades, GB Ultra Strict 1.19 over 22, '
    + 'Swing Pullback in Trend 0.99 over 2,783 — none clears ≥30 trades AND netPF ≥1.5 at '
    + '12.5 bps, so none may emit a live call');
});

test('every registered strategy file exists in its own author folder', () => {
  for (const e of ENGINES) {
    assert.ok(fs.existsSync(path.join(ROOT, e.file)), e.key + ' points at a missing file: ' + e.file);
    assert.match(e.file, /^strategies\/(mine|ai)\//,
      e.key + ' must live under strategies/mine/ (the operator\'s) or strategies/ai/ (the AI\'s)');
  }
});

test('no unregistered strategy file is a renamed copy of a registered engine', () => {
  // The 2026-10-17 incident: two files were uploaded as "new strategies" and were the
  // order-flow engine with a new header. A renamed copy is not a second measurement.
  const read = (rel) => fs.readFileSync(path.join(ROOT, rel), 'utf8');
  const norm = (s) => s.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '')
    .replace(/\s+/g, ' ').trim();
  const registered = new Map(ENGINES.map((e) => [e.file.replace(/\\/g, '/'), norm(read(e.file))]));
  const files = [];
  for (const dir of ['strategies/mine', 'strategies/ai']) {
    for (const name of fs.readdirSync(path.join(ROOT, dir))) {
      if (name.endsWith('.js')) files.push(dir + '/' + name);
    }
  }
  for (const rel of files) {
    if (registered.has(rel)) continue;
    const body = norm(read(rel));
    for (const [other, otherBody] of registered) {
      assert.notEqual(body, otherBody, rel + ' is a copy of ' + other + ' — that is not a new strategy');
    }
  }
});
