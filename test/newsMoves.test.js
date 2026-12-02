/**
 * test/newsMoves.test.js — pin the arithmetic behind "this headline named TCS —
 * how much did TCS move?".
 *
 * WHY EACH ASSERTION EXISTS. The feed prints a percentage next to a company name,
 * so a wrong number here is a wrong number in the reader's face. Four ways it can
 * be wrong, each pinned below:
 *   1. the move is not close-to-close from the PREVIOUS close (a week of drift
 *      would be read as "the news did that");
 *   2. the market leg is skipped, so a 3% rise on a 2.8% market day reads as a
 *      news win — the event study beside it subtracts the market, so this must
 *      too or the two panels disagree;
 *   3. a headline dated on a non-trading day is measured on that date instead of
 *      the first session at or after it;
 *   4. a pair with no bar is filled with a zero instead of being left out.
 *
 * The pure functions are imported directly: no disk, no network, so a failure is
 * about the arithmetic and never about the data on this machine.
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');

const moves = require('../common/news/newsMoves');

// A tiny bar set: 2026-10-01..10-09 weekdays for two symbols.
const DATES = ['2026-10-01', '2026-10-02', '2026-10-05', '2026-10-06', '2026-10-07', '2026-10-08', '2026-10-09'];

function bar(symbol, closes) {
  return {
    symbol,
    dates: DATES.slice(0, closes.length),
    o: closes.map((c) => c),
    h: closes.map((c) => c),
    l: closes.map((c) => c),
    c: closes.slice(),
    v: closes.map(() => 1000),
  };
}

// RISER doubles on 10-07; FLAT never moves. The market for 10-07 is the mean of
// the two returns: (+100% + 0%) / 2 = +50%.
const BARS = new Map([
  ['RISER', bar('RISER', [100, 100, 100, 100, 200, 200, 200])],
  ['FLAT', bar('FLAT', [100, 100, 100, 100, 100, 100, 100])],
]);

test('the move is close-to-close from the close BEFORE the news day', () => {
  const items = [{ id: 'a', date: '2026-10-07', symbols: ['RISER'] }];
  const market = moves.marketSeries(BARS);
  const { byPair } = moves.measurePairs(items, BARS, market);
  const row = byPair['a|RISER'];
  assert.ok(row, 'the pair must be measured');
  assert.equal(row.s, '2026-10-07');
  assert.equal(row.p, 100, 'doubling from the pre-news close is +100%');
  assert.equal(row.a, 50, 'minus the +50% market the same session');
  // one session later: still 200/100 = +100%, market flat after the event day
  assert.equal(row.p1, 100);
  assert.equal(row.a1, 50);
});

test('a headline dated on a non-trading day is measured on the next session', () => {
  // 2026-10-03 is a Saturday, 10-04 a Sunday; the next bar is 10-05.
  const items = [{ id: 'w', date: '2026-10-03', symbols: ['RISER'] }];
  const market = moves.marketSeries(BARS);
  const { byPair } = moves.measurePairs(items, BARS, market);
  assert.equal(byPair['w|RISER'].s, '2026-10-05');
  assert.equal(byPair['w|RISER'].p, 0, 'nothing happened by 10-05 — the news had not moved it yet');
});

test('the market leg is subtracted, never skipped', () => {
  const items = [{ id: 'm', date: '2026-10-07', symbols: ['FLAT'] }];
  const market = moves.marketSeries(BARS);
  const { byPair } = moves.measurePairs(items, BARS, market);
  assert.equal(byPair['m|FLAT'].p, 0, 'FLAT did not move');
  assert.equal(byPair['m|FLAT'].a, -50, 'a flat stock on a +50% market day is -50% abnormal');
});

test('a pair with no bar for the session is absent, not zero', () => {
  const items = [
    { id: 'n', date: '2026-10-07', symbols: ['UNKNOWN'] },
    { id: 'far', date: '2026-09-01', symbols: ['RISER'] },   // far older than the first bar
    { id: 'first', date: '2026-10-01', symbols: ['RISER'] }, // first bar: no previous close
  ];
  const market = moves.marketSeries(BARS);
  const { byPair, counts } = moves.measurePairs(items, BARS, market);
  assert.equal(byPair['n|UNKNOWN'], undefined, 'no price file must mean no row');
  assert.equal(byPair['far|RISER'], undefined, 'a headline older than the bars has no event session');
  assert.equal(byPair['first|RISER'], undefined, 'the first bar has no previous close to measure from');
  assert.equal(counts.measured, 0);
  assert.equal(counts.noBar, 1);
  assert.equal(counts.noPrev, 1);
  assert.ok(counts.noSession >= 1);
});

test('attach leaves unmatched companies off the row instead of printing 0.00%', () => {
  const items = [{ id: 'x', date: '2026-10-07', symbols: ['RISER', 'UNKNOWN'] }];
  const market = moves.marketSeries(BARS);
  const { byPair } = moves.measurePairs(items, BARS, market);
  const page = moves.attach([{ id: 'x', symbols: ['RISER', 'UNKNOWN'] }], { byPair });
  assert.deepEqual(page[0].moves.map((m) => m.symbol), ['RISER']);
  assert.equal(page[0].moves[0].pct, 100);
});

test('a session covered by many headlines counts ONCE in the company table', () => {
  // Ten outlets writing up the same print are ten headlines and ONE move. The
  // per-headline rows stay per headline; the company statistics must not let
  // repeated coverage of a good day outweigh five ordinary ones.
  const items = [
    { id: 'rep1', date: '2026-10-07', symbols: ['RISER'] },
    { id: 'rep2', date: '2026-10-07', symbols: ['RISER'] },
    { id: 'rep3', date: '2026-10-06', symbols: ['RISER'] },
  ];
  const market = moves.marketSeries(BARS);
  const { byPair } = moves.measurePairs(items, BARS, market);
  const row = moves.byCompany(byPair, items).find((r) => r.symbol === 'RISER');
  assert.equal(row.mentions, 3, 'all three headlines are measured per headline');
  assert.equal(row.n, 2, 'but 10-07 and 10-06 are the two sessions that count');
  assert.equal(row.mean, 50, 'the doubled 10-07 does not dominate: +100% and 0% average to +50%, not +66.7%');
});

test('every company keeps its own count, up-rate and market-adjusted mean', () => {
  const items = [
    { id: 'r1', date: '2026-10-07', symbols: ['RISER'] },
    { id: 'f1', date: '2026-10-07', symbols: ['FLAT'] },
  ];
  const market = moves.marketSeries(BARS);
  const { byPair } = moves.measurePairs(items, BARS, market);
  const rows = moves.byCompany(byPair, items);
  const bySym = Object.fromEntries(rows.map((r) => [r.symbol, r]));
  assert.equal(bySym.RISER.n, 1);
  assert.equal(bySym.RISER.up, 1, 'RISER rose');
  assert.equal(bySym.RISER.mean, 100);
  assert.equal(bySym.RISER.adj, 50);
  assert.equal(bySym.FLAT.up, 0, 'FLAT did not rise');
  assert.equal(bySym.FLAT.adj, -50);
  // sorted by n, so a single row each keeps alphabetical order for readability
  assert.equal(rows.length, 2);
});
