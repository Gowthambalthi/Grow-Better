"""
scripts/test_strict_gb_all_stocks.py
Test Strict GB Strategy across ALL 1,006 STOCKS in the entire universe:
Goal: Calibrate to 4 to 5 HIGH-CONVICTION calls per week (~200-250 trades/year).

Strict Rules Evaluated:
1. Engine Threshold: engineRate >= 8 or 9 (Very Strong setups only)
2. Institutional Volume: volRatio >= 1.5x (Volume Surge)
3. Relative Strength: stock outperforming NIFTY by >= 5% in past 20 days
4. Market Regime: Nifty > 50 EMA (marketBull == True)
5. Weekly Confirmation: Weekly Close > Weekly 20 EMA
6. No Trap: RSI < 78, distance to EMA20 < 8%, ADX >= 20
7. Execution: Book 50% at +8%, move SL to Breakeven, trail runner with 20 EMA
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from datetime import datetime
from scripts.backtest_user_gb_strategy import calculate_rsi, calculate_dmi_adx
from scripts.institutional_nse_backtester import calculate_nse_charges

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def run_strict_study():
    print("=" * 115)
    print("      TESTING STRICT 'GB' STRATEGY ACROSS ALL 1,006 STOCKS (CALIBRATING TO 4-5 CALLS/WEEK)      ")
    print("=" * 115, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Load Nifty for RS and Market Regime
    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_close_map = {n_dates[k]: n_closes[k] for k in range(len(n_dates))}
    nifty_bull_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}

    # Test 3 Tiers of Strictness:
    # Tier A: engineRate >= 7, volRatio >= 1.3, RS >= 3% (Moderate)
    # Tier B: engineRate >= 8, volRatio >= 1.5, RS >= 5% (Target: ~4-5 calls/week)
    # Tier C: engineRate >= 9, volRatio >= 1.75, RS >= 8% (Ultra Strict)
    tiers = {
        'Tier_A_Moderate': {'min_eng': 7, 'min_vol': 1.3, 'min_rs': 3.0, 'trades': []},
        'Tier_B_Target_4_5_calls_wk': {'min_eng': 8, 'min_vol': 1.5, 'min_rs': 5.0, 'trades': []},
        'Tier_C_Ultra_Strict': {'min_eng': 9, 'min_vol': 1.75, 'min_rs': 8.0, 'trades': []}
    }

    scanned_count = 0
    valid_count = 0

    for sym in symbols:
        p = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p):
            continue
        scanned_count += 1
        try:
            with open(p) as f:
                candles = json.load(f).get('candles', [])
        except:
            continue
        if len(candles) < 260:
            continue
        valid_count += 1

        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        volumes = np.array([float(c[5]) for c in candles])

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        rsi14 = calculate_rsi(closes, period=14)

        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        plus_di, minus_di, adx14 = calculate_dmi_adx(highs, lows, closes, length=14)
        avgVol = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol + 1e-9)

        support30 = pd.Series(lows).rolling(30).min().values
        resistance30 = pd.Series(highs).rolling(30).max().values

        # Candlestick patterns
        body = abs(closes - opens)
        upperWick = highs - np.maximum(opens, closes)
        lowerWick = np.minimum(opens, closes) - lows
        cRange = highs - lows

        hammer = (cRange > 0) & (lowerWick > body * 2) & (upperWick < body * 0.5)
        bullEngulf = np.zeros(len(closes), dtype=bool)
        for k in range(1, len(closes)):
            bullEngulf[k] = (closes[k] > opens[k]) and (closes[k-1] < opens[k-1]) and (opens[k] <= closes[k-1]) and (closes[k] >= opens[k-1])

        morningStar = np.zeros(len(closes), dtype=bool)
        for k in range(2, len(closes)):
            morningStar[k] = (closes[k-2] < opens[k-2]) and (body[k-1] < body[k-2]) and (closes[k] > opens[k]) and (closes[k] > opens[k-2] + body[k-2]/2)

        doji = (cRange > 0) & (body <= cRange * 0.10)
        marubozu = (cRange > 0) & (body >= cRange * 0.95)
        insideBar = np.zeros(len(closes), dtype=bool)
        for k in range(1, len(closes)):
            insideBar[k] = (highs[k] < highs[k-1]) and (lows[k] > lows[k-1]) and (body[k] < body[k-1] * 0.7)

        candleRating = np.full(len(closes), 5)
        for k in range(len(closes)):
            if marubozu[k] or morningStar[k]:
                candleRating[k] = 10
            elif hammer[k]:
                candleRating[k] = 9
            elif bullEngulf[k]:
                candleRating[k] = 8
            elif insideBar[k]:
                candleRating[k] = 6
            elif doji[k]:
                candleRating[k] = 4

        # Weekly Resample
        df_sym = pd.DataFrame({'date': pd.to_datetime(dates), 'c': closes})
        df_sym.set_index('date', inplace=True)
        w_df = df_sym.resample('W-FRI').agg({'c': 'last'}).dropna()
        w_ema20 = w_df['c'].ewm(span=20).mean()
        w_rsi = pd.Series(calculate_rsi(w_df['c'].values, 14), index=w_df.index)
        df_sym['weekly_close'] = w_df['c'].reindex(df_sym.index, method='ffill')
        df_sym['weekly_ema20'] = w_ema20.reindex(df_sym.index, method='ffill')
        df_sym['weekly_rsi'] = w_rsi.reindex(df_sym.index, method='ffill')

        weeklyClose = df_sym['weekly_close'].values
        weeklyEMA20 = df_sym['weekly_ema20'].values
        weeklyRSI = df_sym['weekly_rsi'].values
        weeklyBull = (weeklyClose > weeklyEMA20) & (weeklyRSI > 50)

        # Iterate bars
        last_exit = {tier_name: -10 for tier_name in tiers}

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # Market Regime Filter (Nifty > 50 EMA)
            if not nifty_bull_map.get(c_date, True):
                continue

            bullishAlign = (ema20[i] > ema50[i]) and (ema50[i] > ema200[i])
            strongTrend = (curr_c > ema50[i]) and bullishAlign
            nearSupp = abs(curr_c - support30[i]) < (curr_atr * 1.5)

            # Weekly Rating
            if weeklyClose[i] > weeklyEMA20[i] and weeklyRSI[i] > 55:
                weeklyRating = 5
            elif weeklyClose[i] > weeklyEMA20[i]:
                weeklyRating = 4
            elif weeklyClose[i] > weeklyEMA20[i] * 0.97:
                weeklyRating = 3
            else:
                weeklyRating = 2

            # 5 Engines Calculation
            bScore = (4 if curr_c > resistance30[i] * 1.001 else 0) + (3 if volRatio[i] >= 1.5 else 0) + (2 if adx14[i] >= 20 else 0) + (2 if (rsi14[i] > 55 and rsi14[i] < 80) else 0) + (1 if bullishAlign else 0)
            tScore = (2 if curr_c > ema20[i] else 0) + (2 if ema20[i] > ema50[i] else 0) + (2 if ema50[i] > ema200[i] else 0) + (2 if (rsi14[i] > 55 and rsi14[i] < 75) else 0) + (1 if adx14[i] > 20 else 0) + (1 if bullishAlign else 0) + (1 if weeklyRating >= 4 else 0) + (2 if (ema20[i] > ema20[i-5]) else 0)
            dryVol = (volumes[i] < volumes[i-1]) and (volumes[i-1] < volumes[i-2])
            pScore = (2 if curr_c > ema50[i] else 0) + (2 if curr_c < ema20[i] else 0) + (2 if strongTrend else 0) + (2 if candleRating[i] >= 6 else 0) + (2 if (rsi14[i] > 45 and rsi14[i] < 65) else 0) + (2 if dryVol else 0)
            rScore = (2 if curr_c > ema200[i] * 0.90 else 0) + (3 if nearSupp else 0) + (3 if (hammer[i] or bullEngulf[i] or morningStar[i]) else 0) + (3 if rsi14[i] < 35 else (1 if rsi14[i] < 45 else 0)) + (3 if volRatio[i] > 1.5 else (1 if volRatio[i] > 1.2 else 0))
            baseRange = ((np.max(highs[i-20:i+1]) - np.min(lows[i-20:i+1])) / np.min(lows[i-20:i+1])) * 100
            tightBase = baseRange < 10
            aScore = (3 if tightBase else 0) + (2 if curr_c > ema200[i] else 0) + (2 if ema200[i] > ema200[i-20] else 0) + (2 if weeklyBull[i] else 0) + (1 if volRatio[i] < 1 else 0)

            engineRate = max(bScore, tScore, pScore, rScore, aScore)

            # Strict Trap Filter
            is_trap = (rsi14[i] > 78) or (curr_c > ema20[i] * 1.08) or (volRatio[i] < 0.9) or (adx14[i] < 18)
            if is_trap:
                continue

            # Relative Strength vs NIFTY over past 20 days
            stock_ret_20 = ((curr_c - closes[i-20]) / closes[i-20]) * 100
            n_curr = nifty_close_map.get(c_date, 1.0)
            n_past = nifty_close_map.get(dates[i-20], 1.0)
            nifty_ret_20 = ((n_curr - n_past) / n_past) * 100 if n_past else 0
            relativeStrength = stock_ret_20 - nifty_ret_20

            # Evaluate each Tier
            for t_name, t_cfg in tiers.items():
                if engineRate < t_cfg['min_eng']:
                    continue
                if volRatio[i] < t_cfg['min_vol']:
                    continue
                if relativeStrength < t_cfg['min_rs']:
                    continue
                if not weeklyBull[i]:
                    continue
                if (i - last_exit[t_name]) < 3: # 3-day cooldown
                    continue

                # STRICT ENTRY EXECUTED
                entry_price = curr_c
                # Structural Candle SL = min low of last 3 days
                sl_price = np.min(lows[i-2:i+1]) * 0.995
                risk = entry_price - sl_price
                risk_pct = risk / entry_price
                if risk_pct < 0.015 or risk_pct > 0.055:
                    continue

                # Sizing & Targets
                # Target 1: Book 50% at +8.0%
                # Move SL to Breakeven
                # Runner: Trail with 20 EMA
                curr_sl = sl_price
                p1_booked = False
                p1_price = entry_price * 1.08
                exit_price = 0.0
                exit_date = None
                hold_days = 0

                for d in range(1, 26):
                    hold_days = d
                    curr_idx = i + d
                    if curr_idx >= len(closes):
                        break

                    # Target 1 (+8%)
                    if highs[curr_idx] >= entry_price * 1.08 and not p1_booked:
                        p1_booked = True
                        curr_sl = max(curr_sl, entry_price) # Move to BE!

                    # Stop Loss
                    if lows[curr_idx] <= curr_sl:
                        exit_price = curr_sl
                        exit_date = dates[curr_idx]
                        last_exit[t_name] = curr_idx
                        break

                    # Trail runner with 20 EMA after day 5
                    if d >= 5 and p1_booked and closes[curr_idx] < ema20[curr_idx]:
                        exit_price = closes[curr_idx]
                        exit_date = dates[curr_idx]
                        last_exit[t_name] = curr_idx
                        break

                if exit_price == 0.0:
                    exit_price = closes[min(i + 25, len(closes) - 1)]
                    exit_date = dates[min(i + 25, len(closes) - 1)]
                    last_exit[t_name] = min(i + 25, len(closes) - 1)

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
                net_ret_pct = (net_pnl / buy_val) * 100

                t_cfg['trades'].append({
                    'symbol': sym,
                    'date': c_date,
                    'exit_date': exit_date,
                    'entry_p': entry_price,
                    'exit_p': exit_price,
                    'net_pnl': net_pnl,
                    'net_r': net_r,
                    'net_ret': net_ret_pct,
                    'win': 1 if net_pnl > 0 else 0,
                    'p1_booked': p1_booked,
                    'days': hold_days
                })

    print(f"Scanned {scanned_count} stocks, {valid_count} met 3-year history thresholds.\n")

    # Output Summary Table
    print("=" * 115)
    print("                 STRICT 'GB' CALIBRATION RESULTS ACROSS ALL 1,006 STOCKS (3-YEAR AUDIT)                 ")
    print("=" * 115)
    print(f"{'Tier Name':<28} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'Profit Factor':<15} {'Total Edge':<12} {'Avg Win %':<12} {'Avg Loser %'}")
    print("-" * 115)

    num_weeks_3y = 150.0  # Approx 150 trading weeks in 3 years

    for t_name, t_cfg in tiers.items():
        tr_list = t_cfg['trades']
        if not tr_list:
            continue
        df = pd.DataFrame(tr_list)
        wins = df[df['net_r'] > 0]
        losses = df[df['net_r'] <= 0]
        wr = (len(wins) / len(df)) * 100
        gross_w = wins['net_r'].sum()
        gross_l = abs(losses['net_r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['net_r'].sum()
        calls_per_week = len(df) / num_weeks_3y
        avg_w = wins['net_ret'].mean()
        avg_l = losses['net_ret'].mean()
        p1_rate = (df['p1_booked'].sum() / len(df)) * 100

        print(f"{t_name:<28} {len(df):<8} {calls_per_week:<9.1f}  {wr:<9.1f}% {pf:<15.2f} {tot_r:+9.1f}R {avg_w:+10.2f}% {avg_l:10.2f}%")

    print("=" * 115)

    # Save to JSON
    with open('data/strict_gb_calibration_results.json', 'w') as f:
        json.dump({k: v['trades'] for k, v in tiers.items()}, f, indent=2)

if __name__ == '__main__':
    run_strict_study()
