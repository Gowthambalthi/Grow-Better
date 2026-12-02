"""
scripts/visualize_and_audit_shapes.py
-------------------------------------
Deep Visual & Structural Audit of Swing Trading Shapes:
1. Research on how textbook swing shapes work (Cup & Handle, Inverse H&S, Ascending Triangle, W-Shape)
2. Extract actual candidate shapes found in real stocks (RELIANCE, BHARTIARTL, WOCKPHARMA, WELCORP)
3. Generate detailed ASCII / step-by-step price breakdowns of the detected shapes
4. Check if the geometry matches a real chart or if it is a distorted false pattern
"""

import os, json, math
import numpy as np
import pandas as pd

OHLCV_DIR = "data/ohlcv_3y"

def render_ascii_chart(highs, lows, closes, width=60, height=15):
    """Generates an ASCII visualization of a price window"""
    n = len(closes)
    min_p = np.min(lows)
    max_p = np.max(highs)
    if max_p == min_p:
        return "Flat price"

    grid = [[' ' for _ in range(width)] for _ in range(height)]
    
    # Map bars to columns
    for col in range(width):
        idx = int(col * (n - 1) / (width - 1))
        h_row = int((max_p - highs[idx]) / (max_p - min_p) * (height - 1))
        l_row = int((max_p - lows[idx]) / (max_p - min_p) * (height - 1))
        c_row = int((max_p - closes[idx]) / (max_p - min_p) * (height - 1))

        h_row = max(0, min(height - 1, h_row))
        l_row = max(0, min(height - 1, l_row))
        c_row = max(0, min(height - 1, c_row))

        for r in range(h_row, l_row + 1):
            grid[r][col] = '|'
        grid[c_row][col] = '#'

    lines = []
    lines.append(f"High: {max_p:.2f}")
    for row in grid:
        lines.append("  " + "".join(row))
    lines.append(f"Low : {min_p:.2f}")
    return "\n".join(lines)

def inspect_stock_shapes(symbol):
    p = os.path.join(OHLCV_DIR, f"{symbol}.json")
    if not os.path.exists(p):
        print(f"Symbol {symbol} not found.")
        return

    with open(p, 'r') as f:
        d = json.load(f)
    candles = d.get('candles', [])
    dates = [c[0][:10] for c in candles]
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    closes = np.array([float(c[4]) for c in candles])
    n = len(candles)

    print(f"\n{'='*75}")
    print(f"  INSPECTING REAL SHAPES FOR: {symbol} ({n} bars)")
    print(f"{'='*75}")

    # Scan for Cup & Handle candidates
    for i in range(80, n - 1):
        for cup_len in [45, 60]:
            start = i - cup_len
            mid = i - 10
            left_rim = np.max(highs[start : start + 15])
            left_rim_idx = start + np.argmax(highs[start : start + 15])
            cup_bottom = np.min(lows[left_rim_idx : mid])
            bottom_idx = left_rim_idx + np.argmin(lows[left_rim_idx : mid])
            right_rim = np.max(highs[mid - 5 : mid + 5])
            right_rim_idx = (mid - 5) + np.argmax(highs[mid - 5 : mid + 5])
            handle_low = np.min(lows[mid : i])

            if abs(right_rim - left_rim) / left_rim <= 0.04:
                rim = max(left_rim, right_rim)
                depth = (rim - cup_bottom) / rim
                if 0.12 <= depth <= 0.35:
                    h_depth = (rim - handle_low) / rim
                    if 0.02 <= h_depth <= depth * 0.45:
                        if closes[i] > rim * 0.998 and closes[i-1] <= rim * 1.005:
                            print(f"\n>>> CUP & HANDLE FOUND at {dates[i]}:")
                            print(f"    Left Rim Date: {dates[left_rim_idx]} @ Rs {left_rim:.2f}")
                            print(f"    Cup Low Date : {dates[bottom_idx]} @ Rs {cup_bottom:.2f} (Depth: {depth*100:.1f}%)")
                            print(f"    Right Rim Date: {dates[right_rim_idx]} @ Rs {right_rim:.2f}")
                            print(f"    Breakout Date: {dates[i]} Close: Rs {closes[i]:.2f}")
                            print("\n    Chart of Pattern:")
                            chart = render_ascii_chart(highs[start:i+10], lows[start:i+10], closes[start:i+10], width=50, height=10)
                            print(chart)
                            return

def main():
    for sym in ['BHARTIARTL', 'RELIANCE', 'WOCKPHARMA', 'WELCORP']:
        inspect_stock_shapes(sym)

if __name__ == '__main__':
    main()
