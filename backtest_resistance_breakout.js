// backtest_resistance_breakout.js
// Node.js backtest runner for Resistance Breakout Strategy (v6)
// Runs the fixed strategy on daily OHLCV data with portfolio simulation

const fs = require('fs');
const path = require('path');

// ==============================================================================
// CONFIGURATION (matches config.py v6)
// ==============================================================================
const CONFIG = {
  // Costs
  FRICTION_BPS: 41.56,
  FRICTION_DECIMAL: 0.004156,
  
  // OOS Split
  OOS_SPLIT_DATE: '2025-04-01',
  
  // Universe
  MIN_TURNOVER_CR: 2.0,
  REQUIRE_NIFTY_BULL: true,
  
  // Base Geometry
  BASE_LOOKBACK: 40,
  MACRO_LOOKBACK: 60,
  HIGH52W_LOOKBACK: 250,
  MIN_BASE_DEPTH: 0.03,
  MAX_BASE_DEPTH: 0.35,
  MIN_CEIL_AGE: 1,
  MIN_TOUCHES: 1,
  PENETRATION_BUFFER_ATR: 0.02,
  
  // Dual-Gate 52W
  BLUE_SKY_DIST_52W: -0.050,
  STAGE2_DIST_52W: -0.250,
  STAGE2_MAX_DIST_EMA200: 0.150,
  BASE_SYMMETRY_MIN_UPPER_HALF: 0.10,
  
  // Sprint Filters
  MAX_PRIOR_20D_RUN: 0.250,
  MAX_PRIOR_5D_RUN: 0.150,
  MAX_PRIOR_3D_RUN: 0.120,
  
  // VCP
  MAX_PRE_RANGE_3D: 0.120,
  
  // Candle Microstructure
  MIN_BODY_RATIO: 0.25,
  MIN_CLOSE_LOC: 0.40,
  MAX_UPPER_WICK: 0.50,
  MIN_RVOL: 2.0,
  MAX_RVOL: 10.0,
  
  // Execution
  MAX_CHASE_PCT: 0.030,
  
  // Risk & Targets
  STOP_METHOD: 'atrTrail',
  STOP_ATR_MULT: 2.0,
  MIN_RISK_PCT: 0.005,
  MAX_RISK_PCT: 0.060,
  TARGET_1_R: 1.5,
  BREAKEVEN_BUFFER_PCT: 0.010,
  RUNNER_EMA: 50,
  RUNNER_EXIT_SAME_DAY: true,
  USE_ADX_FILTER: true,
  MIN_ADX: 20,
  
  // Portfolio
  MAX_CONCURRENT_POSITIONS: 15,
  CAPITAL_PER_POSITION: 0.10,
  STARTING_CAPITAL: 1000000.0,
  MAX_HOLD_BARS: 20,
};

// ==============================================================================
// INDICATOR CALCULATIONS
// ==============================================================================
function calcEMA(prices, period) {
  const alpha = 2.0 / (period + 1.0);
  const ema = new Array(prices.length);
  ema[0] = prices[0];
  for (let i = 1; i < prices.length; i++) {
    ema[i] = alpha * prices[i] + (1.0 - alpha) * ema[i - 1];
  }
  return ema;
}

function calcWilderATR(high, low, close, period = 14) {
  const n = high.length;
  const tr = new Array(n);
  tr[0] = high[0] - low[0];
  for (let i = 1; i < n; i++) {
    tr[i] = Math.max(
      high[i] - low[i],
      Math.abs(high[i] - close[i - 1]),
      Math.abs(low[i] - close[i - 1])
    );
  }
  const atr = new Array(n);
  // First ATR is simple average of first 'period' TRs
  let sum = 0;
  for (let i = 0; i < period && i < n; i++) sum += tr[i];
  atr[period - 1] = sum / period;
  // Wilder's smoothing
  for (let i = period; i < n; i++) {
    atr[i] = (atr[i - 1] * (period - 1) + tr[i]) / period;
  }
  // Pad first period-1 with NaN
  for (let i = 0; i < period - 1; i++) atr[i] = NaN;
  return atr;
}

