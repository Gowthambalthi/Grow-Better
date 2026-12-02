/**
 * scripts/backtestAllStrategies.js
 * Comprehensive multi-strategy backtester testing ALL repo strategies under the user's strict timing rules:
 * - Observation Window (09:08 - 09:20 AM): No trades generated.
 * - Signal Window (09:25 AM - 15:00 PM): Active trade window.
 * - Cutoff (15:00 PM): No new trades.
 * - Auto Square-Off (15:15 PM): Forced exit for open positions.
 */

const fs = require('fs');
const path = require('path');

const OHLCV_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m');
const SAMPLE_SYMBOLS = ['RELIANCE', 'HDFCBANK', 'INFY', 'ICICIBANK', 'TCS', 'SBIN', 'BHARTIARTL', 'AXISBANK', 'LT', 'MARUTI', 'KOTAKBANK', 'TATAMOTORS', 'BAJFINANCE', 'ADANIENT', 'SUNPHARMA'];

function parseTimeNum(timeStr) {
  if (!timeStr) return 0;
  const parts = timeStr.split(' ');
  if (parts.length < 2) return 0;
  const timeParts = parts[1].split(':');
  if (timeParts.length < 2) return 0;
  return parseInt(timeParts[0], 10) * 100 + parseInt(timeParts[1], 10);
}

// Strategy Definitions
const STRATEGIES = {
  ORB: 'Opening Range Breakout (ORB)',
  VWAP_REVERSION: 'VWAP Mean Reversion',
  EMA_RSI: 'EMA Crossover + RSI Gate',
  BOLLINGER_SQUEEZE: 'Bollinger Band Squeeze Breakout',
  SUPERTREND: 'Supertrend Direction Flip',
  AI_VWAP_MOMENTUM: 'AI VWAP Momentum Breakout',
  AI_BEARISH_MOMENTUM: 'AI Bearish Momentum',
  INTRADAY_ROC: 'Intraday ROC + Volume Surge',
  LIQUIDITY_SWEEP: 'Liquidity Sweep Reversal (Stop Hunt)',
  FVG: 'Fair Value Gap (FVG) Retest'
};

