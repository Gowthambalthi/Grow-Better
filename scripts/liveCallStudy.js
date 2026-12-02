'use strict';

/**
 * scripts/liveCallStudy.js — WHAT THE LIVE CALL RECORD ACTUALLY SAYS.
 *
 * The daily call files store `netBps`, but for SWEEP_FVG that field is not a basis-point return:
 * BELRISE exited 0.27 points IN PROFIT on a ₹199.67 stock (+13.5 bps) and was recorded as
 * −2353.9 bps, while `netInr1Lot` was −47. Its `riskBps` and `targetBps` are the same number on
 * every record, so its stored R:R is always 1.00 regardless of the real geometry. Anything ranked
 * off those fields is ranking noise.
 *
 * So this script does not trust the stored bps fields. It recomputes, for every closed call:
 *
 *   grossBps  = side × (exit − entry) ÷ entry × 1e4
 *   tollBps   = the round-trip cost, 12.5 bps by default (--toll=)
 *   netBps    = grossBps − tollBps
 *   riskBps   = |entry − stop| ÷ entry × 1e4
 *   rewardBps = |target − entry| ÷ entry × 1e4
 *   rr        = rewardBps ÷ riskBps
 *
 * and then asks the only question that can change a live config: does any measurable property of
 * the call at ENTRY separate the ones that paid from the ones that did not?
 *
 * Usage:
 *   node scripts/liveCallStudy.js [--toll=12.5] [--json=path] [--verdicts=]
 */
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const DIR = path.join(ROOT, 'data', 'orderflow');

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=').slice(1).join('=') : dflt;
};
const TOLL_BPS = Number(arg('toll', 12.5));
const ONLY_VERDICTS = arg('verdicts', '');

/** Statuses that mean "this call reached an exit" — the only ones with an outcome to measure. */
const CLOSED_STATUS = new Set(['CLOSED', 'WON', 'LOST', 'TARGET_HIT', 'STOPPED', 'EXPIRED', 'DONE']);

function loadCalls() {
  const files = fs.readdirSync(DIR).filter((f) => /^daily_calls_.*\.json$/.test(f)).sort();
  const out = [];
  for (const f of files) {
    let arr;
    try { arr = JSON.parse(fs.readFileSync(path.join(DIR, f), 'utf8')); } catch (e) { continue; }
    if (!Array.isArray(arr)) continue;
    for (const c of arr) if (c && typeof c === 'object') out.push({ file: f, call: c });
  }
  return out;
}

function num(...vals) {
  for (const v of vals) {
    const n = Number(v);
    if (Number.isFinite(n) && n !== 0) return n;
  }
  return null;
}

/** One row per closed call, all geometry recomputed from prices. */
function rows() {
  const out = [];
  for (const { file, call } of loadCalls()) {
    const st = String(call.status || '').toUpperCase();
    if (!CLOSED_STATUS.has(st)) continue;
    const entry = num(call.fillPrice, call.entryPrice, call.limitEntry);
    const exit = num(call.exitPrice);
    if (entry == null || exit == null) continue;

    const side = String(call.side || (call.action === 'SELL' ? 'SHORT' : 'LONG')).toUpperCase();
    const dir = side === 'SHORT' ? -1 : 1;
    const grossBps = (dir * (exit - entry) / entry) * 1e4;

    // THE RISK THAT WAS TAKEN, NOT THE STOP THAT SURVIVED. `stopLoss` is rewritten in place when the
    // engine arms breakeven or trails, and for a SHORT the trailing level sits BELOW entry — reading
    // it as the risk makes a 45 bps risk look like 15 bps and turns a 1.5R plan into a fake 4.5R one.
    // `riskPts` is the original distance, so it wins; the stored stop is used only when it is still on
    // the loss side of entry.
    const storedStop = num(call.stopLoss, call.entryStopLoss);
    let riskBps = null;
    const riskPtsOrig = Number(call.riskPts);
    if (riskPtsOrig > 0) riskBps = riskPtsOrig / entry * 1e4;
    else if (storedStop != null && ((dir > 0 && storedStop < entry) || (dir < 0 && storedStop > entry))) {
      riskBps = Math.abs(entry - storedStop) / entry * 1e4;
    }
    const stop = storedStop;
    const target = num(call.target);
    const rewardBps = target == null ? null : Math.abs(target - entry) / entry * 1e4;
    const rr = riskBps && rewardBps ? rewardBps / riskBps : null;

    out.push({
      file,
      engine: String(call.engineType || call.engine || 'UNKNOWN'),
      setup: String(call.strategyId || call.setup || call.strategyName || '?'),
      symbol: String(call.symbol || '?'),
      side,
      entry, exit, stop, target,
      grossBps,
      netBps: grossBps - TOLL_BPS,
      riskBps, rewardBps, rr,
      riskPts: riskPtsOrig > 0 ? riskPtsOrig : null,
      stopMoved: !!(storedStop != null && riskBps != null &&
        Math.abs(Math.abs(entry - storedStop) / entry * 1e4 - riskBps) > 0.5),
      reason: String(call.exitReason || ''),
      storedNetBps: Number.isFinite(call.netBps) ? call.netBps : null,
      storedRiskBps: Number.isFinite(call.riskBps) ? call.riskBps : null,
      storedTargetBps: Number.isFinite(call.targetBps) ? call.targetBps : null,
      storedNetInr: Number.isFinite(call.netInr1Lot) ? call.netInr1Lot : null,
    });
  }
  return out;
}

