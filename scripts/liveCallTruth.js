'use strict';

/**
 * scripts/liveCallTruth.js — DID THE RECORDED EXIT ACTUALLY HAPPEN FIRST?
 *
 * The live call files record an exitReason per call. A tick-polled monitor only sees prices it is
 * handed, so a recorded TARGET_HIT proves that SOME tick printed beyond the target — not that the
 * stop was never crossed on the way. The live ORDERFLOW record shows 95% wins on stops 15 bps wide,
 * which is not a plausible outcome for a real book, so the record needs to be checked against the
 * tape rather than trusted.
 *
 * This replays each closed call over the raw tick file for its own day, in time order, from its
 * entry time, and records which level was touched FIRST:
 *
 *   TARGET_FIRST  the target printed before the stop
 *   STOP_FIRST    the stop printed before the target
 *   NEITHER       neither level was touched inside the observed window
 *   NO_DATA       too few ticks for that symbol in the window to decide anything
 *
 * Usage:
 *   node scripts/liveCallTruth.js [--dates=2026-10-26,2026-10-27] [--engine=OF_MOMENTUM] [--json=path]
 */
const fs = require('fs');
const path = require('path');
const readline = require('readline');

const ROOT = path.join(__dirname, '..');
const DIR = path.join(ROOT, 'data', 'orderflow');

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=').slice(1).join('=') : dflt;
};
const ONLY_DATES = (arg('dates', '') || '').split(',').map((s) => s.trim()).filter(Boolean);
const ONLY_ENGINE = (arg('engine', '') || '').trim().toUpperCase();
const JSON_OUT = arg('json', '');

/** IST wall clock -> epoch ms. IST is UTC+5:30, so UTC = IST − 5:30. */
function istToMs(dateStr, hms) {
  const m = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(String(dateStr || ''));
  const h = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/.exec(String(hms || ''));
  if (!m || !h) return null;
  return Date.UTC(+m[1], +m[2] - 1, +m[3], +h[1], +h[2], +(h[3] || 0)) - 330 * 60000;
}

function callDate(call, file) {
  const d = call.date || (call.entryTimeIST && call.entryDate);
  if (d && /^\d{4}-\d{2}-\d{2}$/.test(String(d))) return String(d);
  const fm = /daily_calls_(\d{4}-\d{2}-\d{2})\.json/.exec(file || '');
  return fm ? fm[1] : null;
}