function calcVolSMA(volume, period = 20) {
  const n = volume.length;
  const sma = new Array(n).fill(NaN);
  let sum = 0;
  for (let i = 0; i < n; i++) {
    sum += volume[i];
    if (i >= period) sum -= volume[i - period];
    if (i >= period - 1) sma[i] = sum / period;
  }
  return sma;
}

function highest(arr, start, end) {
  let max = -Infinity;
  for (let i = start; i < end; i++) if (arr[i] > max) max = arr[i];
  return max;
}

function lowest(arr, start, end) {
  let min = Infinity;
  for (let i = start; i < end; i++) if (arr[i] < min) min = arr[i];
  return min;
}

// ==============================================================================
// STRATEGY EVALUATION (ported from resistanceBreakoutStrategy.js v6)
// ==============================================================================
function evaluateBreakout(data, i, niftyCandle) {
  // data contains all precomputed arrays
  if (i < CONFIG.MACRO_LOOKBACK + 1) return null;
  
  const close = data.close[i];
  const open = data.open[i];
  const high = data.high[i];
  const low = data.low[i];
  const volume = data.volume[i];
  const volSMA20 = data.volSMA20[i];
  const curATR = data.atr14[i];
  const ema20 = data.ema20[i];
  const ema50 = data.ema50[i];
  const ema200 = data.ema200[i];
  const adx = data.adx14 ? data.adx14[i] : null;
  const turnoverCr = data.turnoverCr;
  
  // Core Regime Gates
  if (close < ema200) return null;
  if (turnoverCr < CONFIG.MIN_TURNOVER_CR) return null;
  if (niftyCandle) {
    if (!niftyCandle.bull) return null; // Requires NIFTY > 50 EMA + positive 20/50 EMA slope
  } else return null;
  if (!volSMA20 || volSMA20 <= 0 || !curATR || curATR <= 0) return null;
  if (CONFIG.USE_ADX_FILTER && adx && adx < CONFIG.MIN_ADX) return null;
  
  // Base Geometry (40-bar)
  const baseStart = i - CONFIG.BASE_LOOKBACK;
  const baseEnd = i;
  let ceiling40 = -Infinity;
  let floor40 = Infinity;
  let highestBarRelIdx40 = 0;
  for (let j = baseStart; j < baseEnd; j++) {
    if (data.high[j] > ceiling40) {
      ceiling40 = data.high[j];
      highestBarRelIdx40 = j - baseStart;
    }
    if (data.low[j] < floor40) floor40 = data.low[j];
  }
  
  // Macro Ceiling (60-bar)
  const macroStart = i - CONFIG.MACRO_LOOKBACK;
  const macroEnd = i;
  let macroCeiling = -Infinity;
  let macroCeilingIdx = 0;
  for (let k = macroStart; k < macroEnd; k++) {
    if (data.high[k] > macroCeiling) {
      macroCeiling = data.high[k];
      macroCeilingIdx = k - macroStart;
    }
  }
  
  const trueResistance = Math.max(ceiling40, macroCeiling);
  
  // Penetration
  if (close < trueResistance + CONFIG.PENETRATION_BUFFER_ATR * curATR) return null;
  
  // Base Symmetry
  const midBase = floor40 + 0.5 * (trueResistance - floor40);
  let upperHalfCount = 0;
  for (let j = baseStart; j < baseEnd; j++) {
    if (data.close[j] >= midBase) upperHalfCount++;
  }
  if (upperHalfCount / CONFIG.BASE_LOOKBACK < CONFIG.BASE_SYMMETRY_MIN_UPPER_HALF) return null;
  
  // 52W High Proximity - Dual Gate
  const w52Start = Math.max(0, i - CONFIG.HIGH52W_LOOKBACK);
  const high52w = highest(data.high, w52Start, i);
  const dist52w = (close - high52w) / high52w;
  const dist200 = (close - ema200) / ema200;
  
  const isBlueSky = dist52w >= CONFIG.BLUE_SKY_DIST_52W;
  const isStage2Base = (dist52w >= CONFIG.STAGE2_DIST_52W) && (dist200 <= CONFIG.STAGE2_MAX_DIST_EMA200);
  if (!isBlueSky && !isStage2Base) return null;
  
  // Ceiling Age on TRUE resistance
  let ceilAge;
  if (trueResistance === ceiling40) {
    ceilAge = CONFIG.BASE_LOOKBACK - highestBarRelIdx40;
  } else {
    ceilAge = CONFIG.MACRO_LOOKBACK - macroCeilingIdx;
  }
  
  // Pre-breakout test-wick protection
  if (ceilAge < CONFIG.MIN_CEIL_AGE) {
    for (let j = macroStart; j < macroEnd - 3; j++) {
      if (data.high[j] >= trueResistance * 0.985) {
        ceilAge = macroEnd - j;
        break;
      }
    }
  }
  if (ceilAge < CONFIG.MIN_CEIL_AGE && !isBlueSky) return null;
  
  // Sprint Filters
  const bar20Ago = data.close[Math.max(0, i - 20)];
  if (bar20Ago) {
    const prior20dRun = (close - bar20Ago) / bar20Ago;
    if (prior20dRun > CONFIG.MAX_PRIOR_20D_RUN) return null;
  }
  
  const bar5Ago = data.close[Math.max(0, i - 5)];
  if (bar5Ago) {
    const prior5dRun = (close - bar5Ago) / bar5Ago;
    if (prior5dRun > CONFIG.MAX_PRIOR_5D_RUN) return null;
  }
  
  const bar3Ago = data.close[Math.max(0, i - 3)];
  if (bar3Ago) {
    const prior3dRun = (close - bar3Ago) / bar3Ago;
    if (prior3dRun > CONFIG.MAX_PRIOR_3D_RUN) return null;
  }
  
  // VCP Pre-range
  if (i >= 3) {
    const preH3 = highest(data.high, i - 3, i);
    const preL3 = lowest(data.low, i - 3, i);
    if ((preH3 - preL3) / preL3 > CONFIG.MAX_PRE_RANGE_3D) return null;
  }
  
  // Base Depth
  const baseDepth = (trueResistance - floor40) / trueResistance;
  if (baseDepth < CONFIG.MIN_BASE_DEPTH || baseDepth > CONFIG.MAX_BASE_DEPTH) return null;
  
  // Touches
  let touches = 0;
  for (let j = macroStart; j < macroEnd; j++) {
    if (data.high[j] >= trueResistance * 0.985) touches++;
  }
  if (touches < CONFIG.MIN_TOUCHES && !isBlueSky) return null;
  
  // Candle Microstructure
  const candleRange = Math.max(high - low, 1e-4);
  const body = close - open;
  const bodyRatio = body / candleRange;
  const closeLoc = (close - low) / candleRange;
  const upperWick = (high - Math.max(open, close)) / candleRange;
  const rvol = volume / volSMA20;
  
  if (close <= open || bodyRatio < CONFIG.MIN_BODY_RATIO || closeLoc < CONFIG.MIN_CLOSE_LOC || upperWick > CONFIG.MAX_UPPER_WICK) return null;
  if (rvol < CONFIG.MIN_RVOL || rvol > CONFIG.MAX_RVOL) return null;
  
  // Stop Loss
  let initialStop;
  if (CONFIG.STOP_METHOD === 'baseFloor') {
    initialStop = floor40;
  } else if (CONFIG.STOP_METHOD === 'atrTrail') {
    // ATR-based stop from entry price (close)
    initialStop = close - CONFIG.STOP_ATR_MULT * curATR;
  } else if (CONFIG.STOP_METHOD === 'hybrid') {
    // Hybrid: structural floor (baseFloor) capped by ATR distance
    // Use the HIGHER stop (less risk) between baseFloor and ATR stop
    const atrStop = close - CONFIG.STOP_ATR_MULT * curATR;
    initialStop = Math.max(floor40, atrStop);
  } else {
    initialStop = Math.max(floor40, low - CONFIG.STOP_ATR_MULT * curATR);
  }
  initialStop = Math.round(initialStop * 100) / 100;
  
  // Risk Validation
  const entryPrice = close;
  const riskDistance = entryPrice - initialStop;
  const riskPct = riskDistance / entryPrice;
  if (riskPct > CONFIG.MAX_RISK_PCT || riskPct < CONFIG.MIN_RISK_PCT) return null;
  
  // Target 1
  const target1Price = Math.round((entryPrice + CONFIG.TARGET_1_R * riskDistance) * 100) / 100;
  const breakevenStop = Math.round((entryPrice + riskDistance) * 100) / 100; // 1R breakeven
  
  // Runner EMA
  const runnerEMA = data['ema' + CONFIG.RUNNER_EMA] ? data['ema' + CONFIG.RUNNER_EMA][i] : ema50;
  
  // Order
  const orderLimitPrice = Math.round(trueResistance * (1.0 + CONFIG.MAX_CHASE_PCT) * 100) / 100;
  
  return {
    symbol: data.symbol,
    date: data.dates[i],
    classification: isBlueSky ? 'BLUE_SKY_BREAKOUT' : 'STAGE2_BASE_BREAKOUT',
    gate: isBlueSky ? 'BLUE_SKY' : 'STAGE2_BASE',
    currentPrice: close,
    ceilingResistance: trueResistance,
    ceilAgeBars: ceilAge,
    dist52wPct: Math.round(dist52w * 1000) / 10,
    dist200Pct: Math.round(dist200 * 1000) / 10,
    baseFloor: floor40,
    baseDepthPct: Math.round(baseDepth * 1000) / 10,
    rvol: Math.round(rvol * 100) / 100,
    execution: {
      orderType: 'BUY_STOP_LIMIT',
      stopTrigger: trueResistance,
      limitPrice: orderLimitPrice,
      initialStopLoss: initialStop,
      riskPct: (riskPct * 100).toFixed(2) + '%',
      riskDistance: Math.round(riskDistance * 100) / 100,
      target1: target1Price,
      target1R: CONFIG.TARGET_1_R,
      breakevenStop: breakevenStop,
      runnerEMA: CONFIG.RUNNER_EMA,
      runnerExitMode: CONFIG.RUNNER_EXIT_SAME_DAY ? 'SAME_DAY_CLOSE' : 'NEXT_DAY_OPEN',
      frictionBps: CONFIG.FRICTION_BPS,
    },
    // For simulation
    _entryPrice: entryPrice,
    _initialStop: initialStop,
    _target1Price: target1Price,
    _breakevenStop: breakevenStop,
    _runnerEMA: runnerEMA,
    _riskDistance: riskDistance,
    _riskPct: riskPct,
  };
}

