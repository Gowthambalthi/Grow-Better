'use strict';

/**
 * backtest/dailySwing.js � MULTI-DAY harness for swing strategies.
 * Supports both next-day open entry and signal-day close entry (MOC).
 * Fixed targets, no breakeven, no trailing, no early exits.
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const { T } = require('../strategy-core/indicators');
const daily = require('../strategy-core/dailyBars');

// The catalogue this harness knows about. `strategies/mine/archive/` was emptied when the
// Grow18 artefacts were deleted on 2026-11-01, and a hard `require` of a file that is no longer
// there crashed the whole harness before it could measure the engines that DO exist - which is
// why nothing on the daily side had been re-run since. A missing module is now named and skipped,
// never silently, and the run still produces the numbers for what is present.
const CANDIDATES = [
  { key: 'GROW', file: '../strategies/mine/archive/consolidatedSwingBreakout' },
  { key: 'CODEX', file: '../strategies/mine/archive/institutionalSwingBreakout' },
  { key: 'SWING', file: '../strategies/mine/archive/gbUltraStrictSwing' },
  { key: 'SWPT', file: '../strategies/ai/swingPullbackInTrend' },
  { key: 'GROW_IMPROVED', file: '../strategies/mine/archive/growSwingBreakoutImproved' },
  { key: 'GROW_BREAKOUT_RETEST', file: '../strategies/mine/archive/growBreakoutRetest' },
];
const ENGINES = [];
const MISSING_ENGINES = [];
for (const c of CANDIDATES) {
  try { ENGINES.push({ key: c.key, mod: require(c.file) }); }
  catch (_) { MISSING_ENGINES.push(c.key + ' (' + c.file + ')'); }
}
if (MISSING_ENGINES.length) {
  console.log('not measured - strategy module no longer exists: ' + MISSING_ENGINES.join(', '));
}
if (!ENGINES.length) {
  console.error('no strategy module on the daily catalogue could be loaded - nothing to measure');
  process.exit(2);
}

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=')[1] : dflt;
};

const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');
const OUT = path.join(ROOT, String(arg('out', path.join('data', 'backtests', 'daily_swing_results.json'))));

const COSTS = String(arg('costs', '0,12.5')).split(',').map(Number).filter((n) => isFinite(n));
const ONLY = String(arg('engine', '')).trim().toUpperCase();
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
const MAX_HOLD = Number(arg('hold', 30)) || 30;
const MIN_RISK_PCT = 0.5;
const MAX_RISK_PCT = 15;
const ENTRY_MODE = String(arg('entry', 'open')).toLowerCase(); // 'open' (next-day) or 'close' (signal-day MOC)
// TWO ABLATION SWITCHES, so a change to an engine can be attributed to ONE cause.
//   --tightbase=0|1   requires a tight 30-session base (v1) or not (v2 default)
//   --exit=pine|fixed the engine's trailing exit, or the fixed-target bracket
const TIGHT_ARG = arg('tightbase', '');
const TIGHT = TIGHT_ARG === '' ? null : TIGHT_ARG === '1';
// --minbase= / --maxbase= set a FLOOR / CEILING on the 30-session base width, and
// --minrs= overrides the relative-strength gate. They exist so the two conditions that
// measured positive in backtest/swingMoveStudy.js can be run through the real engine
// (gates, limit entry, fill rules) instead of a re-implementation that can drift.
const MINBASE_ARG = arg('minbase', '');
const MINBASE = MINBASE_ARG === '' ? null : Number(MINBASE_ARG);
const MAXBASE_ARG = arg('maxbase', '');
const MAXBASE = MAXBASE_ARG === '' ? null : Number(MAXBASE_ARG);
const MINRS_ARG = arg('minrs', '');
const MINRS = MINRS_ARG === '' ? null : Number(MINRS_ARG);
// --cup=1 requires a cup-and-handle structure that the decision day cleared
// (strategy-core/patterns.js). --cupdepth= adds a floor on the cup's depth in percent.
const CUP_ARG = arg('cup', '');
const CUP = CUP_ARG === '' ? null : CUP_ARG === '1';
const CUPDEPTH_ARG = arg('cupdepth', '');
const CUPDEPTH = CUPDEPTH_ARG === '' ? null : Number(CUPDEPTH_ARG);
const EXIT_ARG = String(arg('exit', '')).toLowerCase();
// --strict=1 puts back the three confirmation gates that measured negative on top of a
// breakout (trend, market regime, volume surge). They are OFF by default since v3.
const STRICT = arg('strict', '') === '1';
// --regime=1 re-enables ONLY the index-regime gate: a long breakout should not be taken
// while the index itself is below its own 50-session EMA.
const REGIME = arg('regime', '') === '1';
// --stopatr=k and --targetr=m override the PAYOFF of an engine that declares one, so a
// stop/target grid is measured through the real code path (gates, limit entry, fill rules)
// instead of through a re-implementation that can drift from it. --targetr=time means no
// target: the position runs to the hold cap.
const STOP_ATR_ARG = arg('stopatr', '');
const STOP_ATR = STOP_ATR_ARG === '' ? null : Number(STOP_ATR_ARG);
const TARGET_R_ARG = String(arg('targetr', '')).trim();
// --from/--to bound the DECISION DATE, so a configuration can be measured in-sample and
// out-of-sample on the same code path rather than trusted from a summary.
const FROM = String(arg('from', '')).trim();
const TO = String(arg('to', '')).trim();
// --patterns=flag,cupHandle limits which structural shapes may trade. --patterns=all allows every
// shape the detector can find. This is the switch that measures whether the STRUCTURE or the
// PAYOFF is the thing that matters.
const PATTERNS_ARG = String(arg('patterns', '')).trim();
const PATTERNS = PATTERNS_ARG
  ? (PATTERNS_ARG.toLowerCase() === 'all' ? ['rectangle', 'ascendingTriangle', 'descendingTriangle',
    'symmetricalTriangle', 'doubleBottom', 'cupHandle', 'flag', 'pennant'] : PATTERNS_ARG.split(',').map((s) => s.trim()).filter(Boolean))
  : null;
// --targetmode=measured|fixed and --targetpct=8 choose the exit geometry.
const TARGET_MODE = String(arg('targetmode', '')).trim() || null;
const TARGET_PCT = arg('targetpct', '') === '' ? null : Number(arg('targetpct'));
// --minvol=0.8 / --maxvol=2.0 gate the breakout session's volume ratio.
const MIN_VOL = arg('minvol', '') === '' ? null : Number(arg('minvol'));
const MAX_VOL = arg('maxvol', '') === '' ? null : Number(arg('maxvol'));
// --limit=0 ignores the engine's limit order and buys the next session's open, so the retest entry
// can be compared against simply paying the gap. --stop=structure|atr|fixed picks the stop family.
const LIMIT_ON = arg('limit', '1') !== '0';
const STOP_MODE = String(arg('stop', '')).trim() || null;
// --naive=15|60 replaces the structural level with the OLD "highest high of the last N sessions"
// definition, so the structure can be A/B'd against the thing it replaced through identical code.
const NAIVE_BARS = arg('naive', '') === '' ? null : Number(arg('naive'));
// --structure=swingTrend|patterns chooses the market structure provider.
const STRUCTURE_ARG = String(arg('structure', '')).trim();
const RETRACE_ARG = arg('retrace', '') === '' ? null : Number(arg('retrace'));
const MAX_LEG_ARG = arg('leg', '') === '' ? null : Number(arg('leg'));
const COCH_ARG = arg('coch', '') === '1';

if (process.env.SWING_DEBUG_ARGS === '1') {
  console.log('[args] stopatr=' + JSON.stringify(STOP_ATR_ARG) + ' targetr=' + JSON.stringify(TARGET_R_ARG) +
    ' tight=' + JSON.stringify(TIGHT_ARG) + ' exit=' + JSON.stringify(EXIT_ARG) +
    ' strict=' + STRICT + ' regime=' + REGIME + ' from=' + JSON.stringify(FROM) + ' to=' + JSON.stringify(TO));
}

function readSessions(file) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const candles = raw && raw.candles;
  if (!Array.isArray(candles) || candles.length < 210) return null;
  const out = [];
  for (const c of candles) {
    const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ date: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= 210 ? out : null;
}

function toBars(sessions) {
  return sessions.map((s) => [s.date + ' 09:20', s.open, s.high, s.low, s.close, s.volume]);
}

/**
 * THE 20 EMA, computed once per symbol and cached. A trailing exit asks for it on every
 * session it holds, and recomputing it per bar would make the harness O(n²) for no reason.
 */
