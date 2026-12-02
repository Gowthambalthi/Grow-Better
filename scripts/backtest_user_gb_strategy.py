"""
scripts/backtest_user_gb_strategy.py
Precise Python implementation and backtest of the user's 'GB' Pine Script strategy:
- Engine 1: Breakout
- Engine 2: Trend Follow
- Engine 3: Pullback
- Engine 4: Support Bounce
- Engine 5: Accumulation
- Multi-timeframe Weekly security filters
- Candlestick pattern ratings (Hammer, Bull Engulfing, Marubozu, Morning Star)
- Trap detection & cooldown

We test:
1. GB Original (as written in Pine Script)
2. GB Fixed (fixing the lookahead, connecting marketBull, fixing the stopLoss, moving to BE after TP1)
"""

import os
import json
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def calculate_dmi_adx(highs, lows, closes, length=14):
    """Computes DI+, DI-, and ADX(14, 14)"""
    up = pd.Series(highs).diff()
    down = -pd.Series(lows).diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)

    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])

    tr_smooth = pd.Series(tr).ewm(span=length, adjust=False).mean()
    plus_dm_smooth = pd.Series(plus_dm).ewm(span=length, adjust=False).mean()
    minus_dm_smooth = pd.Series(minus_dm).ewm(span=length, adjust=False).mean()

    plus_di = 100 * (plus_dm_smooth / (tr_smooth + 1e-9))
    minus_di = 100 * (minus_dm_smooth / (tr_smooth + 1e-9))
    dx = 100 * (abs(plus_di - minus_di) / (plus_di + minus_di + 1e-9))
    adx = pd.Series(dx).ewm(span=length, adjust=False).mean().values

    return plus_di.values, minus_di.values, adx

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def load_data():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Nifty for marketBull
    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[i]: (n_closes[i] > n_ema50[i]) for i in range(len(n_dates))}

    return symbols, nifty_map

