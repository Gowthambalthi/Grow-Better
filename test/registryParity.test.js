'use strict';

/**
 * THE REGISTRY MUST DESCRIBE THE ENGINE, NOT ITSELF.
 *
 * Three separate drifts happened in this file's neighbourhood, and each one
 * looked correct on the page while the code did something else:
 *
 *   1. GB01's label said "14:00 IST entry cutoff" while `fvg.DEFAULTS`
 *      refuses at 14:45. A person reading the board would size the session
 *      around a cutoff the engine does not have.
 *   2. GB03a's label said "09:25–11:00 … with trend alignment": a lower bound
 *      the engine has never had, and a filter that cannot exist (its longs sit
 *      on the far side of every EMA by construction).
 *   3. The registry pinned `maxSignalTime: 1100` while the engine's DEFAULTS and
 *      its docs said 12:30 — and the pin was justified by a "57.9% win rate,
 *      netPF 2.19" that came from the impossible filter in (2).
 *
 * These assertions compare the LABEL and the CONFIG against the module that
 * actually runs, so a future edit that changes one and not the other fails here
 * instead of on the page.
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const { ENGINES } = require('../strategy-core/engines');

const ROOT = path.join(__dirname, '..');
const registrySrc = fs.readFileSync(path.join(ROOT, 'strategy-core/engines.js'), 'utf8');

const byKey = (k) => ENGINES.find((e) => e.key === k);
/** Effective config for an engine: its own DEFAULTS, overridden by the registry pin. */
const effective = (e) => Object.assign({}, e.mod.DEFAULTS, e.config || {});

const hhmm = (minutesOfDay) => String(Math.floor(minutesOfDay / 60)).padStart(2, '0') + ':' +
  String(minutesOfDay % 60).padStart(2, '0');
const hhmmClock = (n) => String(Math.floor(n / 100)).padStart(2, '0') + ':' + String(n % 100).padStart(2, '0');

test('every registry config key names a real engine setting', () => {
  // A pin the engine does not read is dead code wearing a measurement's clothes:
  // it looks like a decision and changes nothing.
  for (const e of ENGINES) {
    for (const key of Object.keys(e.config || {})) {
      assert.ok(key in e.mod.DEFAULTS,
        `${e.key} pins "${key}", which is not in ${e.file}'s DEFAULTS — the pin is inert`);
    }
  }
});

// THE TWO PARITY TESTS ABOVE THE LINE WERE RE-POINTED, NOT DROPPED (2026-10-31).
// They used to compare GB01's and GB03a's labels against the FVG and order-flow engines.
// Those engines are retired from the product, so the assertions would have been pinning
// descriptions of code the registry no longer offers. The PRINCIPLE is unchanged: the label
// and the config must print the numbers the module actually enforces. So both are now aimed
// at the two engines the product does offer, and each one names a different kind of constant
// (a lookback and a threshold for CODEX; two thresholds for SWING) so neither is a copy.

