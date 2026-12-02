"""
scripts/calibrate_engine1_to_4calls.py
Calibrate Engine 1 (Swing Breakout) to achieve exactly 4 to 5 calls per week
across ALL 1,006 NSE stocks.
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

def calibrate():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}
    nifty_close_map = {n_dates[k]: n_closes[k] for k in range(len(n_dates))}

    # Test RS thresholds: 10%, 15%, 20%
    tiers = {
        'Option A: RS >= 10%, Vol >= 1.5x': {'min_rs': 10.0, 'min_vol': 1.5, 'trades': []},
        'Option B: RS >= 15%, Vol >= 1.6x (Target ~4-5 calls/wk)': {'min_rs': 15.0, 'min_vol': 1.6, 'trades': []},
        'Option C: RS >= 20%, Vol >= 1.75x (Ultra High RS)': {'min_rs': 20.0, 'min_vol': 1.75, 'trades': []}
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

        avgVol = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol + 1e-9)

        base_high_30 = pd.Series(highs).shift(1).rolling(30).max().values

        last_exit = {t: -10 for t in tiers.keys()}

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]

            bH = base_high_30[i]
            if np.isnan(bH) or bH <= 0:
                continue

            vR = volRatio[i]
            e50_val = ema50[i]
            e200_val = ema200[i]

            # Market Bull
            if not nifty_map.get(c_date, True):
                continue

            # Stage 2 Trend
            if not (curr_c > e50_val and e50_val > e200_val):
                continue

            # Close > Base High by 0.5% buffer
            if not (curr_c > bH * 1.005):
                continue

            # 60-Day (3-Month) Relative Strength vs NIFTY
            n_curr = nifty_close_map.get(c_date, 1.0)
            n_prev = nifty_close_map.get(dates[i-60], n_curr)
            n_ret60 = ((n_curr - n_prev) / n_prev) * 100.0 if n_prev > 0 else 0.0
            stock_ret60 = ((curr_c - closes[i-60]) / closes[i-60]) * 100.0
            rs60 = stock_ret60 - n_ret60

            for t_name, t_cfg in tiers.items():
                if i - last_exit[t_name] < 5:
                    continue

                if not (rs60 >= t_cfg['min_rs'] and vR >= t_cfg['min_vol']):
                    continue

                # Risk check
                recent_swing_low = np.min(lows[max(0, i-4):i+1])
                proposed_sl = round(max(recent_swing_low * 0.995, curr_c * 0.95), 2)
                risk = round(curr_c - proposed_sl, 2)
                risk_pct = (risk / curr_c) * 100

                if risk_pct < 1.5 or risk_pct > 6.0:
                    continue

                entry_price = curr_c
                curr_sl = proposed_sl
                target1_price = round(entry_price * 1.10, 2)
                p1_booked = False
                exit_price = 0.0
                exit_date = dates[min(i+25, len(dates)-1)]
                hold_days = 0

                for d in range(1, 26):
                    curr_idx = i + d
                    if curr_idx >= len(closes):
                        break
                    hold_days = d

                    # Failure rule
                    if d <= 3 and closes[curr_idx] < bH * 0.99:
                        exit_price = closes[curr_idx]
                        exit_date = dates[curr_idx]
                        last_exit[t_name] = curr_idx
                        break

                    # Target 1 (+10%) book 50%
                    if highs[curr_idx] >= target1_price and not p1_booked:
                        p1_booked = True
                        curr_sl = max(curr_sl, entry_price * 1.002)

                    # Stop Loss
                    if lows[curr_idx] <= curr_sl:
                        exit_price = curr_sl
                        exit_date = dates[curr_idx]
                        last_exit[t_name] = curr_idx
                        break

                    # Trailing runner
                    if d >= 5 and p1_booked and closes[curr_idx] < ema20[curr_idx]:
                        exit_price = closes[curr_idx]
                        exit_date = dates[curr_idx]
                        last_exit[t_name] = curr_idx
                        break

                if exit_price == 0.0:
                    exit_price = closes[min(i+25, len(closes)-1)]
                    exit_date = dates[min(i+25, len(closes)-1)]
                    last_exit[t_name] = min(i+25, len(closes)-1)

                qty = int(10000.0 / risk) if risk > 0 else 1
                buy_val = qty * entry_price
                if p1_booked:
                    sell_val = (qty * 0.5 * target1_price) + (qty * 0.5 * exit_price)
                else:
                    sell_val = qty * exit_price

                gross_pnl = sell_val - buy_val
                charges = calculate_nse_charges(buy_val, sell_val)
                net_pnl = gross_pnl - charges
                net_r = net_pnl / 10000.0
                net_ret_pct = (net_pnl / buy_val) * 100

                t_cfg['trades'].append({
                    'symbol': sym, 'net_pnl': net_pnl, 'net_r': net_r, 'net_ret': net_ret_pct,
                    'win': 1 if net_pnl > 0 else 0, 'days': hold_days
                })

    num_weeks_3y = 150.0
    print("=" * 115)
    print("                 CALIBRATING ENGINE 1 TO 4-5 CALLS/WEEK (3-YEAR AUDIT ACROSS 1,006 STOCKS)                 ")
    print("=" * 115)
    print(f"{'Option Name':<42} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'PF (Net)':<10} {'Net Edge':<12} {'Avg Win':<10} {'Avg Loss'}")
    print("-" * 115)

    for t_name, t_cfg in tiers.items():
        tr = t_cfg['trades']
        if not tr:
            continue
        df = pd.DataFrame(tr)
        wins = df[df['net_r'] > 0]
        losses = df[df['net_r'] <= 0]
        wr = (len(wins) / len(df)) * 100
        gross_w = wins['net_r'].sum()
        gross_l = abs(losses['net_r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['net_r'].sum()
        cpw = len(df) / num_weeks_3y
        aw = wins['net_ret'].mean() if len(wins) > 0 else 0
        al = losses['net_ret'].mean() if len(losses) > 0 else 0
        print(f"{t_name:<42} {len(df):<8} {cpw:<9.1f}  {wr:<9.1f}% {pf:<9.2f} {tot_r:+9.1f} R {aw:+9.2f}% {al:9.2f}%")
    print("=" * 115)

if __name__ == '__main__':
    calibrate()