const emaCache = new WeakMap();
function emaSeries(sessions, period) {
  let byPeriod = emaCache.get(sessions);
  if (!byPeriod) { byPeriod = {}; emaCache.set(sessions, byPeriod); }
  if (!byPeriod[period]) {
    const k = 2 / (period + 1);
    const arr = new Array(sessions.length);
    let v = sessions[0].close;
    arr[0] = v;
    for (let i = 1; i < sessions.length; i++) { v = (sessions[i].close - v) * k + v; arr[i] = v; }
    byPeriod[period] = arr;
  }
  return byPeriod[period];
}

/**
 * THE PINE'S EXIT, EXECUTED. v1 of the CODEX engine replaced this with a fixed +25%
 * target, which printed once in 131 trades — the runner's job is done by a trailing stop,
 * not by a target the strategy's own forward drift cannot reach.
 *
 * The scheme, in the original's order:
 *   - a stop, moved to breakeven (+0.2%) once the first half books;
 *   - an asymmetric failure cut: a close back under the pivot within 3 sessions abandons
 *     the trade rather than waiting for the stop;
 *   - half the position booked at +10%;
 *   - the runner trails below the 20-session EMA from the 5th session.
 *
 * R is the WEIGHTED sum of the two halves when T1 booked, and the whole position's move
 * when it did not — so an R here still means "one unit of the risk that was taken".
 * Adverse events are tested before favourable ones, as the fixed bracket above does:
 * an intrabar stop is assumed to fill before a limit that would have gone our way.
 */
