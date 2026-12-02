"""
scripts/rigorous_engine1_oos_validation.py
Rigorous Quantitative Audit of Engine 1: Swing Breakout
Protocol:
1. Strict Out-of-Sample Holdout:
   - In-Sample (IS): 2023-09-18 to 2025-09-16 (First 2.0 Years)
   - Out-of-Sample (OOS Holdout): 2025-09-17 to 2026-09-15 (Year 3 Blind Test)
2. Pre-Frozen Rules (Zero post-hoc parameter tuning):
   - Level: 30-Day Base High (excluding current bar)
   - Buy Pocket: baseHigh * 1.005 <= Close <= baseHigh + 0.6 * ATR (no chasing rockets)
   - Volume: Volume >= 1.5x 20-day SMA
   - Trend: Close > 50 EMA and 50 EMA > 200 EMA
   - Market Gate: NIFTY > 50 EMA
   - Relative Strength: 60-Day (3-Month) Return >= NIFTY + 10%
   - Stop Loss: 5-Day Swing Low (risk between 1.5% and 5.0%)
   - Execution: Book 50% at +10%, move SL to Breakeven, trail runner on 20 EMA close
3. Realistic Indian Delivery Friction:
   - STT: 0.1% buy + 0.1% sell
   - Brokerage: Zero (discount broker) or flat Rs 20
   - Exchange turnover, SEBI, Stamp Duty (0.015%), GST (18%)
   - Slippage: 0.05% on entry
4. Statistical Reporting:
   - Explicit R Definition: R = Net PnL / Initial Cash Risk
   - 95% Wilson Confidence Interval on Win Rate
   - 95% Confidence Interval on Expectancy E(R)
   - Standard Error & T-statistic
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import math
import numpy as np
import pandas as pd
from scripts.institutional_nse_backtester import calculate_nse_charges

OHLCV_3Y_DIR = "data/ohlcv_3y"
FILTERED_FILE = "data/universe_filtered.json"
SPLIT_DATE = "2025-09-16"

def wilson_score_interval(wins, total, conf=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    p = wins / total
    z = 1.96 # 95% conf
    denominator = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denominator
    spread = (z * math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total)) / denominator
    return p * 100, max(0.0, (centre - spread) * 100), min(100.0, (centre + spread) * 100)

def expectancy_confidence_interval(r_list, conf=0.95):
    if len(r_list) < 2:
        return 0.0, 0.0, 0.0, 0.0
    mean_r = np.mean(r_list)
    std_r = np.std(r_list, ddof=1)
    se = std_r / math.sqrt(len(r_list))
    z = 1.96
    lower = mean_r - z * se
    upper = mean_r + z * se
    t_stat = mean_r / se if se > 0 else 0.0
    return mean_r, lower, upper, t_stat

def run_rigorous_validation():
    print("=" * 115)
    print("     RIGOROUS WALK-FORWARD OUT-OF-SAMPLE VALIDATION: ENGINE 1 (SWING BREAKOUT)     ")
    print("=" * 115, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}
    nifty_close_map = {n_dates[k]: n_closes[k] for k in range(len(n_dates))}

    # Containers for In-Sample and Out-of-Sample
    models = {
        'Baseline (Raw Breakout + Buy Pocket)': {
            'check': lambda c, i, bH, atr, vR, e50, e200, rs60, nBull: (c[i] > bH * 1.005) and (c[i] <= bH + 0.6 * atr),
            'is_trades': [],
            'oos_trades': []
        },
        '+ Volume Surge (>= 1.5x)': {
            'check': lambda c, i, bH, atr, vR, e50, e200, rs60, nBull: (c[i] > bH * 1.005) and (c[i] <= bH + 0.6 * atr) and (vR >= 1.5),
            'is_trades': [],
            'oos_trades': []
        },
        '+ Stage 2 Trend (>50>200 EMA)': {
            'check': lambda c, i, bH, atr, vR, e50, e200, rs60, nBull: (c[i] > bH * 1.005) and (c[i] <= bH + 0.6 * atr) and (vR >= 1.5) and (c[i] > e50 and e50 > e200),
            'is_trades': [],
            'oos_trades': []
        },
        '+ Market Gate (NIFTY > 50 EMA)': {
            'check': lambda c, i, bH, atr, vR, e50, e200, rs60, nBull: (c[i] > bH * 1.005) and (c[i] <= bH + 0.6 * atr) and (vR >= 1.5) and (c[i] > e50 and e50 > e200) and nBull,
            'is_trades': [],
            'oos_trades': []
        },
        'FROZEN SPEC: All Filters + RS >= 10%': {
            'check': lambda c, i, bH, atr, vR, e50, e200, rs60, nBull: (c[i] > bH * 1.005) and (c[i] <= bH + 0.6 * atr) and (vR >= 1.5) and (c[i] > e50 and e50 > e200) and nBull and (rs60 >= 10.0),
            'is_trades': [],
            'oos_trades': []
        }
    }

    scanned = 0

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
        scanned += 1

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

        avgVol = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol + 1e-9)

        base_high_30 = pd.Series(highs).shift(1).rolling(30).max().values

        last_exit = {m: -10 for m in models.keys()}

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            bH = base_high_30[i]
            if np.isnan(bH) or bH <= 0:
                continue

            vR = volRatio[i]
            e50_val = ema50[i]
            e200_val = ema200[i]
            nBull = nifty_map.get(c_date, True)

            # 60-Day (3-Month) Relative Strength vs NIFTY
            n_curr = nifty_close_map.get(c_date, 1.0)
            n_prev = nifty_close_map.get(dates[i-60], n_curr)
            n_ret60 = ((n_curr - n_prev) / n_prev) * 100.0 if n_prev > 0 else 0.0
            stock_ret60 = ((curr_c - closes[i-60]) / closes[i-60]) * 100.0
            rs60 = stock_ret60 - n_ret60

            is_oos = c_date > SPLIT_DATE

            for m_name, m_info in models.items():
                if i - last_exit[m_name] < 5:
                    continue

                if not m_info['check'](closes, i, bH, curr_atr, vR, e50_val, e200_val, rs60, nBull):
                    continue

                # Stop Loss: Recent 5-day swing low, risk between 1.5% and 5.0%
                recent_swing_low = np.min(lows[max(0, i-4):i+1])
                proposed_sl = round(max(recent_swing_low * 0.995, curr_c * 0.95), 2)
                risk = round(curr_c - proposed_sl, 2)
                risk_pct = (risk / curr_c) * 100.0

                if risk_pct < 1.5 or risk_pct > 5.0:
                    continue

                # Trade execution with realistic fill
                entry_price = round(curr_c * 1.0005, 2) # 0.05% slippage on entry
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

                    # T1 hit: Book 50% & move SL to Breakeven
                    if highs[curr_idx] >= target1_price and not p1_booked:
                        p1_booked = True
                        curr_sl = max(curr_sl, entry_price * 1.002)

                    # Stop Loss hit
                    if lows[curr_idx] <= curr_sl:
                        exit_price = curr_sl
                        exit_date = dates[curr_idx]
                        last_exit[m_name] = curr_idx
                        break

                    # 20 EMA breakdown exit after T1
                    if d >= 5 and p1_booked and closes[curr_idx] < ema20[curr_idx]:
                        exit_price = closes[curr_idx]
                        exit_date = dates[curr_idx]
                        last_exit[m_name] = curr_idx
                        break

                if exit_price == 0.0:
                    exit_price = closes[min(i+25, len(closes)-1)]
                    exit_date = dates[min(i+25, len(closes)-1)]
                    last_exit[m_name] = min(i+25, len(closes)-1)

                # Cash Sizing & True R calculation
                qty = int(10000.0 / risk) if risk > 0 else 1
                buy_val = qty * entry_price
                if p1_booked:
                    sell_val = (qty * 0.5 * target1_price) + (qty * 0.5 * exit_price)
                else:
                    sell_val = qty * exit_price

                gross_pnl = sell_val - buy_val
                charges = calculate_nse_charges(buy_val, sell_val)
                net_pnl = gross_pnl - charges
                net_r = net_pnl / 10000.0 # 1R = Rs 10,000 cash risk
                net_ret_pct = (net_pnl / buy_val) * 100.0

                trade_record = {
                    'symbol': sym, 'date': c_date, 'net_pnl': net_pnl, 'net_r': net_r,
                    'net_ret': net_ret_pct, 'win': 1 if net_pnl > 0 else 0, 'days': hold_days
                }

                if is_oos:
                    m_info['oos_trades'].append(trade_record)
                else:
                    m_info['is_trades'].append(trade_record)

    # Output Tables
    print(f"Scanned {scanned} liquid NSE stocks across 3 years.\n")

    print("=" * 125)
    print("      PART 1: IN-SAMPLE CALIBRATION (FIRST 2.0 YEARS: 2023-09-18 to 2025-09-16)      ")
    print("=" * 125)
    print(f"{'Stage / Filter':<40} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate [95% CI]':<24} {'PF (Net)':<10} {'Net R':<10} {'Expectancy E(R) [95% CI]':<26}")
    print("-" * 125)

    is_weeks = 100.0
    for m_name, m_info in models.items():
        tr = m_info['is_trades']
        if not tr:
            continue
        df = pd.DataFrame(tr)
        wins = df[df['win'] == 1]
        losses = df[df['win'] == 0]
        wr_pct, wr_low, wr_high = wilson_score_interval(len(wins), len(df))
        gross_w = wins['net_r'].sum()
        gross_l = abs(losses['net_r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['net_r'].sum()
        cpw = len(df) / is_weeks
        mean_r, r_low, r_high, t_stat = expectancy_confidence_interval(df['net_r'].values)

        wr_str = f"{wr_pct:4.1f}% [{wr_low:4.1f}-{wr_high:4.1f}%]"
        r_str = f"{mean_r:+5.2f}R [{r_low:+5.2f} to {r_high:+5.2f}]"
        print(f"{m_name:<40} {len(df):<8} {cpw:<10.1f} {wr_str:<24} {pf:<10.2f} {tot_r:+9.1f}R {r_str:<26}")

    print("=" * 125)
    print()

    print("=" * 125)
    print("      PART 2: OUT-OF-SAMPLE BLIND HOLDOUT (YEAR 3: 2025-09-17 to 2026-09-15)      ")
    print("=" * 125)
    print(f"{'Stage / Filter':<40} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate [95% CI]':<24} {'PF (Net)':<10} {'Net R':<10} {'Expectancy E(R) [95% CI]':<26} {'T-Stat'}")
    print("-" * 125)

    oos_weeks = 50.0
    summary_report = []

    for m_name, m_info in models.items():
        tr = m_info['oos_trades']
        if not tr:
            continue
        df = pd.DataFrame(tr)
        wins = df[df['win'] == 1]
        losses = df[df['win'] == 0]
        wr_pct, wr_low, wr_high = wilson_score_interval(len(wins), len(df))
        gross_w = wins['net_r'].sum()
        gross_l = abs(losses['net_r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['net_r'].sum()
        cpw = len(df) / oos_weeks
        mean_r, r_low, r_high, t_stat = expectancy_confidence_interval(df['net_r'].values)

        wr_str = f"{wr_pct:4.1f}% [{wr_low:4.1f}-{wr_high:4.1f}%]"
        r_str = f"{mean_r:+5.2f}R [{r_low:+5.2f} to {r_high:+5.2f}]"
        print(f"{m_name:<40} {len(df):<8} {cpw:<10.1f} {wr_str:<24} {pf:<10.2f} {tot_r:+9.1f}R {r_str:<26} {t_stat:+5.2f}")

        summary_report.append({
            'model': m_name,
            'is_trades': len(m_info['is_trades']),
            'oos_trades': len(df),
            'oos_calls_per_week': round(cpw, 1),
            'oos_win_rate': round(wr_pct, 1),
            'oos_win_rate_ci': [round(wr_low, 1), round(wr_high, 1)],
            'oos_profit_factor': round(pf, 2),
            'oos_net_r': round(tot_r, 1),
            'oos_expectancy_r': round(mean_r, 3),
            'oos_expectancy_ci': [round(r_low, 3), round(r_high, 3)],
            'oos_t_stat': round(t_stat, 2)
        })

    print("=" * 125)

    with open('data/engine1_oos_validation_results.json', 'w') as f:
        json.dump(summary_report, f, indent=2)

if __name__ == '__main__':
    run_rigorous_validation()
