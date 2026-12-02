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
const COST_BPS = 28.0;

function evaluate(name, retracePct, targetPct, targetMode, maxLeg, minRS, stopType = 'coc') {
  let trades = [];
  for (const sym of uni) {
    const sessions = readSessions(path.join(DAILY_DIR, sym + '.json'));
    if (!sessions) continue;
    const n = sessions.length;
    const closes = sessions.map(s => s.close);
    const ema50 = [], ema200 = [];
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
      if (s.trend === 'UP') signals[ev.date] = { level: ev.breakout_level, coc: ev.coc, leg: ev.leg_count };
    };
    for (let i = 0; i < n; i++) sw.identify(sessions[i].date, sessions[i].high, sessions[i].low, sessions[i].close);

    let busyUntil = -1;
    for (let i = 200; i < n - 1; i++) {
      if (i <= busyUntil) continue;
      const day = sessions[i];
      if (!signals[day.date]) continue;
      const sig = signals[day.date];
      if (maxLeg && sig.leg > maxLeg) continue;
      const cl = day.close;
      const coc = sig.coc;
      if (!coc || coc >= cl) continue;
      const atr14 = daily.sessionAtr(sessions.slice(0, i + 1), 14);
      if (!(atr14 > 0) || cl > sig.level + 0.8 * atr14) continue;
      const rng = day.high - day.low;
      if (rng > 0) {
        const loc = (cl - day.low) / rng;
        const wick = (day.high - Math.max(day.open, cl)) / rng;
        if (loc < 0.60 || wick > 0.35) continue;
      }
      if (!(cl > ema50[i] && ema50[i] > ema200[i])) continue;
      if (minRS) {
        const idx = daily.indexThrough(indexSessions, day.date);
        if (idx && idx.length > 200) {
          const iNow = idx[idx.length - 1];
          const iThen = idx[idx.length - 61];
          const iEma50 = daily.ema(idx.map(s => s.close).slice(-120), 50);
          if (iEma50 && iNow.close < iEma50) continue;
          if (iThen && sessions[i - 60]) {
            const sRet = ((cl / sessions[i - 60].close) - 1) * 100;
            const iRet = ((iNow.close / iThen.close) - 1) * 100;
            if (sRet - iRet < minRS) continue;
          }
        }
      }

      const fillBar = i + 1;
      const entry = sessions[fillBar].open;
      let stop = coc * 0.9975;
      if (stopType === '4pct') stop = entry * 0.96;
      else if (stopType === '1.5atr') stop = entry - 1.5 * atr14;
      else if (stopType === 'hybrid_tight') stop = Math.max(coc * 0.9975, entry * 0.96);

      if (entry <= stop) continue;
      const risk = entry - stop;
      const riskPct = (risk / entry) * 100;
      if (riskPct < 1.0 || riskPct > 18.0) continue;

      let exitP = null, held = 0;
      for (let bi = fillBar + 1; bi < Math.min(n, fillBar + 31); bi++) {
        held = bi - fillBar;
        const b = sessions[bi];
        if (b.low <= stop) { exitP = stop; break; }
        if (targetMode === 'pct' && b.high >= entry * (1 + targetPct / 100)) {
          exitP = entry * (1 + targetPct / 100); break;
        } else if (targetMode === 'r' && b.high >= entry + targetPct * risk) {
          exitP = entry + targetPct * risk; break;
        }
      }
      if (!exitP) {
        const lastIdx = Math.min(n - 1, fillBar + 30);
        exitP = sessions[lastIdx].close;
        held = lastIdx - fillBar;
      }
      busyUntil = fillBar + held;
      const gross = ((exitP - entry) / entry) * 100;
      const net = gross - (COST_BPS / 100);
      const r = (entry * (net / 100)) / risk;
      trades.push({ r, isIS: sessions[fillBar].date < '2025-09-15', riskPct });
    }
  }
  const nT = trades.length;
  if (!nT) return console.log(name + ': 0 trades');
  const wins = trades.filter(t => t.r > 0);
  const wr = (wins.length / nT) * 100;
  const netR = trades.reduce((a, b) => a + b.r, 0);
  const posR = wins.reduce((a, b) => a + b.r, 0);
  const negR = trades.filter(t => t.r <= 0).reduce((a, b) => a + Math.abs(b.r), 0);
  const pf = negR > 0 ? posR / negR : 999;
  const isT = trades.filter(t => t.isIS);
  const oosT = trades.filter(t => !t.isIS);
  const isPF = (isT.filter(t=>t.r>0).reduce((a,b)=>a+b.r,0) / (isT.filter(t=>t.r<=0).reduce((a,b)=>a+Math.abs(b.r),0) || 0.0001));
  const oosPF = (oosT.filter(t=>t.r>0).reduce((a,b)=>a+b.r,0) / (oosT.filter(t=>t.r<=0).reduce((a,b)=>a+Math.abs(b.r),0) || 0.0001));
  const avgRisk = trades.reduce((a, b) => a + b.riskPct, 0) / nT;

  console.log(
    name.padEnd(46) + 
    ' N:' + String(nT).padStart(4) + ' (' + (nT/150).toFixed(2) + '/w)' +
    ' WR:' + wr.toFixed(1).padStart(5) + '%' +
    ' NetR:' + netR.toFixed(1).padStart(7) + 'R' +
    ' PF:' + pf.toFixed(2).padStart(5) +
    ' IS:' + isPF.toFixed(2).padStart(5) +
    ' OOS:' + oosPF.toFixed(2).padStart(5) +
    ' AvgRisk:' + avgRisk.toFixed(1) + '%'
  );
}

console.log('=== COMPARING 8% VARIATIONS vs SWEET SPOTS (28 bps friction) ===');
evaluate('1. Retrace 8%, Stop CoCh, Tgt 8%', 8.0, 8.0, 'pct', 3, 10, 'coc');
evaluate('2. Retrace 8%, Stop CoCh, Tgt 15%', 8.0, 15.0, 'pct', 3, 10, 'coc');
evaluate('3. Retrace 8%, Stop CoCh, Tgt 2R', 8.0, 2.0, 'r', 3, 10, 'coc');
evaluate('4. Retrace 8%, Stop CoCh, Time 30d', 8.0, 0, 'time', 3, 10, 'coc');
evaluate('5. Retrace 4%, Stop CoCh, Tgt 8%', 4.0, 8.0, 'pct', 4, 10, 'coc');
evaluate('6. Retrace 4%, Stop 4%, Tgt 8% (2:1 R:R)', 4.0, 8.0, 'pct', 3, 10, '4pct');
evaluate('7. Retrace 4%, Stop 1.5 ATR, Tgt 8%', 4.0, 8.0, 'pct', 3, 10, '1.5atr');
evaluate('8. Retrace 4%, Stop Hybrid, Tgt 8%', 4.0, 8.0, 'pct', 3, 10, 'hybrid_tight');
evaluate('9. Retrace 3.5%, Stop CoCh, Time 30d (Legs 1-3)', 3.5, 0, 'time', 3, 10, 'coc');
evaluate('10. Retrace 3.5%, Stop CoCh, Time 30d (Legs 2-3)', 3.5, 0, 'time', 3, 15, 'coc');