function followPineTrail(sessions, signal, signalIdx, nextIdx, entry, initialStop, maxHold) {
  const plan = signal.exitPlan;
  const risk = entry - initialStop;
  const t1 = entry * (1 + (plan.t1Pct == null ? 10 : plan.t1Pct) / 100);
  const pivot = plan.pivot;
  const ema = emaSeries(sessions, plan.trailEma || 20);
  const failDays = plan.failCutDays == null ? 3 : plan.failCutDays;
  const failLevel = plan.failCutLevelPct == null ? 0.5 : plan.failCutLevelPct;
  const bePct = plan.breakevenBufferPct == null ? 0.2 : plan.breakevenBufferPct;
  const trailFrom = plan.trailFromDay == null ? 5 : plan.trailFromDay;
  const holdCap = plan.maxHold || maxHold;
  const outOf = (price) => (price - entry) / risk;

  let stop = initialStop;
  let booked = false;
  const settle = (price, outcome, held, exitSession) => {
    const r = booked ? 0.5 * outOf(t1) + 0.5 * outOf(price) : outOf(price);
    return {
      entry, exit: price, outcome, r,
      riskPct: (risk / entry) * 100,
      sessionsHeld: held, exitSession, stopR: -1,
      t1, t2: null, bookedHalf: booked,
      entrySession: sessions[signalIdx].date,
    };
  };

  const end = Math.min(sessions.length, nextIdx + holdCap);
  for (let i = nextIdx; i < end; i++) {
    const s = sessions[i];
    const held = i - nextIdx;
    if (s.low <= stop) return settle(stop, booked ? 'BE_STOP' : 'STOP', held, s.date);
    // The Pine's `barsHeld <= 3` counted the SIGNAL bar as 0, so the cut covers the first
    // three filled sessions: held 0, 1 and 2.
    if (pivot && held < failDays && s.close < pivot * (1 - failLevel / 100)) {
      return settle(s.close, 'FAILURE_CUT', held, s.date);
    }
    if (!booked && s.high >= t1) {
      booked = true;
      stop = Math.max(stop, entry * (1 + bePct / 100));
    }
    // ...and its `barsHeld >= 5` likewise means held >= 4.
    if (booked && held + 1 >= trailFrom && s.close < ema[i]) {
      return settle(s.close, 'TRAIL', held, s.date);
    }
  }
  const lastIdx = Math.min(sessions.length - 1, end - 1);
  return settle(sessions[lastIdx].close, 'MAX_HOLD', lastIdx - nextIdx, sessions[lastIdx].date);
}

