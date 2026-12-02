'use strict';

/**
 * GLOBAL → INDIA BRIDGE — the headline mapping (US AI down → Indian IT down),
 * pinned where it reaches the page and the phone:
 *
 *   * computeGlobal may name an Indian basket ONLY when the measured bridge
 *     clears the declared gate (n ≥ 40 event days, |t| ≥ 1.8, ≥ 60% of days
 *     right in the headline's direction) — a pair that failed must never leak
 *     through as a lean;
 *   * only world headlines qualify: global category (ai/oil/fed/war/results),
 *     no Indian symbol named in the title, UP/DOWN direction, deduped per
 *     (category, direction), and themes whose basket MEASURED sort before
 *     backdrop-only ones;
 *   * nMembers === members.length on every shipped basket, so the one-stock
 *     measurement (oil-upstream = MRPL alone) is labelled as exactly that;
 *   * the flagship relationship the docs claim — ai_DOWN → it-services — is
 *     present with its base rate, and computeSignals carries `global` for
 *     /api/news/signals and the Telegram digest;
 *   * the digest prints "(measured on 1 stock only)" for a single-stock
 *     basket and stays silent for a real one.
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const newsSignals = require('../common/news/newsSignals');
const { formatLeanDigest } = require('../common/scheduler/cronJobs');

const GATE = newsSignals.BRIDGE_GATE;

/** Recent world headlines; junk rows exercise every filter. */
function worldItems() {
  return [
    // backdrop-first on purpose: the sort must move measured themes to the front
    { date: '2026-10-20', category: 'oil', direction: 'UP', title: 'Oil prices surge', url: '' },
    { date: '2026-10-20', category: 'fed', direction: 'DOWN', title: 'Fed signals hold', url: '' },
    { date: '2026-10-20', category: 'ai', direction: 'DOWN', title: 'Wall St opens lower as AI stocks decline', url: '' },
    { date: '2026-10-19', category: 'results', direction: 'DOWN', title: 'US earnings misses pile up', url: '' },
    { date: '2026-10-19', category: 'war', direction: 'DOWN', title: 'War flares, oil supply fears', url: '' },
    // filters:
    { date: '2026-10-20', category: 'ai', direction: 'DOWN', title: 'duplicate ai_DOWN', url: '' },        // dedup
    { date: '2026-10-20', category: 'ai', direction: 'DOWN', symbols: ['TCS'], title: 'TCS', url: '' },    // symbol-named
    { date: '2026-10-20', category: 'ai', direction: 'NEUTRAL', title: 'no direction', url: '' },          // not UP/DOWN
    { date: '2026-10-20', category: 'earnings', direction: 'DOWN', title: 'not a global cat', url: '' },   // not global
    { date: '2026-10-01', category: 'ai', direction: 'DOWN', title: 'too old', url: '' },                  // outside window
  ];
}

const CLOCK = new Date('2026-10-20T12:00:00Z');
const SINCE = '2026-10-17';

test('every basket computeGlobal ships clears the full gate', () => {
  const g = newsSignals.computeGlobal(worldItems(), SINCE, CLOCK);
  assert.equal(g.available, true, 'the repo carries data/news/global_bridge.json');
  assert.deepEqual(g.gate, GATE);
  let shipped = 0;
  for (const t of g.themes) {
    for (const b of t.baskets) {
      shipped++;
      assert.ok(b.n >= GATE.minDays, t.key + '/' + b.id + ' n=' + b.n + ' < ' + GATE.minDays);
      assert.ok(Math.abs(b.t) >= GATE.minT, t.key + '/' + b.id + ' |t|=' + b.t + ' < ' + GATE.minT);
      assert.ok(b.rightRate >= GATE.minRight, t.key + '/' + b.id + ' right=' + b.rightRate + ' < ' + GATE.minRight);
      assert.equal(b.nMembers, b.members.length, 'nMembers must be the measured member list itself');
      assert.ok(b.members.length >= 1, 'a basket with no members says nothing');
    }
  }
  assert.ok(shipped >= 1, 'the flagship ai_DOWN pair must ship');
});

