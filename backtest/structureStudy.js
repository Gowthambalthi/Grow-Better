'use strict';

/**
 * backtest/structureStudy.js — IS THE OLD DETECTOR A BREAKOUT AT ALL?
 *
 * The operator's complaint: "it's not a breakout, it's doing just swing high and swing low".
 * That is a falsifiable claim about the DETECTOR, so it is measured here rather than argued.
 *
 * Four definitions are compared on the same symbols, the same days and the same forward windows:
 *
 *   BASE       every day. This is the null model: what a coin-flip entry earns.
 *   NAIVE-15   the OLD definition: close above the highest high of the previous 15 sessions.
 *              No touch requirement, no pattern, no measured move.
 *   NAIVE-60   the same rule over 60 sessions, i.e. a 3-month high. This is the strongest form of
 *              "just a new high" and is included so the comparison is not won by a weak straw man.
 *   STRUCTURE  strategy-core/patterns.js: a boundary TESTED at least twice (Bulkowski's rectangle
 *              rule asks for three), a pattern height, a FRESH break, and a measured-move target.
 *
 * If the naive rule were the same thing as the structure, the four rows would agree. They do not.
 *
 * Run:
 *   node backtest/structureStudy.js
 *   node backtest/structureStudy.js --symbols=200 --step=2
 */

const fs = require('fs');
const path = require('path');
const patterns = require('../strategy-core/patterns');

const ROOT = path.resolve(__dirname, '..');
const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=')[1] : dflt;
};

const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const OUT = path.join(ROOT, String(arg('out', path.join('docs', 'research', 'structureStudy.json'))));
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
const STEP = Number(arg('step', 1)) || 1;
const HORIZONS = [10, 20, 30];

function readSessions(file) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const candles = raw && raw.candles;
  if (!Array.isArray(candles) || candles.length < 240) return null;
  const out = [];
  for (const c of candles) {
    const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ date: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= 240 ? out : null;
}

function maxHigh(sessions, from, to) {
  let m = -Infinity;
  for (let i = from; i < to; i++) if (sessions[i].high > m) m = sessions[i].high;
  return m;
}

/** Welford-free summary: count, mean, median, share positive. */
function summarise(values) {
  if (!values.length) return { n: 0 };
  const s = values.slice().sort((a, b) => a - b);
  const mean = values.reduce((a, b) => a + b, 0) / values.length;
  return {
    n: values.length,
    mean,
    median: s[Math.floor(s.length / 2)],
    winPct: (values.filter((v) => v > 0).length / values.length) * 100,
    p25: s[Math.floor(s.length * 0.25)],
    p75: s[Math.floor(s.length * 0.75)],
  };
}

const buckets = {};
function push(bucket, h, r) {
  const key = bucket;
  buckets[key] = buckets[key] || {};
  buckets[key]['h' + h] = buckets[key]['h' + h] || [];
  buckets[key]['h' + h].push(r);
}

