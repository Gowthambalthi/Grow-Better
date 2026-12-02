/**
 * backtest/intradayStrategies.js — NEW INTRADAY STRATEGY LIBRARY + BACKTESTER.
 *
 * Implements the listed setups over the recorded 1-minute corpus, derives 3m/5m/15m/60m
 * candles locally, and measures each one with honest, gate-compliant checks.
 *
 * FRAMEWORK-COMPLIANT SESSION ACCESS (the important change). Session selection is a GATE
 * decision, never a harness decision. This file now REQUIRES an authorized-session
 * manifest produced by docs/measurements/research/framework/authorize.py (a DataGate calendar):
 *
 *     python docs/measurements/research/framework/authorize.py --stage=learning --resolution=1m
 *
 * The manifest is fingerprinted; a hand-edited or stale manifest is rejected. The harness
 * reconstructs its candidate sessions ONLY from manifest.sessions and additionally enforces
 * the stage contract itself (every session inside manifest.period, none inside
 * manifest.sealed unless stage === 'final'). It cannot read VALIDATION/FINAL dates even
 * though the corpus physically contains them.
 *
 * The previous version picked "every session with >=800 symbols", which on this corpus is
 * exactly the FINAL month — so a LEARNING sweep was silently reading burned test data.
 *
 * EXECUTION REALISM.
 *   * POSITION STATE: one position per symbol at a time. A signal while a position is open
 *     is skipped (counted as `blocked_open`); after an exit the symbol is blocked for
 *     COOLDOWN_BARS one-minute bars (counted as `blocked_cooldown`). Trades are therefore
 *     NON-OVERLAPPING per symbol.
 *   * PORTFOLIO LAYER: trades are collected first, then replayed chronologically through a
 *     capital-limited portfolio (MAX_CONCURRENT positions, equal notional, capital cap) so
 *     `portfolio` figures are account P&L, not the sum of trade percentages.
 *   * CLUSTERING: expectancy is reported per session, per symbol-session, and per regime
 *     (session-level daily mean/median + a session bootstrap CI), because thousands of
 *     trades sharing one day and symbol are NOT independent observations.
 *
 * READ-ONLY on the corpus. Writes data/terminal/intraday_strategy_report.json.
 * A subset run (--symbols=N) writes data/terminal/intraday_strategy_report_<N>symbols.json
 * instead, so it can never clobber the full-corpus artifact; --out=PATH overrides both.
 *
 *   node backtest/intradayStrategies.js --manifest=docs/measurements/research/framework/manifests/learning_1m.json
 *     [--costs=0.03,0.07,0.10] [--primary=0.07] [--symbols=N] [--cooldown=15] [--concurrent=20]
 *     [--out=PATH]
 */
'use strict';

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');

const ROOT = path.resolve(__dirname, '..');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');
// The authorization manifest now lives in the frozen archive (it was moved out of research/ in
// the 2026-10-27 cleanup — see docs/measurements/README.md).
const DEFAULT_MANIFEST = path.join(ROOT, 'docs', 'measurements', 'research', 'framework', 'manifests', 'learning_1m.json');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const COSTS = (arg('costs', '0.03,0.07,0.10')).split(',').map(Number); // percent round-trip
const PRIMARY_COST = Number(arg('primary', 0.07));
const MANIFEST_PATH = arg('manifest', DEFAULT_MANIFEST);
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
// A subset run must NEVER clobber the full-corpus artifact: --symbols=N writes to a
// suffixed file unless --out explicitly names the destination.
const OUT_ARG = arg('out', '');
const OUT = OUT_ARG
  ? path.resolve(ROOT, OUT_ARG)
  : (MAX_SYMBOLS
    ? path.join(ROOT, 'data', 'terminal', 'intraday_strategy_report_' + MAX_SYMBOLS + 'symbols.json')
    : path.join(ROOT, 'data', 'terminal', 'intraday_strategy_report.json'));
const COOLDOWN_BARS = Number(arg('cooldown', 15)) || 0;
const MAX_CONCURRENT = Number(arg('concurrent', 20)) || 20;
const CAPITAL_UNITS = 100;                       // account = 100 units; each position = capital/MAX_CONCURRENT
const MIN_TRADES = 200;
const MIN_VALIDATION_PF = 1.30;                  // the user's gate (PF >= 1.30 on unseen data)

// ------------------------------------------------------------------ manifest gate
function fingerprintOf(m) {
  return crypto.createHash('sha256').update([
    m.stage, m.resolution, m.period.start, m.period.end,
    m.sealed.start, m.sealed.end, (m.sessions || []).join(','),
  ].join('\n'), 'utf8').digest('hex');
}

/** Load + verify the authorized-session manifest. Throws (never silently continues) on any
 *  missing/tampered/inconsistent manifest, or on a session that violates the stage contract. */
function loadManifest(p) {
  if (!fs.existsSync(p)) {
    throw new Error('authorized-session manifest missing: ' + p +
      ' — generate it with `python docs/measurements/research/framework/authorize.py --stage=learning --resolution=1m`');
  }
  const m = JSON.parse(fs.readFileSync(p, 'utf8'));
  for (const k of ['stage', 'resolution', 'period', 'sealed', 'sessions', 'fingerprint']) {
    if (!(k in m)) throw new Error('manifest ' + p + ' is missing field ' + k);
  }
  if (m.fingerprint !== fingerprintOf(m)) {
    throw new Error('manifest fingerprint mismatch (tampered or stale): ' + p);
  }
  // Independent stage guard on the Node side — do not trust the manifest's own generator.
  // The SEALED rule is checked before the period rule: a sealed session is the graver
  // violation and its diagnostic should say so even when it is also out of period.
  for (const d of m.sessions) {
    if (m.stage !== 'final' && m.sealed.start <= d && d <= m.sealed.end) {
      throw new Error('manifest session ' + d + ' is SEALED; stage ' + m.stage + ' may not read it');
    }
    if (!(m.period.start <= d && d <= m.period.end)) {
      throw new Error('manifest session ' + d + ' is outside the ' + m.stage + ' period ' +
        m.period.start + '..' + m.period.end);
    }
  }
  return m;
}

/** Keep only candidates that the manifest authorizes. Candidates may come from anywhere
 *  (a scan, coverage.json, a random date) — only manifest membership survives. */
