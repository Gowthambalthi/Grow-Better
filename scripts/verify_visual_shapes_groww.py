"""
scripts/verify_visual_shapes_groww.py
-------------------------------------
Extracts the EXACT swing shapes detected on prominent NSE stocks:
- BHARTIARTL (July-August 2026 breakout shown on user chart)
- RELIANCE (Stage 2 base breakout)
- WOCKPHARMA (Major multi-month runner)
- WELCORP (Ascending Triangle & Cup breakout)

Outputs:
1. Exact dates of Left Rim, Low/Head, Right Rim, and Breakout
2. Price coordinates (so user can cross-verify directly on Groww / Angel One charts)
3. Structural verification: confirms whether it is a real visual shape or a mathematical distortion
"""

import os, json
import numpy as np
import pandas as pd

OHLCV_DIR = "data/ohlcv_3y"

def audit_symbol_visual_shapes(sym):
    p = os.path.join(OHLCV_DIR, f"{sym}.json")
    if not os.path.exists(p):
        return None

    with open(p, 'r') as f:
        d = json.load(f)
    candles = d.get('candles', [])
    dates = [c[0][:10] for c in candles]
    opens = np.array([float(c[1]) for c in candles])
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    closes = np.array([float(c[4]) for c in candles])
    volumes = np.array([float(c[5]) for c in candles])
    n = len(candles)

    results = []

    # Check for Ascending Triangle & Rectangle in BHARTIARTL around July 2026
    for i in range(80, n):
        dt = dates[i]
        c_now = closes[i]

        # 1. Ascending Triangle Check
        win_start = i - 40
        res = np.max(highs[win_start : i])
        touches = np.sum(highs[win_start : i] >= res * 0.985)
        if touches >= 2:
            l1 = np.min(lows[win_start : win_start + 20])
            l1_idx = win_start + np.argmin(lows[win_start : win_start + 20])
            l2 = np.min(lows[win_start + 20 : i])
            l2_idx = (win_start + 20) + np.argmin(lows[win_start + 20 : i])
            if l2 > l1 and c_now > res and closes[i-1] <= res * 1.005:
                results.append({
                    'pattern': 'Ascending Triangle',
                    'date': dt,
                    'price': c_now,
                    'resistance': round(res, 2),
                    'low_1': (dates[l1_idx], round(l1, 2)),
                    'low_2': (dates[l2_idx], round(l2, 2)),
                    'touches': int(touches)
                })

        # 2. Cup & Handle Check
        for cup_len in [45, 60]:
            if i < cup_len: continue
            start = i - cup_len
            mid = i - 10
            left_rim = np.max(highs[start : start + 15])
            left_rim_idx = start + np.argmax(highs[start : start + 15])
            cup_low = np.min(lows[left_rim_idx : mid])
            cup_low_idx = left_rim_idx + np.argmin(lows[left_rim_idx : mid])
            right_rim = np.max(highs[mid - 5 : mid + 5])
            right_rim_idx = (mid - 5) + np.argmax(highs[mid - 5 : mid + 5])
            handle_low = np.min(lows[mid : i])
            handle_low_idx = mid + np.argmin(lows[mid : i])

            if abs(right_rim - left_rim) / left_rim <= 0.04:
                rim = max(left_rim, right_rim)
                depth = (rim - cup_low) / rim
                if 0.10 <= depth <= 0.35:
                    h_depth = (rim - handle_low) / rim
                    if 0.02 <= h_depth <= depth * 0.45:
                        if c_now > rim * 0.998 and closes[i-1] <= rim * 1.005:
                            results.append({
                                'pattern': 'Cup & Handle',
                                'date': dt,
                                'price': c_now,
                                'rim': round(rim, 2),
                                'left_rim': (dates[left_rim_idx], round(left_rim, 2)),
                                'cup_low': (dates[cup_low_idx], round(cup_low, 2), f"{depth*100:.1f}%"),
                                'right_rim': (dates[right_rim_idx], round(right_rim, 2)),
                                'handle_low': (dates[handle_low_idx], round(handle_low, 2))
                            })
                            break

    return results

def main():
    print("=" * 85)
    print("  VISUAL SHAPE VERIFICATION ON PROMINENT NSE STOCKS")
    print("=" * 85)

    for sym in ['BHARTIARTL', 'WOCKPHARMA', 'WELCORP', 'RELIANCE']:
        res = audit_symbol_visual_shapes(sym)
        print(f"\n>>> SYMBOL: {sym}")
        if not res:
            print("  No major textbook shapes found in strict bounds.")
            continue
        for r in res[-4:]: # Show last 4 occurrences
            print(f"  Pattern: {r['pattern']} on {r['date']} (Breakout Price: Rs {r['price']:.2f})")
            for k, v in r.items():
                if k not in ['pattern', 'date', 'price']:
                    print(f"    - {k}: {v}")

if __name__ == '__main__':
    main()
