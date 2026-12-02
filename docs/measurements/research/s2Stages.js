'use strict';

/**
 * research/s2Stages.js — READ-ONLY stage-2 diagnosis of S2_EXTENSION_REVERSAL.
 *
 * NOT a strategy, NOT an optimizer. It takes the SAME S2 event the structure study
 * found gross-positive-but-net-negative, follows ONE episode through
 *     EXTENSION → DECELERATION → REVERSAL TRIGGER → ENTRY
 * and measures forward expectancy at EACH stage, so the loss can be attributed.
 *
 * It then measures expectancy CONDITIONALLY on structural features (magnitude,
 * duration, speed, distance from the extreme) and classifies each entry as
 * GOOD_REVERSAL / TOO_SMALL_TO_TRADE / TOO_LATE / FALSE_REVERSAL.
 *
 * ONE new hypothesis is tested: requiring a MEANINGFUL extension/deceleration
 * EVENT rather than a continuously-true state. No threshold search is performed.
 *
 *   node research/s2Stages.js [--day=YYYY-MM-DD] [--out=...]
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const { priceAt, previousReturnPct } = require('../strategies/roc/rocEngineV2');
const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');
const { setupStats } = require('./structureMetrics');

const LABEL = 'S2 STAGE-2 DIAGNOSIS — SCALPING (READ-ONLY)';
const EVIDENCE = 'DEVELOPMENT CORPUS (discovery tapes) — NOT Phase 5A independent validation';

// PRE-DECLARED structural constants (percent / ms). Nothing here is tuned.
const K = Object.freeze({
  IMP_MS: 60000,
  SHORT_MS: 10000,
  EXT_MS: 20000,
  EXT_MIN: 0.30,          // extension magnitude floor (same as the structure study)
  EXT_LOOK_MS: 60000,     // window for "distance from recent extreme"
  HIST_MS: 180000,
  COOLDOWN_MS: 15000,     // one entry per episode per symbol
  // hypothesis E1: a MEANINGFUL event rather than a continuous state
  EVENT_EXT_MIN: 0.50,    // extension must be clearly beyond the floor
  EVENT_DECEL_MIN: 0.05,  // deceleration must be a discrete, non-trivial turn
  EVENT_RETRACE_MAX: 0.50,
  // classification
  SMALL_EXT: 0.50,
  LATE_RETRACE: 0.50,
  FALSE_ADVERSE_15S: 0.10,
});

// horizons include the immediate windows so "MFE/MAE immediately after the event" is visible
const OUTCOME = { horizonsMs: [5000, 15000, 30000, 60000, 120000, 300000], primaryHorizonMs: 60000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 300000, targetR: 1.0 };

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = process.env.GB_ORDERFLOW_DIR || path.join(ROOT, 'data', 'orderflow');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function tapeDays() {
  return fs.readdirSync(TAPE_DIR).map((f) => /^ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(f)).filter(Boolean).map((m) => m[1]).sort();
}
function pct(a, b) { return ((a / b) - 1) * 100; }

const BUCKETS = Object.freeze({
  extMag: [0.30, 0.50, 1.00, 2.00],
  decelMag: [0.00, 0.05, 0.15, 0.50],
  extDurMs: [0, 5000, 15000, 60000],
  decelDurMs: [0, 1000, 5000, 15000],
  revSpeed: [0.00, 0.05, 0.15, 0.50],
  distExtreme: [0.00, 0.05, 0.15, 0.50],
});
function bucketOf(edges, v) {
  const a = Math.abs(Number(v));
  for (let i = edges.length - 1; i >= 0; i--) if (a >= edges[i]) return 'ge' + edges[i];
  return 'lt' + edges[0];
}

async function main() {
  const one = arg('day', null);
  const days = one ? [one] : tapeDays();
  if (!days.length) { console.log('no tapes'); return; }

  const stages = { EXTENSION: [], EXTENSION_MEANINGFUL: [], DECELERATION: [], TRIGGER: [], EVENT_E1: [] };
  const flags = {};       // key: stage -> symbol|ts -> feature object
  for (const k of Object.keys(stages)) flags[k] = new Map();
  const stageRows = {};   // key: stage -> rows (accumulated, then deterministically ordered)
  for (const k of Object.keys(stages)) stageRows[k] = [];

  let ticks = 0;
  const funnel = { episodes: 0, decelerated: 0, triggered: 0, failedBeforeDecel: 0 };
  const perDayEntries = {};

  for (const day of days) {
    // FRESH per-session state and trackers. No price history, episode, cooldown or
    // outcome may cross the session boundary: priceAt() returns the last tick <=
    // target, so a surviving overnight price fabricates an extension at the open and
    // the per-session numbers depend on which other sessions were loaded.
    const state = new Map();
    const trackers = {};
    for (const k of Object.keys(stages)) trackers[k] = createOutcomeTracker(OUTCOME);
    const file = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    for await (const line of rl) {
      if (!line) continue;
      let t; try { t = JSON.parse(line); } catch (_) { continue; }
      const symbol = t.s; if (!symbol || !(t.p > 0)) continue;
      const ts = t.t, price = t.p; ticks += 1;

      let s = state.get(symbol);
      if (!s) { s = { hist: [], ep: null, lastEntryTs: null }; state.set(symbol, s); }
      s.hist.push({ t: ts, p: price });
      if (s.hist.length > 2) {
        const floor = ts - K.HIST_MS;
        let drop = 0;
        while (drop < s.hist.length - 1 && s.hist[drop].t < floor) drop += 1;
        if (drop) s.hist.splice(0, drop);
      }

      for (const k of Object.keys(stages)) trackers[k].observe(symbol, price, ts);

      const p10 = priceAt(s.hist, ts - K.SHORT_MS);
      const p20 = priceAt(s.hist, ts - K.EXT_MS);
      const p60 = priceAt(s.hist, ts - K.IMP_MS);
      if (!p10 || !p20 || !p60) continue;
      const r10 = pct(price, p10.p), r20 = pct(price, p20.p), r60 = pct(price, p60.p);
      const previous10 = previousReturnPct(r10, r20);
      if (previous10 == null) continue;
      const accel = r10 - previous10;

      // recent extreme for "distance from the extreme"
      let hi = -Infinity, lo = Infinity;
      for (let i = s.hist.length - 1; i >= 0; i--) { const h = s.hist[i]; if (h.t < ts - K.EXT_LOOK_MS) break; if (h.p > hi) hi = h.p; if (h.p < lo) lo = h.p; }

      const extDir = (r20 >= K.EXT_MIN && r60 >= K.EXT_MIN) ? 'UP' : (r20 <= -K.EXT_MIN && r60 <= -K.EXT_MIN) ? 'DOWN' : null;
      const decel = extDir != null && (extDir === 'UP' ? accel < 0 : accel > 0);
      const trigger = decel && (extDir === 'UP' ? r10 < 0 : r10 > 0);
      const revDir = extDir === 'UP' ? 'SELL' : 'BUY';

      // ---- episode lifecycle: one extension at a time per symbol ----
      if (s.ep == null) {
        if (extDir != null && (s.lastEntryTs == null || ts - s.lastEntryTs >= K.COOLDOWN_MS)) {
          s.ep = { dir: extDir, revDir, extTs: ts, extPrice: price, extR20: r20, extR60: r60, decelTs: null, decelAccel: null };
          funnel.episodes += 1;
          const key = symbol + '|' + ts;
          const extFeat = { extMag: Math.abs(r20), distExtreme: extDir === 'UP' ? (hi - price) / price * 100 : (price - lo) / price * 100, direction: revDir, day };
          trackers.EXTENSION.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: revDir, display: revDir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
          flags.EXTENSION.set(key, extFeat);
          // hypothesis E1 measured EARLY: a meaningful extension event, entered at the extension
          if (Math.abs(r20) >= K.EVENT_EXT_MIN) {
            trackers.EXTENSION_MEANINGFUL.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: revDir, display: revDir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
            flags.EXTENSION_MEANINGFUL.set(key, extFeat);
          }
        }
      } else {
        const ep = s.ep;
        if (ep.decelTs == null && decel && ep.dir === extDir) {
          ep.decelTs = ts; ep.decelAccel = accel;
          funnel.decelerated += 1;
          const key = symbol + '|' + ts;
          trackers.DECELERATION.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: ep.revDir, display: ep.revDir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
          flags.DECELERATION.set(key, { decelMag: Math.abs(accel), extDurMs: ts - ep.extTs });
        }
        if (ep.decelTs != null && trigger && ep.dir === extDir) {
          const retraceFrac = Math.abs(r20) > 0 ? Math.abs(r10) / Math.abs(r20) : 0;
          const distExtreme = ep.dir === 'UP' ? (hi - price) / price * 100 : (price - lo) / price * 100;
          const feat = {
            extMag: Math.abs(ep.extR20), decelMag: Math.abs(ep.decelAccel),
            extDurMs: ts - ep.extTs, decelDurMs: ts - ep.decelTs,
            revSpeed: Math.abs(r10), distExtreme, retraceFrac,
            direction: ep.revDir, day,
          };
          const key = symbol + '|' + ts;
          trackers.TRIGGER.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: ep.revDir, display: ep.revDir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
          flags.TRIGGER.set(key, feat);
          // hypothesis E1: MEANINGFUL EVENT subset
          if (feat.extMag >= K.EVENT_EXT_MIN && feat.decelMag >= K.EVENT_DECEL_MIN && retraceFrac < K.EVENT_RETRACE_MAX) {
            trackers.EVENT_E1.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: ep.revDir, display: ep.revDir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
            flags.EVENT_E1.set(key, feat);
          }
          funnel.triggered += 1;
          perDayEntries[day] = (perDayEntries[day] || 0) + 1;
          s.lastEntryTs = ts;
          s.ep = null;
        } else if (extDir == null || extDir !== ep.dir || Math.abs(r20) < K.EXT_MIN * 0.5) {
          if (ep.decelTs == null) funnel.failedBeforeDecel += 1;
          s.ep = null;
        }
      }
    }
    for (const k of Object.keys(stages)) settleAll(trackers[k]);
    for (const k of Object.keys(stages)) for (const o of trackers[k].finalized) stageRows[k].push(Object.assign({}, o, flags[k].get(o.symbol + '|' + o.ts) || {}));
  }
  // Deterministic row order (ts, then symbol) so every reported number is invariant
  // to the order sessions were requested in.
  for (const k of Object.keys(stages)) stageRows[k].sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0));

  const rowsOf = (k) => stageRows[k];
  const stageStats = {};
  for (const k of Object.keys(stages)) stageStats[k] = setupStats(rowsOf(k), OUTCOME);

  // classification of TRIGGER entries
  const trig = rowsOf('TRIGGER');
  const classes = { GOOD_REVERSAL: [], TOO_SMALL_TO_TRADE: [], TOO_LATE: [], FALSE_REVERSAL: [] };
  for (const r of trig) {
    const imm15 = r.movesByHorizon ? r.movesByHorizon[15000] : null;
    if ((r.retraceFrac || 0) >= K.LATE_RETRACE) classes.TOO_LATE.push(r);
    else if ((r.extMag || 0) < K.SMALL_EXT) classes.TOO_SMALL_TO_TRADE.push(r);
    else if (imm15 != null && imm15 <= -K.FALSE_ADVERSE_15S) classes.FALSE_REVERSAL.push(r);
    else classes.GOOD_REVERSAL.push(r);
  }
  const classStats = {};
  for (const k of Object.keys(classes)) classStats[k] = setupStats(classes[k], OUTCOME);

  // conditional expectancy by feature bucket (REPORTING, not tuning)
  const cond = {};
  for (const feat of Object.keys(BUCKETS)) {
    cond[feat] = {};
    for (const r of trig) {
      const b = bucketOf(BUCKETS[feat], r[feat] == null ? 0 : r[feat]);
      if (!cond[feat][b]) cond[feat][b] = [];
      cond[feat][b].push(r);
    }
    for (const b of Object.keys(cond[feat])) cond[feat][b] = shortStat(cond[feat][b]);
  }

  // the same bucket view for the EXTENSION stage, so "enter earlier" can be judged
  const condExt = {};
  for (const feat of Object.keys(BUCKETS)) {
    condExt[feat] = {};
    for (const r of rowsOf('EXTENSION')) {
      const b = bucketOf(BUCKETS[feat], r[feat] == null ? 0 : r[feat]);
      if (!condExt[feat][b]) condExt[feat][b] = [];
      condExt[feat][b].push(r);
    }
    for (const b of Object.keys(condExt[feat])) condExt[feat][b] = shortStat(condExt[feat][b]);
  }

  // per-day breakdown for the single-day-dependency gate
  const byDayStages = {};
  for (const k of ['EXTENSION', 'EXTENSION_MEANINGFUL', 'TRIGGER', 'EVENT_E1']) {
    const g = {};
    for (const r of rowsOf(k)) { const d = r.day || '?'; (g[d] = g[d] || []).push(r); }
    byDayStages[k] = Object.fromEntries(Object.entries(g).sort().map(([d, rs]) => [d, shortStat(rs)]));
  }

  const report = {
    generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true,
    data: { days, ticks, perDayEntries },
    constants: K, outcome: OUTCOME,
    funnel,
    stageStats,
    classStats: Object.fromEntries(Object.entries(classStats).map(([k, v]) => [k, pick(v)])),
    conditionalAtTrigger: cond,
    conditionalAtExtension: condExt,
    byDayStages,
    leakageNote: 'FALSE_REVERSAL is defined using the 15s post-entry move, so GOOD vs FALSE is NOT an entry rule; it identifies an invalidation/exit need and is reported as such.',
  };
  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 's2-stage-diagnosis.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));

  // ---- console ----
  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('days ' + days.join(', ') + ' · ticks ' + ticks);
  console.log('funnel:', JSON.stringify(funnel));
  console.log('');
  console.log('  STAGE forward expectancy (same episodes):');
  console.log('    stage          n       win%    grossPF  netPF   expR    netExpR   5s move   15s move');
  for (const k of ['EXTENSION', 'EXTENSION_MEANINGFUL', 'DECELERATION', 'TRIGGER', 'EVENT_E1']) {
    const s = stageStats[k], m5 = meanMove(rowsOf(k), 5000), m15 = meanMove(rowsOf(k), 15000);
    console.log('    ' + k.padEnd(13) + String(s.trades).padStart(6) + '  ' + fpct(s.winRate).padStart(6) + '  ' + fpf(s.grossPF).padStart(6) + '  ' + fpf(s.netPF).padStart(6) + '  ' + fnum(s.expectancyR).padStart(7) + '  ' + fnum(s.netExpectancyR).padStart(7) + '  ' + fnum(m5, 4).padStart(7) + '  ' + fnum(m15, 4).padStart(7));
  }
  console.log('');
  console.log('  CLASSIFICATION of TRIGGER entries:');
  console.log('    class                 n       share   win%    grossPF  netPF   expR    netExpR   immMFE   immMAE');
  const tot = trig.length;
  for (const k of Object.keys(classes)) {
    const s = classStats[k];
    console.log('    ' + k.padEnd(20) + String(s.trades).padStart(6) + '  ' + fpct(tot ? s.trades / tot : null).padStart(6) + '  ' + fpct(s.winRate).padStart(6) + '  ' + fpf(s.grossPF).padStart(6) + '  ' + fpf(s.netPF).padStart(6) + '  ' + fnum(s.expectancyR).padStart(7) + '  ' + fnum(s.netExpectancyR).padStart(7) + '  ' + fnum(s.avgMFE, 3).padStart(7) + '  ' + fnum(s.avgMAE, 3).padStart(7));
  }
  console.log('');
  console.log('  CONDITIONAL netExpR at TRIGGER (n / netExpR):');
  for (const feat of Object.keys(BUCKETS)) {
    const parts = Object.keys(cond[feat]).sort().map((b) => b + ': ' + cond[feat][b].n + '/' + fnum(cond[feat][b].netExpectancyR));
    console.log('    ' + feat.padEnd(12) + parts.join('  '));
  }
  console.log('');
  console.log('  CONDITIONAL netExpR at EXTENSION (n / netExpR):');
  for (const feat of Object.keys(BUCKETS)) {
    const parts = Object.keys(condExt[feat]).sort().map((b) => b + ': ' + condExt[feat][b].n + '/' + fnum(condExt[feat][b].netExpectancyR));
    console.log('    ' + feat.padEnd(12) + parts.join('  '));
  }
  console.log('');
  console.log('  PER-DAY netExpR (single-day-dependency gate):');
  for (const k of Object.keys(byDayStages)) {
    const parts = Object.keys(byDayStages[k]).map((d) => d.slice(5) + ': ' + byDayStages[k][d].n + '/' + fnum(byDayStages[k][d].netExpectancyR));
    console.log('    ' + k.padEnd(21) + parts.join('  '));
  }
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return report;
}

function shortStat(rows) {
  return { n: rows.length, netExpectancyR: rows.length ? rows.reduce((s, r) => s + r.netR, 0) / rows.length : null, expectancyR: rows.length ? rows.reduce((s, r) => s + r.r, 0) / rows.length : null, winRate: rows.length ? rows.filter((r) => r.win).length / rows.length : null };
}
function pick(s) { return { trades: s.trades, winRate: s.winRate, grossPF: s.grossPF, netPF: s.netPF, expectancyR: s.expectancyR, netExpectancyR: s.netExpectancyR, avgMFE: s.avgMFE, avgMAE: s.avgMAE, maxAdversePct: s.maxAdversePct, maxDrawdownRPerTrade: s.maxDrawdownRPerTrade, lateShare: s.lateShare }; }
function meanMove(rows, ms) { const v = rows.map((r) => r.movesByHorizon && r.movesByHorizon[ms]).filter((x) => x != null && isFinite(x)); return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null; }
function settleAll(tr) { for (const symbol of [...tr.pending.keys()]) for (const p of (tr.pending.get(symbol) || []).slice()) tr.observe(symbol, p.entry, p.entryTs + tr.config.maxHoldMs + 1); }
function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }
function fpf(x) { return x == null ? 'n/a' : (isFinite(x) ? x.toFixed(2) : 'inf'); }

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
module.exports = { main, LABEL, K };
