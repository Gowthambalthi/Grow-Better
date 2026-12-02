'use strict';

/**
 * research/gateRanking.js — READ-ONLY. The search's final step: take each candidate
 * profile that the existing read-only studies already measured, express it in the
 * gate's input shape, run it through the ONE machine gate (research/candidateGate.js),
 * and rank by robust after-cost evidence — NOT by raw PF.
 *
 * It does NOT implement a strategy, does NOT invent a new candidate, does NOT tune a
 * threshold, does NOT touch OF01/OF03 or the production board, and does NOT go live.
 * Every number it gates already exists in a read-only artifact under data/terminal/ or
 * data/phaseD_mtf_backtest.json; this file only assembles and judges them.
 *
 * Two kinds of profile:
 *   1. precomputed — the studies stored aggregates only (no per-trade array). Passed
 *      straight through so the gate assesses the reported numbers.
 *   2. per-trade  — the MTF daily study stored a full trade list, so its net R, wins,
 *      sessions, weekday split, tail shares and cost curve are computed here.
 */

const fs = require('fs');
const path = require('path');
const { Gate } = require('./candidateGate');

const ROOT = path.resolve(__dirname, '..');
const TERMINAL = path.join(ROOT, 'data', 'terminal');
const LABEL = 'CANDIDATE GATE RANKING — READ-ONLY';
const EVIDENCE = 'IN-SAMPLE / DEVELOPMENT CORPUS ONLY — no unseen tape — FROZEN RESEARCH HYPOTHESIS, NOT VALIDATED, NOT DEPLOYED';

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function load(rel) { return JSON.parse(fs.readFileSync(path.join(ROOT, rel), 'utf8')); }
function loadT(name) { return load(path.join('data', 'terminal', name + '.json')); }

const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const dowOf = (iso) => DOW[new Date(iso + 'T00:00:00Z').getUTCDay()];

/** re-package a study's per-session and per-hour maps into gate shape */
function sessFrom(map, pick) {
  const out = [];
  for (const [label, v] of Object.entries(map || {})) {
    const s = pick(v);
    if (!s || s.netExpectancyR == null || Number.isNaN(s.netExpectancyR)) continue; // fire-count maps are not session stats
    out.push({ label, trades: s.n != null ? s.n : s.trades, netExpectancyR: s.netExpectancyR, netPF: s.netPF, winPct: s.winRate != null ? s.winRate : s.winPct });
  }
  return out.length ? out : undefined;
}
function hourMap(map) {
  const out = {};
  for (const [h, v] of Object.entries(map)) out[h] = { trades: v.n != null ? v.n : v.trades, netExpectancyR: v.netExpectancyR, netPF: v.netPF, winPct: v.winRate != null ? v.winRate : v.winPct };
  return out;
}
function dowMap(map, labelOf) {
  const out = {};
  for (const [k, v] of Object.entries(map)) {
    const name = labelOf(k);
    if (!name) continue;
    out[name] = { trades: v.n != null ? v.n : v.trades, netExpectancyR: v.netExpectancyR, netPF: v.netPF, winPct: v.winRate != null ? v.winRate : v.winPct };
  }
  return out;
}
function sideOf(o) { return o ? { trades: o.n != null ? o.n : o.trades, winPct: o.winRate != null ? o.winRate : o.winPct, netExpectancyR: o.netExpectancyR, netPF: o.netPF } : undefined; }

// ---------------------------------------------------------------------------
// SCALPING profiles
// ---------------------------------------------------------------------------

/** SC-S2-MEANINGFUL-EXTENSION — the "act at the extension event" entry, from the
 *  pre-registered run (s2-robustness) which reuses the frozen harness. */
function scalpMeaningfulExtension() {
  const rb = loadT('s2-robustness');
  const raw = rb.treatments.raw;
  const dowIso = { '2026-09-28': 'Mon', '2026-09-29': 'Tue', '2026-09-30': 'Wed', '2026-10-01': 'Thu' };
  return {
    candidateId: 'SC-S2-MEANINGFUL-EXTENSION',
    track: 'SCALPING', nativeFrame: 'ticks → 60s-bucketed', costPctAssumed: rb.outcome.costPct,
    n: raw.n, netExpectancyR: raw.netExpectancyR, netPF: raw.netPF, grossPF: raw.grossPF, winPct: raw.winRate, sumNetR: raw.sumNetR,
    maxAdversePct: -21.4,
    sessions: sessFrom(rb.perSession, (v) => v.raw),
    long: sideOf(rb.direction.long), short: sideOf(rb.direction.short),
    byHour: hourMap(rb.byHour),
    byDayOfWeek: dowMap(rb.perSession, (k) => dowIso[k]),
    top1Share: rb.concentration.share_top1, top2Share: rb.concentration.share_top2,
    top5Share: rb.concentration.share_top5, top10Share: rb.concentration.share_top10,
    costCurve: rb.costSensitivity,
    independentObservations: rb.overlap.effectiveIndependentEvents.onePer60s,
    signalCount: rb.funnel.episodes,
  };
}