function authorizedFilter(candidates, manifest) {
  const keep = new Set(manifest.sessions);
  return candidates.filter((d) => keep.has(d));
}

// ------------------------------------------------------------------ helpers
/**
 * THE MEASUREMENT WINDOW: `warmup` sessions of CONTEXT before the first authorized
 * session, and a HARD STOP at the last one.
 *
 * Hoisted out of main() and given explicit arguments so it can be TESTED and
 * DIFFED — it is the one piece of this harness that the trade-level parity check
 * does not cover (that runs on full bars), and a port of the window that is off by
 * a session produces a different-looking answer while every individual trade is
 * still correct. That is exactly how a 2-trade divergence in one strategy appears.
 */
function sliceFor(bars, firstKept, lastKept, warmup) {
  const W = (warmup == null) ? 6 : warmup;
  let startIdx = -1, prev = null;
  for (let i = 0; i < bars.length; i++) {
    const d = dayOf(bars[i][0]);
    if (d !== prev) {
      prev = d;
      if (d === firstKept) { startIdx = i; break; }
    }
  }
  // NO AUTHORIZED SESSION IN THIS SYMBOL'S HISTORY means there is nothing to measure.
  // This used to leave startIdx at 0 and run the strategies over the ENTIRE file, then
  // drop every trade afterwards (`keep.has(t.day)`) — results were unaffected, but bars
  // from out-of-window dates were handed to a strategy and its signal counters were
  // summed into `density`, which is a computed-then-discarded leak the harness claims
  // not to have. A symbol that cannot contribute gets an empty window instead.
  if (startIdx < 0) return [];
  // walk back W sessions from the first kept session
  let back = 0, cur = null, cut = startIdx;
  for (let i = startIdx - 1; i >= 0; i--) {
    const d = dayOf(bars[i][0]);
    if (d !== cur) { if (back >= W) break; cur = d; back++; }
    cut = i;
  }
  // END the window at the LAST authorized session. Bars after it (VALIDATION / FINAL /
  // SEALED) are never handed to a strategy, not merely computed-then-discarded: the
  // harness must not touch them at all for the no-leak claim to be true. `startIdx >= 0`
  // is guaranteed by the early return above.
  let end = bars.length;
  for (let i = startIdx; i < bars.length; i++) {
    if (dayOf(bars[i][0]) > lastKept) { end = i; break; }
  }
  return bars.slice(cut > 0 ? cut : 0, end);
}

const dayOf = (t) => String(t).slice(0, 10);
const minuteOf = (t) => { const p = String(t).slice(11, 16).split(':'); return (+p[0]) * 60 + (+p[1]); };

function readSymbol(file) {
  try {
    const j = JSON.parse(fs.readFileSync(file, 'utf8'));
    if (!j || !Array.isArray(j.candles)) return null;
    const bars = [];
    for (const c of j.candles) {
      const o = +c[1], h = +c[2], l = +c[3], cl = +c[4], v = +c[5];
      if (!(cl > 0)) continue;
      bars.push([String(c[0]), o, h, l, cl, v]);
    }
    return { symbol: j.symbol || path.basename(file, '.json'), bars };
  } catch (_) { return null; }
}

/** Aggregate 1m bars into N-minute candles, per day (so no cross-session leakage). */
function aggregate(bars, minutes) {
  const out = [];
  let cur = null;
  for (const b of bars) {
    const d = dayOf(b[0]); const m = minuteOf(b[0]);
    const bucket = Math.floor((m - 555) / minutes);
    const key = d + '#' + bucket;
    if (!cur || cur.key !== key) {
      if (cur) out.push(cur.bar);
      cur = { key, bar: [b[0], b[1], b[2], b[3], b[4], b[5]] };
    } else {
      cur.bar[2] = Math.max(cur.bar[2], b[2]);
      cur.bar[3] = Math.min(cur.bar[3], b[3]);
      cur.bar[4] = b[4];
      cur.bar[5] += b[5];
    }
  }
  if (cur) out.push(cur.bar);
  return out;
}

function ema(vals, period) {
  const k = 2 / (period + 1); const out = []; let prev = null;
  for (let i = 0; i < vals.length; i++) { prev = prev == null ? vals[i] : vals[i] * k + prev * (1 - k); out.push(prev); }
  return out;
}
function sma(vals, period) {
  const out = []; let s = 0;
  for (let i = 0; i < vals.length; i++) { s += vals[i]; if (i >= period) s -= vals[i - period]; out.push(i >= period - 1 ? s / period : null); }
  return out;
}
function rsi(vals, period = 14) {
  const out = new Array(vals.length).fill(null);
  let g = 0, l = 0;
  for (let i = 1; i < vals.length; i++) {
    const ch = vals[i] - vals[i - 1];
    const up = Math.max(0, ch), dn = Math.max(0, -ch);
    if (i <= period) { g += up; l += dn; if (i === period) { g /= period; l /= period; out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l); } }
    else { g = (g * (period - 1) + up) / period; l = (l * (period - 1) + dn) / period; out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l); }
  }
  return out;
}
function atr(bars, period = 14) {
  const tr = [], out = new Array(bars.length).fill(null); let prev = null;
  for (let i = 0; i < bars.length; i++) {
    const b = bars[i];
    const t = prev == null ? b[2] - b[3] : Math.max(b[2] - b[3], Math.abs(b[2] - prev), Math.abs(b[3] - prev));
    tr.push(t); prev = b[4];
    if (i === period - 1) out[i] = tr.slice(0, period).reduce((a, c) => a + c, 0) / period;
    else if (i >= period) out[i] = (out[i - 1] * (period - 1) + t) / period;
  }
  return out;
}
function adx(bars, period = 14) {
  const n = bars.length; const out = new Array(n).fill(null);
  if (n < period * 2) return out;
  let trS = 0, dpS = 0, dmS = 0; let prev = bars[0];
  const dxs = [];
  for (let i = 1; i < n; i++) {
    const b = bars[i];
    const up = b[2] - prev[2], dn = prev[3] - b[3];
    const dp = (up > dn && up > 0) ? up : 0, dm = (dn > up && dn > 0) ? dn : 0;
    const tr = Math.max(b[2] - b[3], Math.abs(b[2] - prev[4]), Math.abs(b[3] - prev[4]));
    trS = trS * (period - 1) / period + tr;
    dpS = dpS * (period - 1) / period + dp;
    dmS = dmS * (period - 1) / period + dm;
    if (i >= period) {
      const dip = trS ? 100 * dpS / trS : 0, dim = trS ? 100 * dmS / trS : 0;
      const dx = (dip + dim) ? 100 * Math.abs(dip - dim) / (dip + dim) : 0;
      dxs.push(dx); if (dxs.length > period) dxs.shift();
      out[i] = dxs.reduce((a, c) => a + c, 0) / dxs.length;
    }
    prev = b;
  }
  return out;
}

