'use strict';

/**
 * research/scalpSeq.js — READ-ONLY scalping search. NEW event sequences, not S2.
 *
 * The Stage-2 diagnosis said the edge exists BEFORE the confirmation and the
 * confirmation destroys it, so every candidate here enters AT the event, never after
 * a checklist. One hypothesis = one logical change = one full historical test.
 *
 *   N1 EXPANSION_ONSET          compressed range → the first tick that breaks the box
 *                               (no burst/return confirmation) → trade the break
 *   N2 PULLBACK_RESET           impulse → controlled pullback → the first up-tick off
 *                               the pullback low (continuation only after a real reset)
 *   N3 FRESH_EXTREME_RECLAIM    a fresh 10s extreme is reclaimed → failed-move reversal
 *   N4 EXTREME_FIRST_COUNTER    meaningful extension, price at the extreme, the FIRST
 *                               counter-tick fires (no deceleration/reversal wait)
 *
 * NOT a strategy. No orders, no scores, no indicator voting, no tuned thresholds.
 * Every candidate is expressed through research/candidateGate.js.
 * Evidence is the four discovery tapes — IN-SAMPLE, never called out-of-sample.
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const { priceAt } = require('../strategies/roc/rocEngineV2');
const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');
const { Gate } = require('./candidateGate');
const { buildGateInput } = require('./gateInputs');

const LABEL = 'NEW CANDIDATE SEARCH — SCALPING (READ-ONLY)';
const EVIDENCE = 'DISCOVERY TAPES (4 sessions) — IN-SAMPLE — NOT out-of-sample validation';

const K = Object.freeze({
  IMP_MS: 60000, EXT_MS: 20000, SHORT_MS: 10000, BURST_MS: 5000,
  IMP_MIN: 0.15,                       // minimum impulse
  PULL_LO: 0.25, PULL_HI: 0.70,        // controlled-pullback band
  COMP_MS: 60000, COMP_BASE_MS: 300000, COMP_RATIO: 0.5, COMP_MAX: 0.40,
  BREAK_MIN: 0.05,                     // box-break / reclaim minimum
  FAIL_LOOK_MS: 10000, FAIL_MIN: 0.10,
  EXT_MEANINGFUL: 0.30,                // |r60| a candidate extension must reach
  AT_EXTREME_PCT: 0.05,
  HIST_MS: 360000, COOLDOWN_MS: 15000,
});

const ARCH = ['N1_EXPANSION_ONSET', 'N2_PULLBACK_RESET', 'N3_FRESH_EXTREME_RECLAIM', 'N4_EXTREME_FIRST_COUNTER', 'N5_MEANINGFUL_FIRST_COUNTER', 'N6_MEANINGFUL_IMPULSE_RESET'];
const HYP = {
  N1_EXPANSION_ONSET: 'compression precedes expansion; entering at the break captures it before confirmation',
  N2_PULLBACK_RESET: 'continuation pays only after a genuine reset; enter on the first tick off the pullback low',
  N3_FRESH_EXTREME_RECLAIM: 'a fresh extreme that is immediately reclaimed marks a failed move',
  N4_EXTREME_FIRST_COUNTER: 'the first counter-tick after a meaningful extension starts the fade before it is confirmed',
  N5_MEANINGFUL_FIRST_COUNTER: 'a MEANINGFUL extension plus the first counter-tick captures the fade before it is confirmed',
  N6_MEANINGFUL_IMPULSE_RESET: 'a MEANINGFUL impulse then a controlled pullback; enter at the reset, the event before the continuation',
};

const OUTCOME = { horizonsMs: [30000, 60000, 120000, 300000], primaryHorizonMs: 60000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 300000, targetR: 1.0 };

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = process.env.GB_ORDERFLOW_DIR || path.join(ROOT, 'data', 'orderflow');
const TERMINAL = path.join(ROOT, 'data', 'terminal');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const pct = (a, b) => ((a / b) - 1) * 100;

function rangeBetween(hist, fromTs, toTs) {
  let hi = null, lo = null;
  for (let i = hist.length - 1; i >= 0; i--) {
    const h = hist[i];
    if (h.t >= toTs) continue;
    if (h.t < fromTs) break;
    if (hi == null || h.p > hi) hi = h.p;
    if (lo == null || h.p < lo) lo = h.p;
  }
  return { hi, lo };
}

function detect(hist, ts, price) {
  const p0 = priceAt(hist, ts - K.IMP_MS);
  const p10 = priceAt(hist, ts - K.SHORT_MS);
  const p20 = priceAt(hist, ts - K.EXT_MS);
  const pPrev = hist.length >= 2 ? hist[hist.length - 2].p : null;
  if (!p0 || !p10 || !p20 || !pPrev) return [];

  const r10 = pct(price, p10.p);
  const r20 = pct(price, p20.p);
  const r60 = pct(price, p0.p);
  const w60 = rangeBetween(hist, ts - K.IMP_MS, ts + 1);
  const w300 = rangeBetween(hist, ts - K.COMP_BASE_MS, ts + 1);
  const w10 = rangeBetween(hist, ts - K.FAIL_LOOK_MS, ts + 1);
  const range60pct = (w60.hi != null && w60.lo != null) ? (w60.hi - w60.lo) / price * 100 : null;
  const range300pct = (w300.hi != null && w300.lo != null) ? (w300.hi - w300.lo) / price * 100 : null;
  const out = [];

  // ---- N1 EXPANSION_ONSET ----
  if (range60pct != null && range300pct != null && range60pct <= K.COMP_RATIO * range300pct && range60pct <= K.COMP_MAX) {
    const box = rangeBetween(hist, ts - K.COMP_MS - K.BURST_MS, ts - K.BURST_MS);
    if (box.hi != null && box.lo != null) {
      if (price > box.hi && pct(price, box.hi) >= K.BREAK_MIN) out.push({ arch: ARCH[0], direction: 'BUY', late: false, r10, r60 });
      else if (price < box.lo && pct(price, box.lo) <= -K.BREAK_MIN) out.push({ arch: ARCH[0], direction: 'SELL', late: false, r10, r60 });
    }
  }

  // ---- N2 PULLBACK_RESET ----
  if (w60.hi != null && w60.lo != null) {
    const leg = w60.hi - w60.lo;
    if (leg > 0) {
      const upImpulse = pct(w60.hi, p0.p) >= K.IMP_MIN && (w60.hi - p0.p) >= (p0.p - w60.lo);
      const dnImpulse = pct(w60.lo, p0.p) <= -K.IMP_MIN && (p0.p - w60.lo) >= (w60.hi - p0.p);
      if (upImpulse) {
        const pullPrev = (w60.hi - pPrev) / leg;
        if (pullPrev >= K.PULL_LO && pullPrev <= K.PULL_HI && price > pPrev && price < w60.hi) {
          out.push({ arch: ARCH[1], direction: 'BUY', late: false, r10, r60 });
        }
      } else if (dnImpulse) {
        const pullPrev = (pPrev - w60.lo) / leg;
        if (pullPrev >= K.PULL_LO && pullPrev <= K.PULL_HI && price < pPrev && price > w60.lo) {
          out.push({ arch: ARCH[1], direction: 'SELL', late: false, r10, r60 });
        }
      }
    }
  }

  // ---- N3 FRESH_EXTREME_RECLAIM ----
  if (w10.hi != null && w10.lo != null) {
    const upFromLow = (price - w10.lo) / price * 100;
    const downFromHigh = (w10.hi - price) / price * 100;
    if (upFromLow >= K.BREAK_MIN && price > pPrev && pct(w10.lo, p0.p) <= -K.FAIL_MIN) out.push({ arch: ARCH[2], direction: 'BUY', late: downFromHigh >= 2 * K.BREAK_MIN, r10, r60 });
    else if (downFromHigh >= K.BREAK_MIN && price < pPrev && pct(w10.hi, p0.p) >= K.FAIL_MIN) out.push({ arch: ARCH[2], direction: 'SELL', late: upFromLow >= 2 * K.BREAK_MIN, r10, r60 });
  }

  // ---- N4 EXTREME_FIRST_COUNTER ----
  if (w60.hi != null && w60.lo != null && Math.abs(r60) >= K.EXT_MEANINGFUL) {
    if (r60 > 0 && (w60.hi - price) / price * 100 <= K.AT_EXTREME_PCT && price < pPrev) out.push({ arch: ARCH[3], direction: 'SELL', late: false, r10, r60 });
    else if (r60 < 0 && (price - w60.lo) / price * 100 <= K.AT_EXTREME_PCT && price > pPrev) out.push({ arch: ARCH[3], direction: 'BUY', late: false, r10, r60 });
  }

  // ---- N5 MEANINGFUL_FIRST_COUNTER (the proven magnitude lever + earliest fade) ----
  // extension state: r20 and r60 same-signed with |r20| >= 0.50 and |r60| >= 0.30
  if (Math.abs(r20) >= 0.50 && Math.abs(r60) >= 0.30 && Math.sign(r20) === Math.sign(r60)) {
    if (r20 > 0 && price < pPrev) out.push({ arch: ARCH[4], direction: 'SELL', late: false, r10, r60 });
    else if (r20 < 0 && price > pPrev) out.push({ arch: ARCH[4], direction: 'BUY', late: false, r10, r60 });
  }

  // ---- N6 MEANINGFUL_IMPULSE_RESET ----
  if (w60.hi != null && w60.lo != null) {
    const leg = w60.hi - w60.lo;
    if (leg > 0) {
      const upMean = pct(w60.hi, p0.p) >= 0.50 && (w60.hi - p0.p) >= (p0.p - w60.lo);
      const dnMean = pct(w60.lo, p0.p) <= -0.50 && (p0.p - w60.lo) >= (w60.hi - p0.p);
      if (upMean) {
        const pullPrev = (w60.hi - pPrev) / leg;
        if (pullPrev >= K.PULL_LO && pullPrev <= K.PULL_HI && price > pPrev && price < w60.hi) out.push({ arch: ARCH[5], direction: 'BUY', late: false, r10, r60 });
      } else if (dnMean) {
        const pullPrev = (pPrev - w60.lo) / leg;
        if (pullPrev >= K.PULL_LO && pullPrev <= K.PULL_HI && price < pPrev && price > w60.lo) out.push({ arch: ARCH[5], direction: 'SELL', late: false, r10, r60 });
      }
    }
  }

  return out;
}

async function main() {
  const one = arg('day', null);
  const days = one ? [one] : fs.readdirSync(TAPE_DIR).map((f) => /^ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(f)).filter(Boolean).map((m) => m[1]).sort();
  if (!days.length) { console.log('no tapes in ' + TAPE_DIR); return; }

  const trackers = {}; const perDayFires = {}; const symbolsByDay = {};
  for (const a of ARCH) { trackers[a] = createOutcomeTracker(OUTCOME); perDayFires[a] = {}; }
  const state = new Map();
  let totalTicks = 0;

  for (const day of days) {
    const file = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    const syms = new Set();
    for await (const line of rl) {
      if (!line) continue;
      let t; try { t = JSON.parse(line); } catch (_) { continue; }
      const symbol = t.s; if (!symbol || !(t.p > 0)) continue;
      const ts = t.t, price = t.p;
      totalTicks += 1; syms.add(symbol);
      let s = state.get(symbol);
      if (!s) { s = { hist: [], lastFire: {} }; state.set(symbol, s); }
      s.hist.push({ t: ts, p: price });
      if (s.hist.length > 2) {
        const floor = ts - K.HIST_MS; let drop = 0;
        while (drop < s.hist.length - 1 && s.hist[drop].t < floor) drop += 1;
        if (drop) s.hist.splice(0, drop);
      }
      for (const a of ARCH) trackers[a].observe(symbol, price, ts);
      for (const h of detect(s.hist, ts, price)) {
        const last = s.lastFire[h.arch];
        if (last != null && ts - last < K.COOLDOWN_MS) continue;
        s.lastFire[h.arch] = ts;
        trackers[h.arch].register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: h.direction, display: h.direction === 'BUY' ? 'BUY' : 'SELL', roc10: h.r10, roc20: h.r60 });
        perDayFires[h.arch][day] = (perDayFires[h.arch][day] || 0) + 1;
      }
    }
    for (const a of ARCH) {
      for (const [sym, list] of Array.from(trackers[a].pending.entries())) {
        for (const p of list.slice()) trackers[a].observe(sym, p.entry, p.entryTs + trackers[a].config.maxHoldMs + 1);
      }
    }
    symbolsByDay[day] = syms.size;
  }
  // settle anything left
  for (const a of ARCH) {
    for (const [sym, list] of Array.from(trackers[a].pending.entries())) {
      for (const p of list.slice()) trackers[a].observe(sym, p.entry, p.entryTs + trackers[a].config.maxHoldMs + 1);
    }
  }

  const poolBars = Object.values(symbolsByDay).reduce((a, n) => a + n, 0) * 375; // symbol-minutes
  const out = [];
  for (const a of ARCH) {
    const rows = trackers[a].finalized;
    const input = buildGateInput({ candidateId: a, track: 'SCALPING', nativeFrame: 'ticks → 60s-bucketed', costPctAssumed: OUTCOME.costPct, riskPct: OUTCOME.riskPct, rows, bucketSec: 60, poolBars, hypothesis: HYP[a] });
    input.perSessionFires = perDayFires[a];
    const verdict = Gate.evaluate(input);
    out.push(verdict);
  }

  out.sort((a, b) => ({ PASSES: 0, CONDITIONAL: 1, REJECT: 2 }[a.verdict] - { PASSES: 0, CONDITIONAL: 1, REJECT: 2 }[b.verdict]) || ((b.netExpectancyR || -9) - (a.netExpectancyR || -9)));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('evidence : ' + EVIDENCE);
  console.log('days     : ' + days.join(', ') + ' · ticks ' + totalTicks);
  console.log('');
  console.log('  verdict      candidate                    n      indep  netExpR  netPF   win%   posSess  top10  infl');
  for (const a of out) {
    console.log('  ' + a.verdict.padEnd(12) + a.candidateId.padEnd(28) + String(a.n).padStart(6) + ' ' + String(a.independentObservations == null ? 'n/a' : a.independentObservations).padStart(6) +
      '  ' + fmt(a.netExpectancyR, 3).padStart(7) +      '  ' + fmt(a.netPF, 2).padStart(5) + '  ' + fpct(a.winPct).padStart(6) +
      '  ' + fpct(a.positiveSessionsAfterCost).padStart(6) + '  ' + fmt(a.top10Share, 2).padStart(5) + '  ' + fmt(a.inflationRatio, 2).padStart(5));
  }
  console.log('');
  for (const a of out) console.log(Gate.summary(a));

  const outAbs = path.resolve(arg('out', path.join(TERMINAL, 'scalp-new-candidates.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify({ generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true, data: { days, ticks: totalTicks, symbolsPerDay: symbolsByDay }, gate: Gate.GATE, ranked: out.map((a) => a.candidateId), results: Object.fromEntries(out.map((a) => [a.candidateId, a])) }, null, 2));
  console.log('written: ' + path.relative(ROOT, outAbs));
  return out;
}

function fmt(x, d) { return x == null ? 'n/a' : (isFinite(x) ? Number(x).toFixed(d) : 'inf'); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }

if (require.main === module) { try { main(); } catch (e) { console.error(e); process.exit(1); } }
module.exports = { main, detect, ARCH, K, LABEL };
