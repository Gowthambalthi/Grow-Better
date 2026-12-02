'use strict';

/**
 * The two ported DAILY engines — CODEX (TB01) and SWING (SW01).
 *
 * These pin the five corrections the ports make to the Pine they came from, because
 * every one of them is a way the original could look right while being wrong:
 *
 *   - the base EXCLUDES the decision day (the Pine's `high[1..30]`);
 *   - the buy pocket refuses a chase (close above base + 0.6 ATR);
 *   - the stop uses the swing low BEFORE the break, never the decision bar's own low;
 *   - the index gate is read AS OF the decision date — reading the latest session both
 *     leaked the future and turned the gate into one bit of today's news;
 *   - the cheat-pivot branch is GONE, because volRatio ≤ 1.2 and ≥ 1.5 cannot both hold.
 *
 * And the property that makes all of the above meaningful: the engine asked about a
 * day gives the same answer whether or not the future is in the array.
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const codex = require('../strategies/mine/archive/institutionalSwingBreakout');
const swing = require('../strategies/mine/archive/gbUltraStrictSwing');
const daily = require('../strategy-core/dailyBars');

const ROOT = path.join(__dirname, '..');

/** A synthetic session series: [date, open, high, low, close, volume]. */
const session = (i, over) => Object.assign({
  date: '2026-01-' + String((i % 28) + 1).padStart(2, '0'),
  open: 100, high: 101, low: 99, close: 100.5, volume: 1000,
}, over || {});

/** 205 sessions of a flat, quiet market — enough history for every lookback. */
function flatHistory(n = 205) {
  const out = [];
  for (let i = 0; i < n; i++) {
    const date = new Date(Date.UTC(2025, 0, 1) + i * 86400000).toISOString().slice(0, 10);
    out.push({ date, open: 100, high: 100.6, low: 99.4, close: 100, volume: 1000 });
  }
  return out;
}

test('the daily fold NEVER hands the forming session to a gate', () => {
  const agg = daily.createDailyBars();
  agg.push(['2026-01-05 09:15', 10, 11, 9, 10.5, 100]);
  agg.push(['2026-01-05 15:29', 10.5, 12, 10, 11.5, 100]);
  assert.equal(agg.completed().length, 0, 'the first session is still forming — nothing is completed');
  agg.push(['2026-01-06 09:15', 11.5, 12, 11, 11.8, 100]);
  const done = agg.completed();
  assert.equal(done.length, 1, 'the second session closes the first');
  assert.equal(done[0].date, '2026-01-05');
  assert.equal(done[0].high, 12, 'the completed session carries its own extremes');
  assert.equal(done[0].close, 11.5);
});

test('indexThrough stops at the decision date — the fix for a lookahead that measured zero trades', () => {
  const idx = [
    { date: '2026-01-01', close: 100 },
    { date: '2026-01-02', close: 101 },
    { date: '2026-01-05', close: 102 },
    { date: '2026-01-06', close: 103 },
  ];
  assert.deepEqual(daily.indexThrough(idx, '2026-01-02').map((s) => s.close), [100, 101]);
  assert.equal(daily.indexThrough(idx, '2026-01-06').length, 4);
  assert.deepEqual(daily.indexThrough(idx, '2025-12-31'), [], 'before the series starts there is no reading');
});

/** A valid breakout whose base is DELIBERATELY WIDE, with the geometry otherwise untouched. */
function wideBaseBreakout() {
  const out = [];
  for (let i = 0; i < 205; i++) {
    const date = new Date(Date.UTC(2025, 0, 1) + i * 86400000).toISOString().slice(0, 10);
    const c = 100 + 0.05 * i;
    out.push({ date, open: c * 0.999, high: c * 1.003, low: c * 0.997, close: c, volume: 1000 });
  }
  // Widen the base's EARLY lows only — the sessions ATR14 does not read — so the base range
  // explodes while the breakout's ATR and pocket arithmetic stay exactly as they were.
  const base = out.slice(-31, -1);
  for (let i = 0; i < base.length - 14; i++) base[i].low = base[i].low * 0.4;
  const last = out[out.length - 1];
  let baseHigh = -Infinity;
  for (const s of base) if (s.high > baseHigh) baseHigh = s.high;
  const atr = daily.sessionAtr(out, 14);
  last.close = baseHigh + 0.3 * atr;
  last.open = baseHigh - 0.1 * atr;
  last.high = last.close + 0.03 * atr;
  last.low = last.close - 0.2 * atr;
  last.volume = 4000;
  return out;
}

