from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
stocks = list(me.stock_metrics.values())

rsis = []
for s in stocks:
    chg = float(s.get("perf1D") or s.get("todayChangePercent") or 0.0)
    perf1m = float(s.get("perf1M") or 0.0)
    perf1w = float(s.get("perf1W") or 0.0)
    rsi_val = 50.0 + (perf1m * 0.9) + (perf1w * 0.6) + (chg * 0.5)
    rsi = max(14.0, min(86.0, rsi_val))
    rsis.append((s['symbol'], rsi, chg, perf1m))

rsis.sort(key=lambda x: x[1])
print("Lowest 5 RSI:", rsis[:5])
print("Highest 5 RSI:", rsis[-5:])
print("RSI < 35 count:", sum(1 for x in rsis if x[1] < 35))
print("RSI < 35 and chg > 0.5 count:", sum(1 for x in rsis if x[1] < 35 and x[2] > 0.5))
print("RSI > 70 and chg < 0 count:", sum(1 for x in rsis if x[1] > 70 and x[2] < 0))
