"""
scripts/test_github_strategies.py
Direct implementation and backtest of the Top GitHub Swing Trading Strategies:
1. Kristjan Qullamaggie Momentum Swing (EP / High Tight Flag / 10 EMA trail / Partial profit on Day 3-5)
2. Larry Connors RSI-2 Mean Reversion (Close > 200 SMA, RSI2 < 5, Exit on Close > 5 SMA)
3. Volatility Squeeze (Bollinger Bands inside Keltner Channels breakout)
"""

import os
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
FILTERED_FILE = "data/universe_filtered.json"

def calculate_rsi(series, period=2):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def run_github_benchmarks():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    results_qullamaggie = []
    results_connors_rsi2 = []
    results_vol_squeeze = []

    for sym in symbols[:400]:
        p = os.path.join(OHLCV_3Y_DIR, f"{sym}.json")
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

        # Moving Averages
        sma5 = pd.Series(closes).rolling(5).mean().values
        ema10 = pd.Series(closes).ewm(span=10).mean().values
        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        sma200 = pd.Series(closes).rolling(200).mean().values
        vol_ma20 = pd.Series(volumes).rolling(20).mean().values

        # ATR 14
        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        # RSI 2
        rsi2 = calculate_rsi(closes, period=2)

        # Bollinger Bands & Keltner Channels for Squeeze
        bb_mid = pd.Series(closes).rolling(20).mean().values
        bb_std = pd.Series(closes).rolling(20).std().values
        bb_upper = bb_mid + 2.0 * bb_std
        bb_lower = bb_mid - 2.0 * bb_std
        kc_upper = bb_mid + 1.5 * atr14
        kc_lower = bb_mid - 1.5 * atr14
        is_squeeze = (bb_lower > kc_lower) & (bb_upper < kc_upper)

        for i in range(200, len(closes) - 25):
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            entry_price = closes[i]

            # ========================================================
            # 1. GITHUB STRATEGY: LARRY CONNORS RSI-2
            # Setup: Price > SMA 200, RSI(2) < 5
            # Exit: Close > SMA 5 or max 7 days hold
            # Stop Loss: 2.5 * ATR (or 5%)
            # ========================================================
            if not np.isnan(sma200[i]) and closes[i] > sma200[i] and not np.isnan(rsi2[i]) and rsi2[i] < 5.0:
                sl_connors = entry_price - 2.5 * curr_atr
                risk_c = entry_price - sl_connors
                ret_c = 0.0
                r_c = 0.0
                hit_c = False
                for d in range(1, 8):
                    # Check SL
                    if lows[i+d] <= sl_connors:
                        ret_c = (sl_connors - entry_price) / entry_price
                        r_c = -1.0
                        hit_c = True
                        break
                    # Exit condition: Close > SMA 5
                    if not np.isnan(sma5[i+d]) and closes[i+d] > sma5[i+d]:
                        ret_c = (closes[i+d] - entry_price) / entry_price
                        r_c = ret_c / (risk_c / entry_price)
                        hit_c = True
                        break
                if not hit_c:
                    ret_c = (closes[i+7] - entry_price) / entry_price
                    r_c = ret_c / (risk_c / entry_price)

                results_connors_rsi2.append({'ret': ret_c, 'r': r_c, 'win': 1 if r_c > 0 else 0})

            # ========================================================
            # 2. GITHUB STRATEGY: KRISTJAN QULLAMAGGIE MOMENTUM SWING
            # Setup:
            # - Strong Uptrend: Price > EMA 10 > EMA 20 > EMA 50
            # - High Relative Momentum (gain > 20% in last 40 days)
            # - Consolidation breakout: Close > 10-day High + Volume > 1.3x MA
            # Trade Management:
            # - Take 1/3 to 1/2 profit at Day 3-5 (or +6% to +8%)
            # - Move SL to breakeven
            # - Trail runner with 10 EMA (exit on close < 10 EMA)
            # ========================================================
            if closes[i] > ema10[i] and ema10[i] > ema20[i] and ema20[i] > ema50[i]:
                past_40d_gain = (closes[i] - closes[i-40]) / closes[i-40]
                if past_40d_gain >= 0.20:
                    is_breakout_10d = closes[i] > np.max(highs[i-10:i])
                    vol_spike = volumes[i] > 1.3 * vol_ma20[i] if not np.isnan(vol_ma20[i]) else False

                    if is_breakout_10d and vol_spike:
                        # Qullamaggie Stop = Low of Entry Day (or Low of last 3 days)
                        sl_qm = np.min(lows[i-2:i+1]) * 0.995
                        risk_qm = entry_price - sl_qm
                        risk_pct = risk_qm / entry_price
                        if 0.015 <= risk_pct <= 0.06:
                            # Forward simulate Qullamaggie rule
                            curr_sl = sl_qm
                            partial_booked = False
                            p1_ret = 0.0
                            runner_ret = 0.0
                            finished = False

                            for d in range(1, 25):
                                # Day 3-5: If up > 1.5R, book 1/2 and move SL to BE
                                if d >= 3 and highs[i+d] >= entry_price + 1.5 * risk_qm and not partial_booked:
                                    partial_booked = True
                                    p1_ret = (highs[i+d] - entry_price) / entry_price
                                    curr_sl = max(curr_sl, entry_price) # Move to breakeven

                                # Check Stop Loss
                                if lows[i+d] <= curr_sl:
                                    loss_ret = (curr_sl - entry_price) / entry_price
                                    if partial_booked:
                                        total_ret = 0.5 * p1_ret + 0.5 * loss_ret
                                        r_tot = total_ret / risk_pct
                                    else:
                                        total_ret = loss_ret
                                        r_tot = -1.0
                                    results_qullamaggie.append({'ret': total_ret, 'r': r_tot, 'win': 1 if r_tot > 0 else 0})
                                    finished = True
                                    break

                                # Runner Exit: Daily Close < 10 EMA after day 5
                                if d >= 5 and partial_booked and closes[i+d] < ema10[i+d]:
                                    runner_ret = (closes[i+d] - entry_price) / entry_price
                                    total_ret = 0.5 * p1_ret + 0.5 * runner_ret
                                    r_tot = total_ret / risk_pct
                                    results_qullamaggie.append({'ret': total_ret, 'r': r_tot, 'win': 1 if r_tot > 0 else 0})
                                    finished = True
                                    break

                            if not finished:
                                final_ret = (closes[i+24] - entry_price) / entry_price
                                if partial_booked:
                                    total_ret = 0.5 * p1_ret + 0.5 * final_ret
                                else:
                                    total_ret = final_ret
                                r_tot = total_ret / risk_pct
                                results_qullamaggie.append({'ret': total_ret, 'r': r_tot, 'win': 1 if r_tot > 0 else 0})

            # ========================================================
            # 3. GITHUB STRATEGY: VOLATILITY SQUEEZE BREAKOUT (TTM Squeeze)
            # Setup: Squeeze in prior 5 days, now Bollinger Bands firing OUTSIDE Keltner Channel
            # Direction: Close > EMA 20, Momentum positive
            # Target: 2.0 * ATR, Stop: 1.5 * ATR
            # ========================================================
            if any(is_squeeze[i-5:i]) and not is_squeeze[i] and closes[i] > ema20[i] and closes[i] > opens[i]:
                sl_sq = entry_price - 1.5 * curr_atr
                target_sq = entry_price + 2.5 * curr_atr
                risk_sq = entry_price - sl_sq
                ret_sq = 0.0
                r_sq = 0.0
                hit_sq = False

                for d in range(1, 15):
                    if lows[i+d] <= sl_sq:
                        ret_sq = (sl_sq - entry_price) / entry_price
                        r_sq = -1.0
                        hit_sq = True
                        break
                    if highs[i+d] >= target_sq:
                        ret_sq = (target_sq - entry_price) / entry_price
                        r_sq = 1.67
                        hit_sq = True
                        break
                if not hit_sq:
                    ret_sq = (closes[i+14] - entry_price) / entry_price
                    r_sq = ret_sq / (risk_sq / entry_price)

                results_vol_squeeze.append({'ret': ret_sq, 'r': r_sq, 'win': 1 if r_sq > 0 else 0})

    # Summary
    print("="*95)
    print("      BENCHMARK RESULTS: TOP GITHUB SWING TRADING STRATEGIES (3 YEARS)     ")
    print("="*95)
    print(f"{'Strategy Name':<35} {'Trades':<8} {'Win Rate':<10} {'Profit Factor':<15} {'Total Edge':<12} {'Avg Win %':<12} {'Avg Loss %'}")
    print("-" * 95)

    all_strats = [
        ("Larry Connors RSI-2 Mean Reversion", results_connors_rsi2),
        ("Qullamaggie Momentum Swing", results_qullamaggie),
        ("TTM Volatility Squeeze Breakout", results_vol_squeeze)
    ]

    for name, data in all_strats:
        if not data:
            continue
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
        print(f"{name:<35} {len(df):<8} {wr:<9.1f}% {pf:<15.2f} {total_r:+9.1f}R {avg_w:+10.2f}% {avg_l:10.2f}%")
    print("="*95)

if __name__ == '__main__':
    run_github_benchmarks()
