'use strict';

/**
 * scripts/deep_research_cup_ihs_rsi.js
 *
 * Deep quantitative research on Cup & Handle and Inverse Head & Shoulders:
 * 1. Why naive Cup & Handle / Inverse H&S fails (stop rate, drawdown, holding period).
 * 2. RSI distribution on Winners vs Losers (RSI at breakout, RSI divergence, RSI 14-day slope).
 * 3. Exact RSI sweet spot that turns Cup & Handle and Inverse H&S into high-conviction winning setups.
 * 4. Target dates & holding duration: how many bars to target vs stop.
 * 5. Full in-sample vs out-of-sample statistical audit.
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE_PATH = path.join(ROOT, 'data', 'universe_filtered.json');
const NIFTY_PATH = path.join(DAILY_DIR, 'NIFTYBEES.json');

const { PATTERNS } = require('../strategy-core/patternLibrary');
const cupAndHandle = PATTERNS.cupHandle.fn;
const inverseHeadShoulders = PATTERNS.inverseHS.fn;

// RSI calculation
function calcRsi(closes, period = 14) {
  const n = closes.length;
  const rsi = new Float64Array(n);
  if (n < period + 1) return rsi;

  let gain = 0, loss = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i] - closes[i - 1];
    if (d > 0) gain += d; else loss -= d;
  }
  let avgG = gain / period;
  let avgL = loss / period;
  rsi[period] = avgL === 0 ? 100 : 100 - (100 / (1 + (avgG / avgL)));

  for (let i = period + 1; i < n; i++) {
    const d = closes[i] - closes[i - 1];
    const g = d > 0 ? d : 0;
    const l = d < 0 ? -d : 0;
    avgG = (avgG * (period - 1) + g) / period;
    avgL = (avgL * (period - 1) + l) / period;
    rsi[i] = avgL === 0 ? 100 : 100 - (100 / (1 + (avgG / avgL)));
  }
  return rsi;
}

// ATR calculation
function calcAtr(highs, lows, closes, period = 14) {
  const n = closes.length;
  const atr = new Float64Array(n);
  if (n < period + 1) return atr;
  const tr = new Float64Array(n);
  tr[0] = highs[0] - lows[0];
  for (let i = 1; i < n; i++) {
    const hl = highs[i] - lows[i];
    const hc = Math.abs(highs[i] - closes[i - 1]);
    const lc = Math.abs(lows[i] - closes[i - 1]);
    tr[i] = Math.max(hl, hc, lc);
  }
  let sum = 0;
  for (let i = 0; i < period; i++) sum += tr[i];
  atr[period - 1] = sum / period;
  for (let i = period; i < n; i++) {
    atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period;
  }
  return atr;
}

async function runResearch() {
  console.log('=' .repeat(90));
  console.log('  DEEP RESEARCH: CUP & HANDLE & INVERSE HEAD-AND-SHOULDERS + RSI CALIBRATION');
  console.log('=' .repeat(90));

  const univ = JSON.parse(fs.readFileSync(UNIVERSE_PATH, 'utf8'));
  const symbols = univ.stocks.map((s) => s.symbol);

  // Load NIFTY for RS calculation
  let niftyDates = [], niftyCloses = [];
  if (fs.existsSync(NIFTY_PATH)) {
    const nd = JSON.parse(fs.readFileSync(NIFTY_PATH, 'utf8'));
    niftyDates = nd.candles.map((c) => c[0].slice(0, 10));
    niftyCloses = nd.candles.map((c) => c[4]);
  }
  const niftyMap = {};
  for (let i = 0; i < niftyDates.length; i++) niftyMap[niftyDates[i]] = niftyCloses[i];

  const files = fs.readdirSync(DAILY_DIR).filter((f) => f.endsWith('.json') && f !== 'NIFTYBEES.json');
  console.log(`Scanning ${files.length} stocks across 3 years...`);

  const cupTrades = [];
  const ihsTrades = [];

  for (const f of files) {
    const sym = f.replace('.json', '');
    const p = path.join(DAILY_DIR, f);
    let d;
    try {
      d = JSON.parse(fs.readFileSync(p, 'utf8'));
    } catch (_) {
      continue;
    }
    const candles = d.candles || [];
    if (candles.length < 220) continue;

    const dates = candles.map((c) => c[0].slice(0, 10));
    const opens = candles.map((c) => c[1]);
    const highs = candles.map((c) => c[2]);
    const lows = candles.map((c) => c[3]);
    const closes = candles.map((c) => c[4]);
    const vols = candles.map((c) => c[5]);
    const n = candles.length;

    const rsi14 = calcRsi(closes, 14);
    const atr14 = calcAtr(highs, lows, closes, 14);

    const sessions = candles.map((c) => ({
      date: c[0].slice(0, 10),
      open: c[1],
      high: c[2],
      low: c[3],
      close: c[4],
      volume: c[5]
    }));

    // Scan bars
    for (let i = 65; i < n - 35; i++) {
      const decisionDay = dates[i];
      const curC = closes[i];
      const curRsi = rsi14[i];
      const curAtr = atr14[i];
      if (curAtr <= 0 || isNaN(curRsi)) continue;

      // Prior 60-day Relative Strength vs NIFTY
      let rs60 = 0;
      if (i >= 60 && niftyMap[decisionDay] && niftyMap[dates[i - 60]]) {
        const stockRet = (curC - closes[i - 60]) / closes[i - 60];
        const nRet = (niftyMap[decisionDay] - niftyMap[dates[i - 60]]) / niftyMap[dates[i - 60]];
        rs60 = (stockRet - nRet) * 100;
      }

      // 52-week high proximity
      const w52Start = Math.max(0, i - 250);
      let high52 = -Infinity;
      for (let k = w52Start; k < i; k++) if (highs[k] > high52) high52 = highs[k];
      const dist52w = high52 > 0 ? ((curC - high52) / high52) * 100 : -99;

      // Window for pattern detection
      const win = sessions.slice(0, i + 1);

      // 1. Check Cup & Handle
      const ch = cupAndHandle(win, { maxLen: 90, minLen: 25 });
      if (ch && curC > ch.rim * 0.998 && ch.quality > 0.45) {
        // Evaluate forward trade: target +8%, stop 2xATR, max hold 30 bars
        const entryP = opens[i + 1];
        const targetP = entryP * 1.08;
        const stopP = entryP - 2.0 * curAtr;
        const structStopP = Math.min(ch.handleLow, entryP - 1.0 * curAtr); // handle low stop

        let outcome = 'TIME_EXIT';
        let exitP = closes[Math.min(n - 1, i + 31)];
        let barsHeld = 30;

        for (let f = i + 1; f <= Math.min(n - 1, i + 31); f++) {
          if (lows[f] <= stopP) {
            outcome = 'STOP';
            exitP = stopP;
            barsHeld = f - i;
            break;
          }
          if (highs[f] >= targetP) {
            outcome = 'TARGET';
            exitP = targetP;
            barsHeld = f - i;
            break;
          }
        }

        const netPct = (exitP - entryP) / entryP - 0.0028;
        const isWin = outcome === 'TARGET';

        cupTrades.push({
          sym,
          date: decisionDay,
          entryP,
          curRsi,
          rs60,
          dist52w,
          depthPct: ch.depthPct,
          handleDepthPct: ch.handleDepthPct,
          quality: ch.quality,
          outcome,
          isWin,
          netPct: netPct * 100,
          barsHeld,
          isOos: decisionDay >= '2025-04-01'
        });
      }

      // 2. Check Inverse Head & Shoulders
      const ihs = inverseHeadShoulders(win, { win: 70 });
      if (ihs && ihs.hit) {
        const entryP = opens[i + 1];
        const targetP = entryP * 1.08;
        const stopP = entryP - 2.0 * curAtr;

        let outcome = 'TIME_EXIT';
        let exitP = closes[Math.min(n - 1, i + 31)];
        let barsHeld = 30;

        for (let f = i + 1; f <= Math.min(n - 1, i + 31); f++) {
          if (lows[f] <= stopP) {
            outcome = 'STOP';
            exitP = stopP;
            barsHeld = f - i;
            break;
          }
          if (highs[f] >= targetP) {
            outcome = 'TARGET';
            exitP = targetP;
            barsHeld = f - i;
            break;
          }
        }

        const netPct = (exitP - entryP) / entryP - 0.0028;
        const isWin = outcome === 'TARGET';

        ihsTrades.push({
          sym,
          date: decisionDay,
          entryP,
          curRsi,
          rs60,
          dist52w,
          outcome,
          isWin,
          netPct: netPct * 100,
          barsHeld,
          isOos: decisionDay >= '2025-04-01'
        });
      }
    }
  }

  console.log(`\nSample Collected: Cup & Handle = ${cupTrades.length} setups, Inverse H&S = ${ihsTrades.length} setups`);

  // Analyze function
  function auditPattern(trades, name) {
    console.log(`\n${'=' .repeat(80)}`);
    console.log(`  AUDIT: ${name.toUpperCase()} (Total: ${trades.length} setups)`);
    console.log(`${'=' .repeat(80)}`);

    const targets = trades.filter((t) => t.outcome === 'TARGET').length;
    const stops = trades.filter((t) => t.outcome === 'STOP').length;
    const times = trades.filter((t) => t.outcome === 'TIME_EXIT').length;
    const grossW = trades.filter((t) => t.netPct > 0).reduce((a, b) => a + b.netPct, 0);
    const grossL = Math.abs(trades.filter((t) => t.netPct < 0).reduce((a, b) => a + b.netPct, 0));
    const basePf = grossL > 0 ? (grossW / grossL).toFixed(2) : 'Inf';

    console.log(`Baseline: Target Rate: ${(targets / trades.length * 100).toFixed(1)}% | Stop Rate: ${(stops / trades.length * 100).toFixed(1)}% | Time Exit: ${(times / trades.length * 100).toFixed(1)}%`);
    console.log(`Baseline Profit Factor: ${basePf}`);

    // Holding duration analysis
    const targetTrades = trades.filter((t) => t.outcome === 'TARGET');
    const stopTrades = trades.filter((t) => t.outcome === 'STOP');
    const avgTargetDays = targetTrades.reduce((a, b) => a + b.barsHeld, 0) / (targetTrades.length || 1);
    const avgStopDays = stopTrades.reduce((a, b) => a + b.barsHeld, 0) / (stopTrades.length || 1);
    console.log(`Target Duration (days to +8%): ${avgTargetDays.toFixed(1)} trading sessions (approx ${(avgTargetDays / 5).toFixed(1)} weeks)`);
    console.log(`Stop Duration (days to stop): ${avgStopDays.toFixed(1)} trading sessions`);

    // ── DEEP DIVE: RSI BREAKDOWN ──────────────────────────────────────────
    console.log(`\n--- ${name.toUpperCase()} PERFORMANCE BY RSI BUCKET ---`);
    console.log(`RSI Range       Setups   Target%   Stop%    PF      Avg Net%   Verdict`);
    console.log(`-------------------------------------------------------------------------`);
    const rsiBins = [
      { name: '< 45 (Oversold)', min: 0, max: 45 },
      { name: '45 - 55 (Weak)', min: 45, max: 55 },
      { name: '55 - 65 (Prime)', min: 55, max: 65 },
      { name: '65 - 75 (Strong)', min: 65, max: 75 },
      { name: '75 - 85 (Overbought)', min: 75, max: 85 },
      { name: '> 85 (Exhaustion)', min: 85, max: 100 },
    ];

    for (const b of rsiBins) {
      const sub = trades.filter((t) => t.curRsi >= b.min && t.curRsi < b.max);
      if (!sub.length) continue;
      const subTgt = sub.filter((t) => t.outcome === 'TARGET').length;
      const subStp = sub.filter((t) => t.outcome === 'STOP').length;
      const gW = sub.filter((t) => t.netPct > 0).reduce((a, b) => a + b.netPct, 0);
      const gL = Math.abs(sub.filter((t) => t.netPct < 0).reduce((a, b) => a + b.netPct, 0));
      const subPf = gL > 0 ? (gW / gL).toFixed(2) : 'Inf';
      const avgNet = (sub.reduce((a, b) => a + b.netPct, 0) / sub.length).toFixed(2);
      const tgtRate = (subTgt / sub.length * 100).toFixed(1);
      const stpRate = (subStp / sub.length * 100).toFixed(1);
      const verdict = parseFloat(subPf) >= 1.2 ? '★ PRIME EDGE' : (parseFloat(subPf) >= 1.0 ? 'Borderline' : 'TRAP (BLEED)');

      console.log(`${b.name.padEnd(16)} ${String(sub.length).padStart(6)}   ${tgtRate.padStart(6)}%  ${stpRate.padStart(6)}%  ${subPf.padStart(5)}  ${(avgNet + '%').padStart(9)}   ${verdict}`);
    }

    // ── DEEP DIVE: RSI + RELATIVE STRENGTH FILTER ─────────────────────────
    console.log(`\n--- ${name.toUpperCase()} WITH RSI (55-75) + RELATIVE STRENGTH ---`);
    const filtered = trades.filter((t) => t.curRsi >= 55 && t.curRsi <= 75 && t.rs60 >= 15);
    const fTgt = filtered.filter((t) => t.outcome === 'TARGET').length;
    const fStp = filtered.filter((t) => t.outcome === 'STOP').length;
    const fGW = filtered.filter((t) => t.netPct > 0).reduce((a, b) => a + b.netPct, 0);
    const fGL = Math.abs(filtered.filter((t) => t.netPct < 0).reduce((a, b) => a + b.netPct, 0));
    const fPf = fGL > 0 ? (fGW / fGL).toFixed(2) : 'Inf';
    const fAvgNet = (filtered.reduce((a, b) => a + b.netPct, 0) / (filtered.length || 1)).toFixed(2);

    const fIs = filtered.filter((t) => !t.isOos);
    const fOos = filtered.filter((t) => t.isOos);
    const isGW = fIs.filter((t) => t.netPct > 0).reduce((a, b) => a + b.netPct, 0);
    const isGL = Math.abs(fIs.filter((t) => t.netPct < 0).reduce((a, b) => a + b.netPct, 0));
    const isPf = isGL > 0 ? (isGW / isGL).toFixed(2) : '0';
    const oosGW = fOos.filter((t) => t.netPct > 0).reduce((a, b) => a + b.netPct, 0);
    const oosGL = Math.abs(fOos.filter((t) => t.netPct < 0).reduce((a, b) => a + b.netPct, 0));
    const oosPf = oosGL > 0 ? (oosGW / oosGL).toFixed(2) : '0';

    console.log(`Filtered (RSI 55-75 + RS >= 15%):`);
    console.log(`  Setups: ${filtered.length} | Target Rate: ${(fTgt / filtered.length * 100).toFixed(1)}% | Stop Rate: ${(fStp / filtered.length * 100).toFixed(1)}%`);
    console.log(`  Profit Factor: ${fPf} | Avg Net: +${fAvgNet}%`);
    console.log(`  In-Sample PF (pre-Apr 2025): ${isPf} | Out-of-Sample PF (post-Apr 2025): ${oosPf}`);
  }

  auditPattern(cupTrades, 'Cup & Handle');
  auditPattern(ihsTrades, 'Inverse Head & Shoulders');
}

runResearch().catch(console.error);
