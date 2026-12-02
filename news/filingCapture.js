/**
 * common/news/filingCapture.js
 *
 * ARM TICK CAPTURE ON FILINGS — so the reaction to a filing is actually taped.
 *
 * PLAN OF RECORD: docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md (section 3.3, "the
 * measurement to take"). The measurement is what this file exists for; it is not
 * evidence for anything on its own.
 *
 * WHY THIS NEEDED BUILDING. The capture in strategies/orderflow/armCapture.js
 * subscribes a FIXED universe (board.okSymbols + priority list, capped at 500).
 * A filing that arrives for a name outside that universe produces a headline and
 * no tape — so the first minute of the reaction, which the audit measured as the
 * only part that matters (61-68% of the 5-minute move is inside minute one), is
 * lost and cannot be studied later. Ticks cannot be regenerated.
 *
 * WHAT IT DECIDES, and nothing else: given the rows the flash poll just appended,
 * which symbols deserve a subscription. The broker calls (token resolution and
 * the subscribe itself) stay in Server.js — exactly as armCapture.js keeps its
 * decision pure so it can be tested without a broker.
 *
 * THREE CONSTRAINTS THIS ENCODES, each of which has a cost if ignored:
 *
 *  1. SESSION QUOTA. Angel allows 1,000 token-mode subscriptions per WebSocket
 *     session. The base arming takes up to GB_TICK_CAPTURE_LIMIT (default 500),
 *     so the headroom for filing-triggered arms is real but FINITE. `maxArmed`
 *     bounds it; the caller passes the remaining headroom.
 *  2. NO RE-SUBSCRIBE. A symbol already armed (base universe, or armed by an
 *     earlier filing) must not be subscribed again — the SDK ignores duplicates
 *     but the call is not free, and the caller would log a phantom arm.
 *  3. MATERIALITY. Not every row deserves a subscription. A postclose filing
 *     cannot be traded until tomorrow's open, so arming it now buys tape for a
 *     session nobody is watching; the default `duringSessionOnly` drops those.
 */
'use strict';

/**
 * @param {object} input
 * @param {Array}  input.items        rows the flash poll just appended (need `.symbol`)
 * @param {Set}    [input.armed]      symbols already subscribed
 * @param {number} [input.maxArmed]   how many MORE subscriptions are available
 * @param {number} [input.maxPerPoll] cap per poll (a filing burst must not blow the quota)
 * @param {boolean}[input.duringSessionOnly] drop postclose filings (default true)
 * @param {number} [input.nowMinutes] minutes past midnight IST, for the session test
 * @returns {{symbols: string[], skipped: Array<{symbol: string, why: string}>, counts: object}}
 */
function chooseFilingSymbols(input) {
  const cfg = input || {};
  const items = Array.isArray(cfg.items) ? cfg.items : [];
  const armed = cfg.armed instanceof Set ? cfg.armed : new Set();
  const maxArmed = Number.isFinite(cfg.maxArmed) ? Math.max(0, cfg.maxArmed) : 0;
  const maxPerPoll = Number.isFinite(cfg.maxPerPoll) && cfg.maxPerPoll > 0 ? cfg.maxPerPoll : 25;
  const duringSessionOnly = cfg.duringSessionOnly !== false;

  const seen = new Set();          // dedupe WITHIN this poll
  const symbols = [];
  const skipped = [];
  let material = 0, alreadyArmed = 0, outOfSession = 0;

  for (const row of items) {
    const raw = row && row.symbol;
    const sym = String(raw == null ? '' : raw).replace(/-EQ$/i, '').trim().toUpperCase();
    if (!sym) { continue; }
    if (seen.has(sym)) continue;
    seen.add(sym);

    // MATERIALITY: postclose filings are for tomorrow. The caller supplies the
    // clock rather than this module reading it, so the rule stays testable.
    const minutes = Number.isFinite(cfg.nowMinutes) ? cfg.nowMinutes : null;
    if (duringSessionOnly && minutes != null && minutes >= (15 * 60 + 30)) {
      skipped.push({ symbol: sym, why: 'postclose filing — the reaction is tomorrow, not now' });
      outOfSession += 1;
      continue;
    }
    material += 1;

    if (armed.has(sym)) {
      skipped.push({ symbol: sym, why: 'already subscribed' });
      alreadyArmed += 1;
      continue;
    }
    if (symbols.length >= maxArmed) {
      skipped.push({ symbol: sym, why: 'no subscription headroom' });
      continue;
    }
    if (symbols.length >= maxPerPoll) {
      skipped.push({ symbol: sym, why: 'per-poll cap' });
      continue;
    }
    symbols.push(sym);
  }

  return {
    symbols,
    skipped,
    counts: {
      candidates: items.length,
      distinct: seen.size,
      material,
      alreadyArmed,
      outOfSession,
      armed: symbols.length,
      maxArmed,
      maxPerPoll,
    },
  };
}

/** Angel's documented session ceiling. Callers subtract the base arming from
 *  this to get the headroom they may spend on filings. */
const SESSION_SUBSCRIPTION_LIMIT = 1000;

module.exports = { chooseFilingSymbols, SESSION_SUBSCRIPTION_LIMIT };