test('CODEX v2 does NOT gate the base range, but can still be put back into v1 mode', () => {
  // CHANGED 2026-11-01. v1 refused any base wider than 20%. Measured on 453,447 symbol-days
  // (docs/research/BREAKOUT-CODEX.md), that one condition took the breakout's 30-session
  // forward return from +2.05% to +0.37% — it removed four fifths of the edge while rejecting
  // 60% of the candidates. So v2 does not enforce it. The base is still COMPUTED (it is what
  // defines the breakout level, the chase ceiling and the failure cut), and `requireTightBase`
  // must still bring the old refusal back exactly, because that is how v1 is reproduced.
  const sessions = wideBaseBreakout();
  // minRiskPct: 0 — NOT to weaken anything, but to isolate what this test is about. The fixture
  // is a synthetic steady climb, so its 10-session swing low sits 1.00% under the entry and the
  // v3 risk floor (2%) refuses it for a reason that has nothing to do with base width. The floor
  // is measured redundant anyway: dropping it changes 0 of 265 real trades (breakoutTruth.js),
  // because the harness applies its own 0.5-15% band afterwards. minRS and filterMarketGate are
  // already disabled here for the same reason.
  const cfg = { minRS: -1000, filterMarketGate: false, minRiskPct: 0 };

  assert.equal(codex.DEFAULTS.requireTightBase, false,
    'v2 must not gate the base range by default');
  assert.ok(codex.setup({ sessions, config: cfg }),
    'a wide base that breaks out with the right geometry must be ADMITTED by v2');
  assert.equal(codex.setup({ sessions, config: Object.assign({ requireTightBase: true }, cfg) }), null,
    'requireTightBase: true must restore the v1 refusal on the same fixture');
});

// The ceiling is interpolated from the module so this name cannot drift from the config the
// way the registry label did (it advertised 0.6 ATR while DEFAULTS enforced 0.8).
test(`CODEX refuses to chase: a close above base + ${codex.DEFAULTS.maxChaseATR} ATR is not in the pocket`, () => {
  const sessions = flatHistory();
  const last = sessions[sessions.length - 1];
  // Break the base high (100.6) but by far more than the pocket allows.
  last.close = 108;
  last.high = 108.2;
  last.low = 107;
  last.open = 107.2;
  last.volume = 4000;
  const found = codex.setup({ sessions, config: {} });
  assert.equal(found, null, 'extended breakouts are continuation, not an entry');
});

/** A rising history whose last session is a valid first break out of a tight base. */
function breakoutHistory() {
  const out = [];
  for (let i = 0; i < 205; i++) {
    const date = new Date(Date.UTC(2025, 0, 1) + i * 86400000).toISOString().slice(0, 10);
    const c = 100 + 0.05 * i;
    out.push({ date, open: c * 0.999, high: c * 1.003, low: c * 0.997, close: c, volume: 1000 });
  }
  const last = out[out.length - 1];
  const base = out.slice(-31, -1);
  let baseHigh = -Infinity;
  for (const s of base) if (s.high > baseHigh) baseHigh = s.high;
  const atr = daily.sessionAtr(out, 14);
  // A close 0.3 ATR above the base high: inside the pocket (≤0.6 ATR), so it is a break
  // without a chase.
  last.close = baseHigh + 0.3 * atr;
  last.open = baseHigh - 0.1 * atr;
  last.high = last.close + 0.03 * atr;
  last.low = last.close - 0.2 * atr;
  last.volume = 4000;
  return out;
}

// RENAMED 2026-11-02. It used to say "first break", but the condition that made that true —
// `prev.close <= baseHigh` — refused 0 of 454,829 symbol-days and was removed as dead code:
// the previous session sits inside the base window, so its own high is part of baseHigh and a
// close can never exceed it. The test's assertions never covered that clause, so only the
// name changes. A test name must not advertise a rule the module no longer has.
test('CODEX admits a break inside the pocket', () => {
  const sessions = breakoutHistory();
  const found = codex.setup({ sessions, config: { minRS: -1000, filterMarketGate: false, minRiskPct: 0 } });
  assert.ok(found, 'a tight base broken by 0.3 ATR with the volume and close it asks for is the setup');
  assert.equal(found.side, 'LONG');
  assert.ok(found.invalidation < found.entry, 'the stop is below the entry');
});

