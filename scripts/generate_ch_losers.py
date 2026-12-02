import os, json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

ARTIFACT_DIR = "C:/Users/goutham/.gemini/antigravity/brain/9c0e395d-4da1-41cb-8c07-6407a7c69969"

with open("data/unified_backtest_trades.json") as f:
    trades = json.load(f)

ch_losses = [t for t in trades if t['pattern'] == 'CUP_AND_HANDLE' and not t['win']]
ch_losses.sort(key=lambda x: x['pnl_pct'])
top10_ch = ch_losses[:10]

def plot_cup_loser(t, idx_num):
    sym = t['sym']
    entry_date = t['entry_date']
    exit_date = t['exit_date']
    fname = f"ch_loser_{idx_num:02d}_{sym.lower()}.png"

    with open(f"data/ohlcv_3y/{sym}.json") as fp:
        raw_candles = json.load(fp)['candles']

    dates = [c[0][:10] for c in raw_candles]
    try:
        e_idx = dates.index(entry_date)
        x_idx = dates.index(exit_date)
    except ValueError:
        print(f"Index error for {sym}")
        return

    # View window: 60 bars before entry (to show the full cup & handle), 10 bars after exit
    start_idx = max(0, e_idx - 65)
    end_idx = min(len(dates), x_idx + 12)
    sub = raw_candles[start_idx : end_idx]
    sub_dates = [c[0][:10] for c in sub]
    sub_opens = [c[1] for c in sub]
    sub_highs = [c[2] for c in sub]
    sub_lows = [c[3] for c in sub]
    sub_closes = [c[4] for c in sub]
    sub_vols = [c[5] for c in sub]

    entry_sub_idx = e_idx - start_idx
    exit_sub_idx = x_idx - start_idx

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3, 1]}, facecolor='#0d1117')
    ax1.set_facecolor('#0d1117')
    ax2.set_facecolor('#0d1117')

    # Draw candles
    for i in range(len(sub)):
        color = '#26a69a' if sub_closes[i] >= sub_opens[i] else '#ef5350'
        ax1.plot([i, i], [sub_lows[i], sub_highs[i]], color=color, linewidth=1.2)
        body_bottom = min(sub_opens[i], sub_closes[i])
        body_height = max(abs(sub_closes[i] - sub_opens[i]), 0.1)
        rect = patches.Rectangle((i - 0.35, body_bottom), 0.7, body_height, facecolor=color, edgecolor=color)
        ax1.add_patch(rect)
        vrect = patches.Rectangle((i - 0.35, 0), 0.7, sub_vols[i], facecolor=color, alpha=0.7)
        ax2.add_patch(vrect)

    entry_p = t['entry_price']
    stop_p = t['stop_price']
    exit_p = t['exit_price']
    pnl = t['pnl_pct']
    reason = t['exit_reason']
    bars = t['bars_held']

    # Stop Loss line
    ax1.axhline(stop_p, color='#ff5252', linestyle='--', linewidth=1.5, label=f'Stop Loss: Rs {stop_p:.2f}')

    # Entry Marker
    ax1.plot(entry_sub_idx, entry_p, marker='*', markersize=14, color='#f1c40f', label=f'Entry: Rs {entry_p:.2f}', zorder=5)
    ax1.annotate(f"BUY ENTRY\nRs {entry_p:.2f}",
                 xy=(entry_sub_idx, entry_p), xytext=(entry_sub_idx - 5, entry_p * 1.05),
                 arrowprops=dict(facecolor='#f1c40f', edgecolor='#f1c40f', shrink=0.08, width=1.5, headwidth=5),
                 color='#f1c40f', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.25', facecolor='#2c2810', edgecolor='#f1c40f'))

    # Exit Marker
    ax1.plot(exit_sub_idx, exit_p, marker='X', markersize=12, color='#e74c3c', label=f'Exit: Rs {exit_p:.2f} ({reason})', zorder=5)
    ax1.annotate(f"EXIT ({reason})\nRs {exit_p:.2f} ({pnl:.2f}%)",
                 xy=(exit_sub_idx, exit_p), xytext=(exit_sub_idx + 1, exit_p * 0.95),
                 arrowprops=dict(facecolor='#e74c3c', edgecolor='#e74c3c', shrink=0.08, width=1.5, headwidth=5),
                 color='#ff6b6b', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.25', facecolor='#2c1b1d', edgecolor='#e74c3c'))

    # Title & Formatting
    title_str = f"STRICT CUP & HANDLE LOSER #{idx_num}: {sym} | Loss: {pnl:.2f}% | Bars Held: {bars} | Exit: {reason}"
    ax1.set_title(title_str, color='#ffffff', fontsize=13, fontweight='bold', pad=12)
    ax1.set_ylabel("Price (INR)", color='#c9d1d9', fontsize=11)
    ax1.tick_params(colors='#8b949e')
    ax1.grid(True, color='#21262d', linestyle=':', alpha=0.6)
    ax1.legend(loc='upper left', facecolor='#161b22', edgecolor='#30363d', labelcolor='#ffffff', fontsize=9)

    ax2.set_ylabel("Volume", color='#c9d1d9', fontsize=11)
    ax2.tick_params(colors='#8b949e')
    ax2.grid(True, color='#21262d', linestyle=':', alpha=0.6)
    step = max(1, len(sub_dates) // 8)
    ax2.set_xticks(range(0, len(sub_dates), step))
    ax2.set_xticklabels([sub_dates[i] for i in range(0, len(sub_dates), step)], color='#8b949e', rotation=25)
    ax1.set_xticks(range(0, len(sub_dates), step))
    ax1.set_xticklabels([])

    plt.tight_layout()
    out_file = os.path.join(ARTIFACT_DIR, fname)
    plt.savefig(out_file, dpi=160, facecolor=fig.get_facecolor(), edgecolor='none')
    plt.close()
    print(f"Generated #{idx_num}: {fname}")

def main():
    for i, t in enumerate(top10_ch, 1):
        plot_cup_loser(t, i)

if __name__ == '__main__':
    main()