// ==============================================================================
// DATA LOADING
// ==============================================================================
function loadUniverse() {
  const uniPath = path.join(__dirname, 'data', 'universe_filtered.json');
  const uni = JSON.parse(fs.readFileSync(uniPath, 'utf8'));
  return uni.stocks.filter(s => s.avgTurnoverCr >= CONFIG.MIN_TURNOVER_CR);
}

function loadNifty() {
  const niftyPath = path.join(__dirname, 'data', 'ohlcv_3y', 'NIFTYBEES.json');
  const raw = JSON.parse(fs.readFileSync(niftyPath, 'utf8'));
  const candles = raw.candles;
  const dates = candles.map(c => c[0].slice(0, 10));
  const closes = candles.map(c => c[4]);
  const ema20 = calcEMA(closes, 20);
  const ema50 = calcEMA(closes, 50);
  const map = {};
  for (let i = 0; i < dates.length; i++) {
    const ema20Slope = i > 0 ? ema20[i] - ema20[i-1] : 0;
    const ema50Slope = i > 0 ? ema50[i] - ema50[i-1] : 0;
    map[dates[i]] = { 
      close: closes[i], 
      ema20: ema20[i],
      ema50: ema50[i],
      ema20Slope,
      ema50Slope,
      bull: closes[i] >= ema50[i] && ema20Slope > 0 && ema50Slope > 0 
    };
  }
  return map;
}