function loadCallsByDate() {
  const out = new Map();     // date -> [call]
  const files = fs.readdirSync(DIR).filter((f) => /^daily_calls_.*\.json$/.test(f)).sort();
  for (const f of files) {
    let arr;
    try { arr = JSON.parse(fs.readFileSync(path.join(DIR, f), 'utf8')); } catch (e) { continue; }
    if (!Array.isArray(arr)) continue;
    for (const c of arr) {
      if (!c || typeof c !== 'object') continue;
      const st = String(c.status || '').toUpperCase();
      if (!['WON', 'LOST', 'CLOSED'].includes(st)) continue;
      const entry = Number(c.fillPrice || c.entryPrice || c.limitEntry);
      const target = Number(c.target);
      if (!(entry > 0) || !(target > 0)) continue;
      const date = callDate(c, f);
      if (!date) continue;
      if (ONLY_DATES.length && !ONLY_DATES.includes(date)) continue;
      const engine = String(c.engineType || c.engine || 'UNKNOWN').toUpperCase();
      if (ONLY_ENGINE && engine !== ONLY_ENGINE) continue;

      let entryMs = istToMs(date, c.entryTimeIST || c.timeIST);
      if (entryMs == null && Number.isFinite(c.timestamp)) entryMs = Number(c.timestamp);
      if (entryMs == null) continue;

      const side = String(c.side || (String(c.action || '').toUpperCase() === 'SELL' ? 'SHORT' : 'LONG')).toUpperCase();
      const holdMin = Number(c.maxHoldMinutes) > 0 ? Number(c.maxHoldMinutes) : 45;

      // THE STOP THAT WAS RISKED, NOT THE STOP THAT SURVIVED. `stopLoss` is OVERWRITTEN in place when
      // the engine arms breakeven or trails (MFSL 2026-10-13: riskPts 5.99, entry 1330.30, and the
      // stored stopLoss 1328.30 — BELOW entry on a SHORT, i.e. a profit lock). Comparing the tape
      // against that price marks every winner as "stopped" because a short's profit lock is hit by
      // price FALLING. So the risk stop is rebuilt from the original distance and the side, and the
      // stored field is only a fallback when it still sits on the loss side.
      const dir = side === 'SHORT' ? -1 : 1;            // +1 = profit is upward
      const riskPts = Number(c.riskPts) > 0 ? Number(c.riskPts) : null;
      let stop = Number(c.entryStopLoss);
      if (!(stop > 0) && riskPts) stop = entry - dir * riskPts;
      if (!(stop > 0)) stop = Number(c.stopLoss);
      // A risk stop must sit on the LOSS side of entry. If it does not, it is a trailed level; rebuild.
      if (!(stop > 0) || (dir > 0 && !(stop < entry)) || (dir < 0 && !(stop > entry))) {
        if (!riskPts) continue;
        stop = entry - dir * riskPts;
      }
      const stored = Number(c.stopLoss);
      const stopWasMoved = stored > 0 && Math.abs(stored - stop) > 1e-6;
      if (!(stop > 0)) continue;
      let endMs = istToMs(date, c.exitTimeIST || '');
      if (endMs == null || endMs <= entryMs) endMs = entryMs + holdMin * 60000;

      if (!out.has(date)) out.set(date, []);
      out.get(date).push({
        date, engine, setup: c.strategyId || c.setup || '?', symbol: String(c.symbol || '').toUpperCase(),
        side, entry, stop, target, entryMs, endMs, riskPts: riskPts || Math.abs(entry - stop), stopWasMoved,
        recordedReason: String(c.exitReason || ''), recordedStatus: st,
        recordedExitPrice: Number(c.exitPrice) || null,
      });
    }
  }
  return out;
}

/**
 * One pass over the day's tape. Only ticks belonging to a call symbol AND inside that call's window
 * are kept, so memory stays bounded by the number of open calls, not by the tape.
 */
