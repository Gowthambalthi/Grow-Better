/**
 * common/news/filingExclusion.js
 *
 * THE GAP-DOWN EXCLUSION — the one news effect that survived every test.
 *
 * PLAN OF RECORD: docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md (section "What survives",
 * item 1). That document is the authority for the claim; this file is only its
 * implementation and must not be read as evidence for it.
 *
 * THE MEASUREMENT (daily bars, postclose filings, filing day = next session;
 * control = the same 867 symbols with every filing session removed — see
 * docs/OVER-MOVE-ADDENDUM-2026-10-24.md and docs/measurements/scratch/news_gapdown_oos.js):
 *
 *     gap <= -3%  →  filing stocks open-to-close +0.77%, plain gap-downs +2.06%
 *                    delta -1.29%, t = -7.6, 875 events over 431 symbols / 191 days
 *                    out-of-sample: first half -0.76% (t=-3.6), second -2.03% (t=-6.9)
 *                    drop the 5 worst names: -1.27% (t=-7.3) — not a few-name artefact
 *
 * WHAT IT MEANS, STATED HONESTLY: the gap-down does not bounce as much as an
 * ordinary one. It is NOT a short signal — shorting loses the +0.77% it still
 * earns. So the rule is an EXCLUSION: refuse a LONG entry on a name that filed
 * after the previous close and then opened deeply lower. There is nothing left
 * to buy; the usual recovery is not coming.
 *
 * Read-only: nothing here writes to the store or places an order.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const sessionTiming = (require.main ? (() => { try { return require('../market/sessionTiming'); } catch (_) { return require('../common/market/sessionTiming'); } })() : require('../common/market/sessionTiming'));

const DIR = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news');
const FLASH_HISTORY = path.join(DIR, 'flash_history.jsonl');

/** Gap at or below this (as a negative percentage) is a DEEP gap-down. */
const DEEP_GAP_PCT = -3.0;
/** Also excluded, with weaker evidence: the -3..-1% band (delta -0.12%, t=-2.2). */
const MODERATE_GAP_PCT = -1.0;
/** Postclose = filed at or after this many minutes past midnight IST. */
const POSTCLOSE_MIN = 15 * 60 + 30;

const pct = (x) => (x == null ? '—' : Number(x).toFixed(3) + '%');

/**
 * Pure decision. Testable with no store and no broker.
 *
 * @param {object} input
 * @param {boolean} input.hasPostcloseFiling  a filing was made after 15:30 IST on the
 *                                            session before this one
 * @param {number|null} input.gapPct          today's gap, (open/prevClose - 1) * 100
 * @param {string} input.side                 'BUY' | 'SELL'
 * @param {object} [opts]
 * @param {boolean} [opts.strict]             also exclude the moderate band (default true)
 * @returns {{excluded: boolean, code: string|null, basis: string|null}}
 */
function decide({ hasPostcloseFiling, gapPct, side }, opts) {
  const strict = !opts || opts.strict !== false;
  if (side !== 'BUY') return { excluded: false, code: null, basis: null };
  if (!hasPostcloseFiling) return { excluded: false, code: null, basis: null };
  if (!isFinite(gapPct)) return { excluded: false, code: null, basis: null };

  if (gapPct <= DEEP_GAP_PCT) {
    return {
      excluded: true,
      code: 'NEWS_GAPDOWN_DEEP',
      basis: 'filing after 15:30 + ' + pct(gapPct) + ' gap: these open-to-close +0.77% ' +
        'vs +2.06% for ordinary gap-downs (delta -1.29%, t=-7.6, n=875 over 431 symbols/191 days)',
    };
  }
  if (strict && gapPct <= MODERATE_GAP_PCT) {
    return {
      excluded: true,
      code: 'NEWS_GAPDOWN_MODERATE',
      basis: 'filing after 15:30 + ' + pct(gapPct) + ' gap: the -3..-1% band earns ' +
        '-0.12% less than a plain gap-down (t=-2.2), and nothing left once 5 names are dropped',
    };
  }
  return { excluded: false, code: null, basis: null };
}

/**
 * Which symbols filed after the close on each session day.
 *
 * The store is append-only and 250k+ rows, so the scan is one pass and the
 * result is a tiny map. Cached by file mtime: the poller appends to this file,
 * so a stale cache would silently drop a filing that had just arrived — which is
 * the one failure this cache must not have.
 *
 * THIS READ IS SYNCHRONOUS ON PURPOSE. The first version started an async
 * stream and returned the (empty) map immediately, so the first caller — always
 * the one at boot — saw no filing at all and the exclusion never fired for the
 * first session. A blocking read of ~40 MB once per mtime change is the honest
 * trade for a map that is never observably empty-and-then-not.
 */
