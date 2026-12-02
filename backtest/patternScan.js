'use strict';

/**
 * backtest/patternScan.js — SCORE EVERY PATTERN ON THE SAME OUTCOME, RANK THEM.
 *
 * A pattern is only worth having if it beats the base rate on the same exit, on the same
 * corpus, and in BOTH halves of the sample. This script runs ~20 textbook shapes through one
 * outcome — entry next open, +8% target, 2xATR14 stop, 30-session time exit — so the ranking
 * is like-for-like rather than one study per pattern.
 *
 * THE MULTIPLE-TESTING PROBLEM IS REAL HERE. Scanning 20 patterns over 444k days produces
 * flattering cells by construction. So every row is split in-sample / out-of-sample, and the
 * "best" list only admits patterns that (a) fire at least --minn times and (b) hold at least
 * 90% of their in-sample target rate out of sample.
 *
 * Run: node backtest/patternScan.js [--symbols=900] [--minn=300]
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');
const { PATTERNS } = require('../strategy-core/patternLibrary');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const TARGET_PCT = Number(arg('target', 8));
const MAX_HOLD = Number(arg('hold', 30));
const STOP_ATR = Number(arg('stopatr', 2));
const COST_BPS = Number(arg('cost', 12.5));
const MIN_N = Number(arg('minn', 300));
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
const SPLIT = '2025-04-01';
const WARMUP = 215;

function readSessions(file) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const c = raw && raw.candles;
  if (!Array.isArray(c) || c.length < WARMUP + 2) return null;
  const out = [];
  for (const k of c) {
    const o = +k[1], h = +k[2], l = +k[3], cl = +k[4], v = +k[5];
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ date: String(k[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= WARMUP + 2 ? out : null;
}

function emaSeries(closes, p) {
  const k = 2 / (p + 1);
  const out = new Array(closes.length);
  let v = closes[0]; out[0] = v;
  for (let i = 1; i < closes.length; i++) { v = (closes[i] - v) * k + v; out[i] = v; }
  return out;
}

function rollingMax(arr, w) {
  const out = new Array(arr.length).fill(null);
  const dq = [];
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
  const dq = [];
  for (let i = 0; i < arr.length; i++) {
    while (dq.length && arr[dq[dq.length - 1]] >= arr[i]) dq.pop();
    dq.push(i);
    if (dq[0] <= i - w) dq.shift();
    if (i >= w - 1) out[i] = arr[dq[0]];
  }
  return out;
}

function indexMap() {
  const ss = readSessions(INDEX_FILE);
  if (!ss) return null;
  const closes = ss.map((s) => s.close);
  const m = new Map();
  for (let i = 0; i < ss.length; i++) {
    m.set(ss[i].date, { ret60: i >= 60 ? ((closes[i] / closes[i - 60]) - 1) * 100 : null });
  }
  return m;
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

function simulate(ss, n, atr) {
  const ei = n + 1;
  if (ei >= ss.length) return null;
  const entry = ss[ei].open;
  if (!(entry > 0) || !(atr > 0)) return null;
  const stop = entry - STOP_ATR * atr;
  if (!(stop > 0) || stop >= entry) return null;
  const risk = entry - stop;
  const riskPct = (risk / entry) * 100;
  if (riskPct < 0.5 || riskPct > 15) return null;
  const target = entry * (1 + TARGET_PCT / 100);
  const targetR = (target - entry) / risk;
  const costR = (COST_BPS / 10000) * (100 / riskPct);
  const end = Math.min(ss.length, ei + MAX_HOLD);
  let hi = -Infinity, lo = Infinity;
  for (let i = ei; i < end; i++) {
    if (ss[i].high > hi) hi = ss[i].high;
    if (ss[i].low < lo) lo = ss[i].low;
  }
  const mfePct = ((hi / entry) - 1) * 100;
  const maePct = ((lo / entry) - 1) * 100;
  for (let i = ei; i < end; i++) {
    const s = ss[i];
    if (s.low <= stop) return { outcome: 'STOP', r: -1 - costR, riskPct, mfePct, maePct, targetR };
    if (s.high >= target) return { outcome: 'TARGET', r: targetR - costR, riskPct, mfePct, maePct, targetR };
  }
  return { outcome: 'TIME', r: (ss[end - 1].close - entry) / risk - costR, riskPct, mfePct, maePct, targetR };
}

function emptyAgg() { return { n: 0, t: 0, s: 0, tm: 0, net: 0, pos: 0, neg: 0, mfe: 0, mae: 0 }; }
function add(a, x) {
  a.n++; a.net += x.r;
  if (x.outcome === 'TARGET') a.t++;
  if (x.outcome === 'STOP') a.s++;
  if (x.outcome === 'TIME') a.tm++;
  if (x.r > 0) a.pos += x.r; else a.neg += Math.abs(x.r);
  a.mfe += x.mfePct; a.mae += x.maePct;
}
function fin(a) {
  const n = a.n;
  return {
    n,
    targetRate: n ? (a.t / n) * 100 : null,
    stopRate: n ? (a.s / n) * 100 : null,
    timeRate: n ? (a.tm / n) * 100 : null,
    avgR: n ? a.net / n : null,
    pf: a.neg > 0 ? a.pos / a.neg : (a.pos > 0 ? Infinity : null),
    mfePct: n ? a.mfe / n : null,
    edge: a.mae !== 0 ? a.mfe / Math.abs(a.mae) : null,
  };
}

const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);
const f = (v, d = 2) => (v == null || !isFinite(v)) ? '—' : Number(v).toFixed(d);

function main() {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const symbols = MAX_SYMBOLS ? uni.slice(0, MAX_SYMBOLS) : uni;
  const names = Object.keys(PATTERNS);

  const acc = {};
  for (const k of names) acc[k] = { formed: 0, all: emptyAgg(), is: emptyAgg(), oos: emptyAgg() };
  const baseAll = emptyAgg(), baseIs = emptyAgg(), baseOos = emptyAgg();
  let days = 0, symbolsUsed = 0, firstDate = null, lastDate = null;

  for (const symbol of symbols) {
    const ss = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (!ss) continue;
    symbolsUsed++;
    const closes = ss.map((s) => s.close);
    const e20 = emaSeries(closes, 20), e50 = emaSeries(closes, 50), e200 = emaSeries(closes, 200);
    const atr14 = atrSeries(ss, 14);
    const hi250 = rollingMax(ss.map((s) => s.high), 250);

    for (let n = WARMUP; n < ss.length - 1; n++) {
      if (!(atr14[n] > 0)) continue;
      const res = simulate(ss, n, atr14[n]);
      if (!res) continue;
      days++;
      const date = ss[n].date;
      if (!firstDate) firstDate = date;
      lastDate = date;
      add(baseAll, res);
      add(date < SPLIT ? baseIs : baseOos, res);

      const ctx = { ema20: e20[n], ema20Prev: e20[n - 1], ema50: e50[n], ema200: e200[n], hi250: hi250[n] };
      for (const name of names) {
        const r = PATTERNS[name].fn(ss.slice(Math.max(0, n - 90), n + 1), { ctx });
        if (!r) continue;
        acc[name].formed++;
        if (!r.hit) continue;
        add(acc[name].all, res);
        add(date < SPLIT ? acc[name].is : acc[name].oos, res);
      }
    }
  }

  const base = fin(baseAll);
  console.log('='.repeat(120));
  console.log('PATTERN SWEEP — every shape scored on ONE outcome');
  console.log('  corpus   ' + symbolsUsed + ' symbols · ' + days + ' candidate days · ' + firstDate + ' → ' + lastDate);
  console.log('  exit     entry next open · target +' + TARGET_PCT + '% · stop ' + STOP_ATR +
    '×ATR14 · time exit ' + MAX_HOLD + ' sessions · ' + COST_BPS + ' bps');
  console.log('  split    in-sample < ' + SPLIT + ' ≤ out-of-sample');
  console.log('='.repeat(120));
  console.log('\nBASE RATE (any stock, any day): target ' + f(base.targetRate, 1) + '%   stop ' +
    f(base.stopRate, 1) + '%   time ' + f(base.timeRate, 1) + '%   avgR ' + f(base.avgR, 3) +
    '   PF ' + f(base.pf) + '\n');

  const rows = names.map((name) => {
    const a = acc[name];
    const c = fin(a.all), i = fin(a.is), o = fin(a.oos);
    return {
      name,
      note: PATTERNS[name].note,
      formed: a.formed,
      formedPct: (a.formed / days) * 100,
      ...c,
      isT: i.targetRate, oosT: o.targetRate,
      lift: base.targetRate ? c.targetRate / base.targetRate : null,
      stable: (i.targetRate != null && o.targetRate != null) ? o.targetRate >= i.targetRate * 0.9 : false,
    };
  }).filter((r) => r.n > 0);

  // ---- all patterns, sorted by PF ----
  rows.sort((a, b) => (b.pf || 0) - (a.pf || 0));
  console.log('-'.repeat(120));
  console.log('ALL PATTERNS — sorted by profit factor');
  console.log('  ' + lpad('pattern', 18) + lpad('what it is', 42) + pad('n', 8) + pad('target%', 9) +
    pad('lift', 7) + pad('stop%', 7) + pad('avgR', 7) + pad('PF', 7) + pad('IS', 6) + pad('OOS', 6) + pad('edge', 6));
  for (const r of rows) {
    console.log('  ' + lpad(r.name, 18) + lpad(r.note, 42) + pad(r.n, 8) + pad(f(r.targetRate, 1), 9) +
      pad(r.lift ? '×' + f(r.lift, 2) : '—', 7) + pad(f(r.stopRate, 1), 7) + pad(f(r.avgR, 3), 7) +
      pad(f(r.pf), 7) + pad(f(r.isT, 1), 6) + pad(f(r.oosT, 1), 6) + pad(f(r.edge), 6) +
      (r.stable ? '' : '  ← not stable'));
  }

  // ---- the honest ranking ----
  const qualified = rows.filter((r) => r.n >= MIN_N && r.stable && r.pf > base.pf);
  console.log('\n' + '='.repeat(120));
  console.log('BEST — n ≥ ' + MIN_N + ', holds out-of-sample (≥90% of IS), and beats the base PF of ' + f(base.pf));
  console.log('='.repeat(120));
  if (!qualified.length) {
    console.log('  none. no pattern survives the trade-count floor, the out-of-sample hold and the base rate.');
  } else {
    console.log('  ' + lpad('pattern', 18) + pad('n', 8) + pad('target%', 9) + pad('lift', 7) +
      pad('avgR', 7) + pad('PF', 7) + pad('IS', 6) + pad('OOS', 6) + pad('edge', 6));
    for (const r of qualified) {
      console.log('  ' + lpad(r.name, 18) + pad(r.n, 8) + pad(f(r.targetRate, 1), 9) + pad('×' + f(r.lift, 2), 7) +
        pad(f(r.avgR, 3), 7) + pad(f(r.pf), 7) + pad(f(r.isT, 1), 6) + pad(f(r.oosT, 1), 6) + pad(f(r.edge), 6));
    }
    const top = qualified[0];
    console.log('\n  BEST SINGLE PATTERN: ' + top.name + ' — ' + top.note);
    console.log('    ' + top.n + ' signals · target ' + f(top.targetRate, 1) + '% (×' + f(top.lift, 2) +
      ') · stopped ' + f(top.stopRate, 1) + '% · avgR ' + f(top.avgR, 3) + ' · PF ' + f(top.pf));
    console.log('    in-sample ' + f(top.isT, 1) + '% → out-of-sample ' + f(top.oosT, 1) + '%');
    console.log('    does it clear PF 1.5? ' + (top.pf >= 1.5 ? 'YES' : 'NO, best found is ' + f(top.pf)));
  }

  // ---------------------------------------------------------------------
  // COMBINATIONS — the top patterns with the two conditions that measured positive
  // ---------------------------------------------------------------------
  const top3 = qualified.slice(0, 3).map((r) => r.name);
  let comboRows = [];
  if (top3.length) {
    const idx = indexMap();
    const cAgg = new Map();
    const bump = (key, res, date) => {
      let a = cAgg.get(key);
      if (!a) { a = { all: emptyAgg(), is: emptyAgg(), oos: emptyAgg() }; cAgg.set(key, a); }
      add(a.all, res); add(date < SPLIT ? a.is : a.oos, res);
    };

    for (const symbol of symbols) {
      const ss = readSessions(path.join(DAILY_DIR, symbol + '.json'));
      if (!ss) continue;
      const closes = ss.map((s) => s.close);
      const e20 = emaSeries(closes, 20), e50 = emaSeries(closes, 50), e200 = emaSeries(closes, 200);
      const atr14 = atrSeries(ss, 14);
      const hi250 = rollingMax(ss.map((s) => s.high), 250);
      const hi30 = rollingMax(ss.map((s) => s.high), 30);
      const lo30 = rollingMin(ss.map((s) => s.low), 30);

      for (let n = WARMUP; n < ss.length - 1; n++) {
        if (!(atr14[n] > 0)) continue;
        const res = simulate(ss, n, atr14[n]);
        if (!res) continue;
        const date = ss[n].date;
        const d = ss[n];
        const fromHigh = hi250[n] ? ((d.close / hi250[n]) - 1) * 100 : null;
        const atHigh = fromHigh != null && fromHigh >= -1;
        const i = idx ? idx.get(date) : null;
        const rs60 = (i && i.ret60 != null && ss[n - 60]) ? (((d.close / ss[n - 60].close) - 1) * 100) - i.ret60 : null;
        const rs25 = rs60 != null && rs60 >= 25;
        const base30 = (hi30[n] && lo30[n]) ? ((hi30[n] - lo30[n]) / lo30[n]) * 100 : null;
        const wide = base30 != null && base30 >= 25;
        const ctx = { ema20: e20[n], ema20Prev: e20[n - 1], ema50: e50[n], ema200: e200[n], hi250: hi250[n] };

        for (const name of top3) {
          const r = PATTERNS[name].fn(ss.slice(Math.max(0, n - 90), n + 1), { ctx });
          if (!r || !r.hit) continue;
          bump(name, res, date);
          if (atHigh) bump(name + ' + at 52w high', res, date);
          if (rs25) bump(name + ' + RS>=25%', res, date);
          if (wide) bump(name + ' + base>=25%', res, date);
          if (atHigh && rs25) bump(name + ' + at high + RS>=25%', res, date);
        }
      }
    }

    comboRows = [...cAgg.entries()].map(([name, a]) => {
      const c = fin(a.all), ii = fin(a.is), oo = fin(a.oos);
      return {
        name, ...c, isT: ii.targetRate, oosT: oo.targetRate,
        isPF: ii.pf, oosPF: oo.pf, isAvgR: ii.avgR, oosAvgR: oo.avgR, isN: ii.n, oosN: oo.n,
        lift: base.targetRate ? c.targetRate / base.targetRate : null,
      };
    }).filter((r) => r.n >= 60).sort((a, b) => (b.pf || 0) - (a.pf || 0));

    console.log('\n' + '='.repeat(120));
    console.log('COMBINATIONS — the best patterns plus the conditions that measured positive (n ≥ 60)');
    console.log('='.repeat(120));
    console.log('  ' + lpad('combination', 40) + pad('n', 7) + pad('target%', 8) + pad('stop%', 7) +
      pad('avgR', 7) + pad('PF', 6) + pad('IS n', 6) + pad('IS PF', 7) + pad('OOS n', 7) + pad('OOS PF', 7));
    for (const r of comboRows) {
      console.log('  ' + lpad(r.name, 40) + pad(r.n, 7) + pad(f(r.targetRate, 1), 8) +
        pad(f(r.stopRate, 1), 7) + pad(f(r.avgR, 3), 7) + pad(f(r.pf), 6) +
        pad(r.isN, 6) + pad(f(r.isPF), 7) + pad(r.oosN, 7) + pad(f(r.oosPF), 7));
    }
    const champ = comboRows.filter((r) => r.n >= 300 && r.pf > 1.3)[0];
    if (champ) {
      console.log('\n  BEST COMBINATION: ' + champ.name);
      console.log('    ' + champ.n + ' signals · target ' + f(champ.targetRate, 1) + '% · avgR ' +
        f(champ.avgR, 3) + ' · PF ' + f(champ.pf));
      console.log('    in-sample  ' + champ.isN + ' trades · PF ' + f(champ.isPF) + ' · avgR ' + f(champ.isAvgR, 3));
      console.log('    out-sample ' + champ.oosN + ' trades · PF ' + f(champ.oosPF) + ' · avgR ' + f(champ.oosAvgR, 3));
    } else {
      console.log('\n  no combination reaches n ≥ 300 at PF > 1.3.');
    }
  }

  const outPath = path.join(ROOT, 'data', 'backtests', 'pattern_scan.json');
  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.writeFileSync(outPath, JSON.stringify({
    generatedAt: new Date().toISOString(),
    config: { TARGET_PCT, MAX_HOLD, STOP_ATR, COST_BPS, split: SPLIT, minN: MIN_N },
    base, days, symbolsUsed, rows: rows.map(({ note, ...r }) => r), qualified, comboRows,
  }, null, 1));
  console.log('\n  written → ' + path.relative(ROOT, outPath));
}

main();