async function replayDay(date, calls) {
  const file = path.join(DIR, 'ticks-' + date + '.jsonl');
  if (!fs.existsSync(file)) return { error: 'no tape for ' + date };
  const wanted = new Set(calls.map((c) => c.symbol));
  const bySym = new Map();
  for (const c of calls) {
    if (!bySym.has(c.symbol)) bySym.set(c.symbol, []);
    bySym.get(c.symbol).push({ call: c, prices: [], firstAfter: null });
  }

  const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
  for await (const line of rl) {
    if (!line || line.length < 12) continue;
    const si = line.indexOf('"s":"');
    if (si < 0) continue;
    const sEnd = line.indexOf('"', si + 5);
    if (sEnd < 0) continue;
    const sym = line.slice(si + 5, sEnd);
    if (!wanted.has(sym)) continue;
    let row;
    try { row = JSON.parse(line); } catch (e) { continue; }
    const t = Number(row.t);
    const p = Number(row.p);
    if (!Number.isFinite(t) || !(p > 0)) continue;
    for (const slot of bySym.get(sym)) {
      const c = slot.call;
      if (t < c.entryMs) continue;
      if (t > c.endMs) continue;
      // NO DEDUPE BY TIMESTAMP. Bursts print several ticks in the same millisecond, and keeping only
      // the first of a burst threw away the extremes — MFSL 2026-10-13 printed 1321.2 then 1321.1 in
      // the same second and the discarded one was the only print that reached the target, so a
      // genuine winner was scored NEITHER. Every print is kept and scanned.
      slot.prices.push({ t, p });
    }
  }

  const results = [];
  for (const c of calls) {
    const slot = bySym.get(c.symbol).find((s) => s.call === c);
    const sig = slot.prices;
    if (sig.length < 5) { results.push({ ...c, verdict: 'NO_DATA', ticks: sig.length }); continue; }
    const isShort = c.side === 'SHORT';
    let firstTarget = null, firstStop = null;
    let tapeMin = Infinity, tapeMax = -Infinity, tapeMinT = null, tapeMaxT = null;
    for (const { t, p } of sig) {
      if (p < tapeMin) { tapeMin = p; tapeMinT = t; }
      if (p > tapeMax) { tapeMax = p; tapeMaxT = t; }
      if (firstStop == null && (isShort ? p >= c.stop : p <= c.stop)) firstStop = { t, p };
      if (firstTarget == null && (isShort ? p <= c.target : p >= c.target)) firstTarget = { t, p };
    }
    const verdict = firstTarget && (!firstStop || firstTarget.t <= firstStop.t) ? 'TARGET_FIRST'
      : firstStop ? 'STOP_FIRST' : 'NEITHER';
    // THE HARDER TEST: was the price the record claims even PRINTED? A recorded exit far outside the
    // session's own tick range for that symbol in that window means the engine was reading a price
    // that belongs to something else — not a bad fill, a bad feed.
    const exitPx = Number(c.recordedExitPrice) || null;
    const outside = exitPx != null && (exitPx > tapeMax * 1.0005 || exitPx < tapeMin * 0.9995);
    results.push({
      ...c, verdict, ticks: sig.length,
      tapeMin, tapeMax, tapeMinT, tapeMaxT, recordedExitPrice: exitPx, exitOutsideTape: outside,
      targetAt: firstTarget ? firstTarget.t : null,
      stopAt: firstStop ? firstStop.t : null,
      winFirst: firstTarget && firstStop ? firstTarget.t < firstStop.t : null,
    });
  }
  return { results };
}

