'use strict';

/**
 * research/intradaySeq.js — READ-ONLY intraday search over the 1m corpus. NEW event
 * sequences, not I1. The higher timeframe gives context, the setup describes the
 * opportunity, but the ENTRY is deliberately EARLIER than a confirmation bar:
 *
 *   M1 CONTEXT_PULLBACK_RESET     HTF context → controlled pullback → first up-close
 *                                 off the pullback (enter at the reset)
 *   M2 COMPRESSION_EXPANSION_1M   tight 15-bar range → the expansion bar itself
 *   M3 EXTENSION_FIRST_REVERSAL   large extension → the first counter-close (fade)
 *   M4 IMPULSE_BAR_CONTINUATION   trend context + a strong impulse bar, NOT at the
 *                                 extreme (a no-chase momentum control)
 *   M5 MEANINGFUL_CONTEXT_RESET   as M1 but the context itself must be MEANINGFUL
 *                                 (≥0.50%) — the magnitude lever tested intraday
 *
 * NOT a strategy. No orders, no scores, no indicator voting, no tuned thresholds.
 * 1m data only: a 10s/20s trigger is NOT claimed and is NOT validated here.
 * Every candidate is expressed through research/candidateGate.js.
 */

const fs = require('fs');
const path = require('path');

const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');
const { Gate } = require('./candidateGate');
const { buildGateInput } = require('./gateInputs');

const LABEL = 'NEW CANDIDATE SEARCH — INTRADAY (READ-ONLY)';
const EVIDENCE = '1m CORPUS (145 sessions) — IN-SAMPLE — a 10s/20s trigger is NOT claimed';

const K = Object.freeze({
  WARMUP: 65,
  CTX_BARS: 15, CTX_MIN: 0.30, CTX_MEANINGFUL: 0.50,
  EXT_BARS: 15, EXT_MIN: 1.00,
  TRIG_BARS: 3, PULL_MIN: 0.10, PULL_MAX: 1.00,
  COMP_LOOK: 15, COMP_BASE: 45, COMP_RATIO: 0.5, COMP_MAX: 0.40, EXPAND_MULT: 1.5,
  MIN_DIST_EXTREME: 0.10,
  COOLDOWN_BARS: 5,
});

const ARCH = ['M1_CONTEXT_PULLBACK_RESET', 'M2_COMPRESSION_EXPANSION_1M', 'M3_EXTENSION_FIRST_REVERSAL', 'M4_IMPULSE_BAR_CONTINUATION', 'M5_MEANINGFUL_CONTEXT_RESET'];
const HYP = {
  M1_CONTEXT_PULLBACK_RESET: 'in an up context a controlled pullback that turns up marks the reset before continuation',
  M2_COMPRESSION_EXPANSION_1M: 'compression precedes expansion; the expansion bar itself is the entry',
  M3_EXTENSION_FIRST_REVERSAL: 'the first counter-close after a large extension starts the fade',
  M4_IMPULSE_BAR_CONTINUATION: 'a strong impulse bar in trend context continues — but only away from the extreme (no chase)',
  M5_MEANINGFUL_CONTEXT_RESET: 'only a MEANINGFUL context move pays; the reset is the event before continuation',
};

const ROOT = path.resolve(__dirname, '..');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');
const TERMINAL = path.join(ROOT, 'data', 'terminal');
const OUTCOME = { horizonsMs: [300000, 900000, 1800000, 3600000], primaryHorizonMs: 1800000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 3600000, targetR: 1.0 };

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const pct = (a, b) => ((a / b) - 1) * 100;
function istToMs(s) { const y = +s.slice(0, 4), m = +s.slice(5, 7), d = +s.slice(8, 10), H = +s.slice(11, 13), M = +s.slice(14, 16); return Date.UTC(y, m - 1, d, H, M) - 330 * 60000; }
function maxRange(highs, lows, i, n) { let hi = -Infinity, lo = Infinity; for (let k = i - n + 1; k <= i; k++) { if (k < 0) continue; if (highs[k] > hi) hi = highs[k]; if (lows[k] < lo) lo = lows[k]; } return { hi, lo, range: hi - lo }; }

