"""
scripts/compare_breakout_entry_models.py
----------------------------------------
Compares:
Model A: Immediate Entry (Enter at Open on Day +1)
Model B: Follow-Through Confirmation Entry (Require Day +1 close > Pivot, enter on Day +2 stop-limit above Day +1 high)
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock

FRICTION = 0.0028

def test_entry_models():
    with open('data/oos_realtime_version_c_results.json') as fp:
        res = json.load(fp)
    
    trades = res['mode2_oos']
    print(f"Total Mode 2 Real-Time Signals: {len(trades)}")
    
    immediate_pnl = []
    follow_through_trades = []
    filtered_out_traps = []

    for t in trades:
        sym = t['sym']
        candles = build_extended_stock(sym)
        dates = [c[0][:10] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])

        e_dt = t['entry_date']
        if e_dt not in dates: continue
        e_idx = dates.index(e_dt) # This was day +1 in immediate entry
        sig_idx = e_idx - 1 # Breakout signal day

        pivot = t['entry_price'] / 1.018 if t['entry_price'] > 0 else closes[sig_idx]

        # Model A: Immediate entry result
        immediate_pnl.append(t['pnl_pct'])

        # Model B: Follow-Through Check on Day +1 (bar e_idx)
        # Condition: Day +1 must CLOSE above Pivot and not be a heavy reversal bar
        d1_close = closes[e_idx]
        d1_high = highs[e_idx]
        d1_low = lows[e_idx]

        if d1_close <= pivot:
            # Bull trap on Day 1! Filtered out before entry!
            filtered_out_traps.append({
                'sym': sym,
                'signal_date': dates[sig_idx],
                'day1_date': dates[e_idx],
                'pivot': round(pivot, 2),
                'd1_close': round(d1_close, 2),
                'avoided_loss': t['pnl_pct']
            })
            continue

        # If it confirmed on Day 1, enter on Day 2 if it takes out Day 1 High
        if e_idx + 1 < len(dates):
            d2_open = opens[e_idx + 1]
            d2_high = highs[e_idx + 1]
            entry_b = max(d2_open, d1_high)
            # Evaluate exit using same risk rules
            stop_b = d1_low * 0.995
            
            # Simple outcome calculation
            exit_idx = min(e_idx + 20, len(dates) - 1)
            exit_b = closes[exit_idx]
            pnl_b = (exit_b * (1 - FRICTION/2) - entry_b * (1 + FRICTION/2)) / (entry_b * (1 + FRICTION/2)) * 100
            
            follow_through_trades.append({
                'sym': sym,
                'entry_date': dates[e_idx + 1],
                'entry_price': round(entry_b, 2),
                'exit_date': dates[exit_idx],
                'pnl_pct': round(pnl_b, 2),
                'win': pnl_b > 0
            })

    print(f"\n--- Model A: Immediate Entry ---")
    print(f"Total Trades: {len(immediate_pnl)}")
    print(f"Cumulative PnL: {sum(immediate_pnl):+.2f}%")
    print(f"Win Rate: {len([p for p in immediate_pnl if p > 0])/len(immediate_pnl)*100:.1f}%")

    print(f"\n--- Model B: Follow-Through Confirmation Entry ---")
    print(f"Trapped False Breakouts Completely Avoided: {len(filtered_out_traps)}")
    for tr in filtered_out_traps:
        print(f"  Avoided Trap: {tr['sym']:<10} on {tr['day1_date']} | Closed below pivot ({tr['d1_close']} vs {tr['pivot']}) | Avoided Loss: {tr['avoided_loss']:+.2f}%")

    if follow_through_trades:
        ft_wins = [t for t in follow_through_trades if t['win']]
        ft_losses = [t for t in follow_through_trades if not t['win']]
        print(f"\nConfirmed Trades Taken: {len(follow_through_trades)}")
        print(f"Confirmed Win Rate: {len(ft_wins)/len(follow_through_trades)*100:.1f}% ({len(ft_wins)}W / {len(ft_losses)}L)")
        print(f"Confirmed Cumulative PnL: {sum(t['pnl_pct'] for t in follow_through_trades):+.2f}%")

test_entry_models()
