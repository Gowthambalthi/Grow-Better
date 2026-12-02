'use strict';

/**
 * NEWS LEANS → TRADE RULE — the pieces the Telegram digest and the page share,
 * pinned so they cannot drift apart:
 *
 *   * a lean only comes from a (category, direction) class whose measured hit
 *     rate (DIRECTION-ADJUSTED — posRate is the share with positive abnormal
 *     return, so a DOWN class's hit rate is its complement) clears 55% on 30+
 *     events;
 *   * the digest states the backtested rule — next-open entry, skip if already
 *     gapped ≥ the class's expected move (the rule that turned the holdout book
 *     from PF 0.95 to PF 1.09), SL 1.5%, exit next close — with the holdout
 *     numbers beside it, and says so plainly when no measurement exists;
 *   * the policy travels with /api/news/signals, so the page and the phone quote
 *     the same rule.
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const newsSignals = require('../common/news/newsSignals');
const { formatLeanDigest } = require('../common/scheduler/cronJobs');

/** A minimal reaction fixture: one strong class, one weak one. */
function fakeReaction() {
  const cls = (n, posRate, mean) => ({ n, posRate, mean, t: null, median: 0 });
  return {
    byCategory: {
      results: { byDirection: { UP: { horizons: { 0: cls(600, 0.60, 0.01) } }, DOWN: { horizons: { 0: cls(350, 0.33, -0.011) } } } },
      war: { byDirection: { UP: { horizons: { 0: cls(50, 0.40, -0.002) } } } },  // mean sign wrong: no lean
    },
  };
}

function fakeItems() {
  // Dated on the CLOSE DAY the clock below sees: computeSignals removes
  // everything from before the last 15:30 IST close (newsCloseWindow.test.js),
  // and this clock (Tue 17:30 IST) puts that close at 2026-10-20 itself.
  return [
    { date: '2026-10-20', category: 'results', direction: 'UP', symbols: ['INFY'], title: 'Infosys profit rises 20%', url: '' },
    { date: '2026-10-20', category: 'results', direction: 'DOWN', symbols: ['DLF'], title: 'DLF profit falls 30%', url: '' },
    { date: '2026-10-20', category: 'war', direction: 'UP', symbols: ['TCS'], title: 'TCS gains amid war', url: '' }, // unreliable class
  ];
}

test('only classes with a measured, direction-adjusted edge produce leans', () => {
  const sig = newsSignals.computeSignals(fakeItems(), fakeReaction(), 14, new Date('2026-10-20T12:00:00Z'));
  const syms = sig.stocks.map((s) => s.symbol).sort();
  assert.deepEqual(syms, ['DLF', 'INFY'], 'TCS (war_UP, weak/wrong-signed class) must not lean');
  const dlf = sig.stocks.find((s) => s.symbol === 'DLF');
  assert.equal(dlf.lean, 'DOWN');
  // DOWN hit rate is 1 - posRate = 0.67 — the direction adjustment itself.
  assert.ok(Math.abs(dlf.hitRate - 0.67) < 1e-9, 'DOWN hit rate must be the complement of posRate');
});

test('the digest states the measured rule with its numbers', () => {
  const policy = {
    measuredAt: '2026-10-20T14:48:26.891Z', slPct: 1.5, horizon: 1, filter: 'gap',
    stats: { n: 395, hit: 0.377, meanNetPct: 0.000863, pf: 1.09 },
  };
  const sig = newsSignals.computeSignals(fakeItems(), fakeReaction(), 14, new Date('2026-10-20T12:00:00Z'));
  const text = formatLeanDigest(sig, policy);
  assert.match(text, /DLF/, 'the lean must be named');
  assert.match(text, /▼/, 'DOWN leans carry the down arrow');
  assert.match(text, /SL 1\.5%/, 'the stop must be stated');
  assert.match(text, /NOT already gapped/, 'the skip rule must be stated');
  assert.match(text, /n=395/, 'the holdout sample must be stated');
  assert.match(text, /PF 1\.09/, 'the holdout profit factor must be stated');
});

test('with no measurement the digest says the rule is unmeasured instead of inventing one', () => {
  const sig = newsSignals.computeSignals(fakeItems(), fakeReaction(), 14, new Date('2026-10-20T12:00:00Z'));
  const text = formatLeanDigest(sig, newsSignals.DEFAULT_POLICY);
  assert.match(text, /NOT yet measured/);
  assert.doesNotMatch(text, /SL 1\.5%/);
});

