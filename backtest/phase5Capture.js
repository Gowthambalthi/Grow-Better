/**
 * backtest/phase5Capture.js — PHASE 5: RAW CAPTURE INTEGRITY (Gate A + dual SHA).
 *
 * The raw tape is the ground truth a replay is judged against, so before any
 * replay is allowed to run this layer answers one question: is the capture
 * itself intact? It PRESERVES every raw tick and REPORTS what it cannot use — it
 * never deletes, repairs or silently reorders a row. The line format is the
 * existing one, `{t, s, p, q, v, bq, sq}`, untouched.
 *
 * The only ADDITION is capture metadata (`ingestSeq`, `receivedAt`) carried
 * alongside a tick so a downstream consumer can tell where a row sat in the
 * ingest order. It is never written back into the raw line.
 *
 * GATE A ORDER (fail-closed, stop on first failure):
 *   1. file readable
 *   2. required fields valid
 *   3. symbol/token resolvable
 *   4. ordering violations detected/reported
 *   5. gaps detected/reported
 *   6. malformed/duplicate candidates detected/reported
 *   7. POST-CAPTURE SHA recorded
 *
 * DUAL SHA. POST-CAPTURE SHA is taken when capture closes; PRE-REPLAY SHA is
 * taken immediately before replay. If they differ, the tape moved underneath the
 * run → CAPTURE_FIDELITY, STOP.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const readline = require('readline');
const { hashText } = require('./phase5Identity');

const REQUIRED = ['t', 's', 'p'];

// A gap is a silence longer than this between consecutive ticks for one symbol
// inside the session. 60s is generous for liquid names and catches a dead feed.
const GAP_MS = Number(process.env.GB_PHASE5_GAP_MS) || 60 * 1000;

/** sha256 (16-hex) of a capture file's raw bytes; null when unreadable. */
function postCaptureSha(absPath) {
  try { return hashText(fs.readFileSync(absPath)); } catch (_) { return null; }
}

const preReplaySha = postCaptureSha;

/**
 * Stream one raw capture file and report its integrity. Returns the full Gate A
 * evidence object. Never mutates the file.
 */
async function inspectCapture(absPath, opts) {
  const o = opts || {};
  const knownTokens = o.knownTokens ? new Set([...o.knownTokens].map(String)) : null;
  const knownSymbols = o.knownSymbols ? new Set([...o.knownSymbols].map((s) => String(s).toUpperCase())) : null;

  const fileDay = /ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(path.basename(absPath));
  const report = {
    file: absPath,
    fileDay: fileDay ? fileDay[1] : null,
    readable: false,
    lines: 0,
    rawTickCount: 0,
    malformedRows: 0,
    malformedSamples: [],
    missingFields: 0,
    unresolvedSymbolToken: 0,
    unresolvedSamples: [],
    orderingViolations: 0,
    orderingSamples: [],
    gaps: 0,
    gapSamples: [],
    duplicates: 0,
    duplicateCandidates: [],
    foreignDayTicks: 0,
    firstTickTs: null,
    lastTickTs: null,
    symbols: 0,
    maxGapMs: 0,
  };

  // readable = the file exists AND can be opened. Check BEFORE creating a stream
  // so a missing file never emits an asynchronous ENOENT.
  if (!fs.existsSync(absPath)) return report;
  let fh;
  try { fh = fs.createReadStream(absPath); } catch (_) { return report; }
  report.readable = true;

  const lastBySymbol = new Map();      // symbol -> last t seen
  const seen = new Map();              // symbol|t|p -> count (duplicate candidates)
  const symbols = new Set();

  const rl = readline.createInterface({ input: fh, crlfDelay: Infinity });
  for await (const line of rl) {
    if (!line) continue;
    report.lines += 1;
    let r;
    try { r = JSON.parse(line); } catch (_) {
      report.malformedRows += 1;
      if (report.malformedSamples.length < 5) report.malformedSamples.push(line.slice(0, 120));
      continue;
    }
    // 2. required fields valid
    const missing = REQUIRED.filter((k) => r[k] == null || (k !== 's' && !(Number(r[k]) > 0)));
    if (missing.length || !r.s) {
      report.missingFields += 1;
      if (report.malformedSamples.length < 5) report.malformedSamples.push({ missing, row: r });
      continue;
    }
    report.rawTickCount += 1;
    const sym = String(r.s);
    symbols.add(sym);

    // 3. symbol/token resolvable — `s` must be a symbol, not a bare numeric token.
    const looksLikeToken = /^\d+$/.test(sym);
    if (looksLikeToken || (knownSymbols && !knownSymbols.has(sym.toUpperCase()))) {
      report.unresolvedSymbolToken += 1;
      if (report.unresolvedSamples.length < 5) report.unresolvedSamples.push(sym);
    }

    const t = Number(r.t);
    if (report.firstTickTs == null || t < report.firstTickTs) report.firstTickTs = t;
    if (report.lastTickTs == null || t > report.lastTickTs) report.lastTickTs = t;
    // A tick from another session day is contamination: report it, never drop it.
    if (report.fileDay) {
      const d = new Date(t + 330 * 60000).toISOString().slice(0, 10);
      if (d !== report.fileDay) report.foreignDayTicks += 1;
    }

    // 4. ordering violations (per symbol; the file interleaves symbols)
    const prev = lastBySymbol.get(sym);
    if (prev != null && t < prev) {
      report.orderingViolations += 1;
      if (report.orderingSamples.length < 5) report.orderingSamples.push({ symbol: sym, prev, t });
    } else if (prev != null) {
      // 5. gaps
      const dt = t - prev;
      if (dt > report.maxGapMs) report.maxGapMs = dt;
      if (dt > GAP_MS) {
        report.gaps += 1;
        if (report.gapSamples.length < 5) report.gapSamples.push({ symbol: sym, from: prev, to: t, dtMs: dt });
      }
    }
    if (prev == null || t >= prev) lastBySymbol.set(sym, t);

    // 6. duplicate candidates: same symbol + same tick time + same price.
    const key = sym + '|' + t + '|' + Number(r.p);
    seen.set(key, (seen.get(key) || 0) + 1);
  }

  for (const [key, n] of seen) {
    if (n > 1) {
      report.duplicates += n - 1;
      if (report.duplicateCandidates.length < 10) report.duplicateCandidates.push({ key, count: n });
    }
  }
  report.symbols = symbols.size;
  return report;
}

