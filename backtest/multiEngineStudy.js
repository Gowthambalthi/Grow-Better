'use strict';

/**
 * backtest/multiEngineStudy.js — five breakout engines, four timeframes, one honest bracket.
 *
 * WHY THIS EXISTS
 * The single-engine work kept answering "does THIS version work?" and never answered the more
 * useful question: which part of a breakout carries the edge, and does the answer change with
 * the timeframe? So this runs five deliberately different engines over the same corpus and the
 * same execution rules, and records where each trade went UP and DOWN (MFE / MAE) rather than
 * only where it ended.
 *
 * THE FIVE ENGINES
 *   E1 MOMENTUM   close above the highest high of the last 20 bars. No base requirement. This is
 *                 what the GROW engine actually does (its "base" is a 20-day range up to 35%).
 *   E2 TIGHTBASE  the same break, but the 20-bar window must be a real consolidation (<= 8%).
 *   E3 RETEST     after a break, wait for price to come back to the level and close back above
 *                 it, then buy the NEXT bar's open. The honest version of a throwback entry.
 *   E4 VOLUME     the break, but the bar's volume must be >= 1.8x its 20-bar average.
 *   E5 TREND      the break, but the bar must be above EMA50 and EMA50 above EMA200.
 *
 * THE FOUR TIMEFRAMES
 *   15m  native, from data/ohlcv_15m  (1,066 symbols, 2026-03-27 .. 2026-10-01)
 *   1h   aggregated: every 4 x 15m bars, grouped from the session open
 *   4h   aggregated: 16 x 15m bars from the session open (09:15-13:15, then 13:15-15:30)
 *   1d   native, from data/ohlcv_3y (931 symbols, 2023-09 .. 2026-09)
 *
 * WHY 1h IS BUILT RATHER THAN LOADED
 * data/ohlcv_1h only covers 2026-08-07 .. 2026-09-15 (162 bars). Aggregating the 15m file gives
 * the same timeframe over the full six months, so the timeframes are comparable instead of each
 * being measured on a different window.
 *
 * COMMON EXECUTION (identical for all engines, so a difference IS the entry)
 *   stop    entry - 1.5 x ATR(14)
 *   target  +2R
 *   entry   next bar's open (never the signal bar's close)
 *   ties    stop tested before target (an intrabar stop is assumed to fill first)
 *   time    max hold in bars: 15m 100, 1h 26, 4h 8, 1d 20
 *   cost    30 bps round trip intraday, 41.56 bps daily
 *
 * USAGE  node backtest/multiEngineStudy.js [--symbols=400] [--only=15m]
 * Output: reports/breakout/*.md  (30 reports) plus stdout summary
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DIR_15M = path.join(ROOT, 'data', 'ohlcv_15m');
const DIR_DAILY = path.join(ROOT, 'data', 'ohlcv_3y');
const OUTDIR = path.join(ROOT, 'reports', 'breakout');

const argv = process.argv.slice(2);
const arg = (n, d) => {
  const hit = argv.find((a) => a.startsWith('--' + n + '='));
  return hit ? hit.split('=').slice(1).join('=') : d;
};
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
const ONLY = String(arg('only', '')).trim();
const TARGET_R = Number(arg('targetr', 2)) || 2;

const f = (x, d = 2) => (Number.isFinite(x) ? x.toFixed(d) : '—');
const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);

// ---------------------------------------------------------------------------
// data loading + timeframe construction
// ---------------------------------------------------------------------------
function parseCandles(raw) {
  const arr = Array.isArray(raw) ? raw : (raw && raw.candles) || [];
  const out = [];
  for (const c of arr) {
    const o = +c[1], h = +c[2], l = +c[3], cl = +c[4], v = +c[5];
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ t: String(c[0]), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out;
}

/** aggregate a bar series by grouping `size` consecutive bars, restarting at each new date */
function aggregate(bars, size) {
  const out = [];
  let cur = null;
  let count = 0;
  let lastDate = null;
  for (const b of bars) {
    const date = b.t.slice(0, 10);
    if (lastDate !== null && date !== lastDate) { if (cur) out.push(cur); cur = null; count = 0; }
    lastDate = date;
    if (!cur) cur = { t: b.t, open: b.open, high: b.high, low: b.low, close: b.close, volume: b.volume };
    else {
      cur.high = Math.max(cur.high, b.high);
      cur.low = Math.min(cur.low, b.low);
      cur.close = b.close;
      cur.volume += b.volume;
    }
    count++;
    if (count >= size) { out.push(cur); cur = null; count = 0; }
  }
  if (cur) out.push(cur);
  return out;
}