const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);

function summarize(rs) {
  if (!rs.length) return { n: 0 };
  const nets = rs.map((r) => r.netBps);
  const wins = nets.filter((x) => x > 0);
  const losses = nets.filter((x) => x <= 0);
  return {
    n: rs.length,
    winPct: +(100 * wins.length / rs.length).toFixed(1),
    meanGrossBps: +mean(rs.map((r) => r.grossBps)).toFixed(2),
    meanNetBps: +mean(nets).toFixed(2),
    totalNetBps: +nets.reduce((a, b) => a + b, 0).toFixed(1),
    avgWinBps: wins.length ? +mean(wins).toFixed(2) : null,
    avgLossBps: losses.length ? +mean(losses).toFixed(2) : null,
    pf: wins.length && losses.length
      ? +(wins.reduce((a, b) => a + b, 0) / Math.abs(losses.reduce((a, b) => a + b, 0))).toFixed(2)
      : null,
  };
}

function bucketBy(rs, key, cuts) {
  const out = [];
  for (let i = 0; i < cuts.length - 1; i++) {
    const lo = cuts[i], hi = cuts[i + 1];
    const sel = rs.filter((r) => r[key] != null && r[key] >= lo && r[key] < hi);
    out.push({ label: lo + '–' + hi, ...summarize(sel) });
  }
  return out;
}

const pad = (s, n) => String(s).padEnd(n);
const rpad = (s, n) => String(s).padStart(n);
const line = (b) => pad(b.label, 14) + rpad(b.n == null ? 0 : b.n, 5) +
  rpad(b.winPct == null ? '-' : b.winPct, 7) +
  rpad(b.meanGrossBps == null ? '-' : b.meanGrossBps, 11) +
  rpad(b.meanNetBps == null ? '-' : b.meanNetBps, 10) +
  rpad(b.pf == null ? '-' : b.pf, 7);

