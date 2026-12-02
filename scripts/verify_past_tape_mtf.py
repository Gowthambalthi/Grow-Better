"""
scripts/verify_past_tape_mtf.py
Backtest the MTF High-Target (1Y Target, 1H/4H Candle SL) strategy strictly
on the past 14 sessions of actual minute-level tape data (2026-10-12 to 2026-10-29)
across the universe and specifically on the top stocks.
"""

import os
import json
import glob
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def resample_tape(candles_1m, tf_minutes=60):
    if not candles_1m:
        return []
    df = pd.DataFrame(candles_1m, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    for col in ['o', 'h', 'l', 'c', 'v']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    resampled = df.resample(f'{tf_minutes}min').agg({
        'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
    }).dropna()
    return resampled.to_dict('records')

def run_tape_backtest():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    trades = []
    
    # Check across top 300 stocks in tape
    for sym in symbols[:300]:
        p_tape = os.path.join(TAPE_DIR, f"{sym}.json")
        p_3y = os.path.join(OHLCV_3Y_DIR, f"{sym}.json")
        if not os.path.exists(p_tape) or not os.path.exists(p_3y):
            continue
        try:
            with open(p_tape) as f:
                d_tape = json.load(f).get('candles', [])
            with open(p_3y) as f:
                d_3y = json.load(f).get('candles', [])
        except:
            continue

        if len(d_tape) < 500 or len(d_3y) < 150:
            continue

        daily_closes_3y = np.array([float(c[4]) for c in d_3y])
        daily_highs_3y = np.array([float(c[2]) for c in d_3y])
        high_1y = np.max(daily_highs_3y[-250:])
        low_1y = np.min(daily_closes_3y[-250:])

        # Stage 2 filter on daily
        ema50 = pd.Series(daily_closes_3y).ewm(span=50).mean().iloc[-1]
        ema200 = pd.Series(daily_closes_3y).ewm(span=200).mean().iloc[-1]
        if daily_closes_3y[-1] < ema50:
            continue # Skip non-Stage 2 stocks

        # Resample tape to 1H bars
        bars_1h = resample_tape(d_tape, tf_minutes=60)
        if len(bars_1h) < 25:
            continue

        # Look for entry setups triggered during the first half of the tape (bars 10 to 40)
        # and test how they finished by the end of the tape
        for i in range(12, min(40, len(bars_1h) - 10)):
            # Check for 1H pullback bounce or breakout
            prev_12 = bars_1h[i-12:i]
            c_lows = [b['l'] for b in prev_12]
            c_highs = [b['h'] for b in prev_12]
            swing_low = min(c_lows)
            swing_high = max(c_highs)

            entry_price = bars_1h[i]['c']
            # Entry condition: green candle bouncing off the 1H swing low or breaking out
            if not (bars_1h[i]['c'] > bars_1h[i]['o'] and (bars_1h[i]['c'] > swing_high * 0.99 or bars_1h[i]['l'] <= swing_low * 1.01)):
                continue

            sl_price = swing_low * 0.995
            risk = entry_price - sl_price
            risk_pct = (risk / entry_price) * 100
            if risk_pct > 6.0 or risk_pct < 1.5:
                continue

            # 1Y High Target
            target = high_1y if high_1y > entry_price * 1.05 else entry_price * 1.30
            upside = target - entry_price
            rr = upside / risk
            if rr < 3.0:
                continue

            # Forward track through remainder of tape
            hit_sl = False
            hit_target = False
            exit_price = None
            bars_held = 0

            for j in range(i+1, len(bars_1h)):
                bars_held += 1
                b = bars_1h[j]
                if b['l'] <= sl_price:
                    hit_sl = True
                    exit_price = sl_price
                    break
                if b['h'] >= target:
                    hit_target = True
                    exit_price = target
                    break

            if not (hit_sl or hit_target):
                # Trade still open at tape end
                exit_price = bars_1h[-1]['c']

            ret_pct = ((exit_price - entry_price) / entry_price) * 100
            r_mult = (exit_price - entry_price) / risk

            trades.append({
                'symbol': sym,
                'entry_bar': i,
                'entry_price': entry_price,
                'sl_price': sl_price,
                'target': target,
                'exit_price': exit_price,
                'risk_pct': risk_pct,
                'upside_pct': ((target - entry_price)/entry_price)*100,
                'rr': rr,
                'ret_pct': ret_pct,
                'r_mult': r_mult,
                'outcome': 'TARGET' if hit_target else ('SL' if hit_sl else 'OPEN'),
                'bars_held': bars_held
            })
            break # 1 setup per stock in the test window

    return trades

if __name__ == '__main__':
    trades = run_tape_backtest()
    df = pd.DataFrame(trades)
    print(f"Total Tape Swings Triggered: {len(df)}")
    if len(df) > 0:
        wins = df[df['r_mult'] > 0]
        losses = df[df['r_mult'] <= 0]
        sl_hits = df[df['outcome'] == 'SL']
        target_hits = df[df['outcome'] == 'TARGET']
        still_open = df[df['outcome'] == 'OPEN']

        print(f"Wins: {len(wins)} ({len(wins)/len(df)*100:.1f}%)")
        print(f"Losses (Hit SL): {len(sl_hits)} ({len(sl_hits)/len(df)*100:.1f}%)")
        print(f"Target Hit (+20% to +50%): {len(target_hits)}")
        print(f"Still Open / In Profit: {len(still_open)} (Avg Return: {still_open['ret_pct'].mean():+.2f}%)")
        print(f"Total Strategy R: {df['r_mult'].sum():+.2f}R")
        print(f"Average Winner Return: +{wins['ret_pct'].mean():.2f}%")
        print(f"Average Loser Return: {losses['ret_pct'].mean():.2f}%")
        
        print("\n=== SAMPLE TRADES ===")
        for _, t in df.head(15).iterrows():
            print(f"{t['symbol']:<12} Entry: {t['entry_price']:<8.2f} SL: {t['sl_price']:<8.2f} Exit: {t['exit_price']:<8.2f} -> Ret: {t['ret_pct']:+6.2f}% ({t['r_mult']:+5.2f}R) [{t['outcome']}]")
