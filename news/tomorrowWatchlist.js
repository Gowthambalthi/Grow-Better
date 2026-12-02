'use strict';

/**
 * news/tomorrowWatchlist.js — POST-CLOSE CATALYST WATCHLIST GENERATOR
 *
 * Runs after 15:30 IST (market close) each day.
 * Scans NSE & BSE filings posted between 15:30 IST on the source close date
 * and 09:15 IST on the next trading session (strictly bounded window).
 *
 * EMPIRICAL MEASUREMENT CAVEAT:
 *   Bare news entries without price confirmation have no statistical edge
 *   (system event study n=19,241, PF 0.89). These grades represent
 *   QUALITATIVE CATALYST LEANS for watchlist preparation. Traders must
 *   wait for 09:30 open structure (OR15 / VWAP) and respect filingExclusion.
 *
 * GRADES (5 classes):
 *   A_BUY   — RESULTS-BEAT / ORDER + BULLISH conf >= 80: Strong catalyst LONG lean
 *   A_SELL  — RESULTS-MISS / RISK  + BEARISH conf >= 80: Strong catalyst SHORT lean
 *   B_BUY   — CAPITAL / M&A / MGMT + BULLISH conf 65-79: Moderate LONG bias
 *   B_SELL  — BEARISH conf 65-79:                        Moderate SHORT bias
 *   C_WATCH — conf < 65 or NEUTRAL:                      Wait for price confirmation
 *
 * SETUP HINTS per grade:
 *   A_BUY   → ["Wait for Dip to VWAP (Anti-Chase)", "GS05 Dip-Scalp Long", "GS15 OR15 Breakout"]
 *   A_SELL  → ["GS15 OR15 Breakdown", "GS01 Micro Short"]
 *   B_BUY   → ["GS05 Dip-Scalp Long", "GS01 Micro Thrust"]
 *   B_SELL  → ["KI01 Liquidity Sweep Short", "GS01 Micro Short"]
 *   C_WATCH → ["Wait for Price Confirmation at 09:30"]
 *
 * Writes: data/news/tomorrow_watchlist.json
 */

const fs   = require('fs');
const path = require('path');

const flashNews = require('./flashNews');
const { predictCatalyst } = require('./preMarketCatalysts');
const filingExclusion = require('./filingExclusion');
const leanVerified = require('./leanVerified');
const sessionTiming = (() => {
  try { return require('../market/sessionTiming'); } catch (_) {
    try { return require('../common/market/sessionTiming'); } catch (_) { return null; }
  }
})();

const DATA_DIR = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news');
const OUT_FILE = path.join(DATA_DIR, 'tomorrow_watchlist.json');

/**
 * Computes the next active trading session date ('YYYY-MM-DD'),
 * rolling forward past weekends (Saturday, Sunday) and exchange holidays.
 * @param {string} fromDateStr — 'YYYY-MM-DD'
 * @returns {string} — 'YYYY-MM-DD'
 */
function getNextTradingSession(fromDateStr) {
  const d = new Date(fromDateStr + 'T00:00:00Z');
  d.setUTCDate(d.getUTCDate() + 1);
  while (
    d.getUTCDay() === 0 || // Sunday
    d.getUTCDay() === 6 || // Saturday
    (sessionTiming && typeof sessionTiming.isHoliday === 'function' && sessionTiming.isHoliday(d.toISOString().slice(0, 10), 'india'))
  ) {
    d.setUTCDate(d.getUTCDate() + 1);
  }
  return d.toISOString().slice(0, 10);
}

/**
 * Assigns a watchlist grade from materiality, prediction bias and confidence.
 *
 * EMPIRICAL MEASUREMENT GATING:
 * Checks leanVerified.summary().tradeable. Because the production walk-forward
 * replay (n=19,241 over 88 sessions) measured bare news entries at PF 0.89 (-0.081%/trade),
 * tradeable is false. Grades are explicitly labeled WATCH_LONG_UNVALIDATED / WATCH_SHORT_UNVALIDATED
 * to eliminate false conviction, with tradeable: false attached to every entry.
 *
 * PRECEDENCE RULES:
 * 1. Risk Veto Rule: Any severe RISK filing in the overnight window vetoes concurrent or subsequent
 *    bullish filings, neutralizing bias to NEUTRAL / C_WATCH.
 * 2. Materiality Filter: Tier A requires RESULTS or ORDER beat. Secondary catalysts get Tier B.
 * 3. Empirical Gate: While PF < 1.20 floor, grades are non-tradeable watch candidates only.
 *
 * @param {string} materiality
 * @param {string} bias        — 'BULLISH' | 'BEARISH' | 'NEUTRAL'
 * @param {number} confidence  — 0-100
 * @returns {{ grade: string, legacyGrade: string, catalystTier: string, tradeable: boolean, setupHints: string[], tacticalRule: string }}
 */
