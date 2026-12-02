"""
scripts/generate_20_losing_trade_charts.py
-------------------------------------------
Generates 20 visual, publication-quality annotated charts of losing trades across the 5 patterns:
- 4 from MULTI_MONTH_BASE
- 4 from ASCENDING_TRIANGLE
- 4 from CUP_AND_HANDLE
- 4 from INVERSE_HS
- 4 from SYMMETRICAL_TRIANGLE

Each chart clearly highlights:
1. Pattern boundary / Resistance / Support lines
2. BUY Entry marker (price & date)
3. STOP LOSS line
4. EXIT Marker (price & date & PnL)
5. Post-exit price action (to reveal whether it was a Throwback Shakeout or a Failed Breakout)
6. Subplot with Volume and 20-day Volume SMA
"""

import os, json
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ARTIFACT_DIR = r"C:\Users\goutham\.gemini\antigravity\brain\9c0e395d-4da1-41cb-8c07-6407a7c69969"
TRADES_PATH = "data/calibrated_500_trades.json"
OHLCV_DIR = "data/ohlcv_3y"

with open(TRADES_PATH, 'r') as fp:
    all_trades = json.load(fp)

patterns = ['MULTI_MONTH_BASE', 'ASCENDING_TRIANGLE', 'CUP_AND_HANDLE', 'INVERSE_HS', 'SYMMETRICAL_TRIANGLE']

# Select 4 representative losing trades per pattern
selected_trades = []
for pat in patterns:
    candidates = [t for t in all_trades if t['pattern'] == pat and not t['win']]
    valid = []
    for t in candidates:
        f_p = os.path.join(OHLCV_DIR, f"{t['sym']}.json")
        if not os.path.exists(f_p): continue
        with open(f_p, 'r') as f: c = json.load(f)['candles']
        dates = [x[0][:10] for x in c]
        if t['date'] not in dates: continue
        idx = dates.index(t['date'])
        if idx >= 45 and idx <= len(c) - 15:
            valid.append(t)
        if len(valid) == 4:
            break
    selected_trades.extend(valid)

print(f"Generating charts for {len(selected_trades)} losing trades...")