test('CODEX states the base, the range and the chase limit its module enforces', () => {
  const cx = byKey('CODEX');
  assert.ok(cx, 'CODEX must be in the product registry');
  const cfg = effective(cx);
  const fam = cx.setups.find((s) => s.setup === 'TB01');
  assert.equal(cfg.basePeriod, cx.mod.DEFAULTS.basePeriod,
    'the registry pin must equal the module DEFAULTS — live reads the pin, the docs read DEFAULTS');
  assert.ok(fam.needs.includes(String(cfg.basePeriod) + '-session'),
    `TB01's description must name the real base (${cfg.basePeriod} sessions); it says: ${fam.needs}`);
  // CHANGED 2026-11-01 (v2). The base RANGE is no longer a gate — measured, requiring a ≤20%
  // base removed four fifths of the breakout's edge — so the label must not advertise a ceiling
  // the module does not enforce. What it must advertise is what v2 DOES enforce.
  assert.equal(cfg.requireTightBase, false,
    'v2 must not gate the base range; the assertions below depend on it');
  // A NEGATIVE CHECK ON THE NUMBER WOULD BE AMBIGUOUS: the upper-wick ceiling is also 20%, and
  // that one IS still enforced. So the assertion is on the sentence a reader actually relies on.
  assert.ok(/not gated/i.test(fam.needs),
    `the label must say the base range is not gated, so nobody expects a tight-base rule: ${fam.needs}`);
  assert.ok(fam.needs.includes('≥' + cfg.minRS + '%'),
    `TB01 must print the real relative-strength floor (≥${cfg.minRS}%); it says: ${fam.needs}`);
  assert.ok(fam.needs.includes(cfg.maxChaseATR + ' ATR'),
    `TB01 must print the real chase limit (${cfg.maxChaseATR} ATR); it says: ${fam.needs}`);
  // v3 (2026-11-01): the payoff and the entry are what changed, so those are what the label
  // must state. A reader has to be able to tell, from the catalogue alone, that this is not
  // a market-order strategy and not a percentage-target one.
  assert.ok(/limit/i.test(fam.needs),
    `TB01's entry is a LIMIT at the broken level now, so the label must say so; it says: ${fam.needs}`);
  // CHANGED 2026-11-02. These two asserted /2R/ and /2×ATR/ — that the catalogue advertise a
  // 2R target and a 2×ATR stop — and interpolated `cfg.targetR` / `cfg.atrStopMult`, config
  // keys the module does not have. The module's targets are target1Pct/target2Pct and its stop
  // is the swing low over swingLowDays sessions. So the test was demanding a description of
  // code that does not exist: the exact drift this file exists to catch, aimed at the test.
  // The PRINCIPLE is untouched and is now stronger — the label must print the numbers the
  // module enforces, read from the config instead of typed into the assertion.
  assert.ok(fam.needs.includes(cfg.target1Pct + '%') && fam.needs.includes(cfg.target2Pct + '%'),
    `TB01 must print its real targets (${cfg.target1Pct}%/${cfg.target2Pct}%); it says: ${fam.needs}`);
  assert.ok(/swing/i.test(fam.needs) && fam.needs.includes(String(cfg.swingLowDays)),
    `TB01 must print its real stop (the ${cfg.swingLowDays}-session swing low); it says: ${fam.needs}`);
});

test('SWING states the thrust, the base ceiling and the weekly filter its module enforces', () => {
  const sw = byKey('SWING');
  assert.ok(sw, 'SWING must be in the product registry');
  const cfg = effective(sw);
  const fam = sw.setups.find((s) => s.setup === 'SW01');
  assert.ok(fam.needs.includes('' + cfg.priorThrustPct + '%'),
    `SW01 must print the real prior thrust (${cfg.priorThrustPct}%); it says: ${fam.needs}`);
  assert.ok(fam.needs.includes('≤' + cfg.maxBaseRangePct + '%'),
    `SW01 must print the real base ceiling (≤${cfg.maxBaseRangePct}%); it says: ${fam.needs}`);
  assert.ok(/weekly/i.test(fam.needs),
    'the weekly confirmation is part of the setup and must be stated');
  // THE CHEAT-PIVOT BRANCH MUST NOT BE ADVERTISED. It required volRatio ≤ 1.2 while strict
  // mode required ≥ 1.5, so it could never fire — yet two of the five rows in the other
  // AI's basket carried its name. A label for an unreachable branch is a lie on the page.
  assert.ok(!/cheat.?pivot/i.test(fam.label + fam.needs),
    'the registry must not describe a branch the engine does not have');
});

test('the fabricated OF03 claim is not PINNED anywhere in the registry', () => {
  // A comment may (and should) explain why a number was wrong — quoting it is how a
  // reader learns what happened. What must not exist is the pin that stated it as
  // the reason for a value, which is the exact text this test looks for.
  assert.ok(!/maxSignalTime:\s*1100\s*,/.test(registrySrc), 'the 11:00 pin is gone — it measured 6.7R worse');
  assert.ok(!/\(57\.9% win rate, netPF 2\.19\)/.test(registrySrc),
    'the fabricated justification must not be attached to a setting');
});
