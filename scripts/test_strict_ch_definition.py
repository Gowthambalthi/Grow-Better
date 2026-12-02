import os, glob, json, time
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

CONFIG = {
    "CUP_MIN_LEN": 35,
    "CUP_MAX_LEN": 120,
    "HANDLE_MIN_LEN": 5,
    "HANDLE_MAX_LEN": 20,
    "CUP_MIN_DEPTH_PCT": 12.0,
    "CUP_MAX_DEPTH_PCT": 35.0,
    "RIM_TOLERANCE_PCT": 3.0,
    "MAX_HANDLE_CUP_RATIO": 0.35,
    "MIN_BOTTOM_REGION_BARS": 5,
    "MIN_BREAKOUT_VOLUME_RATIO": 1.5,
    "MIN_RIM_DISTANCE_BARS": 30
}

def detect_strict_cup_and_handle(highs, lows, closes, vols):
    n = len(closes)
    # Total window from 40 to 140 bars
    for clen in [35, 45, 55, 65, 75, 90, 110]:
        for hlen in range(CONFIG["HANDLE_MIN_LEN"], CONFIG["HANDLE_MAX_LEN"] + 1, 2):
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
            rr = np.max(highs[max(cs + CONFIG["MIN_RIM_DISTANCE_BARS"], ce - 8) : ce + 1])
            r_idx = max(cs + CONFIG["MIN_RIM_DISTANCE_BARS"], ce - 8) + int(np.argmax(highs[max(cs + CONFIG["MIN_RIM_DISTANCE_BARS"], ce - 8) : ce + 1]))

            # Rule A & Rim distance >= 30 bars
            rim_dist = r_idx - l_idx
            if rim_dist < CONFIG["MIN_RIM_DISTANCE_BARS"] or rim_dist > CONFIG["CUP_MAX_LEN"]:
                continue

            # Rule C: Rim symmetry <= 3.0%
            rim_diff_pct = abs(rr - lr) / lr * 100.0
            if rim_diff_pct > CONFIG["RIM_TOLERANCE_PCT"]:
                continue

            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            bot_idx = l_idx + int(np.argmin(lows[l_idx : r_idx + 1]))
            cup_depth_pct = (rim - cup_bot) / rim * 100.0

            # Rule A: Cup depth between 12% and 35%
            if cup_depth_pct < CONFIG["CUP_MIN_DEPTH_PCT"] or cup_depth_pct > CONFIG["CUP_MAX_DEPTH_PCT"]:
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
            if bars_in_bottom < CONFIG["MIN_BOTTOM_REGION_BARS"]:
                continue

            # Rule E: Handle duration must be 5 to 20 bars
            actual_handle_len = (n - 1) - r_idx
            if actual_handle_len < CONFIG["HANDLE_MIN_LEN"] or actual_handle_len > CONFIG["HANDLE_MAX_LEN"]:
                continue

            # Rule D: Handle depth from right rim rr and ratio <= 0.35
            h_bot = np.min(lows[r_idx : n - 1])
            handle_depth = (rr - h_bot) / rr
            cup_depth = (rim - cup_bot) / rim
            handle_ratio = handle_depth / cup_depth
            if handle_ratio > CONFIG["MAX_HANDLE_CUP_RATIO"]:
                continue

            # Rule D: Handle must remain in upper half of cup
            cup_midpoint = cup_bot + (rim - cup_bot) * 0.50
            if h_bot < cup_midpoint:
                continue

            # No premature breakout inside handle
            if np.max(highs[r_idx + 1 : n - 1]) > rim * 1.008:
                continue

            # VDU (Volume Dry-Up) during handle
            avg_cup_vol = np.mean(vols[cs : r_idx])
            avg_h_vol = np.mean(vols[r_idx : n - 1])
            if avg_h_vol > avg_cup_vol * 0.95:
                continue

            # ==========================================
            # STAGE 2: BREAKOUT DETECTION ON CANDLE n-1
            # ==========================================
            cur_c = closes[-1]
            prev_c = closes[-2]
            if cur_c > rim and prev_c <= rim * 1.008:
                # Breakout volume >= 1.5x 20-day SMA
                avg_vol_20 = np.mean(vols[-21:-1])
                if vols[-1] >= CONFIG["MIN_BREAKOUT_VOLUME_RATIO"] * avg_vol_20:
                    return {
                        'pattern': 'CUP_AND_HANDLE',
                        'level': float(rim),
                        'stop_level': float(h_bot * 0.995),
                        'cup_depth_pct': round(cup_depth_pct, 1),
                        'handle_ratio': round(handle_ratio, 2),
                        'handle_len': actual_handle_len,
                        'bars_in_bottom': bars_in_bottom,
                        'bot_pos': round(bot_pos, 2)
                    }

    return None

print("Strict Cup and Handle detector defined.")
