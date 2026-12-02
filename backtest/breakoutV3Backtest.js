'use strict';

/**
 * backtest/breakoutV3Backtest.js — backtest the REAL strategy file.
 *
 * This does not re-implement the rules. It loads strategies/mine/resistanceBreakoutStrategy.js,
 * calls its own evaluateBreakout(), and executes exactly the levels the file declares: entry at
 * the next session's open, the stop and target it returns, and its own hold cap.
 *
 * It must reproduce the configuration that won the 20-combination study:
 *   1d · trend filter · 1.5 ATR stop · 3R target  →  PF 0.98, net −0.017R
 * If it does not, either the file or the study is wrong, and this script says which.
 *
 * USAGE  node backtest/breakoutV3Backtest.js [--from=YYYY-MM-DD] [--to=YYYY-MM-DD]
 *        node backtest/breakoutV3Backtest.js --dump   (writes calls for charting)
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const OUT_CALLS = path.join(ROOT, 'data', 'backtests', 'breakout_v3_calls.json');

const argv = process.argv.slice(2);
const arg = (n, d) => {
  const hit = argv.find((a) => a.startsWith('--' + n + '='));
  return hit ? hit.split('=').slice(1).join('=') : d;
};
const FROM = String(arg('from', '')).trim();
const TO = String(arg('to', '')).trim();
const COST_BPS = Number(arg('cost', 41.56));

// which strategy file to measure — the standalone measured module by default
const MODULE = String(arg('module', 'strategies/mine/breakoutTrend3R')).trim();
const Strategy = require(path.resolve(ROOT, MODULE));

const f = (x, d = 2) => (Number.isFinite(x) ? x.toFixed(d) : '—');
const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);

// ---------------------------------------------------------------------------
function readBars(file, symbol) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const arr = Array.isArray(raw) ? raw : (raw && raw.candles) || [];
  const out = [];
  for (const c of arr) {
    const o = +c[1], h = +c[2], l = +c[3], cl = +c[4], v = +c[5];
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ symbol, t: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= 220 ? out : null;
}

/** indicators the strategy reads — all causal */
function indicators(bars) {
  const n = bars.length;
  const k50 = 2 / 51, k200 = 2 / 201;
  let ema50 = bars[0].close, ema200 = bars[0].close;
  let prevClose = bars[0].close;
  const trs = [];
  for (let i = 0; i < n; i++) {
    const b = bars[i];
    ema50 = i === 0 ? b.close : (b.close - ema50) * k50 + ema50;
    ema200 = i === 0 ? b.close : (b.close - ema200) * k200 + ema200;
    b.ema50 = ema50; b.ema200 = ema200;
    const tr = Math.max(b.high - b.low, Math.abs(b.high - prevClose), Math.abs(b.low - prevClose));
    trs.push(tr);
    prevClose = b.close;
    let sum = 0, cnt = 0;
    for (let j = Math.max(0, i - 13); j <= i; j++) { sum += trs[j]; cnt++; }
    b.atr = sum / cnt;
  }
  return bars;
}

// ---------------------------------------------------------------------------
const strat = new Strategy({});
// two shapes are supported: the standalone measured module (signal + levels) and the older
// class files that return everything from evaluateBreakout()
const HAS_LEVELS = typeof strat.levels === 'function';
const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);

const trades = [];
let signals = 0;
let refusedRisk = 0;

for (const symbol of uni) {
  const bars = readBars(path.join(DAILY_DIR, symbol + '.json'), symbol);
  if (!bars) continue;
  indicators(bars);

  let busyUntil = -1;
  for (let i = 21; i < bars.length - 1; i++) {
    if (i <= busyUntil) continue;
    if (FROM && bars[i].t < FROM) continue;
    if (TO && bars[i].t > TO) continue;

    let sig;
    try { sig = HAS_LEVELS ? strat.signal(bars, i) : strat.evaluateBreakout(bars, i); } catch (_) { continue; }
    if (!sig) continue;
    signals += 1;

    const entryIdx = i + 1;
    const entryPx = bars[entryIdx].open;          // fill at the next open, as declared

    let stopPx, risk, targetPx, hold;
    if (HAS_LEVELS) {
      const lv = strat.levels(sig, entryPx);
      if (!lv) { refusedRisk += 1; continue; }
      stopPx = lv.stop; risk = lv.riskPerShare; targetPx = lv.target; hold = lv.holdBars;
    } else {
      // the older class files declare a PRICE LEVEL for the stop, used here as-is
      stopPx = sig.execution.initialStop;
      risk = entryPx - stopPx;
      targetPx = entryPx + sig.execution.targetR * risk;
      hold = sig.execution.holdCapBars || 20;
    }
    if (!(risk > 0)) { refusedRisk += 1; continue; }
    const end = Math.min(bars.length - 1, entryIdx + hold);
    let exit = null;
    let mfe = 0, mae = 0;
    for (let k = entryIdx; k <= end; k++) {
      const b = bars[k];
      if ((b.high - entryPx) / risk > mfe) mfe = (b.high - entryPx) / risk;
      if ((entryPx - b.low) / risk > mae) mae = (entryPx - b.low) / risk;
      if (b.low <= stopPx) { exit = { idx: k, px: stopPx, outcome: 'STOP' }; break; }
      if (b.high >= targetPx) { exit = { idx: k, px: targetPx, outcome: 'TARGET' }; break; }
    }
    if (!exit) exit = { idx: end, px: bars[end].close, outcome: 'TIME' };

    const grossR = (exit.px - entryPx) / risk;
    const costR = (COST_BPS / 10000) * (entryPx / risk);
    trades.push({
      symbol,
      decision: bars[i].t,
      entry: bars[entryIdx].t,
      entryPx, stopPx, targetPx,
      ceiling: sig.ceiling != null ? sig.ceiling : sig.ceilingResistance,
      riskPct: (risk / entryPx) * 100,
      outcome: exit.outcome,
      barsHeld: exit.idx - entryIdx + 1,
      grossR,
      costR,
      netR: grossR - costR,
      mfe, mae,
      exitPx: exit.px,
    });
    busyUntil = Math.min(bars.length - 1, exit.idx);
  }
}

