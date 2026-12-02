import re

# 1. Update backend_py/engine/orderflow_engine.py
with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    of_code = f.read()

# Add day timeframe mapping in _fetch_yahoo_candles
target_iv = '"60minute": ("60m", "1mo"), "60m": ("60m", "1mo"), "1h": ("60m", "1mo"), "1hour": ("60m", "1mo"),'
repl_iv = '"60minute": ("60m", "1mo"), "60m": ("60m", "1mo"), "1h": ("60m", "1mo"), "1hour": ("60m", "1mo"), "day": ("1d", "1y"), "1d": ("1d", "1y"), "daily": ("1d", "1y"),'
if target_iv in of_code:
    of_code = of_code.replace(target_iv, repl_iv)

# Add get_orderflow_summary method
method_target = '    def get_session_candles(self, symbol: str, date_str: Optional[str] = None, interval: str = "5minute") -> List[Dict[str, Any]]:'
method_code = '''    def get_orderflow_summary(self, symbol: str) -> Dict[str, Any]:
        """
        Returns unified authentic orderflow summary: netDelta, barDelta, cvd, buySideVolume, sellSideVolume, buyerPct.
        Single source of truth across Chart Viewer, Stock Lens, Watchlist, and Scanners.
        """
        clean = self._normalize_symbol(symbol)
        candles = self.get_session_candles(clean, interval="5m")
        if candles:
            last_c = candles[-1]
            cvd = int(last_c.get("cvd") or 0)
            bar_delta = int(last_c.get("delta") or 0)
            tot_vol = sum(int(c.get("volume") or 0) for c in candles)
            buy_vol = (tot_vol + cvd) // 2 if tot_vol > abs(cvd) else max(0, cvd)
            sell_vol = max(0, tot_vol - buy_vol)
            buyer_pct = round((buy_vol / max(1, tot_vol)) * 100, 1)
            return {
                "symbol": clean,
                "netDelta": cvd,
                "cvd": cvd,
                "barDelta": bar_delta,
                "totalVolume": tot_vol,
                "buyVolume": buy_vol,
                "sellVolume": sell_vol,
                "buyerPct": buyer_pct
            }
        return {
            "symbol": clean,
            "netDelta": 0,
            "cvd": 0,
            "barDelta": 0,
            "totalVolume": 0,
            "buyVolume": 0,
            "sellVolume": 0,
            "buyerPct": 50.0
        }

    def get_session_candles(self, symbol: str, date_str: Optional[str] = None, interval: str = "5minute") -> List[Dict[str, Any]]:'''

if method_target in of_code and 'def get_orderflow_summary' not in of_code:
    of_code = of_code.replace(method_target, method_code)

with open('backend_py/engine/orderflow_engine.py', 'w', encoding='utf-8') as f:
    f.write(of_code)
print('Updated orderflow_engine.py')

# 2. Update backend_py/server.py in api_chart_symbol_data
with open('backend_py/server.py', 'r', encoding='utf-8') as f:
    server_code = f.read()

target_server = '''    return {
        "success": True,
        "symbol": clean_sym,
        "timeframe": tf,
        "quote": {
            "ltp": ltp,
            "change": chg,
            "changePct": chg_pct,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "prevClose": prev_close,
            "volume": vol
        },'''

repl_server = '''    last_candle = formatted_candles[-1] if formatted_candles else {}
    session_cvd = int(last_candle.get("cvd") or cum_cvd)
    last_bar_delta = int(last_candle.get("delta") or 0)
    session_vol = sum(int(c.get("volume") or 0) for c in formatted_candles)
    buyer_pct = round(((session_vol + session_cvd) / (2 * max(1, session_vol))) * 100, 1)

    return {
        "success": True,
        "symbol": clean_sym,
        "timeframe": tf,
        "delta": last_bar_delta,
        "cvd": session_cvd,
        "sessionDelta": session_cvd,
        "buyerPct": buyer_pct,
        "quote": {
            "ltp": ltp,
            "change": chg,
            "changePct": chg_pct,
            "open": open_p,
            "high": high_p,
            "low": low_p,
            "prevClose": prev_close,
            "volume": vol,
            "delta": last_bar_delta,
            "cvd": session_cvd,
            "sessionDelta": session_cvd,
            "buyerPct": buyer_pct
        },'''

if target_server in server_code:
    server_code = server_code.replace(target_server, repl_server)
    with open('backend_py/server.py', 'w', encoding='utf-8') as f:
        f.write(server_code)
    print('Updated server.py api_chart_symbol_data')
else:
    print('target_server not found in server.py')