function main() {
  let rs = rows();
  if (ONLY_VERDICTS) {
    const want = new Set(ONLY_VERDICTS.split(',').map((s) => s.trim().toUpperCase()));
    rs = rs.filter((r) => want.has(r.engine));
  }
  console.log('closed live calls with a price-verified exit:', rs.length, ' toll =', TOLL_BPS, 'bps\n');

  // 1. Does the STORED bps agree with the prices?
  const stored = rs.filter((r) => r.storedNetBps != null);
  const mismatch = stored.filter((r) => Math.abs(r.storedNetBps - r.netBps) > 25);
  console.log('stored netBps disagrees with price-derived net by >25 bps on',
    mismatch.length, 'of', stored.length, 'records');
  const riskEqTarget = rs.filter((r) => r.storedRiskBps != null && r.storedTargetBps != null &&
    r.storedRiskBps === r.storedTargetBps);
  console.log('records whose stored riskBps == targetBps (R:R forced to 1.00):',
    riskEqTarget.length, 'of', rs.length, '\n');
  console.log('records whose stop had been moved to breakeven/trail at exit:',
    rs.filter((r) => r.stopMoved).length, 'of', rs.length,
    '— R:R recomputed from the original riskPts for those\n');

  // 2. Per engine, honestly.
  const engines = [...new Set(rs.map((r) => r.engine))];
  console.log(pad('engine', 16) + rpad('n', 5) + rpad('win%', 7) + rpad('gross', 11) + rpad('net', 10) + rpad('PF', 7));
  for (const e of engines) console.log(line({ label: e, ...summarize(rs.filter((r) => r.engine === e)) }));

  // 3. THE QUESTION: does the geometry known AT ENTRY separate winners from losers?
  console.log('\n--- reward available at entry (target distance, bps) ---');
  console.log(pad('bucket', 14) + rpad('n', 5) + rpad('win%', 7) + rpad('gross', 11) + rpad('net', 10) + rpad('PF', 7));
  for (const b of bucketBy(rs, 'rewardBps', [0, 50, 100, 200, 400, 1e9])) console.log(line(b));

  console.log('\n--- risk taken at entry (stop distance, bps) ---');
  console.log(pad('bucket', 14) + rpad('n', 5) + rpad('win%', 7) + rpad('gross', 11) + rpad('net', 10) + rpad('PF', 7));
  for (const b of bucketBy(rs, 'riskBps', [0, 50, 100, 200, 400, 1e9])) console.log(line(b));

  console.log('\n--- reward-to-risk at entry ---');
  console.log(pad('bucket', 14) + rpad('n', 5) + rpad('win%', 7) + rpad('gross', 11) + rpad('net', 10) + rpad('PF', 7));
  for (const b of bucketBy(rs, 'rr', [0, 0.5, 1, 1.5, 2, 1e9])) console.log(line(b));

  // 4. The two gates the shared planner already claims to enforce, applied to the live record.
  const MIN_RR = 1.2;
  const passRR = rs.filter((r) => r.rr != null && r.rr >= MIN_RR);
  const failRR = rs.filter((r) => r.rr != null && r.rr < MIN_RR);
  console.log('\n--- what the shared planner\'s own 1.2R floor would have done ---');
  console.log('passed 1.2R :', JSON.stringify(summarize(passRR)));
  console.log('refused     :', JSON.stringify(summarize(failRR)));

  const minReward = TOLL_BPS * 4;
  const passRoom = rs.filter((r) => r.rewardBps != null && r.rewardBps >= minReward);
  const failRoom = rs.filter((r) => r.rewardBps != null && r.rewardBps < minReward);
  console.log('\n--- a cost-aware room gate: target must be >= ' + minReward + ' bps (' + (minReward / TOLL_BPS) + '\u00d7 the toll) ---');
  console.log('passed      :', JSON.stringify(summarize(passRoom)));
  console.log('refused     :', JSON.stringify(summarize(failRoom)));

  const jsonPath = arg('json', '');
  if (jsonPath) {
    const out = {
      generatedAt: new Date().toISOString(),
      tollBps: TOLL_BPS,
      totals: summarize(rs),
      byEngine: Object.fromEntries(engines.map((e) => [e, summarize(rs.filter((r) => r.engine === e))])),
      rewardBuckets: bucketBy(rs, 'rewardBps', [0, 50, 100, 200, 400, 1e9]),
      riskBuckets: bucketBy(rs, 'riskBps', [0, 50, 100, 200, 400, 1e9]),
      rrBuckets: bucketBy(rs, 'rr', [0, 0.5, 1, 1.5, 2, 1e9]),
      plannerRRFloor: { passed: summarize(passRR), refused: summarize(failRR), floor: MIN_RR },
      roomGate: { passed: summarize(passRoom), refused: summarize(failRoom), minRewardBps: minReward },
      dataQuality: {
        storedNetBpsMismatch: mismatch.length,
        storedNetBpsChecked: stored.length,
        riskEqualsTarget: riskEqTarget.length,
        total: rs.length,
      },
      rows: rs,
    };
    fs.writeFileSync(path.join(ROOT, jsonPath), JSON.stringify(out, null, 1));
    console.log('\nwrote', jsonPath);
  }
}

if (require.main === module) main();
module.exports = { rows, summarize, bucketBy, TOLL_BPS };