/** all indicators are causal: the value stored on bar i uses bars 0..i only */
function indicators(bars) {
  const n = bars.length;
  let volSum = 0;
  let ema20 = bars[0].close;
  let ema50 = bars[0].close;
  let ema200 = bars[0].close;
  const trs = [];
  let prevClose = bars[0].close;
  const k20 = 2 / 21, k50 = 2 / 51, k200 = 2 / 201;
  for (let i = 0; i < n; i++) {
    const b = bars[i];
    volSum += b.volume;
    if (i >= 20) volSum -= bars[i - 20].volume;
    b.volSMA20 = i >= 19 ? volSum / 20 : 0;
    ema20 = i === 0 ? b.close : (b.close - ema20) * k20 + ema20;
    ema50 = i === 0 ? b.close : (b.close - ema50) * k50 + ema50;
    ema200 = i === 0 ? b.close : (b.close - ema200) * k200 + ema200;
    b.ema20 = ema20; b.ema50 = ema50; b.ema200 = ema200;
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
// the five engines — each returns true when a LONG signal fires at bar i
// ---------------------------------------------------------------------------
const LOOKBACK = 20;

function hiOf(bars, i, n) {
  let hi = -Infinity;
  for (let j = i - n; j <= i - 1; j++) if (bars[j].high > hi) hi = bars[j].high;
  return hi;
}
function loOf(bars, i, n) {
  let lo = Infinity;
  for (let j = i - n; j <= i - 1; j++) if (bars[j].low < lo) lo = bars[j].low;
  return lo;
}

const ENGINES = [
  {
    key: 'E1',
    name: 'MOMENTUM',
    note: 'close above the highest high of the last 20 bars, no base requirement (what GROW does)',
    signal(bars, i, state) {
      if (i < LOOKBACK + 1) return false;
      const hi = hiOf(bars, i, LOOKBACK);
      return bars[i].close > hi && bars[i - 1].close <= hi;
    },
  },
  {
    key: 'E2',
    name: 'TIGHTBASE',
    note: 'the same break, but the 20-bar window must be a real consolidation (range <= 8%)',
    signal(bars, i, state) {
      if (i < LOOKBACK + 1) return false;
      const hi = hiOf(bars, i, LOOKBACK);
      const lo = loOf(bars, i, LOOKBACK);
      if (!(lo > 0)) return false;
      if (((hi - lo) / lo) * 100 > 8) return false;
      return bars[i].close > hi && bars[i - 1].close <= hi;
    },
  },
  {
    key: 'E3',
    name: 'RETEST',
    note: 'break, then price returns to the level and closes back above it; buy the next open',
    signal(bars, i, state) {
      if (i < LOOKBACK + 2) return false;
      // arm on a break
      const hiNow = hiOf(bars, i, LOOKBACK);
      if (bars[i].close > hiNow && bars[i - 1].close <= hiNow) { state.armedAt = i; state.level = hiNow; }
      if (state.armedAt == null) return false;
      if (i - state.armedAt > 12) { state.armedAt = null; return false; }
      if (i <= state.armedAt) return false;
      const lvl = state.level;
      // a bar that touches the level and closes back above it is the retest confirmation
      const confirmed = bars[i].low <= lvl && bars[i].close >= lvl;
      if (confirmed) { state.armedAt = null; return true; }
      if (bars[i].close < lvl * 0.97) { state.armedAt = null; } // failed, disarm
      return false;
    },
  },
  {
    key: 'E4',
    name: 'VOLUME',
    note: 'the break, but the bar volume must be >= 1.8x its 20-bar average',
    signal(bars, i, state) {
      if (i < LOOKBACK + 1) return false;
      const hi = hiOf(bars, i, LOOKBACK);
      if (!(bars[i].close > hi && bars[i - 1].close <= hi)) return false;
      const sma = bars[i].volSMA20;
      if (!(sma > 0)) return false;
      return bars[i].volume / sma >= 1.8;
    },
  },
  {
    key: 'E5',
    name: 'TREND',
    note: 'the break, but above EMA50 and EMA50 above EMA200',
    signal(bars, i, state) {
      if (i < LOOKBACK + 1) return false;
      const hi = hiOf(bars, i, LOOKBACK);
      if (!(bars[i].close > hi && bars[i - 1].close <= hi)) return false;
      return bars[i].close > bars[i].ema50 && bars[i].ema50 > bars[i].ema200;
    },
  },
];

// ---------------------------------------------------------------------------
// execution: one bracket for every engine, with excursion tracking
// ---------------------------------------------------------------------------
const TFS = {
  '15m': { dir: DIR_15M, size: 1, hold: 100, cost: 30, label: '15-minute' },
  '1h': { dir: DIR_15M, size: 4, hold: 26, cost: 30, label: '1-hour (built from 15m)' },
  '4h': { dir: DIR_15M, size: 16, hold: 8, cost: 30, label: '4-hour (built from 15m)' },
  '1d': { dir: DIR_DAILY, size: 0, hold: 20, cost: 41.56, label: '1-day' },
};

function simulate(bars, entryIdx, entryPx, stopPx, targetPx, hold) {
  const risk = entryPx - stopPx;
  if (!(risk > 0)) return null;
  let mfe = 0;
  let mae = 0;
  const end = Math.min(bars.length - 1, entryIdx + hold);
  for (let i = entryIdx; i <= end; i++) {
    const b = bars[i];
    const upR = (b.high - entryPx) / risk;
    const dnR = (entryPx - b.low) / risk;
    if (upR > mfe) mfe = upR;
    if (dnR > mae) mae = dnR;
    if (b.low <= stopPx) return { exitIdx: i, exitPx: stopPx, outcome: 'STOP', barsHeld: i - entryIdx + 1, mfe, mae };
    if (targetPx != null && b.high >= targetPx) return { exitIdx: i, exitPx: targetPx, outcome: 'TARGET', barsHeld: i - entryIdx + 1, mfe, mae };
  }
  return { exitIdx: end, exitPx: bars[end].close, outcome: 'TIME', barsHeld: end - entryIdx + 1, mfe, mae };
}

// ---------------------------------------------------------------------------
// one engine on one timeframe
// ---------------------------------------------------------------------------
function runEngine(engine, tfKey, series, hold, costBps, targetR) {
  const TGT = targetR == null ? TARGET_R : targetR;
  const trades = [];
  for (const { symbol, bars } of series) {
    const state = { armedAt: null, level: null };
    let busyUntil = -1;
    for (let i = LOOKBACK + 2; i < bars.length - 1; i++) {
      if (i <= busyUntil) continue;
      let fired = false;
      try { fired = engine.signal(bars, i, state); } catch (_) { continue; }
      if (!fired) continue;

      const entryIdx = i + 1;
      const entryPx = bars[entryIdx].open;
      const atr = bars[i].atr;
      if (!(atr > 0)) continue;
      const stopPx = entryPx - 1.5 * atr;
      const risk = entryPx - stopPx;
      if (!(risk > 0)) continue;
      // the target is a parameter because the excursion data says the average trade never
      // travels 2R in favour: MFE averages ~1.2-1.4R, so a 2R target is beyond the typical reach.
      const targetPx = TGT > 0 ? entryPx + TGT * risk : null;

      const out = simulate(bars, entryIdx, entryPx, stopPx, targetPx, hold);
      if (!out) continue;
      const grossR = (out.exitPx - entryPx) / risk;
      const costR = (costBps / 10000) * (entryPx / risk);
      trades.push({
        symbol,
        decision: bars[i].t,
        entry: bars[entryIdx].t,
        entryPx, stopPx, targetPx,
        outcome: out.outcome,
        grossR,
        costR,
        netR: grossR - costR,
        riskPct: (risk / entryPx) * 100,
        barsHeld: out.barsHeld,
        mfe: out.mfe,
        mae: out.mae,
      });
      busyUntil = Math.min(bars.length - 1, entryIdx + out.barsHeld - 1);
    }
  }
  return { trades, stats: stats(trades, costBps) };
}

function stats(trades, costBps) {
  const n = trades.length;
  if (!n) return { trades: 0 };
  let wins = 0, gw = 0, gl = 0, netR = 0, riskSum = 0, mfeSum = 0, maeSum = 0, grossSum = 0, costSum = 0;
  const oc = {};
  let mfeBefore = 0; // how often the trade was ever up 0.5R before failing
  for (const t of trades) {
    oc[t.outcome] = (oc[t.outcome] || 0) + 1;
    netR += t.netR;
    grossSum += t.grossR;
    costSum += t.costR;
    riskSum += t.riskPct;
    mfeSum += t.mfe;
    maeSum += t.mae;
    if (t.netR > 0) { wins++; gw += t.netR; } else gl += -t.netR;
    if (t.outcome === 'STOP' && t.mfe >= 0.5) mfeBefore++;
  }
  const stops = oc.STOP || 0;
  return {
    trades: n,
    winRate: (wins / n) * 100,
    netR,
    avgR: netR / n,
    avgGrossR: grossSum / n,
    avgCostR: costSum / n,
    pf: gl > 0 ? gw / gl : Infinity,
    avgRiskPct: riskSum / n,
    avgMfe: mfeSum / n,
    avgMae: maeSum / n,
    byOutcome: oc,
    giveBack: stops > 0 ? (mfeBefore / stops) * 100 : 0,
    costBps,
  };
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------
const uni = JSON.parse(fs.readFileSync(path.join(ROOT, 'data', 'universe_filtered.json'), 'utf8'))
  .stocks.map((s) => s.symbol);
const uniSet = new Set(uni);

function loadSeries(tfKey, limit) {
  const tf = TFS[tfKey];
  const files = fs.readdirSync(tf.dir).filter((x) => x.endsWith('.json'));
  const wanted = files
    .filter((x) => uniSet.has(x.replace('.json', '')) || tfKey !== '1d')
    .slice(0, limit || files.length);
  const series = [];
  for (const file of wanted) {
    let raw;
    try { raw = JSON.parse(fs.readFileSync(path.join(tf.dir, file), 'utf8')); } catch (_) { continue; }
    let bars = parseCandles(raw);
    if (tf.size > 1) bars = aggregate(bars, tf.size);
    if (bars.length < 220) continue;
    indicators(bars);
    series.push({ symbol: file.replace('.json', ''), bars });
  }
  return series;
}

const order = ONLY ? [ONLY] : ['15m', '1h', '4h', '1d'];
const results = {}; // results[tf][engine] = {stats, trades}
const meta = {};
const seriesCache = {};

for (const tfKey of order) {
  const tf = TFS[tfKey];
  const series = loadSeries(tfKey, MAX_SYMBOLS);
  seriesCache[tfKey] = series;
  const span = series.length ? series[0].bars[0].t + ' .. ' + series[0].bars[series[0].bars.length - 1].t : 'none';
  meta[tfKey] = { symbols: series.length, span, hold: tf.hold, cost: tf.cost, label: tf.label };
  results[tfKey] = {};
  process.stdout.write('\n' + '='.repeat(96) + '\n');
  process.stdout.write(tf.label + '   ' + series.length + ' symbols   ' + span + '   target ' + TARGET_R + 'R\n');
  process.stdout.write('  ' + lpad('engine', 12) + pad('trades', 8) + pad('win%', 8) + pad('grossR', 8) +
    pad('costR', 7) + pad('netR', 8) + pad('PF', 7) + pad('risk%', 7) + pad('MFE', 7) + pad('MAE', 7) + '  outcomes\n');
  for (const eng of ENGINES) {
    if (!series.length) continue;
    const r = runEngine(eng, tfKey, series, tf.hold, tf.cost);
    results[tfKey][eng.key] = r;
    const st = r.stats;
    if (!st.trades) { process.stdout.write('  ' + lpad(eng.key + ' ' + eng.name, 12) + pad('0', 8) + '\n'); continue; }
    const oc = Object.entries(st.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join(' ');
    process.stdout.write('  ' + lpad(eng.key + ' ' + eng.name, 12) + pad(st.trades, 8) +
      pad(f(st.winRate, 1), 8) + pad(f(st.avgGrossR, 3), 8) + pad(f(st.avgCostR, 3), 7) +
      pad(f(st.avgR, 3), 8) + pad(f(st.pf, 2), 7) + pad(f(st.avgRiskPct, 2), 7) +
      pad(f(st.avgMfe, 2), 7) + pad(f(st.avgMae, 2), 7) + '  ' + oc + '\n');
  }
}

// ---------------------------------------------------------------------------
// 30 reports
// ---------------------------------------------------------------------------
fs.mkdirSync(OUTDIR, { recursive: true });
let reportNo = 0;
const written = [];
function writeReport(name, body) {
  reportNo += 1;
  const file = String(reportNo).padStart(2, '0') + '-' + name + '.md';
  fs.writeFileSync(path.join(OUTDIR, file), body);
  written.push(file);
}

const today = new Date().toISOString().slice(0, 10);
const head = (title, sub) => '# ' + title + '\n\n_' + today + ' · ' + sub + '_\n\n';

// 1..5: one report per engine, all timeframes compared
for (const eng of ENGINES) {
  const L = [head(eng.key + ' ' + eng.name, eng.note), '## Across timeframes\n'];
  L.push('| TF | trades | win% | netR | avgR | PF | risk% | avg MFE | avg MAE |');
  L.push('|---|---|---|---|---|---|---|---|---|');
  for (const tfKey of order) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.stats.trades) { L.push('| ' + tfKey + ' | 0 | — | — | — | — | — | — | — |'); continue; }
    const s = r.stats;
    L.push('| ' + tfKey + ' | ' + s.trades + ' | ' + f(s.winRate, 1) + ' | ' + f(s.netR, 1) + ' | ' +
      f(s.avgR, 3) + ' | ' + f(s.pf, 2) + ' | ' + f(s.avgRiskPct, 2) + ' | ' + f(s.avgMfe, 2) + ' | ' + f(s.avgMae, 2) + ' |');
  }
  L.push('\n## Where it goes up and down\n');
  for (const tfKey of order) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.stats.trades) continue;
    const s = r.stats;
    L.push('- **' + tfKey + '** — average trade ran to **' + f(s.avgMfe, 2) + 'R** in favour and **' +
      f(-s.avgMae, 2) + 'R** against before it ended. ' +
      f(s.giveBack, 1) + '% of the stopped trades had already been up at least 0.5R.');
  }
  writeReport('engine-' + eng.key.toLowerCase() + '-' + eng.name.toLowerCase(), L.join('\n') + '\n');
}