function grade(materiality, bias, confidence, histReaction = null) {
  const mat = String(materiality || '').toUpperCase();
  const conf = Number(confidence) || 50;

  const leanSummary = leanVerified && typeof leanVerified.summary === 'function' ? leanVerified.summary() : null;
  const isBoardTradeable = leanSummary ? leanSummary.tradeable === true : false;

  if (bias === 'BULLISH') {
    if (conf >= 80 && (mat === 'RESULTS' || mat === 'ORDER')) {
      const g = isBoardTradeable ? 'A_BUY' : 'WATCH_LONG_UNVALIDATED';
      return {
        grade: g,
        legacyGrade: 'A_BUY',
        catalystTier: 'A',
        tradeable: isBoardTradeable,
        setupHints: ['Wait for Dip to VWAP (Anti-Chase)', 'GS05 Dip-Scalp Long', 'GS15 OR15 Breakout'],
        tacticalRule: isBoardTradeable
          ? 'If opening gap >= +0.3%, DO NOT buy top (anti-chase rule). Wait for morning dip to VWAP. If opening gap <= -3.0%, filingExclusion rule triggers (CANCEL BUY).'
          : 'UNVALIDATED CATALYST: Bare news entries have PF 0.89 (losing system, n=19,241). Gated from automatic execution. Requires 09:30 price confirmation (OR15 breakout or VWAP support) and verification of opening gap.'
      };
    }
    if (conf >= 65) {
      const g = isBoardTradeable ? 'B_BUY' : 'WATCH_MODERATE_LONG';
      return {
        grade: g,
        legacyGrade: 'B_BUY',
        catalystTier: 'B',
        tradeable: isBoardTradeable,
        setupHints: ['GS05 Dip-Scalp Long', 'GS01 Micro Thrust'],
        tacticalRule: 'Wait for 09:30 open structure. Buy only on confirmed shallow dip retest on EMA9/VWAP.'
      };
    }
  }

  if (bias === 'BEARISH') {
    if (conf >= 80 && (mat === 'RISK' || mat === 'RESULTS')) {
      const g = isBoardTradeable ? 'A_SELL' : 'WATCH_SHORT_UNVALIDATED';
      return {
        grade: g,
        legacyGrade: 'A_SELL',
        catalystTier: 'A',
        tradeable: isBoardTradeable,
        setupHints: ['GS15 OR15 Breakdown', 'GS01 Micro Short'],
        tacticalRule: 'If gap-down, do NOT buy the dip. Look for 09:30 OR15 breakdown or short shallow bounce to VWAP.'
      };
    }
    if (conf >= 65) {
      const g = isBoardTradeable ? 'B_SELL' : 'WATCH_MODERATE_SHORT';
      return {
        grade: g,
        legacyGrade: 'B_SELL',
        catalystTier: 'B',
        tradeable: isBoardTradeable,
        setupHints: ['KI01 Liquidity Sweep Short', 'GS01 Micro Short'],
        tacticalRule: 'Bearish drift bias. Fade opening pop or enter on OR15 breakdown.'
      };
    }
  }

  return {
    grade: 'C_WATCH',
    legacyGrade: 'C_WATCH',
    catalystTier: 'C',
    tradeable: isBoardTradeable,
    setupHints: ['Wait for Price Confirmation at 09:30'],
    tacticalRule: 'Neutral catalyst. Wait for clear 15m volume and directional breakout.'
  };
}

/**
 * Determines the appropriate source close date for the watchlist.
 * Handles after-midnight runs (e.g. 00:30 IST): before 15:30 IST, the market
 * has not closed for the day, so the source session is the last completed close.
 * @param {string} [targetDateStr]
 * @param {Date} [dateObj=new Date()] — Instant to evaluate (defaults to current time).
 * @returns {string} — 'YYYY-MM-DD'
 */