function detect(o, c, h, l, i) {
  const p = c[i];
  const ret5 = pct(p, c[i - 5]);
  const ret15 = pct(p, c[i - K.CTX_BARS]);
  const ret60 = pct(p, c[i - 60]);
  const w15 = maxRange(h, l, i, K.COMP_LOOK);
  const avgBar = w15.range / K.COMP_LOOK;
  const barRange = h[i] - l[i];
  const out = [];

  // ---- M1 CONTEXT_PULLBACK_RESET ----
  {
    const depth = (w15.hi - p) / p * 100;
    const up = ret15 >= K.CTX_MIN && ret60 > 0 && c[i] > c[i - 1] && ret5 < 0 && depth >= K.PULL_MIN && depth <= K.PULL_MAX;
    const depthDn = (p - w15.lo) / p * 100;
    const dn = ret15 <= -K.CTX_MIN && ret60 < 0 && c[i] < c[i - 1] && ret5 > 0 && depthDn >= K.PULL_MIN && depthDn <= K.PULL_MAX;
    if (up) out.push({ arch: ARCH[0], direction: 'BUY' });
    else if (dn) out.push({ arch: ARCH[0], direction: 'SELL' });
  }

  // ---- M2 COMPRESSION_EXPANSION_1M ----
  {
    const w45 = maxRange(h, l, i, K.COMP_BASE);
    const r15pct = w15.range / p * 100, r45pct = w45.range / p * 100;
    if (r15pct <= K.COMP_RATIO * r45pct && r15pct <= K.COMP_MAX && barRange >= K.EXPAND_MULT * avgBar) {
      if (c[i] > o[i]) out.push({ arch: ARCH[1], direction: 'BUY' });
      else if (c[i] < o[i]) out.push({ arch: ARCH[1], direction: 'SELL' });
    }
  }

  // ---- M3 EXTENSION_FIRST_REVERSAL ----
  if (ret15 >= K.EXT_MIN && c[i] < c[i - 1]) out.push({ arch: ARCH[2], direction: 'SELL' });
  else if (ret15 <= -K.EXT_MIN && c[i] > c[i - 1]) out.push({ arch: ARCH[2], direction: 'BUY' });

  // ---- M4 IMPULSE_BAR_CONTINUATION (control) ----
  {
    const distHi = (w15.hi - p) / p * 100, distLo = (p - w15.lo) / p * 100;
    if (ret15 >= K.CTX_MIN && ret60 > 0 && c[i] > o[i] && barRange >= K.EXPAND_MULT * avgBar && distHi >= K.MIN_DIST_EXTREME) out.push({ arch: ARCH[3], direction: 'BUY' });
    else if (ret15 <= -K.CTX_MIN && ret60 < 0 && c[i] < o[i] && barRange >= K.EXPAND_MULT * avgBar && distLo >= K.MIN_DIST_EXTREME) out.push({ arch: ARCH[3], direction: 'SELL' });
  }

  // ---- M5 MEANINGFUL_CONTEXT_RESET ----
  {
    const depth = (w15.hi - p) / p * 100;
    const depthDn = (p - w15.lo) / p * 100;
    const up = ret15 >= K.CTX_MEANINGFUL && ret60 > 0 && c[i] > c[i - 1] && ret5 < 0 && depth >= K.PULL_MIN && depth <= K.PULL_MAX;
    const dn = ret15 <= -K.CTX_MEANINGFUL && ret60 < 0 && c[i] < c[i - 1] && ret5 > 0 && depthDn >= K.PULL_MIN && depthDn <= K.PULL_MAX;
    if (up) out.push({ arch: ARCH[4], direction: 'BUY' });
    else if (dn) out.push({ arch: ARCH[4], direction: 'SELL' });
  }

  return out;
}