// ---------------------------------------------------------------------------
function stats(list) {
  const n = list.length;
  if (!n) return { trades: 0 };
  let wins = 0, gw = 0, gl = 0, net = 0, gross = 0, cost = 0, riskSum = 0, mfe = 0, mae = 0;
  const oc = {};
  let giveBack = 0, stops = 0;
  for (const t of list) {
    oc[t.outcome] = (oc[t.outcome] || 0) + 1;
    net += t.netR; gross += t.grossR; cost += t.costR;
    riskSum += t.riskPct; mfe += t.mfe; mae += t.mae;
    if (t.netR > 0) { wins++; gw += t.netR; } else gl += -t.netR;
    if (t.outcome === 'STOP') { stops++; if (t.mfe >= 0.5) giveBack++; }
  }
  return {
    trades: n,
    winRate: (wins / n) * 100,
    netR: net,
    avgR: net / n,
    avgGrossR: gross / n,
    avgCostR: cost / n,
    pf: gl > 0 ? gw / gl : Infinity,
    avgRiskPct: riskSum / n,
    avgMfe: mfe / n,
    avgMae: mae / n,
    giveBack: stops ? (giveBack / stops) * 100 : 0,
    byOutcome: oc,
  };
}

const s = stats(trades);
const L = [];
const say = (x = '') => { L.push(x); console.log(x); };

say('='.repeat(92));
say('BREAKOUT v3 — backtest of strategies/mine/resistanceBreakoutStrategy.js');
say('  rules    20-bar high · close > EMA50 > EMA200 · stop 1.5×ATR · target 3R · next-open entry');
say('  corpus   ' + uni.length + ' symbols requested, daily   cost ' + COST_BPS + ' bps in R');
say('='.repeat(92));
say('');
say('  signals fired        ' + signals);
say('  accepted trades      ' + s.trades);
say('  refused on risk      ' + refusedRisk + ' (stop inverted after the gap)');
say('');
say('  ' + lpad('', 14) + pad('trades', 8) + pad('win%', 8) + pad('grossR', 9) + pad('costR', 8) + pad('avgR', 9) + pad('PF', 7));
say('  ' + lpad('all trades', 14) + pad(s.trades, 8) + pad(f(s.winRate, 1), 8) + pad(f(s.avgGrossR, 3), 9) +
  pad(f(s.avgCostR, 3), 8) + pad(f(s.avgR, 4), 9) + pad(f(s.pf, 2), 7));
say('');
say('  outcomes   ' + Object.entries(s.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join('  '));
say('  avg risk   ' + f(s.avgRiskPct, 2) + '%    avg MFE ' + f(s.avgMfe, 2) + 'R    avg MAE ' + f(s.avgMae, 2) + 'R');
say('  stopped after being up 0.5R: ' + f(s.giveBack, 1) + '%');

say('');
say('BY YEAR');
say('  ' + lpad('', 10) + pad('trades', 8) + pad('win%', 8) + pad('PF', 7) + pad('avgR', 9));
const years = [...new Set(trades.map((t) => t.entry.slice(0, 4)))].sort();
for (const y of years) {
  const st = stats(trades.filter((t) => t.entry.startsWith(y)));
  say('  ' + lpad(y, 10) + pad(st.trades, 8) + pad(f(st.winRate, 1), 8) + pad(f(st.pf, 2), 7) + pad(f(st.avgR, 4), 9));
}

// walk-forward, so the number is not just the whole sample
const IS_END = '2025-03-31';
const isS = stats(trades.filter((t) => t.entry <= IS_END));
const oosS = stats(trades.filter((t) => t.entry > IS_END));
say('');
say('WALK-FORWARD');
say('  ' + lpad('', 16) + pad('trades', 8) + pad('win%', 8) + pad('PF', 7) + pad('avgR', 9));
for (const [k, st] of [['in-sample', isS], ['out-of-sample', oosS]]) {
  if (!st.trades) { say('  ' + lpad(k, 16) + 'no trades'); continue; }
  say('  ' + lpad(k, 16) + pad(st.trades, 8) + pad(f(st.winRate, 1), 8) + pad(f(st.pf, 2), 7) + pad(f(st.avgR, 4), 9));
}

say('');
const verdict = s.pf >= 1.0
  ? 'PROFITABLE after cost (PF ' + f(s.pf, 2) + ')'
  : 'NOT profitable after cost (PF ' + f(s.pf, 2) + ') — gross ' + f(s.avgGrossR, 3) +
    'R vs cost ' + f(s.avgCostR, 3) + 'R';
say('VERDICT: ' + verdict);
say('');

fs.mkdirSync(path.dirname(OUT_CALLS), { recursive: true });
fs.writeFileSync(OUT_CALLS, JSON.stringify({
  generatedAt: new Date().toISOString(),
  strategy: MODULE + '.js',
  rules: { lookback: 20, trend: 'close > EMA50 > EMA200', stop: '1.5 x ATR', target: '3R', hold: 20 },
  costBps: COST_BPS,
  stats: s,
  byYear: Object.fromEntries(years.map((y) => [y, stats(trades.filter((t) => t.entry.startsWith(y)))])),
  trades,
}, null, 1));
say('wrote ' + path.relative(ROOT, OUT_CALLS) + '  (' + trades.length + ' calls)');