function resolveSourceDate(targetDateStr, dateObj = new Date()) {
  if (targetDateStr) return targetDateStr;

  if (sessionTiming && typeof sessionTiming.lastMarketClose === 'function') {
    return sessionTiming.lastMarketClose(dateObj).date;
  }

  const nowMs = dateObj.getTime();
  const dNow = new Date(nowMs + 330 * 60000);
  const timeNum = dNow.getUTCHours() * 100 + dNow.getUTCMinutes();
  const probe = new Date(dNow.getTime());
  if (timeNum < 1530) probe.setUTCDate(probe.getUTCDate() - 1);
  while (probe.getUTCDay() === 0 || probe.getUTCDay() === 6) {
    probe.setUTCDate(probe.getUTCDate() - 1);
  }
  return probe.toISOString().slice(0, 10);
}

/**
 * Generates the tomorrow watchlist from post-close filings in a strictly bounded window.
 * Window: sourceDate 15:30:00 IST -> nextTradingSession 09:15:00 IST.
 * @param {string} [targetDateStr] — 'YYYY-MM-DD' IST date of close. Defaults to last market close.
 * @returns {{ date: string, sourceDate: string, window: Object, stocks: Array, generatedAt: string, count: number }}
 */
function generate(targetDateStr) {
  const sourceDate = resolveSourceDate(targetDateStr);
  const tomorrowDate = getNextTradingSession(sourceDate);

  // Strictly bounded time window:
  // Lower bound: sourceDate 15:30:00 IST (= 10:00:00 UTC)
  const [y, m, d] = sourceDate.split('-').map(Number);
  const windowStartMs = Date.UTC(y, m - 1, d, 10, 0, 0);

  // Upper bound: tomorrowDate 09:15:00 IST (= 03:45:00 UTC)
  const [ny, nm, nd] = tomorrowDate.split('-').map(Number);
  const windowEndMs = Date.UTC(ny, nm - 1, nd, 3, 45, 0);

  // Read all flash filings
  const allItems = flashNews.readAll();

  // Filter to non-routine filings strictly inside the overnight window
  const postClose = allItems.filter(it => {
    if (!it || !it.symbol) return false;
    const ts = Number(it.ts || it.firstSeenAt);
    const mat = String(it.materiality || '').toUpperCase();
    if (!isFinite(ts) || ts < windowStartMs || ts > windowEndMs) return false;
    if (mat === 'ROUTINE') return false;
    return true;
  });

  // Group all filings in the window by symbol
  const filingsBySymbol = new Map();
  for (const it of postClose) {
    const sym = String(it.symbol).toUpperCase().trim();
    if (!filingsBySymbol.has(sym)) filingsBySymbol.set(sym, []);
    filingsBySymbol.get(sym).push(it);
  }

  const stocks = [];
  for (const [sym, list] of filingsBySymbol) {
    // Sort chronologically ascending
    list.sort((a, b) => Number(a.ts || 0) - Number(b.ts || 0));

    // The latest filing is the primary disclosure that determines active state
    const latestFiling = list[list.length - 1];
    const mat = String(latestFiling.materiality || 'OTHER').toUpperCase();

    // Check if any filing in the overnight window was a severe RISK notice
    const hasRisk = list.some(f => String(f.materiality || '').toUpperCase() === 'RISK');

    // Run catalyst prediction
    let pred = predictCatalyst(latestFiling);

    // If a severe risk notice occurred in the window, prevent a bullish grade
    if (hasRisk && pred.bias === 'BULLISH') {
      pred = Object.assign({}, pred, {
        bias: 'NEUTRAL',
        confidence: 50,
        rationale: 'Conflict: Bullish filing superseded or clouded by concurrent RISK disclosure in same overnight window.'
      });
    }

    const gr = grade(mat, pred.bias, pred.confidence);
    const filingTimeIST = new Date(Number(latestFiling.ts) + 330 * 60000).toISOString().slice(11, 16);

    stocks.push({
      symbol: sym,
      grade: gr.grade,
      legacyGrade: gr.legacyGrade,
      catalystTier: gr.catalystTier,
      tradeable: gr.tradeable,
      bias: pred.bias,
      materiality: mat,
      kind: latestFiling.kind || '',
      historicalReaction: pred.historicalReaction || null,
      historicalVerdict: pred.historicalVerdict || (pred.historicalReaction ? pred.historicalReaction.verdict : null),
      internalModelScore: pred.confidence,
      scoreCaveat: 'Internal heuristic score (0-100); does NOT represent statistical win rate or execution edge.',
      setupHints: gr.setupHints,
      tacticalRule: gr.tacticalRule,
      rationale: pred.rationale || '',
      title: (latestFiling.title || '').slice(0, 140),
      filingTime: filingTimeIST,
      ts: Number(latestFiling.ts),
      filingsInWindow: list.length,
      hasConcurrentRisk: hasRisk,
      validationStatus: 'QUALITATIVE_CATALYST_LEAN',
      statisticallyValidated: false,
      empiricalCaveat: 'Bare news entries have no statistical edge (measured PF 0.89). Requires 09:30 OR15 breakout or VWAP support.'
    });
  }

  // Sort: Tier A first, then Tier B, then C; within tier by RECENCY DESCENDING (freshest filings first, NOT confidence)
  const GRADE_ORDER = {
    WATCH_LONG_UNVALIDATED: 0,
    WATCH_SHORT_UNVALIDATED: 1,
    WATCH_MODERATE_LONG: 2,
    WATCH_MODERATE_SHORT: 3,
    A_BUY: 0,
    A_SELL: 1,
    B_BUY: 2,
    B_SELL: 3,
    C_WATCH: 4
  };
  stocks.sort((a, b) => {
    const gDiff = (GRADE_ORDER[a.grade] ?? 9) - (GRADE_ORDER[b.grade] ?? 9);
    if (gDiff !== 0) return gDiff;
    return b.ts - a.ts; // Recency descending: freshest disclosures first
  });

  const nowIST = Date.now() + 330 * 60000;
  const generatedAt = new Date(nowIST).toISOString().replace('Z', '+05:30').slice(0, 19) + '+05:30';

  const watchlist = {
    date: tomorrowDate,           // Trading date these catalyst picks apply to
    sourceDate,                   // Market close date the news was filed after
    window: {
      fromIST: `${sourceDate} 15:30`,
      toIST: `${tomorrowDate} 09:15`,
      fromMs: windowStartMs,
      toMs: windowEndMs
    },
    generatedAt,
    count: stocks.length,
    stocks
  };

  if (!fs.existsSync(DATA_DIR)) fs.mkdirSync(DATA_DIR, { recursive: true });
  fs.writeFileSync(OUT_FILE, JSON.stringify(watchlist, null, 2), 'utf8');

  console.log(`[tomorrowWatchlist] Generated ${stocks.length} picks for session ${tomorrowDate} from ${postClose.length} filings (${sourceDate} 15:30 to ${tomorrowDate} 09:15)`);
  return watchlist;
}

