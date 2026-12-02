"""
scripts/test_institutional_optimizations.py
Tests the solution to the "Indian Friction Trap" (STT & Zerodha Fees):
Comparing:
1. Baseline Churn: Lower threshold (400 trades), +7% quick target -> Eaten by STT & charges
2. Institutional High-Conviction: Stricter RS (>20%), Volume Spike (>1.75x), Target 1 at +12%, Runner trailing 20 EMA
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from scripts.institutional_nse_backtester import calculate_nse_charges, load_data_and_tape

OHLCV_3Y_DIR = "data/ohlcv_3y"

def run_institutional_comparison():
    symbols, n_regime = load_data_and_tape()

    results_baseline = []
    results_institutional = []

    for sym in symbols[:400]:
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

        ema10 = pd.Series(closes).ewm(span=10).mean().values
        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        vol_ma20 = pd.Series(volumes).rolling(20).mean().values

        for i in range(150, len(closes) - 25):
            sig_date = dates[i]
            if not n_regime.get(sig_date, True):
                continue

            # Stage 2 Uptrend
            if not (closes[i] > ema10[i] and ema10[i] > ema20[i] and ema20[i] > ema50[i]):
                continue

            gain_40d = (closes[i] - closes[i-40]) / closes[i-40]
            is_breakout = closes[i] > np.max(highs[i-10:i])
            vol_ratio = volumes[i] / (vol_ma20[i] + 1e-9)

            # -------------------------------------------------------------
            # MODEL 2: Institutional High-Conviction (RS > 25%, Vol > 1.75x)
            # -------------------------------------------------------------
            if gain_40d >= 0.25 and is_breakout and vol_ratio >= 1.75:
                entry_date = dates[i+1]
                entry_price = opens[i+1]
                sl_price = np.min(lows[i-2:i+1]) * 0.995
                risk = entry_price - sl_price
                risk_pct = risk / entry_price
                if 0.018 <= risk_pct <= 0.055:
                    curr_sl = sl_price
                    p1_booked = False
                    p1_price = 0.0
                    exit_price = 0.0
                    exit_date = None
                    hold_days = 0

                    for d in range(1, 35):
                        curr_idx = i + 1 + d
                        if curr_idx >= len(closes):
                            break
                        hold_days = d

                        # Target 1: Book 50% at +12% advance (instead of +7%)
                        if highs[curr_idx] >= entry_price * 1.12 and not p1_booked:
                            p1_booked = True
                            p1_price = entry_price * 1.12
                            curr_sl = max(curr_sl, entry_price) # Move to BE

                        # Check Stop Loss
                        if lows[curr_idx] <= curr_sl:
                            exit_price = curr_sl
                            exit_date = dates[curr_idx]
                            break

                        # Runner Trailing with 20 EMA (allows massive multi-week swings)
                        if d >= 7 and p1_booked and closes[curr_idx] < ema20[curr_idx]:
                            exit_price = closes[curr_idx]
                            exit_date = dates[curr_idx]
                            break

                    if exit_price == 0.0:
                        exit_price = closes[min(i + 34, len(closes) - 1)]
                        exit_date = dates[min(i + 34, len(closes) - 1)]

                    qty = int(10000.0 / risk) if risk > 0 else 1
                    buy_val = qty * entry_price
                    if p1_booked:
                        sell_val = (qty * 0.5 * p1_price) + (qty * 0.5 * exit_price)
                    else:
                        sell_val = qty * exit_price
                    gross_pnl = sell_val - buy_val
                    charges = calculate_nse_charges(buy_val, sell_val)
                    net_pnl = gross_pnl - charges
                    net_r = net_pnl / 10000.0

                    results_institutional.append({
                        'symbol': sym,
                        'entry_date': entry_date,
                        'exit_date': exit_date,
                        'entry_price': entry_price,
                        'exit_price': exit_price,
                        'gross_pnl': gross_pnl,
                        'charges': charges,
                        'net_pnl': net_pnl,
                        'net_r': net_r,
                        'net_ret_pct': (net_pnl / buy_val) * 100,
                        'win': 1 if net_pnl > 0 else 0,
                        'p1_booked': p1_booked,
                        'is_out_of_sample': entry_date >= '2026-01-01',
                        'days': hold_days
                    })

    def print_model_results(trades, name):
        print("=" * 110)
        print(f"      {name.upper()}      ")
        print("=" * 110)
        df = pd.DataFrame(trades)
        wins = df[df['net_r'] > 0]
        losses = df[df['net_r'] <= 0]
        wr = (len(wins) / len(df)) * 100
        gross_w = wins['net_r'].sum()
        gross_l = abs(losses['net_r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['net_r'].sum()
        tot_pnl = df['net_pnl'].sum()
        tot_charges = df['charges'].sum()
        avg_w = wins['net_ret_pct'].mean()
        avg_l = losses['net_ret_pct'].mean()
        p1_rate = (df['p1_booked'].sum() / len(df)) * 100

        print(f"Total Trades:               {len(df)}")
        print(f"Net Win Rate:               {wr:.1f}% ({len(wins)} Wins / {len(losses)} Losses)")
        print(f"Target 1 Locked (+12%):     {p1_rate:.1f}% of trades successfully booked profit")
        print(f"Net Profit Factor (PF):     {pf:.2f}")
        print(f"Total Strategy Return (R):  {tot_r:+.1f} R")
        print(f"Total Realized Net Profit:  Rs {tot_pnl:+,.2f}")
        print(f"Total NSE Friction:         Rs {tot_charges:,.2f}")
        print(f"Average Winner Return:      +{avg_w:.2f}% (NET of all costs)")
        print(f"Average Loser Return:       {avg_l:.2f}% (NET of all costs)")
        print(f"Average Trade Duration:     {df['days'].mean():.1f} days")

        # Out of sample split
        df_oos = df[df['is_out_of_sample'] == True]
        if len(df_oos):
            w_oos = df_oos[df_oos['net_r'] > 0]
            l_oos = df_oos[df_oos['net_r'] <= 0]
            wr_oos = (len(w_oos) / len(df_oos)) * 100
            pf_oos = w_oos['net_r'].sum() / abs(l_oos['net_r'].sum()) if len(l_oos) and abs(l_oos['net_r'].sum()) > 0 else 0
            print(f"\n>> 2026 UNSEEN OUT-OF-SAMPLE: {len(df_oos)} Trades | Win Rate: {wr_oos:.1f}% | Net PF: {pf_oos:.2f} | Net R: {df_oos['net_r'].sum():+.1f}R | Net PnL: Rs {df_oos['net_pnl'].sum():+,.2f}")

        print("\n--- SAMPLE REAL-EXECUTION TRADES ---")
        print(f"{'Symbol':<12} {'Entry Date':<12} {'Entry (Rs)':<11} {'Exit (Rs)':<11} {'Net Ret %':<11} {'Net PnL (Rs)':<14} {'Net R':<8} {'Status'}")
        print("-" * 95)
        for _, t in df.head(10).iterrows():
            stat = "WIN" if t['net_r'] > 0 else "LOSS"
            print(f"{t['symbol']:<12} {t['entry_date']:<12} Rs {t['entry_price']:<8.2f} Rs {t['exit_price']:<8.2f} {t['net_ret_pct']:+6.2f}%   Rs {t['net_pnl']:+9.0f}    {t['net_r']:+5.2f}R   {stat}")
        print()

    print_model_results(results_institutional, "Institutional High-Conviction (RS > 25%, Vol > 1.75x, Target +12%, 20 EMA Runner)")

if __name__ == '__main__':
    run_institutional_comparison()
