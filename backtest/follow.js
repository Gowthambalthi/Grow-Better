/**
 * backtest/follow.js — how a signal becomes a trade. FOUR RULES, AND NOTHING ELSE.
 *
 * This file exists on its own for one reason: the Terminal's plan audit shows
 * the code that actually ran, and it shows it by printing the LIVE function
 * (`follow.toString()`), not by quoting a copy kept in a document. A quoted copy
 * drifts; a printed function cannot. So the fill rules live in exactly one place,
 * the backtest imports them, and the audit prints them.
 *
 * THE FOUR RULES
 *
 *  1. NO LOOK-AHEAD. The engine was asked about bar i and could only read
 *     bars[0..i]. The signal is frozen at that bar's close.
 *
 *  2. THE FILL IS THE NEXT OPEN. Entry is bars[i+1].OPEN — the next price that
 *     could actually have been traded. Entering at bar i's own close would use a
 *     price the strategy had not finished seeing.
 *
 *  3. THE PLAN IS RE-DERIVED AGAINST THE FILL. A gap can open past the stop the
 *     engine computed from the previous close. When that happens the geometry
 *     inverts and a naive harness books +1R while calling it a STOP. So the plan
 *     is rebuilt from the ACTUAL fill, a fill that invalidates its own setup is
 *     REJECTED as FILL_INVERTED, and a STOP is ALWAYS exactly −1.00R — never
 *     inferred from the sign of an arithmetic result.
 *
 *  4. ONE TIE POLICY. If one bar's range holds both the stop and a target, the
 *     STOP filled first. Pessimistic, stated, and applied to every engine.
 *
 *  5. THE HOLD IS INTRADAY. The hold window stops at the end of the entry bar's
 *     own session. The corpus is ONE CONTINUOUS ARRAY across sessions, so without
 *     this rule a signal at 14:55 walks straight through the overnight gap into
 *     the next day's bars and books the gap as if the position had been held
 *     overnight — which the strategy never said it would do. See the note inside
 *     `follow()`.
 *
 * AND THE ENTRY WINDOW. The engines may only ENTER between 09:20 and 15:00 IST.
 * The window lives here, next to the rules, so the harness, the board's live
 * record and the audit all read ONE definition instead of three. A decision bar
 * at or before 09:20 is the opening range still forming; a decision bar after
 * 15:00 has no room left to resolve. INSIDE that window sit the MEASURED
 * BLOCKED WINDOWS (12:15-12:45 and 13:15-13:45 by default — see BLOCKED_WINDOWS
 * below for the data and the rule that chose exactly these two): minutes where
 * the recorded corpus loses money in both modes and both split halves, so a
 * signal stamped there is refused by the same `inEntryWindow()` everything
 * else asks. Bars in 15:00-15:30 may still RESOLVE a hold
 * that was entered inside the window.
 */
'use strict';

const planner = require('../strategy-core/tradePlanner');
const { T, dayOf } = require('../strategy-core/indicators');

/**
 * THE ENTRY WINDOW, in minutes of the IST trading day. Inclusive at both ends:
 * a signal bar stamped 09:20 is allowed, and so is one stamped 15:00.
 */
const fromMin = Number(process.env.GB_ENTRY_FROM_MINUTE) || (9 * 60 + 20);
const toMin = Number(process.env.GB_ENTRY_TO_MINUTE) || (15 * 60);
const ENTRY_WINDOW = { fromMinute: fromMin, toMinute: toMin };
const ENTRY_WINDOW_LABEL = `${Math.floor(fromMin / 60).toString().padStart(2, '0')}:${(fromMin % 60).toString().padStart(2, '0')}–${Math.floor(toMin / 60).toString().padStart(2, '0')}:${(toMin % 60).toString().padStart(2, '0')} IST`;

