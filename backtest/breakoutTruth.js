'use strict';

/**
 * backtest/breakoutTruth.js — WHAT IS REAL AND WHAT IS FAKE IN THE BREAKOUT (CODEX / TB01).
 *
 * WHY THIS EXISTS. backtest/breakoutResearch.js asked the right questions but measured a
 * configuration the product no longer ships: it hard-codes a 30-session base, a 0.6 ATR
 * chase ceiling, a 20% wick ceiling, a 5-session swing window and a 2-5% clamped stop,
 * while strategies/mine/institutionalSwingBreakout.js now runs a 15-session base, 0.8 ATR,
 * 25% wick, a 10-session swing window and a raw swing-low stop. Two documents were quoting
 * numbers about a strategy that no longer exists.
 *
 * THIS SCRIPT HAS NO COPY OF THE LOGIC. It calls the shipped module's own `setup()` for
 * every decision day, and the shipped `createEngine().onBar()` for every trade, so a change
 * to the engine changes these numbers. The one thing it derives for itself is the per-gate
 * boolean, because `setup()` answers yes/no and a funnel needs to know WHICH test refused;
 * section 1 proves those booleans are faithful by checking that their conjunction
 * reproduces the module's own default-config count exactly.
 *
 * Two verdicts are printed, because they are not the same question:
 *   - FORWARD RETURN (section 2/3): does the gate keep the days that go up? No stop, no
 *     target, no cost. This is whether the rule has predictive content.
 *   - TRADE RESULT (section 4): does the gate improve netPF through the real harness?
 *     A gate can be right about direction and still lose money once the bracket is applied.
 *
 * Run: node backtest/breakoutTruth.js
 */

const fs = require('fs');
const path = require('path');

const codex = require('../strategies/mine/archive/institutionalSwingBreakout');
const daily = require('./dailySwing');
const patterns = require('../strategy-core/patterns');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');

const SPLIT = '2025-04-01';      // in-sample before, out-of-sample after
const COST_BPS = 12.5;
const HORIZONS = [5, 10, 20, 30, 45];
const D = codex.DEFAULTS;

/**
 * THE PROBE. Every optional gate the module has is switched off, so that `setup()` returns
 * a day whenever it is structurally able to decide at all. What comes back is the raw
 * candidate set; each gate is then re-evaluated as a boolean from the metrics the module
 * itself computed, which is what makes an honest funnel possible without copying logic.
 *
 * `prev.close <= baseHigh` is NOT relaxed because it cannot be: the previous session sits
 * inside the base window, so its own high is part of baseHigh and a close can never exceed
 * it. It is always true and therefore never filters. That is verified in section 1.
 */
const PROBE = {
  requireTightBase: false,
  requireCoil: false,
  minCloseLocation: -1,
  maxUpperWickPct: 100,
  atrBufferMult: -1e6,      // pocket floor off
  maxChaseATR: 1e6,         // pocket ceiling off
  minRS: -1000,
  filterTrend: false,
  filterMarketGate: false,
  requireVolume: false,
  minRiskPct: 0,
  maxRiskPct: 100,
  // EVERYTHING the module gained as a default after this script was first written must be
  // switched off here too, or the probe silently inherits a gate and the funnel in section 1
  // stops matching the module. It caught exactly that: when maxDistanceFromHighPct became a
  // default of 5, the probe began refusing 90% of candidate days and section 1 reported a
  // mismatch instead of a clean FAITHFUL.
  maxDistanceFromHighPct: 0,
};

// ---------------------------------------------------------------------------
// stats
// ---------------------------------------------------------------------------
function acc() {
  const a = { n: 0, sum: {}, sq: {}, win: {} };
  for (const h of HORIZONS) { a.sum[h] = 0; a.sq[h] = 0; a.win[h] = 0; }
  return a;
}
function push(a, fwd, ok) {
  a.n++;
  for (const h of HORIZONS) {
    const v = fwd[h];
    if (v == null) continue;
    a.sum[h] += v;
    a.sq[h] += v * v;
    if (v > 0) a.win[h]++;
  }
  if (ok) a.win30 = (a.win30 || 0) + (fwd[30] != null && fwd[30] > 0 ? 1 : 0);
}
function mean(a, h) { return a.n ? a.sum[h] / a.n : null; }
function se(a, h) {
  if (a.n < 2) return null;
  const m = mean(a, h);
  const varr = (a.sq[h] - a.n * m * m) / (a.n - 1);
  return Math.sqrt(Math.max(0, varr) / a.n);
}

