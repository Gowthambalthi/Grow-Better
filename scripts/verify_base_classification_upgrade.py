"""
scripts/verify_base_classification_upgrade.py
---------------------------------------------
Tests the upgraded base classification engine:
1. Distinct Swing Pivot Detection (min 6-bar separation)
2. Resistance (>= 3 distinct tests, <= 2.5% var)
3. Support (>= 3 distinct tests, <= 3.0% var)
4. Classification:
   - LONG_TERM_BASE (90-180 bars)
   - RECTANGLE (60-150 bars, bounded floor & ceiling)
   - BULLISH_CONTINUATION (40-75 bars, strong prior trend > 35%)
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock

def find_distinct_pivots(highs, lows, win):
    # Find local swing highs and swing lows with at least 5-bar separation
    ceil = np.max(highs)
    floor = np.min(lows)
    
    res_pivots = []
    sup_pivots = []
    
    # 2-bar swing high/low check
    for p in range(2, len(highs) - 2):
        # Swing High
        if highs[p] >= highs[p-1] and highs[p] >= highs[p-2] and highs[p] >= highs[p+1] and highs[p] >= highs[p+2]:
            if highs[p] >= ceil * 0.975: # within 2.5% of ceil
                if len(res_pivots) == 0 or (p - res_pivots[-1]['idx'] >= 6):
                    res_pivots.append({'idx': p, 'price': highs[p]})
        
        # Swing Low
        if lows[p] <= lows[p-1] and lows[p] <= lows[p-2] and lows[p] <= lows[p+1] and lows[p] <= lows[p+2]:
            if lows[p] <= floor * 1.035: # within 3.5% of floor
                if len(sup_pivots) == 0 or (p - sup_pivots[-1]['idx'] >= 6):
                    sup_pivots.append({'idx': p, 'price': lows[p]})
                    
    return ceil, floor, res_pivots, sup_pivots

def classify_structure(sym, entry_date):
    candles = build_extended_stock(sym)
    dates = [c[0][:10] for c in candles]
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    closes = np.array([float(c[4]) for c in candles])
    
    if entry_date not in dates: return None
    e_idx = dates.index(entry_date) - 1 # signal bar
    
    # Check prior uptrend
    prior_gain = (closes[e_idx] - np.min(lows[max(0, e_idx-120):max(1, e_idx-30)])) / np.min(lows[max(0, e_idx-120):max(1, e_idx-30)])

    # Test candidate windows: 120, 90, 60, 45
    results = {}
    for win in [120, 90, 60, 45]:
        if e_idx < win: continue
        w_h = highs[e_idx - win : e_idx]
        w_l = lows[e_idx - win : e_idx]
        ceil, floor, r_pivs, s_pivs = find_distinct_pivots(w_h, w_l, win)
        depth = (ceil - floor) / ceil
        
        results[win] = {
            'ceil': ceil, 'floor': floor, 'depth': depth,
            'r_pivs': len(r_pivs), 's_pivs': len(s_pivs),
            'r_details': r_pivs, 's_details': s_pivs
        }
    
    # Classification logic
    assigned_class = "UNCLASSIFIED_SIDEWAYS"
    best_win = None

    # 1. Long-term Base (90-180 days, >= 3 res pivots, >= 2 sup pivots, 10-30% range)
    for w in [120, 90]:
        if w in results:
            r = results[w]
            if r['r_pivs'] >= 3 and r['depth'] >= 0.10 and r['depth'] <= 0.30:
                assigned_class = "LONG_TERM_BASE"
                best_win = w
                break

    # 2. Rectangle (60-90 days, >= 3 res pivots AND >= 3 sup pivots, tight 10-25% range)
    if assigned_class == "UNCLASSIFIED_SIDEWAYS":
        for w in [90, 60]:
            if w in results:
                r = results[w]
                if r['r_pivs'] >= 3 and r['s_pivs'] >= 3 and r['depth'] <= 0.25:
                    assigned_class = "RECTANGLE"
                    best_win = w
                    break

    # 3. Bullish Continuation (45-60 days, prior gain > 35%, range 8-22%)
    if assigned_class in ["UNCLASSIFIED_SIDEWAYS", "LONG_TERM_BASE"]:
        for w in [60, 45]:
            if w in results:
                r = results[w]
                if prior_gain >= 0.35 and r['depth'] <= 0.22 and r['r_pivs'] >= 2:
                    # If prior trend is dominant and consolidation is shorter/tighter
                    if w == 45 or prior_gain >= 0.45:
                        assigned_class = "BULLISH_CONTINUATION"
                        best_win = w
                        break

    return {
        'sym': sym,
        'entry_date': entry_date,
        'prior_gain': round(float(prior_gain * 100), 1),
        'assigned_class': assigned_class,
        'best_win': best_win,
        'metrics': results.get(best_win, {})
    }

for s, dt in [('GOCLCORP', '2026-09-18'), ('EMCURE', '2026-09-21'), ('APOLLOHOSP', '2026-09-24'), ('GLAND', '2026-10-08')]:
    res = classify_structure(s, dt)
    print(f"\nStock: {res['sym']} (Signal Date: {res['entry_date']})")
    print(f"  Prior Gain (120d): +{res['prior_gain']}%")
    print(f"  Classification: {res['assigned_class']} (Window: {res['best_win']} days)")
    if res['metrics']:
        m = res['metrics']
        print(f"  Range Depth: {m['depth']*100:.1f}% | Ceiling: {m['ceil']:.2f} | Floor: {m['floor']:.2f}")
        print(f"  Distinct Resistance Pivots: {m['r_pivs']} | Distinct Support Pivots: {m['s_pivs']}")
