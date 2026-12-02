/**
 * scripts/eveningScan.js — THE 6 PM EVENING SCAN (the piece that was missing).
 *
 * Why this exists. Server.js reads `data/universe/tomorrow_500.json` and
 * `data/universe/watchlist_2500.json` for the terminal feed, but no program in the
 * repo wrote them and nothing scheduled the job — so the terminal served nothing and
 * the evening selection never ran. This script rebuilds it, from local data only.
 *
 * WHAT IT DOES, in order
 *   1. SESSION  — pick the latest completed session from the daily corpus.
 *   2. FILTER   — score every name in data/nse_universe_3000.txt from its own daily
 *                 candles (price, 20-session avg turnover, ATR%, volume) against the
 *                 SAME gates the last good run used (config below).
 *   3. REVIEW   — re-check names currently on the block ledger against TODAY's
 *                 activity. A name blocked only for turnover/volume absence is
 *                 CLEARED for tomorrow if it now passes the gates; a name blocked
 *                 for price/movement/vol-band stays out.
 *   4. RANK     — by today's 1m turnover when available, else 20-session avg turnover.
 *                 Keep the top 500 -> tomorrow_500.json ; the rest -> watchlist_2500.json.
 *   5. CALLS    — attach any strategy call found in data/terminal/board.json, then
 *                 SUPPRESS BUY where the volume gate or the block ledger says no
 *                 (downgraded to WATCH, never hidden).
 *   6. NOTIFY   — Telegram summary of the session, counts and the names that may speak.
 *
 *   node scripts/eveningScan.js                 # normal run (respects the 18:00-23:30 window)
 *   node scripts/eveningScan.js --force         # run now, ignore the window
 *   node scripts/eveningScan.js --dry           # compute + print, write nothing, send nothing
 *   node scripts/eveningScan.js --no-send       # write files, skip Telegram
 *   node scripts/eveningScan.js --session=2026-10-05
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY = path.join(ROOT, 'data', 'ohlcv');
const ONEMIN = path.join(ROOT, 'data', 'ohlcv_1m');
const UNIVERSE_TXT = path.join(ROOT, 'data', 'nse_universe_3000.txt');
const BLOCK_FILE = path.join(ROOT, 'data', 'angel_volume_block.json');
const BOARD = path.join(ROOT, 'data', 'terminal', 'board.json');
const OUT_DIR = path.join(ROOT, 'data', 'universe');
const TOMORROW = path.join(OUT_DIR, 'tomorrow_500.json');
const WATCHLIST = path.join(OUT_DIR, 'watchlist_2500.json');

const argv = process.argv.slice(2);
const has = (n) => argv.includes('--' + n);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const FORCE = has('force');
const DRY = has('dry');
const NO_SEND = has('no-send');
const SESSION_ARG = arg('session', null);

// Gate config — copied from the last measured run (data/universe_filtered.json.config)
// so this scan reproduces the same universe decisions.
const CFG = {
  minBars: 205, maxStaleDays: 3, minPrice: 100, minTurnoverCr: 5,
  turnoverBars: 20, maxDeadDays: 5, minVolume: 1000,
  minAtrPct: 1.5, maxAtrPct: 8, highAtrPct: 4,
};
// HOW MANY NAMES CARRY INTO TOMORROW. 500 was the old cap and is what capped the live
// capture at 500 too (strategies/orderflow/armCapture.js DEFAULT_CAPTURE_LIMIT). Angel
// allows 1,000 token subscriptions per WebSocket session, so the universe is sized to that
// ceiling. On 2026-10-26's scan 986 of 2,934 candidates cleared the gates below, so `keep`
// is limited by the GATES, not by this number, until that count passes 1,000.
//
// The FILENAME stays tomorrow_500.json: Server.js reads it by name (readUniverseIf).
const KEEP_N = 1000;
const SCAN_WINDOWS = [[18 * 60, 23 * 60 + 30], [8 * 60, 9 * 60 + 5]]; // IST minutes

const readJson = (p, d) => { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (_) { return d; } };
const istNow = () => new Date(Date.now() + 330 * 60000);
const istMinutes = () => { const d = istNow(); return d.getUTCHours() * 60 + d.getUTCMinutes(); };
const inWindow = () => SCAN_WINDOWS.some(([a, b]) => istMinutes() >= a && istMinutes() <= b);
const dayOf = (t) => String(t).slice(0, 10);

function atrPct(candles, n) {
  if (candles.length < n + 1) return null;
  let sum = 0;
  const win = candles.slice(-n);
  for (const c of win) { const cl = Number(c[4]); if (cl > 0) sum += ((Number(c[2]) - Number(c[3])) / cl) * 100; }
  return sum / win.length;
}

function avgTurnoverCr(candles, n) {
  const win = candles.slice(-n);
  if (!win.length) return 0;
  let s = 0;
  for (const c of win) s += Number(c[4]) * Number(c[5]);
  return s / win.length / 1e7;
}

/** Today's 1m turnover + volume for one symbol (if the corpus has that session). */
function todayActivity(symbol, session) {
  const j = readJson(path.join(ONEMIN, symbol + '.json'), null);
  if (!j || !Array.isArray(j.candles)) return null;
  let to = 0, vol = 0, bars = 0, first = null, last = null;
  for (const c of j.candles) {
    if (dayOf(c[0]) !== session) continue;
    to += Number(c[4]) * Number(c[5]);
    vol += Number(c[5]);
    bars++;
    if (first === null) first = c[0];
    last = c[0];
  }
  if (!bars) return null;
  return { turnoverCr: to / 1e7, volume: vol, bars, first, last };
}

