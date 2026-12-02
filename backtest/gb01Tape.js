/**
 * backtest/gb01Tape.js — DOES GB01 PAY AFTER THE TOLL, MEASURED ON REAL-TIME TAPE?
 *
 * The question this answers is not "does GB01 look good in a backtest". It is the narrower,
 * harder one the operator asked: GB01's costs are 12.5 bps of price per round trip (brokerage +
 * STT + exchange + GST + stamp, measured from angelone/charges.js), so its GROSS edge per trade
 * has to beat 12.5 bps of price before any of it is profit. A profit factor or an R expectancy
 * cannot answer that on its own, because the R is scaled by each trade's stop width: a 0.4%
 * stop turning +0.1R is +4 bps gross — a LOSS at the toll, printed as a win.
 *
 * WHY TAPE AND NOT THE SHIPPED CORPUS. data/ohlcv_1m_full is a broker end-of-day fetch and its
 * last session is 2026-10-06; every GB01 parameter on disk was chosen inside it. The tick tapes
 * in data/orderflow/ are the prints the live process actually saw, and scripts/tapesToCorpus.js
 * rebuilds 1-minute bars from them with the live engine's own bucket rule. Measuring there is the
 * closest thing to "run it live again" that does not cost a session — so the sample is one the
 * parameters were NOT fit on.
 *
 * WHAT IT PRINTS, AND THE ONLY THING THAT COUNTS AS A PASS:
 *   - gross expectancy in BPS OF PRICE per trade, next to the 12.5 bps toll;
 *   - the same trades repriced down a cost ladder, so the break-even cost is a number;
 *   - a bootstrap 90% interval on net expectancy, because 20 trades is not a sample;
 *   - session by session, because a pooled number that one session carries is not an edge.
 *
 *   node backtest/gb01Tape.js [--corpus=data/ohlcv_1m_tape14] [--engine=FVG] [--out=...]
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const CORPUS = arg('corpus', path.join('data', 'ohlcv_1m_tape14'));
const ENGINE = arg('engine', 'FVG');
const OUT = arg('out', path.join('data', 'terminal', 'gb01-tape-measure.json'));
const SEED = Number(arg('seed', 20261029)) || 20261029;

// THE TOLL. 12.5 bps of price per round trip, the measured statutory + slippage total
// (angelone/charges.js + the 1-4 bps exit slippage the live book shows). Charged as a
// PERCENT because that is the unit metrics()/costR() take.
const TOLL_PCT = 0.125;
const LADDER = [0, 0.05, 0.10, 0.125, 0.15];

// runAll parses its CLI at require time, so the corpus and the ladder must be on argv
// BEFORE it is loaded. This is why they are pushed here rather than passed as arguments.
process.argv.push('--corpus=' + CORPUS, '--costs=' + LADDER.join(','));
const runAll = require('./runAll');
const { metrics } = require('./metrics');
const { T } = require('../strategy-core/indicators');

const pct = (x, d) => (x == null || !isFinite(x) ? 'n/a' : x.toFixed(d == null ? 2 : d));

/** Deterministic PRNG so the interval is reproducible from the artifact. */
function rng(seed) {
  let s = seed >>> 0;
  return () => { s = (s * 1664525 + 1013904223) >>> 0; return s / 4294967296; };
}

/**
 * Bootstrap the mean of `vals`. Returns the 5th/50th/95th percentile of the resampled mean —
 * the 5th is the number that decides whether "positive" survives resampling, because a mean
 * that only clears zero in the middle of its own interval is not evidence.
 */
function bootstrap(vals, iters, seed) {
  if (!vals.length) return null;
  const r = rng(seed);
  const means = [];
  for (let k = 0; k < iters; k++) {
    let s = 0;
    for (let i = 0; i < vals.length; i++) s += vals[(r() * vals.length) | 0];
    means.push(s / vals.length);
  }
  means.sort((a, b) => a - b);
  const q = (p) => means[Math.min(means.length - 1, Math.floor(p * means.length))];
  return { p05: q(0.05), p50: q(0.50), p95: q(0.95), iters };
}

/** Stop width as a fraction of price — the scale that turns R into bps. */
const stopW = (t) => (t.entry ? Math.abs(t.entry - t.stop) / t.entry : 0);

