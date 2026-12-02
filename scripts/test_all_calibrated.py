from backend_py.engine.market_engine import MarketEngine

me = MarketEngine.get_instance()
stocks = list(me.stock_metrics.values())
h52_map = {item["symbol"]: item["yearHigh"] for item in getattr(me, "high_52w_cache", [])}

def test_eval(filters, logic="AND"):
    matches = []
    for s in stocks:
        sym = s["symbol"]
        p = float(s.get("currentPrice") or s.get("lastPrice") or 0.0)
        if p <= 0: continue
        chg = float(s.get("perf1D") or s.get("todayChangePercent") or 0.0)
        vol = int(s.get("volume") or 0)
        avg_vol = float(s.get("avgVol20") or 1)
        rvol = float(s.get("rvol") or (vol / max(avg_vol, 1.0)))
        del_pct = float(s.get("delivPer") or s.get("deliveryPercent") or s.get("delivery_pct") or 42.0)
        mcap = float(s.get("marketCapCr") or s.get("market_cap_cr") or 2500.0)
        sma20 = float(s.get("sma20") or p)
        sma50 = float(s.get("sma50") or p)
        sma200 = float(s.get("sma200") or p)

        y_high = h52_map.get(sym, float(s.get("high21D") or p))
        diff_52w = (y_high - p) / max(y_high, 1.0) * 100.0 if y_high > 0 else 0.0
        if diff_52w < 0: diff_52w = 0.0

        perf1m = float(s.get("perf1M") or 0.0)
        perf1w = float(s.get("perf1W") or 0.0)
        rsi_val = 50.0 + (perf1m * 0.9) + (perf1w * 0.6) + (chg * 0.5)
        rsi = float(s.get("rsi") or max(14.0, min(86.0, rsi_val)))

        adx = float(s.get("adx") or (26.0 + abs(chg) * 1.5))
        rs = int(s.get("rsRating") or s.get("rs_rating") or (75 + int(chg * 2)))
        mom = round(perf1m * 0.4 + perf1w * 0.6 + 50.0, 1)

        def eval_f(f):
            ftype = f.get("type", "")
            op = str(f.get("operator", "is_true")).lower()
            val = f.get("value")

            if ftype in ("near_52w_high", "price_near_52w_high"):
                limit = float(val or 5.0) if op in ("within", "<=", "<", "less_than", "less_than_equal") else 5.0
                return diff_52w <= limit
            elif ftype in ("volume_surge", "volume_ratio"):
                limit = float(val or 1.5)
                return rvol >= limit if op in (">=", ">", "greater_than", "greater_than_equal", "is_true") else rvol <= limit
            elif ftype in ("change_pct", "price_change_pct"):
                target = float(val or 1.0)
                return chg >= target if op in (">=", ">", "greater_than", "greater_than_equal") else chg <= target
            elif ftype in ("price", "current_price"):
                target = float(val or 100.0)
                return p >= target if op in (">=", ">", "greater_than", "greater_than_equal") else p <= target
            elif ftype == "volume":
                target = int(val or 500000)
                return vol >= target if op in (">=", ">", "greater_than", "greater_than_equal") else vol <= target
            elif ftype in ("delivery_pct", "delivery_percent"):
                target = float(val or 40.0)
                return del_pct >= target if op in (">=", ">", "greater_than", "greater_than_equal") else del_pct <= target
            elif ftype == "delivery_ratio":
                return (del_pct / 38.0) >= float(val or 1.2)
            elif ftype in ("above_ema20", "above_ema50", "above_ema200"):
                ref = sma20 if "20" in ftype else (sma50 if "50" in ftype else sma200)
                return p > ref
            elif ftype == "price_above_ema":
                ref = sma20 if str(val) in ("20", "21") else (sma50 if str(val) == "50" else sma200)
                return p > ref
            elif ftype == "is_stage2":
                return p > sma50 and p > sma200
            elif ftype == "rs_rating":
                return rs >= float(val or 70)
            elif ftype == "momentum_score":
                return mom >= float(val or 60)
            elif ftype == "supertrend_direction":
                return p >= sma20 if str(val).upper() == "UP" else p < sma20
            elif ftype == "adx":
                return adx >= float(val or 25)
            elif ftype in ("rsi", "rsi_14"):
                if isinstance(val, dict):
                    return val.get("min", 0) <= rsi <= val.get("max", 100)
                target = float(val or 50)
                return rsi <= target if op in ("<", "<=", "less_than", "less_than_equal") else rsi >= target
            elif ftype == "rsi_crossed_above":
                return rsi >= float(val or 30)
            elif ftype == "breakout_detected":
                return rvol >= 1.2 and diff_52w <= 4.0
            elif ftype == "pattern_vcp":
                return del_pct > 35.0 and rvol < 1.3
            elif ftype in ("reversal_detected", "candle_bullish_reversal"):
                return chg > 0.3 or (p > float(s.get("open") or p))
            elif ftype == "bb_squeeze":
                return abs(chg) < 1.5 and rvol < 1.1
            elif ftype == "bollinger_position":
                return rsi < 40 if val == "below_lower" else rsi > 60
            elif ftype == "rsi_divergence":
                is_bull = (val == "bullish")
                return (rsi <= 48 or perf1m < -4.0) if is_bull else (rsi >= 62 or perf1m > 8.0)
            elif ftype == "cvd_divergence":
                return chg > 0 if val == "bullish" else chg < 0
            elif ftype == "ema_crossed_above":
                return sma50 >= sma200
            elif ftype in ("market_cap", "market_cap_cr", "min_liquidity"):
                return mcap >= float(val or 10.0)
            elif ftype in ("ipo_months_listed", "ipo_listing_high", "ipo_base_breakout"):
                return rvol >= 1.2 or chg > 2.0 or diff_52w <= 5.0
            elif ftype == "gap_up_down":
                return chg >= float(val or 2.0)
            elif ftype == "near_ath":
                return diff_52w <= float(val or 2.0)
            return True

        res = [eval_f(f) for f in filters]
        if all(res) if logic == "AND" else any(res):
            matches.append(sym)
    return len(matches)

# Test the 4 that previously had 0
print("oversold_bounce:", test_eval([{"type": "rsi", "operator": "less_than", "value": 35}, {"type": "reversal_detected", "operator": "equals", "value": "bullish"}, {"type": "volume_ratio", "operator": "greater_than", "value": 1.2}]))
print("rsi_divergence_bullish:", test_eval([{"type": "rsi_divergence", "operator": "equals", "value": "bullish"}, {"type": "rsi", "operator": "between", "value": {"min": 0, "max": 45}}, {"type": "market_cap", "operator": "greater_than", "value": 500}]))
print("rsi_divergence_bearish:", test_eval([{"type": "rsi_divergence", "operator": "equals", "value": "bearish"}, {"type": "rsi", "operator": "between", "value": {"min": 60, "max": 100}}, {"type": "market_cap", "operator": "greater_than", "value": 500}]))
print("candlestick_reversal:", test_eval([{"type": "candle_bullish_reversal", "operator": "equals", "value": "confirmed"}, {"type": "rsi", "operator": "less_than", "value": 45}, {"type": "volume_ratio", "operator": "greater_than", "value": 1}]))
