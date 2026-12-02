'use strict';

/**
 * strategy-core/dailyBars.js — fold bars into SESSIONS, one implementation.
 *
 * WHY THIS EXISTS. A daily strategy and an intraday one are fed the same thing: a
 * continuous bar array. The daily engine has to answer "what did the last 30
 * SESSIONS look like" without ever reading a bar from a session that has not
 * finished, because the session it is looking at is the one being decided.
 *
 * So the fold is streaming and it only ever COMPLETES a session when a bar from a
 * later date arrives. `completed()` therefore cannot contain today, and
 * `evaluateDaily()` is handed an array whose last element is always yesterday —
 * which is the whole point. Slicing a raw 1-minute array by date would be O(n) a
 * bar and, worse, would tempt a caller into including the forming session.
 *
 * IT ALSO WORKS ON DAILY INPUT. If the caller feeds one bar per date (as
 * backtest/dailySwing.js does), each bar closes its own session and the same code
 * produces the same array of sessions. One routine, two feeders.
 */

const ind = require('./indicators');
const { T } = ind;

/** How many completed sessions to keep. 320 covers EMA200 + 60-session RS + margin. */
const KEEP = 320;

function createDailyBars(keep = KEEP) {
  let day = null;
  let cur = null;
  const done = [];

  /** Fold one bar in. Returns true when this bar STARTED a new session. */
  function push(bar) {
    if (!bar) return false;
    const d = ind.dayOf(bar);
    if (d !== day) {
      if (cur) {
        done.push(cur);
        while (done.length > keep) done.shift();
      }
      day = d;
      cur = {
        date: d,
        open: bar[T.OPEN], high: bar[T.HIGH], low: bar[T.LOW],
        close: bar[T.CLOSE], volume: bar[T.VOLUME],
      };
      return true;
    }
    if (bar[T.HIGH] > cur.high) cur.high = bar[T.HIGH];
    if (bar[T.LOW] < cur.low) cur.low = bar[T.LOW];
    cur.close = bar[T.CLOSE];
    cur.volume += bar[T.VOLUME];
    return false;
  }

  return {
    push,
    /** Sessions that have FINISHED. The last one is the most recent completed day. */
    completed: () => done,
    /** The session currently forming, or null. Never handed to a gate. */
    forming: () => cur,
    reset() { day = null; cur = null; done.length = 0; },
  };
}

/** EMA over a series of numbers, seeded on the first value. Returns the last value. */
function ema(values, period) {
  if (!values.length) return null;
  const k = 2 / (period + 1);
  let v = values[0];
  for (let i = 1; i < values.length; i++) v = (values[i] - v) * k + v;
  return v;
}

/** True range of one SESSION object against the previous close. */
function sessionTR(s, prevClose) {
  if (prevClose == null) return s.high - s.low;
  return Math.max(s.high - s.low, Math.abs(s.high - prevClose), Math.abs(s.low - prevClose));
}

/** ATR over the last `period` sessions. Null when there is not enough history. */
function sessionAtr(sessions, period = 14) {
  if (!sessions || sessions.length < period + 1) return null;
  let sum = 0;
  for (let i = sessions.length - period; i < sessions.length; i++) {
    sum += sessionTR(sessions[i], sessions[i - 1].close);
  }
  return sum / period;
}

/**
 * ATR over `period` sessions that END BEFORE the last one — i.e. the reading a
 * coiling test wants, because the last session is the breakout being judged.
 */
function sessionAtrBefore(sessions, period) {
  if (!sessions || sessions.length < period + 1) return null;
  return sessionAtr(sessions.slice(0, sessions.length - 1), period);
}

/** Weekly closes from daily sessions: the last close of each ISO week. */
function weeklyCloses(sessions, weeks = 40) {
  const out = [];
  let week = null, last = null;
  for (const s of sessions) {
    const d = new Date(s.date + 'T00:00:00Z');
    if (isNaN(d)) continue;
    const monday = new Date(d.getTime() - ((d.getUTCDay() + 6) % 7) * 86400000);
    const key = monday.toISOString().slice(0, 10);
    if (key !== week) {
      if (last != null) out.push(last);
      week = key;
    }
    last = s.close;
  }
  if (last != null) out.push(last);
  return out.slice(-weeks);
}

/**
 * The index series AS OF a decision date — sessions stamped on or before it.
 *
 * THIS IS A LOOK-AHEAD GUARD, AND IT WAS A REAL BUG. An engine handed the full
 * index history must not read the index's LATEST session when deciding a date in
 * the past: that is tomorrow's close deciding yesterday's trade. Worse, it makes
 * the gate look like a filter when it is really a single bit of today's news —
 * if the index is below its EMA50 today, EVERY historical day is refused, which
 * is how a ported strategy measures zero trades over three years.
 *
 * Binary search on the date string; the series is ascending, one session a day.
 * Returns [] when the first session is already later than `date`.
 */
function indexThrough(indexSessions, date) {
  if (!Array.isArray(indexSessions) || !indexSessions.length) return [];
  let lo = 0, hi = indexSessions.length - 1, cut = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (indexSessions[mid].date <= date) { cut = mid; lo = mid + 1; } else hi = mid - 1;
  }
  return cut < 0 ? [] : indexSessions.slice(0, cut + 1);
}

module.exports = {
  KEEP, createDailyBars, ema, sessionAtr, sessionAtrBefore, weeklyCloses, sessionTR, indexThrough,
};
