"""
scripts/audit_19_losers_geometry_and_rs.py
-------------------------------------------
Analyzes the 19 real-time losing trades:
1. Did they have a visible cup shape? (Quadratic U-shape curvature, left/right rim symmetry)
2. What was their actual Relative Strength (RS) vs NIFTY during the entry?
3. What was their trend status (Price vs 50 EMA, 200 EMA)?
"""

import os, json
import numpy as np
import pandas as pd
from collections import defaultdict

def build_extended_stock(sym):
    candles = []
    p_3y = f'data/ohlcv_3y/{sym}.json'
    if os.path.exists(p_3y):
        try:
            with open(p_3y) as fp: candles.extend(json.load(fp).get('candles', []))
        except: pass
    seen = set([c[0][:10] for c in candles])
    
    p_1m = f'data/ohlcv_1m_full/{sym}.json'
    if os.path.exists(p_1m):
        try:
            with open(p_1m) as fp:
                d = json.load(fp)
                daily = defaultdict(lambda: {'o': None, 'h': -float('inf'), 'l': float('inf'), 'c': None, 'v': 0})
                for c in d.get('candles', []):
                    day = c[0][:10]
                    if day not in seen:
                        o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
                        r = daily[day]
                        if r['o'] is None: r['o'] = o
                        if h > r['h']: r['h'] = h
                        if l < r['l']: r['l'] = l
                        r['c'] = cl
                        r['v'] += v
                for day in sorted(daily.keys()):
                    candles.append([day, daily[day]['o'], daily[day]['h'], daily[day]['l'], daily[day]['c'], int(daily[day]['v'])])
                    seen.add(day)
        except: pass

    p_oct = f'data/oct_2026_daily/{sym}.json'
    if os.path.exists(p_oct):
        try:
            with open(p_oct) as fp:
                for c in json.load(fp).get('candles', []):
                    day = c[0][:10]
                    if day not in seen:
                        candles.append([day, float(c[1]), float(c[2]), float(c[3]), float(c[4]), int(c[5])])
                        seen.add(day)
        except: pass

    candles.sort(key=lambda x: x[0])
    return candles

# Build NIFTY
n_candles = build_extended_stock('NIFTYBEES')
n_dates = [c[0][:10] for c in n_candles]
n_closes = {n_dates[i]: float(n_candles[i][4]) for i in range(len(n_dates))}

with open('data/oos_realtime_version_c_results.json') as fp:
    res = json.load(fp)

losers = [t for t in res['mode2_oos'] if not t['win']]

print(f"{'#':<3} {'Symbol':<12} {'Pattern':<18} {'Entry Date':<11} {'RS vs Nifty (60d)':<18} {'U-Shape Fit':<14} {'Price vs 50EMA':<15} {'Why Failed'}")
print("-" * 105)

for idx, t in enumerate(losers, 1):
    sym = t['sym']
    candles = build_extended_stock(sym)
    dates = [c[0][:10] for c in candles]
    closes = np.array([float(c[4]) for c in candles])
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    
    e_dt = t['entry_date']
    if e_dt not in dates: continue
    e_idx = dates.index(e_dt) - 1 # signal date
    
    # 1. Real RS vs NIFTY
    dt_now = dates[e_idx]
    dt_prev = dates[max(0, e_idx - 60)]
    s_ret = (closes[e_idx] - closes[max(0, e_idx - 60)]) / closes[max(0, e_idx - 60)]
    if dt_now in n_closes and dt_prev in n_closes:
        n_ret = (n_closes[dt_now] - n_closes[dt_prev]) / n_closes[dt_prev]
        rs_60 = (s_ret - n_ret) * 100
    else:
        rs_60 = 0.0

    # 2. U-Shape Curvature check (parabolic fit on 65-day base)
    base_window = closes[max(0, e_idx - 65) : e_idx]
    if len(base_window) >= 40:
        x_vals = np.linspace(-1, 1, len(base_window))
        # Parabolic fit: y = a*x^2 + b*x + c. For U-shape, a > 0
        poly = np.polyfit(x_vals, base_window, 2)
        curvature_a = poly[0]
        # Correlation with ideal parabola x^2
        ideal_u = x_vals**2
        corr = np.corrcoef(base_window, ideal_u)[0, 1]
        has_cup = (curvature_a > 0 and corr >= 0.40)
        u_label = f"U-Curv={corr:.2f}" if has_cup else f"Flat/V={corr:.2f}"
    else:
        u_label = "Short base"

    # 3. 50 EMA
    ema50 = pd.Series(closes).ewm(span=50).mean().values[e_idx]
    p_ema50 = f"+{(closes[e_idx]/ema50 - 1)*100:.1f}%" if closes[e_idx] > ema50 else f"{(closes[e_idx]/ema50 - 1)*100:.1f}%"

    why = t['exit_reason']
    if t['was_gap_loss']: why += " (Gap)"
    print(f"{idx:<3} {sym:<12} {t['pattern']:<18} {t['entry_date']:<11} {rs_60:+6.1f}%             {u_label:<14} {p_ema50:<15} {why}")