async function main() {
  const byDate = loadCallsByDate();
  const dates = [...byDate.keys()].sort();
  if (!dates.length) { console.log('no closed calls matched'); return; }
  console.log('dates:', dates.join(', '), ONLY_ENGINE ? '(engine ' + ONLY_ENGINE + ')' : '');

  const all = [];
  for (const d of dates) {
    const out = await replayDay(d, byDate.get(d));
    if (out.error) { console.log(' ', d, out.error); continue; }
    all.push(...out.results);
    process.stdout.write('  ' + d + ': ' + out.results.length + ' calls replayed\n');
  }

  const decided = all.filter((r) => r.verdict === 'TARGET_FIRST' || r.verdict === 'STOP_FIRST');
  const noData = all.filter((r) => r.verdict === 'NO_DATA').length;

  console.log('\ntotal replayed:', all.length, ' decidable:', decided.length, ' NO_DATA:', noData);
  console.log('\nverdict           n     share');
  for (const v of ['TARGET_FIRST', 'STOP_FIRST', 'NEITHER', 'NO_DATA']) {
    const n = all.filter((r) => r.verdict === v).length;
    console.log(v.padEnd(16), String(n).padStart(4), (100 * n / (all.length || 1)).toFixed(1).padStart(8) + '%');
  }

  const moved = all.filter((r) => r.stopWasMoved).length;
  console.log('\nstops that had already been moved (breakeven/trail) at exit time:', moved, 'of', all.length,
    '— these were replayed against the ORIGINAL risk stop');

  // THE AUDIT: what the record claims, against what the tape shows.
  console.log('\n--- recorded WON ---');
  const won = all.filter((r) => r.recordedStatus === 'WON');
  const wonOk = won.filter((r) => r.verdict === 'TARGET_FIRST').length;
  const wonBad = won.filter((r) => r.verdict === 'STOP_FIRST').length;
  const wonNo = won.filter((r) => r.verdict === 'NEITHER' || r.verdict === 'NO_DATA').length;
  console.log('n=' + won.length, ' target reached first:', wonOk,
    ' STOP was crossed first:', wonBad, ' undecidable:', wonNo);

  console.log('\n--- recorded LOST ---');
  const lost = all.filter((r) => r.recordedStatus === 'LOST');
  const lostOk = lost.filter((r) => r.verdict === 'STOP_FIRST').length;
  const lostBad = lost.filter((r) => r.verdict === 'TARGET_FIRST').length;
  console.log('n=' + lost.length, ' stop crossed first:', lostOk, ' TARGET had printed first:', lostBad);

  // THE FEED TEST. Independent of which level came first: if the recorded exit price was never
  // printed in the window, the number in the record did not come from this symbol's tape.
  const withExit = all.filter((r) => r.recordedExitPrice != null && r.verdict !== 'NO_DATA');
  const outside = withExit.filter((r) => r.exitOutsideTape);
  console.log('\n--- recorded exit price never printed in the window ---');
  console.log('n=' + withExit.length, ' outside the tape range:', outside.length,
    outside.length ? '(' + (100 * outside.length / withExit.length).toFixed(1) + '%)' : '');
  for (const r of outside.slice(0, 12)) {
    console.log('   ', r.date, r.engine.padEnd(12), r.symbol.padEnd(12), r.side.padEnd(5),
      'exit', r.recordedExitPrice, ' tape range', +r.tapeMin.toFixed(2), '–', +r.tapeMax.toFixed(2),
      ' rec:', r.recordedReason);
  }

  console.log('\n--- per engine (decidable only) ---');
  const engines = [...new Set(decided.map((r) => r.engine))];
  console.log('engine'.padEnd(16) + 'n'.padStart(4) + 'targetFirst'.padStart(13) + 'stopFirst'.padStart(11));
  for (const e of engines) {
    const v = decided.filter((r) => r.engine === e);
    console.log(e.padEnd(16) + String(v.length).padStart(4) +
      String(v.filter((r) => r.verdict === 'TARGET_FIRST').length).padStart(13) +
      String(v.filter((r) => r.verdict === 'STOP_FIRST').length).padStart(11));
  }

  if (JSON_OUT) {
    fs.writeFileSync(path.join(ROOT, JSON_OUT), JSON.stringify({
      generatedAt: new Date().toISOString(),
      dates, engine: ONLY_ENGINE || 'ALL',
      totals: {
        replayed: all.length, decidable: decided.length, noData,
        targetFirst: all.filter((r) => r.verdict === 'TARGET_FIRST').length,
        stopFirst: all.filter((r) => r.verdict === 'STOP_FIRST').length,
        exitOutsideTape: outside.length,
        exitChecked: withExit.length,
      },
      recordedWon: { n: won.length, targetFirst: wonOk, stopFirst: wonBad, undecidable: wonNo },
      recordedLost: { n: lost.length, stopFirst: lostOk, targetFirst: lostBad },
      rows: all.map((r) => ({
        date: r.date, engine: r.engine, setup: r.setup, symbol: r.symbol, side: r.side,
        entry: r.entry, stop: r.stop, target: r.target, riskPts: r.riskPts,
        stopWasMoved: !!r.stopWasMoved,
        recordedStatus: r.recordedStatus, recordedReason: r.recordedReason,
        recordedExitPrice: r.recordedExitPrice, exitOutsideTape: !!r.exitOutsideTape,
        tapeMin: r.tapeMin, tapeMax: r.tapeMax,
        verdict: r.verdict, ticks: r.ticks,
      })),
    }, null, 1));
    console.log('\nwrote', JSON_OUT);
  }
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
module.exports = { replayDay, loadCallsByDate, istToMs };
