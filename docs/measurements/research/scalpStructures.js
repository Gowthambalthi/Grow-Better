'use strict';

/**
 * research/scalpStructures.js — READ-ONLY setup discovery on the tick tapes.
 *
 * NOT a strategy. This classifies each moment by the SHAPE of the preceding price
 * path (market state → setup → trigger) and measures what price did next, so the
 * study can rank structures by evidence. It uses the SAME outcome tracker and the
 * SAME cost model as everything else; it produces no orders and no scores.
 *
 * Five explicit archetypes, each using only the 2-3 facts that define it:
 *   S1 CONTINUATION_PULLBACK  impulse → controlled pullback → re-acceleration
 *   S2 EXTENSION_REVERSAL     impulse → extension → deceleration → reversal
 *   S3 COMPRESSION_EXPANSION  compression → expansion → directional breakout
 *   S4 FAILED_MOVE            impulse → marginal new extreme → failure back through it
 *   S5 EXTENDED_NO_CHASE      aligned extended move at the extreme (CHASE control)
 *
 * All thresholds below are PRE-DECLARED and fixed. Nothing is tuned here.
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const { priceAt } = require('../strategies/roc/rocEngineV2');
const { previousReturnPct } = require('../strategies/roc/rocEngineV2');
const { createOutcomeTracker, summarizeOutcomes } = require('../strategies/roc/outcomeTracker');
const { setupStats, byHour } = require('./structureMetrics');

const LABEL = 'SETUP STRUCTURE STUDY — SCALPING (READ-ONLY)';
const EVIDENCE = 'DEVELOPMENT CORPUS (discovery tapes) — NOT Phase 5A independent validation';

// ---- PRE-DECLARED study constants (percent unless noted) ----
const K = Object.freeze({
  IMP_MS: 60000, IMP_MIN: 0.15,        // impulse window / minimum impulse size
  EXT_MS: 20000, EXT_MIN: 0.30,        // extension measured on the 20s window
  SHORT_MS: 10000,                      // trigger window
  BURST_MS: 5000, BURST_MIN: 0.10,     // expansion burst
  PULL_LO: 0.25, PULL_HI: 0.70,        // controlled pullback band
  COMP_MS: 60000, COMP_BASE_MS: 300000, COMP_RATIO: 0.5, COMP_MAX: 0.40,
  FAIL_LOOK_MS: 10000, FAIL_MIN: 0.10,
  HIST_MS: 360000,
  COOLDOWN_MS: 15000,                   // per symbol, per archetype
  AT_EXTREME_PCT: 0.05,
});

const ARCH = ['S1_CONTINUATION_PULLBACK', 'S2_EXTENSION_REVERSAL', 'S3_COMPRESSION_EXPANSION', 'S4_FAILED_MOVE', 'S5_EXTENDED_NO_CHASE'];

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = process.env.GB_ORDERFLOW_DIR || path.join(ROOT, 'data', 'orderflow');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function tapeDays() {
  return fs.readdirSync(TAPE_DIR)
    .map((f) => /^ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(f))
    .filter(Boolean).map((m) => m[1]).sort();
}

const OUTCOME = { horizonsMs: [30000, 60000, 120000, 300000], primaryHorizonMs: 60000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 300000, targetR: 1.0 };

function pct(a, b) { return ((a / b) - 1) * 100; }

function rangeBetween(hist, fromTs, toTs) {
  let hi = null, lo = null, hiT = null, loT = null;
  for (let i = hist.length - 1; i >= 0; i--) {
    const h = hist[i];
    if (h.t >= toTs) continue;
    if (h.t < fromTs) break;
    if (hi == null || h.p > hi) { hi = h.p; hiT = h.t; }
    if (lo == null || h.p < lo) { lo = h.p; loT = h.t; }
  }
  return { hi, lo, hiT, loT };
}

function createState(symbol) {
  return { symbol, hist: [], lastTickTs: null, lastPrice: null, lastFire: {} };
}

function detect(s, ts, price) {
  const h = s.hist;
  const p0 = priceAt(h, ts - K.IMP_MS);
  const p10 = priceAt(h, ts - K.SHORT_MS);
  const p20 = priceAt(h, ts - K.EXT_MS);
  const p5 = priceAt(h, ts - K.BURST_MS);
  const pPrev20 = priceAt(h, ts - 2 * K.EXT_MS);
  if (!p0 || !p10 || !p20 || !p5 || !pPrev20) return [];

  const r10 = pct(price, p10.p);
  const r20 = pct(price, p20.p);
  const r60 = pct(price, p0.p);
  const r5 = pct(price, p5.p);
  const prev20 = pct(p10.p, pPrev20.p);              // return over [ts-20s, ts-10s]
  const previous10 = previousReturnPct(r10, r20);
  const accel = previous10 == null ? null : r10 - previous10;

  const w60 = rangeBetween(h, ts - K.IMP_MS, ts + 1);
  const w300 = rangeBetween(h, ts - K.COMP_BASE_MS, ts + 1);
  const w10 = rangeBetween(h, ts - K.FAIL_LOOK_MS, ts + 1);
  const wShort = rangeBetween(h, ts - K.EXT_MS, ts + 1);
  const range60pct = w60.hi != null && w60.lo != null ? (w60.hi - w60.lo) / price * 100 : null;
  const range300pct = w300.hi != null && w300.lo != null ? (w300.hi - w300.lo) / price * 100 : null;

  const out = [];

  // ---------------- S1 CONTINUATION_PULLBACK ----------------
  if (w60.hi != null && w60.lo != null) {
    const leg = w60.hi - w60.lo;
    if (leg > 0) {
      const upImpulse = pct(w60.hi, p0.p) >= K.IMP_MIN && (w60.hi - p0.p) >= (p0.p - w60.lo);
      const dnImpulse = pct(w60.lo, p0.p) <= -K.IMP_MIN && (p0.p - w60.lo) >= (w60.hi - p0.p);
      if (upImpulse) {
        const pull = (w60.hi - price) / leg;
        if (pull >= K.PULL_LO && pull <= K.PULL_HI && price > p0.p && r10 > 0 && accel != null && accel > 0) {
          out.push({ arch: ARCH[0], direction: 'BUY', late: (w60.hi - price) / price * 100 <= K.AT_EXTREME_PCT, note: 'up impulse, pullback ' + pull.toFixed(2) + ', re-accelerating', r20, r10, accel });
        }
      } else if (dnImpulse) {
        const pull = (price - w60.lo) / leg;
        if (pull >= K.PULL_LO && pull <= K.PULL_HI && price < p0.p && r10 < 0 && accel != null && accel < 0) {
          out.push({ arch: ARCH[0], direction: 'SELL', late: (price - w60.lo) / price * 100 <= K.AT_EXTREME_PCT, note: 'down impulse, pullback ' + pull.toFixed(2) + ', re-accelerating', r20, r10, accel });
        }
      }
    }
  }

  // ---------------- S2 EXTENSION_REVERSAL ----------------
  if (Math.abs(r20) >= K.EXT_MIN && Math.abs(r60) >= K.EXT_MIN && accel != null) {
    if (r20 > 0 && accel < 0 && r10 < 0) {
      out.push({ arch: ARCH[1], direction: 'SELL', late: Math.abs(r10) >= 0.5 * Math.abs(r20), note: 'up extension decelerating, short return turned negative', r20, r10, accel });
    } else if (r20 < 0 && accel > 0 && r10 > 0) {
      out.push({ arch: ARCH[1], direction: 'BUY', late: Math.abs(r10) >= 0.5 * Math.abs(r20), note: 'down extension decelerating, short return turned positive', r20, r10, accel });
    }
  }

  // ---------------- S3 COMPRESSION_EXPANSION ----------------
  if (range60pct != null && range300pct != null && range60pct <= K.COMP_RATIO * range300pct && range60pct <= K.COMP_MAX) {
    const box = rangeBetween(h, ts - K.COMP_MS - K.BURST_MS, ts - K.BURST_MS);
    if (box.hi != null && box.lo != null) {
      if (price > box.hi && r5 >= K.BURST_MIN) {
        out.push({ arch: ARCH[2], direction: 'BUY', late: pct(price, box.hi) >= 2 * K.BURST_MIN, note: 'compression then upward expansion', r20, r10, accel });
      } else if (price < box.lo && r5 <= -K.BURST_MIN) {
        out.push({ arch: ARCH[2], direction: 'SELL', late: pct(price, box.lo) <= -2 * K.BURST_MIN, note: 'compression then downward expansion', r20, r10, accel });
      }
    }
  }

  // ---------------- S4 FAILED_MOVE ----------------
  if (w10.hi != null && w10.lo != null) {
    const downFromHigh = (w10.hi - price) / price * 100;
    const upFromLow = (price - w10.lo) / price * 100;
    if (prev20 > 0 && r10 < 0 && downFromHigh >= K.FAIL_MIN) {
      out.push({ arch: ARCH[3], direction: 'SELL', late: downFromHigh >= 2 * K.FAIL_MIN, note: 'prior up leg failed back below the recent high', r20, r10, accel });
    } else if (prev20 < 0 && r10 > 0 && upFromLow >= K.FAIL_MIN) {
      out.push({ arch: ARCH[3], direction: 'BUY', late: upFromLow >= 2 * K.FAIL_MIN, note: 'prior down leg failed back above the recent low', r20, r10, accel });
    }
  }

  // ---------------- S5 EXTENDED_NO_CHASE (control) ----------------
  if (w60.hi != null && Math.abs(r20) >= K.EXT_MIN) {
    if (r10 > 0 && r20 > 0 && r60 > 0 && (w60.hi - price) / price * 100 <= K.AT_EXTREME_PCT) {
      out.push({ arch: ARCH[4], direction: 'BUY', late: true, note: 'aligned up move already at the 60s extreme (chase)', r20, r10, accel });
    } else if (r10 < 0 && r20 < 0 && r60 < 0 && (price - w60.lo) / price * 100 <= K.AT_EXTREME_PCT) {
      out.push({ arch: ARCH[4], direction: 'SELL', late: true, note: 'aligned down move already at the 60s extreme (chase)', r20, r10, accel });
    }
  }

  return out;
}

async function main() {
  const one = arg('day', null);
  const days = one ? [one] : tapeDays();
  if (!days.length) { console.log('no tapes in ' + TAPE_DIR); return; }

  const trackers = {};
  const flags = {};
  const perDayFires = {};
  for (const a of ARCH) {
    trackers[a] = createOutcomeTracker(OUTCOME);
    flags[a] = new Map();
    perDayFires[a] = {};
  }
  const state = new Map();
  let totalTicks = 0;
  const symbolsByDay = {};

  for (const day of days) {
    const file = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    const syms = new Set();
    for await (const line of rl) {
      if (!line) continue;
      let t;
      try { t = JSON.parse(line); } catch (_) { continue; }
      const symbol = t.s;
      if (!symbol || !(t.p > 0)) continue;
      const ts = t.t, price = t.p;
      totalTicks += 1; syms.add(symbol);

      let s = state.get(symbol);
      if (!s) { s = createState(symbol); state.set(symbol, s); }
      s.hist.push({ t: ts, p: price });
      if (s.hist.length > 2) {
        const floor = ts - K.HIST_MS;
        let drop = 0;
        while (drop < s.hist.length - 1 && s.hist[drop].t < floor) drop += 1;
        if (drop) s.hist.splice(0, drop);
      }
      s.lastTickTs = ts; s.lastPrice = price;

      // observe FIRST so a signal from an earlier tick settles on this price
      for (const a of ARCH) trackers[a].observe(symbol, price, ts);

      const hits = detect(s, ts, price);
      for (const h of hits) {
        const last = s.lastFire[h.arch];
        if (last != null && ts - last < K.COOLDOWN_MS) continue;
        s.lastFire[h.arch] = ts;
        const sig = {
          label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null,
          ltp: price, direction: h.direction,
          display: h.direction === 'BUY' ? '🟢 BUY' : '🔴 SELL',
          roc10: h.r10, roc20: h.r20,
        };
        trackers[h.arch].register(sig);
        flags[h.arch].set(symbol + '|' + ts, { late: h.late === true, note: h.note });
        perDayFires[h.arch][day] = (perDayFires[h.arch][day] || 0) + 1;
      }
    }
    symbolsByDay[day] = syms.size;
    // settle every still-open position at the session boundary, so a forward
    // outcome can never be measured across the overnight gap.
    settleAll(trackers);
  }
  settleAll(trackers);

  const sessions = days.length;
  const results = {};
  for (const a of ARCH) {
    const rows = trackers[a].finalized.map((o) => Object.assign({}, o, flags[a].get(o.symbol + '|' + o.ts) || {}));
    const st = setupStats(rows, OUTCOME);
    st.perSession = perDayFires[a];
    st.byHour = byHour(rows);
    st.setupFrequencyPerSymbolSession = rows.length / (Object.keys(symbolsByDay).length ? sessions * avg(Object.values(symbolsByDay)) : 1);
    results[a] = st;
  }

  const ranked = ARCH.slice().sort((a, b) => (results[b].netExpectancyR || -9) - (results[a].netExpectancyR || -9));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('evidence : ' + EVIDENCE);
  console.log('days     : ' + days.join(', '));
  console.log('ticks    : ' + totalTicks + ' · symbols/day ' + Object.values(symbolsByDay).join('/'));
  console.log('outcome  : risk ' + OUTCOME.riskPct + '% · cost ' + OUTCOME.costPct + '% · horizons 30s/60s/2m/5m');
  console.log('');
  console.log('  archetype                     trades   win%   grossPF  netPF   expR    netExpR  maxDD   late%   tMFE');
  for (const a of ranked) {
    const r = results[a];
    console.log('  ' + a.padEnd(28) + String(r.trades).padStart(7) + '  ' + fpct(r.winRate).padStart(6) +
      '  ' + fpf(r.grossPF).padStart(6) + '  ' + fpf(r.netPF).padStart(6) +
      '  ' + fnum(r.expectancyR).padStart(7) + '  ' + fnum(r.netExpectancyR).padStart(7) +
      '  ' + fnum(r.maxDrawdownR).padStart(6) + '  ' + fpct(r.lateShare).padStart(5) +
      '  ' + fnum(r.avgTimeToMFEMs == null ? null : r.avgTimeToMFEMs / 1000, 1).padStart(6) + 's');
  }

  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 'setup-study-scalping.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify({
    generatedAt: new Date().toISOString(),
    label: LABEL, evidence: EVIDENCE, readOnly: true,
    data: { kind: 'ticks', days, ticks: totalTicks, symbolsPerDay: symbolsByDay },
    constants: K,
    outcome: OUTCOME,
    results,
    ranked,
  }, null, 2));
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return { results, ranked };
}

function settleAll(trackers) {
  for (const a of ARCH) {
    const tr = trackers[a];
    for (const symbol of [...tr.pending.keys()]) {
      for (const p of (tr.pending.get(symbol) || []).slice()) {
        tr.observe(symbol, p.entry, p.entryTs + tr.config.maxHoldMs + 1);
      }
    }
  }
}

function avg(a) { return a.reduce((s, x) => s + x, 0) / a.length; }
function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }
function fpf(x) { return x == null ? 'n/a' : (isFinite(x) ? x.toFixed(2) : 'inf'); }

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { main, detect, ARCH, K, LABEL };
