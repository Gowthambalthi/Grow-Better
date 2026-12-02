"""
scripts/plot_realtime_losers.py
--------------------------------
Plots high-resolution candlestick charts for the top real-time losing trades
detected on the out-of-sample forward dataset (September-October 2026).
"""

import os, json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import matplotlib.patches as patches
import pandas as pd
import numpy as np
from datetime import datetime
from collections import defaultdict

ARTIFACT_DIR = "C:/Users/goutham/.gemini/antigravity/brain/9c0e395d-4da1-41cb-8c07-6407a7c69969"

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

def plot_trade(sym, trade, rank):
    candles = build_extended_stock(sym)
    if not candles: return
    
    dates = [c[0][:10] for c in candles]
    opens = np.array([float(c[1]) for c in candles])
    highs = np.array([float(c[2]) for c in candles])
    lows = np.array([float(c[3]) for c in candles])
    closes = np.array([float(c[4]) for c in candles])
    vols = np.array([float(c[5]) for c in candles])

    entry_dt = trade['entry_date']
    exit_dt = trade['exit_date']

    if entry_dt not in dates: return
    e_idx = dates.index(entry_dt)
    start_idx = max(0, e_idx - 65)
    end_idx = min(len(dates), e_idx + 18)

    sub_dates = dates[start_idx:end_idx]
    sub_opens = opens[start_idx:end_idx]
    sub_highs = highs[start_idx:end_idx]
    sub_lows = lows[start_idx:end_idx]
    sub_closes = closes[start_idx:end_idx]
    sub_vols = vols[start_idx:end_idx]
    
    x = np.arange(len(sub_dates))
    
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3.2, 1]}, facecolor='#0d1117')
    ax1.set_facecolor('#0d1117')
    ax2.set_facecolor('#0d1117')

    # Draw candlesticks
    for i in range(len(sub_dates)):
        c_open, c_close, c_high, c_low = sub_opens[i], sub_closes[i], sub_highs[i], sub_lows[i]
        is_bull = c_close >= c_open
        color = '#26a69a' if is_bull else '#ef5350'
        ax1.plot([i, i], [c_low, c_high], color=color, linewidth=1.2, zorder=2)
        h_body = max(abs(c_close - c_open), (c_high - c_low) * 0.01)
        b_bottom = min(c_open, c_close)
        rect = patches.Rectangle((i - 0.35, b_bottom), 0.7, h_body, facecolor=color, edgecolor=color, zorder=3)
        ax1.add_patch(rect)
        ax2.bar(i, sub_vols[i], color=color, width=0.7, alpha=0.7, zorder=2)

    # Moving averages
    ema20 = pd.Series(closes).ewm(span=20).mean().values[start_idx:end_idx]
    ema50 = pd.Series(closes).ewm(span=50).mean().values[start_idx:end_idx]
    ax1.plot(x, ema20, color='#388bfd', linewidth=1.2, label='20 EMA', alpha=0.9)
    ax1.plot(x, ema50, color='#d29922', linewidth=1.2, label='50 EMA', alpha=0.9)

    # Entry Marker
    e_local = e_idx - start_idx
    entry_p = trade['entry_price']
    stop_p = trade['stop_price']
    ax1.scatter([e_local], [entry_p], color='#58a6ff', s=120, zorder=5, marker='^', label=f'Entry: ₹{entry_p}')
    ax1.axhline(stop_p, color='#f85149', linestyle='--', linewidth=1.5, alpha=0.85, label=f'Stop Loss: ₹{stop_p}')

    # Exit Marker
    if exit_dt in sub_dates:
        ex_local = sub_dates.index(exit_dt)
        exit_p = trade['exit_price']
        exit_r = trade['exit_reason']
        ax1.scatter([ex_local], [exit_p], color='#ff7b72', s=120, zorder=5, marker='v', label=f'Exit ({exit_r}): ₹{exit_p}')
        # Highlight trade duration
        ax1.axvspan(e_local, ex_local, color='#ff7b72', alpha=0.08)

    p_pnl = trade['pnl_pct']
    p_pat = trade['pattern']
    p_exr = trade['exit_reason']
    p_exp = trade['exit_price']
    title_txt = f"Real-Time Loser #{rank}: NSE:{sym} | Pattern: {p_pat} | PnL: {p_pnl:+.2f}%\nEntry: {trade['entry_date']} @ ₹{entry_p} | Exit: {trade['exit_date']} @ ₹{p_exp} ({p_exr})"
    ax1.set_title(title_txt, color='#f0f6fc', fontsize=12, fontweight='bold', pad=12)
    ax1.grid(True, color='#21262d', linestyle='--', alpha=0.5)
    ax2.grid(True, color='#21262d', linestyle='--', alpha=0.5)

    step = max(1, len(sub_dates) // 10)
    ax1.set_xticks(x[::step])
    ax1.set_xticklabels([sub_dates[i] for i in range(0, len(sub_dates), step)], color='#8b949e', rotation=20)
    ax2.set_xticks(x[::step])
    ax2.set_xticklabels([sub_dates[i] for i in range(0, len(sub_dates), step)], color='#8b949e', rotation=20)
    ax1.tick_params(colors='#8b949e')
    ax2.tick_params(colors='#8b949e')
    ax1.legend(loc='upper left', facecolor='#161b22', edgecolor='#30363d', labelcolor='#c9d1d9', fontsize=9)

    out_file = f"{ARTIFACT_DIR}/realtime_loser_{rank:02d}_{sym.lower()}.png"
    plt.tight_layout()
    plt.savefig(out_file, dpi=120, facecolor='#0d1117')
    plt.close()
    print(f"Generated chart: {out_file}")

def main():
    with open('data/oos_realtime_version_c_results.json') as fp:
        res = json.load(fp)
    losers = [t for t in res['mode2_oos'] if not t['win']]
    losers.sort(key=lambda x: x['pnl_pct'])

    for idx, t in enumerate(losers[:5], 1):
        plot_trade(t['sym'], t, idx)

if __name__ == '__main__':
    main()
