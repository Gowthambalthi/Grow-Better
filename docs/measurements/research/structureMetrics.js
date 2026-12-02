'use strict';

/**
 * research/structureMetrics.js — READ-ONLY measurement helpers for the setup study.
 *
 * Deliberately NOT a strategy and NOT a scorer. It only turns the rows produced by
 * the EXISTING outcome tracker into the comparison metrics the study needs:
 * trades, win rate, gross/net PF, expectancy, MFE/MAE, drawdown, hold, long/short,
 * setup frequency, late/chase share and cost sensitivity.
 *
 * There is no weighting, no voting and no composite score anywhere in here.
 */

const { DEFAULTS } = require('../strategies/roc/outcomeTracker');

function grossPF(rows, key) {
  let gain = 0, loss = 0;
  for (const r of rows) { const v = r[key]; if (v > 0) gain += v; else loss -= v; }
  if (loss > 0) return gain / loss;
  return gain > 0 ? Infinity : null;
}

/** max drawdown of cumulative net R in chronological order. */
function maxDrawdownR(rows) {
  const sorted = rows.slice().sort((a, b) => a.ts - b.ts);
  let cum = 0, peak = 0, dd = 0;
  for (const r of sorted) {
    cum += r.netR;
    if (cum > peak) peak = cum;
    const d = peak - cum;
    if (d > dd) dd = d;
  }
  return dd;
}

function mean(rows, key) {
  let s = 0, n = 0;
  for (const r of rows) { const v = r[key]; if (v != null && isFinite(v)) { s += v; n += 1; } }
  return n ? s / n : null;
}

function maxOf(rows, key) {
  let m = null;
  for (const r of rows) { const v = r[key]; if (v != null && isFinite(v)) m = m == null ? v : Math.min(m, v); }
  return m;
}

/** the required per-setup metric block. */
function setupStats(rows, cfg) {
  const c = Object.assign({}, DEFAULTS, cfg || {});
  const n = rows.length;
  const wins = rows.filter((r) => r.win).length;
  const longs = rows.filter((r) => r.direction === 'BUY');
  const shorts = rows.filter((r) => r.direction === 'SELL');
  const late = rows.filter((r) => r.late === true).length;
  const risk = c.riskPct;
  const meanForward = mean(rows, 'forwardPct');
  const dd = n ? maxDrawdownR(rows) : null;
  const costs = [0, 0.02, 0.05, 0.10, 0.20];
  return {
    trades: n,
    wins,
    losses: n - wins,
    winRate: n ? wins / n : null,
    grossPF: grossPF(rows, 'forwardPct'),
    netPF: grossPF(rows, 'netPct'),
    avgForwardPct: meanForward,
    avgNetPct: mean(rows, 'netPct'),
    expectancyR: mean(rows, 'r'),
    netExpectancyR: mean(rows, 'netR'),
    avgMFE: mean(rows, 'mfePct'),
    avgMAE: mean(rows, 'maePct'),
    maxAdversePct: maxOf(rows, 'maePct'),
    maxDrawdownR: dd,
    // cumulative-R drawdown scales with trade count; the per-trade figure is the comparable one
    maxDrawdownRPerTrade: dd == null || !n ? null : dd / n,
    avgTimeToMFEMs: mean(rows, 'timeToMFEMs'),
    avgTimeToTargetMs: mean(rows, 'timeToTargetMs'),
    holdMs: c.primaryHorizonMs,
    long: {
      trades: longs.length,
      winRate: longs.length ? longs.filter((r) => r.win).length / longs.length : null,
      netExpectancyR: mean(longs, 'netR'),
    },
    short: {
      trades: shorts.length,
      winRate: shorts.length ? shorts.filter((r) => r.win).length / shorts.length : null,
      netExpectancyR: mean(shorts, 'netR'),
    },
    lateEntries: late,
    lateShare: n ? late / n : null,
    costSensitivity: meanForward == null ? [] : costs.map((cost) => ({
      costPct: cost,
      netExpectancyR: (meanForward - cost) / risk,
    })),
  };
}

/** breakout the rows by IST time-of-day (hour buckets), read-only. */
function byHour(rows) {
  const buckets = {};
  for (const r of rows) {
    const h = new Date(Number(r.ts) + 330 * 60000).getUTCHours();
    if (!buckets[h]) buckets[h] = [];
    buckets[h].push(r);
  }
  const out = {};
  for (const h of Object.keys(buckets).sort((a, b) => a - b)) {
    const rs = buckets[h];
    out[h] = {
      trades: rs.length,
      winRate: rs.filter((r) => r.win).length / rs.length,
      netExpectancyR: mean(rs, 'netR'),
    };
  }
  return out;
}

module.exports = { setupStats, grossPF, maxDrawdownR, byHour, mean };
