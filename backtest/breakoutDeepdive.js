'use strict';

/**
 * backtest/breakoutDeepdive.js — the decomposition the audit called for.
 *
 * The audit (docs/research/RESISTANCE-BREAKOUT-AUDIT.md) established that
 * strategies/mine/resistanceBreakoutStrategy.js loses money because the target and the stop are
 * both derived from the base height, so the measured move is < 1R. Tightening the stop did not
 * help, because a 3-5% stop on a stock that just cleared a 15%-wide base is inside normal noise.
 *
 * That leaves three knobs untested, and they are the ones that change the ARITHMETIC rather
 * than the selecting:
 *
 *   1. ENTRY TIMING — buy the extended close, or wait for the throwback to the ceiling?
 *      Bulkowski measures 55-65% of daily breakouts returning to the broken level, so a limit
 *      at the ceiling fills often and always at a better price than chasing.
 *   2. STOP — the whole base floor (15.8%), the final contraction low (the tight pullback just
 *      before the break), or an ATR multiple.
 *   3. TARGET — expressed in R or in base-height multiples, instead of the measured move that
 *      is mathematically < 1R.
 *
 * Then the one thing that decides whether any of it is real: a WALK-FORWARD split. The audit
 * already caught itself producing a PF 1.44 that died when the neighbouring band was measured,
 * so nothing here is reported as an edge without being split in time and re-measured.
 *
 * USAGE   node backtest/breakoutDeepdive.js
 */

const fs = require('fs');
const path = require('path');
const S = require('./resistanceBreakoutStudy');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');

const COST = 41.56;
const IS_END = '2025-03-31';   // in-sample: 2023-09 .. 2025-03
const OOS_START = '2025-04-01'; // out-of-sample: 2025-04 .. 2026-09

const f = (x, d = 2) => (Number.isFinite(x) ? x.toFixed(d) : 'inf');
const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);

// ---------------------------------------------------------------------------
// data
// ---------------------------------------------------------------------------
const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
const data = [];
for (const symbol of uni) {
  const s = S.readSessions(path.join(DAILY_DIR, symbol + '.json'));
  if (s) data.push({ symbol, bars: S.enrich(s) });
}

// the index regime: NIFTYBEES above its own 50-session EMA
const indexBars = S.readSessions(INDEX_FILE);
let regimeSet = null;
if (indexBars) {
  const k = 2 / 51;
  let ema = indexBars[0].close;
  regimeSet = new Set();
  for (let i = 0; i < indexBars.length; i++) {
    ema = i === 0 ? indexBars[i].close : (indexBars[i].close - ema) * k + ema;
    if (indexBars[i].close > ema) regimeSet.add(indexBars[i].date);
  }
  S.setRegime(regimeSet);
}

const lastDay = data[0].bars[data[0].bars.length - 1].date;
const firstDay = data[0].bars[0].date;

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------
function run(o, target) {
  return S.runWith('code', data, target, o);
}

function split(trades) {
  const is = trades.filter((t) => t.entryDay <= IS_END);
  const oos = trades.filter((t) => t.entryDay >= OOS_START);
  return { is: S.stats(is, COST), oos: S.stats(oos, COST) };
}

function row(label, st, w = 30) {
  if (!st.trades) return '  ' + lpad(label, w) + 'no trades';
  return '  ' + lpad(label, w) + pad(st.trades, 7) + pad(f(st.winRate, 1), 8) +
    pad(f(st.netR, 1), 9) + pad(f(st.avgR, 3), 8) + pad(f(st.pf, 2), 7) +
    pad(f(st.avgRiskPct, 1), 8) + pad(f(st.perMonth, 1), 7);
}

function header(w = 30) {
  return '  ' + lpad('configuration', w) + pad('trades', 7) + pad('win%', 8) +
    pad('netR', 9) + pad('avgR', 8) + pad('PF', 7) + pad('risk%', 8) + pad('t/mo', 7);
}