// 6..9: one report per timeframe, all engines compared
for (const tfKey of order) {
  const m = meta[tfKey];
  const L = [head('Timeframe ' + tfKey, m.label + ' · ' + m.symbols + ' symbols · ' + m.span), '## Engines compared\n'];
  L.push('| engine | trades | win% | netR | avgR | PF | outcomes |');
  L.push('|---|---|---|---|---|---|---|');
  for (const eng of ENGINES) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.stats.trades) continue;
    const s = r.stats;
    const oc = Object.entries(s.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join(' ');
    L.push('| ' + eng.key + ' ' + eng.name + ' | ' + s.trades + ' | ' + f(s.winRate, 1) + ' | ' +
      f(s.netR, 1) + ' | ' + f(s.avgR, 3) + ' | ' + f(s.pf, 2) + ' | ' + oc + ' |');
  }
  L.push('\nExecution: stop 1.5×ATR, target +2R, next-bar open entry, hold ' + m.hold + ' bars, cost ' + m.cost + ' bps.');
  writeReport('timeframe-' + tfKey, L.join('\n') + '\n');
}

// 10..14: where the trades go wrong — exit timing by engine
for (const eng of ENGINES) {
  const L = [head('Path analysis — ' + eng.key + ' ' + eng.name, 'how far trades travel before they end'), '## MFE vs MAE in R\n'];
  L.push('| TF | avg MFE | avg MAE | MFE/MAE | stopped after being up 0.5R |');
  L.push('|---|---|---|---|---|');
  for (const tfKey of order) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.stats.trades) continue;
    const s = r.stats;
    L.push('| ' + tfKey + ' | ' + f(s.avgMfe, 2) + ' | ' + f(s.avgMae, 2) + ' | ' +
      f(s.avgMfe / Math.max(0.01, s.avgMae), 2) + ' | ' + f(s.giveBack, 1) + '% |');
  }
  L.push('\nA ratio near or above 1 means the trade typically travels as far in your favour as against it — ' +
    'the entry is not the whole problem. A ratio far below 1 means you are buying into adverse movement.');
  writeReport('path-' + eng.key.toLowerCase() + '-' + eng.name.toLowerCase(), L.join('\n') + '\n');
}

