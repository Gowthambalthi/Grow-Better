'use strict';

/**
 * common/news/newsSignals.js — THE ONE IMPLEMENTATION of the stock-lean board.
 *
 * `/api/news/signals` (Server.js), the morning Telegram digest
 * (common/scheduler/cronJobs.js) and the tests all read THIS. Two copies of the
 * reliability rule is two chances for the page and the phone to disagree about
 * which headlines may speak — the same failure `strategy-core/engines.js`
 * exists to prevent for the strategy registry.
 *
 * A lean is a (category, direction) class that MEASURED an edge in the event
 * study (data/news/reaction.json, learning window ≤ 2026-05-29): at least
 * MIN_EVENTS events, at least MIN_HIT_RATE of them right (direction-adjusted —
 * `posRate` is the share with positive abnormal return, so a DOWN class's hit
 * rate is its complement), and the mean abnormal return on the tag's side.
 * Everything else stays a headline; macro categories never lean on one stock.
 */

const fs = require('fs');
const path = require('path');
const newsMl = require('./newsMl');
const newsMoves = require('./newsMoves');
const leanVerified = require('./leanVerified');
const sessionTiming = (require.main ? (() => { try { return require('../market/sessionTiming'); } catch (_) { return require('../common/market/sessionTiming'); } })() : require('../common/market/sessionTiming'));

const POLICY_FILE = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news', 'lean_policy.json');
const BRIDGE_FILE = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news', 'global_bridge.json');

// THE GLOBAL→INDIA GATE (docs/measurements/scratch/global_india_study.js, 2026-10-20). A theme
// may name Indian stocks only when its measured history clears all three:
// at least 40 global news days, |t| ≥ 1.8, and the basket moved the expected
// way ≥60% of those days. Declared as a gate; selected on the learning window,
// so the board says "measured ≤ 2026-05-29" beside it.
const BRIDGE_GATE = { minDays: 40, minT: 1.8, minRight: 0.60 };

function loadBridge() {
  try { return JSON.parse(fs.readFileSync(BRIDGE_FILE, 'utf8')); } catch (e) { return null; }
}

// Categories whose news is about the WORLD (US/China/oil/Fed) rather than one
// named Indian company. Broader than MACRO (which shapes the backdrop list):
// ai and results are exactly where the Accenture/Apple transmission lives.
const GLOBAL_CATS = new Set(['ai', 'oil', 'fed', 'war', 'results']);

const MIN_EVENTS = 30;
const MIN_HIT_RATE = 0.55;

// THE DECAY GATE. The learning-window hit rate (≤ 2026-05-29) is the number the
// panel has been quoting, and on the stored headlines of the last 30 days the
// same tags are right about 54% of the time — a coin flip. A lean whose class
// has 30+ recent measured events and still cannot clear this floor is not
// shown as a lean today; it is counted as suppressed, so the page says "this
// stopped working" instead of quoting a spring number in October.
const RECENT_DAYS = 30;
const MIN_RECENT_EVENTS = 30;
const MIN_RECENT_HIT = 0.55;

// The trade rule, measured by scripts/news_lean_backtest.js (2026-10-20) and
// written to lean_policy.json by it. These defaults are the fallback until a
// measurement says otherwise — they are NOT a claim of measurement.
const DEFAULT_POLICY = {
  slPct: 1.5,
  horizon: 1,
  skip: { none: true },
  measuredAt: null,
  note: 'no backtest result on disk — showing the fallback rule, not a measured one',
};

/** The measured trade rule, or the honest fallback. */
function readPolicy() {
  try {
    const p = JSON.parse(fs.readFileSync(POLICY_FILE, 'utf8'));
    if (p && typeof p.slPct === 'number') return Object.assign({}, DEFAULT_POLICY, p);
  } catch (e) { /* no measurement yet */ }
  return Object.assign({}, DEFAULT_POLICY);
}

/**
 * `classes[key]` — measured reliability of a (category, direction) class, or
 * false when it may not produce a lean.
 */