/**
 * Roll a strategy over one symbol's bars with POSITION STATE, and return non-overlapping
 * trades. One position per symbol at a time: a signal whose entry bar falls while a prior
 * trade is still open is skipped (`blocked_open`); after an exit the symbol is blocked for
 * COOLDOWN_BARS one-minute bars (`blocked_cooldown`). Both counters are returned on the
 * trades array (.stats) so density can be audited, not hidden.
 */
function runStrategy(def, symbol, bars, day, opts) {
  const trades = [];
  const stats = { signals: 0, blocked_open: 0, blocked_cooldown: 0 };
  const ctx = Object.assign({ vwap: vwapSeries(bars) }, def.prepare(bars, opts));
  let stateDay = null, openUntil = -1, cooldownUntil = -1;
  for (let i = def.minIndex; i < bars.length - 1; i++) {
    let sig = null;
    try { sig = def.signal(bars, i, ctx, opts); } catch (_) { sig = null; }
    if (!sig) continue;
    stats.signals++;
    const entryIdx = i + 1;
    const entryBar = bars[entryIdx];             // next 1m open, never the signal bar
    const entry = entryBar[1];
    if (!(entry > 0)) continue;
    const entryDay = dayOf(entryBar[0]);
    // positions never cross a session, so position state resets at the first bar of a day
    if (entryDay !== stateDay) { stateDay = entryDay; openUntil = -1; cooldownUntil = -1; }
    if (entryIdx <= openUntil) { stats.blocked_open++; continue; }
    if (entryIdx <= cooldownUntil) { stats.blocked_cooldown++; continue; }
    const out = def.resolve(bars, entryIdx, entry, sig, ctx);
    if (!out) continue;
    // THE SESSION IS THE BOUNDARY. resolve() may look ahead, but an intraday setup
    // must not ride into the next session; a hold that outlives its session is cut
    // at that session's last close.
    let dayEnd = entryIdx;
    while (dayEnd + 1 < bars.length && dayOf(bars[dayEnd + 1][0]) === entryDay) dayEnd++;
    let exitIdx = entryIdx + out.bars - 1;
    let exit = out.exit, reason = out.reason, held = out.bars;
    if (exitIdx > dayEnd) { exitIdx = dayEnd; exit = bars[dayEnd][4]; held = dayEnd - entryIdx + 1; reason = 'SESSION_END'; }
    if (!(exit > 0)) continue;
    const grossPct = sig.side === 'LONG' ? (exit / entry - 1) * 100 : (entry / exit - 1) * 100;
    trades.push({
      symbol, day: entryDay, side: sig.side, entry, exit, grossPct, barsHeld: held, reason,
      entryTs: Date.parse(entryBar[0]), exitTs: Date.parse(bars[exitIdx][0]),
      entryMin: minuteOf(entryBar[0]), exitMin: minuteOf(bars[exitIdx][0]),
    });
    openUntil = exitIdx;
    cooldownUntil = exitIdx + COOLDOWN_BARS;
  }
  trades.stats = stats;
  return trades;
}

// ------------------------------------------------------------------ strategies
// Each def: name, logic, minIndex, prepare(bars)->ctx, signal(bars,i,ctx)->{side,stop,target}|null,
// resolve(bars,entryIdx,entry,sig)->{exit,bars,reason}
/**
 * A booked LEVEL (a stop or a target) is only a real fill if the bar actually traded
 * there. When a bar GAPS through the level, that level lies OUTSIDE the bar's own
 * [low, high] and booking it records a price nobody could have obtained.
 *
 * Measured before this fix: 6,411 of 269,834 trades (2.4%) across every setup that
 * shares this resolve (Opening-range breakout, Prior-day H/L, Gap-and-go, Bollinger
 * squeeze, RSI pullback) booked such a fill. The bias is OPTIMISTIC — it books the
 * gapped-through level instead of the worse price that was actually available — so
 * it flatters results rather than explaining any of the losses.
 *
 * The fill is the level when the bar traded there, else the bar's OPEN: the first
 * price genuinely available, which lands on the far side of the gap.
 */
function levelFill(level, bar) {
  return (level >= bar[3] && level <= bar[2]) ? level : bar[1];
}

function vwapVV(bars, i) { let pv = 0, vv = 0; for (let k = 0; k <= i; k++) { const t = (bars[k][2] + bars[k][3] + bars[k][4]) / 3; pv += t * bars[k][5]; vv += bars[k][5]; } return vv ? pv / vv : bars[i][4]; }

/** Rolling session VWAP: resets each day, O(n) once, so a full-history pass is not quadratic. */
function vwapSeries(bars) {
  const out = new Array(bars.length).fill(null);
  let pv = 0, vv = 0, day = null;
  for (let i = 0; i < bars.length; i++) {
    const d = dayOf(bars[i][0]);
    if (d !== day) { day = d; pv = 0; vv = 0; }
    const t = (bars[i][2] + bars[i][3] + bars[i][4]) / 3;
    pv += t * bars[i][5]; vv += bars[i][5];
    out[i] = vv ? pv / vv : bars[i][4];
  }
  return out;
}

const S1 = {
  name: 'VWAP mean reversion',
  logic: 'Price stretched >1 ATR from VWAP, RSI(14) extreme, then a reversal candle back toward VWAP; target VWAP.',
  minIndex: 30,
  prepare: (bars) => ({ atr: atr(bars, 14), rsi: rsi(bars.map((b) => b[4]), 14) }),
  signal(bars, i, c) {
    const a = c.atr[i], r = c.rsi[i]; if (!a || r == null) return null;
    const v = c.vwap[i]; const dist = (bars[i][4] - v) / a;
    if (dist <= -1 && r < 30) return { side: 'LONG' };
    if (dist >= 1 && r > 70) return { side: 'SHORT' };
    return null;
  },
  resolve(bars, ei, entry, sig, ctx) {
    for (let k = ei; k < Math.min(bars.length, ei + 120); k++) {
      const v = ctx.vwap[k];
      if ((sig.side === 'LONG' && bars[k][4] >= v) || (sig.side === 'SHORT' && bars[k][4] <= v)) return { exit: bars[k][4], bars: k - ei + 1, reason: 'VWAP' };
    }
    const e = Math.min(bars.length - 1, ei + 120); return { exit: bars[e][4], bars: e - ei + 1, reason: 'TIME' };
  },
};

