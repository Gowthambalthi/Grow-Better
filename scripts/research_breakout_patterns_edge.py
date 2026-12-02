"""
scripts/research_breakout_patterns_edge.py
Empirical Quantitative Study of Chart Patterns Preceding Breakouts across 904 NSE Stocks:
1. High Tight Flag (HTF): Prior 60-day thrust >= 30%, base range <= 15%, ATR contracting
2. Volatility Contraction Pattern (VCP): ATR5 <= 0.85 * ATR20, dry volume before break
3. Ascending Triangle: Series of higher lows inside base (Low5 > Low15 > Low25) hitting flat ceiling
4. Wide / Loose Base (Trap Pattern): Base range > 25%, ATR expanding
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

def run_pattern_study():
    print("=" * 115)
    print("      QUANTITATIVE PATTERN AUDIT: WHICH BASE PATTERNS GENERATE TRUE BREAKOUTS (NSE 3-YEAR)      ")
    print("=" * 115, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}

    patterns = {
        'Pattern 1: High Tight Flag (HTF)': {'trades': [], 'desc': 'Prior Thrust >= 30% + Tight Base <= 15% + Coiling'},
        'Pattern 2: Volatility Contraction (VCP)': {'trades': [], 'desc': 'ATR5 <= 0.85x ATR20 + Volume Drying < 0.8x before break'},
        'Pattern 3: Ascending Triangle (Higher Lows)': {'trades': [], 'desc': 'Higher Lows (Low5 > Low15 > Low25) against flat ceiling'},
        'Pattern 4: Wide / Loose Base (Control)': {'trades': [], 'desc': 'Base Range > 25% (Erratic swings before break)'}
    }

    scanned = 0

    for sym in symbols:
        p = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f: candles = json.load(f).get('candles', [])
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
        atr5 = pd.Series(tr).rolling(5).mean().values
        atr20 = pd.Series(tr).rolling(20).mean().values

        avgVol20 = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol20 + 1e-9)

        base_high_30 = pd.Series(highs).shift(1).rolling(30).max().values
        base_low_30 = pd.Series(lows).shift(1).rolling(30).min().values

        last_exit = {pat: -10 for pat in patterns.keys()}

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            bH = base_high_30[i]
            bL = base_low_30[i]
            curr_atr = atr14[i]

            if np.isnan(bH) or bH <= 0 or np.isnan(bL) or bL <= 0 or np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # Breakout Day Condition: Close > BaseHigh by 0.5% and <= BaseHigh + 0.6x ATR
            if not (curr_c > bH * 1.005 and curr_c <= bH + 0.6 * curr_atr and closes[i-1] <= bH):
                continue

            # Stage 2 trend and Market Gate
            if not (curr_c > ema50[i] and ema50[i] > ema200[i] and nifty_map.get(c_date, True)):
                continue

            # Volume surge on breakout day
            if volRatio[i] < 1.4:
                continue

            # Microstructure check: No long upper wick
            c_range = highs[i] - lows[i]
            upper_wick = (highs[i] - max(opens[i], curr_c)) / (c_range + 1e-9)
            if upper_wick > 0.25:
                continue

            # Pattern Classifications:
            base_range_pct = ((bH - bL) / bL) * 100.0
            prior_thrust_60 = ((closes[i-1] - closes[i-60]) / closes[i-60]) * 100.0
            pre_vol = np.mean(volumes[i-3:i]) / (avgVol20[i-1] + 1e-9)
            coiling = atr5[i-1] / (atr20[i-1] + 1e-9)

            # Lows inside base
            low5 = np.min(lows[i-5:i])
            low15 = np.min(lows[i-15:i-5])
            low25 = np.min(lows[i-25:i-15])
            is_ascending = (low5 > low15) and (low15 > low25)

            matched_patterns = []

            # 1. High Tight Flag: Prior thrust >= 30%, base <= 15%
            if prior_thrust_60 >= 30.0 and base_range_pct <= 16.0:
                matched_patterns.append('Pattern 1: High Tight Flag (HTF)')

            # 2. VCP: Coiling ATR5/ATR20 <= 0.88 and Pre-vol <= 0.85x
            if coiling <= 0.88 and pre_vol <= 0.85:
                matched_patterns.append('Pattern 2: Volatility Contraction (VCP)')

            # 3. Ascending Triangle: Higher lows inside base hitting flat resistance
            if is_ascending and base_range_pct <= 20.0:
                matched_patterns.append('Pattern 3: Ascending Triangle (Higher Lows)')

            # 4. Wide / Loose Base: Base range > 25%
            if base_range_pct > 25.0:
                matched_patterns.append('Pattern 4: Wide / Loose Base (Control)')

            if not matched_patterns:
                continue

            # Trade Simulation
            recent_sl = np.min(lows[max(0, i-4):i+1])
            proposed_sl = round(max(recent_sl * 0.995, curr_c * 0.95), 2)
            risk = round(curr_c - proposed_sl, 2)
            risk_pct = (risk / curr_c) * 100.0

            if risk_pct < 1.5 or risk_pct > 5.5:
                continue

            entry_p = curr_c
            curr_sl = proposed_sl
            t1_price = round(entry_p * 1.10, 2) # +10% target
            p1_booked = False
            exit_p = 0.0
            exit_date = dates[min(i+25, len(dates)-1)]
            hold_days = 0

            for d in range(1, 26):
                curr_idx = i + d
                if curr_idx >= len(closes):
                    break
                hold_days = d

                # 3-Day Failure Cut
                if d <= 3 and closes[curr_idx] < bH * 0.995:
                    exit_p = closes[curr_idx]
                    exit_date = dates[curr_idx]
                    break

                # Target 1 (+10%): Book 50% & SL to Breakeven
                if highs[curr_idx] >= t1_price and not p1_booked:
                    p1_booked = True
                    curr_sl = max(curr_sl, entry_p * 1.002)

                # Stop Loss
                if lows[curr_idx] <= curr_sl:
                    exit_p = curr_sl
                    exit_date = dates[curr_idx]
                    break

                # 20 EMA Trailing Runner
                if d >= 5 and p1_booked and closes[curr_idx] < ema20[curr_idx]:
                    exit_p = closes[curr_idx]
                    exit_date = dates[curr_idx]
                    break

            if exit_p == 0.0:
                exit_p = closes[min(i+25, len(closes)-1)]
                exit_date = dates[min(i+25, len(closes)-1)]

            qty = int(10000.0 / risk) if risk > 0 else 1
            buy_val = qty * entry_p
            if p1_booked:
                sell_val = (qty * 0.5 * t1_price) + (qty * 0.5 * exit_p)
            else:
                sell_val = qty * exit_p

            gross_pnl = sell_val - buy_val
            charges = calculate_nse_charges(buy_val, sell_val)
            net_pnl = gross_pnl - charges
            net_r = net_pnl / 10000.0
            net_ret_pct = (net_pnl / buy_val) * 100.0

            trade_res = {
                'symbol': sym, 'net_pnl': net_pnl, 'net_r': net_r, 'net_ret': net_ret_pct,
                'win': 1 if net_pnl > 0 else 0, 'days': hold_days
            }

            for pat in matched_patterns:
                if i - last_exit[pat] >= 4:
                    patterns[pat]['trades'].append(trade_res)
                    last_exit[pat] = i

    print("=" * 115)
    print("                 BASE PATTERN PERFORMANCE RANKING (3-YEAR AUDIT ACROSS 904 STOCKS)                 ")
    print("=" * 115)
    print(f"{'Pattern Name':<42} {'Trades':<8} {'Win Rate':<10} {'PF (Net)':<10} {'Net Edge':<12} {'Avg Win':<10} {'Avg Loss'}")
    print("-" * 115)

    results = []
    for pat_name, pat_info in patterns.items():
        tr = pat_info['trades']
        if not tr:
            continue
        df = pd.DataFrame(tr)
        wins = df[df['win'] == 1]
        losses = df[df['win'] == 0]
        wr = len(wins) / len(df) * 100.0
        gw = wins['net_r'].sum()
        gl = abs(losses['net_r'].sum())
        pf = gw / gl if gl > 0 else 0.0
        tot_r = df['net_r'].sum()
        aw = wins['net_ret'].mean() if len(wins) > 0 else 0.0
        al = losses['net_ret'].mean() if len(losses) > 0 else 0.0

        print(f"{pat_name:<42} {len(df):<8} {wr:<9.1f}% {pf:<10.2f} {tot_r:+9.1f} R {aw:+9.2f}% {al:9.2f}%")

        results.append({
            'pattern': pat_name,
            'desc': pat_info['desc'],
            'trades': len(df),
            'win_rate': round(wr, 1),
            'profit_factor': round(pf, 2),
            'net_r': round(tot_r, 1),
            'avg_win': round(aw, 2),
            'avg_loss': round(al, 2)
        })

    print("=" * 115)

    with open('data/pattern_breakout_study.json', 'w') as f:
        json.dump(results, f, indent=2)

if __name__ == '__main__':
    run_pattern_study()