function followDaily(sessions, signal, entryIndex, maxHold) {
  const signalDate = signal.setupData?.decisionDay || signal.decisionDay;
  let signalIdx = -1;
  for (let i = 0; i < sessions.length; i++) {
    if (sessions[i].date === signalDate) { signalIdx = i; break; }
  }
  if (signalIdx < 0) return { rejected: 'SIGNAL_DAY_NOT_FOUND' };
  
  const nextIdx = signalIdx + 1;
  if (nextIdx >= sessions.length) return { rejected: 'NO_NEXT_SESSION' };
  
  let entry, stop, entryIdx = nextIdx;
  stop = signal.invalidationForFill != null ? signal.invalidationForFill : signal.invalidation;

  // A LIMIT ENTRY AT A LEVEL, DECLARED BY THE ENGINE. Buying the morning after a break
  // pays the overnight gap, and on a breakout the gap is the reward of the move you were
  // trying to catch: measured, it costs 0.44% on average and the retest entry is worth
  // +2.27pp over the market fill on the trades it gets filled. The order is placed when the
  // signal prints, so waiting for it is not look-ahead — the trade either fills inside
  // `maxWait` sessions or it does not happen at all.
  const limit = (LIMIT_ON && signal.entryPlan && signal.entryPlan.type === 'limit') ? signal.entryPlan : null;
  if (limit) {
    const px = Number(limit.price);
    const wait = Number(limit.maxWait) > 0 ? Number(limit.maxWait) : 5;
    if (!(px > 0)) return { rejected: 'BAD_LIMIT_PRICE' };
    let filledAt = -1;
    for (let k = 1; k <= wait; k++) {
      const s = sessions[signalIdx + k];
      if (!s) break;
      if (s.low <= px) { filledAt = signalIdx + k; break; }
    }
    if (filledAt < 0) return { rejected: 'LIMIT_NOT_FILLED' };
    entryIdx = filledAt;
    entry = px;
  } else if (ENTRY_MODE === 'close') {
    entry = Number(signal.entry) > 0 ? Number(signal.entry) : sessions[signalIdx].close;
  } else {
    entry = sessions[nextIdx].open;
  }

  if (stop == null) return { rejected: 'NO_INVALIDATION' };
  
  const side = signal.side || (entry > stop ? 'LONG' : 'SHORT');
  if (side === 'LONG' && entry <= stop) return { rejected: 'FILL_INVERTED' };
  if (side === 'SHORT' && entry >= stop) return { rejected: 'FILL_INVERTED' };

  const risk = Math.abs(entry - stop);
  const riskPct = (risk / entry) * 100;
  if (riskPct < MIN_RISK_PCT) return { rejected: 'FILL_TOO_TIGHT' };
  if (riskPct > MAX_RISK_PCT) return { rejected: 'FILL_TOO_WIDE' };

  // AN ENGINE MAY DECLARE ITS OWN EXIT. Fixed T1/T2 is the harness default, not a rule:
  // a strategy whose runner is a trailing stop cannot be measured by a fixed target, and
  // v1 of CODEX was measured that way and lost money for it.
  if (signal.exitPlan && signal.exitPlan.scheme === 'pine-trail') {
    return followPineTrail(sessions, signal, signalIdx, entryIdx, entry, stop, maxHold);
  }

  const decEntry = Number(signal.entry) > 0 ? Number(signal.entry) : entry;
  const cands = Array.isArray(signal.targetCandidates) ? signal.targetCandidates : [];
  const pctOf = (price, fallbackPct) => (Number(price) > 0 ? (Number(price) / decEntry) - 1 : fallbackPct / 100);
  const t1 = entry * (1 + pctOf(cands[0], 10));
  // SINGLE TARGET: if only one target candidate, t2 is null (no phantom +25%)
  const t2 = cands.length > 1 ? entry * (1 + pctOf(cands[1], 25)) : null;
  const rOf = (price) => (price - entry) / risk;

  const startIdx = limit ? entryIdx : (ENTRY_MODE === 'close' ? signalIdx + 1 : nextIdx);
  const end = Math.min(sessions.length, startIdx + maxHold);
  for (let i = startIdx; i < end; i++) {
    const s = sessions[i];
    const held = i - startIdx;

    if (side === 'LONG' ? s.low <= stop : s.high >= stop) {
      return { entry, exit: stop, outcome: 'STOP', r: rOf(stop), riskPct, sessionsHeld: held, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: sessions[signalIdx].date };
    }
    if (t2 != null && (side === 'LONG' ? s.high >= t2 : s.low <= t2)) {
      return { entry, exit: t2, outcome: 'T2', r: rOf(t2), riskPct, sessionsHeld: held, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: sessions[signalIdx].date };
    }
    if (side === 'LONG' ? s.high >= t1 : s.low <= t1) {
      return { entry, exit: t1, outcome: 'T1', r: rOf(t1), riskPct, sessionsHeld: held, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: sessions[signalIdx].date };
    }
  }
  const lastIdx = Math.min(sessions.length - 1, end - 1);
  const s = sessions[lastIdx];
  return { entry, exit: s.close, outcome: 'MAX_HOLD', r: rOf(s.close), riskPct, sessionsHeld: lastIdx - startIdx + 1, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: sessions[signalIdx].date };
}

