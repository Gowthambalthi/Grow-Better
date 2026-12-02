import json, sys, os
sys.path.insert(0, os.path.abspath('.'))
import numpy as np

with open("data/ohlcv_3y/ASTRAZEN.json") as fp:
    candles = json.load(fp)['candles']

idx = [i for i, c in enumerate(candles) if c[0].startswith('2025-11-03')][0]
highs = np.array([c[2] for c in candles[:idx+1]])
lows = np.array([c[3] for c in candles[:idx+1]])
closes = np.array([c[4] for c in candles[:idx+1]])
vols = np.array([c[5] for c in candles[:idx+1]])
n = len(closes)

def test_cup_with_true_handle(highs, lows, closes, vols):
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

            # 3. Right rim in window before handle
            rr = np.max(highs[max(cs + 30, ce - 8) : ce + 1])
            r_idx = max(cs + 30, ce - 8) + int(np.argmax(highs[max(cs + 30, ce - 8) : ce + 1]))

            # Rule A: Rim distance >= 30 bars, <= 120 bars
            rim_dist = r_idx - l_idx
            if rim_dist < 30 or rim_dist > 120:
                continue

            # Rule C: Rim symmetry <= 3.0%
            rim_diff_pct = abs(rr - lr) / lr * 100.0
            if rim_diff_pct > 3.0:
                continue

            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            bot_idx = l_idx + int(np.argmin(lows[l_idx : r_idx + 1]))
            cup_depth = (rim - cup_bot) / rim
            cup_depth_pct = cup_depth * 100.0

            # Rule A: Cup depth between 12% and 35%
            if cup_depth_pct < 12.0 or cup_depth_pct > 35.0:
                continue

            # Rule B: Basin centering between 35% and 65% of rim distance
            bot_pos = (bot_idx - l_idx) / rim_dist
            if bot_pos < 0.35 or bot_pos > 0.65:
                continue

            # Rule B: Both left-side decline (>=10 bars) and right-side recovery (>=10 bars) must be visible
            if (bot_idx - l_idx < 10) or (r_idx - bot_idx < 10):
                continue

            # Rule B: At least 5 candles trading near the bottom region (bottom quartile)
            bottom_quartile = cup_bot + 0.25 * (rim - cup_bot)
            bars_in_bottom = sum(1 for i in range(l_idx, r_idx + 1) if lows[i] <= bottom_quartile)
            if bars_in_bottom < 5:
                continue

            # Rule E: Handle duration must be 5 to 20 bars
            actual_handle_len = (n - 1) - r_idx
            if actual_handle_len < 5 or actual_handle_len > 20:
                continue

            # NEW STRICT HANDLE CHECKS:
            # 1. Right Rim must be a local peak (swing high)
            if r_idx < 2 or highs[r_idx] < highs[r_idx-1] or highs[r_idx] < highs[r_idx-2]:
                continue

            # 2. Handle must have an actual pullback below Right Rim (>= 2.0% pullback)
            h_bot = np.min(lows[r_idx + 1 : n - 1])
            handle_pullback = (rr - h_bot) / rr
            if handle_pullback < 0.020:
                continue # Rejects straight lines / unformed handles

            # 3. Handle ratio <= 0.35 of cup depth
            handle_ratio = handle_pullback / cup_depth
            if handle_ratio > 0.35:
                continue

            # 4. Handle must remain in upper half of cup
            cup_midpoint = cup_bot + (rim - cup_bot) * 0.50
            if h_bot < cup_midpoint:
                continue

            # 5. Handle Ceiling Lock: Every candle in handle must close below Right Rim
            if np.max(closes[r_idx + 1 : n - 1]) > rr * 1.002:
                continue

            # 6. No premature breakout highs inside handle
            if np.max(highs[r_idx + 1 : n - 1]) > rim * 1.008:
                continue

            # 7. Pre-breakout resting gate: in last 3 bars, price must be within 5% of rim (no sprint from bottom)
            if np.min(lows[max(r_idx + 1, n - 4) : n - 1]) < rim * 0.95:
                continue

            # 8. VDU (Volume Dry-Up) during handle
            avg_cup_vol = np.mean(vols[cs : r_idx])
            avg_h_vol = np.mean(vols[r_idx : n - 1])
            if avg_h_vol > avg_cup_vol * 0.95:
                continue

            # STAGE 2: BREAKOUT DETECTION ON CANDLE n-1
            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > rim and prev_c <= rim * 1.008:
                return {
                    'pattern': 'CUP_AND_HANDLE',
                    'level': float(rim),
                    'stop_level': float(h_bot * 0.995),
                    'handle_len': actual_handle_len,
                    'pullback_pct': round(handle_pullback * 100, 1)
                }

    return None

res = test_cup_with_true_handle(highs, lows, closes, vols)
print("Result on ASTRAZEN with true handle implementation:", res)