// 15: master summary
{
  const L = [head('Master summary', '5 engines × 4 timeframes on one bracket')];
  L.push('grossR is the expectancy BEFORE the round-trip cost — it says whether the entry has an ' +
    'edge at all, separate from whether the cost eats it.\n');
  L.push('| TF | engine | trades | win% | grossR | costR | netR | avgR | PF |');
  L.push('|---|---|---|---|---|---|---|---|---|');
  for (const tfKey of order) for (const eng of ENGINES) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.stats.trades) continue;
    const s = r.stats;
    L.push('| ' + tfKey + ' | ' + eng.key + ' ' + eng.name + ' | ' + s.trades + ' | ' + f(s.winRate, 1) +
      ' | ' + f(s.avgGrossR, 3) + ' | ' + f(s.avgCostR, 3) + ' | ' + f(s.netR, 1) + ' | ' +
      f(s.avgR, 3) + ' | ' + f(s.pf, 2) + ' |');
  }
  writeReport('master-summary', L.join('\n') + '\n');
}

// 16: best and worst
{
  const rows = [];
  for (const tfKey of order) for (const eng of ENGINES) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (r && r.stats.trades >= 30) rows.push({ tfKey, eng: eng.key + ' ' + eng.name, s: r.stats });
  }
  rows.sort((a, b) => b.s.pf - a.s.pf);
  const L = [head('Best and worst configurations', 'only configurations with 30+ trades'), '## Top 8 by profit factor\n'];
  L.push('| TF | engine | trades | win% | PF | avgR |');
  L.push('|---|---|---|---|---|---|');
  for (const r of rows.slice(0, 8)) L.push('| ' + r.tfKey + ' | ' + r.eng + ' | ' + r.s.trades + ' | ' +
    f(r.s.winRate, 1) + ' | ' + f(r.s.pf, 2) + ' | ' + f(r.s.avgR, 3) + ' |');
  L.push('\n## Bottom 8\n');
  L.push('| TF | engine | trades | win% | PF | avgR |');
  L.push('|---|---|---|---|---|---|');
  for (const r of rows.slice(-8)) L.push('| ' + r.tfKey + ' | ' + r.eng + ' | ' + r.s.trades + ' | ' +
    f(r.s.winRate, 1) + ' | ' + f(r.s.pf, 2) + ' | ' + f(r.s.avgR, 3) + ' |');
  writeReport('best-and-worst', L.join('\n') + '\n');
}

