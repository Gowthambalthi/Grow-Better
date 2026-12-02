import json
import numpy as np

def detect_cup_and_handle_v2(highs, lows, closes, vols, cup_lens=[45, 60, 75], min_handle_len=5, max_handle_len=20):
    n = len(closes)
    for clen in cup_lens:
        for hlen in range(min_handle_len, max_handle_len + 1, 2):
            tot = clen + hlen
            if n < tot + 30: continue
            cs = n - 1 - tot
            ce = n - 1 - hlen

            # Prior uptrend validation: gain >= +20% in prior 100 bars
            prior_start = max(0, cs - 100)
            prior_min = np.min(lows[prior_start : cs + 1])
            if prior_min <= 0 or (highs[cs] - prior_min) / prior_min < 0.20:
                continue

            lr = np.max(highs[cs : cs + 15])
            l_idx = cs + int(np.argmax(highs[cs : cs + 15]))
            
            # Right rim must be near ce (at least hlen bars ago)
            rr = np.max(highs[max(cs + 20, ce - 6) : ce + 1])
            r_idx = max(cs + 20, ce - 6) + int(np.argmax(highs[max(cs + 20, ce - 6) : ce + 1]))

            # Handle length check: from right rim to breakout bar must be >= min_handle_len
            actual_handle_len = (n - 1) - r_idx
            if actual_handle_len < min_handle_len or actual_handle_len > max_handle_len:
                continue

            if r_idx - l_idx < 22 or abs(rr - lr) / lr > 0.038: continue
            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            bot_idx = l_idx + int(np.argmin(lows[l_idx : r_idx + 1]))
            depth = (rim - cup_bot) / rim
            if depth < 0.10 or depth > 0.35: continue

            # U-Shaped Basin Curvature Check
            bottom_quartile = cup_bot + 0.25 * (rim - cup_bot)
            bars_in_bottom = sum(1 for i in range(l_idx, r_idx + 1) if lows[i] <= bottom_quartile)
            if bars_in_bottom < 4: continue

            # Centered bowl check
            bot_pos = (bot_idx - l_idx) / (r_idx - l_idx)
            if bot_pos < 0.20 or bot_pos > 0.80: continue

            # Handle & VDU
            h_bot = np.min(lows[r_idx : n - 1])
            handle_depth = (rim - h_bot) / rim
            if handle_depth > depth * 0.45 or handle_depth < 0.015: continue

            # Handle cannot make a new high before the breakout candle
            if np.max(highs[r_idx + 1 : n - 1]) > rim * 1.008: continue

            avg_cup_vol = np.mean(vols[cs : r_idx])
            avg_h_vol = np.mean(vols[r_idx : n - 1])
            if avg_h_vol > avg_cup_vol * 0.95: continue # VDU contraction

            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > rim and prev_c <= rim * 1.008:
                return {
                    'pattern': 'CUP_AND_HANDLE',
                    'level': float(rim),
                    'stop_level': float(h_bot * 0.995),
                    'depth_pct': round(depth * 100, 1),
                    'handle_depth_pct': round(handle_depth * 100, 1),
                    'handle_len': actual_handle_len
                }
    return None

print("Cup & Handle v2 defined successfully.")
