"""
scripts/test_github_tape.py
Test the GitHub Qullamaggie & Connors RSI strategies on the past 14 days of tape!
"""

import os
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def calculate_rsi(series, period=2):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def test_tape():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    rsi2_tape_trades = []

    for sym in symbols[:300]:
        p_tape = f"{TAPE_DIR}/{sym}.json"
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p_tape) or not os.path.exists(p_3y):
            continue

        with open(p_tape) as f:
            candles_tape = json.load(f).get('candles', [])
        with open(p_3y) as f:
            candles_3y = json.load(f).get('candles', [])

        if len(candles_tape) < 500 or len(candles_3y) < 200:
            continue

        # Daily trend check
        closes_3y = np.array([float(c[4]) for c in candles_3y])
        sma200 = pd.Series(closes_3y).rolling(200).mean().iloc[-1]
        
        # Only stocks in macro uptrends
        if closes_3y[-1] < sma200:
            continue

        # Resample tape to 1H bars
        df = pd.DataFrame(candles_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df['ts'] = pd.to_datetime(df['ts'])
        df.set_index('ts', inplace=True)
        for col in ['o', 'h', 'l', 'c', 'v']:
            df[col] = pd.to_numeric(df[col], errors='coerce')
        b_1h = df.resample('60min').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()
        if len(b_1h) < 25:
            continue

        c_1h = b_1h['c'].values
        l_1h = b_1h['l'].values
        h_1h = b_1h['h'].values
        rsi2_1h = calculate_rsi(c_1h, period=2)
        sma5_1h = pd.Series(c_1h).rolling(5).mean().values

        # ATR on 1H
        tr = np.maximum(h_1h[1:] - l_1h[1:], np.maximum(abs(h_1h[1:] - c_1h[:-1]), abs(l_1h[1:] - c_1h[:-1])))
        tr = np.insert(tr, 0, h_1h[0] - l_1h[0])
        atr = pd.Series(tr).rolling(14).mean().values

        # Test Connors 1H Dip Reversion during the past 14 days
        for i in range(10, len(c_1h) - 6):
            if rsi2_1h[i] < 5.0: # Extreme dip
                entry = c_1h[i]
                sl = entry - 2.0 * atr[i]
                risk = entry - sl
                hit = False
                ret = 0.0
                r = 0.0
                for d in range(1, 7):
                    if l_1h[i+d] <= sl:
                        ret = (sl - entry) / entry
                        r = -1.0
                        hit = True
                        break
                    if c_1h[i+d] > sma5_1h[i+d]:
                        ret = (c_1h[i+d] - entry) / entry
                        r = ret / (risk / entry)
                        hit = True
                        break
                if not hit:
                    ret = (c_1h[i+6] - entry) / entry
                    r = ret / (risk / entry)

                rsi2_tape_trades.append({'sym': sym, 'ret': ret, 'r': r, 'win': 1 if r > 0 else 0})
                break

    df_res = pd.DataFrame(rsi2_tape_trades)
    print("="*85)
    print("PAST 14 DAYS TAPE PERFORMANCE OF GITHUB LARRY CONNORS DIP-REVERSION:")
    print("="*85)
    if len(df_res) > 0:
        wins = df_res[df_res['r'] > 0]
        losses = df_res[df_res['r'] <= 0]
        wr = len(wins) / len(df_res) * 100
        gross_w = wins['r'].sum()
        gross_l = abs(losses['r'].sum())
        pf = gross_w / gross_l if gross_l > 0 else 0
        print(f"Total Trades:  {len(df_res)}")
        print(f"Win Rate:      {wr:.1f}% ({len(wins)} Wins / {len(losses)} Losses)")
        print(f"Profit Factor: {pf:.2f}")
        print(f"Total Return:  {df_res['r'].sum():+.1f}R")
        print(f"Avg Winner:    +{wins['ret'].mean()*100:.2f}%")
        print(f"Avg Loser:     {losses['ret'].mean()*100:.2f}%")
    print("="*85)

if __name__ == '__main__':
    test_tape()