function makeReliable(reaction) {
  const cache = {};
  return function reliable(cat, dir) {
    const key = cat + '_' + dir;
    if (cache[key] !== undefined) return cache[key];
    const c = reaction && reaction.byCategory && reaction.byCategory[cat];
    const d = c && c.byDirection && c.byDirection[dir];
    const h0 = d && d.horizons && d.horizons[0];
    const hit = h0 ? (dir === 'UP' ? h0.posRate : 1 - h0.posRate) : 0;
    const ok = !!(h0 && h0.n >= MIN_EVENTS && hit >= MIN_HIT_RATE &&
      (dir === 'UP' ? h0.mean > 0 : h0.mean < 0));
    cache[key] = ok ? { n: h0.n, hitRate: hit, meanAr: h0.mean } : false;
    return cache[key];
  };
}

const MACRO = new Set(['oil', 'war', 'fed']);

/**
 * @param {Array} items    stored headlines (newsStore.readItems())
 * @param {Object} reaction data/news/reaction.json (newsStore.readReaction())
 * @param {number} days    lookback window (1–14)
 * @param {Date}  now      injectable clock for tests
 */
function computeSignals(items, reaction, days, now, opts) {
  const win = Math.min(Math.max(Number(days) || 3, 1), 14);
  const clock = now || new Date();
  const since = new Date(clock.getTime() - win * 86400000).toISOString().slice(0, 10);
  // THE AFTER-CLOSE CUT. Everything from before the last 15:30 IST close has
  // ALREADY MOVED the market — it is history, not something to act on. Only
  // news published at or after that close survives into leans, global themes
  // and backdrop: yesterday's post-close + overnight + today's live tape. A
  // day-only item (fixtures, imports without ts) falls back to the close date.
  const close = sessionTiming.lastMarketClose(clock);
  const fresh = items.filter((it) =>
    (Number.isFinite(it.ts) ? it.ts >= close.instant : it.date >= close.date));
  const reliable = makeReliable(reaction);

  // RECENT ACCURACY, from the per-headline measurements (data/news/company_moves.json).
  // This is the same tagger scored on what the stock actually did in the last
  // RECENT_DAYS, so the page can show "event-day 59% · last 30d 54%" and a lean
  // class that has decayed can be suppressed rather than advertised.
  // `opts.moves` lets a test pin the recent window without writing the data file;
  // production passes nothing and reads what scripts/buildNewsMoves.js wrote.
  const movesFile = (opts && opts.moves !== undefined) ? opts.moves : newsMoves.read();
  const recentSince = new Date(clock.getTime() - RECENT_DAYS * 86400000).toISOString().slice(0, 10);
  const recent = movesFile ? newsMoves.directionAccuracy(items, movesFile, { since: recentSince }) : null;
  const recentFor = (cat, dir) => {
    const c = recent && recent.byClass && recent.byClass[cat + '_' + dir];
    return c ? { n: c.n, hit: c.hit, adjHit: c.adjHit } : null;
  };
  // Not enough recent evidence is NOT a fail: the learning-window lean stands
  // until the recent sample is big enough to overturn it.
  const gateRecent = (cat, dir) => {
    const r = recentFor(cat, dir);
    if (!r || r.n < MIN_RECENT_EVENTS) return { ok: true, recent: r };
    return { ok: r.hit >= MIN_RECENT_HIT, recent: r };
  };
  let suppressed = 0;
  const suppressedClasses = {};

  const classes = {};
  const bySymbol = new Map();
  const marketContext = [];

  for (const it of fresh) {
    if (MACRO.has(it.category) && marketContext.length < 10) {
      marketContext.push({ date: it.date, category: it.category, direction: it.direction, title: it.title, url: it.url });
    }
    if (!(it.symbols || []).length) continue;
    if (it.direction !== 'UP' && it.direction !== 'DOWN') continue;
    const cls = reliable(it.category, it.direction);
    if (!cls) continue;
    const gate = gateRecent(it.category, it.direction);
    if (!gate.ok) {
      suppressed++;
      const key = it.category + '_' + it.direction;
      suppressedClasses[key] = { n: gate.recent.n, hit: gate.recent.hit };
      continue;
    }
    classes[it.category + '_' + it.direction] = Object.assign({}, cls, { recent: gate.recent });
    for (const sym of it.symbols) {
      let e = bySymbol.get(sym);
      if (!e) { e = { symbol: sym, headlines: [] }; bySymbol.set(sym, e); }
      if (e.headlines.length < 4) {
        e.headlines.push({ date: it.date, ts: it.ts, category: it.category, direction: it.direction, title: it.title, url: it.url });
      }
    }
  }

  const stocks = [...bySymbol.values()].map((e) => {
    e.headlines.sort((a, b) => (a.date < b.date ? 1 : -1));
    const top = e.headlines[0];
    const cls = reliable(top.category, top.direction);
    const row = {
      symbol: e.symbol, lean: top.direction, date: top.date, ts: top.ts, category: top.category,
      title: top.title, url: top.url,
      hitRate: cls.hitRate, meanAr: cls.meanAr, classN: cls.n,
      headlines: e.headlines,
      // HOW THIS KIND OF NEWS WAS TAKEN BEFORE — the distribution card from
      // data/news/class_history.json: how often it ran up >1%, how often it
      // fell >1%, the median. That is the question a human actually asks.
      history: newsMl.classHistory(top.category + '_' + top.direction) || null,
      // WHAT THE SAME TAG DID LATELY — the number that decides whether the
      // learning-window figure above still means anything.
      recent: recentFor(top.category, top.direction),
    };
    // THE MODEL'S CONVICTION (docs/NEWS-ML-ACCURACY-2026-10-20.md): the exact
    // persisted GBM, scored on this lean's own factors. Pre-open, its gapMove
    // feature is neutral and the scorer says so.
    // `opts.asOf` exists for the walk-forward replay (docs/measurements/scratch/lean_walkforward.js):
    // scoring as of the morning the lean was shown, never the bar it predicts.
    row.ml = newsMl.scoreLean(row, { asOf: opts && opts.asOf });
    return row;
  }).sort((a, b) => (a.date < b.date ? 1 : -1));

  return {
    generatedAt: clock.toISOString(),
    windowDays: win, since,
    // THE WINDOW THE PAGE AND THE DIGEST QUOTE: news at or after this close.
    sinceClose: { date: close.date, label: close.label },
    classes, stocks, marketContext, global: computeGlobal(fresh, close.date, clock),
    policy: readPolicy(),
    // WHAT THE BOARD ITSELF DID, replayed against realized sessions
    // (docs/measurements/scratch/lean_walkforward.js). This is the number a reader may act on;
    // `classes`/`hitRate` above are learning-window event-day rates and the
    // page says so beside them.
    verified: leanVerified.summary(),
    // THE TWO NUMBERS THAT ANSWER "IS IT ANY GOOD?": what the tag class did
    // lately, and what is left after the news day (next session, ~coin flip).
    recent: recent || null,
    recentWindow: { days: RECENT_DAYS, since: recentSince, gate: MIN_RECENT_HIT, minEvents: MIN_RECENT_EVENTS },
    suppressed, suppressedClasses,
    forward: movesFile ? newsMoves.forwardStats(items, movesFile) : null,
    note: 'A lean is a headline tag with its MEASURED hit rate beside it — how often that ' +
      '(category, direction) class beat the market on its news day (learning window ≤ 2026-05-29). ' +
      'A lean is a probability, not a signal, and trades nothing.',
  };
}