function main() {
  const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json'));
  const limit = arg('symbols', null) ? Number(arg('symbols')) : files.length;
  const use = files.slice(0, limit);

  const trackers = {};
  for (const a of ARCH) trackers[a] = createOutcomeTracker(OUTCOME);
  let symbolSessions = 0, barsScanned = 0, symbolsUsed = 0;
  const sessionsSeen = new Set();
  const cd = new Map();

  for (const f of use) {
    let j; try { j = JSON.parse(fs.readFileSync(path.join(CORPUS, f), 'utf8')); } catch (_) { continue; }
    const candles = j.candles || [];
    if (candles.length < K.WARMUP) continue;
    symbolsUsed += 1;

    let curDay = null, o = [], c = [], h = [], l = [], ts = [];
    const flush = () => {
      if (!c.length) return;
      symbolSessions += 1; sessionsSeen.add(curDay);
      for (let i = K.WARMUP; i < c.length; i++) {
        barsScanned += 1;
        for (const a of ARCH) trackers[a].observe(f, c[i], ts[i]);
        for (const hit of detect(o, c, h, l, i)) {
          const cdk = f + '|' + hit.arch;
          const lastTs = cd.get(cdk);
          if (lastTs != null && ts[i] - lastTs < K.COOLDOWN_BARS * 60000) continue;
          cd.set(cdk, ts[i]);
          trackers[hit.arch].register({ label: LABEL, hypothesis: 'REVERSAL', symbol: f, ts: ts[i], time: null, ltp: c[i], direction: hit.direction, display: hit.direction === 'BUY' ? 'BUY' : 'SELL' });
        }
      }
      for (const a of ARCH) {
        const list = trackers[a].pending.get(f);
        if (list) for (const p of list.slice()) trackers[a].observe(f, p.entry, p.entryTs + trackers[a].config.maxHoldMs + 1);
      }
      o = []; c = []; h = []; l = []; ts = [];
    };

    for (const bar of candles) {
      const day = String(bar[0]).slice(0, 10);
      if (curDay != null && day !== curDay) flush();
      curDay = day;
      o.push(bar[1]); h.push(bar[2]); l.push(bar[3]); c.push(bar[4]); ts.push(istToMs(bar[0]));
    }
    flush();
  }

  const poolBars = symbolSessions * 375;
  const out = [];
  for (const a of ARCH) {
    const rows = trackers[a].finalized;
    const input = buildGateInput({ candidateId: a, track: 'INTRADAY', nativeFrame: '1m', costPctAssumed: OUTCOME.costPct, riskPct: OUTCOME.riskPct, rows, bucketSec: 900, poolBars, hypothesis: HYP[a] });
    out.push(Gate.evaluate(input));
  }
  out.sort((a, b) => ({ PASSES: 0, CONDITIONAL: 1, REJECT: 2 }[a.verdict] - { PASSES: 0, CONDITIONAL: 1, REJECT: 2 }[b.verdict]) || ((b.netExpectancyR || -9) - (a.netExpectancyR || -9)));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('evidence : ' + EVIDENCE);
  console.log('symbols  : ' + symbolsUsed + ' · symbol-sessions ' + symbolSessions + ' · 1m bars ' + barsScanned + ' · sessions ' + sessionsSeen.size);
  console.log('');
  console.log('  verdict      candidate                          n      indep  netExpR  netPF   win%   posSess  top10  infl');
  for (const a of out) {
    console.log('  ' + a.verdict.padEnd(12) + a.candidateId.padEnd(32) + String(a.n).padStart(6) + ' ' + String(a.independentObservations == null ? 'n/a' : a.independentObservations).padStart(6) +
      '  ' + fmt(a.netExpectancyR, 3).padStart(7) + '  ' + fmt(a.netPF, 2).padStart(5) + '  ' + fpct(a.winPct).padStart(6) +
      '  ' + fpct(a.positiveSessionsAfterCost).padStart(6) + '  ' + fmt(a.top10Share, 2).padStart(5) + '  ' + fmt(a.inflationRatio, 2).padStart(5));
  }
  console.log('');
  for (const a of out) console.log(Gate.summary(a));

  const outAbs = path.resolve(arg('out', path.join(TERMINAL, 'intraday-new-candidates.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify({ generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true, data: { symbols: symbolsUsed, symbolSessions, barsScanned, sessions: sessionsSeen.size }, gate: Gate.GATE, ranked: out.map((a) => a.candidateId), results: Object.fromEntries(out.map((a) => [a.candidateId, a])) }, null, 2));
  console.log('written: ' + path.relative(ROOT, outAbs));
  return out;
}

function fmt(x, d) { return x == null ? 'n/a' : (isFinite(x) ? Number(x).toFixed(d) : 'inf'); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }

if (require.main === module) { try { main(); } catch (e) { console.error(e); process.exit(1); } }
module.exports = { main, detect, ARCH, K, LABEL };
