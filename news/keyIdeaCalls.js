/**
 * common/news/keyIdeaCalls.js
 *
 * THE KEY IDEA'S OUTPUT. Until now the pieces existed but nothing consumed them:
 * the filing store recorded headlines, `filingCapture` armed tape, and
 * `filingExclusion` refused entries — all silently, into a console log. Nothing
 * ever said, in one place, "this name filed after the close, gapped X % today, and
 * here is the call and its basis".
 *
 * PLAN OF RECORD: docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md
 *
 * WHAT A CALL IS, AND IS NOT.
 *
 *   AVOID  the exclusion fired: a BUY is refused. Firm — delta -1.29 % (t=-7.6),
 *          and as a rule +0.199 %/trade expectancy and PF 1.55 -> 1.97.
 *
 *   CLEAR  the name filed but the gap is not deep enough for the rule. This is NOT
 *          a buy recommendation; it only says no exclusion applies today. The
 *          research found no news entry edge (ORDER drifts +0.10 % gross against a
 *          0.082 % round trip), so a CLEAR row must never be dressed as a signal.
 *
 *   NO_QUOTE  filed, but the quote feed did not answer. Recorded rather than
 *          dropped: a missing quote is a fact about the feed, not a clean bill.
 *
 * This module is read-only with respect to trading. It never places an order.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const filingExclusion = require('./filingExclusion');

const DIR = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news');
const FILE = path.join(DIR, 'keyidea_calls.json');

/** Where the book is written. Tests point this at a temp file so they never
 *  clobber the live book; production leaves it alone. */
let outFile = FILE;
function setOutputFile(p) {
  outFile = p || FILE;
}

const KIND = { AVOID: 'AVOID', CLEAR: 'CLEAR', NO_QUOTE: 'NO_QUOTE' };

/** Symbols that filed after 15:30 on the session before `day`. */
function filedBefore(day, days) {
  const out = [];
  for (const [symbol] of (days || new Map())) {
    const filedDay = filingExclusion.filedSessionBefore(days, symbol, day);
    if (filedDay) out.push({ symbol, filedDay });
  }
  return out.sort((a, b) => a.symbol.localeCompare(b.symbol));
}

/**
 * Join the filing book to today's quotes and produce the calls.
 *
 * @param {object} input
 * @param {string} input.day        IST 'YYYY-MM-DD' of the session being scored
 * @param {Map}    input.days       symbol -> Set(filing IST dates), from loadFilingDays()
 * @param {object} input.quotes     symbol -> { open, close, ltp, changePct }
 * @param {boolean} [input.strict]  also apply the moderate (-3..-1 %) band
 */
function buildCalls({ day, days, quotes, strict = true }) {
  const calls = [];
  for (const { symbol, filedDay } of filedBefore(day, days)) {
    const q = quotes ? quotes[symbol] : null;
    const open = q && isFinite(q.open) && q.open > 0 ? Number(q.open) : null;
    const prevClose = q && isFinite(q.close) && q.close > 0 ? Number(q.close) : null;

    if (open == null || prevClose == null) {
      calls.push({
        symbol, kind: KIND.NO_QUOTE, filedDay, gapPct: null,
        code: null, basis: 'filed after the close, but no usable quote (open/previous close missing)',
        open: null, prevClose: null, ltp: q && q.ltp != null ? Number(q.ltp) : null,
        reactionPct: null,
      });
      continue;
    }

    const gapPct = +(((open / prevClose) - 1) * 100).toFixed(3);
    const verdict = filingExclusion.decide({ hasPostcloseFiling: true, gapPct, side: 'BUY' }, { strict });
    const ltp = q.ltp != null ? Number(q.ltp) : null;

    calls.push({
      symbol,
      kind: verdict.excluded ? KIND.AVOID : KIND.CLEAR,
      filedDay,
      gapPct,
      code: verdict.code,
      basis: verdict.excluded
        ? verdict.basis
        : 'filed after the close but the gap is not deep enough for the rule — no exclusion applies,'
          + ' and this is not a buy signal',
      open,
      prevClose,
      ltp,
      // How the market has taken it since the open. Descriptive only.
      reactionPct: ltp != null && open > 0 ? +(((ltp / open) - 1) * 100).toFixed(3) : null,
    });
  }
  return calls;
}