function loadSymbolData(symbol) {
  const filePath = path.join(__dirname, 'data', 'ohlcv_3y', symbol + '.json');
  if (!fs.existsSync(filePath)) return null;
  const raw = JSON.parse(fs.readFileSync(filePath, 'utf8'));
  const candles = raw.candles;
  if (candles.length < 220) return null;
  
  const dates = candles.map(c => c[0].slice(0, 10));
  const open = candles.map(c => c[1]);
  const high = candles.map(c => c[2]);
  const low = candles.map(c => c[3]);
  const close = candles.map(c => c[4]);
  const volume = candles.map(c => c[5]);
  
  // Indicators
  const volSMA20 = calcVolSMA(volume, 20);
  const atr14 = calcWilderATR(high, low, close, 14);
  const ema20 = calcEMA(close, 20);
  const ema50 = calcEMA(close, 50);
  const ema200 = calcEMA(close, 200);
  
  return {
    symbol,
    dates,
    open,
    high,
    low,
    close,
    volume,
    volSMA20,
    atr14,
    ema20,
    ema50,
    ema200,
    turnoverCr: 0, // Will be set from universe
  };
}

// ==============================================================================
// PORTFOLIO SIMULATION
// ==============================================================================
function runPortfolioSimulation(signals, allData, niftyMap) {
  const allDates = [...new Set(Object.values(allData).flatMap(d => d.dates))].sort();
  
  let cash = CONFIG.STARTING_CAPITAL;
  const openPositions = [];
  const closedTrades = [];
  
  // Group signals by entry date (next day after signal)
  const signalsByEntryDate = {};
  for (const s of signals) {
    const signalIdx = allData[s.symbol].dates.indexOf(s.date);
    const entryDate = allData[s.symbol].dates[signalIdx + 1];
    if (!entryDate) continue;
    if (!signalsByEntryDate[entryDate]) signalsByEntryDate[entryDate] = [];
    signalsByEntryDate[entryDate].push(s);
  }
  
  for (const currentDate of allDates) {
    // Process exits
    const remainingPositions = [];
    for (const pos of openPositions) {
      const data = allData[pos.symbol];
      const idx = data.dates.indexOf(currentDate);
      if (idx === -1) { remainingPositions.push(pos); continue; }
      
      const bar = {
        open: data.open[idx],
        high: data.high[idx],
        low: data.low[idx],
        close: data.close[idx],
        ema: data['ema' + CONFIG.RUNNER_EMA] ? data['ema' + CONFIG.RUNNER_EMA][idx] : data.ema50[idx],
      };

      // Add ATR for trailing
      const atr = data.atr14[idx];
      
      pos.barsHeld++;
      pos.highs.push(bar.high);
      pos.lows.push(bar.low);
      
      let activeStop = pos.currentStop;
      let exitOccurred = false;
      let exitPrice = 0;
      let exitReason = '';
      
      // Check stop/breakeven
      if (bar.low <= activeStop) {
        exitPrice = Math.min(bar.open, activeStop);
        exitReason = activeStop <= pos.initialStop * 1.001 ? 'Stop Loss Hit' : 'Breakeven Trailed';
        exitOccurred = true;
      }
      // Check target 1
      else if (!pos.hitT1 && bar.high >= pos.target1Price) {
        pos.hitT1 = true;
        pos.t1Price = Math.max(bar.open, pos.target1Price);
        // After target1, move stop to breakeven (1R) first
        pos.currentStop = pos.breakevenStop;
        activeStop = pos.currentStop;
      }
      // Check runner exit (50 EMA trail)
      else if (pos.hitT1) {
        if (CONFIG.RUNNER_EXIT_SAME_DAY) {
          if (bar.close < bar.ema) {
            exitPrice = bar.close;
            exitReason = '50 EMA Trailing Exit (Same Day)';
            exitOccurred = true;
          }
        } else {
          // Next day open exit - simplified
          if (pos.emaCrossedYesterday) {
            exitPrice = bar.open;
            exitReason = '50 EMA Trailing Exit (Next Open)';
            exitOccurred = true;
          } else if (bar.close < bar.ema) {
            pos.emaCrossedYesterday = true;
          }
        }
        
        // Also update ATR trailing stop as backup (only moves up)
        // Use 3.0 ATR for wider trail after breakeven
        if (atr && atr > 0) {
          const trailStop = bar.high - 3.0 * atr;
          if (trailStop > pos.currentStop) {
            pos.currentStop = trailStop;
            activeStop = pos.currentStop;
          }
        }
        
        // Check if ATR trailing stop hit (backup exit)
        if (!exitOccurred && bar.low <= activeStop) {
          exitPrice = Math.min(bar.open, activeStop);
          exitReason = 'ATR Trailing Exit';
          exitOccurred = true;
        }
      }
      // Max hold
      else if (pos.barsHeld >= CONFIG.MAX_HOLD_BARS) {
        exitPrice = bar.close;
        exitReason = 'Max Hold Expired';
        exitOccurred = true;
      }
      
      if (exitOccurred) {
        const grossRet = (exitPrice - pos.entryPrice) / pos.entryPrice;
        const netRet = grossRet - CONFIG.FRICTION_DECIMAL;
        const rMult = netRet / pos.riskPct;
        
        closedTrades.push({
          symbol: pos.symbol,
          sigDate: pos.sigDate,
          entryDate: pos.entryDate,
          entryPrice: pos.entryPrice,
          exitDate: currentDate,
          exitPrice,
          netRet,
          rMult,
          win: netRet > 0,
          exitReason,
          isOOS: pos.entryDate >= CONFIG.OOS_SPLIT_DATE,
          mfePct: (Math.max(...pos.highs) - pos.entryPrice) / pos.entryPrice * 100,
          maePct: (Math.min(...pos.lows) - pos.entryPrice) / pos.entryPrice * 100,
        });
        
        const proceeds = pos.positionValue * (1 + netRet);
        cash += proceeds;
      } else {
        remainingPositions.push(pos);
      }
    }
    openPositions.length = 0;
    openPositions.push(...remainingPositions);
    
    // Process new entries
    if (signalsByEntryDate[currentDate]) {
      for (const s of signalsByEntryDate[currentDate]) {
        if (openPositions.length >= CONFIG.MAX_CONCURRENT_POSITIONS) break;
        if (openPositions.some(p => p.symbol === s.symbol)) continue;
        
        const data = allData[s.symbol];
        const idx = data.dates.indexOf(currentDate);
        if (idx === -1) continue;
        
        const dayOpen = data.open[idx];
        const maxAllowedOpen = s._entryPrice * (1 + CONFIG.MAX_CHASE_PCT);
        if (dayOpen > maxAllowedOpen) continue;
        
        const fillPrice = dayOpen;
        const riskDistance = fillPrice - s._initialStop;
        const riskPct = riskDistance / fillPrice;
        if (riskPct > CONFIG.MAX_RISK_PCT || riskPct < CONFIG.MIN_RISK_PCT) continue;
        
        const allocated = cash * CONFIG.CAPITAL_PER_POSITION;
        cash -= allocated;
        
        openPositions.push({
          symbol: s.symbol,
          sigDate: s.date,
          entryDate: currentDate,
          entryPrice: fillPrice,
          initialStop: s._initialStop,
          currentStop: s._initialStop,
          target1Price: s._target1Price,
          breakevenStop: s._breakevenStop,
          runnerEMA: s._runnerEMA,
          riskPct,
          riskDistance,
          hitT1: false,
          t1Price: 0,
          emaCrossedYesterday: false,
          barsHeld: 0,
          highs: [data.high[idx]],
          lows: [data.low[idx]],
          positionValue: allocated,
        });
      }
    }
  }
  
  return closedTrades;
}

