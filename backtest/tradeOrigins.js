'use strict';

/**
 * backtest/tradeOrigins.js — WHERE DID THE TRADES FORM?
 *
 * The harness records every fill (symbol, decision day, entry, exit, outcome). That answers
 * "what happened", not "where". This joins each trade back to its own daily series and to the
 * pattern library, and reports the four things that locate a trade:
 *
 *   WHERE   distance from the 52-week high / ATR regime / base width at the decision day
 *   WHICH   which chart pattern (if any) was present at that day
 *   WHEN    which month and year the signals clustered in
 *   WHAT    the concrete names and dates, not just aggregates
 *
 * Every bucket is scored, so the report says not only where trades formed but which locations
 * actually paid.
 *
 * Run: node backtest/tradeOrigins.js [--engine=CODEX] [--top=15]
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');
const RESULTS = path.join(ROOT, 'data', 'backtests', 'daily_swing_results.json');
const { PATTERNS } = require('../strategy-core/patternLibrary');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const ENGINE = String(arg('engine', 'CODEX')).toUpperCase();
const TOP = Number(arg('top', 15));

const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);
const f = (v, d = 2) => (v == null || !isFinite(v)) ? '—' : Number(v).toFixed(d);

const seriesCache = new Map();
function loadSeries(symbol) {
  if (seriesCache.has(symbol)) return seriesCache.get(symbol);
  let out = null;
  try {
    const raw = JSON.parse(fs.readFileSync(path.join(DAILY_DIR, symbol + '.json'), 'utf8'));
    const c = raw && raw.candles;
    if (Array.isArray(c)) {
      out = [];
      for (const k of c) {
        const o = +k[1], h = +k[2], l = +k[3], cl = +k[4], v = +k[5];
        if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
        out.push({ date: String(k[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
      }
    }
  } catch (_) { out = null; }
  seriesCache.set(symbol, out);
  return out;
}

let indexRet = null;
function indexReturns() {
  if (indexRet) return indexRet;
  const ss = loadSeries('NIFTYBEES');
  indexRet = new Map();
  if (!ss) return indexRet;
  const closes = ss.map((s) => s.close);
  for (let i = 0; i < ss.length; i++) {
    indexRet.set(ss[i].date, i >= 60 ? ((closes[i] / closes[i - 60]) - 1) * 100 : null);
  }
  return indexRet;
}

/** everything knowable about the decision day, located on that symbol's own history */
function locate(trade) {
  const ss = loadSeries(trade.symbol);
  if (!ss) return null;
  let n = -1;
  for (let i = ss.length - 1; i >= 0; i--) if (ss[i].date === trade.decisionDay) { n = i; break; }
  if (n < 0) return null;

  const hi250 = Math.max(...ss.slice(Math.max(0, n - 249), n + 1).map((s) => s.high));
  const hi30 = Math.max(...ss.slice(Math.max(0, n - 29), n).map((s) => s.high));
  const lo30 = Math.min(...ss.slice(Math.max(0, n - 29), n).map((s) => s.low));
  const d = ss[n];

  let atr = 0;
  const from = Math.max(1, n - 13);
  let cnt = 0;
  for (let i = from; i <= n; i++) {
    const pc = ss[i - 1].close;
    atr += Math.max(ss[i].high - ss[i].low, Math.abs(ss[i].high - pc), Math.abs(ss[i].low - pc));
    cnt++;
  }
  atr = cnt ? atr / cnt : 0;

  const ir = indexReturns();
  const idx = ir.get(d.date);
  const stockRet = n >= 60 ? ((d.close / ss[n - 60].close) - 1) * 100 : null;
  const rs60 = (idx != null && stockRet != null) ? stockRet - idx : null;

  // which patterns were present on the decision day
  const ctx = {};
  const win = ss.slice(Math.max(0, n - 90), n + 1);
  const hits = [];
  for (const [name, def] of Object.entries(PATTERNS)) {
    const r = def.fn(win, { ctx });
    if (r && r.hit) hits.push(name);
  }

  return {
    fromHigh: ((d.close / hi250) - 1) * 100,
    atrPct: (atr / d.close) * 100,
    baseRange30: (hi30 && lo30) ? ((hi30 - lo30) / lo30) * 100 : null,
    rs60,
    patterns: hits,
    close: d.close,
  };
}

function emptyAgg() { return { n: 0, wins: 0, net: 0, pos: 0, neg: 0, stop: 0, t1: 0, t2: 0, hold: 0 }; }
function add(a, t) {
  a.n++; a.net += t.r;
  if (t.r > 0) { a.wins++; a.pos += t.r; } else a.neg += Math.abs(t.r);
  if (t.outcome === 'STOP') a.stop++;
  if (t.outcome === 'T1') a.t1++;
  if (t.outcome === 'T2') a.t2++;
  if (t.outcome === 'MAX_HOLD') a.hold++;
}
function fin(a) {
  return {
    n: a.n,
    winRate: a.n ? (a.wins / a.n) * 100 : null,
    avgR: a.n ? a.net / a.n : null,
    pf: a.neg > 0 ? a.pos / a.neg : (a.pos > 0 ? Infinity : null),
    netR: a.net,
    stopRate: a.n ? (a.stop / a.n) * 100 : null,
  };
}

