"""
scripts/detailed_live_and_3y_study.py
Full Study on the Top 3 Strategies:
1. Qullamaggie HTF Breakout
2. Qullamaggie 10/20 EMA Pullback
3. Master Regime-Gated Hybrid (100% Cash when Nifty < 20 EMA)
"""

import os
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

# Load Nifty Daily
with open('data/ohlcv_3y/NIFTYBEES.json') as f:
    n_candles = json.load(f)['candles']
n_dates = [c[0] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema20 = pd.Series(n_closes).ewm(span=20).mean().values
n_regime = {n_dates[i]: (n_closes[i] > n_ema20[i]) for i in range(len(n_dates))}

with open(FILTERED_FILE) as f:
    symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

results = {
    '1. Qullamaggie HTF Breakout': [],
    '2. Qullamaggie EMA Pullback': [],
    '3. Master Regime-Gated Hybrid': []
}

for sym in symbols:
    p = f"{OHLCV_3Y_DIR}/{sym}.json"
    if not os.path.exists(p):
        continue
    try:
        with open(p) as f:
            candles = json.load(f).get('candles', [])
    except:
        continue
    if len(candles) < 250:
        continue

    dates = [c[0] for c in candles]
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    closes = np.array([float(c[4]) for c in candles])
    opens = np.array([float(c[1]) for c in candles])
    volumes = np.array([float(c[5]) for c in candles])

    ema10 = pd.Series(closes).ewm(span=10).mean().values
    ema20 = pd.Series(closes).ewm(span=20).mean().values
    ema50 = pd.Series(closes).ewm(span=50).mean().values
    vol_ma20 = pd.Series(volumes).rolling(20).mean().values

    # Scan 3Y
    for i in range(150, len(closes) - 25):
        entry_date = dates[i]
        is_nifty_bull = n_regime.get(entry_date, True)

        # Baseline: Moving average stack (Price > 10 EMA > 20 EMA > 50 EMA)
        if not (closes[i] > ema10[i] and ema10[i] > ema20[i] and ema20[i] > ema50[i]):
            continue

        gain_40d = (closes[i] - closes[i-40]) / closes[i-40]
        if gain_40d < 0.15:
            continue

        entry = closes[i]

        # ---------------------------------------------
        # SETUP 1: HTF Breakout (Breaking 10-day high with volume)
        # ---------------------------------------------
        is_break = (closes[i] > np.max(highs[i-10:i]))
        vol_spike = volumes[i] > 1.25 * vol_ma20[i] if not np.isnan(vol_ma20[i]) else False

        if is_break and vol_spike:
            sl = np.min(lows[i-2:i+1]) * 0.995
            risk = entry - sl
            risk_pct = risk / entry
            if 0.015 <= risk_pct <= 0.055:
                curr_sl = sl
                p1 = False
                p1_ret = 0.0
                done = False
                for d in range(1, 25):
                    if d >= 3 and highs[i+d] >= entry + 1.5 * risk and not p1:
                        p1 = True
                        p1_ret = (highs[i+d] - entry) / entry
                        curr_sl = max(curr_sl, entry)

                    if lows[i+d] <= curr_sl:
                        l_ret = (curr_sl - entry) / entry
                        tot_ret = (0.5 * p1_ret + 0.5 * l_ret) if p1 else l_ret
                        r_tot = tot_ret / risk_pct
                        results['1. Qullamaggie HTF Breakout'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': is_nifty_bull})
                        if is_nifty_bull:
                            results['3. Master Regime-Gated Hybrid'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': True})
                        done = True
                        break

                    if d >= 5 and p1 and closes[i+d] < ema10[i+d]:
                        r_ret = (closes[i+d] - entry) / entry
                        tot_ret = 0.5 * p1_ret + 0.5 * r_ret
                        r_tot = tot_ret / risk_pct
                        results['1. Qullamaggie HTF Breakout'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': is_nifty_bull})
                        if is_nifty_bull:
                            results['3. Master Regime-Gated Hybrid'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': True})
                        done = True
                        break

                if not done:
                    f_ret = (closes[i+24] - entry) / entry
                    tot_ret = (0.5 * p1_ret + 0.5 * f_ret) if p1 else f_ret
                    r_tot = tot_ret / risk_pct
                    results['1. Qullamaggie HTF Breakout'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': is_nifty_bull})
                    if is_nifty_bull:
                        results['3. Master Regime-Gated Hybrid'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': True})

        # ---------------------------------------------
        # SETUP 2: 10/20 EMA Pullback Bounce
        # ---------------------------------------------
        is_dip_bounce = (lows[i] <= ema10[i] * 1.008 and closes[i] > ema10[i] and closes[i] > opens[i])
        if is_dip_bounce:
            sl = np.min(lows[i-2:i+1]) * 0.995
            risk = entry - sl
            risk_pct = risk / entry
            if 0.015 <= risk_pct <= 0.055:
                curr_sl = sl
                p1 = False
                p1_ret = 0.0
                done = False
                for d in range(1, 25):
                    if d >= 3 and highs[i+d] >= entry + 1.5 * risk and not p1:
                        p1 = True
                        p1_ret = (highs[i+d] - entry) / entry
                        curr_sl = max(curr_sl, entry)

                    if lows[i+d] <= curr_sl:
                        l_ret = (curr_sl - entry) / entry
                        tot_ret = (0.5 * p1_ret + 0.5 * l_ret) if p1 else l_ret
                        r_tot = tot_ret / risk_pct
                        results['2. Qullamaggie EMA Pullback'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': is_nifty_bull})
                        if is_nifty_bull:
                            results['3. Master Regime-Gated Hybrid'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': True})
                        done = True
                        break

                    if d >= 5 and p1 and closes[i+d] < ema10[i+d]:
                        r_ret = (closes[i+d] - entry) / entry
                        tot_ret = 0.5 * p1_ret + 0.5 * r_ret
                        r_tot = tot_ret / risk_pct
                        results['2. Qullamaggie EMA Pullback'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': is_nifty_bull})
                        if is_nifty_bull:
                            results['3. Master Regime-Gated Hybrid'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': True})
                        done = True
                        break

                if not done:
                    f_ret = (closes[i+24] - entry) / entry
                    tot_ret = (0.5 * p1_ret + 0.5 * f_ret) if p1 else f_ret
                    r_tot = tot_ret / risk_pct
                    results['2. Qullamaggie EMA Pullback'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': is_nifty_bull})
                    if is_nifty_bull:
                        results['3. Master Regime-Gated Hybrid'].append({'r': r_tot, 'ret': tot_ret, 'win': 1 if r_tot > 0 else 0, 'bull': True})

print("="*105)
print("             DEEP-DIVE 3-YEAR AUDIT OF TOP 3 HIGH-EXPECTANCY STRATEGIES            ")
print("="*105)
print(f"{'Strategy Name':<35} {'Trades':<8} {'Win Rate':<10} {'Profit Factor':<15} {'Total Edge':<12} {'Avg Win %':<12} {'Avg Loss %'}")
print("-" * 105)
for name, data in results.items():
    if not data:
        continue
    df = pd.DataFrame(data)
    wins = df[df['r'] > 0]
    losses = df[df['r'] <= 0]
    wr = len(wins) / len(df) * 100
    gw = wins['r'].sum()
    gl = abs(losses['r'].sum())
    pf = gw / gl if gl > 0 else 0
    tot_r = df['r'].sum()
    aw = wins['ret'].mean() * 100
    al = losses['ret'].mean() * 100
    print(f"{name:<35} {len(df):<8} {wr:<9.1f}% {pf:<15.2f} {tot_r:+9.1f}R {aw:+10.2f}% {al:10.2f}%")
print("="*105)