function emptyStats() {
  return { trades: 0, wins: 0, losses: 0, grossR: 0, costR: 0, netR: 0, posR: 0, negR: 0, byOutcome: {}, byYear: {} };
}

function summarise(trades, costBps) {
  const st = emptyStats();
  const perYear = {};
  for (const t of trades) {
    const cost = (costBps / 10000) * (t.entry / (t.entry * (t.riskPct / 100)));
    const net = t.r - cost;
    st.trades += 1;
    st.grossR += t.r;
    st.costR += cost;
    st.netR += net;
    if (net > 0) { st.wins += 1; st.posR += net; }
    else { st.losses += 1; st.negR += Math.abs(net); }
    st.byOutcome[t.outcome] = (st.byOutcome[t.outcome] || 0) + 1;
    const y = String(t.entrySession).slice(0, 4);
    perYear[y] = perYear[y] || { trades: 0, netR: 0 };
    perYear[y].trades += 1; perYear[y].netR += net;
  }
  st.byYear = perYear;
  st.winRate = st.trades ? (st.wins / st.trades) * 100 : null;
  st.avgR = st.trades ? st.netR / st.trades : null;
  st.netPF = st.negR > 0 ? st.posR / st.negR : (st.posR > 0 ? Infinity : null);
  return st;
}

function fmt(n, dp = 2) {
  if (n == null) return '�';
  if (!isFinite(n)) return '8';
  return Number(n).toFixed(dp);
}