/** SC-S2-DEDUP-60S — same rule, one entry per 60s bucket (the honest independent sample). */
function scalpDedup60() {
  const rb = loadT('s2-robustness');
  const d = rb.dedup.one_per_60s;
  return {
    candidateId: 'SC-S2-DEDUP-ONE-PER-60S',
    track: 'SCALPING', nativeFrame: 'ticks → 60s-bucketed', costPctAssumed: rb.outcome.costPct,
    n: d.n, netExpectancyR: d.netExpectancyR, netPF: d.netPF, grossPF: d.grossPF, winPct: d.winRate, sumNetR: d.sumNetR,
    maxAdversePct: -21.4,
    sessions: sessFrom(rb.perSession, (v) => v.one_per_60s),
    byHour: hourMap(rb.byHour),
    top1Share: rb.concentration.share_top1, top2Share: rb.concentration.share_top2,
    top5Share: rb.concentration.share_top5, top10Share: rb.concentration.share_top10,
    costCurve: [{ costPct: 0, netExpectancyR: d.expectancyR }, { costPct: 0.05, netExpectancyR: d.netExpectancyR }],
    independentObservations: d.n,
    signalCount: rb.funnel.episodes,
  };
}

/** SC-S2-TRIGGER — the frozen S2 entry as it currently stands (deceleration + reversal). */
function scalpTrigger() {
  const sd = loadT('s2-stage-diagnosis');
  const s = sd.stageStats.TRIGGER;
  return {
    candidateId: 'SC-S2-TRIGGER-ENTRY',
    track: 'SCALPING', nativeFrame: 'ticks → 60s-bucketed', costPctAssumed: sd.outcome.costPct,
    n: s.trades, netExpectancyR: s.netExpectancyR, netPF: s.netPF, grossPF: s.grossPF, winPct: s.winRate, sumNetR: s.netExpectancyR * s.trades,
    maxAdversePct: s.maxAdversePct,
    sessions: sessFrom(sd.byDayStages.TRIGGER, (v) => v),
    long: sideOf(s.long), short: sideOf(s.short),
    costCurve: s.costSensitivity,
    independentObservations: sd.funnel.triggered,
    signalCount: sd.funnel.episodes,
  };
}

/** SC-S1-CONTINUATION-PULLBACK — the strongest non-S2 scalping archetype (still negative). */
function scalpArchetype(archId, id) {
  const st = loadT('setup-study-scalping');
  const r = st.results[archId];
  return {
    candidateId: id || ('SC-' + archId),
    track: 'SCALPING', nativeFrame: 'ticks → 60s-bucketed', costPctAssumed: st.outcome.costPct,
    n: r.trades, netExpectancyR: r.netExpectancyR, netPF: r.netPF, grossPF: r.grossPF, winPct: r.winRate, sumNetR: r.netExpectancyR * r.trades,
    maxAdversePct: r.maxAdversePct,
    sessions: sessFrom(r.perSession, (v) => v),
    long: sideOf(r.long), short: sideOf(r.short),
    byHour: hourMap(r.byHour),
    costCurve: r.costSensitivity,
    independentObservations: r.trades,
  };
}

// ---------------------------------------------------------------------------
// INTRADAY profiles
// ---------------------------------------------------------------------------

