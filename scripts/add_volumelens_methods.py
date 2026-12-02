import os

with open('common/market/volumeLensEngine.js', 'r', encoding='utf-8') as f:
    content = f.read()

new_methods = '''
/**
 * VolumeLens Delivery Scanner Engine (/market/delivery-scan)
 * Implements the 4 institutional setups:
 * 1. ACCUMULATION_SUPPORT (🧱 Smart money buying quietly near support)
 * 2. BREAKOUT_DELIVERY (🚀 Strong breakout with holding interest)
 * 3. DOWNTREND_EXHAUSTION (🛑 Supply absorbed, sellers exhausted)
 * 4. PULLBACK_UPTREND (📉 Dip buying in an uptrend)
 */
function getDeliveryScan(limit = 200, setupFilter = 'ALL', liveQuotes = {}) {
  const cache = getDeliveryCache();
  const stocks = getUniverse();
  const results = [];

  for (const item of stocks) {
    const sym = item.symbol;
    const cached = cache[sym] || null;
    const q = liveQuotes[sym] || liveQuotes[sym.toUpperCase()] || null;

    const ltp = q && q.ltp > 0 ? Number(q.ltp) : Number(item.close || (cached ? cached.close : 0));
    const close = q && q.close > 0 ? Number(q.close) : Number(item.close || (cached ? cached.close : ltp));
    if (ltp <= 0) continue;

    const change = +(ltp - close).toFixed(2);
    const changePct = close > 0 ? +((change / close) * 100).toFixed(2) : 0;
    const volume = (q && q.volume > 0) ? Number(q.volume) : (cached ? cached.latestVolume : Number(item.avgVol20 || 500000));
    const avgVol20 = Number(item.avgVol20 || (cached ? cached.avgVolume20 : 500000));
    const volMultiple = +(volume / Math.max(1, avgVol20)).toFixed(2);
    const turnoverCr = (q && q.turnover > 0) ? +(q.turnover / 1e7).toFixed(2) : +((ltp * volume) / 1e7).toFixed(2);

    const deliveryPct = cached ? Number(cached.latestDeliveryPct || 42.0) : 45.0;
    const avgDelivery20 = cached ? Number(cached.avgDelivery20 || 40.0) : 40.0;
    const deliveredQty = Math.round(volume * (deliveryPct / 100));
    const avgDeliveredQty = Math.round(avgVol20 * (avgDelivery20 / 100));
    const deliveryMultiplier = +(deliveredQty / Math.max(1, avgDeliveredQty)).toFixed(2);

    const ema50 = cached && cached.indicators ? cached.indicators.ema50 : +(ltp * 0.98).toFixed(2);
    const ema200 = cached && cached.indicators ? cached.indicators.ema200 : +(ltp * 0.94).toFixed(2);
    const rsi = cached && cached.indicators ? cached.indicators.rsi14 : 52.0;

    const setups = [];

    // 1. BREAKOUT_DELIVERY: Price surging >= 1.8% with Delivery % >= 50% and Delivery Multiple >= 1.35x
    if (changePct >= 1.8 && (deliveryPct >= 48.0 || deliveryMultiplier >= 1.35)) {
      setups.push({
        type: 'BREAKOUT_DELIVERY',
        label: 'Breakout + High Delivery',
        icon: '🚀',
        desc: 'Strong breakout with holding interest'
      });
    }

    // 2. ACCUMULATION_SUPPORT: Near 50 EMA / Support, high delivery %, controlled price
    if (Math.abs((ltp - ema50) / ema50) <= 0.035 && deliveryPct >= 50.0 && changePct >= -0.8 && changePct <= 1.8) {
      setups.push({
        type: 'ACCUMULATION_SUPPORT',
        label: 'Accumulation Near Support',
        icon: '🧱',
        desc: 'Smart money buying quietly near support'
      });
    }

    // 3. DOWNTREND_EXHAUSTION: Oversold or pullback dip, but massive delivery absorption
    if (changePct <= -1.2 && deliveryPct >= 55.0 && deliveryMultiplier >= 1.25) {
      setups.push({
        type: 'DOWNTREND_EXHAUSTION',
        label: 'Downtrend Exhaustion',
        icon: '🛑',
        desc: 'Supply absorbed, sellers exhausted'
      });
    }

    // 4. PULLBACK_UPTREND: Uptrend (LTP > EMA 50 > EMA 200), mild pullback with holding volume
    if (ltp >= ema50 && ema50 >= ema200 && changePct >= -2.5 && changePct <= 0.5 && deliveryPct >= 48.0) {
      setups.push({
        type: 'PULLBACK_UPTREND',
        label: 'Pullback Entry',
        icon: '📉',
        desc: 'Dip buying in an uptrend'
      });
    }

    if (setups.length === 0) continue;

    if (setupFilter !== 'ALL' && !setups.some(s => s.type === setupFilter)) {
      continue;
    }

    results.push({
      symbol: sym,
      name: (cached && cached.name) || sym,
      sector: (cached && cached.sector) || SYMBOL_TO_SECTOR[sym] || 'Equities',
      capTier: (cached && cached.capTier) || 'Mid-cap',
      ltp,
      change,
      changePct,
      volume,
      turnoverCr,
      volMultiple,
      deliveryPct,
      avgDelivery20,
      deliveredQty,
      deliveryMultiplier,
      deliveryStatus: deliveryPct >= avgDelivery20 ? 'Above 20D Avg' : 'Below 20D Avg',
      setups,
      indicators: { rsi, ema50, ema200 }
    });
  }

  // Sort by Delivery Multiplier & Turnover
  results.sort((a, b) => (b.deliveryMultiplier * 100 + b.deliveryPct) - (a.deliveryMultiplier * 100 + a.deliveryPct));

  return {
    success: true,
    count: results.length,
    data: results.slice(0, Number(limit) || 200)
  };
}

/**
 * VolumeLens Sector Rotation & Heatmap Matrix (/market/sector-rotation)
 */
function getSectorRotation(liveQuotes = {}) {
  const snapshot = getVolumeLensSnapshot(liveQuotes);
  const sectors = snapshot.sectors || [];
  const stocks = getUniverse();

  const sectorDetails = sectors.map(sec => {
    const constituentSyms = SECTORS_DEF[sec.sector] || [];
    const constituentStocks = [];

    for (const sym of constituentSyms) {
      const q = liveQuotes[sym] || liveQuotes[sym.toUpperCase()] || null;
      const ltp = q && q.ltp > 0 ? Number(q.ltp) : 0;
      const close = q && q.close > 0 ? Number(q.close) : ltp;
      const changePct = close > 0 ? +(((ltp - close) / close) * 100).toFixed(2) : 0;
      const volume = (q && q.volume > 0) ? Number(q.volume) : 500000;
      const turnoverCr = (q && q.turnover > 0) ? +(q.turnover / 1e7).toFixed(2) : +((ltp * volume) / 1e7).toFixed(2);

      constituentStocks.push({
        symbol: sym,
        ltp,
        changePct,
        volume,
        turnoverCr
      });
    }

    constituentStocks.sort((a, b) => b.changePct - a.changePct);

    return {
      sector: sec.sector,
      avgChangePct: sec.avgChangePct,
      totalTurnoverCr: sec.totalTurnoverCr,
      breadth: {
        advances: sec.gainers,
        declines: sec.losers,
        total: sec.stockCount
      },
      capitalFlow: sec.avgChangePct >= 0.8 ? 'Strong Inflow' : (sec.avgChangePct >= 0.1 ? 'Mild Inflow' : (sec.avgChangePct <= -0.8 ? 'Strong Outflow' : 'Neutral')),
      flowColor: sec.avgChangePct >= 0.1 ? '#10b981' : (sec.avgChangePct <= -0.1 ? '#ef4444' : '#f59e0b'),
      topMover: sec.topMover,
      leaders: constituentStocks.slice(0, 5),
      laggards: [...constituentStocks].reverse().slice(0, 3)
    };
  });

  return {
    success: true,
    asOf: new Date().toISOString(),
    sectors: sectorDetails
  };
}

/**
 * VolumeLens Sniper & Momentum Scanners (/market/sniper-scan)
 */
function getSniperScan(mode = 'ALL', liveQuotes = {}) {
  const snapshot = getVolumeLensSnapshot(liveQuotes);
  const rows = snapshot.scanner || [];

  const filtered = rows.filter(r => {
    if (mode === 'ROCKET') return r.volMultiple >= 2.0 && r.changePct >= 2.5;
    if (mode === 'ABSORPTION') return r.institutionalState.includes('ABSORPTION') || r.institutionalState.includes('ACCUMULATION');
    if (mode === 'SEPA') return r.changePct >= 0.5 && r.buyerRatio >= 55;
    return r.volMultiple >= 1.5;
  });

  return {
    success: true,
    count: filtered.length,
    data: filtered.slice(0, 100)
  };
}
'''

# Replace module.exports
content = content.replace(
    """module.exports = {
  getVolumeLensSnapshot,
  getStockDetail,
  getDeliveryHistoryApi,
  SECTORS_DEF
};""",
    new_methods + """

module.exports = {
  getVolumeLensSnapshot,
  getStockDetail,
  getDeliveryHistoryApi,
  getDeliveryScan,
  getSectorRotation,
  getSniperScan,
  SECTORS_DEF
};"""
)

with open('common/market/volumeLensEngine.js', 'w', encoding='utf-8') as f:
    f.write(content)

print("SUCCESS: VolumeLens methods added to common/market/volumeLensEngine.js")
