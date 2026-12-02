'use strict';

/**
 * scratch/trade_simulator.js
 *
 * Unified, canonical trade execution simulator for 1-minute OHLCV candle data.
 *
 * Core Quantitative & Execution Guarantees:
 * 1. STRICT CAUSALITY & NEXT-BAR OPEN EXECUTION:
 *    Signal on bar i. Fill strictly on bar i+1 open (`entryPrice = bars[i+1].o`).
 * 2. FILL-ANCHORED TARGET GEOMETRY:
 *    Initial risk R is computed from actual fill: `initialRisk = entryPrice - stopLoss`.
 *    Target is anchored to fill: `targetPrice = entryPrice + (initialRisk * targetRR)`.
 *    Eliminates target-entry mismatch when `nextBar.o != signalBar.c`.
 * 3. REALISTIC GAP HANDLING:
 *    - Stop exit with open gap down: `exitPrice = Math.min(kb.o, stopLoss)`.
 *    - Target exit with open gap up: `exitPrice = Math.max(kb.o, targetPrice)`.
 *    - Open gap through stop at entry: detected immediately.
 * 4. CONSERVATIVE DUAL SAME-BAR TOUCH RESOLUTION:
 *    If `kb.l <= stopLoss && kb.h >= targetPrice` on the same 1m candle, exit is
 *    settled at stop loss with reason 'STOP_DUAL' and flagged in diagnostics.
 * 5. COMPREHENSIVE DROPPED TRADE ACCOUNTING:
 *    Tracks every offered signal and categorizes why unentered setups were dropped:
 *    - 'NO_NEXT_BAR': Signal on final bar of session.
 *    - 'GAP_THROUGH_STOP_ON_OPEN': Bar i+1 opened at or below stop loss.
 *    - 'INSUFFICIENT_RR': Structural target yields realized RR < minRR.
 *    - 'STOP_TOO_WIDE': Risk exceeds maxRiskBps cap.
 * 6. SESSION BOUNDARY & EOD SETTLEMENT:
 *    Positions unsettled before cutoff (or session end) exit at the bar's close ('EOD').
 */

/**
 * Seeded PRNG (Mulberry32) for deterministic, reproducible bootstrap resampling.
 */
