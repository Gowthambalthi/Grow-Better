#!/usr/bin/env node
/**
 * scripts/gb01_checkpoint.js — THE PRE-REGISTERED DECISION, COMPUTED FROM THE LOG ITSELF.
 *
 * docs/GB01-FORWARD-TEST-PROTOCOL-2026-10-23.md seals a decision rule: at 100 executed trades and
 * again at 200, take the one-sided 95% bootstrap lower bound of mean Net R and read it against
 * fixed bars (+0.20 R to continue at Checkpoint 1, +0.10 R to accept at Checkpoint 2), then repeat
 * the test at 0.15% round-trip friction. Until now that rule existed only as prose: a reader had
 * to export the jsonl, filter it by hand, and trust their own arithmetic. This script is that
 * arithmetic, in one place, so the verdict is reproducible and cannot be nudged by the person
 * reporting it.
 *
 * WHAT IT REFUSES TO DO:
 *  - It does not count rejected candidates as trades. Only `gate_failed === 'PASS'` rows with a
 *    resolved `r_multiple` are trades; everything else is telemetry and is reported as such.
 *  - It does not mix config hashes. A row written under a different configuration is a different
 *    strategy wearing the same name, so rows are grouped by hash and the current hash is used
 *    unless `--hash=` says otherwise. The count of excluded rows is printed, never silently
 *    dropped.
 *  - It does not round a "not yet decided" into an answer. Below 100 trades the verdict is
 *    INCONCLUSIVE-BY-SAMPLE-SIZE, which is the protocol's own position.
 *
 * COST IS RE-CHARGED, NOT RE-READ. Every row carries `r_multiple` (gross) and `cost_r` (the 0.05%
 * round trip in R). Re-costing at another level needs the trade's own stop geometry, so the script
 * uses `stop_width_pct` when present and falls back to `cost_r` scaled by the ratio of the two cost
 * levels — both give the same number for a 0.05% row, and the fallback is used only when geometry
 * is missing.
 *
 * USAGE
 *   node scripts/gb01_checkpoint.js
 *   node scripts/gb01_checkpoint.js --hash=93293b525dc0315e
 *   node scripts/gb01_checkpoint.js --file=data/orderflow/forward_audit_2026.jsonl --json
 *   node scripts/gb01_checkpoint.js --resamples=20000 --seed=7
 *
 * EXIT CODE: 0 when the report was produced (whatever the verdict), 2 when the log is missing.
 * A verdict is a finding, not a failure, so it never changes the exit code.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');

/** The protocol's numbers, named once. Changing a bar is a protocol amendment, not a config edit. */
const PROTOCOL = {
  checkpoint1Trades: 100,
  checkpoint1ContinueAbove: 0.20,
  checkpoint2Trades: 200,
  checkpoint2AcceptAbove: 0.10,
  retireBelow: 0.10,
  sessionCap: 250,
  stressCostPct: 0.15,
  baseCostPct: 0.05,
  alpha: 0.05,
  resamples: 10000,
};

