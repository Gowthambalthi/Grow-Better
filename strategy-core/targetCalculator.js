/**
 * Target calculator for liveMinuteEngine.js logic
 * Computes target prices for long and short positions based on the same rules.
 * 
 * @param {Object} params - Input parameters
 * @param {number} params.entryPrice - Entry price of the position
 * @param {number} params.vwap - Volume weighted average price
 * @param {number} params.currentPrice - Current price (used to compute vwapDistPct)
 * @param {boolean} params.structStopMode - Whether structural stop mode is enabled
 * @param {number} [params.shortTargetBps=75] - Short target bps cap in fixed mode
 * @param {number} [params.structTargetRr=1.0] - Structural target reward-to-risk ratio
 * @param {number} [params.stopBps] - Precomputed stop bps (if structStopMode is true, this should be the structural stop bps)
 * @returns {{long: number, short: number}} Target prices for long and short
 */
function calculateTarget(params = {}) {
  const {
    entryPrice,
    vwap,
    currentPrice,
    side,
    action,
    direction,
    structStopMode = false,
    shortTargetBps = 75,
    longTargetBps,
    structTargetRr = 1.0,
    stopBps,
    tickSize = 0.05
  } = params;

  // Resolve entry and current prices safely
  const entry = Number(entryPrice !== undefined ? entryPrice : currentPrice);
  const px = Number(currentPrice !== undefined ? currentPrice : entryPrice);

  if (!Number.isFinite(entry) || entry <= 0) {
    return {
      long: null,
      short: null,
      target: null,
      stopLoss: null,
      targetBps: null,
      stopBps: null,
      riskPts: null,
      rewardPts: null,
      riskReward: null,
      error: 'Invalid entry/current price'
    };
  }

  // Calculate vwapDistPct if stopBps not provided (fixed mode)
  let computedStopBps;
  if (typeof stopBps === 'undefined' || stopBps === null) {
    const v = Number(vwap);
    const vwapDistPct = (Number.isFinite(v) && v > 0 && Number.isFinite(px))
      ? ((px - v) / v) * 100
      : 0;
    computedStopBps = Math.max(45, Math.min(55, Math.round((Math.abs(vwapDistPct) + 0.25) * 100)));
  } else {
    computedStopBps = Number(stopBps);
    if (!Number.isFinite(computedStopBps) || computedStopBps <= 0) {
      computedStopBps = 50; // fallback clamp midpoint
    }
  }

  let targetBps;
  if (!structStopMode) {
    // Fixed mode: Mandate R:R <= 1:1.50
    targetBps = Math.round(computedStopBps * 1.50);
  } else {
    // Structural mode: R:R multiple of structural invalidation risk
    targetBps = Math.round(structTargetRr * (+computedStopBps.toFixed(1)));
  }

  const longTargetBpsUsed = (longTargetBps && Number.isFinite(longTargetBps))
    ? Math.min(longTargetBps, targetBps)
    : targetBps;
  const shortTargetBpsUsed = structStopMode ? targetBps : Math.min(shortTargetBps, targetBps);

  // Tick rounding helper (NSE equities trade at 0.05 ticks)
  const roundTick = (val) => {
    if (!Number.isFinite(val)) return null;
    const t = (tickSize && tickSize > 0) ? tickSize : 0.01;
    return +(Math.round(val / t) * t).toFixed(2);
  };

  const longTarget = roundTick(entry * (1 + longTargetBpsUsed / 10000));
  const shortTarget = roundTick(entry * (1 - shortTargetBpsUsed / 10000));

  // Determine side-specific plan if requested
  const normSide = String(side || action || (direction > 0 ? 'LONG' : direction < 0 ? 'SHORT' : '')).toUpperCase();
  const isShort = normSide === 'SHORT' || normSide === 'SELL' || direction === -1;
  const isLong = normSide === 'LONG' || normSide === 'BUY' || direction === 1;

  let activeTarget = null;
  let activeStop = null;
  let activeTargetBps = null;

  if (isShort) {
    activeTarget = shortTarget;
    activeStop = roundTick(entry * (1 + computedStopBps / 10000));
    activeTargetBps = shortTargetBpsUsed;
  } else if (isLong) {
    activeTarget = longTarget;
    activeStop = roundTick(entry * (1 - computedStopBps / 10000));
    activeTargetBps = longTargetBpsUsed;
  }

  const riskPts = activeStop != null ? +Math.abs(entry - activeStop).toFixed(2) : null;
  const rewardPts = activeTarget != null ? +Math.abs(activeTarget - entry).toFixed(2) : null;
  const riskReward = (riskPts && riskPts > 0 && rewardPts != null)
    ? `1 : ${(rewardPts / riskPts).toFixed(2)}`
    : null;

  return {
    long: longTarget,
    short: shortTarget,
    target: activeTarget,
    stopLoss: activeStop,
    stopBps: computedStopBps,
    targetBps: activeTargetBps,
    riskPts,
    rewardPts,
    riskReward
  };
}

module.exports = { calculateTarget };