const S2 = {
  name: 'Bollinger + RSI reversal',
  logic: 'Close pierces a 2SD Bollinger band with RSI>70 (short) or RSI<30 (long); exit at the middle band.',
  minIndex: 30,
  prepare: (bars) => {
    const closes = bars.map((b) => b[4]); const mid = sma(closes, 20);
    const bands = closes.map((c, i) => {
      if (mid[i] == null) return null;
      let s = 0; for (let k = i - 19; k <= i; k++) s += (closes[k] - mid[i]) ** 2;
      const sd = Math.sqrt(s / 20); return { mid: mid[i], up: mid[i] + 2 * sd, dn: mid[i] - 2 * sd };
    });
    return { bands, rsi: rsi(closes, 14) };
  },
  signal(bars, i, c) {
    const bd = c.bands[i], r = c.rsi[i]; if (!bd || r == null) return null;
    if (bars[i][4] < bd.dn && r < 30) return { side: 'LONG' };
    if (bars[i][4] > bd.up && r > 70) return { side: 'SHORT' };
    return null;
  },
  resolve(bars, ei, entry, sig, ctx) {
    for (let k = ei; k < Math.min(bars.length, ei + 120); k++) {
      const bd = ctx.bands[k]; if (!bd) continue;
      if ((sig.side === 'LONG' && bars[k][4] >= bd.mid) || (sig.side === 'SHORT' && bars[k][4] <= bd.mid)) return { exit: bars[k][4], bars: k - ei + 1, reason: 'MID' };
    }
    const e = Math.min(bars.length - 1, ei + 120); return { exit: bars[e][4], bars: e - ei + 1, reason: 'TIME' };
  },
};

const S3 = {
  name: '50 EMA overextension reversal',
  logic: 'ADX<18, price >2 ATR from EMA50, RSI>75 (short) / <25 (long), reversal candle; exit at EMA20.',
  minIndex: 60,
  prepare: (bars) => ({ atr: atr(bars, 14), adx: adx(bars, 14), e50: ema(bars.map((b) => b[4]), 50), e20: ema(bars.map((b) => b[4]), 20), rsi: rsi(bars.map((b) => b[4]), 14) }),
  signal(bars, i, c) {
    const a = c.atr[i], x = c.adx[i], r = c.rsi[i]; if (!a || x == null || r == null) return null;
    if (x >= 18) return null;
    const d = (bars[i][4] - c.e50[i]) / a;
    if (d < -2 && r < 25 && bars[i][4] < bars[i - 1][3]) return { side: 'LONG' };
    if (d > 2 && r > 75 && bars[i][4] > bars[i - 1][2]) return { side: 'SHORT' };
    return null;
  },
  resolve(bars, ei, entry, sig, ctx) {
    const c = ctx;
    for (let k = ei; k < Math.min(bars.length, ei + 120); k++) {
      if ((sig.side === 'LONG' && bars[k][4] >= c.e20[k]) || (sig.side === 'SHORT' && bars[k][4] <= c.e20[k])) return { exit: bars[k][4], bars: k - ei + 1, reason: 'EMA20' };
    }
    const e = Math.min(bars.length - 1, ei + 120); return { exit: bars[e][4], bars: e - ei + 1, reason: 'TIME' };
  },
};

const S4 = {
  name: 'Opening-range breakout',
  logic: 'First 15m high/low breaks with volume 1.5x normal; target 2R from the opening-range width.',
  minIndex: 20,
  prepare: (bars) => ({}),
  signal(bars, i, c) {
    const d = dayOf(bars[i][0]); if (minuteOf(bars[i][0]) < 575 || minuteOf(bars[i][0]) > 720) return null;
    let hi = -Infinity, lo = Infinity, vol = 0, n = 0;
    for (let k = Math.max(0, i - 60); k < i; k++) { if (dayOf(bars[k][0]) !== d) continue; hi = Math.max(hi, bars[k][2]); lo = Math.min(lo, bars[k][3]); vol += bars[k][5]; n++; }
    if (n < 15) return null;
    const avgV = vol / n;
    if (bars[i][4] > hi && bars[i][5] > 1.5 * avgV) return { side: 'LONG', stop: lo, target: bars[i][4] + 2 * (bars[i][4] - lo) };
    if (bars[i][4] < lo && bars[i][5] > 1.5 * avgV) return { side: 'SHORT', stop: hi, target: bars[i][4] - 2 * (hi - bars[i][4]) };
    return null;
  },
  resolve(bars, ei, entry, sig) {
    for (let k = ei; k < Math.min(bars.length, ei + 120); k++) {
      if (sig.side === 'LONG') { if (bars[k][3] <= sig.stop) return { exit: levelFill(sig.stop, bars[k]), bars: k - ei + 1, reason: 'STOP' }; if (bars[k][2] >= sig.target) return { exit: levelFill(sig.target, bars[k]), bars: k - ei + 1, reason: 'TARGET' }; }
      else { if (bars[k][2] >= sig.stop) return { exit: levelFill(sig.stop, bars[k]), bars: k - ei + 1, reason: 'STOP' }; if (bars[k][3] <= sig.target) return { exit: levelFill(sig.target, bars[k]), bars: k - ei + 1, reason: 'TARGET' }; }
    }
    const e = Math.min(bars.length - 1, ei + 120); return { exit: bars[e][4], bars: e - ei + 1, reason: 'TIME' };
  },
};