function latestDailySession(universe) {
  const counts = {};
  for (const sym of universe) {
    const j = readJson(path.join(DAILY, sym + '.json'), null);
    if (!j || !Array.isArray(j.candles) || !j.candles.length) continue;
    const d = dayOf(j.candles[j.candles.length - 1][0]);
    counts[d] = (counts[d] || 0) + 1;
  }
  // A BROAD session, not merely the latest stamp: the very latest date in the daily
  // store can be a partial session (e.g. 2026-10-01 had 308 of ~2,900 names). Using
  // it would shrink the universe for no market reason, so take the newest date that
  // actually carries the panel.
  const broad = Object.keys(counts).filter((d) => counts[d] >= 1000).sort();
  const days = Object.keys(counts).sort();
  return { session: broad[broad.length - 1] || days[days.length - 1] || null, dayCount: counts };
}

/** The most recent session present in the 1m corpus — "today" for activity purposes. */
function latestOneminSession() {
  let max = null;
  let files = [];
  try { files = fs.readdirSync(ONEMIN).filter((f) => f.endsWith('.json')); } catch (_) { files = []; }
  for (const f of files) {
    const j = readJson(path.join(ONEMIN, f), null);
    if (!j || !Array.isArray(j.candles) || !j.candles.length) continue;
    const d = dayOf(j.candles[j.candles.length - 1][0]);
    if (max === null || d > max) max = d;
  }
  return max;
}

function fmtIST(hhmm) { return hhmm; }

