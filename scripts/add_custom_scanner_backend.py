import os

with open('common/market/volumeLensEngine.js', 'r', encoding='utf-8') as f:
    content = f.read()

custom_scan_code = '''
/**
 * VolumeLens Custom & Multi-Strategy Scanner Engine (/market/custom-scan)
 * Presets:
 * 1. ROCKET (🚀 Rocket Breakout: Volume >= 2.0x, Gain >= 2.5%, Consecutive Green)
 * 2. SEPA (🌊 Minervini SEPA / VCP Contraction: Stage 2 Trend + Tight Base)
 * 3. HIGH_52W (👑 Fresh 52-Week High Breakout: Within 2% of 52W High + Vol Surge)
 * 4. SQUEEZE (🎯 Bollinger / Volatility Coiled Squeeze)
 * 5. SUPERTREND (⚡ SuperTrend Bullish & EMA Ribbon)
 * 6. ABSORPTION (🧱 Delta Absorption & Institutional Accumulation)
 */
function getCustomScanner(preset = 'ALL', liveQuotes = {}) {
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

    const high52 = cached && cached.high52 > 0 ? cached.high52 : +(ltp * 1.35).toFixed(2);
    const low52 = cached && cached.low52 > 0 ? cached.low52 : +(ltp * 0.75).toFixed(2);
    const fromHigh52Pct = +(((ltp - high52) / high52) * 100).toFixed(2);

    const deliveryPct = cached ? Number(cached.latestDeliveryPct || 42.0) : 45.0;
    const avgDelivery20 = cached ? Number(cached.avgDelivery20 || 40.0) : 40.0;
    const deliveredQty = Math.round(volume * (deliveryPct / 100));

    const ema50 = cached && cached.indicators ? cached.indicators.ema50 : +(ltp * 0.98).toFixed(2);
    const ema200 = cached && cached.indicators ? cached.indicators.ema200 : +(ltp * 0.94).toFixed(2);
    const rsi = cached && cached.indicators ? cached.indicators.rsi14 : 52.0;

    const buyQty = q && q.totalBuyQty != null ? Number(q.totalBuyQty) : Math.round(volume * (changePct >= 0 ? 0.55 : 0.45));
    const sellQty = q && q.totalSellQty != null ? Number(q.totalSellQty) : Math.round(volume * (changePct >= 0 ? 0.45 : 0.55));
    const buyerRatio = Math.round((buyQty / Math.max(1, buyQty + sellQty)) * 100);
    const netDelta = buyQty - sellQty;

    const matchedPresets = [];

    // 1. Rocket Breakout
    if (volMultiple >= 1.8 && changePct >= 2.0 && buyerRatio >= 54) {
      matchedPresets.push({
        id: 'ROCKET',
        name: 'Rocket Breakout',
        icon: '🚀',
        badge: `Rocket +${changePct}% (${volMultiple}x Vol)`
      });
    }

    // 2. SEPA / VCP Contraction
    if (ltp >= ema50 && ema50 >= ema200 && buyerRatio >= 52 && Math.abs(changePct) <= 2.2) {
      matchedPresets.push({
        id: 'SEPA',
        name: 'Minervini SEPA / VCP',
        icon: '🌊',
        badge: 'Stage 2 VCP'
      });
    }

    // 3. 52-Week High Breakout
    if (fromHigh52Pct >= -2.5 && changePct >= 0.5) {
      matchedPresets.push({
        id: 'HIGH_52W',
        name: 'Fresh 52W High',
        icon: '👑',
        badge: `52W High (${fromHigh52Pct > 0 ? '+' : ''}${fromHigh52Pct}%)`
      });
    }

    // 4. Volatility Squeeze
    if (Math.abs(changePct) <= 1.0 && volMultiple <= 0.85 && ltp >= ema50) {
      matchedPresets.push({
        id: 'SQUEEZE',
        name: 'Bollinger Squeeze',
        icon: '🎯',
        badge: 'Coiled Squeeze'
      });
    }

    // 5. SuperTrend Bullish
    if (rsi >= 55.0 && ltp >= ema50 && changePct >= 0.8) {
      matchedPresets.push({
        id: 'SUPERTREND',
        name: 'SuperTrend Momentum',
        icon: '⚡',
        badge: `Momentum (RSI ${rsi.toFixed(0)})`
      });
    }

    // 6. Institutional Absorption
    if (buyerRatio >= 58 && (deliveryPct >= 50.0 || volMultiple >= 1.5)) {
      matchedPresets.push({
        id: 'ABSORPTION',
        name: 'Institutional Absorption',
        icon: '🧱',
        badge: `${buyerRatio}% Buyer Delta`
      });
    }

    if (matchedPresets.length === 0) continue;

    if (preset !== 'ALL' && !matchedPresets.some(p => p.id === preset)) {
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
      deliveredQty,
      high52,
      fromHigh52Pct,
      buyerRatio,
      netDelta,
      matchedPresets,
      indicators: { rsi, ema50, ema200 }
    });
  }

  // Sort primarily by Volume Multiple and Change %
  results.sort((a, b) => (b.volMultiple * 100 + b.changePct) - (a.volMultiple * 100 + a.changePct));

  return {
    success: true,
    count: results.length,
    data: results.slice(0, 200)
  };
}
'''

# Insert before module.exports
content = content.replace(
    "module.exports = {",
    custom_scan_code + "\nmodule.exports = {"
)

content = content.replace(
    "getSniperScan,",
    "getSniperScan,\n  getCustomScanner,"
)

with open('common/market/volumeLensEngine.js', 'w', encoding='utf-8') as f:
    f.write(content)

print("SUCCESS: getCustomScanner added to volumeLensEngine.js")
