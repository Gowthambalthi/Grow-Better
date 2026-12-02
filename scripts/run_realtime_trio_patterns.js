'use strict';

/**
 * scripts/run_realtime_trio_patterns.js
 *
 * Simulates and audits the 3 core structural patterns:
 * 1. Cup & Handle (cupHandle)
 * 2. Inverse Head & Shoulders (inverseHS)
 * 3. Rectangle Breakout (rectangle)
 *
 * Runs across the full 997 liquid NSE stock universe with 0.28% friction.
 * Outputs:
 * - Trade volume, Win Rate, Profit Factor, Expectancy
 * - Breakdown by pattern
 * - Target reach timelines (holding duration)
 * - Most recent 2026 calls with dates, levels, and outcomes
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const NIFTY_PATH = path.join(DAILY_DIR, 'NIFTYBEES.json');
const UNIVERSE_PATH = path.join(ROOT, 'data', 'universe_filtered.json');

const { PATTERNS } = require('../strategy-core/patternLibrary');
const cupHandleFn = PATTERNS.cupHandle.fn;
const inverseHSFn = PATTERNS.inverseHS.fn;
const rectangleFn = PATTERNS.rectangle.fn;

const FRICTION_PCT = 0.0028; // 0.28% round-trip Zerodha + NSE fees

function calcRsi(closes, period = 14) {
  const n = closes.length;
  const rsi = new Float64Array(n);
  if (n < period + 1) return rsi;
  let g = 0, l = 0;
  for (let i = 1; i <= period; i++) {
    const d = closes[i] - closes[i - 1];
    if (d > 0) g += d; else l -= d;
  }
  let avgG = g / period, avgL = l / period;
  rsi[period] = avgL === 0 ? 100 : 100 - (100 / (1 + avgG / avgL));
  for (let i = period + 1; i < n; i++) {
    const d = closes[i] - closes[i - 1];
    avgG = (avgG * (period - 1) + (d > 0 ? d : 0)) / period;
    avgL = (avgL * (period - 1) + (d < 0 ? -d : 0)) / period;
    rsi[i] = avgL === 0 ? 100 : 100 - (100 / (1 + avgG / avgL));
  }
  return rsi;
}

function calcAtr(highs, lows, closes, period = 14) {
  const n = closes.length;
  const atr = new Float64Array(n);
  if (n < period + 1) return atr;
  const tr = new Float64Array(n);
  tr[0] = highs[0] - lows[0];
  for (let i = 1; i < n; i++) {
    tr[i] = Math.max(highs[i] - lows[i], Math.abs(highs[i] - closes[i - 1]), Math.abs(lows[i] - closes[i - 1]));
  }
  let sum = 0;
  for (let i = 0; i < period; i++) sum += tr[i];
  atr[period - 1] = sum / period;
  for (let i = period; i < n; i++) {
    atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period;
  }
  return atr;
}

async function run() {
  console.log('='.repeat(95));
  console.log('  TRIO PATTERN ENGINE: CUP & HANDLE + INVERSE H&S + RECTANGLE BREAKOUT');
  console.log('='.repeat(95));

  // Load Nifty map for RS calculation
  let niftyMap = {};
  if (fs.existsSync(NIFTY_PATH)) {
    const nd = JSON.parse(fs.readFileSync(NIFTY_PATH, 'utf8'));
    for (const c of nd.candles) {
      niftyMap[c[0].slice(0, 10)] = c[4];
    }
  }

  const files = fs.readdirSync(DAILY_DIR).filter((f) => f.endsWith('.json') && f !== 'NIFTYBEES.json');
  console.log(`Scanning universe of ${files.length} stocks across 3 years...`);

  const allTrades = [];

  for (const f of files) {
    const sym = f.replace('.json', '');
    let d;
    try {
      d = JSON.parse(fs.readFileSync(path.join(DAILY_DIR, f), 'utf8'));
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

    let lastExitIdx = -1;

    for (let i = 70; i < n - 1; i++) {
      if (i <= lastExitIdx) continue;

      const dt = dates[i];
      const curC = closes[i];
      const curAtr = atr14[i];
      const curRsi = rsi14[i];
      if (curAtr <= 0 || isNaN(curRsi)) continue;

      // Filter: RSI sweet spot (avoids exhausted wicks > 75)
      if (curRsi < 48 || curRsi > 75) continue;

      // Filter: 60-day Relative Strength vs NIFTY >= 15%
      let rs60 = 0;
      if (i >= 60 && niftyMap[dt] && niftyMap[dates[i - 60]]) {
        const sRet = (curC - closes[i - 60]) / closes[i - 60];
        const nRet = (niftyMap[dt] - niftyMap[dates[i - 60]]) / niftyMap[dates[i - 60]];
        rs60 = (sRet - nRet) * 100;
      }
      if (rs60 < 15.0) continue;

      const win = sessions.slice(0, i + 1);

      // Check the 3 patterns
      let detectedPattern = null;
      let structStopLevel = null;
      let patternDetail = null;

      // 1. Cup & Handle
      const ch = cupHandleFn(win, { maxLen: 90, minLen: 25 });
      if (ch && ch.hit && ch.quality > 0.40) {
        detectedPattern = 'CUP_AND_HANDLE';
        structStopLevel = ch.handleLow;
        patternDetail = `Rim=${ch.rim.toFixed(1)}, Depth=${ch.depthPct.toFixed(1)}%`;
      }

      // 2. Inverse Head & Shoulders
      if (!detectedPattern) {
        const ihs = inverseHSFn(win, { win: 70 });
        if (ihs && ihs.hit) {
          detectedPattern = 'INVERSE_HS';
          structStopLevel = ihs.rs; // Right Shoulder Low
          patternDetail = `Neck=${ihs.neck.toFixed(1)}, Head=${ihs.head.toFixed(1)}`;
        }
      }

      // 3. Rectangle Breakout (Tight consolidation base)
      if (!detectedPattern) {
        const rect = rectangleFn(win, { win: 30, maxRangePct: 14 });
        if (rect && rect.hit) {
          detectedPattern = 'RECTANGLE';
          structStopLevel = rect.lo; // Box floor
          patternDetail = `BoxHigh=${rect.hi.toFixed(1)}, Range=${rect.rangePct.toFixed(1)}%`;
        }
      }

      if (!detectedPattern) continue;

      // ENTRY ON NEXT DAY OPEN
      const entryIdx = i + 1;
      const entryPrice = opens[entryIdx];
      const entryDate = dates[entryIdx];

      // Structural Stop with Min/Max Risk boundaries (3% to 7%)
      let slPrice = structStopLevel && structStopLevel < entryPrice ? structStopLevel : entryPrice - 1.5 * curAtr;
      let riskPct = (entryPrice - slPrice) / entryPrice;
      if (riskPct < 0.025) {
        slPrice = entryPrice * 0.97;
        riskPct = 0.03;
      } else if (riskPct > 0.075) {
        slPrice = entryPrice * 0.93;
        riskPct = 0.07;
      }
      const cashRisk = entryPrice - slPrice;

      // Dynamic Target: +8% initial target (or 1.8R minimum)
      let targetPrice = Math.max(entryPrice * 1.08, entryPrice + 1.8 * cashRisk);

      // Forward Simulation (max 35 trading sessions)
      let exitPrice = null;
      let exitDate = null;
      let exitReason = null;
      let daysHeld = 0;
      let currentSl = slPrice;

      for (let f = entryIdx; f < Math.min(n, entryIdx + 35); f++) {
        daysHeld = f - entryIdx + 1;
        const curL = lows[f];
        const curH = highs[f];
        const curO = opens[f];
        const curBarC = closes[f];

        // 1. Check Stop Loss
        if (curL <= currentSl) {
          exitPrice = curO < currentSl ? curO : currentSl;
          exitDate = dates[f];
          exitReason = 'STOP_LOSS';
          lastExitIdx = f;
          break;
        }

        // 2. Check Target Hit
        if (curH >= targetPrice) {
          exitPrice = curO > targetPrice ? curO : targetPrice;
          exitDate = dates[f];
          exitReason = 'TARGET';
          lastExitIdx = f;
          break;
        }

        // 3. Move to Breakeven after +1.2R
        if (curBarC >= entryPrice + 1.2 * cashRisk) {
          currentSl = Math.max(currentSl, entryPrice * 1.003);
        }

        // 4. Trail Stop after +2.0R
        if (curBarC >= entryPrice + 2.0 * cashRisk) {
          currentSl = Math.max(currentSl, entryPrice + 1.0 * cashRisk);
        }
      }

      if (!exitPrice) {
        const lastBar = Math.min(n - 1, entryIdx + 34);
        exitPrice = closes[lastBar];
        exitDate = dates[lastBar];
        exitReason = 'TIME_EXIT';
        daysHeld = lastBar - entryIdx + 1;
        lastExitIdx = lastBar;
      }

      const grossPct = (exitPrice - entryPrice) / entryPrice;
      const netPct = grossPct - FRICTION_PCT;
      const rMult = (entryPrice * netPct) / cashRisk;

      allTrades.push({
        symbol: sym,
        pattern: detectedPattern,
        patternDetail,
        signalDate: dt,
        entryDate,
        entryPrice: parseFloat(entryPrice.toFixed(2)),
        slPrice: parseFloat(slPrice.toFixed(2)),
        targetPrice: parseFloat(targetPrice.toFixed(2)),
        exitDate,
        exitPrice: parseFloat(exitPrice.toFixed(2)),
        exitReason,
        daysHeld,
        grossPct: parseFloat((grossPct * 100).toFixed(2)),
        netPct: parseFloat((netPct * 100).toFixed(2)),
        rMult: parseFloat(rMult.toFixed(2)),
        rsi: parseFloat(curRsi.toFixed(1)),
        rs60: parseFloat(rs60.toFixed(1)),
        isWin: rMult > 0,
        isOos: entryDate >= '2025-04-01'
      });
    }
  }

  console.log(`\nTotal Valid Trades Executed: ${allTrades.length}`);

  // Summary Metrics
  function printMetrics(trades, title) {
    if (!trades.length) return;
    const nT = trades.length;
    const wins = trades.filter((t) => t.isWin);
    const losses = trades.filter((t) => !t.isWin);
    const wr = (wins.length / nT * 100).toFixed(1);
    const grossWins = wins.reduce((a, b) => a + b.rMult, 0);
    const grossLoss = Math.abs(losses.reduce((a, b) => a + b.rMult, 0)) || 0.001;
    const pf = (grossWins / grossLoss).toFixed(2);
    const avgWinPct = wins.length ? (wins.reduce((a, b) => a + b.netPct, 0) / wins.length).toFixed(2) : '0';
    const avgLossPct = losses.length ? (losses.reduce((a, b) => a + b.netPct, 0) / losses.length).toFixed(2) : '0';
    const totalR = trades.reduce((a, b) => a + b.rMult, 0).toFixed(1);
    const avgDays = (trades.reduce((a, b) => a + b.daysHeld, 0) / nT).toFixed(1);
    const targetsHit = trades.filter((t) => t.exitReason === 'TARGET').length;
    const stopsHit = trades.filter((t) => t.exitReason === 'STOP_LOSS').length;

    console.log(`\n=== ${title.toUpperCase()} ===`);
    console.log(`Total Trades: ${nT} | Win Rate: ${wr}% | Profit Factor: ${pf} | Net Realized: +${totalR}R`);
    console.log(`Avg Win: +${avgWinPct}% | Avg Loss: ${avgLossPct}% | Avg Duration: ${avgDays} days`);
    console.log(`Exits: Target Hit = ${targetsHit} (${(targetsHit/nT*100).toFixed(1)}%), Stop Hit = ${stopsHit} (${(stopsHit/nT*100).toFixed(1)}%), Time/BE = ${nT - targetsHit - stopsHit}`);
  }

  printMetrics(allTrades, 'Full Universe Overall (3-Year)');
  printMetrics(allTrades.filter((t) => !t.isOos), 'In-Sample Split (Sep 2023 - Mar 2025)');
  printMetrics(allTrades.filter((t) => t.isOos), 'Out-of-Sample Split (Apr 2025 - Sep 2026)');

  // Pattern-by-Pattern Breakdown
  console.log('\n' + '='.repeat(95));
  console.log('  PATTERN-BY-PATTERN BREAKDOWN');
  console.log('='.repeat(95));
  for (const pat of ['CUP_AND_HANDLE', 'INVERSE_HS', 'RECTANGLE']) {
    const sub = allTrades.filter((t) => t.pattern === pat);
    printMetrics(sub, pat);
  }

  // Save trades to JSON
  fs.writeFileSync('data/trio_patterns_backtest.json', JSON.stringify(allTrades, null, 2));
  console.log(`\nSaved ${allTrades.length} trades to data/trio_patterns_backtest.json`);

  // Print Recent 2026 Calls
  const recent2026 = allTrades.filter((t) => t.entryDate >= '2026-01-01');
  console.log('\n' + '='.repeat(110));
  console.log(`  RECENT 2026 COMPLETED CALLS (${recent2026.length} calls this year)`);
  console.log('='.repeat(110));
  console.log(`Symbol          Pattern         Entry Date   Entry P    SL P       Target P   Exit Date    Exit P     Return%   R-Mult   Result`);
  console.log('-'.repeat(110));
  for (const t of recent2026.slice(-25)) {
    const sym = t.symbol.padEnd(14);
    const pat = t.pattern.padEnd(15);
    const ed = t.entryDate;
    const ep = String(t.entryPrice).padStart(9);
    const sl = String(t.slPrice).padStart(9);
    const tp = String(t.targetPrice).padStart(9);
    const xd = t.exitDate;
    const xp = String(t.exitPrice).padStart(9);
    const ret = (t.netPct >= 0 ? '+' : '') + t.netPct.toFixed(2) + '%';
    const r = (t.rMult >= 0 ? '+' : '') + t.rMult.toFixed(2) + 'R';
    const res = t.isWin ? 'WIN (TARGET)' : (t.exitReason === 'STOP_LOSS' ? 'LOSS (SL)' : 'BE/TIME');
    console.log(`${sym}  ${pat} ${ed}  ${ep}  ${sl}  ${tp}  ${xd}  ${xp}   ${ret.padStart(8)}  ${r.padStart(7)}  ${res}`);
  }
}

run().catch(console.error);
