/**
 * scripts/backtestScalpingStrategies.js
 * Research & Backtesting Engine for High-Profit Scalping Strategies in Indian NSE Market.
 *
 * USER SCALPING SPECIFICATIONS:
 * - Target: +0.5% or +0.6% profit target.
 * - Maximum Hold Time: 5 to 6 minutes ONLY (5-6 bars on 1-min chart). Force-exit if target not reached.
 * - Time Window: 09:20 AM to 03:00 PM (15:00 IST).
 * - Focus: Maximizing total net profits & win rate without holding long positions.
 */

const fs = require('fs');
const path = require('path');

const OHLCV_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m');
const SAMPLE_SYMBOLS = ['RELIANCE', 'HDFCBANK', 'INFY', 'ICICIBANK', 'TCS', 'SBIN', 'BHARTIARTL', 'AXISBANK', 'LT', 'MARUTI', 'KOTAKBANK', 'TATAMOTORS', 'BAJFINANCE', 'ADANIENT', 'SUNPHARMA', 'BEL', 'HAL', 'DIXON', 'COALINDIA', 'TRENT'];

const TARGET_PCT = 0.55; // 0.55% target (midpoint of 0.5% - 0.6%)
const MAX_HOLD_BARS = 6;  // 5 to 6 minutes max hold time

function parseTimeNum(timeStr) {
  if (!timeStr) return 0;
  const parts = timeStr.split(' ');
  if (parts.length < 2) return 0;
  const timeParts = parts[1].split(':');
  if (timeParts.length < 2) return 0;
  return parseInt(timeParts[0], 10) * 100 + parseInt(timeParts[1], 10);
}

const SCALPING_STRATEGIES = {
  VOL_BURST: '1-Min Volume Surge + 5-Bar ROC Velocity',
  VWAP_EXPANSION: '1-Min VWAP Band Upper/Lower Breakout',
  FAST_EMA_CROSS: '5-EMA / 20-EMA Fast Momentum Scalp',
  RANGE_0920_BURST: '09:20 AM Opening Range Micro-Breakout',
  BODY_AGGRESSION: 'Candle Body Aggression Impulse (75% Body + 2.5x Vol)'
};