const S5 = {
  name: 'Prior-day high/low breakout',
  logic: 'Break of the previous day high (long) / low (short) with 1.5x volume; stop at the level, 2R target.',
  minIndex: 5,
  prepare: (bars) => {
    const pd = {};
    const byDay = new Map();
    for (const b of bars) { const d = dayOf(b[0]); if (!byDay.has(d)) byDay.set(d, []); byDay.get(d).push(b); }
    const days = [...byDay.keys()].sort();
    for (let i = 0; i < days.length; i++) {
      const prev = days[i - 1]; if (!prev) continue;
      const pb = byDay.get(prev);
      pd[days[i]] = { hi: Math.max(...pb.map((b) => b[2])), lo: Math.min(...pb.map((b) => b[3])), close: pb[pb.length - 1][4] };
    }
    return { pd };
  },
  signal(bars, i, c) {
    const d = dayOf(bars[i][0]); const p = c.pd[d]; if (!p) return null;
    const m = minuteOf(bars[i][0]); if (m < 570 || m > 840) return null;
    let vol = 0, n = 0; for (let k = Math.max(0, i - 20); k < i; k++) { vol += bars[k][5]; n++; }
    const avgV = vol / Math.max(1, n);
    if (bars[i][4] > p.hi && bars[i][5] > 1.5 * avgV) return { side: 'LONG', stop: p.hi, target: p.hi + 2 * (p.hi - p.lo) };
    if (bars[i][4] < p.lo && bars[i][5] > 1.5 * avgV) return { side: 'SHORT', stop: p.lo, target: p.lo - 2 * (p.hi - p.lo) };
    return null;
  },
  resolve: S4.resolve,
};

function dayLevels(bars) {
  const open = {}, hi15 = {}, lo15 = {};
  for (const b of bars) {
    const d = dayOf(b[0]);
    if (!(d in open)) { open[d] = b[1]; hi15[d] = -Infinity; lo15[d] = Infinity; }
    if (minuteOf(b[0]) <= 570) { hi15[d] = Math.max(hi15[d], b[2]); lo15[d] = Math.min(lo15[d], b[3]); }
  }
  return { open, hi15, lo15 };
}

const S6 = {
  name: 'Gap-and-go',
  logic: 'Open gap 0.5-1.5% above prev close, holds above VWAP; break of the first 15m high with 1.5x volume; 2R target.',
  minIndex: 20,
  prepare: (bars) => Object.assign({}, S5.prepare(bars), dayLevels(bars)),
  signal(bars, i, c) {
    const d = dayOf(bars[i][0]); const p = c.pd[d]; if (!p || !(d in c.open)) return null;
    const open = c.open[d]; const gap = (open / p.close - 1) * 100;
    if (!(gap >= 0.5 && gap <= 1.5)) return null;
    const m = minuteOf(bars[i][0]); if (m < 570 || m > 720) return null;
    const hi = c.hi15[d];
    const v = c.vwap[i];
    let vol = 0, n = 0; for (let k = Math.max(0, i - 20); k < i; k++) { vol += bars[k][5]; n++; }
    if (bars[i][4] > hi && bars[i][4] > v && bars[i][5] > 1.5 * vol / Math.max(1, n)) return { side: 'LONG', stop: open, target: bars[i][4] + 2 * (bars[i][4] - open) };
    return null;
  },
  resolve: S4.resolve,
};

const S7 = {
  name: 'Gap fade to VWAP',
  logic: 'Gap up >1% fails below prev-day high, 3m candle closes below VWAP; short to VWAP.',
  minIndex: 20,
  prepare: (bars) => Object.assign({}, S5.prepare(bars), dayLevels(bars)),
  signal(bars, i, c) {
    const d = dayOf(bars[i][0]); const p = c.pd[d]; if (!p || !(d in c.open)) return null;
    const open = c.open[d]; if (!((open / p.close - 1) * 100 > 1)) return null;
    const m = minuteOf(bars[i][0]); if (m < 570 || m > 750) return null;
    const v = c.vwap[i];
    // STRUCTURAL FIX (declared 2026-10-06). This read `bars[i][4] < v` — but the exit
    // below is `bars[k][4] <= ctx.vwap[k]` (short TO VWAP). Entering BELOW VWAP and
    // exiting when price is at/below VWAP are the SAME condition, so 92% of trades
    // closed on their own entry bar (measured: 91.9% one-bar exits, 48.3% of trades
    // with |gross| < 5bp, mean hold 2.23 bars). The measured PF 0.310 was that
    // collision, not the idea. The setup is a gap that fades BACK DOWN TO VWAP, so
    // entry must still be ABOVE VWAP for VWAP to be a valid downside target.
    if (bars[i][4] > v && bars[i][4] < p.hi) return { side: 'SHORT' };
    return null;
  },
  resolve(bars, ei, entry, sig, ctx) {
    for (let k = ei; k < Math.min(bars.length, ei + 120); k++) {
      if (bars[k][4] <= ctx.vwap[k]) return { exit: bars[k][4], bars: k - ei + 1, reason: 'VWAP' };
    }
    const e = Math.min(bars.length - 1, ei + 120); return { exit: bars[e][4], bars: e - ei + 1, reason: 'TIME' };
  },
};

const S8 = {
  name: 'Bollinger squeeze breakout',
  logic: 'Band width in the lowest decile of the last 50 bars (squeeze), then close outside the band with volume.',
  minIndex: 55,
  prepare: (bars) => {
    const closes = bars.map((b) => b[4]); const mid = sma(closes, 20);
    const width = closes.map((c, i) => { if (mid[i] == null) return null; let s = 0; for (let k = i - 19; k <= i; k++) s += (closes[k] - mid[i]) ** 2; const sd = Math.sqrt(s / 20); return { mid: mid[i], up: mid[i] + 2 * sd, dn: mid[i] - 2 * sd, w: (4 * sd) / mid[i] }; });
    return { width };
  },
  signal(bars, i, c) {
    const w = c.width[i]; if (!w || i < 51) return null;
    const hist = []; for (let k = i - 50; k < i; k++) if (c.width[k]) hist.push(c.width[k].w);
    if (hist.length < 30) return null;
    hist.sort((a, b) => a - b); const p10 = hist[Math.floor(hist.length * 0.1)];
    if (!(w.w <= p10)) return null;
    let vol = 0; for (let k = i - 20; k < i; k++) vol += bars[k][5]; const avgV = vol / 20;
    if (bars[i][4] > w.up && bars[i][5] > 1.5 * avgV) return { side: 'LONG', stop: w.mid, target: bars[i][4] + 2 * (bars[i][4] - w.mid) };
    if (bars[i][4] < w.dn && bars[i][5] > 1.5 * avgV) return { side: 'SHORT', stop: w.mid, target: bars[i][4] - 2 * (w.mid - bars[i][4]) };
    return null;
  },
  resolve: S4.resolve,
};