/**
 * THE MEASURED BLOCKED WINDOWS — minutes of the IST session where a NEW entry
 * is refused even though it is inside the entry window. Half-open [from, to).
 *
 * WHY THESE TWO, AND ONLY THESE TWO (2026-10-16 study,
 * docs/measurements/scratch/time_buckets_deep.js + time_buckets_report.js; report in
 * docs/measurements/scratch/time_buckets_2026-10-16.md). 30-minute buckets over the full recorded
 * corpus (480 symbols · 350 sessions · 920 trades, both engines, BOTH one-per-day
 * modes, cost 0.05% charged in R on both legs), then split odd/even sessions for
 * stability. A bucket is blocked only when it is net-negative in BOTH modes AND
 * negative in BOTH halves:
 *
 *   12:15-12:45  exp -0.491 / -0.491 (modes) · halves -0.657 / -0.247 · n=42
 *   13:15-13:45  exp -0.281 / -0.281 (modes) · halves -0.585 / -0.085 · n=23
 *
 * Every other bucket is kept, including the contested ones (11:15-11:45,
 * 12:45-13:15, 13:45-14:15): a gate is a strong claim and their split halves
 * flip sign, so the evidence does not support refusing them. The EXP010
 * direction-aware LONG block (12:30-13:45, strategies/orderflow/
 * liveMinuteEngine.js) is a SEPARATE, earlier measurement and is untouched — it
 * still decides the one window (12:45-13:15) where LONGs are negative but
 * SHORTs are positive (n=10, exp +0.422).
 *
 * OVERRIDE: GB_ENTRY_BLOCKED="HHMM-HHMM,HHMM-HHMM" replaces the list;
 * GB_ENTRY_BLOCKED="" disables blocking entirely (used by the bucket study to
 * SEE the minutes it is deciding about). Unset means the measured default.
 */
function parseBlocked(spec) {
  return String(spec).split(',').map((part) => {
    const m = /^(\d{3,4})\s*-\s*(\d{3,4})$/.exec(part.trim());
    if (!m) return null;
    const toMinOf = (s) => (s.length === 3 ? Number(s[0]) * 60 + Number(s.slice(1)) : Number(s.slice(0, 2)) * 60 + Number(s.slice(2)));
    const f = toMinOf(m[1]), t = toMinOf(m[2]);
    return f < t ? [f, t] : null;
  }).filter(Boolean);
}
const DEFAULT_BLOCKED = '1215-1245,1315-1345';
const BLOCKED_WINDOWS = process.env.GB_ENTRY_BLOCKED !== undefined
  ? parseBlocked(process.env.GB_ENTRY_BLOCKED)
  : parseBlocked(DEFAULT_BLOCKED);
const fmtHHMM = (m) => Math.floor(m / 60).toString().padStart(2, '0') + ':' + (m % 60).toString().padStart(2, '0');
const BLOCKED_WINDOWS_LABEL = BLOCKED_WINDOWS.map(([f, t]) => fmtHHMM(f) + '–' + fmtHHMM(t)).join(' · ');

/** Is minute-of-day `mins` inside a blocked window? Minutes, not stamps. */
function minuteInBlockedWindow(mins) {
  if (mins == null) return false;
  return BLOCKED_WINDOWS.some(([f, t]) => mins >= f && mins < t);
}

/** Minutes past midnight of a candle's own timestamp, or null if unparseable. */
function minuteOfDay(time) {
  const s = String(time);
  const hh = Number(s.slice(11, 13));
  const mm = Number(s.slice(14, 16));
  if (!isFinite(hh) || !isFinite(mm) || s.length < 16) return null;
  return hh * 60 + mm;
}

/**
 * Is `time` stamped inside a blocked window? An unparseable stamp is NOT
 * blocked (see inEntryWindow for why unparseable passes).
 */
function inBlockedWindow(time) {
  const m = minuteOfDay(time);
  if (m == null) return false;
  return minuteInBlockedWindow(m);
}

/**
 * May an engine ENTER on a decision bar stamped `time`? An unparseable stamp is
 * allowed through rather than silently vetoed — a gate that refuses on a
 * formatting error would be a gate that lies about why it refused.
 *
 * Inside the entry window AND not inside a measured blocked window: the two
 * conditions are one question (may we enter HERE?) answered in one place, so
 * the harness, the board and the live journal cannot drift apart on it.
 */
function inEntryWindow(time) {
  const m = minuteOfDay(time);
  if (m == null) return true;
  if (m < ENTRY_WINDOW.fromMinute || m > ENTRY_WINDOW.toMinute) return false;
  return !minuteInBlockedWindow(m);
}

