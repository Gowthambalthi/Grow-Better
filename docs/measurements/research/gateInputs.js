'use strict';

/**
 * research/gateInputs.js — READ-ONLY bridge from raw outcome rows to the ONE gate.
 *
 * The existing structure studies only persisted aggregates and never computed tail
 * shares or per-session stats, so a candidate could not be gated from their JSON.
 * This helper takes the finalized rows of a tracker and produces exactly the input
 * shape research/candidateGate.js expects — including the things the gate needs to
 * judge robustness: tail concentration, per-session after-cost coverage, by-hour and
 * by-day-of-week splits, long/short stability, a cost curve and the effective
 * independent-observation count.
 *
 * It is pure bookkeeping. It computes no signal, no score and no threshold.
 *
 * Rows are the outcome records from scalping/outcomeTracker.js: each has ts, symbol,
 * direction, netR, win, forwardPct, maePct. A "session" is an IST calendar day.
 */

const IST = 330 * 60000;
const DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

function dayOf(ts) { return new Date(Number(ts) + IST).toISOString().slice(0, 10); }
function hourOf(ts) { return String(new Date(Number(ts) + IST).getUTCHours()); }
function dowOf(ts) { return DOW[new Date(Number(ts) + IST).getUTCDay()]; }

function pfOf(list) { let g = 0, l = 0; for (const r of list) { if (r.netR > 0) g += r.netR; else l -= r.netR; } return l > 0 ? g / l : (g > 0 ? Infinity : null); }
function meanOf(list, key) { let s = 0, n = 0; for (const r of list) { const v = r[key]; if (v != null && isFinite(v)) { s += v; n++; } } return n ? s / n : null; }
function winOf(list) { return list.length ? list.filter((r) => r.win).length / list.length : null; }

function topShares(rows) {
  const sorted = rows.map((r) => r.netR).sort((a, b) => b - a);
  const total = sorted.reduce((a, v) => a + v, 0);
  const sh = (f) => { if (!(total > 0)) return null; const k = Math.max(1, Math.round(rows.length * f)); return sorted.slice(0, k).reduce((a, v) => a + v, 0) / total; };
  return { top1Share: sh(0.01), top2Share: sh(0.02), top5Share: sh(0.05), top10Share: sh(0.10) };
}

/**
 * buildGateInput({ candidateId, track, nativeFrame, costPctAssumed, riskPct, rows,
 *                  bucketSec, poolBars, hypothesis, note })
 * bucketSec — the bucket size at which entries are de-duplicated into independent
 *             observations (60 for tick scalping, 900 = 15m for the 1m corpus).
 * poolBars — optional native-frame pool for the selectivity ratio (frames/1000).
 */
function buildGateInput(o) {
  const rows = o.rows || [];
  const riskPct = o.riskPct;
  const bucketSec = o.bucketSec || 60;

  const sessions = [];
  {
    const m = new Map();
    for (const r of rows) { const d = dayOf(r.ts); if (!m.has(d)) m.set(d, []); m.get(d).push(r); }
    for (const [label, list] of m) sessions.push({ label, trades: list.length, netExpectancyR: meanOf(list, 'netR'), netPF: pfOf(list), winPct: winOf(list) });
  }
  const group = (fn) => {
    const m = new Map();
    for (const r of rows) { const k = fn(r); if (!m.has(k)) m.set(k, []); m.get(k).push(r); }
    const out = {};
    for (const [k, list] of m) out[k] = { trades: list.length, netExpectancyR: meanOf(list, 'netR'), netPF: pfOf(list), winPct: winOf(list) };
    return out;
  };
  const side = (list) => list.length ? { trades: list.length, winPct: winOf(list), netExpectancyR: meanOf(list, 'netR'), netPF: pfOf(list) } : null;

  const meanForward = meanOf(rows, 'forwardPct');
  const costCurve = [0, 0.02, 0.05, 0.10, 0.20].map((c) => ({ costPct: c, netExpectancyR: meanForward == null ? null : (meanForward - c) / riskPct }));
  const maxAdversePct = rows.reduce((a, r) => (r.maePct != null ? Math.max(a, Math.abs(r.maePct)) : a), 0);

  const buckets = new Set();
  const B = bucketSec * 1000;
  for (const r of rows) buckets.add(r.symbol + '|' + Math.floor(Number(r.ts) / B));

  return Object.assign({
    candidateId: o.candidateId, track: o.track, nativeFrame: o.nativeFrame,
    costPctAssumed: o.costPctAssumed, riskPct,
    hypothesis: o.hypothesis, note: o.note,
    n: rows.length,
    netExpectancyR: meanOf(rows, 'netR'),
    netPF: pfOf(rows),
    winPct: winOf(rows),
    sumNetR: rows.reduce((a, r) => a + r.netR, 0),
    maxAdversePct,
    sessions,
    long: side(rows.filter((r) => r.direction === 'BUY')),
    short: side(rows.filter((r) => r.direction === 'SELL')),
    byHour: group((r) => hourOf(r.ts)),
    byDayOfWeek: group((r) => dowOf(r.ts)),
    costCurve,
    independentObservations: buckets.size,
    signalCount: rows.length,
    poolBars: o.poolBars,
  }, topShares(rows));
}

module.exports = { buildGateInput, dayOf, hourOf, dowOf, topShares };
