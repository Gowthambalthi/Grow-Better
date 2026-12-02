"""
scripts/plot_isolated_pattern_losers.py
---------------------------------------
Plots candlestick charts for representative losers of each pattern.
"""

import os, json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import pandas as pd
import numpy as np

ARTIFACT_DIR = "C:/Users/goutham/.gemini/antigravity/brain/9c0e395d-4da1-41cb-8c07-6407a7c69969"
OHLCV_DIR = "data/ohlcv_3y"

losers_to_plot = [
    {'sym': 'VIMTALABS', 'pat': 'CUP_AND_HANDLE', 'e_dt': '2025-04-04', 'ex_dt': '2025-04-04', 'e_p': 539.03, 'ex_p': 462.23, 'pnl': -14.49, 'reason': 'DAY1_INTRADAY_STOP'},
    {'sym': 'AMBUJACEM', 'pat': 'BULLISH_CONTINUATION', 'e_dt': '2024-06-04', 'ex_dt': '2024-06-04', 'e_p': 670.8, 'ex_p': 556.6, 'pnl': -17.26, 'reason': 'ELECTION_CRASH_DAY1_STOP'},
    {'sym': 'CSBBANK', 'pat': 'LONG_TERM_BASE', 'e_dt': '2025-04-04', 'ex_dt': '2025-04-07', 'e_p': 340.0, 'ex_p': 300.0, 'pnl': -12.01, 'reason': 'GAP_DOWN_STOP'},
    {'sym': 'BHARATFORG', 'pat': 'RECTANGLE', 'e_dt': '2026-08-10', 'ex_dt': '2026-08-10', 'e_p': 2278.8, 'ex_p': 2093.1, 'pnl': -8.41, 'reason': 'DAY1_INTRADAY_STOP'},
    {'sym': 'ATGL', 'pat': 'ASCENDING_TRIANGLE', 'e_dt': '2025-06-11', 'ex_dt': '2025-06-12', 'e_p': 707.51, 'ex_p': 676.62, 'pnl': -4.63, 'reason': 'NORMAL_STOP'},
]

for t in losers_to_plot:
    sym = t['sym']
    f_path = f"{OHLCV_DIR}/{sym}.json"
    if not os.path.exists(f_path): continue
    with open(f_path) as fp: c = json.load(fp).get('candles', [])
    dates = [x[0][:10] for x in c]
    opens = np.array([float(x[1]) for x in c])
    highs = np.array([float(x[2]) for x in c])
    lows = np.array([float(x[3]) for x in c])
    closes = np.array([float(x[4]) for x in c])
    vols = np.array([float(x[5]) for x in c])

    e_dt = t['e_dt']
    if e_dt not in dates: continue
    e_idx = dates.index(e_dt)
    start_idx = max(0, e_idx - 60)
    end_idx = min(len(dates), e_idx + 15)

    sub_dates = dates[start_idx:end_idx]
    sub_opens = opens[start_idx:end_idx]
    sub_highs = highs[start_idx:end_idx]
    sub_lows = lows[start_idx:end_idx]
    sub_closes = closes[start_idx:end_idx]
    sub_vols = vols[start_idx:end_idx]
    x = np.arange(len(sub_dates))

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 7.5), gridspec_kw={'height_ratios': [3, 1]}, facecolor='#0d1117')
    ax1.set_facecolor('#0d1117')
    ax2.set_facecolor('#0d1117')

    for i in range(len(sub_dates)):
        co, cc, ch, cl = sub_opens[i], sub_closes[i], sub_highs[i], sub_lows[i]
        bull = cc >= co
        color = '#26a69a' if bull else '#ef5350'
        ax1.plot([i, i], [cl, ch], color=color, linewidth=1.2)
        h_body = max(abs(cc - co), (ch - cl) * 0.01)
        b_bot = min(co, cc)
        rect = patches.Rectangle((i - 0.35, b_bot), 0.7, h_body, facecolor=color, edgecolor=color)
        ax1.add_patch(rect)
        ax2.bar(i, sub_vols[i], color=color, width=0.7, alpha=0.7)

    e_loc = e_idx - start_idx
    ax1.scatter([e_loc], [t['e_p']], color='#58a6ff', s=120, zorder=5, marker='^', label=f"Entry: Rs.{t['e_p']}")
    ex_dt = t['ex_dt']
    if ex_dt in sub_dates:
        ex_loc = sub_dates.index(ex_dt)
        ax1.scatter([ex_loc], [t['ex_p']], color='#ff7b72', s=120, zorder=5, marker='v', label=f"Exit: Rs.{t['ex_p']} ({t['reason']})")
        ax1.axvspan(e_loc, ex_loc, color='#ff7b72', alpha=0.08)

    title = f"Pattern Failure: {t['pat']} | NSE:{sym} | PnL: {t['pnl']:+.2f}%\nEntry: {t['e_dt']} @ Rs.{t['e_p']} | Exit: {t['ex_dt']} @ Rs.{t['ex_p']} ({t['reason']})"
    ax1.set_title(title, color='#f0f6fc', fontsize=11, fontweight='bold', pad=10)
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

    out_file = f"{ARTIFACT_DIR}/isolated_loser_{t['pat'].lower()}_{sym.lower()}.png"
    plt.tight_layout()
    plt.savefig(out_file, dpi=120, facecolor='#0d1117')
    plt.close()
    print(f"Generated chart: {out_file}")