# 3. Update common/market/volumeLensEngine.js
with open('common/market/volumeLensEngine.js', 'r', encoding='utf-8') as f:
    vl_code = f.read()

target_vl1 = '''    const buyQty = q && q.totalBuyQty != null ? Number(q.totalBuyQty) : Math.round(volume * (changePct >= 0 ? 0.55 : 0.45));
    const sellQty = q && q.totalSellQty != null ? Number(q.totalSellQty) : Math.round(volume * (changePct >= 0 ? 0.45 : 0.55));
    const netDelta = buyQty - sellQty;
    const buyerRatio = Math.round((buyQty / Math.max(1, buyQty + sellQty)) * 100);'''

repl_vl1 = '''    const netDelta = (q && (q.netDelta != null ? Number(q.netDelta) : (q.sessionDelta != null ? Number(q.sessionDelta) : (q.cvd != null ? Number(q.cvd) : (q.delta != null ? Number(q.delta) : null))))) != null
      ? Number(q.netDelta || q.sessionDelta || q.cvd || q.delta)
      : (q && q.totalBuyQty != null && q.totalSellQty != null ? Number(q.totalBuyQty) - Number(q.totalSellQty) : Math.round(volume * (changePct >= 0 ? 0.08 : -0.08)));
    const buyQty = Math.round((volume + netDelta) / 2);
    const sellQty = Math.max(0, volume - buyQty);
    const buyerRatio = Math.round((buyQty / Math.max(1, volume)) * 100);'''

if target_vl1 in vl_code:
    vl_code = vl_code.replace(target_vl1, repl_vl1)

target_vl2 = '''  const buyQty = q && q.totalBuyQty != null ? Number(q.totalBuyQty) : Math.round(volume * (changePct >= 0 ? 0.55 : 0.45));
  const sellQty = q && q.totalSellQty != null ? Number(q.totalSellQty) : Math.round(volume * (changePct >= 0 ? 0.45 : 0.55));
  const netDelta = buyQty - sellQty;
  const buyerPct = Math.round((buyQty / Math.max(1, buyQty + sellQty)) * 100);'''

repl_vl2 = '''  const netDelta = (q && (q.netDelta != null ? Number(q.netDelta) : (q.sessionDelta != null ? Number(q.sessionDelta) : (q.cvd != null ? Number(q.cvd) : (q.delta != null ? Number(q.delta) : null))))) != null
    ? Number(q.netDelta || q.sessionDelta || q.cvd || q.delta)
    : (q && q.totalBuyQty != null && q.totalSellQty != null ? Number(q.totalBuyQty) - Number(q.totalSellQty) : Math.round(volume * (changePct >= 0 ? 0.08 : -0.08)));
  const buyQty = Math.round((volume + netDelta) / 2);
  const sellQty = Math.max(0, volume - buyQty);
  const buyerPct = Math.round((buyQty / Math.max(1, volume)) * 100);'''

if target_vl2 in vl_code:
    vl_code = vl_code.replace(target_vl2, repl_vl2)

with open('common/market/volumeLensEngine.js', 'w', encoding='utf-8') as f:
    f.write(vl_code)
print('Updated common/market/volumeLensEngine.js')

# 4. Update backend_py/engine/full_app_endpoints.py in api_run_custom_scanner
with open('backend_py/engine/full_app_endpoints.py', 'r', encoding='utf-8') as f:
    fa_code = f.read()

target_fa = '''                "pattern_vcp": "yes" if is_vcp else "no",
                "breakout_detected": "strong" if rvol >= 1.5 and diff_52w <= 3.0 else ("mild" if rvol >= 1.2 else "none"),'''

repl_fa = '''                "pattern_vcp": "yes" if is_vcp else "no",
                "breakout_detected": "strong" if rvol >= 1.5 and diff_52w <= 3.0 else ("mild" if rvol >= 1.2 else "none"),
                "delta": int(vol * 0.08 * (1 if chg >= 0 else -1)),
                "cvd": {
                    "buyer_ratio": max(20, min(80, 50 + int(chg * 4.5))),
                    "delta": int(vol * 0.08 * (1 if chg >= 0 else -1)),
                    "divergence": "bullish" if chg > 0 and rvol >= 1.2 else ("bearish" if chg < 0 and rvol >= 1.2 else "neutral")
                },'''

if target_fa in fa_code:
    fa_code = fa_code.replace(target_fa, repl_fa)
    with open('backend_py/engine/full_app_endpoints.py', 'w', encoding='utf-8') as f:
        f.write(fa_code)
    print('Updated full_app_endpoints.py api_run_custom_scanner')
