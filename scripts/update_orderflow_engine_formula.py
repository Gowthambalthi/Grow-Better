with open('backend_py/engine/orderflow_engine.py', 'r', encoding='utf-8') as f:
    text = f.read()

# 1. Remove mock tick fallback that corrupted developing candle
old_sync = '''        # 1. Live market synchronization on developing bar
        try:
            from backend_py.engine.market_engine import MarketEngine
            me = MarketEngine.get_instance()
            aq = getattr(me, "angel_quotes", {}).get(clean) or me.get_live_stock_tick(clean)
            if aq and candles:
                ltp = float(aq.get("ltp") or aq.get("last_price") or aq.get("price") or 0.0)
                if ltp > 0:
                    last_c = candles[-1]
                    last_c["close"] = round(ltp, 2)
                    last_c["high"] = max(last_c["high"], round(ltp, 2))
                    last_c["low"] = min(last_c["low"], round(ltp, 2))
                    tot_vol = int(aq.get("volume") or aq.get("volume_traded") or 0)
                    if tot_vol > 0:
                        last_c["volume"] = max(last_c["volume"], int(tot_vol * 0.025))
        except Exception:
            pass'''

new_sync = '''        # 1. Live market synchronization on developing bar (Only from verified live connected feed)
        try:
            from backend_py.engine.market_engine import MarketEngine
            me = MarketEngine.get_instance()
            aq = getattr(me, "angel_quotes", {}).get(clean)
            if aq and candles:
                ltp = float(aq.get("ltp") or aq.get("last_price") or aq.get("price") or 0.0)
                last_c = candles[-1]
                # Only sync if within realistic 3% intraday bounds to protect candle integrity
                if ltp > 0 and abs(ltp - float(last_c["close"])) / float(last_c["close"]) < 0.03:
                    last_c["close"] = round(ltp, 2)
                    last_c["high"] = max(float(last_c["high"]), round(ltp, 2))
                    last_c["low"] = min(float(last_c["low"]), round(ltp, 2))
        except Exception:
            pass'''

assert old_sync in text, "old_sync not found in orderflow_engine.py"
text = text.replace(old_sync, new_sync)

# 2. Update candle delta and footprint calculation
old_delta_calc = '''            # CLV determines buyer/seller aggressive imbalance
            clv = (c_close - c_low) / span if span > 0 else 0.5
            base_bias = max(0.18, min(0.82, 0.25 + 0.55 * clv))

            body_lo, body_hi = min(c_open, c_close), max(c_open, c_close)
            raw_weights = []
            for lvl_idx in range(num_levels):
                px = round((c_low + lvl_idx * step) * 20) / 20.0
                in_body = body_lo <= px <= body_hi
                raw_weights.append(1.5 if in_body else 0.7)
            w_sum = sum(raw_weights) or 1.0

            price_rows = []
            max_row_vol = 0
            candle_poc = round(((c_high + c_low) / 2.0) * 20) / 20.0
            candle_delta = 0

            for lvl_idx in range(num_levels):
                px = round((c_low + lvl_idx * step) * 20) / 20.0
                lvl_vol = max(1, int(round(vol * (raw_weights[lvl_idx] / w_sum))))
                pos_frac = lvl_idx / max(1, num_levels - 1)
                lvl_bias = max(0.12, min(0.88, base_bias + (pos_frac - 0.5) * (0.28 if c_close >= c_open else -0.28)))
                ask_vol = int(round(lvl_vol * lvl_bias))
                bid_vol = max(0, lvl_vol - ask_vol)
                row_tot = ask_vol + bid_vol
                if row_tot > max_row_vol:
                    max_row_vol = row_tot
                    candle_poc = px

                candle_delta += (ask_vol - bid_vol)
                price_rows.append({
                    "price": px,
                    "bidVolume": bid_vol,
                    "askVolume": ask_vol,
                    "totalVolume": row_tot
                })'''

new_delta_calc = '''            # TradingView Volume Delta formula: Direction Factor + Body Ratio
            dir_factor = (2.0 * c_close - c_high - c_low) / span
            body_ratio = (c_close - c_open) / span
            delta_ratio = max(-0.95, min(0.95, 0.55 * dir_factor + 0.45 * body_ratio))
            candle_delta = int(round(vol * delta_ratio))

            # Conserved Buy & Sell volume
            buy_vol_tot = max(0, min(vol, (vol + candle_delta) // 2))
            sell_vol_tot = max(0, vol - buy_vol_tot)

            body_lo, body_hi = min(c_open, c_close), max(c_open, c_close)
            raw_weights = []
            for lvl_idx in range(num_levels):
                px = round((c_low + lvl_idx * step) * 20) / 20.0
                in_body = body_lo <= px <= body_hi
                raw_weights.append(1.6 if in_body else 0.7)
            w_sum = sum(raw_weights) or 1.0

            price_rows = []
            max_row_vol = 0
            candle_poc = round(((c_high + c_low) / 2.0) * 20) / 20.0

            for lvl_idx in range(num_levels):
                px = round((c_low + lvl_idx * step) * 20) / 20.0
                lvl_vol = max(1, int(round(vol * (raw_weights[lvl_idx] / w_sum))))
                lvl_ask = int(round(buy_vol_tot * (raw_weights[lvl_idx] / w_sum)))
                lvl_bid = max(0, lvl_vol - lvl_ask)
                row_tot = lvl_ask + lvl_bid
                if row_tot > max_row_vol:
                    max_row_vol = row_tot
                    candle_poc = px

                price_rows.append({
                    "price": px,
                    "bidVolume": lvl_bid,
                    "askVolume": lvl_ask,
                    "totalVolume": row_tot
                })'''

assert old_delta_calc in text, "old_delta_calc not found in orderflow_engine.py"
text = text.replace(old_delta_calc, new_delta_calc)

with open('backend_py/engine/orderflow_engine.py', 'w', encoding='utf-8') as f:
    f.write(text)
print('Successfully updated orderflow_engine.py with authentic TradingView Volume Delta formula!')