def draw_losing_chart(trade, index_num):
    sym = trade['sym']
    pat = trade['pattern']
    date = trade['date']
    entry_p = trade['entry_price']
    stop_p = trade['stop_price']
    pnl = trade['pnl_pct']
    bars = trade['bars']
    exit_reason = trade['exit_reason']

    f_p = os.path.join(OHLCV_DIR, f"{sym}.json")
    with open(f_p, 'r') as f:
        candles = json.load(f)['candles']
    dates = [x[0][:10] for x in candles]
    entry_idx = dates.index(date)

    start_idx = max(0, entry_idx - 40)
    end_idx = min(len(candles), entry_idx + 18)
    sub = candles[start_idx:end_idx]

    sub_dates = [x[0][:10] for x in sub]
    opens = np.array([float(x[1]) for x in sub])
    highs = np.array([float(x[2]) for x in sub])
    lows = np.array([float(x[3]) for x in sub])
    closes = np.array([float(x[4]) for x in sub])
    vols = np.array([float(x[5]) for x in sub])

    local_entry_idx = entry_idx - start_idx
    local_exit_idx = min(len(sub) - 1, local_entry_idx + bars - 1)
    exit_p = closes[local_exit_idx] if exit_reason == 'TIME_EXIT' else stop_p

    # Determine post-exit behavior (Did it rally after stopping out?)
    post_high = np.max(highs[local_exit_idx:]) if local_exit_idx < len(sub) - 1 else exit_p
    post_rally_pct = (post_high - entry_p) / entry_p * 100.0
    if post_rally_pct >= 6.0:
        diagnosis = f"THROWBACK SHAKEOUT: Dipped to retest breakout level, then rallied +{post_rally_pct:.1f}%!"
        diag_color = "#FFD700" # Gold
    else:
        diagnosis = "STRUCTURAL FAILURE: Breakout failed to hold; persistent selling pressure."
        diag_color = "#FF5252" # Coral Red

    # Plot Setup
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3.2, 1]}, sharex=True)
    fig.patch.set_facecolor('#131722')
    ax1.set_facecolor('#131722')
    ax2.set_facecolor('#131722')

    x = np.arange(len(sub))

    # Candlestick plotting
    for i in range(len(sub)):
        c_color = '#089981' if closes[i] >= opens[i] else '#F23645'
        ax1.plot([x[i], x[i]], [lows[i], highs[i]], color=c_color, linewidth=1.1)
        ax1.plot([x[i], x[i]], [opens[i], closes[i]], color=c_color, linewidth=4.8)

        # Volume bars
        ax2.bar(x[i], vols[i], color=c_color, width=0.75, alpha=0.75)

    # 20-day volume SMA
    vol_sma = pd.Series(vols).rolling(20, min_periods=5).mean()
    ax2.plot(x, vol_sma, color='#2962FF', linewidth=1.5, label='20 SMA Volume')

    # Draw Pattern Resistance (Breakout level)
    pat_highs = highs[:local_entry_idx]
    res_level = np.max(pat_highs[-25:]) if len(pat_highs) >= 25 else np.max(pat_highs)
    ax1.axhline(res_level, color='#00E5FF', linestyle='--', linewidth=1.8, label=f'Resistance / Pivot: {res_level:.2f}')

    # Draw STOP LOSS Line
    ax1.axhline(stop_p, color='#FF5252', linestyle=':', linewidth=1.8, label=f'Stop Loss: {stop_p:.2f} ({((stop_p - entry_p)/entry_p*100):.1f}%)')

    # Mark BUY Entry
    ax1.scatter([local_entry_idx], [entry_p], color='#00E676', marker='^', s=160, zorder=5)
    ax1.annotate(f"BUY ENTRY\n{date}\nRs. {entry_p:.2f}",
                 xy=(local_entry_idx, entry_p),
                 xytext=(local_entry_idx - 3, entry_p * 1.04),
                 arrowprops=dict(facecolor='#00E676', shrink=0.08, width=1.5, headwidth=6),
                 color='#00E676', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.2', facecolor='#1e222d', edgecolor='#00E676', alpha=0.9))

    # Mark EXIT Point
    ax1.scatter([local_exit_idx], [exit_p], color='#FF1744', marker='X', s=160, zorder=5)
    ax1.annotate(f"EXIT ({exit_reason})\n{dates[entry_idx + bars - 1]}\nPnL: {pnl:+.2f}%",
                 xy=(local_exit_idx, exit_p),
                 xytext=(local_exit_idx + 1.5, exit_p * 0.96),
                 arrowprops=dict(facecolor='#FF1744', shrink=0.08, width=1.5, headwidth=6),
                 color='#FF1744', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.2', facecolor='#1e222d', edgecolor='#FF1744', alpha=0.9))

    # Diagnosis Banner
    ax1.text(0.02, 0.93, f"Pattern: {pat} | Symbol: {sym}\nDiagnosis: {diagnosis}",
             transform=ax1.transAxes, color=diag_color, fontsize=10, fontweight='bold',
             bbox=dict(boxstyle='round,pad=0.4', facecolor='#1e222d', edgecolor=diag_color, alpha=0.95))

    # Formatting
    ax1.set_title(f"Losing Trade #{index_num:02d}: {sym} ({pat}) | Loss: {pnl:+.2f}%", color='white', fontsize=13, fontweight='bold', pad=12)
    ax1.tick_params(colors='#B2B5BE')
    ax2.tick_params(colors='#B2B5BE')
    ax1.grid(True, color='#2A2E39', linestyle='--', alpha=0.5)
    ax2.grid(True, color='#2A2E39', linestyle='--', alpha=0.5)

    # Date labels on X-axis (every 5 bars)
    tick_locs = list(range(0, len(sub), 5))
    tick_labels = [sub_dates[i] for i in tick_locs]
    ax2.set_xticks(tick_locs)
    ax2.set_xticklabels(tick_labels, rotation=35, ha='right', color='#B2B5BE', fontsize=8)

    ax1.legend(loc='lower left', facecolor='#1e222d', edgecolor='#363c4e', labelcolor='white', fontsize=8.5)
    ax2.legend(loc='upper right', facecolor='#1e222d', edgecolor='#363c4e', labelcolor='white', fontsize=8)

    out_name = f"losing_trade_{index_num:02d}_{pat}_{sym}_{date}.png"
    out_path = os.path.join(ARTIFACT_DIR, out_name)
    plt.tight_layout()
    plt.savefig(out_path, facecolor=fig.get_facecolor(), dpi=130)
    plt.close()
    return out_name, diagnosis

results = []
for i, tr in enumerate(selected_trades, 1):
    fname, diag = draw_losing_chart(tr, i)
    results.append({'idx': i, 'sym': tr['sym'], 'pat': tr['pattern'], 'date': tr['date'], 'pnl': tr['pnl_pct'], 'file': fname, 'diag': diag})
    print(f"[{i:02d}/20] Generated: {fname}")

with open(os.path.join(ARTIFACT_DIR, 'losing_trades_audit_index.json'), 'w') as fp:
    json.dump(results, fp, indent=2)

print("\nAll 20 losing trade charts successfully generated in artifact directory!")