// ==============================================================================
// METRICS
// ==============================================================================
function calcWilsonCI(wins, total) {
  if (total === 0) return { p: 0, low: 0, high: 0 };
  const z = 1.95996;
  const p = wins / total;
  const denom = 1 + z*z/total;
  const center = (p + z*z/(2*total)) / denom;
  const margin = (z * Math.sqrt(p*(1-p)/total + z*z/(4*total*total))) / denom;
  return { p, low: Math.max(0, center - margin), high: Math.min(1, center + margin) };
}

function calcMetrics(trades) {
  const total = trades.length;
  const wins = trades.filter(t => t.win);
  const losses = trades.filter(t => !t.win);
  
  const wc = calcWilsonCI(wins.length, total);
  const winRate = (wins.length / total) * 100;
  
  const rList = trades.map(t => t.rMult);
  const meanR = rList.reduce((a,b) => a+b, 0) / total;
  
  const posR = rList.filter(r => r > 0).reduce((a,b) => a+b, 0);
  const negR = Math.abs(rList.filter(r => r <= 0).reduce((a,b) => a+b, 0));
  const pf = negR > 0 ? posR / negR : 999;
  
  const avgWin = wins.length ? wins.reduce((a,b) => a + b.netRet, 0) / wins.length * 100 : 0;
  const avgLoss = losses.length ? losses.reduce((a,b) => a + b.netRet, 0) / losses.length * 100 : 0;
  
  return {
    total,
    wins: wins.length,
    losses: losses.length,
    winRate: winRate.toFixed(2),
    wilsonCI: [wc.low*100, wc.high*100].map(x => x.toFixed(2)),
    pf: pf.toFixed(2),
    meanR: meanR.toFixed(4),
    avgWin: avgWin.toFixed(2),
    avgLoss: avgLoss.toFixed(2),
  };
}