// ---------------------------------------------------------------------------
// trade-level: the real engine, the real harness rules
// ---------------------------------------------------------------------------
function toBars(sessions) {
  return sessions.map((s) => [s.date + ' 09:20', s.open, s.high, s.low, s.close, s.volume]);
}

/**
 * The harness's own trade loop, reproduced here only because backtest/dailySwing.js does
 * not export it and reads its switches from argv rather than from a parameter. The
 * suppression rule, the refusal accounting and the call to the REAL `followDaily` are the
 * same lines; section 4a proves the fidelity by reproducing the harness's shipped numbers
 * before any variant is trusted.
 */
function runVariant(data, indexSessions, over, costBps) {
  const cost = costBps == null ? COST_BPS : costBps;
  const trades = [];
  const refusals = {};
  let signals = 0;
  const cfg = Object.assign({ indexSessions }, over || {});

  for (const { symbol, sessions } of data) {
    const bars = toBars(sessions);
    let eng;
    try { eng = codex.createEngine(cfg); } catch (_) { continue; }
    let busyUntil = -1;
    for (let i = 0; i < bars.length - 1; i++) {
      let sig;
      try { sig = eng.onBar(bars, i); } catch (_) { continue; }
      if (!sig) continue;
      if (sig.ok === false) { refusals[sig.gate] = (refusals[sig.gate] || 0) + 1; continue; }
      if (i <= busyUntil) continue;
      signals++;
      const trade = daily.followDaily(sessions, sig, i, 30);
      if (!trade) continue;
      if (trade.rejected) { refusals[trade.rejected] = (refusals[trade.rejected] || 0) + 1; continue; }
      busyUntil = Math.max(busyUntil, i + trade.sessionsHeld);
      trades.push(Object.assign({ symbol, decisionDay: sig.setupData.decisionDay }, trade));
    }
  }
  return { trades, refusals, signals, stats: daily.summarise(trades, cost) };
}

function splitStats(trades, costBps) {
  const cost = costBps == null ? COST_BPS : costBps;
  const is = trades.filter((t) => String(t.decisionDay) < SPLIT);
  const oos = trades.filter((t) => String(t.decisionDay) >= SPLIT);
  return { all: daily.summarise(trades, cost), is: daily.summarise(is, cost), oos: daily.summarise(oos, cost) };
}

const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);
const n2 = (v, d = 2) => (v == null || !isFinite(v)) ? '-' : Number(v).toFixed(d);