function runEngine(engine, data, indexSessions, costBps) {
  const trades = [];
  const gates = {};
  let signals = 0;

  for (const { symbol, sessions } of data) {
    const bars = toBars(sessions);
    const over = { indexSessions };
    if (TIGHT != null && engine.mod.DEFAULTS && 'requireTightBase' in engine.mod.DEFAULTS) {
      over.requireTightBase = TIGHT;
    }
    if (MINBASE != null) over.minBaseRangePct = MINBASE;
    if (MAXBASE != null) over.maxBaseRangePct30 = MAXBASE;
    if (MINRS != null) over.minRS = MINRS;
    if (CUP != null) over.requireCupHandle = CUP;
    if (CUPDEPTH != null) over.minCupDepthPct = CUPDEPTH;
    if (STRICT) {
      over.filterTrend = true;
      over.filterMarketGate = true;
      over.requireVolume = true;
    }
    if (REGIME) over.filterMarketGate = true;
    if (STOP_ATR && isFinite(STOP_ATR)) over.atrStopMult = STOP_ATR;
    if (TARGET_R_ARG) over.targetR = TARGET_R_ARG === 'time' ? 999 : Number(TARGET_R_ARG);
    if (PATTERNS) over.patternAllow = PATTERNS;
    if (TARGET_MODE) over.targetMode = TARGET_MODE;
    if (TARGET_PCT != null) over.targetPct = TARGET_PCT;
    if (MIN_VOL != null) over.minVolRatio = MIN_VOL;
    if (MAX_VOL != null) over.maxVolRatio = MAX_VOL;
    if (STOP_MODE) over.stopMode = STOP_MODE;
    if (!LIMIT_ON) over.limitWait = 0;
    if (NAIVE_BARS != null) over.naiveLevelBars = NAIVE_BARS;
    if (EXIT_ARG === 'pine' || EXIT_ARG === 'fixed') {
      over.exit = Object.assign({}, (engine.mod.DEFAULTS && engine.mod.DEFAULTS.exit) || {},
        { scheme: EXIT_ARG === 'fixed' ? 'fixed' : 'pine-trail' });
    }
    if (STRUCTURE_ARG) over.structureMode = STRUCTURE_ARG;
    if (RETRACE_ARG != null) over.retracePct = RETRACE_ARG;
    if (MAX_LEG_ARG != null) over.maxLeg = MAX_LEG_ARG;
    if (COCH_ARG) over.allowCoCh = true;
    const eng = engine.mod.createEngine(over);
    let busyUntil = -1;
    // FROM BAR 0, NOT BAR 210. The engine folds its own daily sessions and refuses until it
    // has 205 of them; starting this loop at 210 threw away the first 210 sessions, so the
    // warm-up was satisfied at bar 415 instead of 205 and roughly the first 14 months of
    // every daily series were never decided on. That is why this harness produced 96 trades
    // for a setup that the independent analysis found 131 times, and why an in-sample split
    // returned zero trades while the out-of-sample half held all of them.
    for (let i = 0; i < bars.length - 1; i++) {
      let sig;
      try { sig = eng.onBar(bars, i); } catch (_) { continue; }
      if (!sig) continue;
      if (sig.ok === false) { gates[sig.gate] = (gates[sig.gate] || 0) + 1; continue; }
      const dd = sig.setupData && sig.setupData.decisionDay;
      if (FROM && dd && dd < FROM) continue;
      if (TO && dd && dd > TO) continue;
      if (i <= busyUntil) continue;
      signals += 1;
      const trade = followDaily(sessions, sig, i, MAX_HOLD);
      if (!trade) continue;
      if (trade.rejected) { gates[trade.rejected] = (gates[trade.rejected] || 0) + 1; continue; }
      busyUntil = Math.max(busyUntil, i + trade.sessionsHeld);
      trades.push(Object.assign({ symbol, setup: sig.setup, decisionDay: sig.setupData.decisionDay }, trade));
    }
  }
  return { key: engine.key, trades, gates, signals, stats: summarise(trades, costBps) };
}

