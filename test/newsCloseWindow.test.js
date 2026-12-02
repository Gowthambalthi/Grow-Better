'use strict';

/**
 * THE AFTER-CLOSE NEWS WINDOW — "if the news already came and moved, remove it;
 * only news since the last 15:30 IST close is displayed."
 *
 *   * lastMarketClose() finds that boundary: the most recent weekday 15:30 IST
 *     at or before now, skipping weekends (Monday 08:00 → last Friday 15:30);
 *   * computeSignals drops every headline published before it (ts-exact; a
 *     day-only item falls back to the close date) and reports `sinceClose`
 *     so the page and digest can state the window they showed;
 *   * the Telegram digest prints the cutoff line beside its header.
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const { lastMarketClose } = require('../common/market/sessionTiming');
const newsSignals = require('../common/news/newsSignals');
const { formatLeanDigest } = require('../common/scheduler/cronJobs');

test('lastMarketClose walks back past weekends to 15:30 IST', () => {
  // [instant (UTC), expected close date]. 15:30 IST == 10:00 UTC.
  const cases = [
    ['2026-10-20T06:30:00Z', '2026-10-19'], // Tue 12:00 IST → Monday
    // 2026-10-20 is Dussehra — an NSE holiday, so it has NO close of its own
    // (holidayCutoff.test.js owns the holiday walk; these two pin the fall-through).
    ['2026-10-20T10:30:00Z', '2026-10-19'], // holiday Tue 16:00 → Monday's close
    ['2026-10-13T10:30:00Z', '2026-10-13'], // ordinary Tue 16:00 IST → today's close
    ['2026-10-13T10:00:00Z', '2026-10-13'], // exactly 15:30 → today
    ['2026-10-20T09:59:00Z', '2026-10-19'], // 15:29 → the previous session (Monday)
    ['2026-10-20T03:30:00Z', '2026-10-19'], // Tue 09:00 IST → Monday
    ['2026-10-19T02:30:00Z', '2026-10-16'], // Mon 08:00 IST → Friday
    ['2026-10-24T10:30:00Z', '2026-10-23'], // Sat 16:00 → Friday
    ['2026-10-24T06:30:00Z', '2026-10-23'], // Sat 12:00 → Friday (via Sunday)
    ['2026-10-25T10:30:00Z', '2026-10-23'], // Sun 16:00 → Friday
  ];
  for (const [iso, want] of cases) {
    const c = lastMarketClose(new Date(iso));
    assert.equal(c.date, want, iso);
    assert.equal(c.label, want + ' 15:30 IST', iso);
    assert.equal(new Date(c.instant).toISOString(), want + 'T10:00:00.000Z', 'instant is 15:30 IST = 10:00 UTC: ' + iso);
  }
});

/** Reliable classes so stocks rows can exist at all (DOWN hit = 1 - posRate). */
function fakeReaction() {
  const cls = (n, posRate, mean) => ({ n, posRate, mean, t: null, median: 0 });
  return {
    byCategory: {
      ai: { byDirection: { DOWN: { horizons: { 0: cls(600, 0.33, -0.011) } } } },
      results: { byDirection: { DOWN: { horizons: { 0: cls(400, 0.35, -0.01) } } } },
    },
  };
}

const CLOCK = new Date('2026-10-20T06:30:00Z'); // Tue 12:00 IST → close Mon 2026-10-19 15:30 IST

test('computeSignals drops pre-close news and keeps what can still move', () => {
  const items = [
    { date: '2026-10-19', ts: Date.UTC(2026, 9, 19, 4, 30), category: 'ai', direction: 'DOWN', symbols: ['TCS'], title: 'Mon 10:00 IST — already moved' },
    { date: '2026-10-19', ts: Date.UTC(2026, 9, 19, 11, 0), category: 'ai', direction: 'DOWN', symbols: ['INFY'], title: 'Mon 16:30 IST — after close' },
    { date: '2026-10-20', ts: Date.UTC(2026, 9, 20, 4, 0), category: 'results', direction: 'DOWN', symbols: ['WIPRO'], title: 'Tue 09:30 IST — live tape' },
  ];
  const sig = newsSignals.computeSignals(items, fakeReaction(), 3, CLOCK);
  const syms = sig.stocks.map((s) => s.symbol);
  assert.ok(!syms.includes('TCS'), 'news from before the close must be removed');
  assert.ok(syms.includes('INFY'), 'post-close news must stay');
  assert.ok(syms.includes('WIPRO'), 'today\'s live news must stay');
  assert.equal(sig.sinceClose.date, '2026-10-19');
  assert.equal(sig.sinceClose.label, '2026-10-19 15:30 IST');
});

test('day-only items fall back to the close date; older days are dropped', () => {
  const items = [
    { date: '2026-10-19', category: 'ai', direction: 'DOWN', symbols: ['TCS'], title: 'close date kept' },
    { date: '2026-10-18', category: 'ai', direction: 'DOWN', symbols: ['INFY'], title: 'weekend-before dropped' },
  ];
  const sig = newsSignals.computeSignals(items, fakeReaction(), 14, CLOCK);
  const syms = sig.stocks.map((s) => s.symbol);
  assert.deepEqual(syms, ['TCS'], 'only the close-date day survives the fallback');
});

test('the digest states the window it showed', () => {
  const txt = formatLeanDigest({
    stocks: [],
    sinceClose: { date: '2026-10-19', label: '2026-10-19 15:30 IST' },
  }, null);
  assert.ok(txt.includes('only news since last close'), 'digest must name the cutoff');
  assert.ok(txt.includes('2026-10-19 15:30 IST'), 'digest must show the exact close');
});