const BUCKETS = [
  ['fromHigh', 'distance from the 52-week high', [
    ['AT the high (≥ -1%)', (v) => v >= -1],
    ['-1% to -5%', (v) => v < -1 && v >= -5],
    ['-5% to -15%', (v) => v < -5 && v >= -15],
    ['below -15%', (v) => v < -15],
  ]],
  ['atrPct', 'daily range at the signal (ATR %)', [
    ['< 2%', (v) => v < 2],
    ['2–3%', (v) => v >= 2 && v < 3],
    ['3–4.5%', (v) => v >= 3 && v < 4.5],
    ['≥ 4.5%', (v) => v >= 4.5],
  ]],
  ['baseRange30', '30-session base width', [
    ['tight < 12%', (v) => v < 12],
    ['12–20%', (v) => v >= 12 && v < 20],
    ['20–30%', (v) => v >= 20 && v < 30],
    ['wide ≥ 30%', (v) => v >= 30],
  ]],
  ['rs60', 'relative strength vs the index', [
    ['lagging < 0', (v) => v < 0],
    ['0–10%', (v) => v >= 0 && v < 10],
    ['10–25%', (v) => v >= 10 && v < 25],
    ['leader ≥ 25%', (v) => v >= 25],
  ]],
];

function main() {
  const raw = JSON.parse(fs.readFileSync(RESULTS, 'utf8'));
  const eng = raw.engines.find((e) => e.key === ENGINE && e.costBps === 12.5) ||
              raw.engines.find((e) => e.key === ENGINE);
  if (!eng) { console.error('no engine ' + ENGINE + ' in ' + path.relative(ROOT, RESULTS)); process.exit(2); }

  const trades = eng.trades.slice();
  const located = [];
  for (const t of trades) {
    const loc = locate(t);
    if (loc) located.push(Object.assign({}, t, loc));
  }

  const all = emptyAgg();
  for (const t of located) add(all, t);
  const overall = fin(all);

  const dates = located.map((t) => t.decisionDay).sort();
  const uniN = typeof raw.universe === 'number' ? raw.universe
    : (raw.universe && (raw.universe.withData || raw.universe.requested || raw.universe.count)) || '?';

  console.log('='.repeat(112));
  console.log('WHERE THE TRADES FORMED — ' + ENGINE + ' (' + path.relative(ROOT, RESULTS) + ')');
  console.log('  signals ' + eng.signals + ' · filled ' + trades.length + ' · located ' + located.length +
    ' · ' + uniN + ' universe · ' + raw.costs.join('/') + ' bps');
  console.log('  calendar ' + (dates.length ? dates[0] + ' → ' + dates[dates.length - 1] : '—'));
  // The harness charges the round trip once, as R. Rows below are GROSS of that charge, so
  // state the bill explicitly rather than leaving two different numbers in the same repo.
  const costBps = eng.costBps != null ? eng.costBps : raw.costs[raw.costs.length - 1];
  const totalCost = located.reduce((s, t) => s + (costBps / 10000) * (100 / (t.riskPct || 1)), 0);
  console.log('  result   ' + overall.n + ' trades · win ' + f(overall.winRate, 1) + '% · grossR ' +
    f(overall.netR, 2) + ' · avgR ' + f(overall.avgR, 3) + ' · PF ' + f(overall.pf) +
    ' · stopped ' + f(overall.stopRate, 1) + '%');
  console.log('           cost ' + costBps + ' bps round trip = ' + f(-totalCost, 2) +
    'R → NET ' + f(overall.netR - totalCost, 2) + 'R across ' + overall.n + ' trades');
  console.log('='.repeat(112));

  // ---------- WHERE ----------
  for (const [key, label, list] of BUCKETS) {
    console.log('\n' + label + '  [' + key + ']');
    console.log('  ' + lpad('bucket', 26) + pad('trades', 8) + pad('share', 8) + pad('win%', 7) +
      pad('avgR', 7) + pad('PF', 7) + pad('grossR', 9) + pad('stopped', 9));
    for (const [bLabel, test] of list) {
      const a = emptyAgg();
      for (const t of located) {
        const v = t[key];
        if (v == null || !test(v)) continue;
        add(a, t);
      }
      const c = fin(a);
      if (!c.n) continue;
      console.log('  ' + lpad(bLabel, 26) + pad(c.n, 8) + pad(f((c.n / located.length) * 100, 0) + '%', 8) +
        pad(f(c.winRate, 1), 7) + pad(f(c.avgR, 3), 7) + pad(f(c.pf), 7) + pad(f(c.netR, 2), 9) +
        pad(f(c.stopRate, 1) + '%', 9));
    }
  }

  // ---------- WHICH ----------
  const patAgg = new Map();
  for (const t of located) {
    const tags = t.patterns.length ? t.patterns : ['(no pattern)'];
    for (const p of tags) {
      if (!patAgg.has(p)) patAgg.set(p, emptyAgg());
      add(patAgg.get(p), t);
    }
  }
  const patRows = [...patAgg.entries()].map(([k, a]) => ({ name: k, ...fin(a) }))
    .sort((a, b) => b.n - a.n);
  console.log('\nWHICH pattern was present on the decision day (a trade can carry several)');
  console.log('  ' + lpad('pattern', 26) + pad('trades', 8) + pad('share', 8) + pad('win%', 7) +
    pad('avgR', 7) + pad('PF', 7) + pad('grossR', 9));
  for (const r of patRows) {
    console.log('  ' + lpad(r.name, 26) + pad(r.n, 8) + pad(f((r.n / located.length) * 100, 0) + '%', 8) +
      pad(f(r.winRate, 1), 7) + pad(f(r.avgR, 3), 7) + pad(f(r.pf), 7) + pad(f(r.netR, 2), 9));
  }

  // ---------- WHEN ----------
  const months = new Map();
  for (const t of located) {
    const m = String(t.decisionDay).slice(0, 7);
    if (!months.has(m)) months.set(m, emptyAgg());
    add(months.get(m), t);
  }
  const monthRows = [...months.entries()].sort((a, b) => (a[0] < b[0] ? -1 : 1));
  console.log('\nWHEN the signals formed (month of the decision day)');
  const line = [];
  for (const [m, a] of monthRows) {
    const c = fin(a);
    line.push(m + ' ' + c.n + 'tr ' + f(c.netR, 1) + 'R');
  }
  // wrap the timeline so it stays readable
  for (let i = 0; i < line.length; i += 4) console.log('  ' + line.slice(i, i + 4).join('   '));

  // ---------- WHAT ----------
  const symAgg = new Map();
  for (const t of located) {
    if (!symAgg.has(t.symbol)) symAgg.set(t.symbol, emptyAgg());
    add(symAgg.get(t.symbol), t);
  }
  const symRows = [...symAgg.entries()].map(([k, a]) => ({ symbol: k, ...fin(a) }))
    .sort((a, b) => b.n - a.n);
  console.log('\nWHICH names, most repeated (' + symRows.length + ' distinct symbols)');
  console.log('  ' + lpad('symbol', 14) + pad('trades', 8) + pad('win%', 7) + pad('grossR', 9) + pad('PF', 7));
  for (const r of symRows.slice(0, TOP)) {
    console.log('  ' + lpad(r.symbol, 14) + pad(r.n, 8) + pad(f(r.winRate, 1), 7) +
      pad(f(r.netR, 2), 9) + pad(f(r.pf), 7));
  }

  // ---------- the actual trades ----------
  const byR = located.slice().sort((a, b) => b.r - a.r);
  console.log('\nTHE CONCRETE TRADES — best and worst by R');
  console.log('  ' + lpad('symbol', 12) + lpad('decision', 12) + lpad('entry', 9) + lpad('exit', 9) +
    lpad('R', 7) + lpad('held', 6) + '  ' + lpad('outcome', 9) + lpad('fromHigh', 9) + '  patterns');
  const show = byR.slice(0, Math.min(8, TOP)).concat(byR.slice(-Math.min(8, TOP)));
  for (const t of show) {
    console.log('  ' + lpad(t.symbol, 12) + lpad(t.decisionDay, 12) + lpad(f(t.entry, 2), 9) +
      lpad(f(t.exit, 2), 9) + lpad(f(t.r, 2), 7) + lpad(t.sessionsHeld, 6) + '  ' +
      lpad(t.outcome, 9) + lpad(f(t.fromHigh, 1) + '%', 9) + '  ' + (t.patterns.join(',') || '—'));
  }

  const outPath = path.join(ROOT, 'data', 'backtests', 'trade_origins.json');
  fs.writeFileSync(outPath, JSON.stringify({
    generatedAt: new Date().toISOString(),
    engine: ENGINE,
    overall,
    trades: located.map((t) => ({
      symbol: t.symbol, decisionDay: t.decisionDay, entry: t.entry, exit: t.exit,
      outcome: t.outcome, r: t.r, sessionsHeld: t.sessionsHeld,
      fromHigh: t.fromHigh, atrPct: t.atrPct, baseRange30: t.baseRange30, rs60: t.rs60,
      patterns: t.patterns,
    })),
    byMonth: monthRows.map(([m, a]) => ({ month: m, ...fin(a) })),
    bySymbol: symRows,
    byPattern: patRows,
  }, null, 1));
  console.log('\n  written → ' + path.relative(ROOT, outPath));
}

main();