test('the shared module reads the measured policy file when it exists', () => {
  const p = newsSignals.readPolicy();
  assert.equal(typeof p.slPct, 'number');
  // The file is written by docs/measurements/scratch/news_lean_backtest.js; if it is present it
  // must carry the measured holdout stats, not just the shape.
  if (p.measuredAt) {
    assert.ok(p.stats && p.stats.n >= 30, 'a measured policy must carry its holdout sample');
  }
});

/**
 * THE ALREADY-MOVED CHECK — the rule that stops the page offering a call on a
 * stock that has ALREADY paid for the news. It was dead code: attachLiveState
 * read `q.quote.close` while liveQuoteEngine returns `{ ltp, close, ... }`, so
 * prevClose was always undefined, every lean came back 'unknown', and the panel
 * showed "—" beside a stock that had gapped +3% on its results. These pin the
 * quote shape and the ordering, not the numbers of any particular day.
 */
test('the already-moved check reads the quote shape the engine actually returns', () => {
  const sig = {
    policy: { classes: { results_UP: { muPct: 0.8 } } },
    stocks: [{ symbol: 'X', lean: 'UP', category: 'results' }],
  };
  newsSignals.attachLiveState(sig, { X: { ltp: 108, close: 100, change: 8, changePct: 8 } });
  assert.equal(sig.stocks[0].live.status, 'SKIP', 'a gap of +8% against a 0.8% expected move must skip');
  assert.ok(Math.abs(sig.stocks[0].live.gapPct - 8) < 1e-9, 'the gap is computed from the top-level close');
});

test('a stock that has not moved is OK, and priced-in rows are listed last', () => {
  const sig = {
    policy: { classes: { results_UP: { muPct: 0.8 } } },
    stocks: [
      { symbol: 'MOVE', lean: 'UP', category: 'results' },
      { symbol: 'QUIET', lean: 'UP', category: 'results' },
    ],
  };
  newsSignals.attachLiveState(sig, {
    MOVE: { ltp: 105, close: 100 },
    QUIET: { ltp: 100.2, close: 100 },
  });
  assert.equal(sig.stocks[0].symbol, 'QUIET', 'the actionable lean leads');
  assert.equal(sig.stocks[0].live.status, 'OPEN', 'a small move in the lean direction is still open');
  assert.equal(sig.stocks[1].live.status, 'SKIP');
  assert.equal(sig.liveSummary.skip, 1);
  assert.equal(sig.liveSummary.open, 1);
  assert.equal(sig.liveSummary.total, 2);
});

test('a stock moving AGAINST the lean is not a green tick', () => {
  // The complaint this pins: an UP lean on a stock three hours later down 0.6%
  // used to show as ✅ ("not moved yet"). The tape was disagreeing.
  const sig = {
    policy: { classes: { results_UP: { muPct: 0.8 } } },
    stocks: [{ symbol: 'DOWN0', lean: 'UP', category: 'results', ts: Date.now() - 3 * 3600e3 }],
  };
  newsSignals.attachLiveState(sig, { DOWN0: { ltp: 99.4, close: 100 } });
  assert.equal(sig.stocks[0].live.status, 'AGAINST');
  assert.equal(sig.liveSummary.against, 1);
  assert.equal(sig.liveSummary.open, 0);
});

test('a flat stock is NO REACTION once the news is old, TOO EARLY while it is young', () => {
  const mk = (ageMin) => ({
    policy: { classes: { results_UP: { muPct: 0.8 } } },
    stocks: [{ symbol: 'FLATX', lean: 'UP', category: 'results', ts: Date.now() - ageMin * 60000 }],
  });
  const old = mk(180);
  newsSignals.attachLiveState(old, { FLATX: { ltp: 100.02, close: 100 } });
  assert.equal(old.stocks[0].live.status, 'FLAT', '3h after the news, +0.02% is no reaction');
  const young = mk(10);
  newsSignals.attachLiveState(young, { FLATX: { ltp: 100.02, close: 100 } });
  assert.equal(young.stocks[0].live.status, 'PENDING', '10 minutes in, a flat tape has not had time');
});

test('a missing quote stays unknown — it is never counted as OK', () => {
  const sig = {
    policy: { classes: { results_UP: { muPct: 0.8 } } },
    stocks: [{ symbol: 'NOQUOTE', lean: 'UP', category: 'results' }],
  };
  newsSignals.attachLiveState(sig, {});
  assert.equal(sig.stocks[0].live.status, 'unknown');
  assert.equal(sig.liveSummary.unknown, 1);
  assert.equal(sig.liveSummary.skip, 0);
});

