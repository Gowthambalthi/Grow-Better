'use strict';

const fs = require('fs');
const path = require('path');
const { Swing } = require('../strategy-core/swingTrend');
const daily = require('../strategy-core/dailyBars');

const ROOT = path.resolve(__dirname, '..');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');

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

const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
const indexSessions = readSessions(INDEX_FILE);
const COST_BPS = 28.0; // 0.28% round trip Zerodha/NSE delivery

function runStudy(config) {
  const {
    retracePct = 4.0,
    maxLeg = 3,
    allowCoCh = false,
    stopMode = 'coc',
    entryMode = 'open', // 'open' or 'limit'
    targetMode = 'time', // 'time', '2r', '3r', '8pct'
    maxHold = 30,
    minRS = 10,
    maxChaseATR = 0.8,
  } = config;

  let trades = [];

  for (const sym of uni) {
    const sessions = readSessions(path.join(DAILY_DIR, sym + '.json'));
    if (!sessions) continue;
    const n = sessions.length;

    // Precalculate ATR and EMAs
    const closes = sessions.map(s => s.close);
    const ema50 = [];
    const ema200 = [];
    let v50 = closes[0], v200 = closes[0];
    const m50 = 2 / 51, m200 = 2 / 201;
    for (let i = 0; i < n; i++) {
      v50 = i === 0 ? closes[i] : (closes[i] - v50) * m50 + v50;
      v200 = i === 0 ? closes[i] : (closes[i] - v200) * m200 + v200;
      ema50.push(v50);
      ema200.push(v200);
    }

    const sw = new Swing({ retrace_threshold_pct: retracePct });
    const signals = {};

    sw.on_breakout = (s, ev) => {
      if (s.trend === 'UP') {
        signals[ev.date] = {
          type: 'BOS',
          level: ev.breakout_level,
          coc: ev.coc,
          leg: ev.leg_count,
        };
      }
    };

    sw.on_reversal = (s, ev) => {
      if (allowCoCh && ev.trend === 'UP') {
        signals[ev.date] = {
          type: 'COCH',
          level: ev.reversal_level,
          coc: s.coc,
          leg: 0,
        };
      }
    };

    for (let i = 0; i < n; i++) {
      sw.identify(sessions[i].date, sessions[i].high, sessions[i].low, sessions[i].close);
    }

    let busyUntil = -1;
    for (let i = 200; i < n - 1; i++) {
      if (i <= busyUntil) continue;
      const day = sessions[i];
      if (!signals[day.date]) continue;

      const sig = signals[day.date];
      if (sig.type === 'BOS' && maxLeg && sig.leg > maxLeg) continue;

      const cl = day.close;
      const level = sig.level;
      const coc = sig.coc;
      if (!coc || coc >= cl) continue;

      const atr14 = daily.sessionAtr(sessions.slice(0, i + 1), 14);
      if (!(atr14 > 0)) continue;

      if (cl > level + maxChaseATR * atr14) continue;

      const rng = day.high - day.low;
      if (rng > 0) {
        const loc = (cl - day.low) / rng;
        const wick = (day.high - Math.max(day.open, cl)) / rng;
        if (loc < 0.60 || wick > 0.35) continue;
      }

      if (!(cl > ema50[i] && ema50[i] > ema200[i])) continue;

      // RS & Index check
      const idx = daily.indexThrough(indexSessions, day.date);
      if (idx && idx.length > 200) {
        const iNow = idx[idx.length - 1];
        const iThen = idx[idx.length - 61];
        const iCloses = idx.map(s => s.close);
        const iEma50 = daily.ema(iCloses.slice(-120), 50);
        if (iEma50 && iNow.close < iEma50) continue;
        if (iThen && sessions[i - 60]) {
          const sRet = ((cl / sessions[i - 60].close) - 1) * 100;
          const iRet = ((iNow.close / iThen.close) - 1) * 100;
          if (sRet - iRet < minRS) continue;
        }
      }

      // Entry
      let fillBar = -1;
      let entry = 0;
      if (entryMode === 'open') {
        fillBar = i + 1;
        entry = sessions[fillBar].open;
      } else if (entryMode === 'limit') {
        for (let w = 1; w <= 5; w++) {
          const bIdx = i + w;
          if (bIdx >= n) break;
          if (sessions[bIdx].low <= level) {
            fillBar = bIdx;
            entry = Math.min(level, sessions[bIdx].open);
            break;
          }
        }
      }
      if (fillBar === -1 || fillBar >= n) continue;

      let stop;
      if (stopMode === 'coc') stop = coc * 0.9975;
      else if (stopMode === 'atr') stop = entry - 2.0 * atr14;
      else if (stopMode === 'hybrid') stop = Math.max(coc * 0.9975, entry - 2.0 * atr14);

      if (entry <= stop) continue;
      const risk = entry - stop;
      const riskPct = (risk / entry) * 100;
      if (riskPct < 1.0 || riskPct > 15.0) continue;

      // Follow forward
      let exitP = null;
      let exitR = null;
      let held = 0;
      const endBar = Math.min(n, fillBar + maxHold + 1);

      for (let bi = fillBar + 1; bi < endBar; bi++) {
        held = bi - fillBar;
        const b = sessions[bi];
        if (b.low <= stop) {
          exitP = stop; exitR = 'STOP'; break;
        }
        if (targetMode === '2r') {
          if (b.high >= entry + 2.0 * risk) { exitP = entry + 2.0 * risk; exitR = 'T2R'; break; }
        } else if (targetMode === '3r') {
          if (b.high >= entry + 3.0 * risk) { exitP = entry + 3.0 * risk; exitR = 'T3R'; break; }
        } else if (targetMode === '8pct') {
          if (b.high >= entry * 1.08) { exitP = entry * 1.08; exitR = 'T8%'; break; }
        }
      }

      if (!exitP) {
        const lastIdx = Math.min(n - 1, fillBar + maxHold);
        exitP = sessions[lastIdx].close;
        exitR = 'MAX_HOLD';
        held = lastIdx - fillBar;
      }

      busyUntil = fillBar + held;
      const gross = ((exitP - entry) / entry) * 100;
      const net = gross - (COST_BPS / 100);
      const r = (entry * (net / 100)) / risk;

      trades.push({
        r,
        isIS: sessions[fillBar].date < '2025-09-15',
        reason: exitR,
      });
    }
  }

  const nT = trades.length;
  if (!nT) return console.log(config.name + ': 0 trades');
  const wins = trades.filter(t => t.r > 0);
  const wr = (wins.length / nT) * 100;
  const netR = trades.reduce((a, b) => a + b.r, 0);
  const avgR = netR / nT;
  const posR = wins.reduce((a, b) => a + b.r, 0);
  const negR = trades.filter(t => t.r <= 0).reduce((a, b) => a + Math.abs(b.r), 0);
  const pf = negR > 0 ? posR / negR : Infinity;

  const isT = trades.filter(t => t.isIS);
  const oosT = trades.filter(t => !t.isIS);
  const isPos = isT.filter(t => t.r > 0).reduce((a, b) => a + b.r, 0);
  const isNeg = isT.filter(t => t.r <= 0).reduce((a, b) => a + Math.abs(b.r), 0);
  const isPF = isNeg > 0 ? isPos / isNeg : Infinity;

  const oosPos = oosT.filter(t => t.r > 0).reduce((a, b) => a + b.r, 0);
  const oosNeg = oosT.filter(t => t.r <= 0).reduce((a, b) => a + Math.abs(b.r), 0);
  const oosPF = oosNeg > 0 ? oosPos / oosNeg : Infinity;

  console.log(config.name.padEnd(45) +
    ' N:' + String(nT).padStart(5) +
    ' (' + (nT / 150).toFixed(2) + '/wk)' +
    ' win%:' + wr.toFixed(1).padStart(6) +
    ' netR:' + netR.toFixed(1).padStart(8) +
    ' avgR:' + avgR.toFixed(3).padStart(7) +
    ' PF:' + pf.toFixed(2).padStart(6) +
    ' IS:' + isPF.toFixed(2).padStart(6) +
    ' OOS:' + oosPF.toFixed(2).padStart(6));
}

