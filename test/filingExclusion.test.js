'use strict';

/**
 * THE GAP-DOWN EXCLUSION — the one news rule that survived, pinned.
 *
 * PLAN OF RECORD: docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md
 *
 * The rule was measured (delta -1.29 %, t=-7.6) and then the BACKTEST of it
 * (docs/measurements/scratch/gapdown_exclusion_backtest.js) exposed a defect in its first
 * implementation: `filedSessionBefore` walked back up to 7 calendar days and
 * returned the first filing it found anywhere in that window. On 200 symbols
 * that excluded 34,884 sessions where the study excludes 11,358 — roughly 3x
 * too many, and it even excluded the session the filing was made AFTER.
 *
 * So the tests below pin the two properties that make the rule match its own
 * measurement, because both failed silently:
 *
 *   1. only the IMMEDIATELY PRECEDING trading session counts — not a week of them;
 *   2. a filing made after 15:30 on day D cannot exclude day D.
 *
 * The band thresholds are pinned too, so a change to DEEP_GAP_PCT has to come
 * with a change to the measurement that justified it.
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const ex = require('../common/news/filingExclusion');

const days = (pairs) => {
  const m = new Map();
  for (const [sym, list] of pairs) m.set(sym, new Set(list));
  return m;
};

// ---------------------------------------------------------------- the bands

test('decide: never excludes a SELL — the filing still earns +0.77 %', () => {
  const r = ex.decide({ hasPostcloseFiling: true, gapPct: -8, side: 'SELL' });
  assert.equal(r.excluded, false);
  assert.equal(r.code, null);
});

test('decide: never excludes without a postclose filing', () => {
  const r = ex.decide({ hasPostcloseFiling: false, gapPct: -8, side: 'BUY' });
  assert.equal(r.excluded, false);
});

test('decide: the deep band is -3 % and carries its own evidence', () => {
  const deep = ex.decide({ hasPostcloseFiling: true, gapPct: -3.0, side: 'BUY' });
  assert.equal(deep.excluded, true);
  assert.equal(deep.code, 'NEWS_GAPDOWN_DEEP');
  assert.match(deep.basis, /t=-7\.6/);          // the refusal states why

  const justInside = ex.decide({ hasPostcloseFiling: true, gapPct: -2.99, side: 'BUY' });
  assert.equal(justInside.code, 'NEWS_GAPDOWN_MODERATE');
});

test('decide: the moderate band is on by default and off under strict:false', () => {
  const on = ex.decide({ hasPostcloseFiling: true, gapPct: -1.5, side: 'BUY' });
  assert.equal(on.code, 'NEWS_GAPDOWN_MODERATE');

  const off = ex.decide({ hasPostcloseFiling: true, gapPct: -1.5, side: 'BUY' }, { strict: false });
  assert.equal(off.excluded, false);

  // -0.5 % is inside neither band: a small gap is not this rule's business.
  assert.equal(ex.decide({ hasPostcloseFiling: true, gapPct: -0.5, side: 'BUY' }).excluded, false);
});

test('decide: an unknown gap is never excluded', () => {
  for (const gapPct of [null, undefined, NaN, Infinity]) {
    const r = ex.decide({ hasPostcloseFiling: true, gapPct, side: 'BUY' });
    assert.equal(r.excluded, false, 'gap ' + gapPct);
  }
});

// ------------------------------------------------- the previous trading day

test('previousSessionDay: skips the weekend', () => {
  // Mon 2026-03-09 -> Fri 2026-03-06
  assert.equal(ex.previousSessionDay('2026-03-09'), '2026-03-06');
});

test('previousSessionDay: skips an exchange holiday', () => {
  // Tue 2026-01-27 -> Fri 2026-01-23, because Mon 2026-01-26 is a holiday
  assert.equal(ex.previousSessionDay('2026-01-27'), '2026-01-23');
});

test('previousSessionDay: a plain weekday is just the day before', () => {
  assert.equal(ex.previousSessionDay('2026-03-10'), '2026-03-09');
});

// ------------------------------------------- the rule the engine actually runs

test('filedSessionBefore: the session right after a filing IS excluded', () => {
  const map = days([['ACME', ['2026-03-06']]]);          // filed Friday
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-09'), '2026-03-06');
});

test('filedSessionBefore: the SAME day a filing was made after 15:30 is NOT excluded', () => {
  // The filing happened after that session closed, so it cannot touch it.
  const map = days([['ACME', ['2026-03-10']]]);
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-10'), null);
});

test('filedSessionBefore: a filing does NOT reach a month of later sessions', () => {
  // THE REGRESSION. The first implementation walked back 7 calendar days and
  // excluded every session in that window. Only the one immediately after counts.
  const map = days([['ACME', ['2026-03-06']]]);
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-09'), '2026-03-06');   // next session: yes
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-10'), null);          // one later: no
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-11'), null);
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-20'), null);
});

test('filedSessionBefore: a lowercase symbol from the quote feed still matches', () => {
  // The store is built by ingest(), which uppercases every key; the SYMBOL
  // ARGUMENT comes from the scan and is not guaranteed to be. The lookup
  // normalises the argument, not the store.
  const map = days([['ACME', ['2026-03-06']]]);
  assert.equal(ex.filedSessionBefore(map, 'acme', '2026-03-09'), '2026-03-06');
  assert.equal(ex.filedSessionBefore(map, 'Acme', '2026-03-09'), '2026-03-06');
});

test('ingest: builds uppercase keys and ignores during-session filings', () => {
  // store ts is in MILLISECONDS (the poller writes Date.now()-style stamps)
  const built = new Map();
  ex.ingest([
    // 2026-03-06 16:00 IST = 10:30 UTC -> after 15:30 IST, counts
    JSON.stringify({ symbol: 'acme', ts: Date.UTC(2026, 2, 6, 10, 30) }),
    // 2026-03-05 11:00 IST = 05:30 UTC -> during the session, must not count
    JSON.stringify({ symbol: 'acme', ts: Date.UTC(2026, 2, 5, 5, 30) }),
  ].join('\n'), built);
  assert.deepEqual([...built.get('ACME')], ['2026-03-06']);
});

test('filedSessionBefore: an explicit prevSessionDay overrides the calendar walk', () => {
  const map = days([['ACME', ['2026-03-05']]]);
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-09', { prevSessionDay: '2026-03-05' }), '2026-03-05');
  assert.equal(ex.filedSessionBefore(map, 'ACME', '2026-03-09', { prevSessionDay: '2026-03-06' }), null);
});

// ------------------------------------------------------ the engine's wrapper

test('shouldExclude: end to end, and never throws on a broken store', () => {
  const map = days([['ACME', ['2026-03-06']]]);

  const hit = ex.shouldExclude('ACME', '2026-03-09', -4.2, 'BUY', map);
  assert.equal(hit.excluded, true);
  assert.equal(hit.code, 'NEWS_GAPDOWN_DEEP');
  assert.equal(hit.filingDay, '2026-03-06');

  const smallGap = ex.shouldExclude('ACME', '2026-03-09', -0.4, 'BUY', map);
  assert.equal(smallGap.excluded, false);

  const notFiled = ex.shouldExclude('OTHER', '2026-03-09', -4.2, 'BUY', map);
  assert.equal(notFiled.excluded, false);

  // A throw inside the store lookup must not stop trading.
  const broken = { get() { throw new Error('store gone'); } };
  const safe = ex.shouldExclude('ACME', '2026-03-09', -4.2, 'BUY', broken);
  assert.equal(safe.excluded, false);
  assert.match(safe.error, /store gone/);
});
