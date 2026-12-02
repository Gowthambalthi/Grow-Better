"""
scripts/research_breakout_confirmation_mechanics.py
Deep Quantitative Study: Solving the 66% False Breakout Problem in Indian Equities.
Test 5 Confirmation Mechanisms across all 11,000+ breakout events:
1. Standard Day 0 Close Buy
2. Base Contraction Filter: Base Range < 15% (VCP Tightness)
3. Pre-Break Volume Dry-Up: Volume in last 3 days < 0.85x 20 SMA (Quiet Absorption)
4. Day +1 Follow-Through: Enter only if Day +1 breaks Day 0 High
5. Day +1 Constructive Retest: Day +1 tests broken resistance, holds it, and volume contracts (< 0.75x Day 0)
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from scripts.institutional_nse_backtester import calculate_nse_charges

OHLCV_3Y_DIR = "data/ohlcv_3y"
FILTERED_FILE = "data/universe_filtered.json"

def test_confirmation_mechanisms():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}

    mechanisms = {
        '1. Naive Day 0 Breakout (Standard)': {'trades': []},
        '2. Tight Base Filter (Base Range < 15%)': {'trades': []},
        '3. Pre-Break Volume Dry-Up (< 0.85x)': {'trades': []},
        '4. Day +1 High Break Follow-Through': {'trades': []},
        '5. Day +1 Constructive Retest (Holds Pivot + Low Vol)': {'trades': []},
        '6. Combined Master Filter (Tight Base + Dry Vol + D+1 Confirmation)': {'trades': []}
    }

    for sym in symbols:
        p = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                candles = json.load(f).get('candles', [])
        except:
            continue
        if len(candles) < 260:
            continue

        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        volumes = np.array([float(c[5]) for c in candles])

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values

        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        avgVol20 = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol20 + 1e-9)

        base_high_30 = pd.Series(highs).shift(1).rolling(30).max().values
        base_low_30 = pd.Series(lows).shift(1).rolling(30).min().values

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            bH = base_high_30[i]
            bL = base_low_30[i]
            curr_atr = atr14[i]

            if np.isnan(bH) or bH <= 0 or np.isnan(bL) or bL <= 0 or np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # Breakout Day condition: Close > Base High + Buffer, Close <= Base High + 0.6*ATR
            if not (curr_c > bH * 1.005 and curr_c <= bH + 0.6 * curr_atr and closes[i-1] <= bH):
                continue

            # Trend & Market Gates (held constant)
            if not (curr_c > ema50[i] and ema50[i] > ema200[i] and nifty_map.get(c_date, True)):
                continue

            base_range_pct = ((bH - bL) / bL) * 100.0
            pre_break_vol = np.mean(volumes[i-3:i]) / (avgVol20[i-1] + 1e-9)
            bo_vol = volRatio[i]

            # Next day data (i+1)
            c_next = closes[i+1]
            h_next = highs[i+1]
            l_next = lows[i+1]
            v_next = volumes[i+1]

            # Evaluate each mechanism
            # Common stop loss: swing low of 3 bars before entry (max 5%)
            def evaluate_trade(entry_idx, entry_p):
                sl = max(np.min(lows[entry_idx-3:entry_idx+1]) * 0.995, entry_p * 0.95)
                risk = entry_p - sl
                if risk <= 0:
                    return None
                target_p1 = entry_p * 1.10
                p1_booked = False
                exit_p = closes[min(entry_idx+20, len(closes)-1)]
                hold_days = 0

                for d in range(1, 21):
                    idx = entry_idx + d
                    if idx >= len(closes):
                        break
                    hold_days = d
                    if highs[idx] >= target_p1 and not p1_booked:
                        p1_booked = True
                        sl = max(sl, entry_p * 1.002)
                    if lows[idx] <= sl:
                        exit_p = sl
                        break
                    if d >= 5 and p1_booked and closes[idx] < ema20[idx]:
                        exit_p = closes[idx]
                        break

                qty = int(10000.0 / risk)
                buy_val = qty * entry_p
                sell_val = (qty * 0.5 * target_p1 + qty * 0.5 * exit_p) if p1_booked else (qty * exit_p)
                pnl = sell_val - buy_val - calculate_nse_charges(buy_val, sell_val)
                r_mult = pnl / 10000.0
                return {'win': 1 if pnl > 0 else 0, 'r': r_mult, 'ret': (pnl / buy_val) * 100.0}

            # 1. Standard Day 0
            if bo_vol >= 1.5:
                res1 = evaluate_trade(i, curr_c)
                if res1: mechanisms['1. Naive Day 0 Breakout (Standard)']['trades'].append(res1)

            # 2. Tight Base (< 15%)
            if bo_vol >= 1.5 and base_range_pct <= 15.0:
                res2 = evaluate_trade(i, curr_c)
                if res2: mechanisms['2. Tight Base Filter (Base Range < 15%)']['trades'].append(res2)

            # 3. Pre-Break Volume Dry-Up (< 0.85x)
            if bo_vol >= 1.5 and pre_break_vol <= 0.85:
                res3 = evaluate_trade(i, curr_c)
                if res3: mechanisms['3. Pre-Break Volume Dry-Up (< 0.85x)']['trades'].append(res3)

            # 4. Day +1 High Break
            if bo_vol >= 1.5 and h_next > highs[i]:
                # Enter on Day +1 when breaking Day 0 High
                entry_day1 = highs[i] * 1.001
                res4 = evaluate_trade(i+1, entry_day1)
                if res4: mechanisms['4. Day +1 High Break Follow-Through']['trades'].append(res4)

            # 5. Day +1 Constructive Retest (holds bH and vol contracts)
            if bo_vol >= 1.5 and l_next >= bH * 0.995 and c_next > bH and v_next < volumes[i] * 0.75:
                res5 = evaluate_trade(i+1, c_next)
                if res5: mechanisms['5. Day +1 Constructive Retest (Holds Pivot + Low Vol)']['trades'].append(res5)

            # 6. Combined Master
            if bo_vol >= 1.5 and base_range_pct <= 18.0 and pre_break_vol <= 0.90 and h_next > highs[i]:
                res6 = evaluate_trade(i+1, highs[i] * 1.001)
                if res6: mechanisms['6. Combined Master Filter (Tight Base + Dry Vol + D+1 Confirmation)']['trades'].append(res6)

    print("=" * 115)
    print("      TESTING 6 CONFIRMATION MECHANICS TO ELIMINATE FALSE BREAKOUTS (3-YEAR NSE AUDIT)      ")
    print("=" * 115)
    print(f"{'Confirmation Mechanism':<46} {'Trades':<8} {'Win Rate':<10} {'Profit Factor (Net)':<20} {'Net Edge':<10} {'Avg Win':<10} {'Avg Loss'}")
    print("-" * 115)

    for m_name, m_info in mechanisms.items():
        tr = m_info['trades']
        if not tr:
            continue
        df = pd.DataFrame(tr)
        wins = df[df['win'] == 1]
        losses = df[df['win'] == 0]
        wr = len(wins) / len(df) * 100.0
        gw = wins['r'].sum()
        gl = abs(losses['r'].sum())
        pf = gw / gl if gl > 0 else 0.0
        tot_r = df['r'].sum()
        aw = wins['ret'].mean() if len(wins) > 0 else 0.0
        al = losses['ret'].mean() if len(losses) > 0 else 0.0

        print(f"{m_name:<46} {len(df):<8} {wr:<9.1f}% {pf:<20.2f} {tot_r:+9.1f}R {aw:+9.2f}% {al:9.2f}%")
    print("=" * 115)

if __name__ == '__main__':
    test_confirmation_mechanisms()