/** The price that proves the setup wrong, whichever shape the engine emitted. */
function invalidationOf(signal) {
  if (signal.invalidationForFill != null) return signal.invalidationForFill;
  if (signal.invalidation != null) return signal.invalidation;
  const sd = signal.setupData || {};
  if (sd.sweepExtreme != null) return sd.sweepExtreme;
  if (sd.invalidation != null) return sd.invalidation;
  return signal.stop;
}

/**
 * Follow one signal forward on CLOSED bars. Returns a trade, null, or
 * `{ rejected: REASON }` — the last case is a signal the fill itself killed.
 */
function follow(bars, signal, maxHoldBars) {
  const side = signal.side;
  const entryIndex = signal.barIndex + 1;                  // rule 2
  const bar = bars[entryIndex];
  if (!bar) return null;
  const entry = bar[T.OPEN];
  if (entry == null) return null;

  const invalidation = invalidationOf(signal);
  if (invalidation == null) return { rejected: 'NO_INVALIDATION' };

  // rule 3: the fill must still leave the setup valid
  if (side === 'LONG' && entry <= invalidation) return { rejected: 'FILL_INVERTED' };
  if (side === 'SHORT' && entry >= invalidation) return { rejected: 'FILL_INVERTED' };

  // The re-derived plan must use the SAME thresholds the engine planned with.
  // Re-deriving under the shared defaults would quietly re-tighten an engine's
  // own extension gate at the moment of the fill (Order Flow widens it, see
  // strategies/orderFlow.js) and veto trades the engine legitimately took.
  const plannerCfg = (signal.config && signal.config.planner) || {};
  const re = planner.plan({
    side, entry, invalidation,
    targets: signal.targetCandidates || [],
    market: signal.market || {},
    config: plannerCfg,
  });
  if (!re.ok) return { rejected: 'REFILL_' + re.gate };

  const stop = re.plan.stop, t1 = re.plan.t1, t2 = re.plan.t2, rr1 = re.plan.rr1;
  const risk = Math.abs(entry - stop);
  if (!risk) return null;
  const dir = side === 'LONG' ? 1 : -1;
  const rOf = (price) => ((price - entry) * dir) / risk;

  const out = (outcome, r, i, exitReason) => ({
    outcome, r, barsHeld: i - entryIndex, entry, stop, t1, t2, rr1, risk,
    riskPct: (risk / entry) * 100,
    exitReason: exitReason || outcome,
    sessionEnded: exitReason === 'SESSION_END',
  });

  // rule 5: the hold cannot outlive the session the entry bar belongs to.
  const entryDay = dayOf(bar);
  const end = Math.min(bars.length, entryIndex + maxHoldBars);
  for (let i = entryIndex; i < end; i++) {
    const b = bars[i];
    if (dayOf(b) !== entryDay) {
      // The next session has started: close the hold at the last bar of the
      // entry session, marked flat at that bar's close. Without this the loop
      // would read the overnight gap as if the stop/target had been live.
      const lastIdx = Math.max(entryIndex, i - 1);
      return out('EXPIRED', rOf(bars[lastIdx][T.CLOSE]), lastIdx, 'SESSION_END');
    }
    const hitStop = side === 'LONG' ? b[T.LOW] <= stop : b[T.HIGH] >= stop;
    const hitT1 = t1 != null && (side === 'LONG' ? b[T.HIGH] >= t1 : b[T.LOW] <= t1);
    const hitT2 = t2 != null && (side === 'LONG' ? b[T.HIGH] >= t2 : b[T.LOW] <= t2);
    if (hitStop) return out('STOP', -1, i, 'STOP');   // rule 4, and always exactly −1R
    if (hitT2) return out('T2', rOf(t2), i, 'T2');
    if (hitT1) return out('T1', rOf(t1), i, 'T1');
  }
  const lastIdx = Math.max(entryIndex, end - 1);
  return out('EXPIRED', rOf(bars[lastIdx][T.CLOSE]), lastIdx, 'MAX_HOLD');
}

module.exports = {
  follow, invalidationOf,
  ENTRY_WINDOW, ENTRY_WINDOW_LABEL, minuteOfDay, inEntryWindow,
  BLOCKED_WINDOWS, BLOCKED_WINDOWS_LABEL, minuteInBlockedWindow, inBlockedWindow,
};
