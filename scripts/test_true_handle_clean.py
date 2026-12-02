import json
import numpy as np

def detect_cup_and_handle_true_handle(highs, lows, closes, vols):
    n = len(closes)
    for clen in [35, 45, 55, 65, 75, 90, 110]:
        for hlen in range(5, 21, 2):
            tot = clen + hlen
            if n < tot + 30: continue
            cs = n - 1 - tot
            ce = n - 1 - hlen

            # 1. Prior uptrend validation: gain >= +20% in prior 100 bars
            prior_start = max(0, cs - 100)
            prior_min = np.min(lows[prior_start : cs + 1])
            if prior_min <= 0 or (highs[cs] - prior_min) / prior_min < 0.20:
                continue

            # 2. Left rim in first 18 bars of cup
            lr = np.max(highs[cs : cs + 18])
            l_idx = cs + int(np.argmax(highs[cs : cs + 18]))

            # Find the true right rim peak: the highest high in the recovery phase
            # Recovery phase is from cs + 30 to n - 2
            # But the handle must last at least 5 bars, so r_idx must be at or before n - 6!
            # Search right rim peak between l_idx + 30 and n - 6:
            if n - 6 <= l_idx + 30: continue
            
            sub_highs_for_rr = highs[l_idx + 30 : n - 5]
            if len(sub_highs_for_rr) == 0: continue
            rr = np.max(sub_highs_for_rr)
            r_idx = l_idx + 30 + int(np.argmax(sub_highs_for_rr))

            # Rim distance >= 30 bars, <= 120 bars
            rim_dist = r_idx - l_idx
            if rim_dist < 30 or rim_dist > 120: continue

            # Rim symmetry <= 3.0%
            rim_diff_pct = abs(rr - lr) / lr * 100.0
            if rim_diff_pct > 3.0: continue

            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            bot_idx = l_idx + int(np.argmin(lows[l_idx : r_idx + 1]))
            cup_depth = (rim - cup_bot) / rim
            cup_depth_pct = cup_depth * 100.0

            if cup_depth_pct < 12.0 or cup_depth_pct > 35.0: continue
            bot_pos = (bot_idx - l_idx) / rim_dist
            if bot_pos < 0.35 or bot_pos > 0.65: continue
            if (bot_idx - l_idx < 10) or (r_idx - bot_idx < 10): continue

            # Rounded basin: >= 5 bars in bottom quartile
            bottom_quartile = cup_bot + 0.25 * (rim - cup_bot)
            bars_in_bottom = sum(1 for i in range(l_idx, r_idx + 1) if lows[i] <= bottom_quartile)
            if bars_in_bottom < 5: continue

            # TRUE HANDLE DURATION: from r_idx to breakout bar n - 1
            actual_handle_len = (n - 1) - r_idx
            if actual_handle_len < 5 or actual_handle_len > 20: continue

            # CRUCIAL RULE: In the handle (from r_idx + 1 to n - 2), NO CANDLE CAN EXCEED rr!
            # If any candle exceeds rr, then the right rim was NOT formed at r_idx!
            if np.max(highs[r_idx + 1 : n - 1]) >= rr:
                continue

            # In the handle, every candle must close below rr
            if np.max(closes[r_idx + 1 : n - 1]) > rr * 0.998:
                continue

            # Genuine handle pullback (at least 2.0% below rr)
            h_bot = np.min(lows[r_idx + 1 : n - 1])
            handle_pullback = (rr - h_bot) / rr
            if handle_pullback < 0.020 or handle_pullback > 0.12:
                continue

            handle_ratio = handle_pullback / cup_depth
            if handle_ratio > 0.35: continue

            # Handle must remain in upper half of cup
            cup_midpoint = cup_bot + (rim - cup_bot) * 0.50
            if h_bot < cup_midpoint: continue

            # VDU during handle
            avg_cup_vol = np.mean(vols[cs : r_idx])
            avg_h_vol = np.mean(vols[r_idx : n - 1])
            if avg_h_vol > avg_cup_vol * 0.95: continue

            # STAGE 2: BREAKOUT DETECTION ON CANDLE n-1
            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > rim and prev_c <= rim * 1.008:
                return {
                    'pattern': 'CUP_AND_HANDLE',
                    'level': float(rim),
                    'stop_level': float(h_bot * 0.995),
                    'handle_len': actual_handle_len,
                    'pullback_pct': round(handle_pullback * 100, 1),
                    'right_rim_date': candles[r_idx][0][:10],
                    'breakout_date': candles[-1][0][:10]
                }

    return None

with open("data/ohlcv_3y/ASTRAZEN.json") as fp:
    candles = json.load(fp)['candles']
idx = [i for i, c in enumerate(candles) if c[0].startswith('2025-11-03')][0]
highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])

print("ASTRAZEN with true handle check:", detect_cup_and_handle_true_handle(highs, lows, closes, vols))