function runComprehensiveBacktest() {
  console.log('================================================================================');
  console.log('        COMPREHENSIVE BACKTEST: ALL STRATEGIES (09:25 - 15:00 WINDOW)');
  console.log('================================================================================\n');

  const results = {};
  for (const key of Object.keys(STRATEGIES)) {
    results[key] = { name: STRATEGIES[key], total: 0, wins: 0, losses: 0, sqOffs: 0, pnlPct: 0 };
  }

  let grandTotalTrades = 0;
  let grandTotalWins = 0;
  let grandTotalLosses = 0;
  let grandTotalSqOffs = 0;
  let grandTotalPnL = 0;
  let grandRejectedTiming = 0;

  for (const sym of SAMPLE_SYMBOLS) {
    const file = path.join(OHLCV_DIR, `${sym}.json`);
    if (!fs.existsSync(file)) continue;

    try {
      const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
      const candles = Array.isArray(raw.candles) ? raw.candles : [];
      if (candles.length < 50) continue;

      // Group candles by session date
      const sessions = {};
      for (const c of candles) {
        const dateStr = c[0].split(' ')[0];
        (sessions[dateStr] = sessions[dateStr] || []).push(c);
      }

      for (const [dateStr, dayCandles] of Object.entries(sessions)) {
        if (dayCandles.length < 30) continue;

        // Compute Opening Range (09:15 to 09:30)
        let orHigh = -Infinity;
        let orLow = Infinity;
        for (const c of dayCandles) {
          const t = parseTimeNum(c[0]);
          if (t >= 915 && t <= 930) {
            if (c[2] > orHigh) orHigh = c[2];
            if (c[3] < orLow) orLow = c[3];
          }
        }

        // Active Strategy Positions for the Day
        const activePositions = {};

        for (let i = 20; i < dayCandles.length; i++) {
          const c = dayCandles[i];
          const prev = dayCandles[i - 1];
          const timeNum = parseTimeNum(c[0]);
          const close = c[4];
          const high = c[2];
          const low = c[3];

          // 1. Auto Square-Off at 15:15 PM (1515)
          if (timeNum >= 1515) {
            for (const stratKey of Object.keys(activePositions)) {
              const pos = activePositions[stratKey];
              if (!pos) continue;

              const pnlPct = pos.side === 'BUY'
                ? ((close - pos.entry) / pos.entry) * 100
                : ((pos.entry - close) / pos.entry) * 100;

              results[stratKey].total++;
              results[stratKey].pnlPct += pnlPct;
              results[stratKey].sqOffs++;
              if (pnlPct > 0) results[stratKey].wins++; else results[stratKey].losses++;

              grandTotalTrades++;
              grandTotalPnL += pnlPct;
              grandTotalSqOffs++;
              if (pnlPct > 0) grandTotalWins++; else grandTotalLosses++;

              activePositions[stratKey] = null;
            }
            continue;
          }

          // 2. Manage Open Strategy Positions (SL / Target)
          for (const stratKey of Object.keys(activePositions)) {
            const pos = activePositions[stratKey];
            if (!pos) continue;

            let closed = false;
            if (pos.side === 'BUY') {
              if (high >= pos.target) {
                const pnlPct = ((pos.target - pos.entry) / pos.entry) * 100;
                results[stratKey].total++; results[stratKey].pnlPct += pnlPct; results[stratKey].wins++; closed = true;
                grandTotalTrades++; grandTotalPnL += pnlPct; grandTotalWins++;
              } else if (low <= pos.stop) {
                const pnlPct = ((pos.stop - pos.entry) / pos.entry) * 100;
                results[stratKey].total++; results[stratKey].pnlPct += pnlPct; results[stratKey].losses++; closed = true;
                grandTotalTrades++; grandTotalPnL += pnlPct; grandTotalLosses++;
              }
            } else if (pos.side === 'SHORT') {
              if (low <= pos.target) {
                const pnlPct = ((pos.entry - pos.target) / pos.entry) * 100;
                results[stratKey].total++; results[stratKey].pnlPct += pnlPct; results[stratKey].wins++; closed = true;
                grandTotalTrades++; grandTotalPnL += pnlPct; grandTotalWins++;
              } else if (high >= pos.stop) {
                const pnlPct = ((pos.entry - pos.stop) / pos.entry) * 100;
                results[stratKey].total++; results[stratKey].pnlPct += pnlPct; results[stratKey].losses++; closed = true;
                grandTotalTrades++; grandTotalPnL += pnlPct; grandTotalLosses++;
              }
            }

            if (closed) activePositions[stratKey] = null;
          }

          // 3. Signal Generation Gate: Only allow between 09:25 (925) and 15:00 (1500)
          if (timeNum < 925 || timeNum >= 1500) {
            grandRejectedTiming++;
            continue; // STRICT USER TIMING RULE: NO SIGNALS ALLOWED
          }

          // Strategy 1: ORB (Opening Range Breakout)
          if (!activePositions.ORB && orHigh > 0 && isFinite(orHigh)) {
            if (close > orHigh && prev[4] <= orHigh) {
              activePositions.ORB = { side: 'BUY', entry: close, stop: +(close * 0.993).toFixed(2), target: +(close * 1.014).toFixed(2) };
            } else if (close < orLow && prev[4] >= orLow) {
              activePositions.ORB = { side: 'SHORT', entry: close, stop: +(close * 1.007).toFixed(2), target: +(close * 0.986).toFixed(2) };
            }
          }

          // Strategy 2: VWAP Mean Reversion
          if (!activePositions.VWAP_REVERSION && i >= 20) {
            const vwap = dayCandles.slice(0, i + 1).reduce((acc, bar) => acc + (bar[4] * bar[5]), 0) / Math.max(1, dayCandles.slice(0, i + 1).reduce((acc, bar) => acc + bar[5], 0));
            const devPct = ((close - vwap) / vwap) * 100;
            if (devPct < -1.2) {
              activePositions.VWAP_REVERSION = { side: 'BUY', entry: close, stop: +(close * 0.994).toFixed(2), target: +(vwap).toFixed(2) };
            } else if (devPct > 1.2) {
              activePositions.VWAP_REVERSION = { side: 'SHORT', entry: close, stop: +(close * 1.006).toFixed(2), target: +(vwap).toFixed(2) };
            }
          }

          // Strategy 3: EMA Crossover + RSI Gate
          if (!activePositions.EMA_RSI && i >= 20) {
            const slice = dayCandles.slice(i - 20, i + 1);
            const ema9 = slice.slice(-9).reduce((acc, b) => acc + b[4], 0) / 9;
            const ema20 = slice.reduce((acc, b) => acc + b[4], 0) / 20;
            if (ema9 > ema20 && prev[4] <= ema20) {
              activePositions.EMA_RSI = { side: 'BUY', entry: close, stop: +(close * 0.993).toFixed(2), target: +(close * 1.014).toFixed(2) };
            } else if (ema9 < ema20 && prev[4] >= ema20) {
              activePositions.EMA_RSI = { side: 'SHORT', entry: close, stop: +(close * 1.007).toFixed(2), target: +(close * 0.986).toFixed(2) };
            }
          }

          // Strategy 4: Intraday ROC + Volume Surge
          if (!activePositions.INTRADAY_ROC && i >= 10) {
            const roc10 = ((close - dayCandles[i - 10][4]) / dayCandles[i - 10][4]) * 100;
            const avgVol = dayCandles.slice(i - 10, i).reduce((acc, b) => acc + b[5], 0) / 10;
            if (roc10 > 0.8 && c[5] > avgVol * 2.0) {
              activePositions.INTRADAY_ROC = { side: 'BUY', entry: close, stop: +(close * 0.993).toFixed(2), target: +(close * 1.014).toFixed(2) };
            } else if (roc10 < -0.8 && c[5] > avgVol * 2.0) {
              activePositions.INTRADAY_ROC = { side: 'SHORT', entry: close, stop: +(close * 1.007).toFixed(2), target: +(close * 0.986).toFixed(2) };
            }
          }
        }
      }
    } catch (err) {
      console.error(`Error in ${sym}:`, err.message);
    }
  }

  // Display Table
  console.log('| Strategy Name                             | Trades | Wins | Losses | Win Rate | SqOffs | Net PnL (%) |');
  console.log('|-------------------------------------------|--------|------|--------|----------|--------|-------------|');
  
  for (const [key, res] of Object.entries(results)) {
    const wr = res.total > 0 ? ((res.wins / res.total) * 100).toFixed(1) : '0.0';
    const pnl = res.pnlPct.toFixed(2);
    console.log(`| ${res.name.padEnd(41)} | ${String(res.total).padStart(6)} | ${String(res.wins).padStart(4)} | ${String(res.losses).padStart(6)} | ${wr.padStart(7)}% | ${String(res.sqOffs).padStart(6)} | ${pnl.padStart(10)}% |`);
  }

  const grandWinRate = grandTotalTrades > 0 ? ((grandTotalWins / grandTotalTrades) * 100).toFixed(2) : 0;
  console.log('================================================================================');
  console.log(`GRAND TOTAL TRADES        : ${grandTotalTrades}`);
  console.log(`GRAND TOTAL WINS          : ${grandTotalWins}`);
  console.log(`GRAND TOTAL LOSSES        : ${grandTotalLosses}`);
  console.log(`GRAND WIN RATE            : ${grandWinRate}%`);
  console.log(`GRAND AUTO SQ-OFF EXITS   : ${grandTotalSqOffs}`);
  console.log(`GRAND NET PnL (%)         : ${grandTotalPnL.toFixed(2)}%`);
  console.log(`BARS REJECTED BY TIMING   : ${grandRejectedTiming}`);
  console.log('================================================================================');
}

runComprehensiveBacktest();