/**
 * Reads the most recent tomorrow watchlist from disk.
 * @param {Object} [opts]
 * @param {boolean} [opts.validateSession=false] — If true, checks if watchlist matches active session.
 * @returns {Object|null}
 */
function read(opts = {}) {
  try {
    if (!fs.existsSync(OUT_FILE)) return null;
    const wl = JSON.parse(fs.readFileSync(OUT_FILE, 'utf8'));
    if (opts.validateSession && wl && wl.sourceDate) {
      const activeClose = resolveSourceDate();
      const expectedSession = getNextTradingSession(activeClose);
      if (wl.date !== expectedSession) {
        return Object.assign({}, wl, {
          isStale: true,
          activeSessionExpected: expectedSession,
          warning: `Watchlist is dated ${wl.date}, but active trading session is ${expectedSession}.`
        });
      }
    }
    return wl;
  } catch (_) {
    return null;
  }
}

/**
 * Returns the grade for a specific symbol from the watchlist with stale detection
 * and real-time gap-down exclusion enforcement.
 *
 * INSTITUTIONAL FAIL-CLOSED RULES:
 * 1. Stale Session: If watchlist date != expected active session, returns stale: true,
 *    tradeable: false, and deliberately OMITS grade so callers cannot see or act on stale grades.
 * 2. Missing Open Price at 09:30: For any LONG setup, caller MUST provide openPrice and prevClose.
 *    Missing pricing fails closed immediately to grade: 'REFUSE_BUY' (no bypass allowed).
 * 3. Gap-Down Exclusion: If openPrice and prevClose show gap <= -1.0% (moderate/deep),
 *    fails closed to 'REFUSE_BUY'.
 *
 * @param {string} symbol
 * @param {Object} [opts]
 * @param {string} [opts.expectedDate] — Target session date to enforce.
 * @param {boolean} [opts.ignoreDateCheck=false]
 * @param {boolean} [opts.throwOnStale=false] — If true, throws Error when stale.
 * @param {boolean} [opts.throwOnMissingPrice=false] — If true, throws Error when openPrice missing.
 * @param {number} [opts.openPrice] — Opening price at 09:15-09:30 for gap-down check.
 * @param {number} [opts.prevClose] — Previous close price for gap calculation.
 * @returns {Object|null}
 */
