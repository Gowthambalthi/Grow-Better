/**
 * scripts/backtestTimingRules.js
 * Backtest execution script testing the User's strict intraday timing rules:
 * - Observation Window (09:08 - 09:20 AM): No trades generated.
 * - Signal Window (09:25 AM - 15:00 PM): Active trades.
 * - Cutoff (15:00 PM): No new trades.
 * - Auto Square-Off (15:15 PM): Forced close for any open position.
 */

const fs = require('fs');
const path = require('path');

const OHLCV_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m');
const SAMPLE_SYMBOLS = ['RELIANCE', 'HDFCBANK', 'INFY', 'ICICIBANK', 'TCS', 'SBIN', 'BHARTIARTL', 'AXISBANK', 'LT', 'MARUTI'];

function parseTimeNum(timeStr) {
  if (!timeStr) return 0;
  // Format: "YYYY-MM-DD HH:MM"
  const parts = timeStr.split(' ');
  if (parts.length < 2) return 0;
  const timeParts = parts[1].split(':');
  if (timeParts.length < 2) return 0;
  return parseInt(timeParts[0], 10) * 100 + parseInt(timeParts[1], 10);
}

function runBacktest() {
  console.log('================================================================');
  console.log('        BACKTEST: USER TIMING RULES (09:25-15:00 Window)');
  console.log('================================================================');

  let totalTrades = 0;
  let wins = 0;
  let losses = 0;
  let totalPnL = 0;
  let rejectedTiming = 0;
  let autoSquareOffExits = 0;

  for (const sym of SAMPLE_SYMBOLS) {
    const file = path.join(OHLCV_DIR, `${sym}.json`);
    if (!fs.existsSync(file)) continue;

    try {
      const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
      const candles = Array.isArray(raw.candles) ? raw.candles : [];
      if (!candles.length) continue;

      let position = null;

      for (let i = 20; i < candles.length; i++) {
        const candle = candles[i]; // [timeStr, open, high, low, close, volume]
        const prevCandle = candles[i - 1];
        const timeStr = candle[0];
        const open = candle[1];
        const high = candle[2];
        const low = candle[3];
        const close = candle[4];
        const volume = candle[5];

        const timeNum = parseTimeNum(timeStr);

        // 1. Check Auto Square Off at 15:15 PM (1515)
        if (position && timeNum >= 1515) {
          const exitPrice = close;
          const pnlPct = position.side === 'BUY'
            ? ((exitPrice - position.entry) / position.entry) * 100
            : ((position.entry - exitPrice) / position.entry) * 100;

          totalTrades++;
          totalPnL += pnlPct;
          autoSquareOffExits++;
          if (pnlPct > 0) wins++; else losses++;
          position = null;
          continue;
        }

        // 2. Manage Open Position (SL / Target)
        if (position) {
          let closed = false;

          if (position.side === 'BUY') {
            if (high >= position.target) {
              const pnlPct = ((position.target - position.entry) / position.entry) * 100;
              totalTrades++; totalPnL += pnlPct; wins++; closed = true;
            } else if (low <= position.stop) {
              const pnlPct = ((position.stop - position.entry) / position.entry) * 100;
              totalTrades++; totalPnL += pnlPct; losses++; closed = true;
            }
          } else if (position.side === 'SHORT') {
            if (low <= position.target) {
              const pnlPct = ((position.entry - position.target) / position.entry) * 100;
              totalTrades++; totalPnL += pnlPct; wins++; closed = true;
            } else if (high >= position.stop) {
              const pnlPct = ((position.entry - position.stop) / position.entry) * 100;
              totalTrades++; totalPnL += pnlPct; losses++; closed = true;
            }
          }

          if (closed) {
            position = null;
            continue;
          }
        }

        // 3. Signal Entry Timing Filter: Must be between 09:25 (925) and 15:00 (1500)
        if (timeNum < 925 || timeNum >= 1500) {
          rejectedTiming++;
          continue; // STRICT GATING: NO SIGNALS ALLOWED
        }

        // Strategy Breakout Entry Logic
        if (!position && i >= 20) {
          const slice = candles.slice(i - 15, i);
          const highestHigh = Math.max(...slice.map(c => c[2]));
          const lowestLow = Math.min(...slice.map(c => c[3]));

          if (close > highestHigh && prevCandle[4] <= highestHigh) {
            // BUY Entry
            position = {
              side: 'BUY',
              entry: close,
              stop: +(close * 0.993).toFixed(2),  // 0.7% SL
              target: +(close * 1.014).toFixed(2), // 1.4% Target (1:2 RR)
              entryTime: timeStr
            };
          } else if (close < lowestLow && prevCandle[4] >= lowestLow) {
            // SHORT Entry
            position = {
              side: 'SHORT',
              entry: close,
              stop: +(close * 1.007).toFixed(2),  // 0.7% SL
              target: +(close * 0.986).toFixed(2), // 1.4% Target (1:2 RR)
              entryTime: timeStr
            };
          }
        }
      }
    } catch (e) {
      console.error(`Error parsing ${sym}:`, e.message);
    }
  }

  const winRate = totalTrades > 0 ? ((wins / totalTrades) * 100).toFixed(2) : 0;
  const avgPnLPerTrade = totalTrades > 0 ? (totalPnL / totalTrades).toFixed(2) : 0;

  console.log(`Symbols Tested           : ${SAMPLE_SYMBOLS.length}`);
  console.log(`Total Trades Executed    : ${totalTrades}`);
  console.log(`Wins (Targets Hit)       : ${wins}`);
  console.log(`Losses (Stop Losses Hit) : ${losses}`);
  console.log(`Win Rate (%)             : ${winRate}%`);
  console.log(`Auto Square-off Exits    : ${autoSquareOffExits}`);
  console.log(`Total Net PnL (%)        : ${totalPnL.toFixed(2)}%`);
  console.log(`Average PnL / Trade      : ${avgPnLPerTrade}%`);
  console.log(`Pre-09:25 / Post-15:00   : ${rejectedTiming} bars rejected by timing gate`);
  console.log('================================================================');
}

runBacktest();