test('the stop is built from the sessions BEFORE the break, never the decision bar', () => {
  // Behaviourally this is hard to isolate: the decision bar's RANGE legitimately feeds
  // ATR, so lowering its low moves the ATR-based arm. What the fix actually pins is the
  // WINDOW — the swing low is taken over the `swingLowDays` sessions ending at n-2, so a
  // new low ON the decision bar can never become the structural stop. That is a source
  // property, and it is asserted as one rather than faked with a fixture.
  const src = fs.readFileSync(path.join(ROOT, 'strategies', 'mine', 'institutionalSwingBreakout.js'), 'utf8');
  assert.match(src, /const swingWindow = sessions\.slice\(Math\.max\(0, n - 1 - cfg\.swingLowDays\), n - 1\);/,
    'the swing low must be taken over sessions ending at n-1 EXCLUSIVE — including the decision bar is the Pine bug being fixed');
  const swingSrc = fs.readFileSync(path.join(ROOT, 'strategies', 'mine', 'gbUltraStrictSwing.js'), 'utf8');
  assert.match(swingSrc, /const swingWindow = sessions\.slice\(Math\.max\(0, n - 1 - cfg\.swingLowDays\), n - 1\);/,
    'SWING must exclude the decision bar from its swing low too');
});

test('SWING has no cheat-pivot branch — the Pine shipped one that could never fire', () => {
  // The INVARIANT IS THE CODE, NOT THE WORD. The file's header explains at length why the
  // branch was dropped, so a test that banned the noun would forbid documenting the fix.
  // What must not exist is the identifier and the contradictory gate it carried.
  const src = fs.readFileSync(path.join(ROOT, 'strategies', 'mine', 'gbUltraStrictSwing.js'), 'utf8');
  // COMMENTS ARE REMOVED FIRST. The header explains the defect by name, so scanning raw
  // text would forbid describing the very thing the test protects against.
  const code = src.replace(/\/\*[\s\S]*?\*\//g, '').replace(/^\s*\/\/.*$/gm, '');
  assert.ok(!/cheatPivot|isCheatPivot/.test(code),
    'no cheat-pivot branch may exist: it required volRatio ≤ 1.2 while strict mode required ≥ 1.5');
  assert.ok(!/volRatio\s*<=\s*1\.2/.test(code),
    'nor may the ≤1.2 condition that made it unreachable survive anywhere in code');
});

test('every swing engine is registered, DISARMED, and marked as a daily harness', () => {
  const { BY_KEY, ENGINES } = require('../strategy-core/engines');
  assert.deepEqual(ENGINES.map((e) => e.key).sort(), ['CODEX', 'SWING', 'SWPT']);
  for (const key of ['CODEX', 'SWING', 'SWPT']) {
    const e = BY_KEY[key];
    assert.ok(e, key + ' must be in the registry');
    assert.equal(e.enabled, false, key + ' measured netPF below the rule — it must not emit live calls');
    assert.equal(e.harness, 'daily', key + ' must declare the harness that can measure it');
    assert.equal(e.setups.length, 1);
  }
  assert.equal(BY_KEY.CODEX.setups[0].setup, 'TB01');
  assert.equal(BY_KEY.SWING.setups[0].setup, 'SW01');
  assert.equal(BY_KEY.SWPT.setups[0].setup, 'SP01');
});

// ---------------------------------------------------------------------------
// SWPT — the port of run_swing_50_swing.py, and the lookahead it shipped with.
// ---------------------------------------------------------------------------

test('a pivot is only usable once ITS OWN confirmation bar has printed', () => {
  const swingPoint = require('../strategies/ai/swingPullbackInTrend');
  // A pivot at index 30 with lookback 10 is knowable only from index 41 onward. The Python
  // admitted it at index 31 (idx < i), which is the whole of its PF 1.67.
  assert.equal(swingPoint.pivotConfirmed(30, 31, 10), false,
    'at bar 31 the pivot at 30 cannot be confirmed — bars 32..40 have not printed');
  assert.equal(swingPoint.pivotConfirmed(30, 40, 10), false,
    'at bar 40 the last confirming bar (40) is the decision bar itself, which has not closed');
  assert.equal(swingPoint.pivotConfirmed(30, 41, 10), true,
    'from bar 41 the pivot at 30 is a fact about the past');
});

test('SWPT counts the pivots it REFUSED, so the lookahead cannot creep back in silently', () => {
  const swingPoint = require('../strategies/ai/swingPullbackInTrend');
  // 60 sessions of rising closes with a clear dip at 40 → one pivot low, unconfirmed at 45.
  const sessions = [];
  for (let i = 0; i < 60; i++) {
    const date = new Date(Date.UTC(2025, 0, 1) + i * 86400000).toISOString().slice(0, 10);
    const base = 100 + i * 0.1;
    const dip = i === 40 ? -3 : 0;
    sessions.push({ date, open: base, high: base + 0.4 + (i === 40 ? 3 : 0), low: base - 0.4 + dip, close: base, volume: 1000 });
  }
  const at45 = swingPoint.confirmedSwings(sessions.slice(0, 45), 44, 10, 20);
  const at55 = swingPoint.confirmedSwings(sessions.slice(0, 55), 54, 10, 20);
  assert.equal(at45.lows.length, 0,
    'the dip at 40 is not a known pivot at bar 44 — its confirmation window is still open');
  assert.ok(at55.lows.length >= 1,
    'at bar 54 the same pivot IS known, so it may set the stop');
});

test('NO LOOK-AHEAD for SWPT: the answer for a day ignores the sessions after it', () => {
  const swingPoint = require('../strategies/ai/swingPullbackInTrend');
  const sessions = [];
  for (let i = 0; i < 240; i++) {
    const date = new Date(Date.UTC(2025, 0, 1) + i * 86400000).toISOString().slice(0, 10);
    const base = 100 + i * 0.05;
    sessions.push({ date, open: base, high: base + 0.6, low: base - 0.6, close: base, volume: 1000 });
  }
  // A dip 15 sessions before the end puts a confirmed pivot inside the window.
  sessions[sessions.length - 16].low -= 2;
  const bars = sessions.map((s) => [s.date + ' 09:20', s.open, s.high, s.low, s.close, s.volume]);
  const at = bars.length - 1;

  const full = swingPoint.createEngine({});
  const cut = swingPoint.createEngine({});
  let a = null, b = null;
  for (let i = 0; i <= at; i++) a = full.onBar(bars, i) || a;
  for (let i = 0; i <= at; i++) b = cut.onBar(bars.slice(0, at + 1), i) || b;
  const shape = (s) => (s ? JSON.stringify({ side: s.side, stop: s.stop, ok: s.ok, gate: s.gate, setup: s.setup }) : null);
  assert.equal(shape(a), shape(b), 'the future must not change a past decision');
});

test('NO LOOK-AHEAD: the answer for a day is identical with or without the future', () => {
  // Build a series that makes CODEX interested, then ask about the same day twice:
  // once with the full array, once truncated right after it.
  const all = [];
  for (let i = 0; i < 230; i++) {
    const date = new Date(Date.UTC(2025, 0, 1) + i * 86400000).toISOString().slice(0, 10);
    all.push({ date, open: 100, high: 100.6, low: 99.4, close: 100, volume: 1000 });
  }
  const k = all.length - 6;
  all[k].open = 100.2; all[k].high = 100.7; all[k].low = 99.9;
  all[k].close = 100.62; all[k].volume = 4000;

  const bars = all.map((s) => [s.date + ' 09:20', s.open, s.high, s.low, s.close, s.volume]);
  const at = k + 1;                       // the session after the decision day
  const full = codex.createEngine({});
  const cut = codex.createEngine({});
  let a = null, b = null;
  for (let i = 0; i <= at; i++) a = full.onBar(bars, i) || a;
  for (let i = 0; i <= at; i++) b = cut.onBar(bars.slice(0, at + 1), i) || b;

  const shape = (s) => (s ? JSON.stringify({ side: s.side, setup: s.setup, stop: s.stop, ok: s.ok, gate: s.gate }) : null);
  assert.equal(shape(a), shape(b),
    'the same decision day must give the same answer whether or not later bars are in the array');
});