/**
 * The Gate A verdict + the seven ordered checks. `sha` is recorded as step 7.
 * Returns { ok, checks:[{step,name,ok,detail}], report, postCaptureSha }.
 */
async function gateA(absPath, opts) {
  const report = await inspectCapture(absPath, opts);
  const checks = [];
  // `fatal` marks a check whose failure makes the capture UNUSABLE. The feed
  // characteristics (ordering, gaps, duplicates) are DETECTED and REPORTED — the
  // spec forbids repairing them — and are the diagnostic context that later
  // explains a FEED_TIMING mismatch. They are not, on their own, fatal.
  const push = (step, name, ok, detail, fatal) => checks.push({ step, name, ok, detail, fatal: fatal !== false });

  push(1, 'file readable', report.readable, report.readable ? `${report.lines} lines` : 'unreadable', true);
  push(2, 'required fields valid', report.malformedRows === 0 && report.missingFields === 0,
    { malformedRows: report.malformedRows, missingFields: report.missingFields }, true);
  push(3, 'symbol/token resolvable', report.unresolvedSymbolToken === 0,
    { unresolved: report.unresolvedSymbolToken }, true);
  push(4, 'ordering violations detected/reported', true,
    { violations: report.orderingViolations, samples: report.orderingSamples }, false);
  push(5, 'gaps detected/reported', true,
    { gaps: report.gaps, gapMs: GAP_MS, samples: report.gapSamples }, false);
  push(6, 'malformed/duplicate candidates detected/reported', true,
    { duplicates: report.duplicates, candidates: report.duplicateCandidates }, false);
  const sha = report.readable ? postCaptureSha(absPath) : null;
  push(7, 'POST-CAPTURE SHA recorded', !!sha, { postCaptureSha: sha }, true);

  const ok = checks.filter((c) => c.fatal).every((c) => c.ok);
  return { ok, checks, report, postCaptureSha: sha };
}

/** Gate G: POST-CAPTURE SHA vs PRE-REPLAY SHA. */
function gateG(post, pre) {
  const ok = !!post && !!pre && post === pre;
  return { ok, postCaptureSha: post, preReplaySha: pre, reason: ok ? null : 'CAPTURE_FIDELITY' };
}

module.exports = { REQUIRED, GAP_MS, inspectCapture, gateA, gateG, postCaptureSha, preReplaySha };