const S9 = {
  name: 'RSI pullback continuation',
  logic: 'Trend up (EMA20>EMA50), pullback RSI(7) crosses back above 45 with price above VWAP; target 1.5R.',
  minIndex: 60,
  prepare: (bars) => ({ e20: ema(bars.map((b) => b[4]), 20), e50: ema(bars.map((b) => b[4]), 50), r7: rsi(bars.map((b) => b[4]), 7), atr: atr(bars, 14) }),
  signal(bars, i, c) {
    const r = c.r7[i], rp = c.r7[i - 1], a = c.atr[i]; if (r == null || rp == null || !a) return null;
    const up = c.e20[i] > c.e50[i], dn = c.e20[i] < c.e50[i];
    if (up && rp < 45 && r >= 45 && bars[i][4] > c.vwap[i]) return { side: 'LONG', stop: bars[i][4] - 1.5 * a, target: bars[i][4] + 1.5 * 1.5 * a };
    if (dn && rp > 55 && r <= 55 && bars[i][4] < c.vwap[i]) return { side: 'SHORT', stop: bars[i][4] + 1.5 * a, target: bars[i][4] - 1.5 * 1.5 * a };
    return null;
  },
  resolve: S4.resolve,
};

const STRATEGIES = [S1, S2, S3, S4, S5, S6, S7, S8, S9];
STRATEGIES.forEach((s) => { s.key = s.name.toLowerCase().replace(/[^a-z0-9]+/g, '_'); });