/**
 * GLOBAL → INDIA: today's US/macro headlines (no Indian stock named) mapped to
 * the Indian baskets they historically moved — ONLY where the measurement
 * cleared BRIDGE_GATE. The headline case the owner described (US AI stocks
 * fall → Indian IT falls, "like Accenture's AI weakness") is ai_DOWN on
 * it-services: 68% of 56 days, −0.51% market-adjusted, t = −2.68. Themes that
 * did NOT replicate (ai_UP lifting IT, oil_up helping producers, refiners on
 * anything) fail the gate and are shown as backdrop without a lean — the
 * absence is the finding, not a bug.
 */
function computeGlobal(items, since, clock) {
  const bridge = loadBridge();
  if (!bridge) return { available: false, note: 'run docs/measurements/scratch/global_india_study.js to measure the bridge', themes: [] };
  const seen = new Set();
  const themes = [];
  for (const it of items) {
    if (it.date < since) continue;
    if (!GLOBAL_CATS.has(it.category)) continue;
    if (it.symbols && it.symbols.length) continue;
    if (it.direction !== 'UP' && it.direction !== 'DOWN') continue;
    const key = it.category + '_' + it.direction;
    if (seen.has(key)) continue;
    seen.add(key);
    themes.push(it);
    if (themes.length >= 12) break;
  }

  const mapped = themes.map((it) => {
    const key = it.category + '_' + it.direction;
    const rec = bridge.themes && bridge.themes[key];
    const baskets = [];
    if (rec && rec.baskets) {
      for (const [id, s] of Object.entries(rec.baskets)) {
        if (!s || s.n == null || s.n < BRIDGE_GATE.minDays) continue;
        if (s.t == null || Math.abs(s.t) < BRIDGE_GATE.minT) continue;
        if (s.rightRate == null || s.rightRate < BRIDGE_GATE.minRight) continue;
        const bm = bridge.baskets[id];
        if (!bm) continue;
        baskets.push({
          id, label: bm.label, members: bm.members, expectedMove: s.expectedMove,
          n: s.n, rightRate: s.rightRate, meanAr: s.meanAr, t: s.t,
          // HOW MANY STOCKS THE MEASUREMENT ACTUALLY SAW. TECHM/LTIM/ONGC/OIL/
          // HPCL have no learning-window bars in the corpus, so "oil-upstream"
          // is measured on MRPL ALONE — the display must say so rather than
          // implying a diversified basket.
          nMembers: bm.members.length,
          missing: bm.missing || [],
        });
      }
    }
    return {
      key, date: it.date, category: it.category, direction: it.direction,
      title: it.title, url: it.url,
      baskets,                              // EMPTY = the theme did not replicate; backdrop only
      measuredThrough: bridge.window || null,
    };
  });
  // Themes whose bridge MEASURED come first — a day with an ai_DOWN headline
  // must not be buried under four backdrop-only rows.
  mapped.sort((a, b) => (b.baskets.length > 0 ? 1 : 0) - (a.baskets.length > 0 ? 1 : 0));
  return { available: true, gate: BRIDGE_GATE, source: bridge.method, themes: mapped.slice(0, 8) };
}