// 17: timeframe effect
{
  const L = [head('Does the timeframe matter?', 'the same engine, four resolutions')];
  for (const eng of ENGINES) {
    L.push('\n### ' + eng.key + ' ' + eng.name + '\n');
    L.push('| TF | trades | win% | PF | avgR |');
    L.push('|---|---|---|---|---|');
    for (const tfKey of order) {
      const r = results[tfKey] && results[tfKey][eng.key];
      if (!r || !r.stats.trades) continue;
      const s = r.stats;
      L.push('| ' + tfKey + ' | ' + s.trades + ' | ' + f(s.winRate, 1) + ' | ' + f(s.pf, 2) + ' | ' + f(s.avgR, 3) + ' |');
    }
  }
  writeReport('timeframe-effect', L.join('\n') + '\n');
}

// 18: engine effect
{
  const L = [head('Does the engine matter?', 'the same timeframe, five engines')];
  for (const tfKey of order) {
    L.push('\n### ' + tfKey + '\n');
    L.push('| engine | trades | win% | PF | avgR |');
    L.push('|---|---|---|---|---|');
    for (const eng of ENGINES) {
      const r = results[tfKey] && results[tfKey][eng.key];
      if (!r || !r.stats.trades) continue;
      const s = r.stats;
      L.push('| ' + eng.key + ' ' + eng.name + ' | ' + s.trades + ' | ' + f(s.winRate, 1) + ' | ' + f(s.pf, 2) + ' | ' + f(s.avgR, 3) + ' |');
    }
  }
  writeReport('engine-effect', L.join('\n') + '\n');
}