/**
 * CROSS-VERIFIED DECAY. The panel quoted a learning-window hit rate (≤ 2026-05-29)
 * as if it described today: on the stored headlines of the last 30 days the same
 * tags are right ~54% of the time. These pin the two numbers that make that
 * visible — recent accuracy per class, and the fact that the NEXT session after
 * a news day is a coin flip — plus the gate that silences a decayed class.
 */
test('recent accuracy scores the tag against what the stock actually did', () => {
  const moves = require('../common/news/newsMoves');
  const items = [
    { id: 'a', date: '2026-10-10', category: 'results', direction: 'UP' },
    { id: 'b', date: '2026-10-10', category: 'results', direction: 'UP' },
    { id: 'c', date: '2026-10-10', category: 'results', direction: 'DOWN' },
    { id: 'old', date: '2026-01-05', category: 'results', direction: 'UP' },
  ];
  const data = { byPair: {
    'a|X': { s: '2026-10-12', p: 1.2, a: 0.8, p1: 1.5, a1: 1.0 },
    'b|X': { s: '2026-10-12', p: -0.4, a: -0.1, p1: 0.2, a1: 0.3 },
    'c|X': { s: '2026-10-12', p: -1.1, a: -0.9, p1: -0.5, a1: -0.2 },
    'old|X': { s: '2026-01-06', p: 2.0, a: 1.0, p1: 2.2, a1: 1.1 },
  } };
  const all = moves.directionAccuracy(items, data, {});
  assert.equal(all.n, 4);
  assert.equal(all.hit, 0.75, 'three of four tags were right on the session');
  const recent = moves.directionAccuracy(items, data, { since: '2026-10-01' });
  assert.equal(recent.n, 3, 'the January pair is outside the window');
  assert.equal(recent.byClass.results_UP.n, 2);
  assert.equal(recent.byClass.results_UP.hit, 0.5);
  assert.equal(recent.byClass.results_DOWN.hit, 1);
});

test('forwardStats measures the NEXT session only, not the cumulative move', () => {
  const moves = require('../common/news/newsMoves');
  const items = [{ id: 'a', date: '2026-10-10', category: 'results', direction: 'UP' }];
  // +2% on the news day, +3% cumulative by the next close => the next session is
  // (1.03/1.02-1) = +0.98%, not +3%.
  const data = { byPair: { 'a|X': { s: '2026-10-12', p: 2.0, a: 1.0, p1: 3.0, a1: 1.5 } } };
  const f = moves.forwardStats(items, data);
  assert.equal(f.n, 1);
  assert.equal(f.hit, 1);
  assert.ok(Math.abs(f.meanPct - 0.98) < 0.01, 'the forward move is the next session, got ' + f.meanPct);
});

test('a class that has decayed is suppressed, and counted instead of shown', () => {
  // A reaction fixture whose UP class looks strong on the learning window…
  const reaction = {
    byCategory: { results: { byDirection: { UP: { horizons: { 0: { n: 600, posRate: 0.62, mean: 0.01 } } } } } },
  };
  const clock = new Date('2026-10-21T04:00:00Z');
  const mk = (id) => ({ id, date: '2026-10-20', ts: Date.parse('2026-10-20T04:00:00Z'), category: 'results', direction: 'UP', symbols: ['X'], title: 't' });
  // …and 40 recent measured pairs where the same tag is right 13 times: 33%.
  const bad = { byPair: {} };
  const badItems = [];
  for (let i = 0; i < 40; i++) {
    const id = 'h' + i;
    badItems.push(mk(id));
    bad.byPair[id + '|X'] = { s: '2026-10-20', p: i < 13 ? 1.2 : -0.5, a: i < 13 ? 0.9 : -0.4, p1: null, a1: null };
  }
  const suppressed = newsSignals.computeSignals(badItems, reaction, 3, clock, { moves: bad });
  assert.equal(suppressed.stocks.length, 0, 'a 33% recent class must not speak');
  assert.equal(suppressed.suppressed, 40);
  assert.equal(suppressed.suppressedClasses.results_UP.hit, 0.325);

  // The same 40 headlines on a tape where the tag is right nearly always: kept.
  const good = { byPair: {} };
  const goodItems = [];
  for (let i = 0; i < 40; i++) {
    const id = 'g' + i;
    goodItems.push(mk(id));
    good.byPair[id + '|X'] = { s: '2026-10-20', p: 1.2, a: 0.9, p1: null, a1: null };
  }
  const kept = newsSignals.computeSignals(goodItems, reaction, 3, clock, { moves: good });
  assert.equal(kept.stocks.length, 1);
  assert.equal(kept.suppressed, 0);
});

