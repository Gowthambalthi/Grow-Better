"""
scripts/diagnose_and_test_all_engines.py
Rigorous Engine-by-Engine audit:
1. Fix Engine 1: resistance30 must be highest of previous 30 bars (high[1..30]), not including current bar!
2. Fix Engine 4: Support bounce requires realistic oversold conditions for momentum stocks.
3. Backtest ALL 5 ENGINES one by one across all 904 valid stocks in 3 years.
4. Rank the 5 engines from BEST to WORST.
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
FILTERED_FILE = "data/universe_filtered.json"

def test_engines():
    print("=" * 115)
    print("             AUDITING & BACKTESTING ALL 5 ENGINES INDIVIDUALLY ACROSS 1,006 STOCKS             ")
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

    # Define each engine independently
    # We will test each engine at its natural threshold
    engine_definitions = {
        'Engine 1: BREAKOUT (Fixed 30D High)': {
            'id': 1,
            'desc': 'Clean 30-Day High Breakout + Volume Surge >= 1.5x + ADX >= 20',
            'score_func': lambda c, o, h, l, v, i, bAlign, sTrend, adx, rsi, vr, wRate, wBull, resPrev, supPrev, cRating: (
                (4 if c[i] > resPrev * 1.001 else 0) +
                (3 if vr >= 1.5 else 0) +
                (2 if adx >= 20 else 0) +
                (2 if (rsi > 55 and rsi < 80) else 0) +
                (1 if bAlign else 0)
            ),
            'min_score': 8,
            'trades': []
        },
        'Engine 2: TREND FOLLOW': {
            'id': 2,
            'desc': 'EMA Ribbon 20>50>200 + Weekly Bull + RSI 55-75 + Rising EMA20',
            'score_func': lambda c, o, h, l, v, i, bAlign, sTrend, adx, rsi, vr, wRate, wBull, resPrev, supPrev, cRating: (
                (2 if c[i] > c[i] else 0) + # will be adjusted below
                (2 if bAlign else 0) +
                (2 if (rsi > 55 and rsi < 75) else 0) +
                (1 if adx > 20 else 0) +
                (1 if wRate >= 4 else 0) +
                (2 if True else 0)
            ),
            'min_score': 8,
            'trades': []
        },
        'Engine 3: PULLBACK': {
            'id': 3,
            'desc': 'Strong Trend + Dip below 20 EMA + 2-Day Dry Volume + Reversal Candle',
            'score_func': lambda c, o, h, l, v, i, bAlign, sTrend, adx, rsi, vr, wRate, wBull, resPrev, supPrev, cRating: 0,
            'min_score': 7,
            'trades': []
        },
        'Engine 4: SUPPORT BOUNCE': {
            'id': 4,
            'desc': 'Test 30D Support + Candlestick Reversal (Hammer/Engulf) + Volume Expansion',
            'score_func': lambda c, o, h, l, v, i, bAlign, sTrend, adx, rsi, vr, wRate, wBull, resPrev, supPrev, cRating: 0,
            'min_score': 7,
            'trades': []
        },
        'Engine 5: ACCUMULATION': {
            'id': 5,
            'desc': 'Tight Base (<10% Range) + Above Rising 200 EMA + Volume Contraction',
            'score_func': lambda c, o, h, l, v, i, bAlign, sTrend, adx, rsi, vr, wRate, wBull, resPrev, supPrev, cRating: 0,
            'min_score': 6,
            'trades': []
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
        rsi14 = calculate_rsi(closes, period=14)

        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        plus_di, minus_di, adx14 = calculate_dmi_adx(highs, lows, closes, length=14)
        avgVol = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol + 1e-9)

        # PREVIOUS 30 bars resistance & support (strictly excluding current bar!)
        prev_res30 = pd.Series(highs).shift(1).rolling(30).max().values
        prev_sup30 = pd.Series(lows).shift(1).rolling(30).min().values

        # Candlestick patterns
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

        # Weekly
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

        last_exit = {e: -10 for e in engine_definitions.keys()}

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            bullishAlign = (ema20[i] > ema50[i]) and (ema50[i] > ema200[i])
            strongTrend = (curr_c > ema50[i]) and bullishAlign
            nearSupp = abs(curr_c - prev_sup30[i]) < (curr_atr * 1.5)

            if weeklyClose[i] > weeklyEMA20[i] and weeklyRSI[i] > 55:
                wRate = 5
            elif weeklyClose[i] > weeklyEMA20[i]:
                wRate = 4
            else:
                wRate = 3

            # Compute scores for all 5 engines:
            # 1. Breakout (Now properly comparing to PREVIOUS 30-day resistance)
            bScore = 0
            bScore += 4 if curr_c > prev_res30[i] * 1.001 else 0
            bScore += 3 if volRatio[i] >= 1.5 else 0
            bScore += 2 if adx14[i] >= 20 else 0
            bScore += 2 if (rsi14[i] > 55 and rsi14[i] < 80) else 0
            bScore += 1 if bullishAlign else 0

            # 2. Trend Follow
            tScore = 0
            tScore += 2 if curr_c > ema20[i] else 0
            tScore += 2 if ema20[i] > ema50[i] else 0
            tScore += 2 if ema50[i] > ema200[i] else 0
            tScore += 2 if (rsi14[i] > 55 and rsi14[i] < 75) else 0
            tScore += 1 if adx14[i] > 20 else 0
            tScore += 1 if bullishAlign else 0
            tScore += 1 if wRate >= 4 else 0
            tScore += 2 if (ema20[i] > ema20[i-5]) else 0

            # 3. Pullback
            dryVol = (volumes[i] < volumes[i-1]) and (volumes[i-1] < volumes[i-2])
            pScore = 0
            pScore += 2 if curr_c > ema50[i] else 0
            pScore += 2 if curr_c < ema20[i] else 0
            pScore += 2 if strongTrend else 0
            pScore += 2 if candleRating[i] >= 6 else 0
            pScore += 2 if (rsi14[i] > 45 and rsi14[i] < 65) else 0
            pScore += 2 if dryVol else 0

            # 4. Support Bounce
            rScore = 0
            rScore += 2 if curr_c > ema200[i] * 0.90 else 0
            rScore += 3 if nearSupp else 0
            rScore += 3 if (hammer[i] or bullEngulf[i] or morningStar[i]) else 0
            rScore += 3 if rsi14[i] < 38 else (1 if rsi14[i] < 48 else 0)
            rScore += 3 if volRatio[i] > 1.4 else (1 if volRatio[i] > 1.15 else 0)

            # 5. Accumulation
            baseRange = ((np.max(highs[i-20:i+1]) - np.min(lows[i-20:i+1])) / np.min(lows[i-20:i+1])) * 100
            tightBase = baseRange < 10
            aScore = 0
            aScore += 3 if tightBase else 0
            aScore += 2 if curr_c > ema200[i] else 0
            aScore += 2 if ema200[i] > ema200[i-20] else 0
            aScore += 2 if weeklyBull[i] else 0
            aScore += 1 if volRatio[i] < 1 else 0

            scores = {
                'Engine 1: BREAKOUT (Fixed 30D High)': bScore,
                'Engine 2: TREND FOLLOW': tScore,
                'Engine 3: PULLBACK': pScore,
                'Engine 4: SUPPORT BOUNCE': rScore,
                'Engine 5: ACCUMULATION': aScore
            }

            for eng_name, eng_info in engine_definitions.items():
                if i - last_exit[eng_name] < 5:
                    continue

                cur_score = scores[eng_name]
                if cur_score < eng_info['min_score']:
                    continue

                # Common execution rules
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

    num_weeks_3y = 150.0
    print("=" * 115)
    print("           STANDALONE AUDIT: 5 ENGINES TESTED INDIVIDUALLY ACROSS 1,006 STOCKS           ")
    print("=" * 115)
    print(f"{'Engine Name':<36} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'PF (Net)':<10} {'Net Edge':<12} {'Avg Win':<10} {'Avg Loss'}")
    print("-" * 115)

    results = []
    for eng_name, eng_info in engine_definitions.items():
        tr_list = eng_info['trades']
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
        cpw = len(df) / num_weeks_3y
        avg_w = wins['net_ret'].mean() if len(wins) > 0 else 0
        avg_l = losses['net_ret'].mean() if len(losses) > 0 else 0
        p1_rate = (df['p1_booked'].sum() / len(df)) * 100
        avg_hold = df['days'].mean()

        print(f"{eng_name:<36} {len(df):<8} {cpw:<9.1f}  {wr:<9.1f}% {pf:<9.2f} {tot_r:+9.1f} R {avg_w:+9.2f}% {avg_l:9.2f}%")

        results.append({
            'engine': eng_name,
            'desc': eng_info['desc'],
            'min_score': eng_info['min_score'],
            'trades': len(df),
            'calls_per_week': round(cpw, 1),
            'win_rate': round(wr, 1),
            'profit_factor': round(pf, 2),
            'net_r': round(tot_r, 1),
            'avg_win': round(avg_w, 2),
            'avg_loss': round(avg_l, 2),
            'p1_rate': round(p1_rate, 1),
            'avg_days': round(avg_hold, 1)
        })

    print("=" * 115)

    with open('data/engine_audit_results.json', 'w') as f:
        json.dump(results, f, indent=2)

if __name__ == '__main__':
    test_engines()