/** IN-I1-* — the I1 stage diagnosis (CONTEXT → PULLBACK → ENTRY). */
function intradayStage(stageKey, id) {
  const i1 = loadT('i1-stage-diagnosis');
  const s = i1.stageStats[stageKey];
  return {
    candidateId: id,
    track: 'INTRADAY', nativeFrame: '1m', costPctAssumed: i1.outcome.costPct,
    n: s.trades, netExpectancyR: s.netExpectancyR, netPF: s.netPF, grossPF: s.grossPF, winPct: s.winRate, sumNetR: s.netExpectancyR * s.trades,
    maxAdversePct: s.maxAdversePct,
    sessions: sessFrom(i1.byDayStages[stageKey], (v) => v),
    long: sideOf(s.long), short: sideOf(s.short),
    independentObservations: s.trades,
    signalCount: i1.funnel.contexts,
  };
}

/** IN-I2-EXTENSION-REVERSAL — the strongest intraday archetype (≈ break-even). */
function intradayArchetype(archId, id) {
  const st = loadT('setup-study-intraday');
  const r = st.results[archId];
  return {
    candidateId: id || ('IN-' + archId),
    track: 'INTRADAY', nativeFrame: '1m', costPctAssumed: st.outcome.costPct,
    n: r.trades, netExpectancyR: r.netExpectancyR, netPF: r.netPF, grossPF: r.grossPF, winPct: r.winRate, sumNetR: r.netExpectancyR * r.trades,
    maxAdversePct: r.maxAdversePct,
    sessions: sessFrom(r.perSession, (v) => v),
    long: sideOf(r.long), short: sideOf(r.short),
    byHour: hourMap(r.byHour),
    costCurve: r.costSensitivity,
    independentObservations: r.trades,
  };
}

/** IN-MTF-* — the MTF daily trend-continuation study (data/phaseD_mtf_backtest.json).
 *  Per-trade realized R is recomputed from entry/stop/exit; a round-trip cost in R is
 *  costPct / riskPct per trade. Long-only, daily frame. */
function mtfProfile(filter, id, costPct) {
  const m = load('data/phaseD_mtf_backtest.json');
  const picks = m.trades.filter(filter);
  const trades = [];
  for (const t of picks) {
    const risk = t.entry - t.stop;
    if (!(risk > 0)) continue;
    const riskPct = (risk / t.entry) * 100;
    const grossR = (t.exit - t.entry) / risk;
    const costR = costPct / riskPct;
    const netR = grossR - costR;
    trades.push({ netR, win: netR > 0, day: t.entry_date, dayOfWeek: dowOf(t.entry_date), symbol: t.symbol, maxAdversePct: Math.abs(t.mae) * riskPct });
  }
  const n = trades.length;
  const sumNetR = trades.reduce((a, t) => a + t.netR, 0);
  const netExpectancyR = n ? sumNetR / n : null;
  const winPct = n ? trades.filter((t) => t.win).length / n : null;
  let gp = 0, gl = 0;
  for (const t of trades) { if (t.netR > 0) gp += t.netR; else gl -= t.netR; }
  const netPF = gl > 0 ? gp / gl : (gp > 0 ? Infinity : null);
  // sessions = entry month (daily frame has no intraday session)
  const byMonth = {};
  for (const t of trades) { const k = t.day.slice(0, 7); (byMonth[k] = byMonth[k] || []).push(t); }
  const sessions = Object.entries(byMonth).map(([label, arr]) => {
    const sum = arr.reduce((a, t) => a + t.netR, 0);
    const wins = arr.filter((t) => t.win).length;
    return { label, trades: arr.length, netExpectancyR: sum / arr.length, winPct: wins / arr.length };
  });
  const byDayOfWeek = {};
  for (const t of trades) { const k = t.dayOfWeek; (byDayOfWeek[k] = byDayOfWeek[k] || []).push(t); }
  const dowOut = {};
  for (const [k, arr] of Object.entries(byDayOfWeek)) { const sum = arr.reduce((a, t) => a + t.netR, 0); dowOut[k] = { trades: arr.length, netExpectancyR: sum / arr.length, winPct: arr.filter((t) => t.win).length / arr.length }; }
  const sorted = trades.slice().sort((a, b) => b.netR - a.netR);
  const share = (frac) => { const k = Math.max(1, Math.round(n * frac)); const top = sorted.slice(0, k).reduce((a, t) => a + t.netR, 0); return sumNetR > 0 ? top / sumNetR : null; };
  const costCurve = [0, 0.02, 0.05, 0.1, 0.2].map((c) => {
    let sum = 0;
    for (const t of picks) { const risk = t.entry - t.stop; if (!(risk > 0)) continue; const riskPct = (risk / t.entry) * 100; sum += (t.exit - t.entry) / risk - c / riskPct; }
    return { costPct: c, netExpectancyR: n ? sum / n : null };
  });
  const maxAdversePct = trades.reduce((a, t) => Math.max(a, t.maxAdversePct), 0);
  return {
    candidateId: id,
    track: 'INTRADAY', nativeFrame: 'daily (weekly→daily→daily trigger)', costPctAssumed: costPct,
    n, netExpectancyR, netPF, winPct, sumNetR, maxAdversePct,
    sessions, long: { trades: n, winPct, netExpectancyR }, short: null,
    byDayOfWeek: dowOut,
    top1Share: share(0.01), top2Share: share(0.02), top5Share: share(0.05), top10Share: share(0.10),
    costCurve,
    independentObservations: n,
  };
}

