'use strict';

/**
 * THE CHECKPOINT REPORT MUST COMPUTE THE PROTOCOL, NOT NEAR IT.
 *
 * scripts/gb01_checkpoint.js turns docs/GB01-FORWARD-TEST-PROTOCOL-2026-10-23.md from prose into
 * arithmetic. That is only worth anything if the arithmetic is pinned: a bootstrap that drifts
 * between runs, a cost that is read instead of re-charged, or a filter that quietly counts a
 * rejected candidate as a trade would all produce a verdict nobody could reproduce.
 *
 * WHAT IS PINNED HERE
 *
 * 1. Only PASS candidates with a resolved R are trades; rejected candidates, other config hashes
 *    and still-open rows are excluded AND counted.
 * 2. Cost is re-charged from stop geometry, so the 15 bps stress test is a real 3x of the 5 bps
 *    charge — not the same number relabelled.
 * 3. The bootstrap is seeded: the same input gives the same bound, which is the only way a
 *    pre-registered test can be re-run by a sceptic.
 * 4. The decision bars are the protocol's own (+0.20 to continue at 100, +0.10 to accept at 200)
 *    and a sample below 100 trades is INCONCLUSIVE, never "passing".
 */

const test = require('node:test');
const assert = require('node:assert');

const cp = require('../scripts/gb01_checkpoint');

const row = (over) => Object.assign({
  type: 'CANDIDATE', config_hash: 'H', gate_failed: 'PASS',
  r_multiple: 1, stop_width_pct: 0.25, cost_r: 0.2,
}, over || {});

test('only PASS candidates with a resolved R are trades, and everything excluded is counted', () => {
  const rows = [
    row({ r_multiple: 2 }),
    row({ gate_failed: 'REJECTION_WEAK' }),
    row({ config_hash: 'OLD', r_multiple: 3 }),
    row({ r_multiple: null }),
    { type: 'HEARTBEAT', session_date: '2026-10-23' },
  ];
  const out = cp.tradesFrom(rows, 'H');
  assert.strictEqual(out.trades.length, 1, 'one executed trade');
  assert.strictEqual(out.rejected, 1);
  assert.strictEqual(out.otherHash, 1);
  assert.strictEqual(out.unresolved, 1);
});

test('cost is re-charged in R off the stop, so 15 bps costs exactly three times 5 bps', () => {
  const r = row({ r_multiple: 1, stop_width_pct: 0.25 });
  assert.ok(Math.abs(cp.costInR(r, 0.05) - 0.2) < 1e-9, '0.05% over a 0.25% stop is 0.2R');
  assert.ok(Math.abs(cp.costInR(r, 0.15) - 0.6) < 1e-9, '0.15% over the same stop is 0.6R');
  assert.ok(Math.abs(cp.netR(r, 0.15) - 0.4) < 1e-9, 'gross 1.0R less 0.6R of cost');
});

test('a row with no stop geometry falls back to its recorded cost, scaled', () => {
  const r = row({ stop_width_pct: null, cost_r: 0.2 });
  assert.ok(Math.abs(cp.costInR(r, 0.10) - 0.4) < 1e-9, 'recorded 0.2R at 5 bps becomes 0.4R at 10 bps');
  assert.strictEqual(cp.costInR(row({ stop_width_pct: null, cost_r: null }), 0.10), 0, 'no geometry and no recorded cost is 0, not NaN');
});

test('the bootstrap is seeded — the same sample gives the same bound twice', () => {
  const xs = [2.2, -1, 1.6, 3, -1, 0.4, 2.5, -1, 1.1, 0.9, -1, 2.8];
  const a = cp.bootstrapLowerBounds(xs, { resamples: 3000, seed: 11 });
  const b = cp.bootstrapLowerBounds(xs, { resamples: 3000, seed: 11 });
  assert.strictEqual(a.lower, b.lower);
  assert.strictEqual(a.upper, b.upper);
  // The lower bound must sit below the mean and above the worst trade.
  assert.ok(a.lower < a.mean && a.lower > Math.min(...xs));
});

test('an empty or single-trade sample has no bound to report', () => {
  assert.strictEqual(cp.bootstrapLowerBounds([]).lower, null);
  const one = cp.bootstrapLowerBounds([1.5]);
  assert.strictEqual(one.lower, null, 'one trade cannot produce a 95% bound');
  assert.strictEqual(one.mean, 1.5);
});

test('the decision bars are the protocol\'s, including the below-100-trades case', () => {
  assert.strictEqual(cp.verdictAt(40, 0.9).code, 'INCONCLUSIVE_BY_SAMPLE_SIZE');
  assert.strictEqual(cp.verdictAt(100, 0.25).code, 'PROMISING');
  assert.strictEqual(cp.verdictAt(100, 0.15).code, 'INCONCLUSIVE');
  assert.strictEqual(cp.verdictAt(200, 0.12).code, 'ACCEPT_AS_WORKING_EDGE');
  assert.strictEqual(cp.verdictAt(200, 0.05).code, 'RETIRE');
  assert.strictEqual(cp.verdictAt(200, 0.10).code, 'RETIRE_AS_UNPROVEN');
  // A bound exactly ON a bar is not above it.
  assert.strictEqual(cp.verdictAt(200, 0.10).code, 'RETIRE_AS_UNPROVEN');
});

test('the protocol constants are the sealed ones', () => {
  assert.strictEqual(cp.PROTOCOL.checkpoint1Trades, 100);
  assert.strictEqual(cp.PROTOCOL.checkpoint1ContinueAbove, 0.20);
  assert.strictEqual(cp.PROTOCOL.checkpoint2Trades, 200);
  assert.strictEqual(cp.PROTOCOL.checkpoint2AcceptAbove, 0.10);
  assert.strictEqual(cp.PROTOCOL.stressCostPct, 0.15);
  assert.strictEqual(cp.PROTOCOL.sessionCap, 250);
});