function main() {
  const all = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const symbols = MAX_SYMBOLS ? all.slice(0, MAX_SYMBOLS) : all;

  const typeCount = {};
  const touchCount = {};
  let daysTested = 0, naive15 = 0, naive60 = 0, structural = 0;
  const started = Date.now();
  let loaded = 0;

  for (const symbol of symbols) {
    const sessions = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (!sessions) continue;
    loaded += 1;
    const n = sessions.length;
    const last = n - 1 - Math.max(...HORIZONS) - 1;
    for (let i = 210; i <= last; i += STEP) {
      daysTested += 1;
      const close = sessions[i].close;
      const fwd = {};
      for (const h of HORIZONS) fwd[h] = ((sessions[i + h].close / close) - 1) * 100;

      for (const h of HORIZONS) push('BASE', h, fwd[h]);

      const h15 = maxHigh(sessions, i - 15, i);
      if (close > h15) { naive15 += 1; for (const h of HORIZONS) push('NAIVE-15', h, fwd[h]); }

      const h60 = maxHigh(sessions, i - 60, i);
      if (close > h60) { naive60 += 1; for (const h of HORIZONS) push('NAIVE-60', h, fwd[h]); }

      // EVERY shape the day broke, not just the winner: measuring only the winner hides which
      // patterns never win and reports a pattern as absent when it was merely outscored.
      let shapes = [];
      try { shapes = patterns.detectAll(sessions.slice(0, i + 1)); } catch (_) { shapes = []; }
      if (!shapes.length) continue;
      structural += 1;

      for (const h of HORIZONS) push('STRUCTURE (any)', h, fwd[h]);
      const nearHigh = shapes[0].fromHighPct == null ? false : shapes[0].fromHighPct >= -25;
      for (const h of HORIZONS) push(nearHigh ? 'STRUCT-NEAR-HIGH (<=25%)' : 'STRUCT-FAR-HIGH (>25%)', h, fwd[h]);
      if (shapes[0].blowoff) for (const h of HORIZONS) push('STRUCT-BLOWOFF-VOL', h, fwd[h]);
      else for (const h of HORIZONS) push('STRUCT-NORMAL-VOL', h, fwd[h]);

      const seenType = new Set();
      for (const shape of shapes) {
        if (seenType.has(shape.type)) continue;
        seenType.add(shape.type);
        typeCount[shape.type] = (typeCount[shape.type] || 0) + 1;
        touchCount[shape.touchCount] = (touchCount[shape.touchCount] || 0) + 1;
        for (const h of HORIZONS) push('P:' + shape.type, h, fwd[h]);
        if (shape.touchCount >= 3) {
          for (const h of HORIZONS) push('P:' + shape.type + ' >=3 touch', h, fwd[h]);
        }
        if (nearHigh) for (const h of HORIZONS) push('P:' + shape.type + ' nearHigh', h, fwd[h]);
        // Base LENGTH is the suspect when a horizontal pattern underperforms: a level first touched
        // 100 sessions ago means the stock has not made a new high in five months, which is the
        // opposite of what a momentum breakout is supposed to select.
        if (shape.type === 'rectangle') {
          const sb = shape.span <= 25 ? 'span<=25' : shape.span <= 45 ? 'span 26-45' : shape.span <= 70 ? 'span 46-70' : 'span>70';
          for (const h of HORIZONS) push('P:rectangle ' + sb, h, fwd[h]);
        }
        // Volume on the breakout session, as a ratio of its 20-session average.
        if (shape.volRatio != null) {
          const vb = shape.volRatio < 0.8 ? 'vol<0.8x' : shape.volRatio < 1.5 ? 'vol 0.8-1.5x'
            : shape.volRatio < 2 ? 'vol 1.5-2x' : 'vol>2x';
          for (const h of HORIZONS) push('STRUCT ' + vb, h, fwd[h]);
        }
      }
    }
  }

  console.log('='.repeat(100));
  console.log('STRUCTURE STUDY — is "new high" the same thing as "breakout"?');
  console.log('  symbols with data  ' + loaded + ' of ' + symbols.length);
  console.log('  symbol-days tested ' + daysTested + (STEP > 1 ? ' (every ' + STEP + 'nd session)' : ''));
  console.log('  run                ' + ((Date.now() - started) / 1000).toFixed(1) + 's');
  console.log('='.repeat(100));

  console.log('\nFIRE RATE');
  console.log('  ' + 'definition'.padEnd(20) + 'signals'.padStart(10) + 'share of days'.padStart(16));
  for (const [k, v] of [['NAIVE-15', naive15], ['NAIVE-60', naive60], ['STRUCTURE', structural]]) {
    console.log('  ' + k.padEnd(20) + String(v).padStart(10) + ((v / daysTested) * 100).toFixed(2).padStart(15) + '%');
  }

  const base = {};
  for (const h of HORIZONS) base[h] = summarise(buckets.BASE['h' + h]).mean;

  for (const h of HORIZONS) {
    console.log('\nFORWARD RETURN, +' + h + ' SESSIONS (%)   (BASE = every day = the null model)');
    console.log('  ' + 'definition'.padEnd(24) + 'n'.padStart(8) + 'mean'.padStart(9) + 'excess'.padStart(9) +
      'median'.padStart(9) + 'win%'.padStart(8) + 'p25'.padStart(9) + 'p75'.padStart(9));
    const order = Object.keys(buckets).filter((k) => buckets[k]['h' + h] && buckets[k]['h' + h].length)
      .sort((a, b) => (a === 'BASE' ? -1 : b === 'BASE' ? 1 : summarise(buckets[b]['h' + h]).mean - summarise(buckets[a]['h' + h]).mean));
    for (const k of order) {
      const s = summarise(buckets[k]['h' + h]);
      if (s.n < 30) continue;
      const excess = s.mean - base[h];
      console.log('  ' + k.padEnd(24) + String(s.n).padStart(8) +
        s.mean.toFixed(2).padStart(9) + (excess >= 0 ? '+' : '') + excess.toFixed(2).padStart(8) +
        s.median.toFixed(2).padStart(9) + s.winPct.toFixed(1).padStart(8) +
        s.p25.toFixed(2).padStart(9) + s.p75.toFixed(2).padStart(9));
    }
  }

  console.log('\nPATTERN MIX (structural signals only)');
  console.log('  types   ' + JSON.stringify(typeCount));
  console.log('  touches ' + JSON.stringify(touchCount));

  const payload = {
    generatedAt: new Date().toISOString(),
    symbols: loaded,
    daysTested,
    step: STEP,
    fireRate: { naive15, naive60, structural, daysTested },
    patternMix: { types: typeCount, touches: touchCount },
    horizons: Object.fromEntries(HORIZONS.map((h) => [String(h), Object.fromEntries(
      Object.keys(buckets).filter((k) => buckets[k]['h' + h]).map((k) => [k, summarise(buckets[k]['h' + h])]),
    )])),
  };
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, JSON.stringify(payload, null, 1));
  console.log('\nwrote ' + path.relative(ROOT, OUT));
}

if (require.main === module) main();
module.exports = { main, readSessions, summarise };