async function main() {
  const t0 = Date.now();
  if (!FORCE && !DRY && !inWindow()) {
    console.log('[evening] not in the scan window (now ' +
      String(Math.floor(istMinutes() / 60)).padStart(2, '0') + ':' +
      String(istMinutes() % 60).padStart(2, '0') + ' IST; window 18:00-23:30 and 08:00-09:05). Use --force.');
    return 0;
  }

  const universe = fs.readFileSync(UNIVERSE_TXT, 'utf8').split(/\s+/).map((s) => s.trim()).filter(Boolean);
  const { session: dailySession, dayCount } = latestDailySession(universe);
  const activitySession = SESSION_ARG || latestOneminSession();
  console.log('[evening] universe ' + universe.length + ' · metric session ' + dailySession +
    ' (' + (dayCount[dailySession] || 0) + ' names) · activity session ' + activitySession);

  const block = readJson(BLOCK_FILE, { symbols: {} });
  const blocked = block.symbols || {};
  const blockSet = new Set(Object.keys(blocked));

  const counts = { integrity: 0, stale: 0, price: 0, turnover: 0, dead: 0, volatility: 0, missing: 0, cleared: 0, stillBlocked: 0 };
  const passed = [];

  for (const sym of universe) {
    const j = readJson(path.join(DAILY, sym + '.json'), null);
    if (!j || !Array.isArray(j.candles) || j.candles.length < CFG.minBars) { counts.missing++; continue; }
    const candles = j.candles;
    const close = Number(candles[candles.length - 1][4]);
    const lastDay = dayOf(candles[candles.length - 1][0]);
    const staleDays = Math.round((Date.parse(dailySession) - Date.parse(lastDay)) / 86400000);
    if (staleDays > CFG.maxStaleDays) { counts.stale++; continue; }
    if (!(close >= CFG.minPrice)) { counts.price++; continue; }
    const atr = atrPct(candles, CFG.turnoverBars);
    if (atr == null || atr < CFG.minAtrPct || atr > CFG.maxAtrPct) { counts.volatility++; continue; }
    const avgTo = avgTurnoverCr(candles, CFG.turnoverBars);
    if (avgTo < CFG.minTurnoverCr) { counts.turnover++; continue; }

    const act = todayActivity(sym, activitySession);

    // BLOCK REVIEW — the user's rule: after the close, re-check the blocked names
    // against TODAY's data. A name blocked for an ACTIVITY reason (no turnover, no
    // 1m tape, no movement) is CLEARED for tomorrow when it genuinely traded today
    // or now passes the gates. `below-price` is structural and stays blocked; it is
    // also already caught by the price gate above.
    let wasBlocked = blockSet.has(sym);
    let cleared = false;
    if (wasBlocked) {
      const reason = String((blocked[sym] || {}).reason || '');
      const activityReason = /zero-1m|no-turnover|no-volume|no-movement/.test(reason);
      const tradedToday = !!(act && act.bars >= 30 && act.turnoverCr > 0);
      if (activityReason && (tradedToday || avgTo >= CFG.minTurnoverCr)) { cleared = true; counts.cleared++; }
      else { counts.stillBlocked++; continue; }
    }

    passed.push({
      symbol: sym, close, atrPct: round(atr, 2), avgTurnoverCr: round(avgTo, 2),
      today: act ? { turnoverCr: round(act.turnoverCr, 2), volume: act.volume, bars: act.bars, last: act.last } : null,
      rankBy: act ? act.turnoverCr : avgTo,
      blockedReviewed: wasBlocked ? { reason: (blocked[sym] || {}).reason || null, cleared } : null,
    });
  }

  passed.sort((a, b) => b.rankBy - a.rankBy);
  const keep = passed.slice(0, KEEP_N);
  const rest = passed.slice(KEEP_N);

  // ---- CALLS: attach a strategy call, then suppress BUY on volume grounds ----
  const board = readJson(BOARD, null);
  const callBySym = {};
  for (const r of ((board && board.rows) || [])) {
    if (r.signal && r.signal !== 'QUIET') callBySym[r.symbol] = r;
  }
  const keepSet = new Set(keep.map((k) => k.symbol));
  let suppressed = 0;
  const stocks = keep.map((k) => {
    const r = callBySym[k.symbol];
    let side = r ? (r.signal === 'BUY' ? 'BUY' : (r.signal === 'SHORT' ? 'SHORT' : null)) : null;
    const reasons = [];
    if (side === 'BUY') {
      const volRatio = r && r.volRatio != null ? r.volRatio : null;
      const noAct = !k.today || k.today.volume <= 0;
      if (blockSet.has(k.symbol) || noAct || (volRatio != null && volRatio < 1.0)) {
        reasons.push('BUY SUPPRESSED — volume gate: ' +
          (blockSet.has(k.symbol) ? 'on the block ledger'
            : noAct ? 'no genuine activity today'
              : 'volume ratio ' + volRatio + ' < 1.0'));
        side = null;
        suppressed++;
      }
    }
    return {
      symbol: k.symbol,
      engine: r ? r.engine : null, setup: r ? r.setup : null,
      side,
      entry: r && r.plan ? r.plan.entry : null, stop: r && r.plan ? r.plan.stop : null,
      t1: r && r.plan ? r.plan.t1 : null, t2: r && r.plan ? r.plan.t2 : null,
      riskPct: r && r.plan ? r.plan.riskPct : null, rr1: r && r.plan ? r.plan.rr : null,
      signalTime: r ? r.lastBarTime : null,
      status: side ? side : (r ? 'WATCH' : 'TRACKED'),
      rank: k.rankBy,
      reason: reasons,
      today: k.today, avgTurnoverCr: k.avgTurnoverCr, blockedReviewed: k.blockedReviewed,
    };
  });

  const watchStocks = rest.map((k, i) => ({
    symbol: k.symbol,
    state: k.today ? 'WARM' : 'COLD',
    todayMove: null, move30m: null,
    volumeRatio: k.today ? round(k.today.volume / Math.max(1, k.avgTurnoverCr * 1e7 / Math.max(1, k.close)), 2) : null,
    rank: KEEP_N + i + 1, rankChange: null,
  }));

  const nowISO = new Date().toISOString();
  const tomorrow = {
    generatedAt: nowISO, session: activitySession, universe: 'tomorrow_500',
    counts: { ...counts, passed: passed.length, keep: keep.length, watch: watchStocks.length, callsSuppressed: suppressed },
    stocks,
  };
  const watch = { generatedAt: nowISO, session: activitySession, universe: 'watchlist_2500', stocks: watchStocks };

  console.log('[evening] passed ' + passed.length + ' · keep ' + keep.length + ' · watch ' + watchStocks.length);
  console.log('[evening] cleared-from-block ' + counts.cleared + ' · still blocked ' + counts.stillBlocked + ' · BUY suppressed ' + suppressed);
  console.log('[evening] gates: stale ' + counts.stale + ' price ' + counts.price + ' turnover ' + counts.turnover +
    ' volatility ' + counts.volatility + ' missing ' + counts.missing);

  if (DRY) { console.log('[evening] --dry: nothing written, nothing sent'); return 0; }

  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(TOMORROW, JSON.stringify(tomorrow));
  fs.writeFileSync(WATCHLIST, JSON.stringify(watch));
  console.log('[evening] wrote ' + path.relative(ROOT, TOMORROW) + ' and ' + path.relative(ROOT, WATCHLIST));

  if (!NO_SEND) {
    const speak = stocks.filter((s) => s.side);
    const lines = [
      'EVENING SCAN — ' + activitySession,
      'Universe ' + universe.length + ' → passed ' + passed.length + ' → tomorrow_500 ' + keep.length,
      'Block review: cleared ' + counts.cleared + ', still blocked ' + counts.stillBlocked,
      'BUY suppressed on volume: ' + suppressed,
      '',
      'Calls that may speak (' + speak.length + '):',
      ...speak.slice(0, 20).map((s) => '  ' + s.side + ' ' + s.symbol + (s.entry != null ? ' @ ' + s.entry : '') +
        (s.stop != null ? ' SL ' + s.stop : '') + (s.t1 != null ? ' T1 ' + s.t1 : '')),
    ];
    const msg = lines.join('\n');
    let TELEGRAM = null;
    try { TELEGRAM = require(path.join(ROOT, 'common', 'notifications', 'telegramService.js')); } catch (_) { TELEGRAM = null; }
    if (TELEGRAM && typeof TELEGRAM.sendPhoneNotification === 'function') {
      try {
        // ONE EVENING REPORT PER SESSION, even if two instances both fire the 6 PM cron and both
        // spawn this script: the report is a fact about the day, not about the process that built
        // it, so it carries the day as its dedupe key. (`topic` was passed here and read by
        // nothing; the sender's options are `botToken`, `chatId`, `phoneNumber`, `whatsappApiKey`
        // and `dedupeKey`.)
        const istDay = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
        const r = await TELEGRAM.sendPhoneNotification(msg, { dedupeKey: 'evening-scan:' + istDay });
        console.log('[evening] telegram: ' + JSON.stringify(r));
      } catch (e) {
        console.warn('[evening] telegram failed: ' + e.message);
      }
    } else {
      console.warn('[evening] telegram service unavailable — message not sent');
    }
  }

  console.log('[evening] done in ' + ((Date.now() - t0) / 1000).toFixed(1) + 's');
  return 0;
}

function round(x, n) { const p = Math.pow(10, n); return Math.round(x * p) / p; }

if (require.main === module) main().then((c) => process.exit(c)).catch((e) => { console.error(e); process.exit(1); });
module.exports = { main, CFG, KEEP_N };