/** Persist one session's calls. Best-effort: a write failure must not break a request. */
function record(day, calls, extra) {
  const payload = Object.assign({
    generatedAt: new Date().toISOString(),
    day,
    count: calls.length,
    avoids: calls.filter((c) => c.kind === KIND.AVOID).length,
    clears: calls.filter((c) => c.kind === KIND.CLEAR).length,
    noQuote: calls.filter((c) => c.kind === KIND.NO_QUOTE).length,
    calls,
    note: 'AVOID refuses a BUY (measured). CLEAR is not a signal — the research found no news entry edge.',
  }, extra || {});
  try {
    fs.mkdirSync(path.dirname(outFile), { recursive: true });
    fs.writeFileSync(outFile, JSON.stringify(payload, null, 2));
  } catch (e) {
    payload.writeError = e.message;
  }
  return payload;
}

function read() {
  try {
    return JSON.parse(fs.readFileSync(outFile, 'utf8'));
  } catch (e) {
    return { available: false, note: 'no call book yet — GET /api/news/calls builds one from the live quotes' };
  }
}

/**
 * Quote batch size. The REST FULL endpoint documents 50 tokens per request and
 * 1 request/second; staying at 45 leaves headroom for the instrument master's
 * occasional duplicate. A single large POST is rejected, and a rejected quote is
 * worse than a slow one because it turns every row into NO_QUOTE — which reads
 * like a clean bill of health.
 */
const BATCH = 45;
const BATCH_PAUSE_MS = 1100;

/**
 * The live path: find the filed names, quote them, build and record the book.
 *
 * `fetchQuotes` and `sleep` are injected so this whole path — including the
 * batching and the error handling — is testable without a broker session. The
 * route below is then a thin wrapper, which is the only reason it can be trusted
 * not to have quietly diverged from what the tests cover.
 */
async function collectLive(opts = {}) {
  const day = opts.day;
  const fetchQuotes = opts.fetchQuotes
    || (require.main ? (() => { try { return require('../market/liveQuoteEngine'); } catch (_) { return require('../common/market/liveQuoteEngine'); } })() : require('../common/market/liveQuoteEngine')).fetchStockQuotes;
  const nap = opts.sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  const cap = opts.all ? 2000 : Math.min(Math.max(Number(opts.limit) || 300, 1), 2000);

  const daysMap = opts.days || filingExclusion.loadFilingDays();
  const filed = filedBefore(day, daysMap);
  const wanted = filed.slice(0, cap).map((f) => f.symbol);

  const quotes = {};
  const errors = [];
  for (let i = 0; i < wanted.length; i += BATCH) {
    const chunk = wanted.slice(i, i + BATCH);
    try {
      const got = await fetchQuotes(chunk);
      if (got && typeof got === 'object') Object.assign(quotes, got);
    } catch (e) {
      errors.push('batch ' + (i / BATCH + 1) + ': ' + e.message);
    }
    if (i + BATCH < wanted.length) await nap(BATCH_PAUSE_MS);
  }

  return record(day, buildCalls({ day, days: daysMap, quotes, strict: opts.strict !== false }), {
    filedCount: filed.length,
    quotedCount: Object.keys(quotes).length,
    truncated: filed.length > wanted.length,
    quoteErrors: errors.slice(0, 5),
    note: 'AVOID refuses a BUY (measured, t=-7.6). CLEAR is not a signal — the research found no news entry edge.',
  });
}

module.exports = {
  KIND, filedBefore, buildCalls, collectLive, record, read, setOutputFile,
  BATCH, BATCH_PAUSE_MS, FILE,
};
