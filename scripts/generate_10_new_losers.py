import os, json
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as patches
import numpy as np

ARTIFACT_DIR = "C:/Users/goutham/.gemini/antigravity/brain/9c0e395d-4da1-41cb-8c07-6407a7c69969"

selected_trades = [
    {"sym": "MOSCHIP",    "pattern": "CUP_AND_HANDLE",       "entry_date": "2026-05-08", "exit_date": "2026-05-18", "pnl": -12.88, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_01_moschip_cuphandle.png"},
    {"sym": "WELSPUNLIV", "pattern": "CUP_AND_HANDLE",       "entry_date": "2025-12-01", "exit_date": "2025-12-09", "pnl": -12.30, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_02_welspunliv_cuphandle.png"},
    {"sym": "JUBLINGREA", "pattern": "CUP_AND_HANDLE",       "entry_date": "2024-12-12", "exit_date": "2024-12-23", "pnl": -11.66, "exit_reason": "GAP_DOWN_STOP",     "fname": "updated_loser_03_jublingrea_cuphandle.png"},
    {"sym": "BDL",        "pattern": "ASCENDING_TRIANGLE",   "entry_date": "2024-02-09", "exit_date": "2024-02-12", "pnl": -12.22, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_04_bdl_asctriangle.png"},
    {"sym": "SETFGOLD",   "pattern": "ASCENDING_TRIANGLE",   "entry_date": "2025-04-02", "exit_date": "2025-04-07", "pnl":  -5.26, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_05_setfgold_asctriangle.png"},
    {"sym": "PNBHOUSING", "pattern": "ASCENDING_TRIANGLE",   "entry_date": "2025-06-09", "exit_date": "2025-07-11", "pnl":  -3.87, "exit_reason": "TIME_EXIT",          "fname": "updated_loser_06_pnbhousing_asctriangle.png"},
    {"sym": "BHEL",       "pattern": "SYMMETRICAL_TRIANGLE", "entry_date": "2024-07-09", "exit_date": "2024-07-22", "pnl": -11.94, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_07_bhel_symtriangle.png"},
    {"sym": "SHREEPUSHK", "pattern": "SYMMETRICAL_TRIANGLE", "entry_date": "2026-07-10", "exit_date": "2026-07-15", "pnl":  -8.98, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_08_shreepushk_symtriangle.png"},
    {"sym": "BORORENEW",  "pattern": "MULTI_MONTH_BASE",     "entry_date": "2025-11-12", "exit_date": "2025-11-21", "pnl": -15.99, "exit_reason": "NORMAL_STOP",        "fname": "updated_loser_09_bororenew_multibase.png"},
    {"sym": "NTPC",       "pattern": "MULTI_MONTH_BASE",     "entry_date": "2024-06-04", "exit_date": "2024-06-04", "pnl": -15.71, "exit_reason": "DAY1_INTRADAY_STOP", "fname": "updated_loser_10_ntpc_multibase.png"}
]

with open("data/unified_backtest_trades.json") as f:
    all_trades = json.load(f)

# Build map by sym and entry_date
trade_map = {}
for t in all_trades:
    key = f"{t['sym']}_{t['entry_date']}"
    trade_map[key] = t

def generate_chart(info, idx_num):
    sym = info['sym']
    key = f"{sym}_{info['entry_date']}"
    trade_data = trade_map.get(key)
    if not trade_data:
        print(f"Trade data not found for {key}")
        return

    # Load OHLCV
    with open(f"data/ohlcv_3y/{sym}.json") as fp:
        raw_candles = json.load(fp)['candles']

    dates = [c[0][:10] for c in raw_candles]
    try:
        e_idx = dates.index(info['entry_date'])
        x_idx = dates.index(info['exit_date'])
    except ValueError:
        print(f"Date index error for {sym}")
        return

    # View window: 40 bars before entry, up to 10 bars after exit
    start_idx = max(0, e_idx - 40)
    end_idx = min(len(dates), x_idx + 10)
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

    # Plot Entry, Stop, Exit
    entry_p = trade_data['entry_price']
    stop_p = trade_data['stop_price']
    exit_p = trade_data['exit_price']
    pnl = trade_data['pnl_pct']
    reason = trade_data['exit_reason']
    pat = trade_data['pattern']

    # Stop Loss Line
    ax1.axhline(stop_p, color='#ff5252', linestyle='--', linewidth=1.5, label=f'Stop Loss: Rs {stop_p:.2f}')

    # Entry Marker
    ax1.plot(entry_sub_idx, entry_p, marker='*', markersize=14, color='#f1c40f', label=f'Entry: Rs {entry_p:.2f}', zorder=5)
    ax1.annotate(f"BUY ENTRY\nRs {entry_p:.2f}",
                 xy=(entry_sub_idx, entry_p), xytext=(entry_sub_idx - 3, entry_p * 1.04),
                 arrowprops=dict(facecolor='#f1c40f', edgecolor='#f1c40f', shrink=0.08, width=1.5, headwidth=5),
                 color='#f1c40f', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.25', facecolor='#2c2810', edgecolor='#f1c40f'))

    # Exit Marker
    ax1.plot(exit_sub_idx, exit_p, marker='X', markersize=12, color='#e74c3c', label=f'Exit: Rs {exit_p:.2f} ({reason})', zorder=5)
    ax1.annotate(f"EXIT ({reason})\nRs {exit_p:.2f} ({pnl:.2f}%)",
                 xy=(exit_sub_idx, exit_p), xytext=(exit_sub_idx + 1, exit_p * 0.96),
                 arrowprops=dict(facecolor='#e74c3c', edgecolor='#e74c3c', shrink=0.08, width=1.5, headwidth=5),
                 color='#ff6b6b', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.25', facecolor='#2c1b1d', edgecolor='#e74c3c'))

    # Title & Labels
    title_str = f"LOSER #{idx_num}: {sym} ({pat}) | Loss: {pnl:.2f}% | Held: {trade_data['bars_held']} bars | Reason: {reason}"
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
    out_file = os.path.join(ARTIFACT_DIR, info['fname'])
    plt.savefig(out_file, dpi=160, facecolor=fig.get_facecolor(), edgecolor='none')
    plt.close()
    print(f"Generated #{idx_num}: {info['fname']}")

def main():
    for i, item in enumerate(selected_trades, 1):
        generate_chart(item, i)

if __name__ == '__main__':
    main()