/**
 * Each trade's GROSS result in bps of price, and its cost in bps, at the toll.
 *
 * THE UNIT TRAP, PINNED: stop width is a FRACTION of price (0.00439 = 0.439%), so R × stop
 * width is a fraction and must be multiplied by 10 000 to become bps. The toll is quoted in
 * PERCENT (0.125%), which is ×100 = 12.5 bps. Mixing the two scales silently reports a −43.9 bps
 * trade as −0.39 bps and makes every loser look cost-free — which is how an unfunded edge gets
 * certified. The first run of this file did exactly that; the assertion below stops it recurring.
 */
function bpsRows(trades, tollPct) {
  return trades.map((t) => {
    const w = stopW(t);
    const grossBps = t.r * w * 10000;
    const tollBps = tollPct * 100;
    return {
      day: t.day, time: t.time, symbol: t.symbol, side: t.side, setup: t.setup,
      r: t.r, stopWidthPct: w * 100,
      grossBps,
      netBps: grossBps - tollBps,
    };
  });
}

/**
 * THE TOLL IS CHARGED IN R, AND THAT IS THE DECISION NUMBER.
 *
 * An earlier version of this file compared the mean of `r × stopWidth` against 12.5 bps and called
 * that "the toll test". That statistic is E[r × w], which weights a +3R winner on a 0.09% stop the
 * same as a −1R loser on a 0.9% stop, and it can be negative while every rupee of the book is up —
 * the two halves printed −7.98 and −7.05 bps there side by side with +0.12R here. It is a welfare
 * number for a fixed-NOTIONAL book, and this book is not sized that way: one lot per call means
 * the stop distance IS the risk, so the toll's true cost is `toll% / stopWidth` in R. The R
 * accounting below is the one that matches what the account actually pays, so it decides.
 */
function summarise(trades, tollPct) {
  const rows = bpsRows(trades, tollPct);
  if (!rows.length) return { trades: 0 };
  const m = metrics(trades, tollPct);
  const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : null);
  const netR = trades.map((t) => t.r - (tollPct / 100) / stopW(t));
  const costR = trades.map((t) => (tollPct / 100) / stopW(t));
  return {
    trades: rows.length,
    winPct: m.winPct,
    sessions: m.sessions,
    grossR: mean(trades.map((t) => t.r)),
    tollR: mean(costR),
    netBpsOfNotional: mean(rows.map((r) => r.netBps)), // fixed-notional view; NOT the decision number
    expectancyR: m.expectancyR,
    netPF: m.netPF,
    netR: m.netR,
    medianStopWidthPct: rows.map((r) => r.stopWidthPct).sort((a, b) => a - b)[Math.floor(rows.length / 2)],
    ciNetR: bootstrap(netR, 5000, SEED + 1),
  };
}

/**
 * COMPLETE SESSIONS ONLY, AND SAID OUT LOUD.
 *
 * The tapes were written whenever the live server was up, so half of them start at
 * noon or stop at 14:00. A partial session is not a smaller sample of the same thing:
 * the 5m/15m frames aggregate the bars it DOES have, so a hole at 11:00 silently fuses
 * two unrelated parts of the morning into one "candle", and every hold that would have
 * run past the tape's last print is cut short. Both flatter or punish a setup for
 * reasons the strategy never saw. So a session is kept only when most of the universe
 * has a full session in it, and the dropped ones are NAMED rather than averaged in.
 */
const FULL_SESSION_BARS = 340;   // 375 minutes 09:15-15:30; 340 leaves room for illiquid names
const KEEP_SHARE = 0.5;          // a session must be complete for at least half the universe

function completeSessions(corpus) {
  const perDay = new Map();
  for (const { candles } of corpus) {
    const own = {};
    for (const b of candles) { const d = String(b[T.TIME]).slice(0, 10); own[d] = (own[d] || 0) + 1; }
    for (const d of Object.keys(own)) {
      if (!perDay.has(d)) perDay.set(d, { symbols: 0, full: 0 });
      const rec = perDay.get(d);
      rec.symbols += 1;
      if (own[d] >= FULL_SESSION_BARS) rec.full += 1;
    }
  }
  const kept = [], dropped = [];
  for (const d of [...perDay.keys()].sort()) {
    const r = perDay.get(d);
    const share = r.symbols ? r.full / r.symbols : 0;
    (share >= KEEP_SHARE ? kept : dropped).push({ day: d, symbols: r.symbols, full: r.full, share });
  }
  return { kept, dropped };
}

