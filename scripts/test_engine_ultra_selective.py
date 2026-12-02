"""
scripts/test_engine_ultra_selective.py
Test each engine at its highest conviction level (Target: ~1 call/week per engine)
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from scripts.backtest_user_gb_strategy import calculate_rsi, calculate_dmi_adx
from scripts.institutional_nse_backtester import calculate_nse_charges

OHLCV_3Y_DIR = "data/ohlcv_3y"
FILTERED_FILE = "data/universe_filtered.json"

def run_ultra():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}
    nifty_close_map = {n_dates[k]: n_closes[k] for k in range(len(n_dates))}

    ultra_engines = {
        'Engine 1: BREAKOUT': {
            'check': lambda b, t, p, r, a, v, rs, bull: b >= 10 and v >= 1.75 and rs >= 7.0 and bull,
            'trades': []
        },
        'Engine 2: TREND FOLLOW': {
            'check': lambda b, t, p, r, a, v, rs, bull: t >= 11 and v >= 1.6 and rs >= 7.0 and bull,
            'trades': []
        },
        'Engine 3: PULLBACK': {
            'check': lambda b, t, p, r, a, v, rs, bull: p >= 10 and rs >= 7.0 and bull,
            'trades': []
        },
        'Engine 4: SUPPORT BOUNCE': {
            'check': lambda b, t, p, r, a, v, rs, bull: r >= 10 and v >= 1.5 and rs >= 4.0 and bull,
            'trades': []
        },
        'Engine 5: ACCUMULATION': {
            'check': lambda b, t, p, r, a, v, rs, bull: a >= 8 and rs >= 6.0 and bull,
            'trades': []
        }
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
        rsi14 = calculate_rsi(closes, period=14)

        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        plus_di, minus_di, adx14 = calculate_dmi_adx(highs, lows, closes, length=14)
        avgVol = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol + 1e-9)

        prev_res30 = pd.Series(highs).shift(1).rolling(30).max().values
        prev_sup30 = pd.Series(lows).shift(1).rolling(30).min().values

        body = abs(closes - opens)
        upperWick = highs - np.maximum(opens, closes)
        lowerWick = np.minimum(opens, closes) - lows
        cRange = highs - lows

        hammer = (cRange > 0) & (lowerWick > body * 2.0) & (upperWick < body * 0.5)
        bullEngulf = np.zeros(len(closes), dtype=bool)
        for k in range(1, len(closes)):
            bullEngulf[k] = (closes[k] > opens[k]) and (closes[k-1] < opens[k-1]) and (opens[k] <= closes[k-1]) and (closes[k] >= opens[k-1])

        morningStar = np.zeros(len(closes), dtype=bool)
        for k in range(2, len(closes)):
            morningStar[k] = (closes[k-2] < opens[k-2]) and (body[k-1] < body[k-2]) and (closes[k] > opens[k]) and (closes[k] > opens[k-2] + body[k-2] / 2.0)

        candleRating = np.full(len(closes), 5)
        for k in range(len(closes)):
            if morningStar[k]:
                candleRating[k] = 10
            elif hammer[k]:
                candleRating[k] = 9
            elif bullEngulf[k]:
                candleRating[k] = 8

        df_sym = pd.DataFrame({'date': pd.to_datetime(dates), 'c': closes})
        df_sym.set_index('date', inplace=True)
        w_df = df_sym.resample('W-FRI').agg({'c': 'last'}).dropna()
        w_ema20 = w_df['c'].ewm(span=20).mean()
        w_rsi = pd.Series(calculate_rsi(w_df['c'].values, 14), index=w_df.index)

        df_sym['w_c'] = w_df['c'].reindex(df_sym.index, method='ffill')
        df_sym['w_ema'] = w_ema20.reindex(df_sym.index, method='ffill')
        df_sym['w_rsi'] = w_rsi.reindex(df_sym.index, method='ffill')

        weeklyClose = df_sym['w_c'].values
        weeklyEMA20 = df_sym['w_ema'].values
        weeklyRSI = df_sym['w_rsi'].values
        weeklyBull = (weeklyClose > weeklyEMA20) & (weeklyRSI > 50)

        last_exit = {e: -10 for e in ultra_engines.keys()}

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            market_bull = nifty_map.get(c_date, True)

            n_curr = nifty_close_map.get(c_date, 1.0)
            n_prev = nifty_close_map.get(dates[i-20], n_curr)
            nifty_ret_20 = ((n_curr - n_prev) / n_prev) * 100.0 if n_prev > 0 else 0.0
            stock_ret_20 = ((curr_c - closes[i-20]) / closes[i-20]) * 100.0
            relativeStrength = stock_ret_20 - nifty_ret_20

            bullishAlign = (ema20[i] > ema50[i]) and (ema50[i] > ema200[i])
            strongTrend = (curr_c > ema50[i]) and bullishAlign
            nearSupp = abs(curr_c - prev_sup30[i]) < (curr_atr * 1.5)

            if weeklyClose[i] > weeklyEMA20[i] and weeklyRSI[i] > 55:
                wRate = 5
            elif weeklyClose[i] > weeklyEMA20[i]:
                wRate = 4
            else:
                wRate = 3

            bScore = (4 if curr_c > prev_res30[i] * 1.001 else 0) + (3 if volRatio[i] >= 1.5 else 0) + (2 if adx14[i] >= 20 else 0) + (2 if (rsi14[i] > 55 and rsi14[i] < 80) else 0) + (1 if bullishAlign else 0)
            tScore = (2 if curr_c > ema20[i] else 0) + (2 if ema20[i] > ema50[i] else 0) + (2 if ema50[i] > ema200[i] else 0) + (2 if (rsi14[i] > 55 and rsi14[i] < 75) else 0) + (1 if adx14[i] > 20 else 0) + (1 if bullishAlign else 0) + (1 if wRate >= 4 else 0) + (2 if (ema20[i] > ema20[i-5]) else 0)
            dryVol = (volumes[i] < volumes[i-1]) and (volumes[i-1] < volumes[i-2])
            pScore = (2 if curr_c > ema50[i] else 0) + (2 if curr_c < ema20[i] else 0) + (2 if strongTrend else 0) + (2 if candleRating[i] >= 6 else 0) + (2 if (rsi14[i] > 45 and rsi14[i] < 65) else 0) + (2 if dryVol else 0)
            rScore = (2 if curr_c > ema200[i] * 0.90 else 0) + (3 if nearSupp else 0) + (3 if (hammer[i] or bullEngulf[i] or morningStar[i]) else 0) + (3 if rsi14[i] < 38 else (1 if rsi14[i] < 48 else 0)) + (3 if volRatio[i] > 1.4 else (1 if volRatio[i] > 1.15 else 0))
            baseRange = ((np.max(highs[i-20:i+1]) - np.min(lows[i-20:i+1])) / np.min(lows[i-20:i+1])) * 100
            tightBase = baseRange < 10
            aScore = (3 if tightBase else 0) + (2 if curr_c > ema200[i] else 0) + (2 if ema200[i] > ema200[i-20] else 0) + (2 if weeklyBull[i] else 0) + (1 if volRatio[i] < 1 else 0)

            for eng_name, eng_info in ultra_engines.items():
                if i - last_exit[eng_name] < 5:
                    continue

                if not eng_info['check'](bScore, tScore, pScore, rScore, aScore, volRatio[i], relativeStrength, market_bull):
                    continue

                swing_low_3 = np.min(lows[max(0, i-2):i+1])
                proposed_sl = round(max(swing_low_3 * 0.995, curr_c * 0.95), 2)
                risk = round(curr_c - proposed_sl, 2)
                risk_pct = (risk / curr_c) * 100

                if risk_pct < 1.5 or risk_pct > 5.5:
                    continue

                if rsi14[i] > 80 or curr_c > ema20[i] * 1.08:
                    continue

                entry_price = curr_c
                curr_sl = proposed_sl
                p1_price = round(entry_price * 1.08, 2)
                p1_booked = False
                exit_price = 0.0
                exit_date = dates[min(i+25, len(dates)-1)]
                hold_days = 0

                for d in range(1, 26):
                    curr_idx = i + d
                    if curr_idx >= len(closes):
                        break
                    hold_days = d

                    if highs[curr_idx] >= p1_price and not p1_booked:
                        p1_booked = True
                        curr_sl = max(curr_sl, entry_price * 1.002)

                    if lows[curr_idx] <= curr_sl:
                        exit_price = curr_sl
                        exit_date = dates[curr_idx]
                        last_exit[eng_name] = curr_idx
                        break

                    if d >= 5 and p1_booked and closes[curr_idx] < ema20[curr_idx]:
                        exit_price = closes[curr_idx]
                        exit_date = dates[curr_idx]
                        last_exit[eng_name] = curr_idx
                        break

                if exit_price == 0.0:
                    exit_price = closes[min(i+25, len(closes)-1)]
                    exit_date = dates[min(i+25, len(closes)-1)]
                    last_exit[eng_name] = min(i+25, len(closes)-1)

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

                eng_info['trades'].append({
                    'symbol': sym, 'net_pnl': net_pnl, 'net_r': net_r, 'net_ret': net_ret_pct,
                    'win': 1 if net_pnl > 0 else 0, 'days': hold_days
                })

    num_weeks_3y = 150.0
    print("=" * 115)
    print("        ULTRA-SELECTIVE ENGINE PERFORMANCE (TARGET: ~1 CALL/WK PER ENGINE)        ")
    print("=" * 115)
    print(f"{'Engine Name':<26} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'PF (Net)':<10} {'Net Edge':<12} {'Avg Win':<10} {'Avg Loss'}")
    print("-" * 115)

    for eng_name, eng_info in ultra_engines.items():
        tr = eng_info['trades']
        if not tr:
            print(f"{eng_name:<26} {'0':<8} {'0.0':<10} {'N/A':<10} {'N/A':<10} {'0.0 R':<12}")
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
        print(f"{eng_name:<26} {len(df):<8} {cpw:<9.1f}  {wr:<9.1f}% {pf:<9.2f} {tot_r:+9.1f} R {aw:+9.2f}% {al:9.2f}%")
    print("=" * 115)

if __name__ == '__main__':
    run_ultra()