/** IS / OOS on one configuration, which is the only way this document reports an edge. */
function wf(label, o, target) {
  const r = run(o, target);
  const { is, oos } = split(r.trades);
  const both = r.stats;
  return {
    label,
    all: both,
    is,
    oos,
    line: '  ' + lpad(label, 30) + pad(both.trades, 7) + pad(f(both.winRate, 1), 8) +
      pad(f(both.pf, 2), 7) + pad(f(both.avgR, 3), 8) + '   ' +
      pad(is.trades, 6) + pad(is.trades ? f(is.pf, 2) : '-', 7) + pad(is.trades ? f(is.avgR, 3) : '-', 8) +
      pad(oos.trades, 6) + pad(oos.trades ? f(oos.pf, 2) : '-', 7) + pad(oos.trades ? f(oos.avgR, 3) : '-', 8),
  };
}

// ---------------------------------------------------------------------------
// report
// ---------------------------------------------------------------------------
console.log('='.repeat(118));
console.log('BREAKOUT DEEP DIVE — which components actually change the arithmetic');
console.log('  corpus   ' + data.length + ' NSE symbols, daily, ' + firstDay + ' .. ' + lastDay);
console.log('  cost     ' + COST + ' bps round trip, charged in R');
console.log('  split    in-sample ' + firstDay + ' .. ' + IS_END + '   ·   out-of-sample ' + OOS_START + ' .. ' + lastDay);
console.log('  entry    next-open (the harness default) unless the row says limit');
console.log('='.repeat(118));

// ---------------------------------------------------------------------------
// 1. ENTRY TIMING — chase the close, or wait for the throwback?
// ---------------------------------------------------------------------------
console.log('\n1. ENTRY TIMING — the same signal, entered three different ways');
console.log('\n' + header());
for (const [label, entryMode] of [
  ['next-day open (chase)', 'next-open'],
  ['limit at ceiling (wait 5)', 'limit'],
  ['limit, bar must close back above', 'limit-close'],
]) {
  for (const tg of ['measured', 'R2', 'R3']) {
    const st = run({ entryMode }, tg).stats;
    console.log(row(label + ' · ' + tg, st));
  }
}
const noFill = run({ entryMode: 'limit' }, 'R2').gates.noFill || 0;
console.log('\n  a limit at the ceiling never fills on ' + noFill + ' of the signals it is placed on');

// ---------------------------------------------------------------------------
// 2. STOP — base floor vs final contraction vs ATR
// ---------------------------------------------------------------------------
console.log('\n2. STOP CONSTRUCTION — with the limit entry and a 2R target');
console.log('\n' + header());
for (const sm of ['floor-buffer', 'floor', 'cap8', 'contraction', 'contraction-cap8', 'atr2', 'swing']) {
  const st = run({ entryMode: 'limit', stopMode: sm }, 'R2').stats;
  console.log(row(sm, st));
}

// ---------------------------------------------------------------------------
// 3. TARGET — in R, and in base-height multiples
// ---------------------------------------------------------------------------
console.log('\n3. TARGET — the payoff itself (limit entry, contraction-cap8 stop)');
console.log('\n' + header());
for (const tg of ['measured', 'H1.5', 'H2', 'H3', 'R1', 'R1.5', 'R2', 'R2.5', 'R3', 'R4', 'time']) {
  const st = run({ entryMode: 'limit', stopMode: 'contraction-cap8' }, tg).stats;
  console.log(row('target=' + tg, st));
}

// ---------------------------------------------------------------------------
// 4. THE GATES — regime and hold length
// ---------------------------------------------------------------------------
console.log('\n4. GATES — index regime, and how long the position is allowed to live');
console.log('\n' + header());
const bestBase = { entryMode: 'limit', stopMode: 'contraction-cap8' };
for (const reg of [false, true]) {
  const st = run(Object.assign({}, bestBase, { regime: reg }), 'R2').stats;
  console.log(row('regime ' + (reg ? 'ON (index > EMA50)' : 'off') + ' · R2', st));
}
console.log('');
for (const h of [10, 20, 30, 45, 60]) {
  const st = run(Object.assign({}, bestBase, { hold: h, regime: true }), 'R2').stats;
  console.log(row('hold=' + h + ' sessions · R2 · regime', st));
}