function main() {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const symbols = MAX_SYMBOLS ? uni.slice(0, MAX_SYMBOLS) : uni;
  const indexSessions = readSessions(INDEX_FILE);

  const data = [];
  for (const symbol of symbols) {
    const sessions = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (sessions) data.push({ symbol, sessions });
  }

  const engines = ENGINES.filter((e) => !ONLY || e.key === ONLY);
  if (!engines.length) { console.error('no engine matches --engine=' + ONLY); process.exit(2); }

  console.log('='.repeat(104));
  console.log('DAILY SWING HARNESS � multi-session holds, cost once in R');
  console.log('  universe   ' + data.length + ' symbols with =210 daily sessions of ' + symbols.length + ' requested');
  console.log('  index      ' + (indexSessions ? 'NIFTYBEES daily (ETF proxy for NIFTY)' : 'UNAVAILABLE'));
  console.log('  window     ' + (data.length ? data[0].sessions[0].date + ' ? ' + data[0].sessions[data[0].sessions.length - 1].date : '�'));
  console.log('  hold cap   ' + MAX_HOLD + ' sessions   -   exits: engine-declared if the signal carries');
  console.log('             an exitPlan, otherwise the fixed PERCENTAGE targets the plan supplies');
  console.log('             (a +10% target on a 5% stop is 2R; on a 2% stop it is 5R - not "2R/3R")');
  console.log('  entry mode ' + ENTRY_MODE.toUpperCase() + (ENTRY_MODE === 'close' ? ' (signal-day close, MOC)' : ' (next-day open)'));
  console.log('='.repeat(104));

  const runs = [];
  for (const engine of engines) {
    for (const cost of COSTS) {
      const res = runEngine(engine, data, indexSessions, cost);
      runs.push({ cost, ...res });
    }
  }

  for (const cost of COSTS) {
    console.log('\nCOST ' + cost + ' bps round trip' + (cost === 12.5 ? '  (the measured toll)' : ''));
    console.log('  ' + 'engine'.padEnd(8) + 'trades'.padStart(8) + 'win%'.padStart(8) +
      'netR'.padStart(10) + 'avgR'.padStart(9) + 'netPF'.padStart(8) + '  outcomes');
    for (const r of runs.filter((x) => x.cost === cost)) {
      const st = r.stats;
      const oc = Object.entries(st.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join(' ');
      console.log('  ' + r.key.padEnd(8) + String(st.trades).padStart(8) +
        fmt(st.winRate, 1).padStart(8) + fmt(st.netR, 2).padStart(10) +
        fmt(st.avgR, 3).padStart(9) + fmt(st.netPF, 2).padStart(8) + '  ' + oc);
      const gates = Object.entries(r.gates).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join(' ');
      if (gates) console.log('  ' + ''.padEnd(8) + 'refusals after a signal ? ' + gates);
    }
    const pooled = runs.filter((x) => x.cost === cost).flatMap((r) => r.trades);
    const st = summarise(pooled, cost);
    console.log('  ' + 'OVERALL'.padEnd(8) + String(st.trades).padStart(8) + fmt(st.winRate, 1).padStart(8) +
      fmt(st.netR, 2).padStart(10) + fmt(st.avgR, 3).padStart(9) + fmt(st.netPF, 2).padStart(8) +
      '  (both engines pooled)');
  }

  const payload = {
    generatedAt: new Date().toISOString(),
    harness: 'backtest/dailySwing.js',
    rules: {
      lookahead: 'none � engine sees sessions[0..i]',
      fill: ENTRY_MODE === 'close' ? 'signal-day close (MOC simulation)' : 'session i open (next-day open)',
      plan: 're-derived at the fill; targets re-anchored +10%/+25%, stop preserved',
      ties: 'stop first',
      hold: 'up to ' + MAX_HOLD + ' sessions, multi-session by design',
      cost: 'round trip charged ONCE in R',
    },
    universe: { requested: symbols.length, withData: data.length, source: 'data/ohlcv_3y' },
    index: indexSessions ? 'NIFTYBEES daily (ETF proxy)' : null,
    costs: COSTS,
    entryMode: ENTRY_MODE,
    engines: runs.map((r) => ({
      key: r.key, costBps: r.cost, signals: r.signals, refusals: r.gates,
      stats: r.stats,
      trades: r.cost === COSTS[COSTS.length - 1] ? r.trades : undefined,
    })),
    overall: Object.fromEntries(COSTS.map((c) => {
      const pooled = runs.filter((x) => x.cost === c).flatMap((r) => r.trades);
      return [String(c), summarise(pooled, c)];
    })),
  };
  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, JSON.stringify(payload, null, 1));
  console.log('\nwrote ' + path.relative(ROOT, OUT));
}

if (require.main === module) main();
module.exports = { main, followDaily, summarise, readSessions, toBars };