// 19: method
{
  const L = [head('Method', 'exactly what was measured, and what was not')];
  L.push('## Data\n');
  for (const tfKey of order) {
    const m = meta[tfKey];
    L.push('- **' + tfKey + '** — ' + m.label + ' · ' + m.symbols + ' symbols · ' + m.span);
  }
  L.push('\n1h and 4h are aggregated from the 15-minute file by grouping 4 and 16 consecutive bars from ' +
    'each session open. data/ohlcv_1h exists but covers only 2026-08-07 .. 2026-09-15, so it was not used.');
  L.push('\n## Execution\n');
  L.push('- entry: next bar open after the signal bar closes (no look-ahead)');
  L.push('- stop: entry − 1.5 × ATR(14); target: +2R');
  L.push('- ties: stop fills before target inside the same bar');
  L.push('- hold cap: 15m 100 bars, 1h 26, 4h 8, 1d 20');
  L.push('- cost: 30 bps round trip intraday, 41.56 bps daily, charged in R');
  L.push('\n## Not measured\n');
  L.push('- liquidity or slippage beyond the flat bps charge');
  L.push('- short side (these are long breakouts only)');
  L.push('- intraday fills inside a 15-minute bar (the stop/target order inside one bar is assumed)');
  writeReport('method', L.join('\n') + '\n');
}

