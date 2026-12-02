"""
scripts/backtest_mtf_high_target.py
Audit different trailing and stop mechanisms for High-Target MTF Swings:
"""

import os
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
FILTERED_FILE = "data/universe_filtered.json"

def run_comparison():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    results = {'static': [], 'ema_trail': []}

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

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values

        for i in range(250, len(closes) - 30):
            # Stage 2 Uptrend Filter
            if not (closes[i] > ema50[i] and ema50[i] > ema200[i]):
                continue
            
            # Setup: Price touching EMA 20 and bouncing, or fresh 20-day breakout
            is_pullback = (lows[i] <= ema20[i] * 1.01 and closes[i] > ema20[i] and closes[i] > opens[i])
            is_breakout = (closes[i] > np.max(highs[i-20:i]))

            if not (is_pullback or is_breakout):
                continue

            entry_price = closes[i]
            # Structural Candle SL = min low of last 5 candles
            sl_price = np.min(lows[i-4:i+1]) * 0.995
            risk = entry_price - sl_price
            if risk <= 0 or (risk / entry_price) > 0.08 or (risk / entry_price) < 0.015:
                continue

            # Target: 52-Week High
            high_52w = np.max(highs[i-250:i])
            target_price = high_52w if high_52w > entry_price * 1.08 else entry_price * 1.30
            upside = target_price - entry_price

            # 1. Mode: Static Candle SL + Target (Max 21 days hold)
            hit_static = False
            for d in range(1, 22):
                if lows[i+d] <= sl_price:
                    results['static'].append({'ret': (sl_price - entry_price)/entry_price, 'r': -1.0, 'win': 0})
                    hit_static = True
                    break
                if highs[i+d] >= target_price:
                    results['static'].append({'ret': upside/entry_price, 'r': upside/risk, 'win': 1})
                    hit_static = True
                    break
            if not hit_static:
                ret = (closes[i+21] - entry_price) / entry_price
                results['static'].append({'ret': ret, 'r': ret * entry_price / risk, 'win': 1 if ret > 0 else 0})

            # 2. Mode: EMA 20 Trailing (Exit when daily close < EMA 20)
            hit_trail = False
            for d in range(1, 30):
                if lows[i+d] <= sl_price:
                    results['ema_trail'].append({'ret': (sl_price - entry_price)/entry_price, 'r': -1.0, 'win': 0})
                    hit_trail = True
                    break
                if highs[i+d] >= target_price:
                    results['ema_trail'].append({'ret': upside/entry_price, 'r': upside/risk, 'win': 1})
                    hit_trail = True
                    break
                # If d >= 5 and close < ema20, trail out
                if d >= 5 and closes[i+d] < ema20[i+d]:
                    ret = (closes[i+d] - entry_price) / entry_price
                    results['ema_trail'].append({'ret': ret, 'r': ret * entry_price / risk, 'win': 1 if ret > 0 else 0})
                    hit_trail = True
                    break
            if not hit_trail:
                ret = (closes[i+29] - entry_price) / entry_price
                results['ema_trail'].append({'ret': ret, 'r': ret * entry_price / risk, 'win': 1 if ret > 0 else 0})

    for name, data in results.items():
        df = pd.DataFrame(data)
        wins = df[df['r'] > 0]
        losses = df[df['r'] <= 0]
        win_rate = (len(wins) / len(df)) * 100
        gross_w = wins['r'].sum()
        gross_l = abs(losses['r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        total_r = df['r'].sum()
        avg_r = df['r'].mean()
        avg_win_pct = wins['ret'].mean() * 100
        avg_loss_pct = losses['ret'].mean() * 100
        print(f"[{name.upper()}] Trades: {len(df)} | Win Rate: {win_rate:.1f}% | PF: {pf:.2f} | Total: {total_r:+.1f}R | Avg R: {avg_r:+.3f}R | Avg Win: +{avg_win_pct:.1f}% | Avg Loss: {avg_loss_pct:.1f}%")

if __name__ == '__main__':
    run_comparison()
