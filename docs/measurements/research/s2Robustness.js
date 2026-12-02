'use strict';

/**
 * research/s2Robustness.js — READ-ONLY robustness analysis of the ALREADY
 * PRE-REGISTERED 0.5% S2 exhaustion/fade candidate.
 *
 * NOT a strategy, NOT an optimizer, and it changes NOTHING about the entry rule.
 * It re-uses the frozen harness (research/s2Validation.js) so there is exactly ONE
 * implementation of the event set — this tool cannot drift from it. It answers one
 * question and only that question:
 *
 *   "Is the positive result spread across many ordinary events, or is it produced
 *    by a small number of extreme moves?"
 *
 *   node research/s2Robustness.js [--out=...]
 */

const fs = require('fs');
const path = require('path');

const { collect, DISCOVERY_DAYS, PREREG, OUTCOME, COST_LEVELS, SLIPPAGE, COST, RISK, LABEL } = require('./s2Validation');

const LABEL_ROBUST = 'S2 0.5% CANDIDATE — ROBUSTNESS ANALYSIS (READ-ONLY, NO RULE CHANGE)';
const ROOT = path.resolve(__dirname, '..');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function stats(rows, cost) {
  const c = cost == null ? COST : cost;
  const n = rows.length;
  if (!n) return { n: 0, winRate: null, grossPF: null, netPF: null, expectancyR: null, netExpectancyR: null, sumNetR: 0 };
  let gp = 0, gl = 0, np = 0, nl = 0, sumR = 0, sumNet = 0;
  for (const r of rows) {
    const f = r.forwardPct, net = f - c;
    if (f > 0) gp += f; else gl -= f;
    if (net > 0) np += net; else nl -= net;
    sumR += f / RISK; sumNet += net / RISK;
  }
  return {
    n, winRate: rows.filter((r) => r.win).length / n,
    grossPF: gl ? gp / gl : (gp ? Infinity : null),
    netPF: nl ? np / nl : (np ? Infinity : null),
    expectancyR: sumR / n, netExpectancyR: sumNet / n, sumNetR: sumNet,
  };
}
const byNetDesc = (rows) => rows.slice().sort((a, b) => b.netR - a.netR);
const dropTop = (rows, frac) => byNetDesc(rows).slice(Math.max(1, Math.floor(rows.length * frac)));
const shareOf = (rows, frac) => { const tot = rows.reduce((s, r) => s + r.netR, 0); return tot ? byNetDesc(rows).slice(0, Math.max(1, Math.floor(rows.length * frac))).reduce((s, r) => s + r.netR, 0) / tot : null; };
const istHour = (ts) => new Date(ts + 330 * 60000).getUTCHours();
function clusterSizes(rows, ms) { const m = new Map(); for (const r of rows) { const b = Math.floor(r.ts / ms); m.set(b, (m.get(b) || 0) + 1); } return m; }
function pctl(arr, p) { if (!arr.length) return null; const a = arr.slice().sort((x, y) => x - y); return a[Math.min(a.length - 1, Math.floor(p * a.length))]; }