// ==============================================================================
// MAIN
// ==============================================================================
async function main() {
  console.log('Loading universe...');
  const universe = loadUniverse();
  console.log('Universe: ' + universe.length + ' symbols (turnover >= ' + CONFIG.MIN_TURNOVER_CR + ' Cr)');
  
  console.log('Loading NIFTY...');
  const niftyMap = loadNifty();
  
  console.log('Loading symbol data...');
  const allData = {};
  for (const stock of universe) {
    const data = loadSymbolData(stock.symbol);
    if (data) {
      data.turnoverCr = stock.avgTurnoverCr;
      allData[stock.symbol] = data;
    }
  }
  console.log('Loaded ' + Object.keys(allData).length + ' symbols');
  
  console.log('Generating signals...');
  const allSignals = [];
  for (const [symbol, data] of Object.entries(allData)) {
    for (let i = CONFIG.MACRO_LOOKBACK; i < data.dates.length - 1; i++) {
      const niftyCandle = niftyMap[data.dates[i]];
      const sig = evaluateBreakout(data, i, niftyCandle);
      if (sig) allSignals.push(sig);
    }
  }
  console.log('Total signals: ' + allSignals.length);
  
  console.log('Running portfolio simulation...');
  const trades = runPortfolioSimulation(allSignals, allData, niftyMap);
  console.log('Executed trades: ' + trades.length);
  
  // Split
  const trainTrades = trades.filter(t => !t.isOOS);
  const oosTrades = trades.filter(t => t.isOOS);
  
  console.log('\n========== RESULTS ==========');
  console.log('--- FULL ---');
  console.log(calcMetrics(trades));
  console.log('--- TRAIN (pre-2025-04-01) ---');
  console.log(calcMetrics(trainTrades));
  console.log('--- OOS (2025-04-01 onward) ---');
  console.log(calcMetrics(oosTrades));
  
  // Save detailed trades
  fs.writeFileSync('backtest_trades_v6.json', JSON.stringify(trades, null, 2));
  console.log('\nTrades saved to backtest_trades_v6.json');
}

main().catch(console.error);
