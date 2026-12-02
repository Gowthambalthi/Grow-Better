/**
 * backtest/phase5Identity.js — PHASE 5: the ONE identity for an armed candidate.
 *
 * WHY THIS EXISTS. Live capture and replay must agree on exactly WHICH candidate
 * they are talking about before any field can be compared. If live calls it
 * "09:24 bar" and replay calls it "the tick at 09:24:37", the comparison fails
 * for a reason that is not the strategy. So the identity is defined once, here,
 * and both sides import it.
 *
 *   decisionBarTs  = the CLOSE timestamp (epoch ms, IST axis) of the existing
 *                    1-minute decision bar on which the detector ARMED or made
 *                    the candidate eligible. It is NOT the tick time and NOT the
 *                    emitted-signal time. It is `bar[T.TIME]` passed through the
 *                    SAME converter eventMicro uses (`barTimeMs`), so a bar
 *                    stamped "2026-09-28 09:24" is 09:24:00 IST + 60s of the
 *                    bar it closes.
 *
 *   candidateId    = symbol|setup|side|decisionBarTs
 *
 * EXACT EQUALITY, 0 ms tolerance. Two identities are the same candidate or they
 * are not; there is no "close enough".
 *
 * NORMALIZATION. The deterministic-replay gate hashes decisions, so the hash must
 * not move when a run id, a process id, a wall-clock stamp or a transient
 * branch-selection label changes. `normalizeRows` sorts by candidateId and keeps
 * ONLY the reproducible decision/measurement fields; `canonicalHash` hashes that.
 * Nothing here reads a decision or a strategy threshold — it is bookkeeping.
 */
'use strict';

const crypto = require('crypto');
const { barTimeMs } = require('./eventMicro');

// The decision bar is a 1-minute bar, so its close is its minute stamp + 60s.
const BAR_MS = 60 * 1000;

// Transient fields excluded from every hash: they describe the RUN, not the
// decision. `branch`/`branchMeta` are transient branch-selection metadata.
const TRANSIENT_FIELDS = [
  'eventTs', 'receivedAt', 'runId', 'processId', 'wallClock', 'runtimeMs',
  'branch', 'branchMeta', 'captureAt', 'ingestSeq',
];

/** The close instant of the decision bar whose stamp is `barTime`. */
function decisionBarTs(barTime) {
  const open = barTimeMs(barTime);
  return Number.isFinite(open) ? open + BAR_MS : NaN;
}

/** The single shared candidate identity. */
function candidateIdOf({ symbol, setup, side, decisionBarTs: ts }) {
  return [symbol, setup, side, ts].join('|');
}

/** Build the canonical identity record from raw parts. */
function identity({ symbol, setup, side, barTime, decisionBarTs: ts }) {
  const dts = ts == null ? decisionBarTs(barTime) : ts;
  return {
    symbol: symbol == null ? null : String(symbol),
    setup, side,
    decisionBarTs: dts,
    candidateId: candidateIdOf({ symbol, setup, side, decisionBarTs: dts }),
  };
}

/** Deep-copy a row without its transient fields. */
function stripTransient(row) {
  const out = {};
  for (const k of Object.keys(row)) {
    if (TRANSIENT_FIELDS.includes(k)) continue;
    out[k] = row[k];
  }
  return out;
}

/**
 * Canonical normalization: keep the reproducible fields, drop the transient ones,
 * sort by candidateId. Two runs that made the same decisions normalize to the
 * same bytes regardless of run id / process / wall clock.
 */
function normalizeRows(rows) {
  return (rows || [])
    .map(stripTransient)
    .sort((a, b) => String(a.candidateId).localeCompare(String(b.candidateId)));
}

/** Stable JSON (sorted keys at every level) so key order can never move a hash. */
function stableStringify(v) {
  if (v === null || typeof v !== 'object') return JSON.stringify(v);
  if (Array.isArray(v)) return '[' + v.map(stableStringify).join(',') + ']';
  return '{' + Object.keys(v).sort().map((k) => JSON.stringify(k) + ':' + stableStringify(v[k])).join(',') + '}';
}

/** sha256 of the canonical rows (first 16 hex chars, the project's convention). */
function canonicalHash(rows) {
  const canonical = normalizeRows(rows).map(stableStringify).join('\n');
  return crypto.createHash('sha256').update(canonical).digest('hex').slice(0, 16);
}

/** sha256 of an arbitrary buffer/text (16-hex prefix). */
function hashText(text) {
  return crypto.createHash('sha256').update(text).digest('hex').slice(0, 16);
}

/** sha256 of a file's bytes, or null when unreadable. */
function hashFile(absPath) {
  const fs = require('fs');
  try { return hashText(fs.readFileSync(absPath)); } catch (_) { return null; }
}

module.exports = {
  BAR_MS, TRANSIENT_FIELDS,
  decisionBarTs, candidateIdOf, identity,
  stripTransient, normalizeRows, stableStringify, canonicalHash, hashText, hashFile,
};