// 20..24: per-engine failure timing
for (const eng of ENGINES) {
  const L = [head('Failure timing — ' + eng.key + ' ' + eng.name, 'how quickly losing trades die')];
  for (const tfKey of order) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.stats.trades) continue;
    const stops = r.trades.filter((t) => t.outcome === 'STOP');
    if (!stops.length) continue;
    const buckets = {};
    for (const t of stops) {
      const rel = t.barsHeld / meta[tfKey].hold;
      const b = rel <= 0.1 ? 'first 10% of hold' : rel <= 0.25 ? '10-25%' : rel <= 0.5 ? '25-50%' : 'over 50%';
      buckets[b] = (buckets[b] || 0) + 1;
    }
    L.push('\n### ' + tfKey + ' — ' + stops.length + ' stops\n');
    L.push('| when the stop hit | count | share |');
    L.push('|---|---|---|');
    for (const k of ['first 10% of hold', '10-25%', '25-50%', 'over 50%']) {
      if (!buckets[k]) continue;
      L.push('| ' + k + ' | ' + buckets[k] + ' | ' + f(buckets[k] / stops.length * 100, 1) + '% |');
    }
  }
  writeReport('failure-timing-' + eng.key.toLowerCase(), L.join('\n') + '\n');
}

// 25..29: per-engine example trades
for (const eng of ENGINES) {
  const L = [head('Examples — ' + eng.key + ' ' + eng.name, 'individual trades, for chart checking')];
  for (const tfKey of order) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (!r || !r.trades.length) continue;
    const picks = r.trades.slice().sort((a, b) => b.netR - a.netR).slice(0, 3)
      .concat(r.trades.slice().sort((a, b) => a.netR - b.netR).slice(0, 3));
    L.push('\n### ' + tfKey + '\n');
    L.push('| symbol | decision | entry | entry px | stop | target | outcome | R | bars | MFE | MAE |');
    L.push('|---|---|---|---|---|---|---|---|---|---|---|');
    for (const t of picks) {
      L.push('| ' + t.symbol + ' | ' + t.decision + ' | ' + t.entry + ' | ' + f(t.entryPx) + ' | ' +
        f(t.stopPx) + ' | ' + f(t.targetPx) + ' | ' + t.outcome + ' | ' + f(t.netR, 2) + ' | ' +
        t.barsHeld + ' | ' + f(t.mfe, 2) + ' | ' + f(t.mae, 2) + ' |');
    }
  }
  writeReport('examples-' + eng.key.toLowerCase(), L.join('\n') + '\n');
}