// ---------------------------------------------------------------------------
// 5. THE GRID, THEN THE WALK-FORWARD
// ---------------------------------------------------------------------------
console.log('\n5. EVERY COMBINATION, SCORED IN-SAMPLE FIRST — then the same row out-of-sample');
console.log('   (a row only counts as an edge if BOTH halves clear PF 1.0 and OOS avgR > 0)');
console.log('\n  ' + lpad('configuration', 30) + pad('n', 7) + pad('win%', 8) + pad('PF', 7) + pad('avgR', 8) +
  '   ' + pad('IS n', 6) + pad('IS PF', 7) + pad('IS avgR', 8) + pad('OOS n', 6) + pad('OOS PF', 7) + pad('OOS avgR', 8));

const rows = [];
for (const entryMode of ['next-open', 'limit']) {
  for (const stopMode of ['floor-buffer', 'contraction', 'contraction-cap8', 'atr2']) {
    for (const regime of [false, true]) {
      for (const tg of ['R1.5', 'R2', 'R2.5', 'R3', 'H2']) {
        const label = [entryMode, stopMode, regime ? 'regime' : 'noreg', tg].join(' · ');
        const r = wf(label, { entryMode, stopMode, regime }, tg);
        rows.push(r);
        console.log(r.line);
      }
    }
  }
}

const survivors = rows.filter((r) =>
  r.all.trades >= 150 && r.is.trades >= 40 && r.oos.trades >= 40 &&
  r.is.pf > 1.0 && r.oos.pf > 1.0 && r.is.avgR > 0 && r.oos.avgR > 0);

console.log('\n  ' + '-'.repeat(112));
if (!survivors.length) {
  console.log('  NO configuration clears PF > 1.0 in BOTH halves with 40+ trades each.');
  console.log('  Best by out-of-sample PF (reported, not recommended — in-sample must agree):');
  const byOos = rows.filter((r) => r.oos.trades >= 40).sort((a, b) => b.oos.pf - a.oos.pf).slice(0, 5);
  for (const r of byOos) console.log(r.line);
} else {
  console.log('  ' + survivors.length + ' configuration(s) clear both halves:');
  for (const r of survivors.sort((a, b) => b.oos.avgR - a.oos.avgR)) console.log(r.line);
}

// ---------------------------------------------------------------------------
// 6. What the survivors need to be worth trading
// ---------------------------------------------------------------------------
console.log('\n6. THE ARITHMETIC OF THE BEST ROW\n');
const best = survivors.length
  ? survivors.sort((a, b) => b.oos.avgR - a.oos.avgR)[0]
  : rows.filter((r) => r.oos.trades >= 40).sort((a, b) => b.oos.pf - a.oos.pf)[0];
if (best) {
  console.log('  configuration   ' + best.label);
  console.log('  all years       n=' + best.all.trades + '  win ' + f(best.all.winRate, 1) + '%  PF ' +
    f(best.all.pf, 2) + '  avgR ' + f(best.all.avgR, 3) + '  risk ' + f(best.all.avgRiskPct, 1) + '%');
  console.log('  in-sample       n=' + best.is.trades + '  win ' + f(best.is.winRate, 1) + '%  PF ' +
    f(best.is.pf, 2) + '  avgR ' + f(best.is.avgR, 3));
  console.log('  out-of-sample   n=' + best.oos.trades + '  win ' + f(best.oos.winRate, 1) + '%  PF ' +
    f(best.oos.pf, 2) + '  avgR ' + f(best.oos.avgR, 3));
  console.log('  trades / month  ' + f(best.all.perMonth, 1) + ' across ' + data.length + ' symbols');
  console.log('  expectancy      ' + f(best.all.avgR, 3) + 'R per trade  →  ' +
    f(best.all.avgR * 100, 1) + 'R per 100 trades');
}
console.log('');
