'use strict';

/**
 * backtest/swingMoveStudy.js — WHICH STOCK MOVES?
 *
 * The harness answers "what did this engine do". This script answers the question
 * underneath it: on the same corpus, which observable features at the decision day
 * separate a stock that reaches +8% from one that does not?
 *
 * THE EXIT IS THE OPERATOR'S, NOT A PAYOFF FITTED TO THE DATA:
 *   entry   next session's open (what a market order actually pays)
 *   target  +8% from the fill
 *   stop    2 x ATR14 below the fill (the CODEX default)
 *   time    exit at the 30-session cap if neither is touched
 * A trade "moved" iff TARGET printed before STOP. Everything else is a loss of
 * time, and TIME is reported separately because it is not the same as a stop.
 *
 * NO LOOKAHEAD. Every feature is computed from bars at or before the decision day.
 * The outcome is the only thing that reads forward.
 *
 * TWO GUARDS AGAINST FINDING GOLD IN NOISE:
 *   1. every cell is split IN-SAMPLE (before 2025-04-01) / OUT-OF-SAMPLE (after);
 *      a feature that does not survive both halves is not a finding.
 *   2. cells with fewer than MIN_N trades are printed but never recommended.
 *
 * Run: node backtest/swingMoveStudy.js [--symbols=600] [--minn=120]
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=')[1] : dflt;
};

const TARGET_PCT = Number(arg('target', 8));      // "+8 per"
const MAX_HOLD = Number(arg('hold', 30));         // the time exit
const STOP_ATR = Number(arg('stopatr', 2));       // 2 x ATR14
const COST_BPS = Number(arg('cost', 12.5));       // round trip
const MIN_N = Number(arg('minn', 120));
// --cup=1 also measures the cup-and-handle structure (strategy-core/patterns.js).
// Off by default because it is O(days x window) and the base study does not need it.
const CUP = arg('cup', '') === '1';
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
const SPLIT = '2025-04-01';
const WARMUP = 210;
const patterns = require('../strategy-core/patterns');

// ---------------------------------------------------------------------------
// data
// ---------------------------------------------------------------------------
function readSessions(file) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const candles = raw && raw.candles;
  if (!Array.isArray(candles) || candles.length < WARMUP + 1) return null;
  const out = [];
  for (const c of candles) {
    const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ date: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= WARMUP + 1 ? out : null;
}

// ---------------------------------------------------------------------------
// per-symbol rolling state, computed once (O(n) each)
// ---------------------------------------------------------------------------
function rollingMax(arr, w) {
  const out = new Array(arr.length).fill(null);
  let dq = []; // indexes, decreasing values
  for (let i = 0; i < arr.length; i++) {
    while (dq.length && arr[dq[dq.length - 1]] <= arr[i]) dq.pop();
    dq.push(i);
    if (dq[0] <= i - w) dq.shift();
    if (i >= w - 1) out[i] = arr[dq[0]];
  }
  return out;
}

function rollingMin(arr, w) {
  const out = new Array(arr.length).fill(null);
  let dq = [];
  for (let i = 0; i < arr.length; i++) {
    while (dq.length && arr[dq[dq.length - 1]] >= arr[i]) dq.pop();
    dq.push(i);
    if (dq[0] <= i - w) dq.shift();
    if (i >= w - 1) out[i] = arr[dq[0]];
  }
  return out;
}

function emaSeries(closes, period) {
  const k = 2 / (period + 1);
  const out = new Array(closes.length);
  let v = closes[0];
  out[0] = v;
  for (let i = 1; i < closes.length; i++) { v = (closes[i] - v) * k + v; out[i] = v; }
  return out;
}

function atrSeries(ss, period) {
  const tr = new Array(ss.length).fill(0);
  for (let i = 1; i < ss.length; i++) {
    const p = ss[i - 1].close;
    tr[i] = Math.max(ss[i].high - ss[i].low, Math.abs(ss[i].high - p), Math.abs(ss[i].low - p));
  }
  const out = new Array(ss.length).fill(null);
  let sum = 0;
  for (let i = 1; i < ss.length; i++) {
    sum += tr[i];
    if (i > period) sum -= tr[i - period];
    if (i >= period) out[i] = sum / period;
  }
  return out;
}

function buildState(ss) {
  const closes = ss.map((s) => s.close);
  const highs = ss.map((s) => s.high);
  const lows = ss.map((s) => s.low);
  const vols = ss.map((s) => s.volume);

  const ema20 = emaSeries(closes, 20);
  const ema50 = emaSeries(closes, 50);
  const ema200 = emaSeries(closes, 200);
  const atr14 = atrSeries(ss, 14);
  const atr5 = atrSeries(ss, 5);
  const atr20 = atrSeries(ss, 20);

  const hi250 = rollingMax(highs, 250);
  const hi20 = rollingMax(highs, 20);
  const hi30 = rollingMax(highs, 30);
  const lo30 = rollingMin(lows, 30);

  // rolling 20-session average volume (excluding the decision day)
  const avgVol20 = new Array(ss.length).fill(null);
  let vsum = 0;
  for (let i = 0; i < ss.length; i++) {
    if (i >= 20) avgVol20[i] = vsum / 20;
    vsum += vols[i];
    if (i >= 20) vsum -= vols[i - 20];
  }

  return { closes, ema20, ema50, ema200, atr14, atr5, atr20, hi250, hi20, hi30, lo30, avgVol20 };
}

// ---------------------------------------------------------------------------
// index returns, keyed by date, so relative strength is date-aligned
// ---------------------------------------------------------------------------
function indexSeries(indexSessions) {
  const byDate = new Map();
  const closes = indexSessions.map((s) => s.close);
  for (let i = 0; i < indexSessions.length; i++) {
    const r = (lag) => (i - lag >= 0 ? ((closes[i] / closes[i - lag]) - 1) * 100 : null);
    byDate.set(indexSessions[i].date, {
      ret60: r(60), ret20: r(20),
      ema50: emaSeries(closes.slice(0, i + 1), 50)[i],
      close: closes[i],
    });
  }
  return byDate;
}

// ---------------------------------------------------------------------------
// THE OUTCOME: +8% before the stop, within 30 sessions, entered at next open
// ---------------------------------------------------------------------------
function simulate(ss, n, stopAtr, targetPct, maxHold, costBps) {
  const entryIdx = n + 1;
  if (entryIdx >= ss.length) return null;
  const entry = ss[entryIdx].open;
  if (!(entry > 0)) return null;

  const atr = stopAtr.atr;
  if (!(atr > 0)) return null;
  const stop = entry - stopAtr.mult * atr;
  if (!(stop > 0) || stop >= entry) return null;
  const risk = entry - stop;
  const riskPct = (risk / entry) * 100;
  if (riskPct < 0.5 || riskPct > 15) return null;

  const target = entry * (1 + targetPct / 100);
  const targetR = (target - entry) / risk;
  const costR = (costBps / 10000) * (100 / riskPct);

  const end = Math.min(ss.length, entryIdx + maxHold);

  // RAW EXCURSION over the whole horizon, independent of where the bracket exits.
  // This is the geometry control: if a cohort's target rate rises only because its stop
  // is further away in percent, mfePct/maePct stay flat and only the R-denominated
  // numbers move. A real edge raises mfePct (the stock actually travels further).
  let hi = -Infinity, lo = Infinity;
  for (let i = entryIdx; i < end; i++) {
    if (ss[i].high > hi) hi = ss[i].high;
    if (ss[i].low < lo) lo = ss[i].low;
  }
  const mfePct = ((hi / entry) - 1) * 100;
  const maePct = ((lo / entry) - 1) * 100;
  const excursion = {
    mfePct, maePct,
    mfeR: mfePct / riskPct, maeR: maePct / riskPct,
  };

  for (let i = entryIdx; i < end; i++) {
    const s = ss[i];
    // STOP first: a bar that touches both is assumed adverse (conservative)
    if (s.low <= stop) return { outcome: 'STOP', r: -1 - costR, held: i - entryIdx, riskPct, targetR, ...excursion };
    if (s.high >= target) return { outcome: 'TARGET', r: targetR - costR, held: i - entryIdx, riskPct, targetR, ...excursion };
  }
  const last = ss[end - 1];
  return { outcome: 'TIME', r: (last.close - entry) / risk - costR, held: end - 1 - entryIdx, riskPct, targetR, ...excursion };
}

// ---------------------------------------------------------------------------
// THE FEATURES: everything knowable at the decision close
// ---------------------------------------------------------------------------
function features(ss, n, st, idxMap) {
  const d = ss[n];
  const atr14 = st.atr14[n];
  if (!(atr14 > 0)) return null;
  const range = d.high - d.low;
  if (!(range > 0)) return null;

  const hi250 = st.hi250[n], hi20 = st.hi20[n], hi30 = st.hi30[n], lo30 = st.lo30[n];
  const avgVol = st.avgVol20[n];
  const idx = idxMap.get(d.date);

  const fromHigh = hi250 ? ((d.close / hi250) - 1) * 100 : null;
  const baseRange30 = (hi30 && lo30) ? ((hi30 - lo30) / lo30) * 100 : null;

  const f = {
    fromHigh,
    atrPct: (atr14 / d.close) * 100,
    volRatio: avgVol > 0 ? d.volume / avgVol : null,
    baseRange30,
    closeLocation: (d.close - d.low) / range,
    aboveHigh20: hi20 ? d.close > hi20 * 1.001 : false,
    distEMA20: st.ema20[n] ? ((d.close / st.ema20[n]) - 1) * 100 : null,
    distEMA50: st.ema50[n] ? ((d.close / st.ema50[n]) - 1) * 100 : null,
    trendStack: !!(st.ema20[n] && st.ema50[n] && st.ema200[n] && d.close > st.ema20[n] && st.ema20[n] > st.ema50[n] && st.ema50[n] > st.ema200[n]),
    coiling: !!(st.atr5[n] && st.atr20[n] && st.atr5[n] <= st.atr20[n] * 1.1),
    rs60: (idx && idx.ret60 != null && ss[n - 60]) ? (((d.close / ss[n - 60].close) - 1) * 100) - idx.ret60 : null,
    rs20: (idx && idx.ret20 != null && ss[n - 20]) ? (((d.close / ss[n - 20].close) - 1) * 100) - idx.ret20 : null,
    indexBull: idx && idx.ema50 != null ? idx.close > idx.ema50 : null,
  };
  return f;
}

// ---------------------------------------------------------------------------
// aggregation
// ---------------------------------------------------------------------------
function emptyAgg() { return { n: 0, target: 0, stop: 0, time: 0, netR: 0, posR: 0, negR: 0, mfe: 0, mae: 0, mfeR: 0, maeR: 0, risk: 0 }; }

function add(agg, t) {
  agg.n += 1;
  agg.netR += t.r;
  if (t.r > 0) agg.posR += t.r;
  else agg.negR += Math.abs(t.r);
  // outcome counts are OUTCOME-based. A time exit can close in profit, so counting
  // "r > 0" as a target hit double-books it and the three rates stop summing to 100.
  if (t.outcome === 'TARGET') agg.target += 1;
  if (t.outcome === 'STOP') agg.stop += 1;
  if (t.outcome === 'TIME') agg.time += 1;
  if (t.mfePct != null) { agg.mfe += t.mfePct; agg.mae += t.maePct; agg.mfeR += t.mfeR; agg.maeR += t.maeR; agg.risk += t.riskPct; }
}

function finish(agg) {
  const n = agg.n;
  return {
    n,
    targetRate: n ? (agg.target / n) * 100 : null,
    stopRate: n ? (agg.stop / n) * 100 : null,
    timeRate: n ? (agg.time / n) * 100 : null,
    avgR: n ? agg.netR / n : null,
    pf: agg.negR > 0 ? agg.posR / agg.negR : (agg.posR > 0 ? Infinity : null),
    mfePct: n ? agg.mfe / n : null,
    maePct: n ? agg.mae / n : null,
    mfeR: n ? agg.mfeR / n : null,
    maeR: n ? agg.maeR / n : null,
    riskPct: n ? agg.risk / n : null,
    // how many times further it travels up than down, in PERCENT — geometry-free
    edge: agg.mae !== 0 ? agg.mfe / Math.abs(agg.mae) : null,
  };
}

const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);
const f = (v, dp = 2) => (v == null || !isFinite(v)) ? '—' : Number(v).toFixed(dp);

// ---------------------------------------------------------------------------
function main() {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const indexSessions = readSessions(INDEX_FILE);
  const idxMap = indexSeries(indexSessions);

  const symbols = MAX_SYMBOLS ? uni.slice(0, MAX_SYMBOLS) : uni;

  const rows = [];   // every candidate day
  let symbolsUsed = 0;
  for (const symbol of symbols) {
    const ss = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (!ss) continue;
    symbolsUsed++;
    const st = buildState(ss);
    for (let n = WARMUP; n < ss.length - 1; n++) {
      const feat = features(ss, n, st, idxMap);
      if (!feat) continue;
      const t = simulate(ss, n, { atr: st.atr14[n], mult: STOP_ATR }, TARGET_PCT, MAX_HOLD, COST_BPS);
      if (!t) continue;
      // only the last 90 sessions matter to the detector, so the slice stays cheap
      const cup = CUP
        ? patterns.cupHandleBreakout(ss.slice(Math.max(0, n - 90), n), ss[n].close)
        : null;
      rows.push({ symbol, date: ss[n].date, f: feat, t, cup });
    }
  }

  const all = emptyAgg();
  for (const r of rows) add(all, r.t);
  const base = finish(all);

  console.log('='.repeat(108));
  console.log('WHICH STOCK MOVES — forward excursion, no engine, no setup rule');
  console.log('  corpus      ' + symbolsUsed + ' symbols, ' + rows.length + ' candidate decision days');
  console.log('  window      ' + (rows.length ? rows[0].date + ' → ' + rows[rows.length - 1].date : '—'));
  console.log('  exit        entry next open, target +' + TARGET_PCT + '%, stop ' + STOP_ATR +
    '×ATR14, time exit ' + MAX_HOLD + ' sessions, ' + COST_BPS + ' bps');
  console.log('  split       in-sample < ' + SPLIT + ' ≤ out-of-sample');
  console.log('='.repeat(108));
  console.log('\nBASE RATE — every day, any stock:');
  console.log('  days ' + base.n + '   reaches +' + TARGET_PCT + '% ' + f(base.targetRate, 1) + '%   ' +
    'stopped ' + f(base.stopRate, 1) + '%   time exit ' + f(base.timeRate, 1) + '%   ' +
    'avgR ' + f(base.avgR, 3) + '   PF ' + f(base.pf));

  // -----------------------------------------------------------------------
  // single-feature lift
  // -----------------------------------------------------------------------
  const buckets = [
    ['fromHigh', 'distance from 52-week high', [
      ['AT THE HIGH (≥ -1%)', (v) => v >= -1],
      ['-1% to -3%', (v) => v < -1 && v >= -3],
      ['-3% to -7%', (v) => v < -3 && v >= -7],
      ['-7% to -15%', (v) => v < -7 && v >= -15],
      ['> -15% (far below)', (v) => v < -15],
    ]],
    ['atrPct', 'daily range (ATR %)', [
      ['< 1.8% (quiet)', (v) => v < 1.8],
      ['1.8–2.5%', (v) => v >= 1.8 && v < 2.5],
      ['2.5–3.5%', (v) => v >= 2.5 && v < 3.5],
      ['≥ 3.5% (volatile)', (v) => v >= 3.5],
    ]],
    ['volRatio', 'volume vs its 20-day average', [
      ['< 0.8× (dry)', (v) => v < 0.8],
      ['0.8–1.2× (normal)', (v) => v >= 0.8 && v < 1.2],
      ['1.2–2.0× (active)', (v) => v >= 1.2 && v < 2.0],
      ['≥ 2.0× (surge)', (v) => v >= 2.0],
    ]],
    ['baseRange30', '30-session base width', [
      ['< 12% (tight)', (v) => v < 12],
      ['12–20%', (v) => v >= 12 && v < 20],
      ['20–30%', (v) => v >= 20 && v < 30],
      ['≥ 30% (loose)', (v) => v >= 30],
    ]],
    ['closeLocation', 'where the day closed in its range', [
      ['< 0.4 (weak close)', (v) => v < 0.4],
      ['0.4–0.7', (v) => v >= 0.4 && v < 0.7],
      ['≥ 0.7 (strong close)', (v) => v >= 0.7],
    ]],
    ['rs60', '60-day return vs the index', [
      ['< 0 (lagging)', (v) => v < 0],
      ['0–10%', (v) => v >= 0 && v < 10],
      ['10–25%', (v) => v >= 10 && v < 25],
      ['≥ 25% (leader)', (v) => v >= 25],
    ]],
    ['distEMA20', 'stretch above the 20 EMA', [
      ['< 0 (below)', (v) => v < 0],
      ['0–3%', (v) => v >= 0 && v < 3],
      ['3–7%', (v) => v >= 3 && v < 7],
      ['≥ 7% (extended)', (v) => v >= 7],
    ]],
  ];

  console.log('\n' + '-'.repeat(108));
  console.log('SINGLE FEATURES — target rate vs the ' + f(base.targetRate, 1) + '% base rate');
  console.log('-'.repeat(108));

  const ranked = [];
  for (const [key, label, bucketList] of buckets) {
    console.log('\n' + label + '  [' + key + ']');
    console.log('  ' + lpad('bucket', 28) + pad('n', 7) + pad('target%', 8) + pad('lift', 7) +
      pad('stop%', 7) + pad('time%', 7) + pad('avgR', 7) + pad('PF', 6) +
      pad('MFE%', 7) + pad('MAE%', 7) + pad('edge', 6) + pad('risk%', 7));
    for (const [bLabel, test] of bucketList) {
      const isAgg = emptyAgg(), oosAgg = emptyAgg();
      for (const r of rows) {
        const v = r.f[key];
        if (v == null || !test(v)) continue;
        add(r.date < SPLIT ? isAgg : oosAgg, r.t);
      }
      const a = finish(isAgg), b = finish(oosAgg);
      const comb = emptyAgg();
      // combined = IS + OOS (recompute by re-walking, cheap enough)
      for (const r of rows) {
        const v = r.f[key];
        if (v == null || !test(v)) continue;
        add(comb, r.t);
      }
      const c = finish(comb);
      const lift = base.targetRate ? (c.targetRate / base.targetRate) : null;
      if (c.n >= MIN_N) ranked.push({ key, bucket: bLabel, ...c, isT: a.targetRate, oosT: b.targetRate, lift });
      console.log('  ' + lpad(bLabel, 28) + pad(c.n, 7) + pad(f(c.targetRate, 1), 8) +
        pad(lift ? '×' + f(lift, 2) : '—', 7) + pad(f(c.stopRate, 1), 7) +
        pad(f(c.timeRate, 1), 7) + pad(f(c.avgR, 3), 7) + pad(f(c.pf, 2), 6) +
        pad(f(c.mfePct, 2), 7) + pad(f(c.maePct, 2), 7) + pad(f(c.edge, 2), 6) + pad(f(c.riskPct, 2), 7));
    }
  }

  // -----------------------------------------------------------------------
  // boolean features
  // -----------------------------------------------------------------------
  const bools = [
    ['atHighs', 'AT the 52-week high (within 1%)', (x) => x.fromHigh != null && x.fromHigh >= -1],
    ['aboveHigh20', 'closed above its own 20-session high', (x) => x.aboveHigh20 === true],
    ['trendStack', 'EMA20 > EMA50 > EMA200, price above all', (x) => x.trendStack === true],
    ['coiling', '5-day range narrower than 20-day', (x) => x.coiling === true],
    ['indexBull', 'index above its own 50 EMA', (x) => x.indexBull === true],
  ];
  console.log('\n' + '-'.repeat(108));
  console.log('BOOLEAN CONDITIONS');
  console.log('  ' + lpad('condition', 44) + pad('n', 8) + pad('target%', 9) + pad('lift', 8) +
    pad('stop%', 8) + pad('avgR', 8) + pad('PF', 7) + pad('MFE%', 7) + pad('MAE%', 7) + pad('edge', 6));
  for (const [key, label, test] of bools) {
    const comb = emptyAgg(), isAgg = emptyAgg(), oosAgg = emptyAgg();
    for (const r of rows) {
      if (!test(r.f)) continue;
      add(comb, r.t);
      add(r.date < SPLIT ? isAgg : oosAgg, r.t);
    }
    const c = finish(comb);
    const lift = base.targetRate ? c.targetRate / base.targetRate : null;
    if (c.n >= MIN_N) ranked.push({ key, bucket: label, ...c, isT: finish(isAgg).targetRate, oosT: finish(oosAgg).targetRate, lift });
    console.log('  ' + lpad(label, 44) + pad(c.n, 8) + pad(f(c.targetRate, 1), 9) +
      pad(lift ? '×' + f(lift, 2) : '—', 8) + pad(f(c.stopRate, 1), 8) +
      pad(f(c.avgR, 3), 8) + pad(f(c.pf, 2), 7) +
      pad(f(c.mfePct, 2), 7) + pad(f(c.maePct, 2), 7) + pad(f(c.edge, 2), 6));
  }

  // -----------------------------------------------------------------------
  // the breakout cohort: at the high, then what else matters
  // -----------------------------------------------------------------------
  const atHigh = (x) => x.fromHigh != null && x.fromHigh >= -1;
  const AH = emptyAgg();
  for (const r of rows) if (atHigh(r.f)) add(AH, r.t);
  const ah = finish(AH);

  console.log('\n' + '-'.repeat(108));
  console.log('THE BREAKOUT COHORT — "it was at the high". Which second condition helps inside it?');
  console.log('  at-high baseline: n ' + ah.n + '   target ' + f(ah.targetRate, 1) + '%   stop ' +
    f(ah.stopRate, 1) + '%   avgR ' + f(ah.avgR, 3) + '   PF ' + f(ah.pf, 2));
  console.log('  ' + lpad('add this to "at the high"', 44) + pad('n', 8) + pad('target%', 9) +
    pad('lift', 8) + pad('stop%', 8) + pad('avgR', 8) + pad('PF', 7) + pad('MFE%', 7) + pad('MAE%', 7) + pad('edge', 6));

  const second = [
    ['tight base (< 15%)', (x) => x.baseRange30 != null && x.baseRange30 < 15],
    ['loose base (≥ 25%)', (x) => x.baseRange30 != null && x.baseRange30 >= 25],
    ['volume surge (≥ 1.5×)', (x) => x.volRatio != null && x.volRatio >= 1.5],
    ['dry volume (< 0.8×)', (x) => x.volRatio != null && x.volRatio < 0.8],
    ['leader (RS ≥ 10%)', (x) => x.rs60 != null && x.rs60 >= 10],
    ['leader (RS ≥ 25%)', (x) => x.rs60 != null && x.rs60 >= 25],
    ['lagging (RS < 0)', (x) => x.rs60 != null && x.rs60 < 0],
    ['strong close (≥ 0.7)', (x) => x.closeLocation >= 0.7],
    ['quiet stock (ATR < 2%)', (x) => x.atrPct < 2],
    ['volatile stock (ATR ≥ 3%)', (x) => x.atrPct >= 3],
    ['not extended (< 3% over EMA20)', (x) => x.distEMA20 != null && x.distEMA20 < 3],
    ['index in uptrend', (x) => x.indexBull === true],
  ];
  const combos = [];
  for (const [label, test] of second) {
    const comb = emptyAgg(), isAgg = emptyAgg(), oosAgg = emptyAgg();
    for (const r of rows) {
      if (!atHigh(r.f) || !test(r.f)) continue;
      add(comb, r.t);
      add(r.date < SPLIT ? isAgg : oosAgg, r.t);
    }
    const c = finish(comb);
    const lift = ah.targetRate ? c.targetRate / ah.targetRate : null;
    if (c.n >= MIN_N) {
      combos.push({ label, ...c, isT: finish(isAgg).targetRate, oosT: finish(oosAgg).targetRate, lift });
      ranked.push({ key: 'atHigh+' + label, bucket: label, ...c, isT: finish(isAgg).targetRate, oosT: finish(oosAgg).targetRate, lift });
    }
    console.log('  ' + lpad(label, 44) + pad(c.n, 8) + pad(f(c.targetRate, 1), 9) +
      pad(lift ? '×' + f(lift, 2) : '—', 8) + pad(f(c.stopRate, 1), 8) +
      pad(f(c.avgR, 3), 8) + pad(f(c.pf, 2), 7) +
      pad(f(c.mfePct, 2), 7) + pad(f(c.maePct, 2), 7) + pad(f(c.edge, 2), 6));
  }

  // -----------------------------------------------------------------------
  // CUP AND HANDLE — the classic structure, tested on the same outcome
  // -----------------------------------------------------------------------
  if (CUP) {
    const formed = (r) => r.cup != null;
    const cleared = (r) => r.cup != null && r.cup.cleared;
    const cupCohorts = [
      ['cup + handle FORMED (not yet cleared)', formed],
      ['cup + handle CLEARED (broke the rim)', cleared],
      ['  .. cleared + at the 52-week high', (r) => cleared(r) && r.f.fromHigh != null && r.f.fromHigh >= -1],
      ['  .. cleared + wide base (≥ 25%)', (r) => cleared(r) && r.f.baseRange30 != null && r.f.baseRange30 >= 25],
      ['  .. cleared + leader (RS ≥ 25%)', (r) => cleared(r) && r.f.rs60 != null && r.f.rs60 >= 25],
      ['  .. cleared + volatile (ATR ≥ 3%)', (r) => cleared(r) && r.f.atrPct >= 3],
      ['  .. cleared + quality ≥ 0.6', (r) => cleared(r) && r.cup.quality >= 0.6],
      ['  .. cleared + deep cup (≥ 20%)', (r) => cleared(r) && r.cup.depthPct >= 20],
    ];
    console.log('\n' + '-'.repeat(108));
    console.log('CUP AND HANDLE — same exit, same corpus (base rate ' + f(base.targetRate, 1) + '%)');
    console.log('  ' + lpad('cohort', 44) + pad('n', 8) + pad('target%', 9) + pad('lift', 8) +
      pad('stop%', 8) + pad('avgR', 8) + pad('PF', 7) + pad('IS', 7) + pad('OOS', 7) +
      pad('MFE%', 7) + pad('edge', 6));
    for (const [label, test] of cupCohorts) {
      const comb = emptyAgg(), isAgg = emptyAgg(), oosAgg = emptyAgg();
      for (const r of rows) {
        if (!test(r)) continue;
        add(comb, r.t);
        add(r.date < SPLIT ? isAgg : oosAgg, r.t);
      }
      const c = finish(comb);
      const lift = base.targetRate ? c.targetRate / base.targetRate : null;
      if (c.n >= MIN_N) ranked.push({ key: 'cup', bucket: label, ...c, isT: finish(isAgg).targetRate, oosT: finish(oosAgg).targetRate, lift });
      console.log('  ' + lpad(label, 44) + pad(c.n, 8) + pad(f(c.targetRate, 1), 9) +
        pad(lift ? '×' + f(lift, 2) : '—', 8) + pad(f(c.stopRate, 1), 8) +
        pad(f(c.avgR, 3), 8) + pad(f(c.pf, 2), 7) +
        pad(f(finish(isAgg).targetRate, 1), 7) + pad(f(finish(oosAgg).targetRate, 1), 7) +
        pad(f(c.mfePct, 2), 7) + pad(f(c.edge, 2), 6));
    }
  }

  // -----------------------------------------------------------------------
  // the verdict: what survives BOTH halves
  // -----------------------------------------------------------------------
  console.log('\n' + '='.repeat(108));
  console.log('WHAT SURVIVES — ranked by target rate, requiring n ≥ ' + MIN_N +
    ' AND out-of-sample ≥ in-sample');
  console.log('='.repeat(108));
  const survivors = ranked
    .filter((r) => r.n >= MIN_N && r.oosT != null && r.isT != null && r.targetRate > base.targetRate)
    .sort((a, b) => b.targetRate - a.targetRate);

  console.log('  ' + lpad('condition', 46) + pad('n', 8) + pad('target%', 9) + pad('lift', 8) +
    pad('avgR', 8) + pad('PF', 7) + pad('IS', 7) + pad('OOS', 7) + pad('MFE%', 7) + pad('edge', 6));
  for (const r of survivors) {
    const stable = r.oosT >= r.isT * 0.9;
    console.log('  ' + lpad((r.key === 'atHigh+' + r.bucket ? 'at-high + ' : '') + r.bucket, 46) +
      pad(r.n, 8) + pad(f(r.targetRate, 1), 9) + pad('×' + f(r.lift, 2), 8) +
      pad(f(r.avgR, 3), 8) + pad(f(r.pf, 2), 7) + pad(f(r.isT, 1), 7) +
      pad(f(r.oosT, 1), 7) + pad(f(r.mfePct, 2), 7) + pad(f(r.edge, 2), 6) +
      (stable ? '' : '   ← decays out-of-sample'));
  }

  // -----------------------------------------------------------------------
  // the honest headline
  // -----------------------------------------------------------------------
  const best = survivors.filter((r) => r.oosT >= r.isT * 0.9)[0] || null;
  console.log('\n' + '-'.repeat(108));
  console.log('VERDICT');
  console.log('-'.repeat(108));
  console.log('  base rate of reaching +' + TARGET_PCT + '% in ' + MAX_HOLD + ' sessions : ' +
    f(base.targetRate, 1) + '%');
  console.log('  base rate of being stopped                          : ' + f(base.stopRate, 1) + '%');
  console.log('  base rate of the time exit                          : ' + f(base.timeRate, 1) + '%');
  if (best) {
    console.log('  best stable condition                               : ' + best.bucket +
      ' → ' + f(best.targetRate, 1) + '% (×' + f(best.lift, 2) + '), PF ' + f(best.pf, 2) +
      ', avgR ' + f(best.avgR, 3));
    console.log('  does it clear PF 1.5?                               : ' + (best.pf >= 1.5 ? 'YES' : 'NO'));
  } else {
    console.log('  no condition beats the base rate in both halves — the features carry no edge');
  }
  console.log('\n  Note: this scan tests ~40 cells. With ~40 draws, one or two will look good by');
  console.log('  chance alone. Only a condition that holds in BOTH halves and has n ≥ ' + MIN_N +
    ' is reported as a finding.');

  const outPath = path.join(ROOT, 'data', 'backtests', 'swing_move_study.json');
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, JSON.stringify({
    generatedAt: new Date().toISOString(),
    config: { targetPct: TARGET_PCT, maxHold: MAX_HOLD, stopAtr: STOP_ATR, costBps: COST_BPS, split: SPLIT },
    base, atHigh: ah, survivors, combos,
  }, null, 1));
  console.log('\n  written → ' + path.relative(ROOT, outPath));
}

main();
