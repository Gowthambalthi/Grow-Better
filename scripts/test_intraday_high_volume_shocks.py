"""
scripts/test_intraday_high_volume_shocks.py
--------------------------------------------
Tests whether extreme volume shocks and structural inside-bar patterns produce an intraday edge:
1. Extreme Volume Shock Trend Day (Morning Vol >= 3.5x average)
2. Inside Bar (Mother-Baby Candle) 15-min Breakout
3. NR4 / NR7 Micro-Compression Intraday Expansion
"""

import os
import sys
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

INTRADAY_FRICTION = 0.0008

TOP_SYMBOLS = [
    'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'BHARTIARTL',
    'AXISBANK', 'LT', 'MARUTI', 'KOTAKBANK', 'TATAMOTORS', 'BAJFINANCE',
    'ADANIENT', 'SUNPHARMA', 'BEL', 'HAL', 'DIXON', 'COALINDIA', 'TRENT',
    'M&M', 'TITAN', 'NTPC', 'POWERGRID', 'ULTRACEMCO', 'HINDUNILVR', 'ITC',
    'ASIANPAINT', 'BAJAJFINSV', 'HDFCLIFE', 'JSWSTEEL', 'TATASTEEL', 'VEDL',
    'BPCL', 'IOC', 'ONGC', 'HEROMOTOCO', 'EICHERMOT', 'DIVISLAB', 'CIPLA',
    'APOLLOHOSP', 'DRREDDY', 'CHOLAFIN', 'SHRIRAMFIN', 'MUTHOOTFIN', 'PFC',
    'RECLTD', 'BOSCHLTD', 'SIEMENS', 'ABB', 'CUMMINSIND', 'HAVELLS', 'VOLTAS',
    'PERSISTENT', 'COFORGE', 'MPHASIS', 'LTTS', 'TECHM', 'WIPRO', 'LTIM'
]

def wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def summarize(name, trades):
    total = len(trades)
    if total == 0:
        return {'strategy': name, 'trades': 0, 'win_rate': 0.0, 'pf': 0.0, 'expectancy_r': 0.0}
    wins = [t for t in trades if t['pnl_pct'] > 0]
    losses = [t for t in trades if t['pnl_pct'] <= 0]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)

    total_gain = sum(t['pnl_pct'] for t in wins)
    total_loss = abs(sum(t['pnl_pct'] for t in losses)) if losses else 1e-6
    pf = total_gain / total_loss if total_loss > 0 else 999.0
    r_vals = [t['r'] for t in trades]
    expectancy_r = np.mean(r_vals) if r_vals else 0.0

    return {
        'strategy': name,
        'trades': total,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 2),
        'wilson_95_ci': [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        'profit_factor': round(pf, 2),
        'expectancy_r': round(expectancy_r, 2),
        'avg_pnl': round(np.mean([t['pnl_pct'] for t in trades]), 3)
    }

def load_data():
    dataset = {}
    for sym in TOP_SYMBOLS:
        p = f"data/ohlcv_15m/{sym}.json"
        if not os.path.exists(p): continue
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            c = d.get('candles', [])
            sessions = {}
            for row in c:
                ts = str(row[0])
                date_str = ts.split(' ')[0]
                time_str = ts.split(' ')[1] if ' ' in ts else ''
                bar = {
                    'time': time_str,
                    'open': float(row[1]),
                    'high': float(row[2]),
                    'low': float(row[3]),
                    'close': float(row[4]),
                    'volume': float(row[5])
                }
                if date_str not in sessions: sessions[date_str] = []
                sessions[date_str].append(bar)
            dataset[sym] = sessions
        except Exception:
            continue
    return dataset

def test_extreme_volume_shocks(dataset):
    """
    Test 1: Extreme Morning Volume Shock (Bar 0 Volume >= 3.5x average)
    Only trade stocks on days when institutions are aggressively entering in the first 15 minutes!
    """
    trades = []
    for sym, sessions in dataset.items():
        for date_str, bars in sessions.items():
            if len(bars) < 15: continue
            avg_vol = np.mean([b['volume'] for b in bars])
            bar0 = bars[0]
            
            # Extreme volume shock
            if bar0['volume'] >= 3.5 * avg_vol and bar0['close'] > bar0['open']:
                entry = bars[1]['open']
                sl = bar0['low'] * 0.998
                risk = entry - sl
                if 0.003 <= (risk / entry) <= 0.020:
                    target = entry + 1.5 * risk
                    for m in range(1, len(bars)):
                        mb = bars[m]
                        if mb['low'] <= sl:
                            pnl = (sl - entry) / entry - INTRADAY_FRICTION
                            trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                            break
                        elif mb['high'] >= target:
                            pnl = (target - entry) / entry - INTRADAY_FRICTION
                            trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                            break
                        elif m == len(bars) - 1 or mb['time'] >= '15:10':
                            pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                            trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                            break
    return summarize("1. Extreme Morning Volume Shock (Bar 0 Vol >= 3.5x)", trades)

def test_inside_bar_15m(dataset):
    """
    Test 2: Inside Bar (Mother-Child Candle) at Morning Session:
    - Bar 1 (09:30-09:45) is COMPLETELY INSIDE Bar 0 (09:15-09:30)
    - Breakout occurs on Bar 2 or Bar 3 above Bar 0 High
    - SL: Low of Inside Bar (Bar 1)
    - Target: 1:2.0 R:R
    """
    trades = []
    for sym, sessions in dataset.items():
        for date_str, bars in sessions.items():
            if len(bars) < 15: continue
            bar0 = bars[0]  # Mother
            bar1 = bars[1]  # Child / Inside Bar
            
            # Inside bar condition: Bar 1 High < Bar 0 High and Bar 1 Low > Bar 0 Low
            if bar1['high'] <= bar0['high'] and bar1['low'] >= bar0['low']:
                # Wait for breakout of Mother bar high
                for k in range(2, min(6, len(bars) - 1)):
                    b = bars[k]
                    if b['high'] > bar0['high']:
                        entry = max(b['open'], bar0['high'])
                        sl = bar1['low'] * 0.998  # Tight SL at low of inside bar
                        risk = entry - sl
                        if 0.003 <= (risk / entry) <= 0.015:
                            target = entry + 2.0 * risk
                            for m in range(k, len(bars)):
                                mb = bars[m]
                                if mb['low'] <= sl:
                                    pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                    trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['high'] >= target:
                                    pnl = (target - entry) / entry - INTRADAY_FRICTION
                                    trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                    pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                    trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                            break
    return summarize("2. 15-Min Inside Bar (Mother-Child) Breakout (2.0R Target)", trades)

if __name__ == '__main__':
    dataset = load_data()
    print("Testing Volume Shock & Inside Bar Models...\n")
    r1 = test_extreme_volume_shocks(dataset)
    print(f"* {r1['strategy']}: WR={r1['win_rate']}%, PF={r1['profit_factor']}, E(R)={r1['expectancy_r']}R, Trades={r1['trades']}")
    r2 = test_inside_bar_15m(dataset)
    print(f"* {r2['strategy']}: WR={r2['win_rate']}%, PF={r2['profit_factor']}, E(R)={r2['expectancy_r']}R, Trades={r2['trades']}")
