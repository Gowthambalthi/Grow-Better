'use strict';

/**
 * THE LIVE SWITCHES MUST NOT DRIFT FROM THE MEASURED RECORD.
 *
 * This file exists because the same defect happened three times in one week:
 *
 *   2026-10-28  GROW/GS01/GS05 bled −₹14,795 over 88 live calls before the flag was turned off.
 *   2026-10-29  `enabled:true` was flipped on KEYIDEA and GROW_SCALPING at 10:42 while the
 *               header comment still said "remain off"; GROW fired 5 GS05 calls in that window.
 *   2026-10-29  the operator armed FVG and, through a shared gate, silently armed SWEEP_FVG —
 *               a different engine, −₹974 over 26 closed calls, 10 cancelled.
 *
 * A flag is only a switch if something fails when it disagrees with the record. These are the
 * assertions that fail.
 *
 * REWRITTEN 2026-10-31 FOR THE SWING-ONLY PRODUCT. The operator retired every scalping and
 * intraday engine, so the assertions that used to read "FVG and ORDERFLOW are armed" would now
 * be pinning engines that are not in the product at all. What replaces them is the STRONGER
 * invariant this file was really about: an engine that is out of the product must not be able
 * to emit calls, whatever its archived `enabled` flag still says. Two of the retired entries
 * carry `enabled: true` — that is the exact shape of the 2026-10-29 accident, deliberately left
 * in place so the guard has something to catch.
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const registry = require('../strategy-core/engines');
const { ENGINES, ALL_ENGINES, BY_KEY, liveEnabled, SWEEP_FVG_LIVE } = registry;

test('the product is swing-only', () => {
  assert.deepEqual(ENGINES.map((e) => e.key).sort(), ['CODEX', 'SWING', 'SWPT'],
    'the registry may only offer the daily swing engines — scalping and intraday were retired 2026-10-31');
  for (const e of ENGINES) {
    assert.equal(e.harness, 'daily', e.key + ' must be a daily engine, or the product is not swing-only');
  }
});

test('nothing in the product is armed — both swing engines are measured under the rule', () => {
  const armed = ENGINES.filter((e) => e.enabled !== false).map((e) => e.key);
  assert.deepEqual(armed, [],
    'CODEX measured netPF 0.77 over 98 trades and SWING 1.19 over 22 (docs/BACKTEST-ALL-ENGINES-2026-10-31.md); ' +
    'neither clears ≥30 trades AND netPF ≥1.5 at 12.5 bps, so neither may emit a live call');
});

test('the intraday engines are DELETED, not merely disarmed', () => {
  // 2026-10-31: the operator had every intraday and scalping strategy removed permanently —
  // "remove all files, I only work on swing trade". A flag cannot bring one back, and neither
  // can a stale copy: the keys must not resolve and the files must not exist.
  const deleted = ['FVG', 'ORDERFLOW', 'GB06', 'KEYIDEA', 'GROW_SCALPING', 'SWEEP_FVG'];
  for (const key of deleted) {
    assert.equal(BY_KEY[key], undefined, key + ' must not resolve at all any more');
    assert.ok(!ALL_ENGINES.some((e) => e.key === key), key + ' must not be in ALL_ENGINES');
  }
  const gone = [
    'strategies/orderFlow.js', 'strategies/gb06.js', 'strategies/fvg',
    'strategies/grow', 'strategies/keyidea', 'strategies/orderflow', 'strategies/roc',
  ];
  for (const rel of gone) {
    assert.ok(!fs.existsSync(path.join(__dirname, '..', rel)), rel + ' must be gone from disk');
  }
});

test('the live gate reads the registry flag, so page and scanner cannot disagree', () => {
  for (const e of ENGINES) {
    assert.equal(liveEnabled(e.key), e.enabled !== false,
      `${e.key}: liveEnabled() must agree with its own enabled flag`);
  }
  // An unregistered key must still trade: a study loading an engine the registry has never
  // heard of must not silently stop because of a flag it never had.
  assert.equal(liveEnabled('SOME_UNREGISTERED_STUDY'), true);
});

test('the SWEEP_FVG intraday scanner cannot be armed at all — it no longer exists', () => {
  // It used to have its own switch because one flag arming two engines caused a live loss on
  // 2026-10-29. The stronger fix now applies: the scanner was deleted with the rest of the
  // intraday stack, so there is no creation site to gate.
  assert.equal(SWEEP_FVG_LIVE, false, 'the constant must still answer false for old callers');
  assert.equal(liveEnabled('SWEEP_FVG'), true,
    'an unknown key falls back to the documented default — it can no longer speak for an engine');
  assert.ok(!fs.existsSync(path.join(__dirname, '..', 'strategies/fvg/sweepFvgLive.js')),
    'the sweep scanner must be gone from disk, not gated');
  // The construction site lives inside the tick-capture arming function, which can no longer run:
  // its only call site is behind `if (false && …)`. That is the invariant worth pinning, because
  // the route-level reads of `app.get('sweepFvgLive')` are harmless when nothing sets it.
  const server = fs.readFileSync(path.join(__dirname, '..', 'Server.js'), 'utf8');
  assert.match(server, /if \(false && shouldArmCapture\)/,
    'the intraday capture path must be statically disabled, not armed by an env flag');
  const code = server.replace(/^\s*\/\/.*$/gm, '');
  const calls = code.match(/armOrderflowCapture\(/g) || [];
  assert.equal(calls.length, 2,
    'armOrderflowCapture must appear only as its own definition and the disabled call site');
});