function runScalpingBacktest() {
  console.log('================================================================================');
  console.log('   WORLD-CLASS INTRADAY SCALPING RESEARCH (INDIAN MARKET / NSE EQUITIES)');
  console.log('   Target: +0.55%  |  Max Hold Time: 5-6 Minutes  |  Window: 09:20 AM - 03:00 PM');
  console.log('================================================================================\n');

  const results = {};
  for (const key of Object.keys(SCALPING_STRATEGIES)) {
    results[key] = {
      name: SCALPING_STRATEGIES[key],
      total: 0,
      targetHits: 0,
      timeOutExits: 0,
      slHits: 0,
      winRate: 0,
      totalPnL: 0,
      avgHoldMin: 0
    };
  }

  let totalBarsScanned = 0;

  for (const sym of SAMPLE_SYMBOLS) {
    const file = path.join(OHLCV_DIR, `${sym}.json`);
    if (!fs.existsSync(file)) continue;

    try {
      const raw = JSON.parse(fs.readFileSync(file, 'utf8'));
      const candles = Array.isArray(raw.candles) ? raw.candles : [];
      if (candles.length < 50) continue;

      totalBarsScanned += candles.length;

      // Group candles by date
      const sessions = {};
      for (const c of candles) {
        const dateStr = c[0].split(' ')[0];
        (sessions[dateStr] = sessions[dateStr] || []).push(c);
      }

      for (const [dateStr, dayCandles] of Object.entries(sessions)) {
        if (dayCandles.length < 20) continue;

        // Compute 09:15-09:20 5-min Range for Strategy 4
        let range0920High = -Infinity;
        let range0920Low = Infinity;
        for (const c of dayCandles) {
          const t = parseTimeNum(c[0]);
          if (t >= 915 && t <= 920) {
            if (c[2] > range0920High) range0920High = c[2];
            if (c[3] < range0920Low) range0920Low = c[3];
          }
        }

        const activeTrades = {};

        for (let i = 20; i < dayCandles.length; i++) {
          const c = dayCandles[i];
          const prev = dayCandles[i - 1];
          const timeNum = parseTimeNum(c[0]);
          const close = c[4];
          const high = c[2];
          const low = c[3];
          const open = c[1];
          const volume = c[5];

          // 1. Manage & Check Active Scalp Trades
          for (const stratKey of Object.keys(activeTrades)) {
            const tr = activeTrades[stratKey];
            if (!tr) continue;

            tr.barsHeld++;

            let closed = false;
            let pnlPct = 0;

            if (tr.side === 'BUY') {
              if (high >= tr.targetPrice) {
                // Target Hit (+0.55%)
                pnlPct = TARGET_PCT;
                results[stratKey].targetHits++;
                results[stratKey].total++;
                results[stratKey].totalPnL += pnlPct;
                closed = true;
              } else if (low <= tr.stopPrice) {
                // Stop Loss Hit (-0.4%)
                pnlPct = -0.4;
                results[stratKey].slHits++;
                results[stratKey].total++;
                results[stratKey].totalPnL += pnlPct;
                closed = true;
              } else if (tr.barsHeld >= MAX_HOLD_BARS) {
                // 5-6 Minute Time Hold Expiry -> Exit at Market Close
                pnlPct = ((close - tr.entryPrice) / tr.entryPrice) * 100;
                results[stratKey].timeOutExits++;
                results[stratKey].total++;
                results[stratKey].totalPnL += pnlPct;
                if (pnlPct > 0) results[stratKey].targetHits++; else results[stratKey].slHits++;
                closed = true;
              }
            } else if (tr.side === 'SHORT') {
              if (low <= tr.targetPrice) {
                // Target Hit (+0.55%)
                pnlPct = TARGET_PCT;
                results[stratKey].targetHits++;
                results[stratKey].total++;
                results[stratKey].totalPnL += pnlPct;
                closed = true;
              } else if (high >= tr.stopPrice) {
                // Stop Loss Hit (-0.4%)
                pnlPct = -0.4;
                results[stratKey].slHits++;
                results[stratKey].total++;
                results[stratKey].totalPnL += pnlPct;
                closed = true;
              } else if (tr.barsHeld >= MAX_HOLD_BARS) {
                // 5-6 Minute Time Hold Expiry -> Exit at Market Close
                pnlPct = ((tr.entryPrice - close) / tr.entryPrice) * 100;
                results[stratKey].timeOutExits++;
                results[stratKey].total++;
                results[stratKey].totalPnL += pnlPct;
                if (pnlPct > 0) results[stratKey].targetHits++; else results[stratKey].slHits++;
                closed = true;
              }
            }

            if (closed) activeTrades[stratKey] = null;
          }

          // 2. Scalping Window Filter: 09:20 AM (920) to 03:00 PM (1500)
          if (timeNum < 920 || timeNum >= 1500) continue;

          // --- STRATEGY 1: 1-Min Volume Surge + 5-Bar ROC Velocity ---
          if (!activeTrades.VOL_BURST && i >= 10) {
            const roc5 = ((close - dayCandles[i - 5][4]) / dayCandles[i - 5][4]) * 100;
            const avgVol = dayCandles.slice(i - 10, i).reduce((acc, b) => acc + b[5], 0) / 10;
            if (roc5 > 0.45 && volume > avgVol * 3.0) {
              activeTrades.VOL_BURST = {
                side: 'BUY',
                entryPrice: close,
                targetPrice: +(close * (1 + TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 0.996).toFixed(2),
                barsHeld: 0
              };
            } else if (roc5 < -0.45 && volume > avgVol * 3.0) {
              activeTrades.VOL_BURST = {
                side: 'SHORT',
                entryPrice: close,
                targetPrice: +(close * (1 - TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 1.004).toFixed(2),
                barsHeld: 0
              };
            }
          }

          // --- STRATEGY 2: 1-Min VWAP Band Upper/Lower Breakout ---
          if (!activeTrades.VWAP_EXPANSION && i >= 20) {
            const vwap = dayCandles.slice(0, i + 1).reduce((acc, b) => acc + (b[4] * b[5]), 0) / Math.max(1, dayCandles.slice(0, i + 1).reduce((acc, b) => acc + b[5], 0));
            const devPct = ((close - vwap) / vwap) * 100;
            if (devPct > 0.8 && prev[4] <= vwap * 1.008) {
              activeTrades.VWAP_EXPANSION = {
                side: 'BUY',
                entryPrice: close,
                targetPrice: +(close * (1 + TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 0.996).toFixed(2),
                barsHeld: 0
              };
            } else if (devPct < -0.8 && prev[4] >= vwap * 0.992) {
              activeTrades.VWAP_EXPANSION = {
                side: 'SHORT',
                entryPrice: close,
                targetPrice: +(close * (1 - TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 1.004).toFixed(2),
                barsHeld: 0
              };
            }
          }

          // --- STRATEGY 3: 5-EMA / 20-EMA Fast Momentum Scalp ---
          if (!activeTrades.FAST_EMA_CROSS && i >= 20) {
            const ema5 = dayCandles.slice(i - 5, i + 1).reduce((acc, b) => acc + b[4], 0) / 5;
            const ema20 = dayCandles.slice(i - 20, i + 1).reduce((acc, b) => acc + b[4], 0) / 20;
            const prevEma5 = dayCandles.slice(i - 6, i).reduce((acc, b) => acc + b[4], 0) / 5;
            const prevEma20 = dayCandles.slice(i - 21, i).reduce((acc, b) => acc + b[4], 0) / 20;

            if (ema5 > ema20 && prevEma5 <= prevEma20) {
              activeTrades.FAST_EMA_CROSS = {
                side: 'BUY',
                entryPrice: close,
                targetPrice: +(close * (1 + TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 0.996).toFixed(2),
                barsHeld: 0
              };
            } else if (ema5 < ema20 && prevEma5 >= prevEma20) {
              activeTrades.FAST_EMA_CROSS = {
                side: 'SHORT',
                entryPrice: close,
                targetPrice: +(close * (1 - TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 1.004).toFixed(2),
                barsHeld: 0
              };
            }
          }

          // --- STRATEGY 4: 09:20 AM Opening Range Micro-Breakout ---
          if (!activeTrades.RANGE_0920_BURST && timeNum >= 920 && timeNum <= 930 && range0920High > 0 && isFinite(range0920High)) {
            if (close > range0920High && prev[4] <= range0920High) {
              activeTrades.RANGE_0920_BURST = {
                side: 'BUY',
                entryPrice: close,
                targetPrice: +(close * (1 + TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 0.996).toFixed(2),
                barsHeld: 0
              };
            } else if (close < range0920Low && prev[4] >= range0920Low) {
              activeTrades.RANGE_0920_BURST = {
                side: 'SHORT',
                entryPrice: close,
                targetPrice: +(close * (1 - TARGET_PCT / 100)).toFixed(2),
                stopPrice: +(close * 1.004).toFixed(2),
                barsHeld: 0
              };
            }
          }

          // --- STRATEGY 5: Candle Body Aggression Impulse (75% Body + 2.5x Vol) ---
          if (!activeTrades.BODY_AGGRESSION && i >= 10) {
            const candleRange = high - low;
            const bodyRange = Math.abs(close - open);
            const avgVol = dayCandles.slice(i - 10, i).reduce((acc, b) => acc + b[5], 0) / 10;
            if (candleRange > 0 && (bodyRange / candleRange) >= 0.75 && volume > avgVol * 2.5) {
              if (close > open) {
                activeTrades.BODY_AGGRESSION = {
                  side: 'BUY',
                  entryPrice: close,
                  targetPrice: +(close * (1 + TARGET_PCT / 100)).toFixed(2),
                  stopPrice: +(close * 0.996).toFixed(2),
                  barsHeld: 0
                };
              } else {
                activeTrades.BODY_AGGRESSION = {
                  side: 'SHORT',
                  entryPrice: close,
                  targetPrice: +(close * (1 - TARGET_PCT / 100)).toFixed(2),
                  stopPrice: +(close * 1.004).toFixed(2),
                  barsHeld: 0
                };
              }
            }
          }
        }
      }
    } catch (e) {
      console.error(`Error in ${sym}:`, e.message);
    }
  }

  // Display Scalping Performance Summary
  console.log('| Scalping Strategy Name                   | Total Scalps | Target Hits (+0.55%) | 5-6m Time Exit | SL Hits | Win Rate | Net PnL (%) |');
  console.log('|------------------------------------------|--------------|----------------------|----------------|---------|----------|-------------|');

  let bestStratKey = null;
  let bestPnL = -Infinity;

  for (const [key, res] of Object.entries(results)) {
    const wr = res.total > 0 ? ((res.targetHits / res.total) * 100).toFixed(1) : '0.0';
    const pnl = res.totalPnL.toFixed(2);
    if (res.totalPnL > bestPnL) {
      bestPnL = res.totalPnL;
      bestStratKey = key;
    }
    console.log(`| ${res.name.padEnd(40)} | ${String(res.total).padStart(12)} | ${String(res.targetHits).padStart(20)} | ${String(res.timeOutExits).padStart(14)} | ${String(res.slHits).padStart(7)} | ${wr.padStart(7)}% | ${pnl.padStart(11)}% |`);
  }

  console.log('================================================================================');
  if (bestStratKey) {
    console.log(`\n👑 BEST HIGH-PROFIT SCALPING STRATEGY FOR NSE: "${results[bestStratKey].name}"`);
    console.log(`   Net Return: +${results[bestStratKey].totalPnL.toFixed(2)}% | Win Rate: ${((results[bestStratKey].targetHits / results[bestStratKey].total) * 100).toFixed(1)}% | Max Hold: 5-6 mins`);
  }
  console.log('================================================================================');
}

runScalpingBacktest();