// ------------------------------------------------------------------ metrics
function median(xs) {
  if (!xs.length) return null;
  const s = xs.slice().sort((a, b) => a - b); const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/** Deterministic (seeded LCG) percentile bootstrap over SESSION means — the honest unit of
 *  resampling, because trades inside one session share a market day and are not independent. */
function bootstrapCI(values, iters = 2000) {
  if (values.length < 3) return null;
  let seed = 123456789;
  const rnd = () => { seed = (1103515245 * seed + 12345) & 0x7fffffff; return seed / 0x7fffffff; };
  const means = new Array(iters);
  for (let it = 0; it < iters; it++) {
    let s = 0;
    for (let k = 0; k < values.length; k++) s += values[(rnd() * values.length) | 0];
    means[it] = s / values.length;
  }
  means.sort((a, b) => a - b);
  const q = (p) => means[Math.min(iters - 1, Math.max(0, Math.floor(p * iters)))];
  return [+q(0.025).toFixed(4), +q(0.975).toFixed(4)];
}

/**
 * Trade-level + CLUSTERED metrics. `expectancyPct` is the mean net return per TRADE and is
 * explicitly labelled aggregate-trade expectancy, NOT account P&L (see portfolioSim).
 * Clustering is by session and by symbol-session; profit concentration is measured against
 * gross positive profit (the user's "no day/symbol > 20% of profit" gate).
 */
function metrics(trades, costPct) {
  const n = trades.length;
  if (!n) return { trades: 0 };
  let wins = 0, gp = 0, gl = 0, sumNet = 0;
  const byDay = {}, bySym = {}, bySymDay = {};
  for (const t of trades) {
    const netPct = t.grossPct - costPct;
    sumNet += netPct;
    if (netPct > 0) { wins++; gp += netPct; } else gl += -netPct;
    byDay[t.day] = (byDay[t.day] || 0) + netPct;
    bySym[t.symbol] = (bySym[t.symbol] || 0) + netPct;
    const sd = t.symbol + '\u0000' + t.day;
    bySymDay[sd] = (bySymDay[sd] || 0) + netPct;
  }
  const dayVals = Object.values(byDay);                          // per-session net sum (%)
  const symDayVals = Object.values(bySymDay);
  const posDays = dayVals.filter((v) => v > 0).length;
  const grossProfit = gp || 1;
  const maxDayProfitShare = +(Math.max(...dayVals.map((v) => Math.max(0, v))) / grossProfit).toFixed(3);
  const maxSymbolProfitShare = +(Math.max(...Object.values(bySym).map((v) => Math.max(0, v))) / grossProfit).toFixed(3);
  return {
    trades: n,
    uniqueSymbols: Object.keys(bySym).length,
    sessions: dayVals.length,
    winPct: +(100 * wins / n).toFixed(1),
    avgWinPct: wins ? +(gp / wins).toFixed(3) : 0,
    avgLossPct: (n - wins) ? +(-gl / (n - wins)).toFixed(3) : 0,
    aggregateTradeExpectancyPct: +(sumNet / n).toFixed(4),
    aggregateTradeSumPct: +sumNet.toFixed(1),
    profitFactor: gl > 0 ? +(gp / gl).toFixed(3) : (gp > 0 ? Infinity : null),
    // clustered: session is the resampling unit, not the trade
    sessionMeanPct: +(dayVals.reduce((a, c) => a + c, 0) / dayVals.length).toFixed(4),
    sessionMedianPct: +median(dayVals).toFixed(4),
    positiveSessionPct: +(100 * posDays / dayVals.length).toFixed(1),
    sessionMeanCI95: bootstrapCI(dayVals),
    symbolSessionMeanPct: +(symDayVals.reduce((a, c) => a + c, 0) / symDayVals.length).toFixed(4),
    symbolSessionCount: symDayVals.length,
    maxDayProfitShare,
    maxSymbolProfitShare,
  };
}

/**
 * Realized-cash portfolio replay. A position reserves a fixed slice of STARTING
 * capital when it opens and returns principal plus P&L only when it closes. This
 * prevents losses from taking an "account" below zero merely because the harness
 * kept adding fixed-notional trades after the cash had already been lost.
 *
 * Drawdown is realized-event drawdown: intrabar mark-to-market is unavailable from
 * the current trade records, so it is deliberately not presented as a full live
 * portfolio drawdown. Signals with no slot or insufficient free cash are skipped.
 */
function portfolioSim(trades, costPct, concurrentLimit = MAX_CONCURRENT) {
  if (!trades.length) return { taken: 0, skipped: 0, skippedPct: 0 };
  const evs = trades.slice().sort((a, b) => a.entryTs - b.entryTs || a.exitTs - b.exitTs);
  // Size off the LIMIT THAT IS ACTUALLY ENFORCED. This read `CAPITAL_UNITS / MAX_CONCURRENT`,
  // so changing how many slots the pass allows (--concurrent=N) left the per-position
  // notional at capital/20 — a different account than the one being simulated. An
  // unbounded limit has no meaningful per-position allocation, so fall back to the
  // configured maximum and say so rather than dividing by Infinity.
  const slots = Number.isFinite(concurrentLimit) ? concurrentLimit : MAX_CONCURRENT;
  const alloc = CAPITAL_UNITS / slots;
  let open = [], cash = CAPITAL_UNITS, taken = 0, skipped = 0;
  let skippedCapacity = 0, skippedCash = 0, peak = CAPITAL_UNITS;
  let maxDD = 0, maxObserved = 0;

  function realizedEquity() {
    return cash + open.reduce((sum, p) => sum + p.notional, 0);
  }
  function observe() {
    const equity = realizedEquity();
    peak = Math.max(peak, equity);
    maxDD = Math.min(maxDD, equity - peak);
  }
  function settleThrough(ts) {
    const closing = open.filter((p) => p.exitTs <= ts).sort((a, b) => a.exitTs - b.exitTs);
    open = open.filter((p) => p.exitTs > ts);
    for (const p of closing) {
      cash += p.notional * (1 + p.netPct / 100);
      observe();
    }
  }

  for (const tr of evs) {
    settleThrough(tr.entryTs);                 // releases slots and cash before a new entry
    if (open.length >= concurrentLimit) { skipped++; skippedCapacity++; continue; }
    if (cash + 1e-9 < alloc) { skipped++; skippedCash++; continue; }
    cash -= alloc;
    open.push({ exitTs: tr.exitTs, notional: alloc, netPct: tr.grossPct - costPct });
    taken++;
    maxObserved = Math.max(maxObserved, open.length);
    observe();
  }
  settleThrough(Infinity);

  const total = taken + skipped;
  const skippedPct = total ? +(skipped / total).toFixed(3) : 0;
  return {
    model: 'realized-cash, fixed initial allocation',
    taken, skipped, skippedPct, skippedCapacity, skippedCash,
    capacityBound: skipped > 0,
    capital: CAPITAL_UNITS, initialNotionalPerPosition: +alloc.toFixed(3),
    concurrentLimit,
    finalEquityUnits: +cash.toFixed(4),
    accountReturnPct: +((cash / CAPITAL_UNITS - 1) * 100).toFixed(3),
    realizedMaxDrawdownPct: +(maxDD / CAPITAL_UNITS * 100).toFixed(3),
    peakConcurrent: maxObserved,
  };
}

/**
 * Fixed-notional throughput diagnostic. It intentionally ignores capital and
 * concurrency, so it is useful only for checking that the sign agrees with
 * trade-level expectancy. It is NOT an account return.
 */
function fixedNotionalDiagnostic(trades, costPct) {
  const alloc = CAPITAL_UNITS / MAX_CONCURRENT;
  let pnl = 0;
  for (const tr of trades) pnl += alloc * (tr.grossPct - costPct) / 100;
  return {
    model: 'unbounded fixed-notional throughput (not an account)',
    trades: trades.length,
    notionalPerTrade: +alloc.toFixed(3),
    fixedNotionalPnlUnits: +pnl.toFixed(4),
    returnOnStartingCapitalPct: +(pnl / CAPITAL_UNITS * 100).toFixed(3),
    isAccountReturn: false,
  };
}

function main() {
  const t0 = Date.now();

  // ---- gate: the ONLY source of sessions is the authorized manifest ----
  let manifest;
  try { manifest = loadManifest(MANIFEST_PATH); }
  catch (e) { console.error('[sweep] REFUSED: ' + e.message); return 1; }

  const allFiles = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json')).sort();
  const files = MAX_SYMBOLS ? allFiles.slice(0, MAX_SYMBOLS) : allFiles;

  const sessions = manifest.sessions.slice().sort();
  if (!sessions.length) { console.error('[sweep] REFUSED: manifest authorizes no sessions'); return 1; }
  const keep = new Set(sessions);
  const first = sessions[0], last = sessions[sessions.length - 1];

  // within-block split: BOTH buckets are LEARNING (authorized). This is a stability check,
  // not the framework VALIDATION block — a formal PF>=1.30 claim needs a verified freeze
  // and a fresh manifest for the validation stage.
  const n = sessions.length;
  const b1 = Math.floor(n * 0.7);
  const SPLIT = { build: sessions.slice(0, b1), holdout: sessions.slice(b1) };
  const bucketOf = {};
  for (const d of SPLIT.build) bucketOf[d] = 'build';
  for (const d of SPLIT.holdout) bucketOf[d] = 'holdout';
  for (const d of Object.keys(bucketOf)) {
    if (!keep.has(d)) throw new Error('internal error: bucket session not authorized: ' + d);
  }

  console.log('[sweep] manifest ' + path.relative(ROOT, MANIFEST_PATH) + '  stage=' + manifest.stage +
    '  fingerprint=' + String(manifest.fingerprint).slice(0, 16));
  console.log('[sweep] authorized sessions ' + sessions.length + ' (' + first + ' -> ' + last + ')  build ' +
    SPLIT.build.length + ' / holdout ' + SPLIT.holdout.length + '  files ' + files.length);

  const totals = {};
  for (const def of STRATEGIES) {
    totals[def.key] = { build: [], holdout: [], stats: { signals: 0, blocked_open: 0, blocked_cooldown: 0 } };
  }

  // PASS 2 (streamed): read one symbol, run every strategy over a BOUNDED slice -
  // the broad window plus WARMUP prior sessions (for indicator warmup and prior-day /
  // gap context) - then drop it. Full history is ~200k bars/symbol; the slice keeps
  // the pass linear and finishable without changing any decision in the window.
  const WARMUP = 6;
  const firstKept = sessions[0];
  const lastKept = sessions[sessions.length - 1];
  const sliceForSymbol = (bars) => sliceFor(bars, firstKept, lastKept, WARMUP);
  let processed = 0;
  for (const f of files) {
    const raw = readSymbol(path.join(CORPUS, f)); if (!raw) continue;
    processed++;
    const s = { symbol: raw.symbol, bars: sliceForSymbol(raw.bars) };
    for (const def of STRATEGIES) {
      const tgt = totals[def.key];
      const tr = runStrategy(def, s.symbol, s.bars, null, {});
      if (tr.stats) {
        tgt.stats.signals += tr.stats.signals;
        tgt.stats.blocked_open += tr.stats.blocked_open;
        tgt.stats.blocked_cooldown += tr.stats.blocked_cooldown;
      }
      for (const t of tr) {
        if (!keep.has(t.day)) continue;        // the gate: non-authorized days are dropped
        tgt[bucketOf[t.day]].push(t);
      }
    }
    if (processed % 200 === 0) console.log('  ...' + processed + '/' + files.length + ' symbols');
  }

  const results = [];
  for (const def of STRATEGIES) {
    const total = totals[def.key];
    const all = total.build.concat(total.holdout);
    const mB = metrics(total.build, PRIMARY_COST);
    const mH = metrics(total.holdout, PRIMARY_COST);
    const mAll = metrics(all, PRIMARY_COST);
    const costSens = {};
    for (const c of COSTS) costSens[c] = metrics(all, c).aggregateTradeExpectancyPct;
    const port = portfolioSim(all, PRIMARY_COST, MAX_CONCURRENT);
    const fixedDiag = fixedNotionalDiagnostic(all, PRIMARY_COST);
    const portH = portfolioSim(total.holdout, PRIMARY_COST, MAX_CONCURRENT);

    // The user's gates. The PF>=1.30 line is enforced on the within-LEARNING holdout here;
    // the binding PF>=1.30 check belongs to the framework VALIDATION block after a freeze.
    const pass = !!(mAll.trades >= MIN_TRADES &&
      mH.profitFactor != null && mH.profitFactor >= MIN_VALIDATION_PF &&
      mAll.aggregateTradeExpectancyPct > 0 && mH.aggregateTradeExpectancyPct > 0 &&
      mB.aggregateTradeExpectancyPct > 0 &&
      mAll.maxDayProfitShare < 0.20 && mAll.maxSymbolProfitShare < 0.20);

    results.push({
      key: def.key, name: def.name, logic: def.logic,
      trades: mAll.trades, density: total.stats,
      build: mB, holdout: mH, overall: mAll,
      portfolio: port, fixedNotionalDiagnostic: fixedDiag, holdoutPortfolio: portH,
      costSensitivityPctByRoundTrip: costSens, passed: pass,
    });
  }

  results.sort((a, b) => (b.overall.aggregateTradeExpectancyPct || -9) - (a.overall.aggregateTradeExpectancyPct || -9));

  const report = {
    generatedAt: new Date().toISOString(),
    harness: 'backtest/intradayStrategies.js',
    manifest: {
      path: path.relative(ROOT, MANIFEST_PATH), stage: manifest.stage,
      fingerprint: manifest.fingerprint, authorizedSessions: sessions.length, from: first, to: last,
    },
    contamination: {
      readValidationOrFinal: false,
      note: 'Sessions come ONLY from the authorized manifest. VALIDATION and FINAL dates are '
        + 'unreachable even though the corpus physically contains them.',
    },
    execution: {
      positions: 'one per symbol at a time (non-overlapping)',
      cooldownBars: COOLDOWN_BARS,
      maxConcurrent: MAX_CONCURRENT, capitalUnits: CAPITAL_UNITS,
      notionalPerPosition: +(CAPITAL_UNITS / MAX_CONCURRENT).toFixed(3),
      sameBar: 'stop-first assumed inside each strategy where stop and target can share a bar',
      capacityWarning: 'When portfolio.skippedPct is high the realized-cash account return is '
        + 'dominated by which signals got a slot, not by edge. fixedNotionalDiagnostic ignores '
        + 'capital and concurrency and is NOT an account return; compare only its sign with '
        + 'aggregateTradeExpectancyPct.',
    },
    clustering: 'expectancy is the mean per TRADE; sessionMeanPct/sessionMedianPct/sessionMeanCI95 '
      + 'and symbolSessionMeanPct cluster by session and symbol-session (session is the resampling unit)',
    history: { symbols: processed, from: first, to: last,
      split: { build: SPLIT.build.length, holdout: SPLIT.holdout.length } },
    costPct: PRIMARY_COST, minTrades: MIN_TRADES, minValidationPF: MIN_VALIDATION_PF,
    results,
  };
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, JSON.stringify(report, null, 1));

  console.log('\n=== INTRADAY STRATEGY SWEEP (LEARNING only) ===');
  console.log('cost ' + PRIMARY_COST + '% · need >=' + MIN_TRADES + ' trades and holdout PF >= ' + MIN_VALIDATION_PF);
  for (const r of results) {
    console.log(
      (r.passed ? 'PASS ' : '     ') + r.name.padEnd(32) +
      ' n=' + String(r.trades).padStart(6) +
      ' win=' + String(r.overall.winPct).padStart(5) + '%' +
      ' exp=' + String(r.overall.aggregateTradeExpectancyPct).padStart(8) + '%' +
      ' PF=' + String(r.overall.profitFactor).padStart(7) +
      ' holdPF=' + String(r.holdout.profitFactor).padStart(7) +
      ' sessMed=' + String(r.overall.sessionMedianPct).padStart(8) +
      ' dayShr=' + String(r.overall.maxDayProfitShare).padStart(6) +
      ' acct=' + String(r.portfolio.accountReturnPct).padStart(9) + '%' +
      ' skip=' + String(r.portfolio.skippedPct).padStart(5) +
      ' fixed=' + String(r.fixedNotionalDiagnostic.returnOnStartingCapitalPct).padStart(9) + '%');
  }
  console.log('\nwrote ' + path.relative(ROOT, OUT) + ' in ' + ((Date.now() - t0) / 1000).toFixed(1) + 's');
  return 0;
}

if (require.main === module) process.exit(main());
module.exports = {
  STRATEGIES, metrics, runStrategy, aggregate, portfolioSim, fixedNotionalDiagnostic,
  loadManifest, fingerprintOf, authorizedFilter, sliceFor,
  // Exported so docs/measurements/research/pybacktest/dump_js_trades.js can feed the parity diff with
  // bars read by THIS function: a parity check whose two sides read the corpus
  // differently proves nothing about the logic.
  readSymbol,
};