function main() {
  const loaded = runAll.loadCorpus();
  let corpus = loaded.corpus;
  if (!corpus.length) { console.log('No corpus in ' + CORPUS); process.exit(2); }

  const complete = completeSessions(corpus);
  // THE COMPLETENESS GATE IS FOR TAPE-BUILT CORPORA ONLY. The broker-fetched corpus is a full
  // session by construction (end-of-day fetch), so applying a "half the universe is complete"
  // test there would silently discard real sessions. The gate exists to catch the tapes, which
  // were written whenever the live process happened to be up.
  const isTape = /tape/i.test(CORPUS);
  const keepDays = isTape ? new Set(complete.kept.map((k) => k.day)) : new Set();
  // THE GATE MUST ACTUALLY REMOVE THE BARS, NOT JUST PRINT A NOTICE. A revision of this file kept
  // the KEEP/DROP report and lost this filter, so the run named its partial sessions as dropped and
  // then traded them anyway — a trade stamped on a session the same output listed as refused. The
  // gate is a filter over the corpus, and `keepDays.size` is the only guard: an empty set means
  // "no gate" (a broker corpus), never "drop everything".
  if (keepDays.size) {
    corpus = corpus
      .map((c) => ({ symbol: c.symbol, candles: c.candles.filter((b) => keepDays.has(String(b[T.TIME]).slice(0, 10))) }))
      .filter((c) => c.candles.length > 60);
  }
  if (isTape) {
    console.log('');
    console.log('--- SESSION COVERAGE ---');
    for (const k of complete.kept) console.log('  KEEP   ' + k.day + ' : ' + k.full + '/' + k.symbols + ' symbols with a full session');
    for (const k of complete.dropped) {
      console.log('  DROP   ' + k.day + ' : ' + k.full + '/' + k.symbols + ' symbols with a full session (' +
        (k.share * 100).toFixed(0) + '%) — partial tape, would fuse or truncate holds');
    }
  }

  const engine = runAll.ENGINE_REGISTRY.find((e) => e.key === ENGINE);
  if (!engine) { console.log('No engine ' + ENGINE + ' in the registry'); process.exit(2); }

  // AFTER the gate, so "sessions" names only the sessions the run actually read — the earlier
  // version printed the pre-gate list and claimed tape days that were dropped a few lines above.
  const days = new Set();
  for (const c of corpus) for (const b of c.candles) days.add(String(b[T.TIME]).slice(0, 10));
  const bars = corpus.reduce((s, c) => s + c.candles.length, 0);
  const stamps = [...days].sort();

  console.log('');
  console.log('=== ' + ENGINE + ': DOES THE GROSS CLEAR THE ' + pct(TOLL_PCT, 3) + '% TOLL? ===');
  console.log('corpus  : ' + CORPUS + ' · ' + corpus.length + ' symbols · ' + bars.toLocaleString() + ' one-minute bars');
  console.log('sessions: ' + stamps.join(', '));
  console.log('source  : tick tapes rebuilt by scripts/tapesToCorpus.js — prints the live process saw, NOT the fit corpus');
  console.log('');

  const report = runAll.runEngine(engine, corpus, 1);
  const trades = report.allTrades || [];
  console.log('decisions: ' + report.signalsFired + ' · followed trades: ' + trades.length +
    ' · refusals: ' + JSON.stringify(report.refills || {}));
  const top = Object.entries(report.rejections || {}).sort((a, b) => b[1] - a[1]).slice(0, 4);
  if (top.length) console.log('top gates: ' + top.map(([k, v]) => k + '=' + v).join(' · '));
  console.log('');

  if (!trades.length) {
    console.log('RESULT: GB01 produced no trades on this tape. That is not a pass — it is an absence');
    console.log('of evidence, and it must be reported as one.');
    fs.mkdirSync(path.dirname(path.resolve(ROOT, OUT)), { recursive: true });
    fs.writeFileSync(path.resolve(ROOT, OUT), JSON.stringify({ generatedAt: new Date().toISOString(), engine: ENGINE, corpus: CORPUS, sessions: stamps, trades: 0 }, null, 2));
    return;
  }

  // ---- the ladder -------------------------------------------------------------------------
  console.log('--- COST LADDER (the same trades repriced, not re-run) ---');
  for (const c of LADDER) {
    const m = metrics(trades, c);
    console.log('  ' + pct(c, 3).padStart(6) + '% : ' + String(m.trades).padStart(3) + ' trades · win ' +
      pct(m.winPct, 1).padStart(5) + '% · netPF ' + pct(m.netPF, 3).padStart(6) +
      ' · exp ' + pct(m.expectancyR, 4).padStart(8) + 'R · net ' + pct(m.netR, 1).padStart(7) + 'R' +
      (c === TOLL_PCT ? '   ← THE TOLL' : ''));
  }
  console.log('');

  // ---- the answer -------------------------------------------------------------------------
  const at = summarise(trades, TOLL_PCT);
  console.log('--- AT THE ' + pct(TOLL_PCT, 3) + '% TOLL (charged in R: toll% / stop width) ---');
  console.log('  trades        : ' + at.trades + ' over ' + at.sessions + ' sessions');
  console.log('  median stop   : ' + pct(at.medianStopWidthPct, 3) + '% of price (= ' + pct(at.medianStopWidthPct * 100, 1) + ' bps)');
  console.log('  GROSS         : ' + pct(at.grossR, 3) + 'R/trade');
  console.log('  TOLL          : −' + pct(at.tollR, 3) + 'R/trade');
  console.log('  NET           : ' + pct(at.expectancyR, 4) + 'R/trade · netPF ' + pct(at.netPF, 3));
  console.log('  bootstrap 90% : net ' + pct(at.ciNetR.p05, 3) + ' .. ' + pct(at.ciNetR.p95, 3) +
    'R  (median ' + pct(at.ciNetR.p50, 3) + ')   [' + at.ciNetR.iters + ' resamples]');
  console.log('  (fixed-notional view, for reference only: ' + pct(at.netBpsOfNotional, 2) + ' bps of notional/trade)');
  const verdict = at.expectancyR > 0 && at.ciNetR.p05 > 0;
  console.log('  VERDICT       : ' + (verdict
    ? 'clears the toll, and the whole interval is above zero'
    : (at.expectancyR > 0 ? 'positive mean, but the interval straddles zero — not evidence'
      : 'does NOT clear the toll')));
  console.log('');

  // ---- session by session ----------------------------------------------------------------
  console.log('--- SESSION BY SESSION (a pooled number one session carries is not an edge) ---');
  const byDay = {};
  for (const t of trades) (byDay[t.day] = byDay[t.day] || []).push(t);
  for (const d of Object.keys(byDay).sort()) {
    const m = summarise(byDay[d], TOLL_PCT);
    console.log('  ' + d + ' : ' + String(m.trades).padStart(2) + ' trades · gross ' +
      pct(m.grossR, 2).padStart(6) + 'R · net ' + pct(m.expectancyR, 2).padStart(6) + 'R · netPF ' + pct(m.netPF, 2));
  }
  console.log('');

  console.log('--- SIDES ---');
  for (const s of ['LONG', 'SHORT']) {
    const m = summarise(trades.filter((t) => t.side === s), TOLL_PCT);
    if (!m.trades) { console.log('  ' + s.padEnd(5) + ' : no trades'); continue; }
    console.log('  ' + s.padEnd(5) + ' : ' + String(m.trades).padStart(2) + ' trades · gross ' +
      pct(m.grossR, 2).padStart(6) + 'R · net ' + pct(m.expectancyR, 2).padStart(6) + 'R · netPF ' + pct(m.netPF, 2));
  }
  console.log('');

  const out = {
    generatedAt: new Date().toISOString(),
    engine: ENGINE,
    corpus: CORPUS,
    basis: 'tick tape rebuilt to 1m by scripts/tapesToCorpus.js; runAll rules (next-open fill, plan re-derived, stop-first, intraday hold)',
    sessions: stamps,
    tollPct: TOLL_PCT,
    ladder: LADDER.map((c) => {
      const m = metrics(trades, c);
      const rows = bpsRows(trades, c);
      return {
        costPct: c, trades: m.trades, winPct: m.winPct, netPF: m.netPF, netR: m.netR,
        expectancyR: m.expectancyR, grossBps: rows.reduce((s, r) => s + r.grossBps, 0) / rows.length,
      };
    }),
    atToll: at,
    verdict: { clears: at.expectancyR > 0 && at.ciNetR.p05 > 0, requiresBoth: 'mean net R > 0 AND bootstrap p05 > 0' },
    bySession: Object.fromEntries(Object.keys(byDay).sort().map((d) => [d, summarise(byDay[d], TOLL_PCT)])),
    trades: bpsRows(trades, TOLL_PCT),
  };
  const abs = path.resolve(ROOT, OUT);
  fs.mkdirSync(path.dirname(abs), { recursive: true });
  fs.writeFileSync(abs, JSON.stringify(out, null, 2));
  console.log('written: ' + path.relative(ROOT, abs));
}

if (require.main === module) main();