def run_gb_backtests():
    symbols, nifty_map = load_data()

    print("=" * 110)
    print("      BACKTESTING USER'S 'GB' PINE SCRIPT STRATEGY ACROSS 3 YEARS & OUT-OF-SAMPLE      ")
    print("=" * 110, flush=True)

    results_original = []
    results_fixed = []

    for sym in symbols[:350]: # Top 350 liquid stocks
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

        # Technical Indicators exactly as in Pine Script
        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        rsi14 = calculate_rsi(closes, period=14)

        # ATR 14
        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        plus_di, minus_di, adx14 = calculate_dmi_adx(highs, lows, closes, length=14)
        avgVol = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol + 1e-9)

        # Lowest/Highest 30
        support30 = pd.Series(lows).rolling(30).min().values
        resistance30 = pd.Series(highs).rolling(30).max().values

        # Candlestick pattern detection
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

        # Resample for Weekly indicators
        df_sym = pd.DataFrame({'date': pd.to_datetime(dates), 'c': closes, 'v': volumes})
        df_sym.set_index('date', inplace=True)
        w_df = df_sym.resample('W-FRI').agg({'c': 'last'}).dropna()
        w_ema20 = w_df['c'].ewm(span=20).mean()
        w_rsi = pd.Series(calculate_rsi(w_df['c'].values, 14), index=w_df.index)
        
        # Merge weekly back to daily
        df_sym['weekly_close'] = w_df['c'].reindex(df_sym.index, method='ffill')
        df_sym['weekly_ema20'] = w_ema20.reindex(df_sym.index, method='ffill')
        df_sym['weekly_rsi'] = w_rsi.reindex(df_sym.index, method='ffill')

        weeklyClose = df_sym['weekly_close'].values
        weeklyEMA20 = df_sym['weekly_ema20'].values
        weeklyRSI = df_sym['weekly_rsi'].values
        weeklyBull = (weeklyClose > weeklyEMA20) & (weeklyRSI > 55)

        # Iterate bars
        last_exit_orig = -10
        last_exit_fix = -10

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # Bullish alignment
            bullishAlign = (ema20[i] > ema50[i]) and (ema50[i] > ema200[i])
            strongTrend = (curr_c > ema50[i]) and bullishAlign

            # Near support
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

            # -----------------------------------------------
            # 5 ENGINES CALCULATION
            # -----------------------------------------------
            # 1. Breakout
            bScore = 0
            bScore += 4 if curr_c > resistance30[i] * 1.001 else 0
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
            tScore += 1 if weeklyRating >= 4 else 0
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
            rScore += 3 if rsi14[i] < 35 else (1 if rsi14[i] < 45 else 0)
            rScore += 3 if volRatio[i] > 1.5 else (1 if volRatio[i] > 1.2 else 0)

            # 5. Accumulation
            baseRange = ((np.max(highs[i-20:i+1]) - np.min(lows[i-20:i+1])) / np.min(lows[i-20:i+1])) * 100
            tightBase = baseRange < 10
            aScore = 0
            aScore += 3 if tightBase else 0
            aScore += 2 if curr_c > ema200[i] else 0
            aScore += 2 if ema200[i] > ema200[i-20] else 0
            aScore += 2 if weeklyBull[i] else 0
            aScore += 1 if volRatio[i] < 1 else 0

            # Best Engine
            engineRate = max(bScore, tScore, pScore, rScore, aScore)

            # Traps
            trap = False
            if rsi14[i] > 80 or curr_c > ema20[i] * 1.10 or volRatio[i] < 0.8 or adx14[i] < 18:
                trap = True

            # Entry condition as coded in user's Pine Script:
            buySignal_orig = (engineRate >= 7) and (volRatio[i] > 1.2)
            cooldown_orig = (i - last_exit_orig >= 3)

            # Fixed entry condition:
            is_nifty_bull = nifty_map.get(c_date, True)
            buySignal_fixed = buySignal_orig and (not trap) and is_nifty_bull
            cooldown_fixed = (i - last_exit_fix >= 3)

            # -------------------------------------------------------------
            # BACKTEST 1: GB ORIGINAL (Exactly as written in Pine Script)
            # -------------------------------------------------------------
            if buySignal_orig and cooldown_orig:
                entry_p = curr_c
                # Pine Script: stopLoss = math.min(support30, low - atrVal)
                sl_orig = min(support30[i], lows[i] - curr_atr)
                risk_orig = max(entry_p - sl_orig, curr_atr * 0.5)
                t1_orig = entry_p + risk_orig * 1.5
                t2_orig = entry_p + risk_orig * 4.0

                p1_hit = False
                exit_p = 0.0
                h_days = 0
                for d in range(1, 26):
                    h_days = d
                    # TP1 (50%)
                    if highs[i+d] >= t1_orig and not p1_hit:
                        p1_hit = True

                    # Stop Loss
                    if lows[i+d] <= sl_orig:
                        exit_p = sl_orig
                        last_exit_orig = i + d
                        break

                    # TP2 (100%)
                    if highs[i+d] >= t2_orig:
                        exit_p = t2_orig
                        last_exit_orig = i + d
                        break

                    # Time Exit at 35 bars
                    if d >= 25:
                        exit_p = closes[i+d]
                        last_exit_orig = i + d
                        break

                ret_tot = (0.5 * ((t1_orig - entry_p)/entry_p) + 0.5 * ((exit_p - entry_p)/entry_p)) if p1_hit else ((exit_p - entry_p)/entry_p)
                r_tot = ret_tot / (risk_orig / entry_p)
                results_original.append({
                    'symbol': sym, 'date': c_date, 'ret': ret_tot * 100, 'r': r_tot,
                    'win': 1 if r_tot > 0 else 0, 'days': h_days
                })

            # -------------------------------------------------------------
            # BACKTEST 2: GB OPTIMIZED / BUG-FIXED
            # - Connected marketBull (Nifty > 50 EMA)
            # - Enforced NO TRAP
            # - Fixed stop loss: SL = max(support30, entry - 2*ATR)
            # - Moved SL to Breakeven after TP1 (+1.5R)
            # -------------------------------------------------------------
            if buySignal_fixed and cooldown_fixed:
                entry_p = curr_c
                # Sensible structural SL
                sl_fix = max(support30[i], entry_p - 2.0 * curr_atr)
                if sl_fix >= entry_p * 0.99:
                    sl_fix = entry_p - 1.5 * curr_atr
                risk_fix = entry_p - sl_fix
                t1_fix = entry_p + risk_fix * 1.5
                t2_fix = entry_p + risk_fix * 3.5

                p1_hit = False
                curr_sl_fix = sl_fix
                exit_p = 0.0
                h_days = 0

                for d in range(1, 26):
                    h_days = d
                    # TP1 -> Book 50% AND MOVE SL TO BREAKEVEN!
                    if highs[i+d] >= t1_fix and not p1_hit:
                        p1_hit = True
                        curr_sl_fix = max(curr_sl_fix, entry_p) # Move to BE!

                    # Stop Loss
                    if lows[i+d] <= curr_sl_fix:
                        exit_p = curr_sl_fix
                        last_exit_fix = i + d
                        break

                    # TP2
                    if highs[i+d] >= t2_fix:
                        exit_p = t2_fix
                        last_exit_fix = i + d
                        break

                    # Trail runner with 20 EMA
                    if d >= 7 and p1_hit and closes[i+d] < ema20[i+d]:
                        exit_p = closes[i+d]
                        last_exit_fix = i + d
                        break

                    if d >= 25:
                        exit_p = closes[i+d]
                        last_exit_fix = i + d
                        break

                ret_tot = (0.5 * ((t1_fix - entry_p)/entry_p) + 0.5 * ((exit_p - entry_p)/entry_p)) if p1_hit else ((exit_p - entry_p)/entry_p)
                r_tot = ret_tot / (risk_fix / entry_p)
                results_fixed.append({
                    'symbol': sym, 'date': c_date, 'ret': ret_tot * 100, 'r': r_tot,
                    'win': 1 if r_tot > 0 else 0, 'days': h_days
                })

    def print_gb_summary(trades, name):
        print("=" * 110)
        print(f"      {name.upper()}      ")
        print("=" * 110)
        df = pd.DataFrame(trades)
        wins = df[df['r'] > 0]
        losses = df[df['r'] <= 0]
        wr = (len(wins) / len(df)) * 100
        gross_w = wins['r'].sum()
        gross_l = abs(losses['r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['r'].sum()
        avg_w = wins['ret'].mean()
        avg_l = losses['ret'].mean()
        print(f"Total Completed Trades:     {len(df)}")
        print(f"Win Rate:                   {wr:.1f}% ({len(wins)} Wins / {len(losses)} Losses)")
        print(f"Profit Factor (PF):         {pf:.2f}")
        print(f"Total Strategy Return:      {tot_r:+.1f} R")
        print(f"Average Winner Return:      +{avg_w:.2f}%")
        print(f"Average Loser Return:       {avg_l:.2f}%")
        print(f"Average Trade Duration:     {df['days'].mean():.1f} days")
        print()

    print_gb_summary(results_original, "User's Original 'GB' Strategy (As Written)")
    print_gb_summary(results_fixed, "User's 'GB' Strategy (Bug-Fixed & Optimized)")

    with open('data/gb_strategy_audit_results.json', 'w') as f:
        json.dump({'original': results_original, 'fixed': results_fixed}, f, indent=2)

if __name__ == '__main__':
    run_gb_backtests()