test('only world headlines qualify, deduped, measured themes first', () => {
  const g = newsSignals.computeGlobal(worldItems(), SINCE, CLOCK);
  assert.deepEqual(
    g.themes.map((t) => t.key),
    ['ai_DOWN', 'results_DOWN', 'war_DOWN', 'oil_UP', 'fed_DOWN'],
    'measured themes first (stable), backdrop-only after; duplicates and junk dropped',
  );
  assert.ok(g.themes.length <= 8, 'at most 8 themes reach the board');
  assert.ok(g.themes.slice(0, 3).every((t) => t.baskets.length > 0), 'measured rows are the first rows');
  assert.ok(g.themes.slice(3).every((t) => t.baskets.length === 0), 'backdrop rows carry no lean');
  for (const t of g.themes) {
    assert.ok(['ai', 'oil', 'fed', 'war', 'results'].includes(t.category));
    assert.ok(t.direction === 'UP' || t.direction === 'DOWN');
  }
});

test('the flagship ai_DOWN → Indian IT basket is present with its base rate', () => {
  const g = newsSignals.computeGlobal(worldItems(), SINCE, CLOCK);
  const ai = g.themes.find((t) => t.key === 'ai_DOWN');
  assert.ok(ai, 'ai_DOWN theme missing — the documented finding is gone; re-measure and update the docs');
  const it = ai.baskets.find((b) => b.id === 'it-services');
  assert.ok(it, 'ai_DOWN must map to it-services');
  assert.ok(it.members.includes('TCS') && it.members.includes('INFY'), 'core IT names must be members');
  assert.ok(it.n >= 40 && it.rightRate >= 0.6, 'the 68%-of-56-days finding must clear the gate');
  // the single-stock honesty label travels with the data the display reads
  const war = g.themes.find((t) => t.key === 'war_DOWN');
  if (war) {
    for (const b of war.baskets) assert.equal(b.nMembers, b.members.length);
  }
});

test('computeSignals carries `global` for /api/news/signals and the digest', () => {
  const sig = newsSignals.computeSignals(worldItems(), null, 3, CLOCK);
  assert.equal(sig.global.available, true);
  assert.deepEqual(sig.global.gate, GATE);
  assert.ok(sig.global.themes.some((t) => t.baskets.length > 0));
});

test('passingBridgeKeys: the feed filter and the mapping share one gate', () => {
  const keys = newsSignals.passingBridgeKeys(worldItems(), CLOCK);
  assert.deepEqual([...keys].sort(), ['ai_DOWN', 'results_DOWN', 'war_DOWN']);
  const kept = worldItems().filter((it) => keys.has(it.category + '_' + it.direction));
  assert.ok(kept.length >= 3, 'each passing theme has a headline to show');
  assert.ok(kept.every((it) =>
    ['ai_DOWN', 'results_DOWN', 'war_DOWN'].includes(it.category + '_' + it.direction)),
  'nothing ungated may survive the 🌍 filter');
});

test('the digest labels a single-stock basket, and not a real one', () => {
  const basket = (members) => ({
    members, nMembers: members.length, expectedMove: 'DOWN',
    rightRate: 0.65, n: 40, meanAr: -0.012, t: -2.7,
  });
  const sigFor = (members) => ({
    stocks: [],
    global: {
      available: true, gate: GATE,
      themes: [{ category: 'war', direction: 'DOWN', date: '2026-10-20', title: 'x', baskets: [basket(members)] }],
    },
  });
  const alone = formatLeanDigest(sigFor(['MRPL']), null);
  assert.ok(alone.includes('measured on 1 stock only'), 'a one-stock measurement must be labelled');
  const real = formatLeanDigest(sigFor(['TCS', 'INFY', 'HCLTECH', 'WIPRO', 'PERSISTENT', 'COFORGE', 'MPHASIS', 'KPITTECH']), null);
  assert.ok(!real.includes('measured on'), 'a full basket must not carry the caveat');
});