/**
 * THE BOARD'S OWN SCORECARD (common/news/leanVerified.js). The panel used to
 * print a learning-window class hit rate beside per-stock rows, which reads as
 * "this row is right 59% of the time". The walk-forward replay measured the
 * board's actual output at ~40% profitable / PF 0.89, so the summary that
 * reaches the page has to say that in words built from the artifact — not from
 * a sentence typed once and left to rot.
 */
test('the verified summary quotes the replay, not the learning window', () => {
  const vs = require('../common/news/leanVerified');
  const s = vs.summary();
  assert.equal(s.available, true, 'data/news/lean_walkforward.json must exist after the replay');
  assert.ok(s.overall && s.overall.n > 1000, 'the replay must carry a real sample');
  assert.match(s.verdict, /PF \d+\.\d\d/, 'the verdict must quote the profit factor');
  assert.match(s.verdict, /learning-window/, 'it must say the table\'s rates are not this');
  assert.equal(s.entryGatePct, 0.3, 'the measured chase gate is 0.3%');
  assert.equal(s.tradeable, false, 'PF 0.89 is not a tradeable board — the page must say so');
});

test('the ML star is withdrawn when the replay measured it below the base rate', () => {
  const vs = require('../common/news/leanVerified');
  const s = vs.summary();
  assert.ok(s.ml.high.n > 500, 'the ML bucket must be measured on a real subset');
  assert.ok(s.ml.high.hit < s.overall.hit, 'the replay must show the star under the base rate');
  assert.match(s.mlVerdict, /WORSE than the base rate/);
});

test('the panel payload carries the verified summary', () => {
  const reaction = { byCategory: { results: { byDirection: { UP: { horizons: { 0: { n: 600, posRate: 0.6, mean: 0.01 } } } } } } };
  const items = [{ date: '2026-10-20', category: 'results', direction: 'UP', symbols: ['INFY'], title: 'x' }];
  const sig = newsSignals.computeSignals(items, reaction, 3, new Date('2026-10-20T12:00:00Z'));
  assert.equal(sig.verified.available, true);
  assert.equal(sig.verified.entryGatePct, 0.3);
});

/**
 * THE MEASURED CHASE GATE. The old threshold was the class's expected move
 * (μ ≈ 0.8–1.1%), so an UP lean on a stock already +0.6% at the open showed as
 * OPEN. The replay measured every ≥0.3% chase bucket negative in BOTH halves,
 * so +0.4% now reads CHASE and the row says why.
 */
test('an open already 0.4% in the lean direction is a CHASE, not still open', () => {
  const sig = {
    policy: { classes: { results_UP: { muPct: 0.8 } } },
    stocks: [{ symbol: 'CHASE', lean: 'UP', category: 'results' }],
  };
  newsSignals.attachLiveState(sig, { CHASE: { ltp: 100.4, close: 100 } });
  assert.equal(sig.stocks[0].live.status, 'SKIP');
  assert.equal(sig.stocks[0].live.gatePct, 0.3);
  assert.match(sig.liveSummary.rule, /0\.3%/);
});

/**
 * NO LOOKAHEAD IN THE REPLAY. scoreLean(read as-of a past morning) must build
 * its features from the bars up to that morning, never from the session it is
 * predicting — otherwise the walk-forward is scoring a model that has seen the
 * answer.
 */
test('the ML scorer can be asked to score as of a past session', () => {
  const newsMl = require('../common/news/newsMl');
  const lean = { symbol: 'RELIANCE', lean: 'UP', category: 'results', title: 'Q2 profit rises 20%', date: '2026-10-01' };
  const live = newsMl.scoreLean(lean, {});
  assert.ok(live && live.p > 0 && live.p < 1, 'the live score exists');

  // The bar cache's own last session reproduces the live score exactly.
  const model = newsMl.loadModel();
  assert.ok(model, 'the persisted model must load');
  const lastBar = require('../common/news/newsMoves').loadBars().get('RELIANCE');
  const lastDate = lastBar.dates[lastBar.dates.length - 1];
  const same = newsMl.scoreLean(lean, { asOf: lastDate });
  assert.ok(Math.abs(same.p - live.p) < 1e-12, 'asOf = the last bar must score identically');

  // Ten sessions earlier it must NOT: those bars did not exist yet.
  const past = lastBar.dates[lastBar.dates.length - 11];
  const early = newsMl.scoreLean(lean, { asOf: past });
  assert.ok(early && Math.abs(early.p - live.p) > 1e-6, 'a past asOf must build different features');

  // Before the feature floor there is no score at all, rather than a guess.
  assert.equal(newsMl.scoreLean(lean, { asOf: '1990-01-01' }), null);
});
