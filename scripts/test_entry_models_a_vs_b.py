"""
scripts/test_entry_models_a_vs_b.py
-----------------------------------
Compares:
Model A: Buy at Breakout Candle Close
Model B: Buy on Retest Limit Order (within 1.5% of Pivot Resistance)
"""

import os, json, glob
import numpy as np
import pandas as pd

OHLCV_DIR = "data/ohlcv_3y"
FRICTION = 0.0028

files = glob.glob(os.path.join(OHLCV_DIR, "*.json"))
files = [f for f in files if "NIFTYBEES" not in f][:300]

def test_models_on_sym(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp)['candles']
        if len(c) < 220: return []
        dates = [x[0][:10] for x in c]
        opens = np.array([float(x[1]) for x in c])
        highs = np.array([float(x[2]) for x in c])
        lows = np.array([float(x[3]) for x in c])
        closes = np.array([float(x[4]) for x in c])
        vols = np.array([float(x[5]) for x in c])
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        results = []
        for i in range(85, len(dates) - 26):
            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i-1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.6: continue

            w_h = highs[i-70:i]
            w_l = lows[i-70:i]
            pivot = np.max(w_h)
            depth = (pivot - np.min(w_l)) / pivot
            if depth < 0.10 or depth > 0.35: continue

            # Breakout:
            if c_now > pivot and closes[i-1] <= pivot * 1.008:
                # ---------------------------------------------
                # MODEL A: Buy on Breakout Close (Day i Close)
                # ---------------------------------------------
                entry_a = c_now * (1.0 + FRICTION / 2.0)
                stop_a = pivot * 0.960 # 4% below pivot
                pnl_a = None
                for k in range(i + 1, min(i + 26, len(dates))):
                    if lows[k] <= stop_a:
                        pnl_a = (stop_a - entry_a) / entry_a
                        break
                    if highs[k] >= entry_a * 1.08:
                        pnl_a = 0.08
                        break
                if pnl_a is None:
                    pnl_a = (closes[min(i + 25, len(dates) - 1)] - entry_a) / entry_a

                # ---------------------------------------------
                # MODEL B: Buy on Retest Limit (within 1.5% of pivot)
                # ---------------------------------------------
                entry_b = pivot * 1.015
                stop_b = pivot * 0.960 # 4% below pivot
                filled_b = False
                pnl_b = None
                fill_k = None
                for k in range(i + 1, min(i + 5, len(dates))):
                    if lows[k] <= entry_b:
                        filled_b = True
                        fill_k = k
                        break
                if filled_b:
                    for k in range(fill_k, min(fill_k + 25, len(dates))):
                        if lows[k] <= stop_b:
                            pnl_b = (stop_b - entry_b) / entry_b
                            break
                        if highs[k] >= entry_b * 1.08:
                            pnl_b = 0.08
                            break
                    if pnl_b is None:
                        pnl_b = (closes[min(fill_k + 24, len(dates) - 1)] - entry_b) / entry_b

                results.append({
                    'sym': sym, 'date': dates[i], 'pivot': pivot, 'c_now': c_now,
                    'pnl_a': pnl_a, 'win_a': pnl_a > 0 if pnl_a is not None else False,
                    'filled_b': filled_b, 'pnl_b': pnl_b, 'win_b': pnl_b > 0 if pnl_b is not None else False
                })
        return results
    except: return []

all_res = []
for f in files: all_res.extend(test_models_on_sym(f))

tot_a = len(all_res)
wins_a = sum(1 for x in all_res if x['win_a'])
pnls_a = [x['pnl_a'] for x in all_res if x['pnl_a'] is not None]

print(f"Total Breakouts Evaluated: {tot_a}")
print(f"Model A (Breakout Close): Win Rate: {wins_a/tot_a*100:.2f}% | Avg Trade Return: {np.mean(pnls_a)*100:+.2f}%")

retest_trades = [x for x in all_res if x['filled_b']]
tot_b = len(retest_trades)
wins_b = sum(1 for x in retest_trades if x['win_b'])
pnls_b = [x['pnl_b'] for x in retest_trades if x['pnl_b'] is not None]

print(f"Model B (Retest Limit):   Fills: {tot_b}/{tot_a} ({tot_b/tot_a*100:.1f}%) | Win Rate: {wins_b/tot_b*100:.2f}% | Avg Trade Return: {np.mean(pnls_b)*100:+.2f}%")
