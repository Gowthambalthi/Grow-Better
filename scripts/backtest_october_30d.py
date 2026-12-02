"""
scripts/backtest_october_30d.py
Backtest the Top 3 High-Expectancy Strategies strictly over the past 30 days
from 2026-10-01 to 2026-10-30 using the actual 14-session minute tape dataset.
"""

import os
import json
import glob
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def get_nifty_october_regime():
    p = f"{TAPE_DIR}/NIFTYBEES.json"
    if not os.path.exists(p):
        return {}
    with open(p) as f:
        candles = json.load(f)['candles']
    df = pd.DataFrame(candles, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    df['ts'] = pd.to_datetime(df['ts'])
    df['date'] = df['ts'].dt.strftime('%Y-%m-%d')
    for col in ['o', 'h', 'l', 'c', 'v']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    daily = df.groupby('date').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()
    closes = daily['c'].values
    dates = daily.index.tolist()
    ema10 = pd.Series(closes).ewm(span=10).mean().values
    
    regime = {}
    for i in range(len(dates)):
        # True if close > 10 EMA on tape, else False
        regime[dates[i]] = bool(closes[i] > ema10[i])
    return regime

def run_october_backtest():
    print("=" * 105)
    print("      BACKTESTING TOP 3 STRATEGIES FOR THE PAST 30 DAYS (01-10-2026 TO 30-10-2026)      ")
    print("=" * 105, flush=True)

    nifty_regime = get_nifty_october_regime()

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    trades_strat1_htf = []
    trades_strat2_pullback = []
    trades_strat3_hybrid = []

    scanned = 0
    valid_stocks = 0

    for sym in symbols:
        p_tape = f"{TAPE_DIR}/{sym}.json"
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p_tape) or not os.path.exists(p_3y):
            continue

        try:
            with open(p_tape) as f:
                c_tape = json.load(f).get('candles', [])
            with open(p_3y) as f:
                c_3y = json.load(f).get('candles', [])
        except:
            continue

        if len(c_tape) < 200 or len(c_3y) < 150:
            continue

        scanned += 1

        # Resample tape to daily bars for October
        df_tape = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df_tape['ts'] = pd.to_datetime(df_tape['ts'])
        df_tape['date'] = df_tape['ts'].dt.strftime('%Y-%m-%d')
        for col in ['o', 'h', 'l', 'c', 'v']:
            df_tape[col] = pd.to_numeric(df_tape[col], errors='coerce')
        oct_daily = df_tape.groupby('date').agg({
            'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
        }).dropna()

        if len(oct_daily) < 10:
            continue
        valid_stocks += 1

        # Extract pre-October daily history
        closes_3y = [float(c[4]) for c in c_3y]
        highs_3y = [float(c[2]) for c in c_3y]
        lows_3y = [float(c[3]) for c in c_3y]
        vols_3y = [float(c[5]) for c in c_3y]

        # Combine pre-October + October daily bars for seamless indicators
        oct_dates = oct_daily.index.tolist()
        oct_o = oct_daily['o'].values
        oct_h = oct_daily['h'].values
        oct_l = oct_daily['l'].values
        oct_c = oct_daily['c'].values
        oct_v = oct_daily['v'].values

        full_c = np.append(closes_3y, oct_c)
        full_h = np.append(highs_3y, oct_h)
        full_l = np.append(lows_3y, oct_l)
        full_v = np.append(vols_3y, oct_v)

        # Indicator series
        full_ema10 = pd.Series(full_c).ewm(span=10).mean().values
        full_ema20 = pd.Series(full_c).ewm(span=20).mean().values
        full_ema50 = pd.Series(full_c).ewm(span=50).mean().values
        full_vol_ma20 = pd.Series(full_v).rolling(20).mean().values

        offset = len(closes_3y)
        num_oct_days = len(oct_daily)

        # Evaluate signals in the first 8 trading sessions of October (Oct 1 to Oct 21)
        # to allow forward simulation through the remaining October sessions (up to Oct 29/30)
        for t in range(0, min(8, num_oct_days - 4)):
            idx = offset + t
            date_t = oct_dates[t]
            is_nifty_bull = nifty_regime.get(date_t, False)

            # Stage 2 condition: Close > 20 EMA > 50 EMA
            if not (full_c[idx] > full_ema20[idx] and full_ema20[idx] > full_ema50[idx]):
                continue

            # 40-Day Relative Momentum: > 12%
            if (idx - 40) < 0:
                continue
            gain_40d = (full_c[idx] - full_c[idx-40]) / full_c[idx-40]
            if gain_40d < 0.12:
                continue

            entry_price = full_c[idx]

            # =========================================================================
            # STRATEGY 1: Qullamaggie High Tight Flag (HTF) Breakout in October
            # Setup: Price breaking 8-day high with volume > 1.2x MA
            # =========================================================================
            high_8d = np.max(full_h[idx-8:idx])
            vol_spike = full_v[idx] > 1.2 * full_vol_ma20[idx] if not np.isnan(full_vol_ma20[idx]) else False
            if full_c[idx] > high_8d and vol_spike:
                sl_price = np.min(full_l[idx-2:idx+1]) * 0.995
                risk = entry_price - sl_price
                risk_pct = risk / entry_price
                if 0.015 <= risk_pct <= 0.06:
                    # Forward simulate through remaining October days
                    curr_sl = sl_price
                    p1_booked = False
                    p1_ret = 0.0
                    finished = False
                    hold_days = 0

                    for d in range(1, num_oct_days - t):
                        hold_days = d
                        curr_day_idx = idx + d
                        # Target 1: If up >= +6.5%, book 50% and move SL to breakeven
                        if full_h[curr_day_idx] >= entry_price * 1.065 and not p1_booked:
                            p1_booked = True
                            p1_ret = 0.065
                            curr_sl = max(curr_sl, entry_price)

                        # Check Stop Loss
                        if full_l[curr_day_idx] <= curr_sl:
                            loss_ret = (curr_sl - entry_price) / entry_price
                            tot_ret = (0.5 * p1_ret + 0.5 * loss_ret) if p1_booked else loss_ret
                            r_mult = tot_ret / risk_pct
                            outcome = "TARGET_BE" if p1_booked else "SL"
                            trade_record = {
                                'symbol': sym, 'entry_date': date_t, 'entry_price': entry_price,
                                'exit_date': oct_dates[t+d], 'exit_price': curr_sl,
                                'ret_pct': tot_ret * 100, 'r_mult': r_mult, 'outcome': outcome,
                                'days': hold_days, 'p1_booked': p1_booked
                            }
                            trades_strat1_htf.append(trade_record)
                            if is_nifty_bull:
                                trades_strat3_hybrid.append(trade_record)
                            finished = True
                            break

                        # Runner trailing with 10 EMA
                        if d >= 4 and p1_booked and full_c[curr_day_idx] < full_ema10[curr_day_idx]:
                            trail_ret = (full_c[curr_day_idx] - entry_price) / entry_price
                            tot_ret = 0.5 * p1_ret + 0.5 * trail_ret
                            r_mult = tot_ret / risk_pct
                            trade_record = {
                                'symbol': sym, 'entry_date': date_t, 'entry_price': entry_price,
                                'exit_date': oct_dates[t+d], 'exit_price': full_c[curr_day_idx],
                                'ret_pct': tot_ret * 100, 'r_mult': r_mult, 'outcome': "RUNNER_TRAIL",
                                'days': hold_days, 'p1_booked': True
                            }
                            trades_strat1_htf.append(trade_record)
                            if is_nifty_bull:
                                trades_strat3_hybrid.append(trade_record)
                            finished = True
                            break

                    if not finished:
                        # Trade still open at end of October
                        final_ret = (oct_c[-1] - entry_price) / entry_price
                        tot_ret = (0.5 * p1_ret + 0.5 * final_ret) if p1_booked else final_ret
                        r_mult = tot_ret / risk_pct
                        trade_record = {
                            'symbol': sym, 'entry_date': date_t, 'entry_price': entry_price,
                            'exit_date': oct_dates[-1], 'exit_price': oct_c[-1],
                            'ret_pct': tot_ret * 100, 'r_mult': r_mult, 'outcome': "OPEN_END_OCT",
                            'days': num_oct_days - t, 'p1_booked': p1_booked
                        }
                        trades_strat1_htf.append(trade_record)
                        if is_nifty_bull:
                            trades_strat3_hybrid.append(trade_record)

            # =========================================================================
            # STRATEGY 2: Qullamaggie 10/20 EMA Pullback Bounce in October
            # Setup: Price pulls back to 10/20 EMA and closes green
            # =========================================================================
            is_pullback = (full_l[idx] <= full_ema10[idx] * 1.008 and full_c[idx] > full_ema10[idx] and full_c[idx] > full_c[idx-1])
            if is_pullback:
                sl_price = np.min(full_l[idx-2:idx+1]) * 0.995
                risk = entry_price - sl_price
                risk_pct = risk / entry_price
                if 0.015 <= risk_pct <= 0.06:
                    curr_sl = sl_price
                    p1_booked = False
                    p1_ret = 0.0
                    finished = False
                    hold_days = 0

                    for d in range(1, num_oct_days - t):
                        hold_days = d
                        curr_day_idx = idx + d
                        # Target 1: +6.5% -> book 50%, move to BE
                        if full_h[curr_day_idx] >= entry_price * 1.065 and not p1_booked:
                            p1_booked = True
                            p1_ret = 0.065
                            curr_sl = max(curr_sl, entry_price)

                        # Check Stop Loss
                        if full_l[curr_day_idx] <= curr_sl:
                            loss_ret = (curr_sl - entry_price) / entry_price
                            tot_ret = (0.5 * p1_ret + 0.5 * loss_ret) if p1_booked else loss_ret
                            r_mult = tot_ret / risk_pct
                            outcome = "TARGET_BE" if p1_booked else "SL"
                            trade_record = {
                                'symbol': sym, 'entry_date': date_t, 'entry_price': entry_price,
                                'exit_date': oct_dates[t+d], 'exit_price': curr_sl,
                                'ret_pct': tot_ret * 100, 'r_mult': r_mult, 'outcome': outcome,
                                'days': hold_days, 'p1_booked': p1_booked
                            }
                            trades_strat2_pullback.append(trade_record)
                            if is_nifty_bull:
                                trades_strat3_hybrid.append(trade_record)
                            finished = True
                            break

                        # Runner trailing with 10 EMA
                        if d >= 4 and p1_booked and full_c[curr_day_idx] < full_ema10[curr_day_idx]:
                            trail_ret = (full_c[curr_day_idx] - entry_price) / entry_price
                            tot_ret = 0.5 * p1_ret + 0.5 * trail_ret
                            r_mult = tot_ret / risk_pct
                            trade_record = {
                                'symbol': sym, 'entry_date': date_t, 'entry_price': entry_price,
                                'exit_date': oct_dates[t+d], 'exit_price': full_c[curr_day_idx],
                                'ret_pct': tot_ret * 100, 'r_mult': r_mult, 'outcome': "RUNNER_TRAIL",
                                'days': hold_days, 'p1_booked': True
                            }
                            trades_strat2_pullback.append(trade_record)
                            if is_nifty_bull:
                                trades_strat3_hybrid.append(trade_record)
                            finished = True
                            break

                    if not finished:
                        final_ret = (oct_c[-1] - entry_price) / entry_price
                        tot_ret = (0.5 * p1_ret + 0.5 * final_ret) if p1_booked else final_ret
                        r_mult = tot_ret / risk_pct
                        trade_record = {
                            'symbol': sym, 'entry_date': date_t, 'entry_price': entry_price,
                            'exit_date': oct_dates[-1], 'exit_price': oct_c[-1],
                            'ret_pct': tot_ret * 100, 'r_mult': r_mult, 'outcome': "OPEN_END_OCT",
                            'days': num_oct_days - t, 'p1_booked': p1_booked
                        }
                        trades_strat2_pullback.append(trade_record)
                        if is_nifty_bull:
                            trades_strat3_hybrid.append(trade_record)

    print(f"Scanned {scanned} stocks, {valid_stocks} had complete October tape datasets.\n")

    def print_strategy_report(trades, name):
        print("=" * 105)
        print(f"   {name.upper()} - OCTOBER 2026 RESULTS   ")
        print("=" * 105)
        if not trades:
            print("No trades triggered. (100% Capital Preserved in Cash during market correction)\n")
            return
        df = pd.DataFrame(trades)
        wins = df[df['r_mult'] > 0]
        losses = df[df['r_mult'] <= 0]
        p1_hits = df[df['p1_booked'] == True]
        wr = (len(wins) / len(df)) * 100
        gross_w = wins['r_mult'].sum()
        gross_l = abs(losses['r_mult'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        tot_r = df['r_mult'].sum()
        avg_w = wins['ret_pct'].mean() if len(wins) else 0
        avg_l = losses['ret_pct'].mean() if len(losses) else 0
        avg_days = df['days'].mean()

        print(f"Total October Trades:      {len(df)}")
        print(f"Win Rate:                  {wr:.1f}% ({len(wins)} Wins / {len(losses)} Losses)")
        print(f"Partial Profit Booked:     {len(p1_hits)} trades ({len(p1_hits)/len(df)*100:.1f}%) locked +6.5% before trailing")
        print(f"Profit Factor (PF):        {pf:.2f}")
        print(f"Total Strategy Return (R): {tot_r:+.2f} R")
        print(f"Average Winner Return:     +{avg_w:.2f}%")
        print(f"Average Loser Return:      {avg_l:.2f}%")
        print(f"Average Trade Duration:    {avg_days:.1f} days")

        print("\n--- SAMPLE TRADES FROM OCTOBER ---")
        print(f"{'Symbol':<12} {'Entry Date':<12} {'Entry (Rs)':<11} {'Exit (Rs)':<11} {'Return %':<11} {'R-Mult':<8} {'Outcome'}")
        print("-" * 85)
        for _, t in df.head(10).iterrows():
            print(f"{t['symbol']:<12} {t['entry_date']:<12} Rs {t['entry_price']:<8.2f} Rs {t['exit_price']:<8.2f} {t['ret_pct']:+6.2f}%   {t['r_mult']:+5.2f}R   {t['outcome']}")
        print()

    print_strategy_report(trades_strat1_htf, "Strategy 1: Qullamaggie HTF Breakout (Oct 1 - Oct 30, 2026)")
    print_strategy_report(trades_strat2_pullback, "Strategy 2: Qullamaggie 10/20 EMA Pullback Bounce (Oct 1 - Oct 30, 2026)")
    print_strategy_report(trades_strat3_hybrid, "Strategy 3: Master Regime-Gated Hybrid (Oct 1 - Oct 30, 2026)")

    # Save to JSON
    with open('data/october_30d_backtest_results.json', 'w') as f:
        json.dump({
            'htf_trades': trades_strat1_htf,
            'pullback_trades': trades_strat2_pullback,
            'hybrid_trades': trades_strat3_hybrid
        }, f, indent=2)

if __name__ == '__main__':
    run_october_backtest()
