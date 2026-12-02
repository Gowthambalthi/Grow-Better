/**
 * scripts/breakout_classifier.js
 * Institutional 3-State Breakout Classifier for Indian Equities (NSE).
 * 
 * Classifies price action into:
 * 1. REAL_BREAKOUT: Acceptance above resistance zone on volume, closed near high.
 * 2. FAKE_BREAKOUT: Poked above resistance, but closed back inside with heavy upper wick.
 * 3. BREAKOUT_ATTEMPT: Testing or coiling inside the zone, no acceptance yet (Watchlist only).
 */

function classifyBreakoutCandle(candle, ceilingLow, ceilingHigh, volSma20) {
  const o = parseFloat(candle.o || candle.open);
  const h = parseFloat(candle.h || candle.high);
  const l = parseFloat(candle.l || candle.low);
  const c = parseFloat(candle.c || candle.close);
  const v = parseFloat(candle.v || candle.volume);

  const range = Math.max(h - l, 0.0001);
  const closeLoc = (c - l) / range;
  const upperWick = (h - Math.max(o, c)) / range;
  const isGreen = c > o;
  const volSurge = volSma20 > 0 ? (v / volSma20) : 1.0;

  // STATE 1: REAL BREAKOUT (Confirmed Acceptance)
  const acceptanceAbove = c >= ceilingHigh * 1.002;
  if (acceptanceAbove) {
    const closedNearHigh = closeLoc >= 0.70;
    const noHugeWick = upperWick <= 0.25;
    const volumeConfirmed = volSurge >= 1.5;

    if (isGreen && closedNearHigh && noHugeWick && volumeConfirmed) {
      return {
        status: 'REAL_BREAKOUT',
        confidence: 'HIGH',
        description: `Confirmed close above Rs ${ceilingHigh.toFixed(2)} on strong volume (${volSurge.toFixed(1)}x) and upper close location (${closeLoc.toFixed(2)}).`,
        metrics: { closeLoc, upperWick, volSurge, close: c }
      };
    } else {
      return {
        status: 'BREAKOUT_ATTEMPT',
        confidence: 'LOW',
        description: `Closed above Rs ${ceilingHigh.toFixed(2)}, but lacks strong closing conviction (CloseLoc: ${closeLoc.toFixed(2)}, Wick: ${(upperWick * 100).toFixed(1)}%). Needs retest confirmation.`,
        metrics: { closeLoc, upperWick, volSurge, close: c }
      };
    }
  }

  // STATE 2: FAKE BREAKOUT (Bull Trap / Upthrust / Rejection)
  const pokedAbove = h >= ceilingHigh;
  const failedToHold = c < ceilingHigh;
  if (pokedAbove && failedToHold) {
    return {
      status: 'FAKE_BREAKOUT',
      confidence: 'HIGH',
      description: `Bull trap: High touched Rs ${h.toFixed(2)} above resistance, but rejected back to Rs ${c.toFixed(2)} (Upper wick: ${(upperWick * 100).toFixed(1)}%). Sellers defended the level.`,
      metrics: { closeLoc, upperWick, volSurge, close: c }
    };
  }

  // STATE 3: BREAKOUT ATTEMPT / RESISTANCE TEST (In-Progress Coiling)
  const insideZone = (c >= ceilingLow * 0.985 && c <= ceilingHigh);
  if (insideZone) {
    return {
      status: 'BREAKOUT_ATTEMPT',
      confidence: 'PENDING',
      description: `Coiling inside resistance zone Rs ${ceilingLow.toFixed(2)}–Rs ${ceilingHigh.toFixed(2)}. No acceptance above Rs ${ceilingHigh.toFixed(2)} yet. Watchlist only.`,
      metrics: { closeLoc, upperWick, volSurge, close: c }
    };
  }

  return {
    status: 'NO_BREAKOUT',
    confidence: 'NONE',
    description: `Price (Rs ${c.toFixed(2)}) is below resistance zone Rs ${ceilingLow.toFixed(2)}.`,
    metrics: { close: c }
  };
}

module.exports = { classifyBreakoutCandle };