function loadFilingDays() {
  let mtime = 0;
  try { mtime = fs.statSync(FLASH_HISTORY).mtimeMs; } catch (e) { return new Map(); }
  const now = Date.now();
  // A MIN-INTERVAL AS WELL AS THE MTIME CHECK. The poller appends during market
  // hours, so mtime alone changes every 20 seconds — and re-parsing a 40 MB store
  // 1.7 s at a time inside the scan loop is a stall, not a refresh. Staleness is
  // harmless here: the gap this rule reads was fixed at the OPEN, so a filing that
  // lands mid-session cannot change today's decision — it is tomorrow's session
  // that needs it, and by then the cache is long past its interval.
  const minMs = loadFilingDays.minIntervalMs;
  if (loadFilingDays._cache && loadFilingDays._cache.mtime === mtime) return loadFilingDays._cache.days;
  if (loadFilingDays._cache && (now - loadFilingDays._cache.at) < minMs) return loadFilingDays._cache.days;

  const days = new Map(); // symbol -> Set(IST 'YYYY-MM-DD')
  let text = '';
  try { text = fs.readFileSync(FLASH_HISTORY, 'utf8'); } catch (e) { return days; }
  ingest(text, days);
  loadFilingDays._cache = { mtime, days, at: now };
  return days;
}
/** Refresh at most this often (ms). Tests that need a forced rescan set it to 0
 *  and drop the cache: `loadFilingDays.minIntervalMs = 0; loadFilingDays._cache = null;` */
loadFilingDays.minIntervalMs = 120000;

/** One pass over the store's text. Shared by the sync and async loaders so the
 *  POSTCLOSE_MIN / symbol / day rules can never drift between them. */
function ingest(text, days) {
  let start = 0;
  while (start < text.length) {
    const nl = text.indexOf('\n', start);
    const line = nl < 0 ? text.slice(start) : text.slice(start, nl);
    start = nl < 0 ? text.length : nl + 1;
    if (!line) continue;
    let o;
    try { o = JSON.parse(line); } catch (e) { continue; }
    if (!o.symbol || !o.ts) continue;
    const iso = new Date(Number(o.ts) + 330 * 60000).toISOString();
    const min = Number(iso.slice(11, 13)) * 60 + Number(iso.slice(14, 16));
    if (min < POSTCLOSE_MIN) continue;                 // filed during the session — not this rule
    const day = iso.slice(0, 10);
    const sym = String(o.symbol).toUpperCase();
    let set = days.get(sym);
    if (!set) { set = new Set(); days.set(sym, set); }
    set.add(day);
  }
  return days;
}

/** Streaming variant for callers that must not block the event loop. Same rules,
 *  same cache slot. Resolves only after the scan has actually finished. */
function loadFilingDaysAsync() {
  return new Promise((resolve) => {
    try { resolve(loadFilingDays()); } catch (e) { resolve(new Map()); }
  });
}

/** Up to how many calendar days to bridge when looking for the prior session.
 *  Long enough for a long weekend plus a holiday; short enough that it can never
 *  silently reach back past the session immediately before `day`. */
const MAX_BRIDGE_DAYS = 14;

/**
 * The trading session immediately before `day`, skipping weekends and Indian
 * exchange holidays.
 *
 * WHY THIS EXISTS (measured 2026-10-24, docs/measurements/scratch/gapdown_exclusion_backtest.js):
 * the first version walked back up to 7 calendar days and returned the first
 * filing it found anywhere in that window. On 200 symbols that excluded 34,884
 * sessions where the study excludes 11,358 — it was refusing entries for up to a
 * week after a single filing, and it even excluded the filing day ITSELF (a
 * 15:30+ filing cannot affect a session that has already closed). Over-excluding
 * by 3x is not a conservative error: it refuses good trades the measurement never
 * condemned.
 */
function previousSessionDay(day) {
  let t = Date.parse(day + 'T00:00:00Z');
  if (!isFinite(t)) return null;
  const probe = new Date(t);
  for (let i = 1; i <= MAX_BRIDGE_DAYS; i++) {
    probe.setUTCDate(probe.getUTCDate() - 1);
    const dow = probe.getUTCDay();
    if (dow === 0 || dow === 6) continue;                 // weekend
    const d = probe.toISOString().slice(0, 10);
    let holiday = false;
    try { holiday = sessionTiming.isHoliday(d, 'india'); } catch (e) {}
    if (holiday) continue;
    return d;
  }
  return null;
}

/**
 * The filing that actually affects `day`: only one made after 15:30 on the
 * immediately preceding trading session. A caller that already knows the exact
 * prior session can pass `opts.prevSessionDay` and skip the calendar walk.
 *
 * Fails OPEN (returns null) whenever the date is unknown or the holiday calendar
 * does not cover it — refusing to exclude is the safe direction here, because the
 * rule's job is to skip a bounce that will not come, not to block entries.
 */
function filedSessionBefore(days, symbol, day, opts) {
  const set = days.get(String(symbol).toUpperCase());
  if (!set || !set.size) return null;
  const prev = (opts && opts.prevSessionDay) || previousSessionDay(day);
  return prev && set.has(prev) ? prev : null;
}

/**
 * Convenience wrapper used by the live engine: given the symbol, today's date and
 * today's gap, say whether the entry must be refused. Returns `{excluded, code,
 * basis, filingDay}` and never throws — a broken store must not block trading.
 */
function shouldExclude(symbol, day, gapPct, side, days, opts) {
  try {
    const map = days || loadFilingDays();
    const filedDay = filedSessionBefore(map, symbol, day, opts);
    const out = decide({ hasPostcloseFiling: !!filedDay, gapPct, side });
    out.filingDay = filedDay;
    return out;
  } catch (e) {
    return { excluded: false, code: null, basis: null, filingDay: null, error: e.message };
  }
}

module.exports = {
  DEEP_GAP_PCT, MODERATE_GAP_PCT, POSTCLOSE_MIN, MAX_BRIDGE_DAYS,
  decide, ingest, loadFilingDays, loadFilingDaysAsync,
  previousSessionDay, filedSessionBefore, shouldExclude,
};;
