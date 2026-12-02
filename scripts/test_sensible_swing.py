"""
scripts/test_sensible_swing.py
Compare:
1. "Unrealistic Moonshot" (Target = 1Y High +50%, Stop = 5D low): Why it gave 10%-20% Win Rate
2. "Real Swing Trading" (Target 1 = +8% to +10%, SL = 4%, Breakeven at +5%, Runner with 20 EMA): What professional swing traders actually do
"""

import os
import json
import numpy as np
import pandas as pd

symbols = ["TCS", "INFY", "TATAELXSI", "PARAGMILK", "LEMONTREE", "ITCHOTELS", "COHANCE", "MOBIKWIK"]

def test():
    results_moonshot = []
    results_real_swing = []

    for sym in symbols:
        p = f"data/ohlcv_3y/{sym}.json"
        if not os.path.exists(p):
            continue
        with open(p) as f:
            candles = json.load(f)['candles']
        if len(candles) < 250:
            continue

        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values

        # ATR 14
        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        for i in range(250, len(closes) - 25):
            # Stage 2 condition
            if not (closes[i] > ema50[i] and ema50[i] > ema200[i]):
                continue

            # Swing entry: 20-day high breakout or 20 EMA pullback bounce
            is_breakout = (closes[i] > np.max(highs[i-20:i]))
            is_bounce = (lows[i] <= ema20[i] * 1.01 and closes[i] > ema20[i] and closes[i] > opens[i])
            if not (is_breakout or is_bounce):
                continue

            entry = closes[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # ---------------------------------------------
            # Strategy 1: Unrealistic Moonshot (1Y High Target, 5D low SL)
            # ---------------------------------------------
            sl_moon = np.min(lows[i-4:i+1]) * 0.995
            risk_moon = entry - sl_moon
            if 0.015 <= (risk_moon / entry) <= 0.08:
                high_1y = np.max(highs[i-250:i])
                target_moon = high_1y if high_1y > entry * 1.08 else entry * 1.35
                outcome_m = "TIMEOUT"
                ret_m = 0.0
                r_m = 0.0
                for d in range(1, 26):
                    if lows[i+d] <= sl_moon:
                        outcome_m = "SL"
                        ret_m = (sl_moon - entry) / entry
                        r_m = -1.0
                        break
                    if highs[i+d] >= target_moon:
                        outcome_m = "TARGET"
                        ret_m = (target_moon - entry) / entry
                        r_m = (target_moon - entry) / risk_moon
                        break
                if outcome_m == "TIMEOUT":
                    ret_m = (closes[i+25] - entry) / entry
                    r_m = ret_m * entry / risk_moon
                results_moonshot.append({'sym': sym, 'r': r_m, 'ret': ret_m, 'win': 1 if r_m > 0 else 0})

            # ---------------------------------------------
            # Strategy 2: Realistic Swing Trading
            # Stop = 1.5 ATR (~3.5%-4.5%)
            # Target 1 = 2.5 ATR (+6% to +10%) -> Book 50%
            # If price reaches +4%, move SL to Breakeven
            # Runner exits on Daily Close < 20 EMA
            # ---------------------------------------------
            sl_real = entry - 1.5 * curr_atr
            risk_real = entry - sl_real
            target_1 = entry + 2.5 * curr_atr
            
            outcome_r = "TIMEOUT"
            curr_sl = sl_real
            p1_hit = False
            ret_r = 0.0
            r_r = 0.0

            for d in range(1, 26):
                # Check breakeven trigger (+4% advance)
                if highs[i+d] >= entry + 1.2 * curr_atr:
                    curr_sl = max(curr_sl, entry) # Move to breakeven

                # Check Stop hit
                if lows[i+d] <= curr_sl:
                    outcome_r = "SL" if curr_sl < entry else "BE"
                    ret_r = (curr_sl - entry) / entry
                    r_r = (curr_sl - entry) / risk_real
                    break

                # Check Target 1 hit
                if highs[i+d] >= target_1 and not p1_hit:
                    p1_hit = True
                    curr_sl = entry + 0.5 * curr_atr # Lock in profit

                # Check runner exit (close < 20 EMA) after day 5 if in profit
                if d >= 5 and p1_hit and closes[i+d] < ema20[i+d]:
                    outcome_r = "TRAIL_EXIT"
                    ret_r = (closes[i+d] - entry) / entry
                    r_r = ret_r / (risk_real / entry)
                    break

            if outcome_r == "TIMEOUT":
                ret_r = (closes[i+25] - entry) / entry
                r_r = ret_r / (risk_real / entry)

            results_real_swing.append({'sym': sym, 'r': r_r, 'ret': ret_r, 'win': 1 if r_r > 0 else 0})

    print("="*85)
    print("COMPARISON ON EXACT SAME 8 STOCKS (TCS, INFY, TATAELXSI, PARAGMILK, LEMONTREE, COHANCE...)")
    print("="*85)

    def print_summary(data, name):
        df = pd.DataFrame(data)
        wins = df[df['r'] > 0]
        losses = df[df['r'] <= 0]
        wr = len(wins) / len(df) * 100
        gross_w = wins['r'].sum()
        gross_l = abs(losses['r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        total_r = df['r'].sum()
        avg_w = wins['ret'].mean() * 100
        avg_l = losses['ret'].mean() * 100
        print(f"\n[{name}]")
        print(f"Total Trades: {len(df)}")
        print(f"Win Rate:     {wr:.1f}% ({len(wins)} Wins / {len(losses)} Losses)")
        print(f"Profit Factor: {pf:.2f}")
        print(f"Net Total R:  {total_r:+.1f}R")
        print(f"Avg Winner:   +{avg_w:.2f}% (vs Avg Loser: {avg_l:.2f}%)")

    print_summary(results_moonshot, "1. UNREALISTIC MOONSHOT (1Y High Target +50%, 5D Candle SL)")
    print_summary(results_real_swing, "2. REAL PROFESSIONAL SWING TRADING (Realistic Target +8%-10%, ATR SL, Breakeven at +4%, Trail 20 EMA)")
    print("="*85)

if __name__ == '__main__':
    test()