// 30: what the evidence says
{
  const rows = [];
  for (const tfKey of order) for (const eng of ENGINES) {
    const r = results[tfKey] && results[tfKey][eng.key];
    if (r && r.stats.trades >= 30) rows.push({ tfKey, eng: eng.key + ' ' + eng.name, s: r.stats });
  }
  const passing = rows.filter((r) => r.s.pf >= 1.0).sort((a, b) => b.s.pf - a.s.pf);
  const L = [head('What the evidence says', 'the honest verdict across all 20 combinations')];
  L.push('Configurations with 30+ trades: **' + rows.length + '**. Clearing PF 1.0: **' + passing.length + '**.\n');
  if (passing.length) {
    L.push('| TF | engine | trades | win% | PF | avgR |');
    L.push('|---|---|---|---|---|---|');
    for (const r of passing) L.push('| ' + r.tfKey + ' | ' + r.eng + ' | ' + r.s.trades + ' | ' +
      f(r.s.winRate, 1) + ' | ' + f(r.s.pf, 2) + ' | ' + f(r.s.avgR, 3) + ' |');
  } else {
    L.push('**No configuration clears PF 1.0.** The breakout entry has no measured edge on this corpus ' +
      'at any of the four resolutions.');
  }
  // ---- target sweep: does a nearer or further target rescue it? ----
  const sweepTfs = order.filter((t) => t !== '15m' && seriesCache[t]);
  if (sweepTfs.length) {
    L.push('\n## Target sweep — is the 2R target the problem?\n');
    L.push('The excursion data says the average trade never travels 2R in favour, so the target was ' +
      'swept. Gross R is before cost.\n');
    L.push('| TF | engine | target | trades | win% | grossR | costR | netR | PF |');
    L.push('|---|---|---|---|---|---|---|---|---|');
    for (const tfKey of sweepTfs) {
      for (const eng of ENGINES) {
        if (eng.key !== 'E4' && eng.key !== 'E5') continue;
        for (const tr of [1.5, 2, 3]) {
          const r = runEngine(eng, tfKey, seriesCache[tfKey], TFS[tfKey].hold, TFS[tfKey].cost, tr);
          if (!r.stats.trades) continue;
          const s = r.stats;
          L.push('| ' + tfKey + ' | ' + eng.key + ' ' + eng.name + ' | ' + tr + 'R | ' + s.trades + ' | ' +
            f(s.winRate, 1) + ' | ' + f(s.avgGrossR, 3) + ' | ' + f(s.avgCostR, 3) + ' | ' +
            f(s.avgR, 3) + ' | ' + f(s.pf, 2) + ' |');
        }
      }
    }
    L.push('\nReproduce with: `node backtest/multiEngineStudy.js --only=<tf> --targetr=<R>`');
  }

  L.push('\n## The pattern in the failures\n');
  const giveBacks = rows.map((r) => r.s.giveBack).filter((x) => Number.isFinite(x));
  if (giveBacks.length) {
    const avg = giveBacks.reduce((a, b) => a + b, 0) / giveBacks.length;
    L.push('- On average **' + f(avg, 1) + '%** of stopped trades had already been at least **+0.5R in ' +
      'profit** before failing. The entries are often right early and the exit gives it back.');
  }
  const ratios = rows.map((r) => r.s.avgMfe / Math.max(0.01, r.s.avgMae));
  if (ratios.length) {
    const avg = ratios.reduce((a, b) => a + b, 0) / ratios.length;
    L.push('- Average MFE/MAE ratio across configurations: **' + f(avg, 2) + '**. ' +
      (avg < 1 ? 'Below 1 means the average trade goes further against you than for you from the entry — ' +
        'the entry timing itself is the defect, not the exit.' : 'At or above 1, so the entries do see favourable excursion.'));
  }
  writeReport('verdict', L.join('\n') + '\n');
}

process.stdout.write('\n\n' + '='.repeat(96) + '\n');
process.stdout.write('wrote ' + written.length + ' reports to reports/breakout/\n');
for (const w of written) process.stdout.write('  ' + w + '\n');
