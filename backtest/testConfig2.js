'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const daily = require('../strategy-core/dailyBars');

const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');

const MAX_HOLD = 30;
const MIN_RISK_PCT = 0.5;
const MAX_RISK_PCT = 8;
const COST_BPS = 12.5;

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

function followDaily(sessions, signal, entryIndex, maxHold) {
  const bar = sessions[entryIndex];
  if (!bar) return null;
  const entry = bar.open;
  const stop = signal.invalidationForFill != null ? signal.invalidationForFill : signal.invalidation;
  if (stop == null) return { rejected: 'NO_INVALIDATION' };
  if (entry <= stop) return { rejected: 'FILL_INVERTED' };

  const risk = entry - stop;
  const riskPct = (risk / entry) * 100;
  if (riskPct < MIN_RISK_PCT) return { rejected: 'FILL_TOO_TIGHT' };
  if (riskPct > MAX_RISK_PCT) return { rejected: 'FILL_TOO_WIDE' };

  const decEntry = Number(signal.entry) > 0 ? Number(signal.entry) : entry;
  const cands = Array.isArray(signal.targetCandidates) ? signal.targetCandidates : [];
  const pctOf = (price, fallbackPct) => (Number(price) > 0 ? (Number(price) / decEntry) - 1 : fallbackPct / 100);
  const t1 = entry * (1 + pctOf(cands[0], 10));
  const t2 = entry * (1 + pctOf(cands[1], 25));
  const rOf = (price) => (price - entry) / risk;

  const end = Math.min(sessions.length, entryIndex + maxHold + 1);
  for (let i = entryIndex + 1; i < end; i++) {
    const s = sessions[i];
    const held = i - entryIndex;

    if (s.low <= stop) {
      return { entry, exit: stop, outcome: 'STOP', r: rOf(stop), riskPct, sessionsHeld: held, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: bar.date };
    }
    if (s.high >= t2) {
      return { entry, exit: t2, outcome: 'T2', r: rOf(t2), riskPct, sessionsHeld: held, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: bar.date };
    }
    if (s.high >= t1) {
      return { entry, exit: t1, outcome: 'T1', r: rOf(t1), riskPct, sessionsHeld: held, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: bar.date };
    }
  }
  const lastIdx = Math.min(sessions.length - 1, end - 1);
  const s = sessions[lastIdx];
  return { entry, exit: s.close, outcome: 'MAX_HOLD', r: rOf(s.close), riskPct, sessionsHeld: lastIdx - entryIndex, exitSession: s.date, stopR: rOf(stop), t1, t2, entrySession: bar.date };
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

function runConfig(config, maxSymbols = 200) {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const symbols = uni.slice(0, maxSymbols);
  const indexSessions = readSessions(INDEX_FILE);

  const data = [];
  for (const symbol of symbols) {
    const sessions = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (sessions) data.push({ symbol, sessions });
  }

  const engineMod = require('../strategies/ai/swingPullbackInTrend');
  const eng = engineMod.createEngine(Object.assign({ indexSessions }, config));
  
  const trades = [];
  const gates = {};
  let signals = 0;

  for (const { symbol, sessions } of data) {
    const bars = toBars(sessions);
    let busyUntil = -1;
    for (let i = 210; i < bars.length - 1; i++) {
      let sig;
      try { sig = eng.onBar(bars, i); } catch (_) { continue; }
      if (!sig) continue;
      if (sig.ok === false) { gates[sig.gate] = (gates[sig.gate] || 0) + 1; continue; }
      if (i <= busyUntil) continue;
      signals += 1;
      const trade = followDaily(sessions, sig, i, MAX_HOLD);
      if (!trade) continue;
      if (trade.rejected) { gates[trade.rejected] = (gates[trade.rejected] || 0) + 1; continue; }
      busyUntil = Math.max(busyUntil, i + trade.sessionsHeld);
      trades.push(Object.assign({ symbol, setup: sig.setup, decisionDay: sig.setupData.decisionDay }, trade));
    }
  }

  return { trades, gates, signals, stats: summarise(trades, COST_BPS) };
}

function fmt(n, dp = 2) {
  if (n == null) return '---';
  if (!isFinite(n)) return '8';
  return Number(n).toFixed(dp);
}

// Focused tests around best config: ATR 1.0x, 2R/3R
const configs = [
  // Base best
  { name: 'Base: ATR 1.0, 2R/3R, tol 1.0', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0 },
  
  // Tighter pullback
  { name: 'ATR 1.0, 2R/3R, tol 0.5%', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 0.5 },
  { name: 'ATR 1.0, 2R/3R, tol 0.8%', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 0.8 },
  { name: 'ATR 1.0, 2R/3R, tol 1.2%', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.2 },
  
  // Different targets
  { name: 'ATR 1.0, 1.5R/3R', atrStopMult: 1.0, riskReward: 1.5, target2R: 3.0, pullbackTolPct: 1.0 },
  { name: 'ATR 1.0, 2.5R/3.5R', atrStopMult: 1.0, riskReward: 2.5, target2R: 3.5, pullbackTolPct: 1.0 },
  { name: 'ATR 1.0, 2R/4R', atrStopMult: 1.0, riskReward: 2.0, target2R: 4.0, pullbackTolPct: 1.0 },
  
  // RSI filters
  { name: 'ATR 1.0, 2R/3R, RSI 60/40', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, rsiLongMax: 60, rsiShortMin: 40 },
  { name: 'ATR 1.0, 2R/3R, RSI 70/30', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, rsiLongMax: 70, rsiShortMin: 30 },
  { name: 'ATR 1.0, 2R/3R, no RSI', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, rsiLongMax: 100, rsiShortMin: 0 },
  
  // Relative strength
  { name: 'ATR 1.0, 2R/3R, RS 5%', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, rsMin: 0.05 },
  { name: 'ATR 1.0, 2R/3R, RS 2%', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, rsMin: 0.02 },
  { name: 'ATR 1.0, 2R/3R, no RS', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, rsMin: 0 },
  
  // ATR percentile
  { name: 'ATR 1.0, 2R/3R, ATR 30-80', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, atrPercentileMin: 30, atrPercentileMax: 80 },
  { name: 'ATR 1.0, 2R/3R, ATR 50-70', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, atrPercentileMin: 50, atrPercentileMax: 70 },
  { name: 'ATR 1.0, 2R/3R, no ATR pct', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, atrPercentileMin: 0, atrPercentileMax: 100 },
  
  // Volume
  { name: 'ATR 1.0, 2R/3R, vol 0.7', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, volConfirmRatio: 0.7 },
  { name: 'ATR 1.0, 2R/3R, no vol', atrStopMult: 1.0, riskReward: 2.0, target2R: 3.0, pullbackTolPct: 1.0, volConfirmRatio: 1.5 },
];

console.log('Testing ' + configs.length + ' configurations on 200 symbols...\n');

for (const cfg of configs) {
  const start = Date.now();
  const res = runConfig(cfg, 200);
  const st = res.stats;
  const oc = Object.entries(st.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join(' ');
  const time = ((Date.now() - start) / 1000).toFixed(1);
  console.log(cfg.name.padEnd(40) + 
    ' trades:' + String(st.trades).padStart(5) + 
    ' win%:' + fmt(st.winRate, 1).padStart(6) + 
    ' netR:' + fmt(st.netR, 1).padStart(8) + 
    ' PF:' + fmt(st.netPF, 2).padStart(6) + 
    ' avgR:' + fmt(st.avgR, 3).padStart(7) + 
    ' ' + oc);
}
console.log('\nDone.');