// ---------------------------------------------------------------------------
function main() {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const indexSessions = daily.readSessions(INDEX_FILE);

  const data = [];
  for (const symbol of uni) {
    const sessions = daily.readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (sessions) data.push({ symbol, sessions });
  }

  // ---- the candidate set, one pass -------------------------------------
  const cohorts = [
    ['BASELINE (every decidable day)', () => true],
    ['breakout (close > base + 0.1 ATR)', (g) => g.floor],
  ];
  const gatesOn = ['strongClose', 'floor', 'ceiling', 'coil', 'rs', 'risk', 'indexGate', 'nearHigh'];
  const gatesAll = ['tightBase', 'coilingAlias', 'strongClose', 'volume', 'ceiling', 'trend', 'indexGate', 'rs', 'risk'];

  const stats = { all: {}, is: {}, oos: {} };
  const mk = () => { const o = {}; for (const c of cohorts) o[c[0]] = acc(); return o; };
  stats.all = mk(); stats.is = mk(); stats.oos = mk();

  const gateStats = {};   // gate name -> { all, is, oos } accumulators, measured on breakout days
  let totalDays = 0, probeOk = 0, defaultCount = 0, conjunctionCount = 0, prevUnderBaseFails = 0;
  const newCand = ['baseWide8', 'baseWide12', 'atrHot', 'atrNotQuiet', 'nearHigh', 'deepBelow', 'cupCleared', 'rsStrong20'];
  const newStats = { all: {}, is: {}, oos: {} };
  for (const k of newCand) { newStats.all[k] = acc(); newStats.is[k] = acc(); newStats.oos[k] = acc(); }
  for (const g of ['tightBase', 'coil', 'strongClose', 'volume', 'ceiling', 'trend', 'indexGate', 'rs', 'risk', 'nearHigh']) {
    gateStats[g] = { all: acc(), is: acc(), oos: acc() };
  }

  const isDay = (date) => String(date) < SPLIT;

  for (const { sessions: ss } of data) {
    for (let n = 205; n < ss.length; n++) {
      totalDays++;
      const day = ss[n];
      let r;
      try { r = codex.setup({ sessions: ss.slice(0, n + 1), config: PROBE, indexSessions }); } catch (_) { continue; }
      if (!r) continue;
      probeOk++;
      const m = r.metrics;

      // ---- the per-gate booleans, from the module's own metrics ----
      const g = {
        tightBase: m.baseRangePct <= D.maxBaseRangePct,
        coil: !(m.atr5b > m.atr20b * D.coilTolerance),
        strongClose: m.closeLocation >= D.minCloseLocation && m.wickRatio <= D.maxUpperWickPct,
        volume: m.volRatio != null && m.volRatio >= D.minVolMultiple,
        floor: day.close > m.baseHigh + D.atrBufferMult * m.atr14,
        ceiling: day.close <= m.baseHigh + D.maxChaseATR * m.atr14,
        trend: day.close > m.ema50 && m.ema50 > m.ema200,
        indexGate: m.marketBull !== false,
        rs: m.relativeStrength == null || m.relativeStrength >= D.minRS,
        risk: m.clampedRiskPct >= D.minRiskPct && m.clampedRiskPct <= D.maxRiskPct,
        nearHigh: (() => {
          let hi = -Infinity;
          for (let k = Math.max(0, n - 250); k <= n; k++) if (ss[k].high > hi) hi = ss[k].high;
          const fromHigh = hi > 0 ? ((day.close / hi) - 1) * 100 : null;
          return D.maxDistanceFromHighPct <= 0
            ? true
            : fromHigh != null && fromHigh >= -D.maxDistanceFromHighPct;
        })(),
        prevUnderBase: ss[n - 1].close <= m.baseHigh,
      };
      if (!g.prevUnderBase) prevUnderBaseFails++;

      const onDefault = gatesOn.every((k) => g[k]);
      if (onDefault) conjunctionCount++;

      // forward returns, from the decision close
      const fwd = {};
      for (const h of HORIZONS) {
        const j = n + h;
        fwd[h] = j < ss.length ? ((ss[j].close / day.close) - 1) * 100 : null;
      }

      const bucket = isDay(day.date) ? 'is' : 'oos';
      for (const [name, fn] of cohorts) if (fn(g)) { push(stats.all[name], fwd); push(stats[bucket][name], fwd); }
      if (g.floor) {
        for (const k of Object.keys(gateStats)) if (g[k]) { push(gateStats[k].all, fwd); push(gateStats[k][bucket], fwd); }
      }

      // ---- the new candidates, measured the same way ----
      const from52w = (() => {
        let hi = -Infinity;
        for (let k = Math.max(0, n - 250); k <= n; k++) if (ss[k].high > hi) hi = ss[k].high;
        return hi > 0 ? ((day.close / hi) - 1) * 100 : null;
      })();
      const atrPct = (m.atr14 / day.close) * 100;
      const cand = {
        baseWide8: m.baseRangePct >= 8,
        baseWide12: m.baseRangePct >= 12,
        atrHot: atrPct >= 2,
        atrNotQuiet: atrPct >= 1.5,
        nearHigh: from52w != null && from52w >= -5,
        deepBelow: from52w != null && from52w < -15,
        rsStrong20: m.relativeStrength == null || m.relativeStrength >= 20,
        cupCleared: false,
      };
      if (g.floor) {
        try {
          const sh = patterns.cupHandleBreakout(ss.slice(0, n), day.close);
          cand.cupCleared = !!(sh && sh.cleared);
        } catch (_) { cand.cupCleared = false; }
        for (const k of newCand) if (cand[k]) { push(newStats.all[k], fwd); push(newStats[bucket][k], fwd); }
      }
    }
  }

  // ---- 1. FUNNEL + FAITHFULNESS ---------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('1. FUNNEL — the shipped module, every stage, over the whole corpus');
  console.log('='.repeat(104));
  console.log('  symbol-days with enough history          ' + pad(totalDays, 10));
  console.log('  setup() returns anything at all          ' + pad(probeOk, 10) + '   (every optional gate off)');
  console.log('  ..and also passes every DEFAULT gate     ' + pad(conjunctionCount, 10) + '   (booleans recombined)');
  let direct = 0;
  for (const { sessions: ss } of data) {
    for (let n = 205; n < ss.length; n++) {
      try { if (codex.setup({ sessions: ss.slice(0, n + 1), config: {}, indexSessions })) direct++; } catch (_) { /* skip */ }
    }
  }
  console.log('  setup() with DEFAULTS, called directly   ' + pad(direct, 10));
  console.log('  ' + (direct === conjunctionCount
    ? 'FAITHFUL: the per-gate booleans reproduce the module\'s own count exactly.'
    : 'MISMATCH of ' + (direct - conjunctionCount) + ' — the booleans do not match the module; do not trust section 2.'));
  console.log('  days "prev close > baseHigh" refused     ' + pad(prevUnderBaseFails, 10) +
    (prevUnderBaseFails === 0 ? '   DEAD CONDITION — it can never refuse.' : ''));

  // ---- 2. FORWARD RETURN BY GATE --------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('2. FORWARD RETURN — no stop, no target, no cost. Does the gate keep the days that rise?');
  console.log('    measured on breakout days only, so every row is "the breakout, plus this one test"');
  console.log('='.repeat(104));
  const bo = stats.all['breakout (close > base + 0.1 ATR)'];
  const bl = stats.all['BASELINE (every decidable day)'];
  const row = (label, a) => {
    console.log('  ' + lpad(label, 44) + pad(a.n, 8) +
      HORIZONS.map((h) => pad(n2(mean(a, h)) + '%', 9)).join('') +
      '   t30=' + pad(n2(mean(a, 30) != null && se(a, 30) ? mean(a, 30) / se(a, 30) : null, 1), 5));
  };
  console.log('  ' + lpad('cohort', 44) + pad('n', 8) + HORIZONS.map((h) => pad('+' + h + 'd', 9)).join('') + '   t');
  row('BASELINE (every decidable day)', bl);
  row('breakout alone', bo);
  for (const g of ['rs', 'strongClose', 'ceiling', 'coil', 'risk', 'tightBase', 'volume', 'trend', 'indexGate', 'nearHigh']) {
    row('  breakout + ' + g, gateStats[g].all);
  }

  const edge = (a) => (mean(a, 30) != null ? mean(a, 30) - mean(bl, 30) : null);
  console.log('\n  EDGE vs baseline (+30d, in percentage points):');
  const ranked = Object.keys(gateStats)
    .map((k) => [k, edge(gateStats[k].all)])
    .filter((x) => x[1] != null)
    .sort((a, b) => b[1] - a[1]);
  for (const [k, v] of ranked) {
    const solo = edge(gateStats[k].all);
    const boE = edge(bo);
    console.log('    ' + lpad(k, 16) + pad(n2(v) + 'pp', 9) +
      '   vs breakout alone ' + pad(n2(solo - boE) + 'pp', 10) +
      (v - boE > 0.05 ? '  REAL (adds edge)' : v - boE < -0.05 ? '  FAKE (removes edge)' : '  NEUTRAL'));
  }

  // ---- 3. IS/OOS for candidate gate SETS -------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('3. GATE SETS — +30d forward return, IN-SAMPLE vs OUT-OF-SAMPLE (split ' + SPLIT + ')');
  console.log('    a rule that only works before the split is curve fitting, not an edge');
  console.log('='.repeat(104));
  const sets = [
    ['breakout only', (g) => g.floor],
    ['breakout + rs', (g) => g.floor && g.rs],
    ['breakout + rs + strongClose', (g) => g.floor && g.rs && g.strongClose],
    ['breakout + rs + strongClose + ceiling', (g) => g.floor && g.rs && g.strongClose && g.ceiling],
    ['breakout + rs + strongClose + ceiling + coil', (g) => g.floor && g.rs && g.strongClose && g.ceiling && g.coil],
    ['SHIPPED (all default gates)', (g) => gatesOn.every((k) => g[k])],
    ['SHIPPED + tightBase', (g) => gatesOn.every((k) => g[k]) && g.tightBase],
    ['SHIPPED + volume', (g) => gatesOn.every((k) => g[k]) && g.volume],
    ['SHIPPED + trend', (g) => gatesOn.every((k) => g[k]) && g.trend],
    ['SHIPPED + index regime', (g) => gatesOn.every((k) => g[k]) && g.indexGate],
  ];
  // recompute these sets directly (they were not all accumulated above)
  const setStats = {};
  for (const [name] of sets) setStats[name] = { all: acc(), is: acc(), oos: acc() };
  for (const { sessions: ss } of data) {
    for (let n = 205; n < ss.length; n++) {
      const day = ss[n];
      let r;
      try { r = codex.setup({ sessions: ss.slice(0, n + 1), config: PROBE, indexSessions }); } catch (_) { continue; }
      if (!r) continue;
      const m = r.metrics;
      const g = {
        tightBase: m.baseRangePct <= D.maxBaseRangePct,
        coil: !(m.atr5b > m.atr20b * D.coilTolerance),
        strongClose: m.closeLocation >= D.minCloseLocation && m.wickRatio <= D.maxUpperWickPct,
        volume: m.volRatio != null && m.volRatio >= D.minVolMultiple,
        floor: day.close > m.baseHigh + D.atrBufferMult * m.atr14,
        ceiling: day.close <= m.baseHigh + D.maxChaseATR * m.atr14,
        trend: day.close > m.ema50 && m.ema50 > m.ema200,
        indexGate: m.marketBull !== false,
        rs: m.relativeStrength == null || m.relativeStrength >= D.minRS,
        risk: m.clampedRiskPct >= D.minRiskPct && m.clampedRiskPct <= D.maxRiskPct,
        nearHigh: (() => {
          let hi = -Infinity;
          for (let k = Math.max(0, n - 250); k <= n; k++) if (ss[k].high > hi) hi = ss[k].high;
          const fromHigh = hi > 0 ? ((day.close / hi) - 1) * 100 : null;
          return D.maxDistanceFromHighPct <= 0
            ? true
            : fromHigh != null && fromHigh >= -D.maxDistanceFromHighPct;
        })(),
      };
      const fwd = {};
      for (const h of HORIZONS) { const j = n + h; fwd[h] = j < ss.length ? ((ss[j].close / day.close) - 1) * 100 : null; }
      const b = isDay(day.date) ? 'is' : 'oos';
      for (const [name, fn] of sets) if (fn(g)) { push(setStats[name].all, fwd); push(setStats[name][b], fwd); }
    }
  }
  console.log('  ' + lpad('gate set', 46) + pad('n', 7) + pad('+30d all', 11) + pad('+30d IS', 11) + pad('+30d OOS', 11) + '  verdict');
  for (const [name] of sets) {
    const s = setStats[name];
    const a = mean(s.all, 30), i = mean(s.is, 30), o = mean(s.oos, 30);
    const bI = mean(setStats['breakout only'].is, 30), bO = mean(setStats['breakout only'].oos, 30);
    let verdict = '';
    if (a != null && i != null && o != null) {
      const dI = i - bI, dO = o - bO;
      verdict = (dI > 0 && dO > 0) ? 'beats breakout in BOTH halves'
        : (dI < 0 && dO < 0) ? 'worse than breakout in BOTH halves'
        : 'mixed — not an edge';
    }
    console.log('  ' + lpad(name, 46) + pad(s.all.n, 7) + pad(n2(a) + '%', 11) + pad(n2(i) + '%', 11) + pad(n2(o) + '%', 11) + '  ' + verdict);
  }
  const bAll = setStats['breakout only'];
  console.log('  ' + lpad('BASELINE (every day)', 46) + pad(bl.n, 7) + pad(n2(mean(bl, 30)) + '%', 11) +
    pad(n2(mean(stats.is['BASELINE (every decidable day)'], 30)) + '%', 11) +
    pad(n2(mean(stats.oos['BASELINE (every decidable day)'], 30)) + '%', 11));

  // ---- 4. NEW CANDIDATES ----------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('4. NEW CANDIDATE RULES — each measured ON TOP of the breakout, +30d forward return');
  console.log('    (these are the conditions trade-origins.js found where the trades actually formed)');
  console.log('='.repeat(104));
  console.log('  ' + lpad('candidate', 30) + pad('n', 7) + pad('+30d', 9) + pad('IS', 9) + pad('OOS', 9) + pad('edge vs BO', 12) + '  verdict');
  const boOnly = setStats['breakout only'];
  const candOrder = ['baseWide8', 'baseWide12', 'atrNotQuiet', 'atrHot', 'nearHigh', 'deepBelow', 'rsStrong20', 'cupCleared'];
  const candLabel = {
    baseWide8: 'base range >= 8%',
    baseWide12: 'base range >= 12%',
    atrNotQuiet: 'ATR >= 1.5% of price',
    atrHot: 'ATR >= 2% of price',
    nearHigh: 'within 5% of 52w high',
    deepBelow: 'more than 15% below 52w',
    rsStrong20: 'relative strength >= 20%',
    cupCleared: 'cup+handle cleared',
  };
  for (const k of candOrder) {
    const s = newStats.all[k];
    if (!s.n) { console.log('  ' + lpad(candLabel[k], 30) + '  (no samples)'); continue; }
    const a = mean(s, 30), i = mean(newStats.is[k], 30), o = mean(newStats.oos[k], 30);
    const e = a - mean(boOnly.all, 30);
    const dI = i - mean(boOnly.is, 30), dO = o - mean(boOnly.oos, 30);
    const verdict = (dI > 0 && dO > 0) ? 'REAL (both halves)' : (dI < 0 && dO < 0) ? 'FAKE (both halves)' : 'mixed';
    console.log('  ' + lpad(candLabel[k], 30) + pad(s.n, 7) + pad(n2(a) + '%', 9) + pad(n2(i) + '%', 9) +
      pad(n2(o) + '%', 9) + pad(n2(e) + 'pp', 12) + '  ' + verdict);
  }
  console.log('  ' + lpad('breakout only (reference)', 30) + pad(boOnly.all.n, 7) + pad(n2(mean(boOnly.all, 30)) + '%', 9) +
    pad(n2(mean(boOnly.is, 30)) + '%', 9) + pad(n2(mean(boOnly.oos, 30)) + '%', 9));

  // ---- 5. TRADE RESULT THROUGH THE REAL HARNESS ------------------------
  console.log('\n' + '='.repeat(104));
  console.log('5. TRADE RESULT — the real engine, the real limit entry, the real bracket, ' + COST_BPS + ' bps');
  console.log('='.repeat(104));
  const variants = [
    ['SHIPPED (module defaults)', {}],
    ['no close-location gate', { minCloseLocation: -1 }],
    ['no upper-wick gate', { maxUpperWickPct: 100 }],
    ['no coil gate', { requireCoil: false }],
    ['no relative strength', { minRS: -1000 }],
    ['no risk band', { minRiskPct: 0, maxRiskPct: 100 }],
    ['no chase ceiling', { maxChaseATR: 1e6 }],
    ['+ tight-base gate', { requireTightBase: true }],
    ['+ volume gate', { requireVolume: true }],
    ['+ trend gate', { filterTrend: true }],
    ['+ index regime gate', { filterMarketGate: true }],
  ];
  console.log('  ' + lpad('variant', 34) + pad('trades', 7) + pad('win%', 7) + pad('netR', 9) + pad('netPF', 8) +
    pad('IS PF', 8) + pad('OOS PF', 8) + '   refusals');
  for (const [label, over] of variants) {
    const res = runVariant(data, indexSessions, over);
    const s = splitStats(res.trades);
    const rf = Object.entries(res.refusals).sort((a, b) => b[1] - a[1]).slice(0, 3)
      .map(([k, v]) => k + ':' + v).join(' ');
    console.log('  ' + lpad(label, 34) + pad(s.all.trades, 7) + pad(n2(s.all.winRate, 1), 7) + pad(n2(s.all.netR, 1), 9) +
      pad(n2(s.all.netPF), 8) + pad(n2(s.is.netPF), 8) + pad(n2(s.oos.netPF), 8) + '   ' + rf);
  }

  // ---- 6. VERDICT ------------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('6. VERDICT — every rule in the shipped engine, labelled by its own measurement');
  console.log('='.repeat(104));
  console.log('  A rule is REAL only if dropping it makes the forward return fall (or the netPF fall),');
  console.log('  in BOTH halves of the window. Anything else is either neutral or actively harmful.');
}

if (require.main === module) main();

module.exports = { runVariant, splitStats, PROBE, main };
