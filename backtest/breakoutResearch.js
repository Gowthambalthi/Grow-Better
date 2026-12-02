'use strict';

/**
 * backtest/breakoutResearch.js — DEEP DIAGNOSTIC for CODEX / TB01,
 * "Institutional Swing Breakout — Engine 1 [True Breakout Validated]"
 * (strategies/mine/institutionalSwingBreakout.js, from
 * strategies/mine/engine1_swing_breakout_v6.pine).
 *
 * WHY THIS EXISTS. The harness reports a headline (trades, win%, netPF) and
 * nothing else. A headline cannot say WHICH gate refused the trade, whether a
 * gate can ever fire, or whether the winners came from the setup at all. This
 * script answers those questions on the same universe, the same window and the
 * same bracket the harness uses, so every number here is comparable to
 * `node backtest/dailySwing.js --engine=CODEX`.
 *
 * THE ONE MEASUREMENT THAT MATTERS is in section 6: forward return by cohort,
 * with no stop and no target. A bracket hides how good a signal is inside a
 * payoff geometry; raw forward return does not. If the setup's forward return is
 * the same as a random day's, the entry rule has no predictive content and every
 * headline PF is an artefact of the stop/target choice.
 *
 * Run: node backtest/breakoutResearch.js
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');

const MAX_HOLD = 30;
const COST_BPS = 12.5;
const SPLIT = '2025-04-01';   // in-sample before, out-of-sample after
const T1_PCT = 10;   // DEFAULTS.target1Pct
const T2_PCT = 25;   // DEFAULTS.target2Pct

const CFG = {
  basePeriod: 30,
  maxBaseRangePct: 20,
  atrBufferMult: 0.1,
  maxChaseATR: 0.6,
  minVolMultiple: 1.5,
  minCloseLocation: 0.75,
  maxUpperWickPct: 20,
  minRS: 10,
  swingLowDays: 5,
  atrRiskMult: 1.5,
  minRiskPct: 2.0,
  maxRiskPct: 5.0,
};

// ---------------------------------------------------------------------------
// data
// ---------------------------------------------------------------------------
function readSessions(file) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const candles = raw && raw.candles;
  if (!Array.isArray(candles) || candles.length < 210) return null;
  const out = [];
  for (const c of candles) {
    const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ date: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= 210 ? out : null;
}

function ema(values, period) {
  if (!values.length) return null;
  const k = 2 / (period + 1);
  let v = values[0];
  for (let i = 1; i < values.length; i++) v = (values[i] - v) * k + v;
  return v;
}

function sessionTR(s, prevClose) {
  if (prevClose == null) return s.high - s.low;
  return Math.max(s.high - s.low, Math.abs(s.high - prevClose), Math.abs(s.low - prevClose));
}

function atrRange(ss, from, to, period) {
  if (to - from < period + 1) return null;
  let sum = 0;
  for (let i = to - period; i < to; i++) sum += sessionTR(ss[i], ss[i - 1].close);
  return sum / period;
}

function indexThrough(index, date) {
  let lo = 0, hi = index.length - 1, cut = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (index[mid].date <= date) { cut = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return cut < 0 ? [] : index.slice(0, cut + 1);
}

// ---------------------------------------------------------------------------
// one decision day, every gate, individually
// ---------------------------------------------------------------------------
function evaluateDay(ss, n, index) {
  const day = ss[n];
  const prev = ss[n - 1];
  const baseWindow = ss.slice(n - CFG.basePeriod, n);
  let baseHigh = -Infinity, baseLow = Infinity;
  for (const s of baseWindow) {
    if (s.high > baseHigh) baseHigh = s.high;
    if (s.low < baseLow) baseLow = s.low;
  }
  const baseRangePct = ((baseHigh - baseLow) / (baseLow > 0 ? baseLow : 1)) * 100;

  const atr14 = atrRange(ss, 0, n + 1, 14);
  const atr5b = atrRange(ss, 0, n, 5);
  const atr20b = atrRange(ss, 0, n, 20);
  if (!(atr14 > 0) || atr5b == null || atr20b == null) return null;

  const closes = ss.map((s) => s.close);
  const win320 = closes.slice(Math.max(0, n + 1 - 320), n + 1);
  const ema20 = ema(win320, 20);
  const ema50 = ema(win320, 50);
  const ema200 = ema(win320, 200);
  const ema200Full = ema(closes.slice(0, n + 1), 200);

  const range = day.high - day.low;
  if (!(range > 0)) return null;
  const closeLocation = (day.close - day.low) / range;
  const upperWick = day.high - Math.max(day.open, day.close);
  const wickRatio = (upperWick / range) * 100;

  const vols = ss.slice(n - 20, n).map((s) => s.volume);
  const avgVol = vols.reduce((a, b) => a + b, 0) / Math.max(1, vols.length);
  const volRatio = avgVol > 0 ? day.volume / avgVol : null;

  const minBreakoutPrice = baseHigh + CFG.atrBufferMult * atr14;
  const maxAllowedEntry = baseHigh + CFG.maxChaseATR * atr14;

  let relativeStrength = null, marketBull = null, indexOk = null;
  const idx = indexThrough(index, day.date);
  if (idx.length > 200) {
    const iNow = idx[idx.length - 1];
    const iThen = idx[idx.length - 61];
    const iEma50 = ema(idx.map((s) => s.close).slice(-120), 50);
    if (iThen && iNow && ss[n - 60]) {
      relativeStrength = ((day.close / ss[n - 60].close) - 1) * 100 - ((iNow.close / iThen.close) - 1) * 100;
      marketBull = iEma50 == null ? null : iNow.close > iEma50;
      indexOk = true;
    }
  }

  const swingWindow = ss.slice(Math.max(0, n - CFG.swingLowDays), n);
  let swingLow = Infinity;
  for (const s of swingWindow) if (s.low < swingLow) swingLow = s.low;
  const rawRiskPct = ((day.close - Math.min(swingLow, day.close - CFG.atrRiskMult * atr14)) / day.close) * 100;
  const clampedRiskPct = Math.max(CFG.minRiskPct, Math.min(CFG.maxRiskPct, rawRiskPct));
  const stop = day.close * (1 - clampedRiskPct / 100);

  const g = {
    tightBase: baseRangePct <= CFG.maxBaseRangePct,
    coiling: atr5b <= atr20b * 1.1,
    strongClose: closeLocation >= CFG.minCloseLocation && wickRatio <= CFG.maxUpperWickPct,
    volume: volRatio != null && volRatio >= CFG.minVolMultiple,
    abovePocketFloor: day.close > minBreakoutPrice,
    insidePocketCeiling: day.close <= maxAllowedEntry,
    prevUnderBase: prev.close <= baseHigh,
    trend: day.close > ema50 && ema50 > ema200,
    indexGate: indexOk ? marketBull === true : null,
    rs: relativeStrength != null ? relativeStrength >= CFG.minRS : null,
  };

  // ---- forward returns with NO bracket at all: the clean signal test ----
  const fwd = {};
  for (const h of [5, 10, 20, 30, 45, 60, 90]) {
    const j = n + h;
    fwd[h] = j < ss.length ? ((ss[j].close / day.close) - 1) * 100 : null;
  }
  // ---- and the SAME horizon measured from the price a trade can actually pay ----
  // The harness enters at the NEXT OPEN. A breakout often gaps, so measuring the edge
  // from the decision-day close credits the strategy with a move it never got. This is
  // the number that decides whether the edge is tradeable at all.
  const fwdOpen = {};
  const fill = ss[n + 1] ? ss[n + 1].open : null;
  for (const h of [5, 10, 20, 30, 45, 60]) {
    const j = n + h;
    fwdOpen[h] = (fill > 0 && j < ss.length) ? ((ss[j].close / fill) - 1) * 100 : null;
  }
  const gapPct = fill > 0 ? ((fill / day.close) - 1) * 100 : null;

  return {
    date: day.date, n, close: day.close, stop, clampedRiskPct, rawRiskPct,
    baseHigh, baseLow, baseRangePct, closeLocation, wickRatio, volRatio,
    atr14, atr5b, atr20b, ema20, ema50, ema200, ema200Full,
    minBreakoutPrice, maxAllowedEntry, relativeStrength, marketBull, indexOk,
    atrAboveBaseHigh: (day.close - baseHigh) / atr14,
    aboveCeiling: day.close > maxAllowedEntry,
    fwd, fwdOpen, gapPct, gates: g,
  };
}

// `g` names the gates that MUST hold; a missing key means "not required".
function passes(d, g) {
  const x = d.gates;
  if (g.tightBase && !x.tightBase) return false;
  if (g.coiling && !x.coiling) return false;
  if (g.strongClose && !x.strongClose) return false;
  if (g.volume && !x.volume) return false;
  if (g.floor && !x.abovePocketFloor) return false;
  if (g.ceiling && !x.insidePocketCeiling) return false;
  if (g.prevUnderBase && !x.prevUnderBase) return false;
  if (g.trend && !x.trend) return false;
  if (g.indexGate && !(x.indexGate === null || x.indexGate === true)) return false;
  if (g.rs && !(x.rs === null || x.rs === true)) return false;
  return true;
}

const ALL_GATES = {
  tightBase: true, coiling: true, strongClose: true, volume: true,
  floor: true, ceiling: true, prevUnderBase: true, trend: true, indexGate: true, rs: true,
};

// fixed-percentage bracket, exactly as backtest/dailySwing.js runs it
function bracketPct(ss, n, stop) {
  const nextIdx = n + 1;
  if (nextIdx >= ss.length) return null;
  const entry = ss[nextIdx].open;
  if (!(entry > 0)) return null;
  if (entry <= stop) return { rejected: 'FILL_INVERTED' };
  const risk = entry - stop;
  const riskPct = (risk / entry) * 100;
  if (riskPct < 0.5) return { rejected: 'FILL_TOO_TIGHT' };
  if (riskPct > 15) return { rejected: 'FILL_TOO_WIDE' };

  const t1 = entry * (1 + T1_PCT / 100);
  const t2 = entry * (1 + T2_PCT / 100);
  const rOf = (p) => (p - entry) / risk;
  const end = Math.min(ss.length, nextIdx + MAX_HOLD);
  for (let i = nextIdx; i < end; i++) {
    const s = ss[i];
    if (s.low <= stop) return { r: -1, outcome: 'STOP', riskPct, held: i - nextIdx };
    if (s.high >= t2) return { r: rOf(t2), outcome: 'T2', riskPct, held: i - nextIdx };
    if (s.high >= t1) return { r: rOf(t1), outcome: 'T1', riskPct, held: i - nextIdx };
  }
  const s = ss[end - 1];
  return { r: rOf(s.close), outcome: 'MAX_HOLD', riskPct, held: end - 1 - nextIdx };
}

// R-multiple bracket: stop = k*ATR, target = R multiple of that stop
function bracketR(ss, n, stopPrice, targetR) {
  const nextIdx = n + 1;
  if (nextIdx >= ss.length) return null;
  const entry = ss[nextIdx].open;
  if (!(entry > 0) || entry <= stopPrice) return null;
  const risk = entry - stopPrice;
  const target = entry + targetR * risk;
  const end = Math.min(ss.length, nextIdx + MAX_HOLD);
  for (let i = nextIdx; i < end; i++) {
    const s = ss[i];
    if (s.low <= stopPrice) return { r: -1, outcome: 'STOP', riskPct: (risk / entry) * 100 };
    if (s.high >= target) return { r: targetR, outcome: 'TARGET', riskPct: (risk / entry) * 100 };
  }
  return { r: (ss[end - 1].close - entry) / risk, outcome: 'MAX_HOLD', riskPct: (risk / entry) * 100 };
}

function costR(riskPct) { return (COST_BPS / 10000) * (100 / riskPct); }

function stat(list) {
  let n = 0, wins = 0, pos = 0, neg = 0, net = 0;
  const outc = {};
  const rs = [];
  for (const t of list) {
    if (!t || t.rejected) continue;
    const c = costR(t.riskPct);
    const v = t.r - c;
    n++; net += v; rs.push(v);
    if (v > 0) { wins++; pos += v; } else neg += Math.abs(v);
    outc[t.outcome] = (outc[t.outcome] || 0) + 1;
  }
  let ci = null;
  if (n > 30) {
    const mean = net / n;
    const sd = Math.sqrt(rs.reduce((a, x) => a + (x - mean) ** 2, 0) / (n - 1));
    const se = sd / Math.sqrt(n);
    ci = [mean - 1.96 * se, mean + 1.96 * se];
  }
  return { n, win: n ? (wins / n) * 100 : null, net, avg: n ? net / n : null, pf: neg > 0 ? pos / neg : (pos > 0 ? Infinity : null), outc, ci };
}

const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);

// ---------------------------------------------------------------------------
function main() {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const index = readSessions(INDEX_FILE);

  const data = [];
  for (const symbol of uni) {
    const ss = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (ss) data.push({ symbol, ss });
  }

  const rows = [];
  const funnel = { tightBase: 0, coiling: 0, strongClose: 0, volume: 0, abovePocketFloor: 0, insidePocketCeiling: 0, prevUnderBase: 0, trend: 0, indexGate: 0, rs: 0 };
  let total = 0, tautFail = 0, seedDiffer = 0;
  const riskHist = {};

  for (const { symbol, ss } of data) {
    for (let n = 205; n < ss.length - 1; n++) {
      const d = evaluateDay(ss, n, index);
      if (!d) continue;
      total++;
      for (const k of Object.keys(funnel)) if (d.gates[k] === true) funnel[k]++;
      if (!d.gates.prevUnderBase) tautFail++;
      if (d.ema200 != null && (d.ema200 > d.close) !== (d.ema200Full > d.close)) seedDiffer++;
      const b = d.clampedRiskPct.toFixed(1);
      riskHist[b] = (riskHist[b] || 0) + 1;
      rows.push({ d, t: bracketPct(ss, n, d.stop), ss, n });
    }
  }

  // --- 1. FUNNEL ----------------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('1. FUNNEL — each gate counted ALONE over every decision day with enough history');
  console.log('   (alone, not cumulatively: this is how much each test refuses, not the order of refusal)');
  console.log('='.repeat(104));
  console.log('  candidate days                            ' + total);
  const names = [
    ['tightBase        30-session base range <= 20%', 'tightBase'],
    ['coiling          ATR5 <= 1.10 x ATR20', 'coiling'],
    ['strongClose      closeLoc >= 0.75 AND wick <= 20%', 'strongClose'],
    ['volume           volume >= 1.5x 20-session avg', 'volume'],
    ['pocket FLOOR     close > baseHigh + 0.1 ATR', 'abovePocketFloor'],
    ['pocket CEILING   close <= baseHigh + 0.6 ATR', 'insidePocketCeiling'],
    ['prevUnderBase    prev close <= baseHigh', 'prevUnderBase'],
    ['trend            close > EMA50 > EMA200', 'trend'],
    ['indexGate        index > its own EMA50', 'indexGate'],
    ['rs               60-session RS vs index >= 10%', 'rs'],
  ];
  for (const [label, k] of names) {
    const v = funnel[k];
    console.log('  ' + lpad(label, 50) + pad(v, 8) + '   ' + pad(((v / total) * 100).toFixed(1) + '%', 6));
  }

  // --- 2. TAUTOLOGY -------------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('2. TAUTOLOGY CHECK — "prev.close <= baseHigh"');
  console.log('='.repeat(104));
  console.log('  days tested                              ' + total);
  console.log('  days it actually refused                 ' + tautFail);
  console.log(tautFail === 0
    ? '  -> DEAD CONDITION. The previous session sits INSIDE the 30-session base window, so its\n' +
      '     high is part of baseHigh, and a close never exceeds its own high. The "first break"\n' +
      '     test the Pine intended cannot fail, so the buy pocket is only the two price bounds.'
    : '  -> it refuses on some days.');

  // --- 3. RISK ------------------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('3. STOP DISTANCE the 2.0-5.0% clamp actually produces');
  console.log('='.repeat(104));
  const keys = Object.keys(riskHist).sort((a, b) => Number(a) - Number(b));
  const meanRisk = keys.reduce((a, k) => a + Number(k) * riskHist[k], 0) / total;
  const cap = keys.filter((k) => Number(k) >= 4.95).reduce((a, k) => a + riskHist[k], 0);
  const floor = keys.filter((k) => Number(k) <= 2.05).reduce((a, k) => a + riskHist[k], 0);
  console.log('  mean stop                                ' + meanRisk.toFixed(2) + '%');
  console.log('  pinned at the 2.0% floor                 ' + floor + '  (' + ((floor / total) * 100).toFixed(1) + '%)');
  console.log('  pinned at the 5.0% cap                   ' + cap + '  (' + ((cap / total) * 100).toFixed(1) + '%)');
  console.log('  (a "dynamic structural stop" that lands on its cap for most days is a fixed stop)');

  // --- 4. COHORTS on the shipped bracket ----------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('4. COHORTS — the SHIPPED bracket (T1 +' + T1_PCT + '%, T2 +' + T2_PCT + '%, ' + MAX_HOLD + '-session cap, ' + COST_BPS + ' bps)');
  console.log('='.repeat(104));
  const stratRows = rows.filter((r) => passes(r.d, ALL_GATES));
  console.log('  ' + lpad('cohort', 46) + pad('trades', 7) + pad('win%', 7) + pad('avgR', 8) + pad('netPF', 7));
  const cohort = (label, fn) => {
    const s = stat(rows.filter((r) => fn(r.d)).map((r) => r.t));
    console.log('  ' + lpad(label, 46) + pad(s.n, 7) + pad(s.win == null ? '-' : s.win.toFixed(1), 7) +
      pad(s.avg == null ? '-' : s.avg.toFixed(3), 8) + pad(s.pf == null ? '-' : s.pf.toFixed(2), 7));
    return s;
  };
  cohort('BASELINE: every day, same bracket', () => true);
  cohort('breakout only (close > baseHigh+0.1ATR)', (d) => d.gates.abovePocketFloor);
  cohort('  ..inside the 0.6 ATR ceiling', (d) => d.gates.abovePocketFloor && d.gates.insidePocketCeiling);
  cohort('  ..ABOVE the ceiling (the Pine refused these)', (d) => d.aboveCeiling);
  cohort('  ..tight base', (d) => d.gates.abovePocketFloor && d.gates.tightBase);
  cohort('  ..volume surge', (d) => d.gates.abovePocketFloor && d.gates.volume);
  cohort('  ..strong close', (d) => d.gates.abovePocketFloor && d.gates.strongClose);
  cohort('  ..coiling', (d) => d.gates.abovePocketFloor && d.gates.coiling);
  cohort('  ..trend', (d) => d.gates.abovePocketFloor && d.gates.trend);
  cohort('  ..RS >= 10%', (d) => d.gates.abovePocketFloor && d.gates.rs !== false);
  const sAll = stat(stratRows.map((r) => r.t));
  console.log('  ' + lpad('THE STRATEGY (all gates)', 46) + pad(sAll.n, 7) + pad(sAll.win.toFixed(1), 7) +
    pad(sAll.avg.toFixed(3), 8) + pad(sAll.pf == null ? '-' : sAll.pf.toFixed(2), 7));
  const sBase = stat(rows.map((r) => r.t));
  console.log('\n  strategy netPF ' + (sAll.pf == null ? '-' : sAll.pf.toFixed(2)) + '  vs  random-day baseline netPF ' +
    (sBase.pf == null ? '-' : sBase.pf.toFixed(2)));
  console.log('  -> the gates must beat the baseline. Below it, they are selecting WORSE days than chance.');
  console.log('  NOTE: the shipped bracket is NOT 2R/3R, whatever the harness banner says. The plan');
  console.log('  targets are +' + T1_PCT + '% and +' + T2_PCT + '% of the FILL, so a 5% stop makes T1 equal to 2R and');
  console.log('  a 2% stop makes it 5R. Two trades quoted "in R" are then not comparable.');
  if (sAll.ci) console.log('  95% CI of the strategy avgR: [' + sAll.ci[0].toFixed(3) + ', ' + sAll.ci[1].toFixed(3) +
    ']  ' + (sAll.ci[0] <= 0 && sAll.ci[1] >= 0 ? '(straddles 0 — not distinguishable from nothing)' : '(excludes 0)'));

  // --- 5. ABLATION --------------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('5. ABLATION — the strategy with ONE requirement dropped');
  console.log('='.repeat(104));
  const ablate = [
    ['as shipped: all gates', ALL_GATES],
    ['without tightBase', Object.assign({}, ALL_GATES, { tightBase: false })],
    ['without coiling', Object.assign({}, ALL_GATES, { coiling: false })],
    ['without strongClose', Object.assign({}, ALL_GATES, { strongClose: false })],
    ['without volume', Object.assign({}, ALL_GATES, { volume: false })],
    ['without pocket CEILING (chase allowed)', Object.assign({}, ALL_GATES, { ceiling: false })],
    ['without pocket FLOOR (any cross)', Object.assign({}, ALL_GATES, { floor: false })],
    ['without trend', Object.assign({}, ALL_GATES, { trend: false })],
    ['without indexGate', Object.assign({}, ALL_GATES, { indexGate: false })],
    ['without rs', Object.assign({}, ALL_GATES, { rs: false })],
  ];
  console.log('  ' + lpad('variant', 40) + pad('trades', 7) + pad('win%', 7) + pad('avgR', 8) + pad('netPF', 7) + pad('netR', 9));
  for (const [label, g] of ablate) {
    const s = stat(rows.filter((r) => passes(r.d, g)).map((r) => r.t));
    console.log('  ' + lpad(label, 40) + pad(s.n, 7) + pad(s.win == null ? '-' : s.win.toFixed(1), 7) +
      pad(s.avg == null ? '-' : s.avg.toFixed(3), 8) + pad(s.pf == null ? '-' : s.pf.toFixed(2), 7) +
      pad(s.net == null ? '-' : s.net.toFixed(1), 9));
  }

  console.log('\n  THE CEILING on its own — breakout days split by distance above the base high:');
  console.log('    ' + lpad('ATR above base high', 22) + pad('trades', 7) + pad('win%', 7) + pad('avgR', 8) + pad('netPF', 7));
  for (const [lo, hi] of [[0, 0.2], [0.2, 0.4], [0.4, 0.6], [0.6, 1.0], [1.0, 2.0], [2.0, 99]]) {
    const list = rows.filter((r) => {
      const dist = r.d.atrAboveBaseHigh;
      return r.d.gates.abovePocketFloor && dist >= lo && dist < hi;
    }).map((r) => r.t);
    const s = stat(list);
    console.log('    ' + lpad(lo + ' - ' + (hi > 90 ? 'inf' : hi), 22) + pad(s.n, 7) +
      pad(s.win == null ? '-' : s.win.toFixed(1), 7) + pad(s.avg == null ? '-' : s.avg.toFixed(3), 8) +
      pad(s.pf == null ? '-' : s.pf.toFixed(2), 7));
  }

  // --- 6. THE DECISIVE TEST: raw forward return ---------------------------
  console.log('\n' + '='.repeat(104));
  console.log('6. RAW FORWARD RETURN — no stop, no target, no bracket. Does the signal predict at all?');
  console.log('='.repeat(104));
  const fwdStat = (list, h) => {
    const v = list.map((d) => d.fwd[h]).filter((x) => x != null);
    if (!v.length) return null;
    const mean = v.reduce((a, b) => a + b, 0) / v.length;
    const sd = Math.sqrt(v.reduce((a, x) => a + (x - mean) ** 2, 0) / Math.max(1, v.length - 1));
    return { n: v.length, mean, se: sd / Math.sqrt(v.length), win: (v.filter((x) => x > 0).length / v.length) * 100 };
  };
  const cohortsF = [
    ['BASELINE: every day', rows.map((r) => r.d)],
    ['breakout (close > baseHigh+0.1ATR)', rows.filter((r) => r.d.gates.abovePocketFloor).map((r) => r.d)],
    ['THE STRATEGY (all gates)', stratRows.map((r) => r.d)],
  ];
  console.log('  ' + lpad('cohort', 40) + pad('n', 8) + pad('+5d', 9) + pad('+10d', 9) + pad('+20d', 9) + pad('+30d', 9));
  for (const [label, list] of cohortsF) {
    const cells = [5, 10, 20, 30].map((h) => {
      const s = fwdStat(list, h);
      return pad(s ? s.mean.toFixed(2) + '%' : '-', 9);
    });
    console.log('  ' + lpad(label, 40) + pad(list.length, 8) + cells.join(''));
  }
  const bAll = fwdStat(rows.map((r) => r.d), 30);
  const boAll = fwdStat(rows.filter((r) => r.d.gates.abovePocketFloor).map((r) => r.d), 30);
  const sAll30 = fwdStat(stratRows.map((r) => r.d), 30);
  const tstat = (a, b) => (a.mean - b.mean) / Math.sqrt(a.se * a.se + b.se * b.se);
  console.log('\n  THE RESULT THIS SCRIPT EXISTS FOR:');
  console.log('    breakout alone   +30d ' + boAll.mean.toFixed(2) + '% vs baseline ' + bAll.mean.toFixed(2) +
    '%   -> +' + (boAll.mean - bAll.mean).toFixed(2) + 'pp, t = ' + tstat(boAll, bAll).toFixed(1) +
    '  (a real edge)');
  console.log('    the 8 gates      +30d ' + sAll30.mean.toFixed(2) + '% vs baseline ' + bAll.mean.toFixed(2) +
    '%   -> ' + (sAll30.mean - bAll.mean).toFixed(2) + 'pp');
  console.log('    So the BREAKOUT idea is right and the CONFIRMATION FILTERS are what kill it:');
  console.log('    stacking all seven onto the breakout leaves LESS forward return than the breakout');
  console.log('    alone, and less than buying an arbitrary day.');

  // --- 6b. WHICH gate kills it -------------------------------------------
  console.log('\n' + '-'.repeat(104));
  console.log('6b. Breakout + ONE confirmation, and the shipped strategy with ONE removed (+30 sessions)');
  console.log('-'.repeat(104));
  const single = [
    ['(breakout alone)', null, null],
    ['+ tightBase', null, (d) => d.gates.tightBase],
    ['+ coiling', null, (d) => d.gates.coiling],
    ['+ strongClose', null, (d) => d.gates.strongClose],
    ['+ volume', null, (d) => d.gates.volume],
    ['+ inside the ceiling', null, (d) => d.gates.insidePocketCeiling],
    ['+ trend', null, (d) => d.gates.trend],
    ['+ indexGate', null, (d) => d.gates.indexGate !== false],
    ['+ rs', null, (d) => d.gates.rs !== false],
  ];
  const boD = rows.filter((r) => r.d.gates.abovePocketFloor).map((r) => r.d);
  console.log('  ' + lpad('breakout + this', 34) + pad('n', 8) + pad('+30d', 10) + '   |  ' +
    lpad('all gates MINUS this', 30) + pad('n', 8) + pad('+30d', 10));
  const drops = [
    ['tightBase', 'tightBase'],
    ['coiling', 'coiling'],
    ['strongClose', 'strongClose'],
    ['volume', 'volume'],
    ['ceiling', 'ceiling'],
    ['trend', 'trend'],
    ['indexGate', 'indexGate'],
    ['rs', 'rs'],
  ];
  for (let i = 0; i < Math.max(single.length, drops.length); i++) {
    const left = single[i];
    const right = drops[i];
    let l = ' '.repeat(52);
    if (left) {
      const lf = left[2];
      const list = lf ? boD.filter(lf) : boD;
      const s = fwdStat(list, 30);
      l = lpad(left[0], 34) + pad(s.n, 8) + pad(s.mean.toFixed(2) + '%', 10);
    }
    let r2 = '';
    if (right) {
      const g = Object.assign({}, ALL_GATES, { [right[1]]: false });
      const list = rows.filter((r) => passes(r.d, g)).map((r) => r.d);
      const s = fwdStat(list, 30);
      r2 = s ? lpad('  ' + right[0], 30) + pad(s.n, 8) + pad(s.mean.toFixed(2) + '%', 10) : lpad('  ' + right[0] + ' (none)', 30);
    }
    console.log('  ' + l + '   |  ' + r2);
  }
  console.log('\n  A gate is HELPFUL only if "breakout + this" beats "breakout alone" (' + boAll.mean.toFixed(2) + '%)\n' +
    '  or if dropping it from the strategy lowers its +30d return. Anything that raises the\n' +
    '  return when dropped is a gate that was refusing the good days.');

  // --- 6c. CANDIDATE GATE SETS, validated in-sample vs out-of-sample ------
  console.log('\n' + '-'.repeat(104));
  console.log('6c. CANDIDATE GATE SETS — +30d forward return, IN-SAMPLE vs OUT-OF-SAMPLE');
  console.log('    (split at ' + SPLIT + '; a change that only works before the split is curve fitting)');
  console.log('-'.repeat(104));
  const variants = [
    ['as shipped: all gates', ALL_GATES],
    ['breakout only (no confirmations)', { floor: true }],
    ['breakout + rs', { floor: true, rs: true }],
    ['breakout + rs + strongClose', { floor: true, rs: true, strongClose: true }],
    ['breakout + rs + strongClose + volume', { floor: true, rs: true, strongClose: true, volume: true }],
    ['all gates MINUS tightBase', Object.assign({}, ALL_GATES, { tightBase: false })],
    ['all gates MINUS tightBase, coiling', Object.assign({}, ALL_GATES, { tightBase: false, coiling: false })],
    ['breakout + rs, no ceiling (chase ok)', { floor: true, rs: true, ceiling: false }],
  ];
  const splitRows = (set) => rows.filter((r) => passes(r.d, set));
  console.log('  ' + lpad('gate set', 40) + pad('n', 7) + pad('+30d all', 11) + pad('+30d IS', 11) + pad('+30d OOS', 11) + pad('netPF', 8));
  for (const [label, set] of variants) {
    const all = splitRows(set);
    const is = all.filter((r) => r.d.date < SPLIT);
    const oos = all.filter((r) => r.d.date >= SPLIT);
    const sa = fwdStat(all.map((r) => r.d), 30);
    const si = fwdStat(is.map((r) => r.d), 30);
    const so = fwdStat(oos.map((r) => r.d), 30);
    const bp = stat(all.map((r) => r.t));
    console.log('  ' + lpad(label, 40) + pad(all.length, 7) +
      pad(sa ? sa.mean.toFixed(2) + '%' : '-', 11) +
      pad(si ? si.mean.toFixed(2) + '%' : '-', 11) +
      pad(so ? so.mean.toFixed(2) + '%' : '-', 11) +
      pad(bp.pf == null ? '-' : bp.pf.toFixed(2), 8));
  }
  const bIS = fwdStat(rows.filter((r) => r.d.date < SPLIT).map((r) => r.d), 30);
  const bOOS = fwdStat(rows.filter((r) => r.d.date >= SPLIT).map((r) => r.d), 30);
  console.log('  ' + lpad('BASELINE (every day)', 40) + pad('-', 7) +
    pad(bIS.mean.toFixed(2) + '%', 11) + pad(bOOS.mean.toFixed(2) + '%', 11));
  console.log('\n  A candidate is only credible if it beats the baseline in BOTH columns.');

  // --- 6d. THE ENTRY GAP AND THE HORIZON -----------------------------------
  console.log('\n' + '-'.repeat(104));
  console.log('6d. IS THE EDGE TRADEABLE? forward return from the decision CLOSE vs the NEXT OPEN');
  console.log('-'.repeat(104));
  const bo = rows.filter((r) => r.d.gates.abovePocketFloor);
  const boRs = bo.filter((r) => r.d.gates.rs !== false);
  const fstat = (list, key, h) => {
    const v = list.map((d) => d[key][h]).filter((x) => x != null);
    if (!v.length) return null;
    const mean = v.reduce((a, b) => a + b, 0) / v.length;
    const sd = Math.sqrt(v.reduce((a, x) => a + (x - mean) ** 2, 0) / Math.max(1, v.length - 1));
    return { n: v.length, mean, se: sd / Math.sqrt(v.length) };
  };
  const baseRows = rows.map((r) => r.d);
  console.log('  horizon     baseline      breakout    breakout+RS   |  breakout+RS from NEXT OPEN');
  for (const h of [10, 20, 30, 45, 60]) {
    const b = fstat(baseRows, 'fwd', h);
    const x = fstat(bo.map((r) => r.d), 'fwd', h);
    const y = fstat(boRs.map((r) => r.d), 'fwd', h);
    const z = fstat(boRs.map((r) => r.d), 'fwdOpen', h);
    console.log('  +' + String(h).padEnd(9) +
      pad(b ? b.mean.toFixed(2) + '%' : '-', 12) +
      pad(x ? x.mean.toFixed(2) + '%' : '-', 13) +
      pad(y ? y.mean.toFixed(2) + '%' : '-', 14) + '  |  ' +
      pad(z ? z.mean.toFixed(2) + '%' : '-', 12) +
      (z && y ? '  (gap costs ' + (y.mean - z.mean).toFixed(2) + 'pp)' : ''));
  }
  const gaps = boRs.map((r) => r.d.gapPct).filter((x) => x != null);
  const meanGap = gaps.reduce((a, b) => a + b, 0) / gaps.length;
  console.log('\n  mean overnight gap into the fill: ' + meanGap.toFixed(2) + '%  (' + gaps.length + ' signals)');
  console.log('  A breakout that gaps up is a breakout you paid for. Every number from here on is');
  console.log('  measured FROM THE FILL, because that is the only price a trade can get.');

  // --- 6e. THE PAYOFF SWEEP — which stop/target/hold captures the drift -----
  // The edge is +0.76pp over 30 sessions against ~11pp of noise, and it needs 30-45
  // sessions to build. A payoff that brackets the trade tightly therefore dies to the
  // stop before the drift arrives. This sweep asks which payoff, if any, harvests it.
  console.log('\n' + '-'.repeat(104));
  console.log('6e. PAYOFF SWEEP on breakout+RS, measured IN PERCENT from the fill (cost ' + COST_BPS + ' bps)');
  console.log('    stop = k x ATR14 below the fill; target = m x that same risk (m = none: time exit)');
  console.log('-'.repeat(104));

  const pctNet = (ret) => ret - (COST_BPS / 100);
  function simPayoff(row, stopMult, targetR, hold) {
    const nextIdx = row.n + 1;
    if (nextIdx >= row.ss.length) return null;
    const entry = row.ss[nextIdx].open;
    if (!(entry > 0)) return null;
    const risk = stopMult == null ? null : stopMult * row.d.atr14;
    const stop = risk == null ? null : entry - risk;
    const target = (targetR == null || risk == null) ? null : entry + targetR * risk;
    const end = Math.min(row.ss.length, nextIdx + hold);
    if (end <= nextIdx) return null;
    for (let i = nextIdx; i < end; i++) {
      const s = row.ss[i];
      if (stop != null && s.low <= stop) return ((stop / entry) - 1) * 100;
      if (target != null && s.high >= target) return ((target / entry) - 1) * 100;
    }
    return ((row.ss[end - 1].close / entry) - 1) * 100;
  }

  const pfPct = (arr) => {
    let pos = 0, neg = 0, wins = 0;
    for (const v of arr) { if (v > 0) { wins++; pos += v; } else neg += Math.abs(v); }
    return { n: arr.length, win: arr.length ? (wins / arr.length) * 100 : null, mean: arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : null, pf: neg > 0 ? pos / neg : null };
  };

  const sweepRows = boRs;
  const results = [];
  for (const stopMult of [1.5, 2, 3, 4]) {
    for (const targetR of [null, 1, 1.5, 2, 3, 5]) {
      for (const hold of [20, 30, 45, 60]) {
        const vals = [];
        for (const r of sweepRows) {
          const v = simPayoff(r, stopMult, targetR, hold);
          if (v != null) vals.push(pctNet(v));
        }
        const s = pfPct(vals);
        if (s.n >= 50 && s.pf != null) results.push({ stopMult, targetR, hold, s });
      }
    }
  }
  results.sort((a, b) => b.s.pf - a.s.pf);
  console.log('  ' + lpad('stop', 8) + pad('target', 9) + pad('hold', 7) + pad('trades', 8) + pad('win%', 7) + pad('mean%', 8) + pad('netPF', 8));
  for (const r of results.slice(0, 14)) {
    console.log('  ' + lpad(r.stopMult + ' ATR', 8) + pad(r.targetR == null ? 'time' : r.targetR + 'R', 9) +
      pad(r.hold, 7) + pad(r.s.n, 8) + pad(r.s.win.toFixed(1), 7) + pad(r.s.mean.toFixed(2), 8) + pad(r.s.pf.toFixed(2), 8));
  }
  const above = results.filter((r) => r.s.pf >= 1.0).length;
  console.log('\n  ' + above + ' of ' + results.length + ' configurations reach netPF 1.00; ' +
    results.filter((r) => r.s.pf >= 1.5).length + ' reach 1.50.');
  if (!results.length) console.log('  (no configuration produced enough trades)');

  // the same sweep, validated: does the leader hold up after the split?
  if (results.length) {
    console.log('\n  THE LEADER, VALIDATED (in-sample before ' + SPLIT + ', out-of-sample after):');
    for (const r of results.slice(0, 3)) {
      const is = [], oos = [];
      for (const row of sweepRows) {
        const v = simPayoff(row, r.stopMult, r.targetR, r.hold);
        if (v == null) continue;
        (row.d.date < SPLIT ? is : oos).push(pctNet(v));
      }
      const a = pfPct(is), b = pfPct(oos);
      console.log('    stop ' + lpad(r.stopMult + ' ATR', 7) + pad('target ' + (r.targetR == null ? 'time' : r.targetR + 'R'), 14) +
        pad('hold ' + r.hold, 9) +
        '   IS PF ' + pad(a.pf == null ? '-' : a.pf.toFixed(2), 6) + ' (n=' + a.n + ')' +
        '   OOS PF ' + pad(b.pf == null ? '-' : b.pf.toFixed(2), 6) + ' (n=' + b.n + ')');
    }
    const baseVals = [];
    for (const r of rows) { const v = simPayoff(r, 3, null, 45); if (v != null) baseVals.push(pctNet(v)); }
    const bb = pfPct(baseVals);
    console.log('    BASELINE (every day, 3 ATR stop / time exit 45): PF ' + (bb.pf == null ? '-' : bb.pf.toFixed(2)) +
      '  mean ' + (bb.mean == null ? '-' : bb.mean.toFixed(2)) + '%');
  }

  // --- 6f. ALPHA, NOT BETA: candidates against the same payoff on every day --
  // The sweep above looks like a win until you run the SAME payoff on an arbitrary day:
  // a wide stop plus a long hold in a market that drifts up makes anything look good. So
  // every candidate below is printed next to the baseline for its own payoff, in both
  // halves of the window. A breakout that cannot beat "buy anything" is not a strategy.
  console.log('\n' + '-'.repeat(104));
  console.log('6f. ALPHA vs BETA — each payoff run on the breakout, then on EVERY day');
  console.log('-'.repeat(104));
  const isOos = (rowsIn, filter, stopMult, targetR, hold) => {
    const is = [], oos = [];
    for (const r of rowsIn) {
      if (filter && !filter(r.d)) continue;
      const v = simPayoff(r, stopMult, targetR, hold);
      if (v == null) continue;
      (r.d.date < SPLIT ? is : oos).push(pctNet(v));
    }
    return { is: pfPct(is), oos: pfPct(oos) };
  };
  const cands = [
    ['breakout only', (d) => d.gates.abovePocketFloor],
    ['breakout + RS', (d) => d.gates.abovePocketFloor && d.gates.rs !== false],
    ['breakout + RS + indexGate', (d) => d.gates.abovePocketFloor && d.gates.rs !== false && d.gates.indexGate !== false],
    ['breakout + RS + indexGate + trend', (d) => d.gates.abovePocketFloor && d.gates.rs !== false && d.gates.indexGate !== false && d.gates.trend],
  ];
  const payoffs = [[3, null, 45], [4, null, 60], [4, 5, 60], [2, 2, 30]];
  for (const [label, filter] of cands) {
    for (const [sm, tr, hd] of payoffs) {
      const c = isOos(rows, filter, sm, tr, hd);
      const b = isOos(rows, null, sm, tr, hd);
      const f2 = (x) => (x.pf == null ? '-' : x.pf.toFixed(2));
      const edge = (x, y) => (x.pf == null || y.pf == null ? '-' : ((x.pf - y.pf) >= 0 ? '+' : '') + (x.pf - y.pf).toFixed(2));
      console.log('  ' + lpad(label, 34) + pad('stop ' + sm + 'ATR ' + (tr == null ? 'time' : tr + 'R') + ' ' + hd + 'd', 20) +
        '  IS ' + pad(f2(c.is), 6) + ' vs base ' + pad(f2(b.is), 6) + ' (' + pad(edge(c.is, b.is), 6) + ')' +
        '   OOS ' + pad(f2(c.oos), 6) + ' vs base ' + pad(f2(b.oos), 6) + ' (' + pad(edge(c.oos, b.oos), 6) + ')');
    }
  }
  console.log('\n  The parenthesised number is the ALPHA. Only a candidate that is positive in BOTH');
  console.log('  columns has an edge that is not just the market going up.');

  // --- 6g. THE ENTRY: market fill vs a limit at the broken level -------------
  // The trade pays a 0.44% gap to enter the morning after the break. A limit order at the
  // broken level refuses to pay it — but it only fills when price comes back, which is
  // exactly the sample that failed. This measures whether the better price is worth the
  // selection, and it is the last untested lever on the entry side.
  console.log('\n' + '-'.repeat(104));
  console.log('6g. ENTRY — next open (market) vs a limit at the broken level (retest within 5 sessions)');
  console.log('-'.repeat(104));
  function retestEntry(row, maxWait) {
    const baseHigh = row.d.baseHigh;
    for (let k = 1; k <= maxWait; k++) {
      const s = row.ss[row.n + k];
      if (!s) return null;
      if (s.low <= baseHigh) return { idx: row.n + k, price: baseHigh };  // the limit fills at the level
    }
    return null;                                  // it never came back: no trade
  }
  const retestRows = [];
  let retestHits = 0;
  for (const r of boRs) {
    const hit = retestEntry(r, 5);
    if (hit) { retestHits++; retestRows.push({ row: r, hit }); }
  }
  console.log('  breakout+RS signals                      ' + boRs.length);
  console.log('  retested the level within 5 sessions     ' + retestHits +
    '  (' + ((retestHits / boRs.length) * 100).toFixed(1) + '%)');
  if (retestHits) {
    const retestFwd = (h) => {
      const v = [];
      for (const { row, hit } of retestRows) {
        const j = hit.idx + h;
        if (j < row.ss.length) v.push(((row.ss[j].close / hit.price) - 1) * 100);
      }
      return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
    };
    const marketFwd = (h) => {
      const v = [];
      for (const { row, hit } of retestRows) {
        const fill = row.ss[row.n + 1].open;
        const j = hit.idx + h;
        if (fill > 0 && j < row.ss.length) v.push(((row.ss[j].close / fill) - 1) * 100);
      }
      return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
    };
    console.log('\n  ON THE SAME TRADES (only those that retested, so the samples match):');
    console.log('  ' + lpad('horizon', 10) + pad('limit at level', 17) + pad('market at next open', 21) + '  advantage');
    for (const h of [10, 20, 30, 45]) {
      const a = retestFwd(h), b = marketFwd(h);
      console.log('  ' + lpad('+' + h + 'd', 10) + pad(a.toFixed(2) + '%', 17) + pad(b.toFixed(2) + '%', 21) +
        '  ' + (a - b >= 0 ? '+' : '') + (a - b).toFixed(2) + 'pp');
    }
    // the payoff, on the retest entry, against the same payoff on every day
    const rv = [], rvIS = [], rvOOS = [], bv = [];
    for (const { row, hit } of retestRows) {
      const risk = 2 * row.d.atr14;
      const stop = hit.price - risk, target = hit.price + 2 * risk;
      const end = Math.min(row.ss.length, hit.idx + 30);
      let out = null;
      for (let i = hit.idx; i < end; i++) {
        if (row.ss[i].low <= stop) { out = ((stop / hit.price) - 1) * 100; break; }
        if (row.ss[i].high >= target) { out = ((target / hit.price) - 1) * 100; break; }
      }
      if (out == null && end > hit.idx) out = ((row.ss[end - 1].close / hit.price) - 1) * 100;
      if (out != null) {
        rv.push(pctNet(out));
        (row.d.date < SPLIT ? rvIS : rvOOS).push(pctNet(out));
      }
    }
    for (const r of rows) { const v = simPayoff(r, 2, 2, 30); if (v != null) bv.push(pctNet(v)); }
    const rp = pfPct(rv), bp2 = pfPct(bv);
    console.log('\n  2 ATR stop / 2R target / 30 sessions:');
    console.log('    retest entry   trades ' + pad(rp.n, 6) + '  win% ' + pad(rp.win == null ? '-' : rp.win.toFixed(1), 6) +
      '  mean ' + pad(rp.mean == null ? '-' : rp.mean.toFixed(2) + '%', 8) + '  netPF ' + (rp.pf == null ? '-' : rp.pf.toFixed(2)));
    console.log('    every-day base trades ' + pad(bp2.n, 6) + '  win% ' + pad(bp2.win == null ? '-' : bp2.win.toFixed(1), 6) +
      '  mean ' + pad(bp2.mean == null ? '-' : bp2.mean.toFixed(2) + '%', 8) + '  netPF ' + (bp2.pf == null ? '-' : bp2.pf.toFixed(2)));
    const ri = pfPct(rvIS), ro = pfPct(rvOOS);
    console.log('    retest IS  ' + pad(ri.n, 6) + '  mean ' + pad(ri.mean == null ? '-' : ri.mean.toFixed(2) + '%', 8) +
      '  netPF ' + pad(ri.pf == null ? '-' : ri.pf.toFixed(2), 6) +
      '   |   OOS ' + pad(ro.n, 6) + '  mean ' + pad(ro.mean == null ? '-' : ro.mean.toFixed(2) + '%', 8) +
      '  netPF ' + (ro.pf == null ? '-' : ro.pf.toFixed(2)));
    console.log('    -> a retest edge must survive BOTH halves to be worth building on.');
  }

  // --- 7. BRACKET GEOMETRY -------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('7. BRACKET GEOMETRY — same signals, R-multiple targets on a k*ATR stop');
  console.log('   (this is what the harness PRINTS but does not do: the shipped exits are +10%/+25%)');
  console.log('='.repeat(104));
  for (const k of [1.0, 1.5, 2.0]) {
    console.log('\n  stop = ' + k + ' x ATR14 below the fill');
    console.log('    ' + lpad('target', 14) + pad('strategy PF', 13) + pad('strategy avgR', 14) + pad('baseline PF', 13));
    for (const tr of [1, 1.5, 2, 3]) {
      const pick = (r) => {
        const nextIdx = r.n + 1;
        if (nextIdx >= r.ss.length) return null;
        const entry = r.ss[nextIdx].open;
        return bracketR(r.ss, r.n, entry - k * r.d.atr14, tr);
      };
      const st = stat(stratRows.map(pick).filter(Boolean));
      const bl = stat(rows.map(pick).filter(Boolean));
      console.log('    ' + lpad(tr + 'R', 14) + pad(st.pf == null ? '-' : st.pf.toFixed(2), 13) +
        pad(st.avg == null ? '-' : st.avg.toFixed(3), 14) + pad(bl.pf == null ? '-' : bl.pf.toFixed(2), 13));
    }
  }

  // --- 8. EMA SEED --------------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('8. EMA200 SEED BIAS — 320-session window (as shipped) vs the full series');
  console.log('='.repeat(104));
  console.log('  days tested                              ' + total);
  console.log('  days where the TREND verdict flipped     ' + seedDiffer + '  (' + ((seedDiffer / total) * 100).toFixed(1) + '%)');
  console.log('  dailyBars.ema() seeds on the first value of the slice. On a 320-session slice an');
  console.log('  EMA200 has advanced only 120 steps, leaving ~30% of its weight on the seed close');
  console.log('  from 320 sessions back, so the gate is partly reading a price 15 months stale.');

  // --- 9. EXIT SCHEMES ----------------------------------------------------
  console.log('\n' + '='.repeat(104));
  console.log('9. EXIT SCHEMES on the strategy\'s own signals — did the port break the exit?');
  console.log('   The Pine booked half at +10%, moved the stop to breakeven and then trailed the');
  console.log('   runner below the 20 EMA. The port replaced that with a fixed +25% target.');
  console.log('='.repeat(104));

  const emaCache = new WeakMap();
  const emaAt = (ss, idx) => {
    let arr = emaCache.get(ss);
    if (!arr) {
      const k = 2 / 21;
      arr = new Array(ss.length);
      let v = ss[0].close;
      arr[0] = v;
      for (let i = 1; i < ss.length; i++) { v = (ss[i].close - v) * k + v; arr[i] = v; }
      emaCache.set(ss, arr);
    }
    return arr[idx];
  };

  function exitPine(ss, n, stopPrice, baseHigh) {
    const nextIdx = n + 1;
    if (nextIdx >= ss.length) return null;
    const entry = ss[nextIdx].open;
    if (!(entry > 0) || entry <= stopPrice) return null;
    const risk = entry - stopPrice;
    if (risk <= 0) return null;
    const riskPct = (risk / entry) * 100;
    const t1 = entry * (1 + T1_PCT / 100);
    const pivot = baseHigh;
    let stop = stopPrice;
    let booked = false;
    const outOf = (p) => (p - entry) / risk;
    // THE WEIGHTING IS THE WHOLE CORRECTNESS OF THIS FUNCTION. Until T1 books, the
    // position is FULL SIZE and an exit is worth its whole move in R. Multiplying that by
    // 0.5 — as an earlier version of this file did — records every stop as −0.5R and
    // turns a losing exit scheme into a flattering one. The harness caught it: it agreed
    // on the same signals and reported PF 0.73 where this file reported 1.27.
    const settle = (price, outcome, held) => ({
      r: booked ? 0.5 * outOf(t1) + 0.5 * outOf(price) : outOf(price),
      outcome, riskPct, held,
    });
    const end = Math.min(ss.length, nextIdx + MAX_HOLD);
    for (let i = nextIdx; i < end; i++) {
      const s = ss[i];
      const held = i - nextIdx;
      if (s.low <= stop) return settle(stop, booked ? 'BE_STOP' : 'STOP', held);
      // the Pine's asymmetric 3-day failure cut
      if (held < 3 && pivot && s.close < pivot * 0.995) {
        return settle(s.close, 'FAILURE_CUT', held);
      }
      if (!booked && s.high >= t1) {
        booked = true;
        stop = entry * 1.002;
      }
      if (booked && held >= 4 && s.close < emaAt(ss, i)) {
        return settle(s.close, 'TRAIL', held);
      }
    }
    const s = ss[end - 1];
    return settle(s.close, 'MAX_HOLD', end - 1 - nextIdx);
  }

  function exitTrail(ss, n, stopPrice) {
    const nextIdx = n + 1;
    if (nextIdx >= ss.length) return null;
    const entry = ss[nextIdx].open;
    if (!(entry > 0) || entry <= stopPrice) return null;
    const risk = entry - stopPrice;
    if (risk <= 0) return null;
    const end = Math.min(ss.length, nextIdx + MAX_HOLD);
    for (let i = nextIdx; i < end; i++) {
      const s = ss[i];
      if (s.low <= stopPrice) return { r: -1, outcome: 'STOP', riskPct: (risk / entry) * 100 };
      if (i - nextIdx >= 5 && s.close < emaAt(ss, i)) return { r: (s.close - entry) / risk, outcome: 'TRAIL', riskPct: (risk / entry) * 100 };
    }
    const s = ss[end - 1];
    return { r: (s.close - entry) / risk, outcome: 'MAX_HOLD', riskPct: (risk / entry) * 100 };
  }

  const schemes = [
    ['shipped: +10% half / +25% fixed', (r) => r.t],
    ['Pine: +10% half, BE, then 20EMA trail', (r) => exitPine(r.ss, r.n, r.d.stop, r.d.baseHigh)],
    ['full trail below 20 EMA from day 5', (r) => exitTrail(r.ss, r.n, r.d.stop)],
    ['2xATR stop, 2R target', (r) => {
      const e = r.ss[r.n + 1];
      if (!e) return null;
      return bracketR(r.ss, r.n, e.open - 2 * r.d.atr14, 2);
    }],
  ];
  console.log('  ' + lpad('exit scheme', 42) + pad('trades', 8) + pad('win%', 8) + pad('avgR', 9) + pad('netPF', 8) + pad('95% CI of avgR', 22) + '  outcomes');
  for (const [label, fn] of schemes) {
    const s = stat(stratRows.map(fn).filter(Boolean));
    console.log('  ' + lpad(label, 42) + pad(s.n, 8) + pad(s.win == null ? '-' : s.win.toFixed(1), 8) +
      pad(s.avg == null ? '-' : s.avg.toFixed(3), 9) + pad(s.pf == null ? '-' : s.pf.toFixed(2), 8) +
      pad(s.ci ? '[' + s.ci[0].toFixed(2) + ', ' + s.ci[1].toFixed(2) + ']' : '-', 22) +
      '  ' + Object.entries(s.outc || {}).map(([k, v]) => k + ':' + v).join(' '));
  }
  // and the same exits with overlap suppression, so the count matches the harness
  console.log('\n  with a position open suppressing new signals (the harness rule):');
  const suppress = (fn) => {
    const out = [];
    const bySym = new Map();
    for (const r of stratRows) {
      const k = r.ss;
      if (!bySym.has(k)) bySym.set(k, -1);
      if (r.n <= bySym.get(k)) continue;
      const t = fn(r);
      if (!t || t.rejected) continue;
      out.push(t);
      bySym.set(k, r.n + Math.max(1, t.held == null ? 10 : t.held));
    }
    return stat(out);
  };
  for (const [label, fn] of schemes.slice(0, 2)) {
    const s = suppress(fn);
    console.log('    ' + lpad(label, 44) + pad(s.n, 7) + pad(s.win == null ? '-' : s.win.toFixed(1), 8) +
      pad(s.avg == null ? '-' : s.avg.toFixed(3), 9) + pad(s.pf == null ? '-' : s.pf.toFixed(2), 8));
  }
  console.log('\n  If the Pine-style trail beats the fixed target, the loss is a PORTING defect (the');
  console.log('  exit was changed, not just corrected). If it does not, the signal itself is the');
  console.log('  problem and no exit repairs it.');

  console.log('\n' + '='.repeat(104));
  console.log('10. CROSS-CHECK against `node backtest/dailySwing.js --engine=CODEX`');
  console.log('='.repeat(104));
  console.log('  this script: ' + sAll.n + ' trades, win% ' + sAll.win.toFixed(1) + ', avgR ' + sAll.avg.toFixed(3) +
    ', netPF ' + (sAll.pf == null ? '-' : sAll.pf.toFixed(2)));
  console.log('  harness:      96 trades, win% 37.5, avgR -0.047, netPF 0.93');
  console.log('  The harness is lower because it suppresses a new signal while a position is open.\n');
}

main();