function getSymbolGrade(symbol, opts = {}) {
  const wl = read();
  if (!wl || !Array.isArray(wl.stocks)) return null;

  // Stale session validation: Fail-closed (omits 'grade' completely)
  const activeClose = resolveSourceDate();
  const expectedSession = opts.expectedDate || getNextTradingSession(activeClose);
  if (!opts.ignoreDateCheck && wl.date !== expectedSession) {
    if (opts.throwOnStale) {
      throw new Error(`Stale watchlist data. Generated for ${wl.date}, current session is ${expectedSession}.`);
    }
    return {
      stale: true,
      tradeable: false,
      symbol: String(symbol).toUpperCase().trim(),
      watchlistDate: wl.date,
      expectedDate: expectedSession,
      warning: `Stale watchlist data. Generated for ${wl.date}, current session is ${expectedSession}. Grade omitted to prevent execution.`
    };
  }

  const sym = String(symbol).toUpperCase().trim();
  const entry = wl.stocks.find(s => s.symbol === sym) || null;
  if (!entry) return null;

  // Real-time Gap-Down Exclusion check:
  // For any LONG lean, 09:30 consumer MUST verify opening price discovery.
  // There is NO allowPreOpen bypass: caller MUST provide openPrice & prevClose or fail closed.
  const isLong = entry.grade.includes('LONG') || entry.grade.includes('BUY') || (entry.legacyGrade && entry.legacyGrade.includes('BUY'));

  if (isLong) {
    const hasPrices = Number.isFinite(opts.openPrice) && Number.isFinite(opts.prevClose) && opts.prevClose > 0;
    if (!hasPrices) {
      if (opts.throwOnMissingPrice) {
        throw new Error(`Missing openPrice/prevClose for ${sym}. Required by 09:30 gap-down exclusion rule.`);
      }
      return Object.assign({}, entry, {
        originalGrade: entry.grade,
        grade: 'REFUSE_BUY',
        tradeable: false,
        excluded: true,
        exclusionCode: 'MISSING_OPEN_PRICE',
        tacticalRule: 'FAIL-CLOSED: Missing openPrice or prevClose. 09:30 gap-down exclusion cannot be evaluated. BUY entry strictly refused until opening price is supplied.'
      });
    }

    const gapPct = ((opts.openPrice - opts.prevClose) / opts.prevClose) * 100;
    const exclusion = filingExclusion.decide({
      hasPostcloseFiling: true,
      gapPct,
      side: 'BUY'
    }, opts);
    if (exclusion && exclusion.excluded) {
      return Object.assign({}, entry, {
        originalGrade: entry.grade,
        grade: 'REFUSE_BUY',
        tradeable: false,
        excluded: true,
        exclusionCode: exclusion.code,
        exclusionBasis: exclusion.basis,
        gapPct,
        tacticalRule: `REFUSED BY FILING EXCLUSION: Stock gapped down ${gapPct.toFixed(2)}% (${exclusion.code}). Research measured negative follow-through delta of -1.29% (t=-7.6). Do NOT buy the dip.`
      });
    }

    return Object.assign({}, entry, { gapPct });
  }

  return entry;
}

module.exports = {
  generate,
  read,
  getSymbolGrade,
  getNextTradingSession,
  resolveSourceDate,
  grade,
  OUT_FILE
};
