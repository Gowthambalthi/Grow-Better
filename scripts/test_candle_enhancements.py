"""
scripts/test_candle_enhancements.py
-----------------------------------
Investigating how to fix short-term candle / 5-7 day setups:
1. What happens if SL is structural (1.5x ATR below entry) vs tight 1-candle low?
2. What happens if we add Relative Strength vs Nifty?
3. What happens if we combine Candle Anatomy (CLV >= 0.85 + Range Decay) with Volume Surge?
"""

import os
import sys
import glob
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')
FRICTION = 0.0028

def load_data():
    files = glob.glob('data/ohlcv_angel/*.json')
    stocks = {}
    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath, 'r', encoding='utf-8') as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 120: continue
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = df[col].astype(float)
            df['range'] = df['high'] - df['low']
            df['ema20'] = df['close'].ewm(span=20, adjust=False).mean()
            df['vol_sma20'] = df['volume'].rolling(20).mean()
            tr = np.maximum(df['high'] - df['low'], 
                            np.maximum(abs(df['high'] - df['close'].shift(1)), 
                                       abs(df['low'] - df['close'].shift(1))))
            df['atr14'] = tr.rolling(14).mean()
            df['clv'] = (df['close'] - df['low']) / np.where(df['range'] > 0, df['range'], 1e-6)
            stocks[sym] = df
        except:
            continue
    return stocks

def simulate(df, entry_idx, entry_p, sl_p, target_mult=2.0, max_hold=15):
    risk = entry_p - sl_p
    if risk <= 0: return None
    risk_pct = risk / entry_p
    if risk_pct < 0.015 or risk_pct > 0.09: return None
    target_p = entry_p + target_mult * risk
    
    n = len(df)
    for hold in range(1, max_hold + 1):
        idx = entry_idx + hold
        if idx >= n:
            exit_p = df.iloc[-1]['close']
            return {'pnl_pct': (exit_p / entry_p) - 1.0 - FRICTION, 'risk_pct': risk_pct, 'bars_held': hold}
        row = df.iloc[idx]
        if row['low'] <= sl_p:
            exit_p = min(row['open'], sl_p)
            return {'pnl_pct': (exit_p / entry_p) - 1.0 - FRICTION, 'risk_pct': risk_pct, 'bars_held': hold}
        if row['high'] >= target_p:
            exit_p = max(row['open'], target_p)
            return {'pnl_pct': (exit_p / entry_p) - 1.0 - FRICTION, 'risk_pct': risk_pct, 'bars_held': hold}
    exit_p = df.iloc[min(entry_idx + max_hold, n - 1)]['close']
    return {'pnl_pct': (exit_p / entry_p) - 1.0 - FRICTION, 'risk_pct': risk_pct, 'bars_held': max_hold}

def test_sl_comparison(stocks):
    # Compare SL at 1-candle low vs SL at 1.5x ATR for 7D pullback reversal
    tight_trades = []
    atr_trades = []
    
    for sym, df in stocks.items():
        n = len(df)
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        opens = df['open'].values
        ema20 = df['ema20'].values
        atr = df['atr14'].values
        
        for i in range(50, n - 15):
            # 7-day trend
            if not (closes[i-3] > closes[i-10] and closes[i-3] > ema20[i-3]):
                continue
            # 2 down days
            if not (closes[i-2] < opens[i-2] and closes[i-1] < opens[i-1]):
                continue
            # Reversal day
            if not (closes[i] > opens[i] and closes[i] > closes[i-1]):
                continue
            if highs[i+1] <= highs[i]:
                continue
                
            entry = highs[i] * 1.001
            # Option 1: Tight SL at pullback low
            sl_tight = min(lows[i-2:i+1]) * 0.998
            # Option 2: ATR SL (1.4 * ATR below entry)
            sl_atr = entry - 1.4 * atr[i]
            
            t1 = simulate(df, i+1, entry, sl_tight, target_mult=1.8, max_hold=15)
            if t1: tight_trades.append(t1)
            t2 = simulate(df, i+1, entry, sl_atr, target_mult=1.8, max_hold=15)
            if t2: atr_trades.append(t2)
            
    return tight_trades, atr_trades

def test_candle_ignition_with_vdu(stocks):
    # Test: Inside Base (15-25 days), 3 days of shrinking range (VDU), followed by high CLV (> 0.85) ignition
    trades = []
    for sym, df in stocks.items():
        n = len(df)
        closes = df['close'].values
        highs = df['high'].values
        lows = df['low'].values
        opens = df['open'].values
        vols = df['volume'].values
        vol_sma = df['vol_sma20'].values
        ranges = df['range'].values
        clv = df['clv'].values
        ema20 = df['ema20'].values
        
        for i in range(50, n - 15):
            if closes[i] <= ema20[i]: continue
            # 1. Base lookback 15 to 25 days:
            b_high = max(highs[i-20:i])
            b_low = min(lows[i-20:i])
            depth = (b_high - b_low) / b_high
            if depth > 0.16: continue # Must be compact base
            
            # 2. Last 3 days had range contraction (range[i-1] < range[i-2])
            if not (ranges[i-1] < ranges[i-2] * 1.05 and ranges[i-2] < ranges[i-3] * 1.15):
                continue
                
            # 3. Volume dry up on prior 2 days
            if not (vols[i-1] < vol_sma[i-1] and vols[i-2] < vol_sma[i-2]):
                continue
                
            # 4. Day i Ignition Candle: High CLV (closing near top of bar >= 0.82)
            if clv[i] < 0.82: continue
            # Volume surge >= 1.6x
            if vols[i] < 1.6 * vol_sma[i]: continue
            # Breaking out or testing base high
            if closes[i] < b_high * 0.985: continue
            
            entry = closes[i] * 1.002
            sl = b_low * 0.996 # Stop loss at base floor (not 1-bar low!)
            t = simulate(df, i, entry, sl, target_mult=2.0, max_hold=20)
            if t: trades.append(t)
    return trades

def report(name, trades):
    total = len(trades)
    if total == 0:
        print(f"{name}: 0 trades")
        return
    wins = [t for t in trades if t['pnl_pct'] > 0]
    wr = len(wins) / total * 100
    total_gain = sum(t['pnl_pct'] for t in wins)
    total_loss = abs(sum(t['pnl_pct'] for t in trades if t['pnl_pct'] <= 0))
    pf = round(total_gain / total_loss, 2) if total_loss > 0 else 999.0
    r_multiples = [t['pnl_pct'] / t['risk_pct'] for t in trades if t['risk_pct'] > 0]
    exp_r = round(float(np.mean(r_multiples)), 3)
    avg_pnl = round(float(np.mean([t['pnl_pct'] for t in trades])) * 100, 2)
    print(f"{name:<45} | Trades: {total:<5} | Win Rate: {wr:.2f}% | PF: {pf:.2f} | Exp: {exp_r:+.2f}R | Avg PnL: {avg_pnl:+.2f}%")

if __name__ == '__main__':
    stocks = load_data()
    print("=" * 85)
    print("INVESTIGATION: HOW CANDLES AND STOP LOSS PLACEMENT DETERMINE THE EDGE")
    print("=" * 85)
    t_tight, t_atr = test_sl_comparison(stocks)
    report("7D Pullback with Razor-Tight SL (1-Bar Low)", t_tight)
    report("7D Pullback with ATR SL (1.4x ATR Cushion)", t_atr)
    
    t_ignition = test_candle_ignition_with_vdu(stocks)
    report("15-25D Base + 3D Range Decay + Ignition CLV", t_ignition)
    print("=" * 85)