// ---------------------------------------------------------------------------

function main() {
  const registry = [
    // SCALPING
    scalpMeaningfulExtension(),
    scalpDedup60(),
    scalpTrigger(),
    scalpArchetype('S1_CONTINUATION_PULLBACK'),
    scalpArchetype('S3_COMPRESSION_EXPANSION'),
    scalpArchetype('S4_FAILED_MOVE'),
    scalpArchetype('S5_EXTENDED_NO_CHASE'),
    // INTRADAY
    intradayStage('ENTRY', 'IN-I1-ENTRY'),
    intradayStage('PULLBACK', 'IN-I1-PULLBACK'),
    intradayArchetype('I2_EXTENSION_REVERSAL', 'IN-I2-EXTENSION-REVERSAL'),
    intradayArchetype('I1_TREND_PULLBACK_CONTINUATION'),
    mtfProfile(() => true, 'IN-MTF-DAILY-ALL', 0.05),
    mtfProfile((t) => t.target_kind === 'htf_swing_high', 'IN-MTF-DAILY-HTF-SWING-FILTER(tuned-selection)', 0.05),
  ];

  const assessed = registry.map((c) => {
    const a = Gate.evaluate(c);
    return a;
  });

  // Rank by robust after-cost evidence, NOT raw PF: verdict first, then the gate's
  // own liability numbers. PASSES > CONDITIONAL > REJECT, then net expectancy, then
  // positive-session coverage, then tail (lower is better).
  const order = { PASSES: 0, CONDITIONAL: 1, REJECT: 2 };
  assessed.sort((a, b) => (order[a.verdict] - order[b.verdict])
    || ((b.netExpectancyR || -9) - (a.netExpectancyR || -9))
    || ((b.positiveSessionsAfterCost || 0) - (a.positiveSessionsAfterCost || 0)));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('evidence : ' + EVIDENCE);
  console.log('gate     : research/candidateGate.js (PASSES / CONDITIONAL / REJECT)');
  console.log('');
  console.log('  verdict      track     candidate                                    n      indep  netExpR  netPF   win%   posSess  top10  infl');
  for (const a of assessed) {
    console.log('  ' + a.verdict.padEnd(12) + a.track.padEnd(10) + a.candidateId.padEnd(45) +
      String(a.n).padStart(6) + ' ' + String(a.independentObservations == null ? 'n/a' : a.independentObservations).padStart(6) +
      '  ' + fmt(a.netExpectancyR, 3).padStart(7) + '  ' + fmt(a.netPF, 2).padStart(5) + '  ' + pct(a.winPct).padStart(6) +
      '  ' + pct(a.positiveSessionsAfterCost).padStart(6) + '  ' + fmt(a.top10Share, 2).padStart(5) + '  ' + fmt(a.inflationRatio, 2).padStart(5));
  }
  console.log('');
  for (const a of assessed) console.log(Gate.summary(a));

  const outAbs = path.resolve(arg('out', path.join(TERMINAL, 'gate-ranking.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify({
    generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true,
    gate: Gate.GATE, ranked: assessed.map((a) => a.candidateId),
    results: Object.fromEntries(assessed.map((a) => [a.candidateId, a])),
  }, null, 2));
  console.log('written: ' + path.relative(ROOT, outAbs));
  return assessed;
}

function fmt(x, d) { return x == null ? 'n/a' : (isFinite(x) ? Number(x).toFixed(d) : 'inf'); }
function pct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }

if (require.main === module) { try { main(); } catch (e) { console.error(e); process.exit(1); } }

module.exports = { main, scalpMeaningfulExtension, scalpDedup60, scalpTrigger, mtfProfile };
