"""
scripts/backtest_stage2_swing.py
Comprehensive multi-year backtest of the Stage 2 Swing Engine.
Universe: 1,006 liquid stocks (data/universe_filtered.json)
Data: Daily candles (data/ohlcv) from 2023 through 2026
Rules:
- Stage 2: Close > EMA50 > EMA200 (EMA200 rising/flat)
- RS: Stock 40d return >= Benchmark 40d return
- Setups: 20d High Breakout (Vol >= 1.4x) & 20 EMA Pullback (Vol <= 1.3x)
- SL: Entry - 1.5x ATR
- T1: +1.5R (book 50%, move SL to BE)
- T2: +2.5R (book remaining 50%)
- Max Hold: 14 trading days
- Cost: 15 bps round-trip (~0.05R per trade)
"""

import os
import sys
import json
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_DIR = "data/ohlcv_3y" if os.path.exists("data/ohlcv_3y") else "data/ohlcv"
FILTERED_FILE = "data/universe_filtered.json"

def calc_ema(arr, span):
    n = len(arr)
    res = np.zeros(n)
    k = 2.0 / (span + 1)
    res[0] = arr[0]
    for i in range(1, n):
        res[i] = arr[i] * k + res[i - 1] * (1.0 - k)
    return res

def run_comprehensive_backtest():
    print("==================================================================", flush=True)
    print("   STAGE 2 SWING ENGINE: FULL MULTI-YEAR COMPREHENSIVE BACKTEST   ", flush=True)
    print("==================================================================", flush=True)

    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Benchmark: HDFCNIFTY / NIFTYBEES / RELIANCE
    bench_candles = []
    for cand in ['HDFCNIFTY', 'NIFTYBEES', 'SETFNIF50']:
        p = os.path.join(OHLCV_DIR, f"{cand}.json")
        if os.path.exists(p):
            try:
                with open(p) as fp:
                    bench_candles = json.load(fp).get('candles', [])
                if len(bench_candles) > 100:
                    break
            except:
                pass
    bench_by_date = {c[0]: float(c[4]) for c in bench_candles}

    trades = []
    scanned_stocks = 0

    for sym in symbols:
        fpath = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(fpath):
            continue
        try:
            with open(fpath) as fp:
                candles = json.load(fp).get('candles', [])
        except:
            continue
        if len(candles) < 220:
            continue

        scanned_stocks += 1
        n = len(candles)
        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        vols = np.array([float(c[5]) for c in candles])

        # Indicators
        # 1. ATR(14)
        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        ema20 = calc_ema(closes, 20)
        ema50 = calc_ema(closes, 50)
        ema200 = calc_ema(closes, 200)

        vol_sma20 = np.zeros(n)
        csum = np.cumsum(vols)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0

        cooldown = 0

        for i in range(200, n - 15):
            if cooldown > 0:
                cooldown -= 1
                continue

            dt = dates[i]
            c = closes[i]
            o = opens[i]
            h = highs[i]
            l = lows[i]
            v = vols[i]
            cur_atr = atr[i]
            rng = h - l

            if cur_atr <= 0 or rng <= 0 or c < 20:
                continue

            vol_mult = v / vol_sma20[i] if vol_sma20[i] > 0 else 1.0

            # 1. Stage 2 Trend Template
            stage2 = (c > ema50[i]) and (ema50[i] > ema200[i]) and (c > ema200[i]) and (ema200[i] >= ema200[i - 15] * 0.995)
            if not stage2:
                continue

            # 2. RS vs Nifty over 40 bars >= 0
            if dt in bench_by_date and (i >= 40) and dates[i - 40] in bench_by_date:
                bench_ret40 = (bench_by_date[dt] - bench_by_date[dates[i - 40]]) / bench_by_date[dates[i - 40]]
                stock_ret40 = (c - closes[i - 40]) / closes[i - 40]
                if stock_ret40 < bench_ret40:
                    continue

            # 3. Setup Detection
            # A. 20-Day Donchian Breakout
            prior_20h = highs[i - 20 : i]
            res_20 = np.max(prior_20h)
            is_breakout = (c > res_20) and (vol_mult >= 1.4) and ((c - l) / rng >= 0.55)

            # B. 20 EMA Pullback in Trend
            touched_ema20 = (l <= ema20[i] * 1.015) and (c >= ema20[i] * 0.985)
            bullish_candle = (c > o) and ((c - l) / rng >= 0.45)
            dry_vol = (vol_mult <= 1.3)
            is_pullback = touched_ema20 and bullish_candle and dry_vol

            if not is_breakout and not is_pullback:
                continue

            stype = "20D_BREAKOUT" if is_breakout else "EMA20_PULLBACK"
            
            # Risk Geometry: 1.5x ATR Stop
            stop_loss = c - 1.5 * cur_atr
            risk = c - stop_loss
            risk_pct = (risk / c) * 100

            if risk_pct < 2.0 or risk_pct > 8.5:
                continue

            t1 = c + 1.5 * risk
            t2 = c + 2.5 * risk

            # Simulate Forward (Max Hold: 14 trading days)
            # Realistic Partial Booking: 50% at T1 (+1.5R), move SL to BE, remaining 50% exits at T2 or Trail/Time
            entry_price = c
            entry_date = dt
            end_k = min(n - 1, i + 14)

            t1_hit = False
            t1_bar = None
            exit_bar = end_k
            exit_reason = None
            cur_stop = stop_loss

            leg1_r = 0.0
            leg2_r = 0.0

            for k in range(i + 1, end_k + 1):
                cur_l = lows[k]
                cur_h = highs[k]

                # Check T1 first if not hit
                if not t1_hit and cur_h >= t1:
                    t1_hit = True
                    t1_bar = k
                    leg1_r = 1.5  # Locked in +1.5R on 50%
                    cur_stop = entry_price  # Move SL to Breakeven for leg 2

                # Check stop loss
                if cur_l <= cur_stop:
                    exit_bar = k
                    exit_reason = 'STOP_LOSS' if not t1_hit else 'BREAKEVEN_STOP'
                    if not t1_hit:
                        leg1_r = -1.0
                        leg2_r = -1.0
                    else:
                        leg2_r = 0.0
                    break

                # Check T2 for second leg
                if t1_hit and cur_h >= t2:
                    exit_bar = k
                    exit_reason = 'TARGET_2_HIT'
                    leg2_r = 2.5
                    break

            if exit_reason is None:
                exit_bar = end_k
                exit_reason = 'TIME_EXIT'
                last_c = closes[end_k]
                final_r = (last_c - entry_price) / risk
                if not t1_hit:
                    leg1_r = final_r
                    leg2_r = final_r
                else:
                    leg2_r = final_r

            # Total R is equal weighted average of the two 50% legs minus 0.05R round-trip toll
            total_r = 0.5 * leg1_r + 0.5 * leg2_r - 0.05
            trade_ret_pct = total_r * risk_pct
            hold_days = exit_bar - i

            trades.append({
                'symbol': sym,
                'setup_type': stype,
                'entry_date': entry_date,
                'exit_date': dates[exit_bar],
                'entry_price': entry_price,
                'stop_loss': stop_loss,
                'risk_pct': risk_pct,
                'hold_days': hold_days,
                't1_hit': t1_hit,
                'exit_reason': exit_reason,
                'r_net': total_r,
                'ret_pct': trade_ret_pct,
                'win': total_r > 0
            })
            cooldown = 5

    print(f"Scanned {scanned_stocks} liquid stocks successfully.", flush=True)
    print(f"Total Stage-2 Swing Trades Simulated: {len(trades)}\n", flush=True)

    if not trades:
        print("No trades found.")
        return

    df = pd.DataFrame(trades)

    # 1. Overall Metrics
    def print_metrics(sub_df, title):
        n = len(sub_df)
        wins = sub_df[sub_df['win']]
        losses = sub_df[~sub_df['win']]
        win_rate = (len(wins) / n) * 100
        avg_r = sub_df['r_net'].mean()
        avg_ret = sub_df['ret_pct'].mean()
        avg_hold = sub_df['hold_days'].mean()
        gw = wins['r_net'].sum()
        gl = abs(losses['r_net'].sum())
        pf = gw / gl if gl > 0 else np.nan

        # Cumulative series for drawdown
        cum_r = sub_df['r_net'].cumsum()
        peak = cum_r.cummax()
        dd = peak - cum_r
        max_dd_r = dd.max()

        exits = sub_df['exit_reason'].value_counts().to_dict()

        print(f"=== {title} ===")
        print(f"  Total Trades   : {n}")
        print(f"  Win Rate       : {win_rate:.1f}%")
        print(f"  Profit Factor  : {pf:.2f}")
        print(f"  Avg Net R      : {avg_r:+.3f}R")
        print(f"  Avg Net Return : {avg_ret:+.2f}%")
        print(f"  Max Drawdown   : {max_dd_r:.1f}R")
        print(f"  Avg Hold Days  : {avg_hold:.1f} days")
        print(f"  T1 Hit Rate    : {(sub_df['t1_hit'].sum() / n)*100:.1f}%")
        print(f"  Exit Breakdown : {exits}\n")

    print_metrics(df, "OVERALL STAGE 2 SWING SYSTEM")
    print_metrics(df[df['setup_type'] == '20D_BREAKOUT'], "20-DAY DONCHIAN BREAKOUTS")
    print_metrics(df[df['setup_type'] == 'EMA20_PULLBACK'], "20-EMA TREND PULLBACKS")

    # Yearly Breakdown
    df['year'] = df['entry_date'].apply(lambda d: d.split('-')[0])
    print("=== YEAR-BY-YEAR STABILITY ===")
    print(f"{'Year':<8} {'Trades':<8} {'Win Rate':<10} {'Profit Factor':<15} {'Avg Net R':<12} {'Total R'}")
    print("-" * 65)
    for yr, y_df in df.groupby('year'):
        y_w = y_df[y_df['win']]
        y_l = y_df[~y_df['win']]
        y_wr = (len(y_w) / len(y_df)) * 100
        gw = y_w['r_net'].sum()
        gl = abs(y_l['r_net'].sum())
        y_pf = gw / gl if gl > 0 else 0
        y_avgr = y_df['r_net'].mean()
        y_totr = y_df['r_net'].sum()
        print(f"{yr:<8} {len(y_df):<8} {y_wr:>6.1f}%    {y_pf:>11.2f}     {y_avgr:>+9.3f}R    {y_totr:>+8.1f}R")

    # Save to JSON
    with open('data/stage2_swing_backtest.json', 'w') as f:
        json.dump({
            'generated_at': datetime.now().isoformat(),
            'total_trades': len(df),
            'summary': {
                'win_rate': round(float((len(df[df['win']]) / len(df)) * 100), 1),
                'profit_factor': round(float(df[df['win']]['r_net'].sum() / abs(df[~df['win']]['r_net'].sum())), 2),
                'avg_r': round(float(df['r_net'].mean()), 3),
                'avg_ret_pct': round(float(df['ret_pct'].mean()), 2),
                'avg_hold_days': round(float(df['hold_days'].mean()), 1)
            }
        }, f, indent=2)
    print("\nSaved comprehensive backtest to data/stage2_swing_backtest.json", flush=True)

if __name__ == '__main__':
    run_comprehensive_backtest()
