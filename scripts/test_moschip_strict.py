import json
import numpy as np

with open('data/ohlcv_3y/MOSCHIP.json') as f:
    raw = json.load(f)

candles = raw['candles']
# Entry was 2026-05-08, so breakout signal was on 2026-05-07
idx = [i for i, d in enumerate(candles) if d[0].startswith('2026-05-07')][0]
print(f"MOSCHIP signal bar: {candles[idx][0]} at index {idx}")

highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])
n = len(closes)

def test_cup_validation(highs, lows, closes, vols):
    n = len(closes)
    # Search cup length between 35 and 120 bars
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

            # 3. Right rim in window before handle
            rr = np.max(highs[max(cs + 30, ce - 8) : ce + 1])
            r_idx = max(cs + 30, ce - 8) + int(np.argmax(highs[max(cs + 30, ce - 8) : ce + 1]))

            # Rim distance >= 30 bars
            if r_idx - l_idx < 30:
                continue

            # Rim difference <= 3.0%
            rim_diff = abs(rr - lr) / lr
            if rim_diff > 0.030:
                continue

            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            bot_idx = l_idx + int(np.argmin(lows[l_idx : r_idx + 1]))
            cup_depth = (rim - cup_bot) / rim
            
            # Cup depth between 12% and 35%
            if cup_depth < 0.12 or cup_depth > 0.35:
                continue

            # Centered bowl: 35% to 65% of rim distance
            bot_pos = (bot_idx - l_idx) / (r_idx - l_idx)
            if bot_pos < 0.35 or bot_pos > 0.65:
                continue

            # Bottom region rounding: >= 5 bars in bottom quartile
            bottom_quartile = cup_bot + 0.25 * (rim - cup_bot)
            bars_in_bottom = sum(1 for i in range(l_idx, r_idx + 1) if lows[i] <= bottom_quartile)
            if bars_in_bottom < 5:
                continue

            # Handle duration: 5 to 20 bars
            actual_handle_len = (n - 1) - r_idx
            if actual_handle_len < 5 or actual_handle_len > 20:
                continue

            # Handle depth from right rim rr
            h_bot = np.min(lows[r_idx : n - 1])
            handle_depth = (rr - h_bot) / rr
            handle_ratio = handle_depth / cup_depth
            if handle_ratio > 0.35:
                continue

            # Handle must remain above upper half of cup
            cup_midpoint = cup_bot + (rim - cup_bot) * 0.50
            if h_bot < cup_midpoint:
                continue

            # Handle cannot trade above rim before breakout
            if np.max(highs[r_idx + 1 : n - 1]) > rim * 1.008:
                continue

            # Volume Dry-Up (VDU)
            avg_cup_vol = np.mean(vols[cs : r_idx])
            avg_h_vol = np.mean(vols[r_idx : n - 1])
            if avg_h_vol > avg_cup_vol * 0.95:
                continue

            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > rim and prev_c <= rim * 1.008:
                return {
                    'pattern': 'CUP_AND_HANDLE',
                    'level': float(rim),
                    'stop_level': float(h_bot * 0.995),
                    'cup_depth_pct': round(cup_depth * 100, 1),
                    'handle_ratio': round(handle_ratio, 2),
                    'handle_len': actual_handle_len,
                    'bars_in_bottom': bars_in_bottom,
                    'bot_pos': round(bot_pos, 2)
                }

    return None

res = test_cup_validation(highs, lows, closes, vols)
print("Result on MOSCHIP with strict validation:", res)