async function main() {
  const all = await collect(DISCOVERY_DAYS);
  const rows = all.rows;

  const total = stats(rows);
  const treatments = {
    raw: total,
    without_top_1pct: stats(dropTop(rows, 0.01)),
    without_top_2pct: stats(dropTop(rows, 0.02)),
    without_top_5pct: stats(dropTop(rows, 0.05)),
    without_top_10pct: stats(dropTop(rows, 0.10)),
  };

  // ---- overlap / effective independent events ----
  const inBucket = (ms) => { const m = new Map(); for (const r of rows) { const b = Math.floor(r.ts / ms); if (!m.has(b)) m.set(b, []); m.get(b).push(r); } return m; };
  const pick60 = (ms) => { const m = inBucket(ms); return [...m.values()].map((l) => l.slice().sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0))[0]); };
  const clusters60 = inBucket(60000), clusters300 = inBucket(300000);
  const sizes60 = [...clusters60.values()].map((l) => l.length);
  const overlap = {
    entries: rows.length,
    buckets5s: inBucket(5000).size, buckets60s: clusters60.size, buckets300s: clusters300.size,
    symbolSessions: new Set(rows.map((r) => r.symbol + '|' + r.day)).size,
    symbols: new Set(rows.map((r) => r.symbol)).size,
    sessions: new Set(rows.map((r) => r.day)).size,
    meanCluster60s: sizes60.reduce((a, b) => a + b, 0) / sizes60.length,
    medianCluster60s: pctl(sizes60, 0.5), p90Cluster60s: pctl(sizes60, 0.9), maxCluster60s: Math.max(...sizes60),
    overlapRate60s_gt5: sizes60.filter((s) => s > 5).reduce((a, b) => a + b, 0) / rows.length,
    inflation60s: rows.length / clusters60.size,
    inflation300s: rows.length / clusters300.size,
    effectiveIndependentEvents: { onePer60s: pick60(60000).length, onePer300s: pick60(300000).length, onePerSymbolSession: overlap_symbolSessions(rows) },
  };
  function overlap_symbolSessions(rows) { return new Set(rows.map((r) => r.symbol + '|' + r.day)).size; }

  const dedup = {
    one_per_60s: stats(pick60(60000)),
    one_per_300s: stats(pick60(300000)),
    one_per_symbol_session: stats(Object.values(rows.reduce((m, r) => { const k = r.symbol + '|' + r.day; if (!m[k]) m[k] = r; return m; }, {}))),
  };
  // cluster-mean view (mean of per-cluster means), a second effective-sample estimator
  const clusterMean = (ms) => { const m = inBucket(ms); const means = [...m.values()].map((l) => l.reduce((s, r) => s + r.netR, 0) / l.length); return { buckets: m.size, meanOfMeans: means.reduce((s, x) => s + x, 0) / means.length }; };

  // ---- concentration of the largest winners ----
  const sorted = byNetDesc(rows);
  const concentration = {
    totalNetR: total.sumNetR,
    share_top1: shareOf(rows, 0.01),
    share_top2: shareOf(rows, 0.02),
    share_top5: shareOf(rows, 0.05),
    share_top10: shareOf(rows, 0.10),
    largestSingleTradeNetR: sorted.length ? sorted[0].netR : null,
    largestSingleTradeShareOfTotal: total.sumNetR ? sorted[0].netR / total.sumNetR : null,
    top100NetR: sorted.slice(0, 100).reduce((s, r) => s + r.netR, 0),
    top100ShareOfTotal: total.sumNetR ? sorted.slice(0, 100).reduce((s, r) => s + r.netR, 0) / total.sumNetR : null,
  };

  // ---- per session ----
  const perSession = {};
  for (const d of DISCOVERY_DAYS) {
    const dr = rows.filter((r) => r.day === d);
    const dedup60 = pick60(60000).filter((r) => r.day === d);
    perSession[d] = { raw: stats(dr), one_per_60s: stats(dedup60), one_per_symbol_session: stats(Object.values(dr.reduce((m, r) => { const k = r.symbol; if (!m[k]) m[k] = r; return m; }, {}))) };
  }
  const sessionsPositiveRaw = DISCOVERY_DAYS.filter((d) => perSession[d].raw.netExpectancyR > 0).length;
  const sessionsPositive60 = DISCOVERY_DAYS.filter((d) => perSession[d].one_per_60s.netExpectancyR > 0).length;

  // ---- long vs short ----
  const dir = { long: stats(rows.filter((r) => r.direction === 'BUY')), short: stats(rows.filter((r) => r.direction === 'SELL')) };

  // ---- time of day (IST) ----
  const hours = new Map();
  for (const r of rows) { const h = istHour(r.ts); if (!hours.has(h)) hours.set(h, []); hours.get(h).push(r); }
  const byHourOut = {};
  for (const h of [...hours.keys()].sort((a, b) => a - b)) byHourOut[h] = stats(hours.get(h));
  const bestHour = Object.entries(byHourOut).sort((a, b) => b[1].netExpectancyR - a[1].netExpectancyR)[0];
  const withoutBestHour = stats(rows.filter((r) => istHour(r.ts) !== Number(bestHour[0])));
  const bestDay = DISCOVERY_DAYS.slice().sort((a, b) => perSession[b].raw.netExpectancyR - perSession[a].raw.netExpectancyR)[0];
  const withoutBestDay = stats(rows.filter((r) => r.day !== bestDay));

  // ---- cost / slippage ----
  const costSensitivity = COST_LEVELS.map((c) => ({ costPct: c, netExpectancyR: stats(rows, c).netExpectancyR }));
  const slippageSensitivity = SLIPPAGE.map((s) => ({ slippagePct: s, totalCostPct: COST + s, netExpectancyR: stats(rows, COST + s).netExpectancyR }));

  // ---- verdict flags ----
  const verdict = {
    positiveAfterCost: total.netExpectancyR > 0,
    positiveAcrossAllSessionsRaw: sessionsPositiveRaw === DISCOVERY_DAYS.length,
    positiveAcrossMostSessionsRaw: sessionsPositiveRaw >= DISCOVERY_DAYS.length - 1,
    positiveAcrossMostSessionsDedup: sessionsPositive60 >= Math.ceil(DISCOVERY_DAYS.length / 2),
    dominatedByHandfulOfWinners: treatments.without_top_5pct.netExpectancyR <= 0,
    dependsOnOneSession: withoutBestDay.netExpectancyR <= 0,
    dependsOnOneHour: withoutBestHour.netExpectancyR <= 0,
    survivesAtDoubleCost: stats(rows, 0.10).netExpectancyR > 0,
    positiveAtEveryIndependenceLevel: dedup.one_per_60s.netExpectancyR > 0 && dedup.one_per_300s.netExpectancyR > 0 && dedup.one_per_symbol_session.netExpectancyR > 0,
    effectiveIndependentEvents: overlap.buckets60s,
  };

  const report = {
    generatedAt: new Date().toISOString(), label: LABEL_ROBUST, readOnly: true, ruleChanged: false,
    frozenConclusion: 'FROZEN RESEARCH HYPOTHESIS — NOT VALIDATED — NOT DEPLOYED',
    reusedFrozenImplementation: LABEL,
    preRegistration: PREREG, outcome: OUTCOME,
    status: 'SESSION_HELD_OUT (in-sample) — NOT out-of-sample validation: no unseen session tape exists',
    evidence: 'four discovery tapes only · in-sample · 4 sessions',
    funnel: { ticks: all.ticks, episodes: all.episodes, fired: all.fired, cooldownBlocked: all.blocked },
    treatments, dedup, clusterMean60s: clusterMean(60000), clusterMean300s: clusterMean(300000),
    overlap, concentration, perSession, sessionsPositive: { raw: sessionsPositiveRaw, one_per_60s: sessionsPositive60, of: DISCOVERY_DAYS.length },
    direction: dir, byHour: byHourOut, withoutBestHour: { hour: Number(bestHour[0]), stat: withoutBestHour },
    withoutBestDay: { day: bestDay, stat: withoutBestDay },
    costSensitivity, slippageSensitivity, verdict,
  };
  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 's2-robustness.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));

  const f = (x, d) => (x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d));
  const pc = (x) => (x == null ? 'n/a' : (x * 100).toFixed(1) + '%');
  console.log('');
  console.log('=== ' + LABEL_ROBUST + ' ===');
  console.log('rule changed: NO · entry rule: pre-registered 0.5% · runs: ' + DISCOVERY_DAYS.join(', '));
  console.log('');
  console.log('  OVERLAP / EFFECTIVE INDEPENDENT EVENTS');
  console.log('    raw entries ' + overlap.entries + ' · 60s buckets ' + overlap.buckets60s + ' · 300s buckets ' + overlap.buckets300s + ' · symbol-sessions ' + overlap.symbolSessions);
  console.log('    mean/median/p90/max 60s cluster ' + f(overlap.meanCluster60s, 2) + '/' + overlap.medianCluster60s + '/' + overlap.p90Cluster60s + '/' + overlap.maxCluster60s + ' · overlap rate (>5) ' + pc(overlap.overlapRate60s_gt5));
  console.log('    inflation ' + f(overlap.inflation60s, 2) + 'x (60s) · ' + f(overlap.inflation300s, 2) + 'x (300s)');
  console.log('');
  console.log('  TAIL REMOVAL (netExpR / n)');
  for (const k of ['raw', 'without_top_1pct', 'without_top_2pct', 'without_top_5pct', 'without_top_10pct']) {
    const s = treatments[k];
    console.log('    ' + k.padEnd(18) + f(s.netExpectancyR).padStart(8) + '  n=' + s.n + '  netPF=' + f(s.netPF, 2));
  }
  console.log('    share of netR — top1 ' + pc(concentration.share_top1) + ' · top2 ' + pc(concentration.share_top2) + ' · top5 ' + pc(concentration.share_top5) + ' · top10 ' + pc(concentration.share_top10));
  console.log('');
  console.log('  DEDUPLICATION (netExpR / n)');
  for (const k of ['one_per_60s', 'one_per_300s', 'one_per_symbol_session']) console.log('    ' + k.padEnd(22) + f(dedup[k].netExpectancyR).padStart(8) + '  n=' + dedup[k].n);
  console.log('');
  console.log('  PER SESSION (raw netExpR / n · one-per-60s netExpR / n)');
  for (const d of DISCOVERY_DAYS) console.log('    ' + d + '  ' + f(perSession[d].raw.netExpectancyR).padStart(8) + ' / n=' + String(perSession[d].raw.n).padEnd(6) + '  ' + f(perSession[d].one_per_60s.netExpectancyR).padStart(8) + ' / n=' + perSession[d].one_per_60s.n);
  console.log('    positive sessions: raw ' + sessionsPositiveRaw + '/' + DISCOVERY_DAYS.length + ' · one-per-60s ' + sessionsPositive60 + '/' + DISCOVERY_DAYS.length);
  console.log('');
  console.log('  LONG ' + f(dir.long.netExpectancyR) + ' (n=' + dir.long.n + ') | SHORT ' + f(dir.short.netExpectancyR) + ' (n=' + dir.short.n + ')');
  console.log('  TIME-OF-DAY (IST hour netExpR/n): ' + Object.keys(byHourOut).map((h) => h + 'h ' + f(byHourOut[h].netExpectancyR) + '/' + byHourOut[h].n).join(' · '));
  console.log('  without best hour ' + bestHour[0] + 'h: ' + f(withoutBestHour.netExpectancyR) + ' | without best day ' + bestDay + ': ' + f(withoutBestDay.netExpectancyR));
  console.log('');
  console.log('  COST: ' + costSensitivity.map((c) => c.costPct + '%=' + f(c.netExpectancyR)).join(' '));
  console.log('  COST+SLIPPAGE: ' + slippageSensitivity.map((s) => s.totalCostPct + '%=' + f(s.netExpectancyR)).join(' '));
  console.log('');
  console.log('  VERDICT FLAGS:');
  for (const k of Object.keys(verdict)) console.log('    ' + k.padEnd(38) + (typeof verdict[k] === 'boolean' ? (verdict[k] ? 'YES' : 'NO') : verdict[k]));
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return report;
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
module.exports = { main, LABEL_ROBUST };