const configs = [
  { name: 'SwingTrend BOS leg<=3 retrace=3% (time)', retracePct: 3.0, maxLeg: 3, targetMode: 'time', entryMode: 'open' },
  { name: 'SwingTrend BOS leg<=3 retrace=4% (time)', retracePct: 4.0, maxLeg: 3, targetMode: 'time', entryMode: 'open' },
  { name: 'SwingTrend BOS leg<=3 retrace=5% (time)', retracePct: 5.0, maxLeg: 3, targetMode: 'time', entryMode: 'open' },
  { name: 'SwingTrend BOS leg<=2 retrace=4% (time)', retracePct: 4.0, maxLeg: 2, targetMode: 'time', entryMode: 'open' },
  { name: 'SwingTrend BOS leg<=1 retrace=4% (time)', retracePct: 4.0, maxLeg: 1, targetMode: 'time', entryMode: 'open' },
  { name: 'SwingTrend BOS+COCH retrace=4% (time)', retracePct: 4.0, maxLeg: 3, allowCoCh: true, targetMode: 'time', entryMode: 'open' },
  { name: 'SwingTrend BOS limit_sph retrace=4% (time)', retracePct: 4.0, maxLeg: 3, targetMode: 'time', entryMode: 'limit' },
  { name: 'SwingTrend BOS limit_sph retrace=3% (time)', retracePct: 3.0, maxLeg: 3, targetMode: 'time', entryMode: 'limit' },
  { name: 'SwingTrend BOS leg<=3 retrace=4% (2R)', retracePct: 4.0, maxLeg: 3, targetMode: '2r', entryMode: 'open' },
];

console.log('Testing SwingTrend on 925 NSE stocks with 28 bps friction...\n');
for (const cfg of configs) runStudy(cfg);