/** Deterministic LCG — a bootstrap that moves between runs cannot be pre-registered. */
function makeRng(seed) {
  let s = (Number(seed) || 20261023) >>> 0;
  return function next() {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

/** Round-trip cost of this row, in R, at `costPct` of price. */
function costInR(row, costPct) {
  const stopPct = Math.abs(Number(row.stop_width_pct));
  if (Number.isFinite(stopPct) && stopPct > 0) return Number(costPct) / stopPct;
  // No geometry: scale the recorded cost by the ratio of the levels. Exact for rows written at
  // the base cost, which is every row the logger writes today.
  const recorded = Number(row.cost_r);
  if (Number.isFinite(recorded) && recorded > 0) return recorded * (Number(costPct) / PROTOCOL.baseCostPct);
  return 0;
}

/** Net R of one row at a friction level. */
function netR(row, costPct) {
  return Number(row.r_multiple) - costInR(row, costPct);
}

/**
 * One-sided 95% lower bound of the mean, by trade-level bootstrap.
 * Returns { mean, lower, upper, n, resamples } — `lower` is the 5th percentile of resampled means,
 * which is the quantity the protocol compares against its bars.
 */
function bootstrapLowerBounds(values, opts) {
  const o = Object.assign({ resamples: PROTOCOL.resamples, seed: 20261023, alpha: PROTOCOL.alpha }, opts || {});
  const xs = values.map(Number).filter(Number.isFinite);
  const n = xs.length;
  if (!n) return { mean: null, lower: null, upper: null, n: 0, resamples: 0 };
  const mean = xs.reduce((a, b) => a + b, 0) / n;
  if (n < 2) return { mean, lower: null, upper: null, n, resamples: 0 };
  const rng = makeRng(o.seed);
  const means = new Array(o.resamples);
  for (let i = 0; i < o.resamples; i++) {
    let s = 0;
    for (let j = 0; j < n; j++) s += xs[Math.floor(rng() * n)];
    means[i] = s / n;
  }
  means.sort((a, b) => a - b);
  const at = (q) => means[Math.min(means.length - 1, Math.max(0, Math.round(q * (means.length - 1))))];
  return { mean, lower: at(o.alpha), upper: at(1 - o.alpha), n, resamples: o.resamples };
}

function loadRows(file) {
  const text = fs.readFileSync(file, 'utf8');
  const rows = [];
  let bad = 0;
  for (const line of text.split('\n')) {
    const t = line.trim();
    if (!t) continue;
    try { rows.push(JSON.parse(t)); } catch (_) { bad += 1; }
  }
  return { rows, badLines: bad };
}

/** Trades = PASS candidates with a resolved R. Everything else is telemetry. */
function tradesFrom(rows, hash) {
  const out = [];
  let otherHash = 0;
  let rejected = 0;
  let unresolved = 0;
  for (const r of rows) {
    if (!r || r.type !== 'CANDIDATE') continue;
    if (hash && r.config_hash !== hash) { otherHash += 1; continue; }
    if (r.gate_failed && r.gate_failed !== 'PASS') { rejected += 1; continue; }
    if (r.r_multiple == null || !Number.isFinite(Number(r.r_multiple))) { unresolved += 1; continue; }
    out.push(r);
  }
  return { trades: out, otherHash, rejected, unresolved };
}

/** The protocol's verdict for a sample size and a lower bound. */
function verdictAt(n, lower, cfg) {
  const c = cfg || PROTOCOL;
  if (n < c.checkpoint1Trades) {
    return { code: 'INCONCLUSIVE_BY_SAMPLE_SIZE', text: 'fewer than ' + c.checkpoint1Trades + ' trades — the protocol has no decision to make yet' };
  }
  if (n < c.checkpoint2Trades) {
    if (lower == null) return { code: 'INCONCLUSIVE', text: 'lower bound not computable' };
    if (lower > c.checkpoint1ContinueAbove) return { code: 'PROMISING', text: 'lower bound > +' + c.checkpoint1ContinueAbove.toFixed(2) + ' R — continue to Checkpoint 2' };
    if (lower < c.retireBelow) return { code: 'INCONCLUSIVE', text: 'lower bound < +' + c.retireBelow.toFixed(2) + ' R but the retire bar at this checkpoint is an UPPER bound; continue to Checkpoint 2' };
    return { code: 'INCONCLUSIVE', text: 'between the bars — continue to Checkpoint 2' };
  }
  if (lower == null) return { code: 'INCONCLUSIVE', text: 'lower bound not computable' };
  if (lower > c.checkpoint2AcceptAbove) return { code: 'ACCEPT_AS_WORKING_EDGE', text: 'lower bound > +' + c.checkpoint2AcceptAbove.toFixed(2) + ' R — accept, subject to the mandatory cost check' };
  if (lower < c.retireBelow) return { code: 'RETIRE', text: 'lower bound < +' + c.retireBelow.toFixed(2) + ' R — retire' };
  return { code: 'RETIRE_AS_UNPROVEN', text: 'lower bound between the bars — retire as unproven' };
}

function arg(name, dflt) {
  const hit = process.argv.slice(2).find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=').slice(1).join('=') : dflt;
}

function main() {
  const file = path.resolve(ROOT, arg('file', path.join('data', 'orderflow', 'forward_audit_2026.jsonl')));
  if (!fs.existsSync(file)) {
    console.error('no audit log at ' + file + ' — nothing has been logged yet, which is not the same as no trades');
    process.exitCode = 2;
    return;
  }
  const { CONFIG_HASH } = require('../strategy-core/forwardAuditLogger');
  const hash = arg('hash', CONFIG_HASH);
  const resamples = Math.max(1000, Number(arg('resamples', PROTOCOL.resamples)) || PROTOCOL.resamples);
  const seed = Number(arg('seed', 20261023)) || 20261023;
  const asJson = process.argv.includes('--json');

  const { rows, badLines } = loadRows(file);
  const { trades, otherHash, rejected, unresolved } = tradesFrom(rows, hash);
  const heartbeats = rows.filter((r) => r.type === 'HEARTBEAT');
  const sessions = [...new Set(rows.map((r) => r.session_date).filter(Boolean))].sort();

  const net05 = trades.map((t) => netR(t, PROTOCOL.baseCostPct));
  const net15 = trades.map((t) => netR(t, PROTOCOL.stressCostPct));
  const b05 = bootstrapLowerBounds(net05, { resamples, seed });
  const b15 = bootstrapLowerBounds(net15, { resamples, seed });
  const verdict = verdictAt(trades.length, b05.lower);
  const stressVerdict = verdictAt(trades.length, b15.lower);

  const gateCounts = {};
  for (const r of rows) {
    if (r.type !== 'CANDIDATE' || (hash && r.config_hash !== hash)) continue;
    const g = r.gate_failed || 'PASS';
    gateCounts[g] = (gateCounts[g] || 0) + 1;
  }

  const report = {
    file, configHash: hash, rows: rows.length, badLines,
    sessionsObserved: sessions.length, firstSession: sessions[0] || null, lastSession: sessions[sessions.length - 1] || null,
    heartbeats: heartbeats.length,
    excluded: { otherConfigHash: otherHash, rejectedCandidates: rejected, unresolvedPassRows: unresolved },
    trades: trades.length,
    tradeRatePerSession: sessions.length ? +(trades.length / sessions.length).toFixed(3) : null,
    atBaseCost: { costPct: PROTOCOL.baseCostPct, ...b05 },
    atStressCost: { costPct: PROTOCOL.stressCostPct, ...b15 },
    gates: gateCounts,
    verdict: { ...verdict, checkpoint: trades.length < PROTOCOL.checkpoint2Trades ? 1 : 2 },
    mandatoryCostCheck: {
      costPct: PROTOCOL.stressCostPct,
      lowerBound: b15.lower,
      // A CHECK THAT CANNOT BE RUN IS NOT A PASS. With no resolved trades there is no lower bound
      // to compare, and printing "passes" there would read as evidence the edge survives 15 bps.
      evaluable: b15.lower != null,
      fails: b15.lower != null && b15.lower < PROTOCOL.checkpoint2AcceptAbove,
      verdict: stressVerdict.code,
    },
    sessionCap: {
      cap: PROTOCOL.sessionCap,
      sessionsUsed: sessions.length,
      tradesNeeded: PROTOCOL.checkpoint2Trades,
      exhausted: sessions.length >= PROTOCOL.sessionCap && trades.length < PROTOCOL.checkpoint2Trades,
    },
    protocol: PROTOCOL,
  };

  if (asJson) { console.log(JSON.stringify(report, null, 2)); return; }

  const pct = (v) => (v == null ? 'n/a' : (v >= 0 ? '+' : '') + v.toFixed(3) + ' R');
  const pf = (v) => (v == null ? 'n/a' : v.toFixed(3));
  console.log('\nGB01 FORWARD TEST — CHECKPOINT REPORT');
  console.log('log            : ' + report.file);
  console.log('config hash    : ' + hash + (hash === CONFIG_HASH ? '  (current)' : '  (NOT the current config)'));
  console.log('rows           : ' + report.rows + (badLines ? '  (' + badLines + ' unparseable lines skipped)' : '') +
    ' · heartbeats ' + report.heartbeats);
  console.log('sessions seen  : ' + report.sessionsObserved +
    (sessions.length ? '  (' + report.firstSession + ' → ' + report.lastSession + ')' : ''));
  console.log('excluded       : ' + otherHash + ' other-hash · ' + rejected + ' rejected candidates · ' + unresolved + ' PASS rows without R');
  console.log('\nEXECUTED TRADES: ' + report.trades +
    (report.tradeRatePerSession != null ? '  · ' + report.tradeRatePerSession + ' per session' : ''));
  console.log('at ' + (PROTOCOL.baseCostPct * 100) + ' bps   : mean ' + pct(b05.mean) + ' · 95% lower ' + pct(b05.lower) +
    ' · upper ' + pct(b05.upper) + '  (n=' + b05.n + ', ' + b05.resamples + ' resamples)');
  console.log('at ' + (PROTOCOL.stressCostPct * 100) + ' bps  : mean ' + pct(b15.mean) + ' · 95% lower ' + pct(b15.lower) +
    ' · upper ' + pct(b15.upper));
  console.log('\nVERDICT        : ' + verdict.code + ' — ' + verdict.text);
  const cc = report.mandatoryCostCheck;
  console.log('COST CHECK     : ' + (!cc.evaluable
    ? 'not evaluable yet — no resolved trades to re-price at 15 bps'
    : cc.fails
      ? 'FAILS — lower bound at 15 bps is below +0.10 R, which retires a thin edge'
      : 'passes at 15 bps (lower bound ' + pct(cc.lowerBound) + ')'));
  console.log('SESSION CAP    : ' + report.sessionCap.sessionsUsed + ' / ' + PROTOCOL.sessionCap + ' used' +
    (report.sessionCap.exhausted ? ' — EXHAUSTED with fewer than ' + PROTOCOL.checkpoint2Trades + ' trades' : ''));
  const gateRow = Object.keys(gateCounts).sort((a, b) => gateCounts[b] - gateCounts[a]).slice(0, 6);
  if (gateRow.length) console.log('gate mix       : ' + gateRow.map((g) => g + ' ' + gateCounts[g]).join(' · '));
  console.log('\n(a verdict is only as good as the trades in the log: rows under another config hash are excluded, not merged)\n');
}

module.exports = {
  PROTOCOL, costInR, netR, bootstrapLowerBounds, loadRows, tradesFrom, verdictAt, makeRng,
};

if (require.main === module) main();
