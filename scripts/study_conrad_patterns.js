'use strict';

const fs = require('fs');
const path = require('path');
const patterns = require('../strategy-core/patterns');
const daily = require('../strategy-core/dailyBars');

const ROOT = path.resolve(__dirname, '..');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const INDEX_FILE = path.join(DAILY_DIR, 'NIFTYBEES.json');
const COST_BPS = 28.0;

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

function testMeasuredMoves() {
  console.log('Testing Conrad Alvin Lim Measured Moves across 925 NSE stocks (28 bps friction)...');
  
  function runVariant(name, entryMode, exitMode, minRS = 0, stage2Only = false) {
    const stats = { n: 0, wins: 0, netR: 0, avgRisk: 0, posR: 0, negR: 0 };
    
    // Index EMA50 for market gate
    const indexSessions = readSessions(INDEX_FILE);
    const idx_dict = indexSessions ? Object.fromEntries(indexSessions.map(s => [s.date, s.close])) : {};
    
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
        ema50.push(v50); ema200.push(v200);
      }

      let busyUntil = -1;
      for (let i = 120; i < n - 1; i++) {
        if (i <= busyUntil) continue;
        const cl = sessions[i].close;
        const dt = sessions[i].date;
        
        if (stage2Only && !(cl > ema50[i] && ema50[i] > ema200[i])) continue;
        
        // Relative Strength
        if (minRS > 0 && i >= 60 && dt in idx_dict && sessions[i - 60]) {
          const pDt = sessions[i - 60].date;
          if (pDt in idx_dict) {
            const sRet = ((cl / sessions[i - 60].close) - 1) * 100;
            const iRet = ((idx_dict[dt] / idx_dict[pDt]) - 1) * 100;
            if (sRet - iRet < minRS) continue;
          }
        }

        const window = sessions.slice(0, i + 1);
        const pat = patterns.detect(window, {
          patternAllow: ['flag', 'cupHandle', 'rectangle', 'ascendingTriangle', 'doubleBottom'],
          maxFromHighPct: 25,
        });
        if (!pat) continue;

        let fillBar = -1;
        let entry = 0;

        if (entryMode === 'breakout_open') {
          // Conrad Phase 1: Enter on open right after breakout
          fillBar = i + 1;
          entry = sessions[fillBar].open;
        } else if (entryMode === 'retest_bounce') {
          // Conrad Phase 3 & 4: Enter on limit pullback retesting the neckline (Point D)
          for (let w = 1; w <= 5; w++) {
            const bIdx = i + w;
            if (bIdx >= n) break;
            if (sessions[bIdx].low <= pat.level) {
              fillBar = bIdx;
              entry = Math.min(pat.level, sessions[bIdx].open);
              break;
            }
          }
        }

        if (fillBar === -1 || fillBar >= n) continue;

        // Stop sits below pattern opposite extreme / pullback low
        const stop = pat.stop;
        if (entry <= stop) continue;

        const risk = entry - stop;
        const riskPct = (risk / entry) * 100;
        if (riskPct < 1.0 || riskPct > 15.0) continue;

        const target = pat.target;

        let exitP = null, held = 0;
        for (let bi = fillBar + 1; bi < Math.min(n, fillBar + 31); bi++) {
          held = bi - fillBar;
          const b = sessions[bi];
          if (b.low <= stop) { exitP = stop; break; }
          if (exitMode === 'measured_move' && b.high >= target) { exitP = target; break; }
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

        stats.n++;
        if (r > 0) { stats.wins++; stats.posR += r; }
        else { stats.negR += Math.abs(r); }
        stats.netR += r;
        stats.avgRisk += riskPct;
      }
    }
    
    const wr = stats.n ? (stats.wins / stats.n) * 100 : 0;
    const pf = stats.negR > 0 ? stats.posR / stats.negR : 999;
    const callsWk = stats.n / 150.0;
    const avgRisk = stats.n ? stats.avgRisk / stats.n : 0;
    
    console.log(
      name.padEnd(52) + ' | ' +
      String(stats.n).padStart(5) + ' | ' +
      callsWk.toFixed(2).padStart(8) + ' | ' +
      (wr.toFixed(1) + '%').padStart(5) + ' | ' +
      (stats.netR.toFixed(1) + 'R').padStart(8) + ' | ' +
      pf.toFixed(2).padStart(5) + ' | ' +
      (avgRisk.toFixed(1) + '%').padStart(8)
    );
  }

  console.log('\n--- COMPARING CONRAD ENTRY & EXIT VARIATIONS (28 bps friction) ---');
  console.log('VARIANT'.padEnd(52) + ' | TRADES| CALLS/WK | WIN% |   NET R  |  PF   | AVG RISK%');
  console.log('-'.repeat(105));

  runVariant('1. Phase 1 Breakout Open + Measured Move', 'breakout_open', 'measured_move', 0, false);
  runVariant('2. Phase 1 Breakout Open + 30d Time Exit', 'breakout_open', 'time_exit', 0, false);
  runVariant('3. Phase 4 Retest Bounce (Limit) + Measured Move', 'retest_bounce', 'measured_move', 0, false);
  runVariant('4. Phase 4 Retest Bounce (Limit) + 30d Time Exit', 'retest_bounce', 'time_exit', 0, false);
  runVariant('5. Retest Bounce + Stage 2 + RS >= 10% (Measured)', 'retest_bounce', 'measured_move', 10, true);
  runVariant('6. Retest Bounce + Stage 2 + RS >= 10% (30d Time)', 'retest_bounce', 'time_exit', 10, true);
  runVariant('7. Retest Bounce + Stage 2 + RS >= 15% (30d Time)', 'retest_bounce', 'time_exit', 15, true);
}

testMeasuredMoves();
