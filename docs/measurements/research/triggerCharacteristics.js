'use strict';

/**
 * research/triggerCharacteristics.js — READ-ONLY discovery of what a 10s/20s trigger
 * would have to accomplish to make I1 (trend → pullback → continuation) positive
 * AFTER cost.
 *
 * ============================ EVIDENCE LABEL ============================
 * DISCOVERY EVIDENCE ONLY — the four discovery tick tapes. This is NOT
 * validation. The 145-session corpus has only 1m bars and therefore CANNOT
 * validate a sub-minute trigger; nothing here claims it does. No threshold is
 * optimized: events are sampled at a FIXED 60s per-symbol cadence and every
 * quantity is reported descriptively (distributions and buckets), not searched.
 * =========================================================================
 *
 * It answers, from live-sub-minute price behaviour:
 *   - CONT  : after a genuine pullback, when the short window re-accelerates,
 *             what does the next 10s/20s actually do (continuation)?
 *   - FADE  : when an extension decelerates, what does the next 10s/20s do
 *             (exhaustion)?  (continuation vs exhaustion comparison)
 *   - how much re-acceleration, how fast, how far from the extreme
 *   - how much forward movement is required in the first 10-20s to cover cost
 *   - how often a candidate is already too late at the trigger moment
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const { priceAt, previousReturnPct } = require('../strategies/roc/rocEngineV2');
const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');

const LABEL = 'TRIGGER CHARACTERISTICS — DISCOVERY ONLY (READ-ONLY)';
const EVIDENCE = 'DISCOVERY EVIDENCE — four discovery tick tapes only · NOT validation · 1m corpus cannot test a sub-minute trigger';

const K = Object.freeze({
  CTX_MS: 60000, CTX_MIN: 0.30,     // context / prior move
  EXT_MS: 20000, EXT_MIN: 0.30,     // extension
  SHORT_MS: 5000,                    // the "trigger" window
  MID_MS: 10000,
  PULLBACK_MIN: 0.05,               // a genuine dip against the prior move
  HIST_MS: 180000,
  SAMPLE_MS: 60000,                 // FIXED cadence (measurement sampling, not tuning)
  EXT_LOOK_MS: 60000,
});

// forward windows: 10s and 20s are the point of this study
const OUTCOME = { horizonsMs: [10000, 20000, 30000, 60000], primaryHorizonMs: 20000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 60000, targetR: 1.0 };
const COST = OUTCOME.costPct;

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = process.env.GB_ORDERFLOW_DIR || path.join(ROOT, 'data', 'orderflow');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
function tapeDays() { return fs.readdirSync(TAPE_DIR).map((f) => /^ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(f)).filter(Boolean).map((m) => m[1]).sort(); }
function pct(a, b) { return ((a / b) - 1) * 100; }

const BUCKETS = Object.freeze({
  reAccelMag: [0.00, 0.02, 0.05, 0.10, 0.20],
  delayMs: [0, 5000, 15000, 30000],
  distExtreme: [0.00, 0.05, 0.10, 0.30],
  ctxMag: [0.30, 0.50, 1.00],
});
function bucketOf(edges, v) { const a = Math.abs(Number(v) || 0); for (let i = edges.length - 1; i >= 0; i--) if (a >= edges[i]) return 'ge' + edges[i]; return 'lt' + edges[0]; }

async function main() {
  const days = tapeDays();
  const trackers = { CONT: createOutcomeTracker(OUTCOME), FADE: createOutcomeTracker(OUTCOME) };
  const meta = { CONT: new Map(), FADE: new Map() };
  const state = new Map();
  let ticks = 0;
  const fires = { CONT: {}, FADE: {} };

  for (const day of days) {
    const file = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    for await (const line of rl) {
      if (!line) continue;
      let t; try { t = JSON.parse(line); } catch (_) { continue; }
      const symbol = t.s; if (!symbol || !(t.p > 0)) continue;
      const ts = t.t, price = t.p; ticks += 1;

      let s = state.get(symbol);
      if (!s) { s = { hist: [], sawPullback: false, pullTs: null, last: { CONT: null, FADE: null } }; state.set(symbol, s); }
      s.hist.push({ t: ts, p: price });
      if (s.hist.length > 2) {
        const floor = ts - K.HIST_MS;
        let drop = 0;
        while (drop < s.hist.length - 1 && s.hist[drop].t < floor) drop += 1;
        if (drop) s.hist.splice(0, drop);
      }
      for (const k of Object.keys(trackers)) trackers[k].observe(symbol, price, ts);

      const p5 = priceAt(s.hist, ts - K.SHORT_MS);
      const p10 = priceAt(s.hist, ts - K.MID_MS);
      const p20 = priceAt(s.hist, ts - K.EXT_MS);
      const p60 = priceAt(s.hist, ts - K.CTX_MS);
      if (!p5 || !p10 || !p20 || !p60) continue;
      const r5 = pct(price, p5.p), r10 = pct(price, p10.p), r20 = pct(price, p20.p), r60 = pct(price, p60.p);
      const p5prev = priceAt(s.hist, ts - 2 * K.SHORT_MS);
      const r5prev = p5prev ? pct(p10.p, p5prev.p) : null;
      const previous10 = previousReturnPct(r10, r20);

      let hi = -Infinity, lo = Infinity;
      for (let i = s.hist.length - 1; i >= 0; i--) { const h = s.hist[i]; if (h.t < ts - K.EXT_LOOK_MS) break; if (h.p > hi) hi = h.p; if (h.p < lo) lo = h.p; }

      // ---------------- CONT: after a pullback, short window re-accelerates ----------------
      const d60 = Math.abs(r60) >= K.CTX_MIN ? Math.sign(r60) : 0;
      if (d60 !== 0) {
        if (r10 * d60 <= -K.PULLBACK_MIN) { s.sawPullback = true; s.pullTs = ts; }
        const reaccel = s.sawPullback && r5 * d60 > 0 && r5prev != null && (r5 * d60) > (r5prev * d60);
        if (reaccel && (s.last.CONT == null || ts - s.last.CONT >= K.SAMPLE_MS)) {
          s.last.CONT = ts;
          const dir = d60 > 0 ? 'BUY' : 'SELL';
          const distExtreme = d60 > 0 ? (hi - price) / price * 100 : (price - lo) / price * 100;
          trackers.CONT.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: dir, display: dir === 'BUY' ? '🟢 BUY' : '🔴 SELL', roc10: r5, roc20: r60 });
          meta.CONT.set(symbol + '|' + ts, { reAccelMag: Math.abs(r5), delayMs: s.pullTs == null ? 0 : ts - s.pullTs, distExtreme, ctxMag: Math.abs(r60), dir });
          fires.CONT[day] = (fires.CONT[day] || 0) + 1;
          s.sawPullback = false;
        }
      }

      // ---------------- FADE: extension decelerating (exhaustion) ----------------
      const extDir = (r20 >= K.EXT_MIN && r60 >= K.EXT_MIN) ? 'UP' : (r20 <= -K.EXT_MIN && r60 <= -K.EXT_MIN) ? 'DOWN' : null;
      if (extDir != null && previous10 != null) {
        const accel = r10 - previous10;
        const decel = extDir === 'UP' ? accel < 0 : accel > 0;
        const trig = decel && (extDir === 'UP' ? r10 < 0 : r10 > 0);
        if (trig && (s.last.FADE == null || ts - s.last.FADE >= K.SAMPLE_MS)) {
          s.last.FADE = ts;
          const dir = extDir === 'UP' ? 'SELL' : 'BUY';
          const distExtreme = extDir === 'UP' ? (hi - price) / price * 100 : (price - lo) / price * 100;
          trackers.FADE.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: dir, display: dir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
          meta.FADE.set(symbol + '|' + ts, { decelMag: Math.abs(accel), delayMs: 0, distExtreme, ctxMag: Math.abs(r20), dir });
          fires.FADE[day] = (fires.FADE[day] || 0) + 1;
        }
      }
    }
    for (const k of Object.keys(trackers)) {
      for (const symbol of [...trackers[k].pending.keys()]) for (const p of (trackers[k].pending.get(symbol) || []).slice()) trackers[k].observe(symbol, p.entry, p.entryTs + trackers[k].config.maxHoldMs + 1);
    }
  }

  const rowsOf = (k) => trackers[k].finalized.map((o) => Object.assign({}, o, meta[k].get(o.symbol + '|' + o.ts) || {}));
  const summarize = (rows) => {
    const m10 = vals(rows, 10000), m20 = vals(rows, 20000);
    const mean = (a) => a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
    const med = (a) => { if (!a.length) return null; const s = a.slice().sort((x, y) => x - y); return s[Math.floor(s.length / 2)]; };
    return {
      n: rows.length,
      forward10s: { mean: mean(m10), median: med(m10), pPositive: m10.length ? m10.filter((x) => x > 0).length / m10.length : null, pOverCost: m10.length ? m10.filter((x) => x > COST).length / m10.length : null },
      forward20s: { mean: mean(m20), median: med(m20), pPositive: m20.length ? m20.filter((x) => x > 0).length / m20.length : null, pOverCost: m20.length ? m20.filter((x) => x > COST).length / m20.length : null, pOver10bp: m20.length ? m20.filter((x) => x > 0.10).length / m20.length : null },
      netExpectancyR: rows.length ? rows.reduce((s, r) => s + r.netR, 0) / rows.length : null,
      expectancyR: rows.length ? rows.reduce((s, r) => s + r.r, 0) / rows.length : null,
      winRate: rows.length ? rows.filter((r) => r.win).length / rows.length : null,
    };
  };
  const bucketed = (rows) => {
    const out = {};
    for (const feat of Object.keys(BUCKETS)) {
      out[feat] = {};
      for (const r of rows) { const b = bucketOf(BUCKETS[feat], r[feat]); (out[feat][b] = out[feat][b] || []).push(r); }
      for (const b of Object.keys(out[feat])) out[feat][b] = summarize(out[feat][b]);
    }
    return out;
  };

  const contRows = rowsOf('CONT'), fadeRows = rowsOf('FADE');
  const tooLate = {
    shareDistLt005: contRows.length ? contRows.filter((r) => (r.distExtreme || 0) < 0.05).length / contRows.length : null,
    shareDistLt010: contRows.length ? contRows.filter((r) => (r.distExtreme || 0) < 0.10).length / contRows.length : null,
    shareDelayGt15s: contRows.length ? contRows.filter((r) => (r.delayMs || 0) > 15000).length / contRows.length : null,
  };

  const report = {
    generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true,
    data: { days, ticks, fires },
    constants: K, outcome: OUTCOME,
    continuation: summarize(contRows),
    exhaustion: summarize(fadeRows),
    continuationByFeature: bucketed(contRows),
    exhaustionByFeature: bucketed(fadeRows),
    tooLate,
    required: {
      costPct: COST,
      note: 'a trigger must produce forward 10-20s movement whose NET expectancy is positive; the numbers above show how often that happens today',
    },
  };
  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 'trigger-characteristics.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log(EVIDENCE);
  console.log('days ' + days.join(', ') + ' · ticks ' + ticks);
  console.log('');
  console.log('  CONTINUATION (pullback then short-window re-acceleration):');
  printBlock(report.continuation);
  console.log('  EXHAUSTION (extension decelerating, fade):');
  printBlock(report.exhaustion);
  console.log('  CONT by feature (n / mean 10s / mean 20s / netExpR):');
  for (const feat of Object.keys(report.continuationByFeature)) {
    const parts = Object.keys(report.continuationByFeature[feat]).sort().map((b) => { const v = report.continuationByFeature[feat][b]; return b + ': ' + v.n + '/' + fnum(v.forward10s.mean, 4) + '/' + fnum(v.forward20s.mean, 4) + '/' + fnum(v.netExpectancyR); });
    console.log('    ' + feat.padEnd(12) + parts.join('  '));
  }
  console.log('  TOO LATE at the trigger moment: dist<0.05% ' + fpct(tooLate.shareDistLt005) + ' · dist<0.10% ' + fpct(tooLate.shareDistLt010) + ' · delay>15s ' + fpct(tooLate.shareDelayGt15s));
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return report;
}

function vals(rows, ms) { return rows.map((r) => r.movesByHorizon && r.movesByHorizon[ms]).filter((x) => x != null && isFinite(x)); }
function printBlock(b) {
  console.log('    n=' + b.n + '  fwd10s mean ' + fnum(b.forward10s.mean, 4) + '% (P>0 ' + fpct(b.forward10s.pPositive) + ', P>cost ' + fpct(b.forward10s.pOverCost) + ')');
  console.log('         fwd20s mean ' + fnum(b.forward20s.mean, 4) + '% (P>0 ' + fpct(b.forward20s.pPositive) + ', P>cost ' + fpct(b.forward20s.pOverCost) + ', P>10bp ' + fpct(b.forward20s.pOver10bp) + ')');
  console.log('         win ' + fpct(b.winRate) + '  expR ' + fnum(b.expectancyR) + '  netExpR ' + fnum(b.netExpectancyR));
}
function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
module.exports = { main, LABEL, K };