/**
 * THE LIVE "ALREADY MOVED?" CHECK. A quote map (liveQuoteEngine.fetchStockQuotes
 * output) turns every lean into a decision: the live gap versus the class's own
 * expected move μ. A lean whose stock ALREADY gapped ≥ μ in the lean's
 * direction is SKIP — don't chase — exactly the rule the holdout measured
 * (that skip is what separates PF 0.95 from PF 1.09). Mutates `sig.stocks` in
 * place and returns it; a missing quote leaves the state 'unknown', never a
 * guess.
 */
// A move smaller than this is NO MOVE. A stock down 0.03% three hours after an
// "UP" headline has not reacted to the news — printing a green tick beside it
// read as "go", which is the complaint this state machine exists to answer.
const FLAT_PCT = 0.15;
// Below this age the market has not had time to answer, so a flat tape is
// "too early", not "ignored".
const PENDING_MINUTES = 45;

function attachLiveState(sig, quotes) {
  const policy = sig.policy || readPolicy();
  const nowMs = Date.now();
  // THE MEASURED ENTRY GATE. The class's expected move μ was the old chase
  // threshold (0.8–1.1%), but the walk-forward replay shows the damage starts
  // far earlier: every entry with the open already ≥0.3% in the lean's
  // direction lost money in BOTH halves of the out-of-sample window, and it
  // gets worse with size. So the gate is min(μ, measured 0.3%), and an open at
  // +0.4% on an UP lean is now a CHASE, not "still open".
  const ver = sig.verified || leanVerified.summary();
  const chaseGate = (ver.available && ver.entryGatePct != null)
    ? Math.min(ver.entryGatePct, 1e9) : null;
  for (const r of (sig.stocks || [])) {
    const q = quotes && (quotes[r.symbol] || quotes[r.symbol + '-EQ']);
    const ltp = q && Number(q.ltp != null ? q.ltp : q.price);
    // THE PREVIOUS CLOSE IS NOT NESTED. liveQuoteEngine.fetchStockQuotes returns
    // { ltp, close, change, changePct }, but this read `q.quote.close` — a shape
    // no caller produces — so prevClose was always undefined and EVERY lean came
    // back 'unknown'. The already-moved rule below therefore never ran: the panel
    // showed "—" beside a stock that had already gapped +3% on the news, and a
    // trader reading an UP lean had no way to see the move was in the price.
    const prevClose = q && Number((q.quote && q.quote.close != null) ? q.quote.close : q.close);
    if (!(ltp > 0) || !(prevClose > 0)) {
      r.live = { status: 'unknown', note: 'no live quote' };
      continue;
    }
    const gapPct = (ltp / prevClose - 1) * 100;
    const mu = (policy.classes && policy.classes[r.category + '_' + r.lean] && policy.classes[r.category + '_' + r.lean].muPct) != null
      ? policy.classes[r.category + '_' + r.lean].muPct
      : (r.history && r.history.mean != null ? Math.abs(r.history.mean) * 100 : 1.0);
    // MOVE IN THE LEAN'S OWN DIRECTION, so one comparison serves UP and DOWN.
    const dirGap = r.lean === 'UP' ? gapPct : -gapPct;
    const ageMin = Number.isFinite(r.ts) ? Math.max(0, (nowMs - r.ts) / 60000) : null;
    // THE VERDICT, NOT JUST "ALREADY MOVED". Five states, because the old
    // two-state check called a stock down 2.8% on an UP headline 'OK' — a green
    // tick on a stock the market was actively disagreeing with.
    const gatePct = chaseGate == null ? mu : Math.min(mu, chaseGate);
    let status;
    if (dirGap >= gatePct) status = 'SKIP';                   // chasing an open that already moved with the lean
    else if (dirGap <= -FLAT_PCT) status = 'AGAINST';        // opened against the lean: the fade side
    else if (Math.abs(gapPct) < FLAT_PCT) status = (ageMin != null && ageMin < PENDING_MINUTES) ? 'PENDING' : 'FLAT';
    else status = 'OPEN';                                    // moving as tagged, still short of expected
    r.live = { status, ltp, prevClose, gapPct, dirGapPct: dirGap, muPct: mu, gatePct, flatPct: FLAT_PCT, ageMin };
  }
  // OPEN FIRST, PRICED-IN LAST. The table is read top-down as "what can still be
  // taken": a row that is already paid for, or one the market is refusing, must
  // not lead it.
  if ((sig.stocks || []).length) {
    const ORDER = { OPEN: 0, PENDING: 1, FLAT: 2, AGAINST: 3, SKIP: 4, unknown: 5 };
    const rank = (r) => (r.live && ORDER[r.live.status] != null ? ORDER[r.live.status] : 5);
    sig.stocks.sort((a, b) => rank(a) - rank(b));
    const count = (s) => sig.stocks.filter((r) => (r.live ? r.live.status : 'unknown') === s).length;
    sig.liveSummary = {
      total: sig.stocks.length,
      open: count('OPEN'), pending: count('PENDING'), flat: count('FLAT'),
      against: count('AGAINST'), skip: count('SKIP'), unknown: count('unknown'),
      flatPct: FLAT_PCT,
      chaseGatePct: chaseGate,
      rule: (chaseGate != null
        ? 'CHASE (skip) if the open is already ≥ ' + chaseGate + '% in the lean\'s direction — measured to lose money in both halves of the replay · '
        : 'CHASE (skip) if already moved ≥ the class\'s expected move · ') +
        'AGAINST if it opened that far the other way (the fade side, no better than a newsless gap fade) · ' +
        'FLAT below ' + FLAT_PCT + '% · PENDING if the news is younger than ' + PENDING_MINUTES + ' minutes',
    };
  }
  return sig;
}

/**
 * The SET of (category_direction) keys whose bridge MEASURED — the exact
 * classes the mapping may act on. /api/news?global=1 (the board's 🌍 chip)
 * filters the headline feed through this, so the list and the mapping can
 * never name different headlines.
 */
function passingBridgeKeys(items, clock) {
  const g = computeGlobal(items, '1970-01-01', clock || new Date());
  return new Set((g.themes || []).filter((t) => t.baskets.length).map((t) => t.key));
}

module.exports = {
  computeSignals, attachLiveState, makeReliable, readPolicy, computeGlobal, passingBridgeKeys,
  POLICY_FILE, BRIDGE_FILE, BRIDGE_GATE, MIN_EVENTS, MIN_HIT_RATE, DEFAULT_POLICY,
};
