"""
scripts/test_market_gate.py
Test the MTF High Target strategy with a Macro Market Filter:
- Bull Market (Nifty > 50 EMA) vs
- Correction / Bear Market (Nifty < 50 EMA)
"""

import os
import json
import numpy as np
import pandas as pd

with open('data/ohlcv_3y/NIFTYBEES.json') as f:
    nifty_candles = json.load(f)['candles']

n_dates = [c[0] for c in nifty_candles]
n_closes = np.array([float(c[4]) for c in nifty_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
nifty_regime = {n_dates[i]: (n_closes[i] > n_ema50[i]) for i in range(len(n_dates))}

with open('data/universe_filtered.json') as f:
    symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

bull_trades = []
bear_trades = []

for sym in symbols[:200]:
    p = f"data/ohlcv_3y/{sym}.json"
    if not os.path.exists(p):
        continue
    with open(p) as f:
        candles = json.load(f).get('candles', [])
    if len(candles) < 260:
        continue

    dates = [c[0] for c in candles]
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    closes = np.array([float(c[4]) for c in candles])
    ema20 = pd.Series(closes).ewm(span=20).mean().values
    ema50 = pd.Series(closes).ewm(span=50).mean().values
    ema200 = pd.Series(closes).ewm(span=200).mean().values

    for i in range(250, len(closes) - 25):
        if not (closes[i] > ema50[i] and ema50[i] > ema200[i]):
            continue
        
        is_pullback = (lows[i] <= ema20[i] * 1.01 and closes[i] > ema20[i])
        is_breakout = (closes[i] > np.max(highs[i-20:i]))
        if not (is_pullback or is_breakout):
            continue

        entry = closes[i]
        sl = np.min(lows[i-4:i+1]) * 0.995
        risk = entry - sl
        if risk <= 0 or (risk / entry) > 0.08 or (risk / entry) < 0.015:
            continue

        high_1y = np.max(highs[i-250:i])
        target = high_1y if high_1y > entry * 1.08 else entry * 1.30
        upside = target - entry
        if upside / risk < 2.5:
            continue

        outcome = "OPEN"
        ret = 0.0
        r_mult = 0.0
        for d in range(1, 26):
            if lows[i+d] <= sl:
                outcome = "SL"
                ret = (sl - entry) / entry
                r_mult = -1.0
                break
            if highs[i+d] >= target:
                outcome = "TARGET"
                ret = (target - entry) / entry
                r_mult = upside / risk
                break

        if outcome == "OPEN":
            ret = (closes[i+25] - entry) / entry
            r_mult = ret * entry / risk

        d_str = dates[i]
        is_bull = nifty_regime.get(d_str, True)

        trade_info = {'ret': ret, 'r': r_mult, 'win': 1 if r_mult > 0 else 0}
        if is_bull:
            bull_trades.append(trade_info)
        else:
            bear_trades.append(trade_info)

df_bull = pd.DataFrame(bull_trades)
df_bear = pd.DataFrame(bear_trades)

def get_stats(df, name):
    wins = df[df['r'] > 0]
    losses = df[df['r'] <= 0]
    wr = len(wins)/len(df)*100 if len(df) else 0
    tot_r = df['r'].sum()
    pf = wins['r'].sum() / abs(losses['r'].sum()) if len(losses) and abs(losses['r'].sum()) > 0 else 0
    print(f"[{name}] Trades: {len(df)} | Win Rate: {wr:.1f}% | Profit Factor: {pf:.2f} | Total: {tot_r:+.1f}R | Avg Winner: +{wins['ret'].mean()*100:.1f}% | Avg Loser: {losses['ret'].mean()*100:.1f}%")

print("="*85)
print("MARKET REGIME COMPARISON: BULL (NIFTY > 50 EMA) vs CORRECTION (NIFTY < 50 EMA)")
print("="*85)
get_stats(df_bull, "BULL MARKET (Nifty > 50 EMA)")
get_stats(df_bear, "CORRECTION / CHOP (Nifty < 50 EMA)")
print("="*85)