function mulberry32(seed) {
  return function() {
    let t = (seed += 0x6D2B79F5);
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Simulate trade execution for a single signal.
 *
 * @param {Array<Object>} bars - Array of candle objects { time, o, h, l, c, v }
 * @param {number} signalBarIdx - Index i of the signal bar
 * @param {Object} config - Signal configuration:
 *    - stopLoss: number
 *    - targetType: 'FIXED_RR' | 'STRUCTURAL'
 *    - targetRR: number (used if targetType === 'FIXED_RR')
 *    - structuralTarget: number (used if targetType === 'STRUCTURAL')
 *    - minRR: number (optional, e.g. 2.0)
 *    - maxRiskBps: number (optional, e.g. 150)
 *    - eodTime: string (optional, default '15:25')
 *    - gapOnOpenAction: 'DROP' | 'IMMEDIATE_STOP' (default 'DROP')
 * @returns {Object} Result object with status: 'ENTERED' | 'DROPPED', trade details, and diagnostics
 */
function simulateTrade(bars, signalBarIdx, config) {
  const {
    side = 'LONG',
    stopLoss,
    targetType = 'FIXED_RR',
    targetRR = 1.5,
    structuralTarget = null,
    minRR = null,
    maxRiskBps = null,
    eodTime = '15:25',
    gapOnOpenAction = 'DROP'
  } = config;

  const isLong = side === 'LONG';

  // 1. Validate that next bar exists
  if (signalBarIdx + 1 >= bars.length) {
    return {
      status: 'DROPPED',
      dropReason: 'NO_NEXT_BAR',
      trade: null
    };
  }

  const entryBarIdx = signalBarIdx + 1;
  const entryBar = bars[entryBarIdx];
  const entryPrice = entryBar.o;
  const initialRisk = isLong ? +(entryPrice - stopLoss).toFixed(4) : +(stopLoss - entryPrice).toFixed(4);

  // 2. Check for gap through stop on entry open
  if (initialRisk <= 0) {
    return {
      status: 'DROPPED',
      dropReason: 'GAP_THROUGH_STOP_ON_OPEN',
      entryPrice,
      stopLoss,
      initialRisk,
      trade: null
    };
  }

  // 3. Determine target price and evaluate structural RR filters
  let targetPrice;
  let realizedRR;

  if (targetType === 'FIXED_RR') {
    targetPrice = isLong
      ? +(entryPrice + (initialRisk * targetRR)).toFixed(4)
      : +(entryPrice - (initialRisk * targetRR)).toFixed(4);
    realizedRR = targetRR;
  } else if (targetType === 'STRUCTURAL') {
    if (structuralTarget == null) {
      throw new Error('simulateTrade: structuralTarget must be provided when targetType is STRUCTURAL');
    }
    targetPrice = +structuralTarget.toFixed(4);

    // If target is in the wrong direction
    if (isLong && targetPrice <= entryPrice) {
      return {
        status: 'DROPPED',
        dropReason: 'TARGET_NOT_ABOVE_ENTRY',
        entryPrice,
        stopLoss,
        targetPrice,
        initialRisk,
        trade: null
      };
    }
    if (!isLong && targetPrice >= entryPrice) {
      return {
        status: 'DROPPED',
        dropReason: 'TARGET_NOT_BELOW_ENTRY',
        entryPrice,
        stopLoss,
        targetPrice,
        initialRisk,
        trade: null
      };
    }

    realizedRR = isLong
      ? +((targetPrice - entryPrice) / initialRisk).toFixed(4)
      : +((entryPrice - targetPrice) / initialRisk).toFixed(4);

    if (minRR != null && realizedRR < minRR) {
      return {
        status: 'DROPPED',
        dropReason: 'INSUFFICIENT_RR',
        entryPrice,
        stopLoss,
        targetPrice,
        initialRisk,
        realizedRR,
        trade: null
      };
    }
  } else {
    throw new Error(`simulateTrade: unknown targetType '${targetType}'`);
  }

  // 4. Max stop risk cap
  const riskBps = +((initialRisk / entryPrice) * 10000).toFixed(2);
  if (maxRiskBps != null && riskBps > maxRiskBps) {
    return {
      status: 'DROPPED',
      dropReason: 'STOP_TOO_WIDE',
      entryPrice,
      stopLoss,
      initialRisk,
      riskBps,
      trade: null
    };
  }

  // 5. Execution loop across subsequent bars starting at entryBarIdx
  let exitPrice = null;
  let exitReason = null;
  let exitBarIdx = -1;
  let exitTime = null;
  let dualHit = false;

  for (let k = entryBarIdx; k < bars.length; k++) {
    const kb = bars[k];

    // On bars AFTER entry bar, check open price gap
    if (k > entryBarIdx) {
      if (isLong) {
        if (kb.o <= stopLoss) {
          exitPrice = Math.min(kb.o, stopLoss);
          exitReason = 'STOP';
          exitBarIdx = k;
          exitTime = kb.time;
          break;
        }
        if (kb.o >= targetPrice) {
          exitPrice = Math.max(kb.o, targetPrice);
          exitReason = 'TARGET';
          exitBarIdx = k;
          exitTime = kb.time;
          break;
        }
      } else {
        if (kb.o >= stopLoss) {
          exitPrice = Math.max(kb.o, stopLoss);
          exitReason = 'STOP';
          exitBarIdx = k;
          exitTime = kb.time;
          break;
        }
        if (kb.o <= targetPrice) {
          exitPrice = Math.min(kb.o, targetPrice);
          exitReason = 'TARGET';
          exitBarIdx = k;
          exitTime = kb.time;
          break;
        }
      }
    }

    // Check intrabar extremes
    const hitStop = isLong ? (kb.l <= stopLoss) : (kb.h >= stopLoss);
    const hitTarget = isLong ? (kb.h >= targetPrice) : (kb.l <= targetPrice);

    if (hitStop && hitTarget) {
      // Conservative policy: stop executes first
      exitPrice = stopLoss;
      exitReason = 'STOP_DUAL';
      exitBarIdx = k;
      exitTime = kb.time;
      dualHit = true;
      break;
    } else if (hitStop) {
      exitPrice = isLong ? Math.min(kb.o, stopLoss) : Math.max(kb.o, stopLoss);
      exitReason = 'STOP';
      exitBarIdx = k;
      exitTime = kb.time;
      break;
    } else if (hitTarget) {
      exitPrice = isLong ? Math.max(kb.o, targetPrice) : Math.min(kb.o, targetPrice);
      exitReason = 'TARGET';
      exitBarIdx = k;
      exitTime = kb.time;
      break;
    }

    // End-of-day market close settlement
    const isLastBar = k === bars.length - 1;
    const isEodCutoff = eodTime && kb.time >= eodTime;
    if (isLastBar || isEodCutoff) {
      exitPrice = kb.c;
      exitReason = 'EOD';
      exitBarIdx = k;
      exitTime = kb.time;
      break;
    }
  }

  if (exitPrice == null) {
    return {
      status: 'DROPPED',
      dropReason: 'SESSION_TERMINATED_WITHOUT_EXIT',
      trade: null
    };
  }

  const grossPoints = isLong ? +(exitPrice - entryPrice).toFixed(4) : +(entryPrice - exitPrice).toFixed(4);
  const grossBps = +((grossPoints / entryPrice) * 10000).toFixed(2);
  const grossR = +(grossPoints / initialRisk).toFixed(4);

  return {
    status: 'ENTERED',
    trade: {
      entryBarIdx,
      entryTime: entryBar.time,
      entryPrice,
      stopLoss,
      targetPrice,
      initialRisk,
      riskBps,
      targetRR: realizedRR,
      exitBarIdx,
      exitTime,
      exitPrice,
      exitReason,
      barsHeld: exitBarIdx - entryBarIdx + 1,
      grossPoints,
      grossBps,
      grossR,
      dualHit
    }
  };
}

/**
 * Two-way cluster bootstrap (Cameron, Gelbach, & Miller, 2011).
 *
 * Independently resamples Date clusters and Symbol clusters with replacement.
 * For each trade i on (date d_i, symbol s_i), the resampled weight is:
 *    w_i = m(d_i) * m(s_i)
 * where m(d) is the draw frequency of date d, and m(s) is the draw frequency of symbol s.
 * The bootstrap estimate is:
 *    R* = sum(w_i * R_i) / sum(w_i)
 *
 * Uses a seeded PRNG for 100% deterministic reproducibility.
 */
function twoWayClusterBootstrap(trades, nIterations = 1000, costBps = 15, seed = 42) {
  if (!trades || trades.length === 0) {
    return { meanR: 0, ciLower: 0, ciUpper: 0 };
  }

  const rand = mulberry32(seed);

  // Collect unique dates and symbols
  const dateSet = new Set();
  const symSet = new Set();
  for (const t of trades) {
    dateSet.add(t.date);
    symSet.add(t.sym);
  }
  const dates = Array.from(dateSet);
  const syms = Array.from(symSet);
  const numDates = dates.length;
  const numSyms = syms.length;

  const bootMeans = [];

  for (let b = 0; b < nIterations; b++) {
    // 1. Resample dates with replacement
    const dateCounts = {};
    for (let i = 0; i < numDates; i++) {
      const d = dates[Math.floor(rand() * numDates)];
      dateCounts[d] = (dateCounts[d] || 0) + 1;
    }

    // 2. Resample symbols with replacement
    const symCounts = {};
    for (let i = 0; i < numSyms; i++) {
      const s = syms[Math.floor(rand() * numSyms)];
      symCounts[s] = (symCounts[s] || 0) + 1;
    }

    // 3. Compute weighted net R
    let weightedSum = 0;
    let totalWeight = 0;

    for (const t of trades) {
      const md = dateCounts[t.date] || 0;
      const ms = symCounts[t.sym] || 0;
      const w = md * ms;
      if (w > 0) {
        const netBps = t.grossBps - costBps;
        const netR = t.riskBps > 0 ? netBps / t.riskBps : 0;
        weightedSum += w * netR;
        totalWeight += w;
      }
    }

    if (totalWeight > 0) {
      bootMeans.push(weightedSum / totalWeight);
    }
  }

  bootMeans.sort((a, b) => a - b);
  const ciLower = bootMeans[Math.floor(bootMeans.length * 0.025)] ?? 0;
  const ciUpper = bootMeans[Math.floor(bootMeans.length * 0.975)] ?? 0;

  // Unweighted sample net mean
  let totalNetR = 0;
  for (const t of trades) {
    const netBps = t.grossBps - costBps;
    totalNetR += t.riskBps > 0 ? netBps / t.riskBps : 0;
  }
  const meanR = totalNetR / trades.length;

  return { meanR, ciLower, ciUpper };
}

module.exports = {
  simulateTrade,
  twoWayClusterBootstrap,
  mulberry32
};
