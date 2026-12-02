"""
scripts/diagnose_realtime_failure.py
------------------------------------
Diagnoses why the system succeeded over 3 years but failed in the real-time window
(September 16 to October 30, 2026).
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from collections import defaultdict
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock
from scripts.test_upgraded_engine_on_realtime import scan_symbol_oos

def main():
    n_candles = build_extended_stock('NIFTYBEES')
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_highs = np.array([float(c[2]) for c in n_candles])
    n_lows = np.array([float(c[3]) for c in n_candles])
    n_vols = np.array([float(c[5]) for c in n_candles])
    n_ema20 = pd.Series(n_closes).ewm(span=20).mean().values
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values

    n_dict = {}
    for i in range(len(n_dates)):
        n_dict[n_dates[i]] = {
            'close': n_closes[i],
            'ema20': n_ema20[i],
            'ema50': n_ema50[i],
            'bull50': bool(n_closes[i] > n_ema50[i]),
            'bull20': bool(n_closes[i] > n_ema20[i]),
            'ret_5d': (n_closes[i] - n_closes[max(0, i-5)]) / n_closes[max(0, i-5)] * 100
        }

    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Get all OOS trades
    trades = []
    n_map = {d: {'close': n_dict[d]['close'], 'bull': n_dict[d]['bull50']} for d in n_dates}
    for s in symbols:
        trades.extend(scan_symbol_oos(s, n_map, require_nifty_bull=False))

    print(f"Total OOS Trades: {len(trades)}")
    
    # Analyze entry date distribution
    entry_dates = defaultdict(list)
    for t in trades:
        entry_dates[t['entry_date']].append(t)

    print("\n--- Trade Clusters by Entry Date ---")
    for d in sorted(entry_dates.keys()):
        batch = entry_dates[d]
        n_stat = n_dict.get(d, {})
        n_c = n_stat.get('close', 0)
        n_b50 = n_stat.get('bull50', False)
        n_b20 = n_stat.get('bull20', False)
        n_5d = n_stat.get('ret_5d', 0)
        
        wins = len([t for t in batch if t['win']])
        losses = len([t for t in batch if not t['win']])
        pnl = sum([t['pnl_pct'] for t in batch])
        print(f"Date: {d} | Trades: {len(batch):>2} ({wins}W / {losses}L) | PnL: {pnl:+6.2f}% | NIFTY: {n_c:.1f} (5d Ret: {n_5d:+.1f}%, >EMA50: {n_b50}, >EMA20: {n_b20})")
        for t in batch:
            print(f"    -> {t['sym']:<10} | {t['pattern']:<20} | PnL: {t['pnl_pct']:+6.2f}% | Exit: {t['exit_date']} ({t['exit_reason']})")

    # Let's inspect market breadth across the universe in late Sept 2026
    print("\n--- Market Breadth Analysis During Real-Time Window ---")
    daily_breadth = defaultdict(lambda: {'above_20': 0, 'above_50': 0, 'total': 0})
    for s in symbols[:200]: # Sample 200 stocks
        c = build_extended_stock(s)
        if len(c) < 100: continue
        dts = [x[0][:10] for x in c]
        cls = np.array([float(x[4]) for x in c])
        e20 = pd.Series(cls).ewm(span=20).mean().values
        e50 = pd.Series(cls).ewm(span=50).mean().values
        for idx in range(len(dts)):
            dt = dts[idx]
            if '2026-09-15' <= dt <= '2026-10-30':
                daily_breadth[dt]['total'] += 1
                if cls[idx] > e20[idx]: daily_breadth[dt]['above_20'] += 1
                if cls[idx] > e50[idx]: daily_breadth[dt]['above_50'] += 1

    for dt in sorted(daily_breadth.keys()):
        tot = daily_breadth[dt]['total']
        p20 = daily_breadth[dt]['above_20'] / tot * 100 if tot else 0
        p50 = daily_breadth[dt]['above_50'] / tot * 100 if tot else 0
        print(f"{dt}: % Stocks > 20 EMA: {p20:5.1f}% | % Stocks > 50 EMA: {p50:5.1f}%")

if __name__ == '__main__':
    main()
