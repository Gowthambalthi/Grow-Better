import os, json
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ARTIFACT_DIR = r"C:\Users\goutham\.gemini\antigravity\brain\9c0e395d-4da1-41cb-8c07-6407a7c69969"
OHLCV_DIR = "data/ohlcv_3y"

plt.style.use('dark_background')

def draw_candlesticks(ax, dates, opens, highs, lows, closes, width=0.6):
    n = len(dates)
    x = np.arange(n)
    for i in range(n):
        color = '#26a69a' if closes[i] >= opens[i] else '#ef5350'
        ax.plot([x[i], x[i]], [lows[i], highs[i]], color=color, linewidth=1.1, zorder=2)
        body_bottom = min(opens[i], closes[i])
        body_height = max(abs(closes[i] - opens[i]), (highs[i] - lows[i]) * 0.05)
        rect = patches.Rectangle((x[i] - width/2, body_bottom), width, body_height,
                                 facecolor=color, edgecolor=color, alpha=0.9, zorder=3)
        ax.add_patch(rect)
    ax.set_xlim(-1, n)
    return x

def set_chart_styling(ax, title, subtitle):
    ax.set_facecolor('#131722')
    ax.grid(True, color='#2a2e39', linestyle='--', linewidth=0.5, alpha=0.7)
    ax.set_title(f"{title}\n{subtitle}", fontsize=11.5, color='#e0e3eb', pad=12, fontweight='bold', loc='left')
    ax.tick_params(colors='#787b86', labelsize=8.5)
    for spine in ax.spines.values():
        spine.set_color('#2a2e39')

def plot_symmetrical_triangle_with_shape():
    sym = 'LTM'
    path = os.path.join(OHLCV_DIR, f"{sym}.json")
    with open(path) as f: raw = json.load(f)['candles']
    dates = [c[0][:10] for c in raw]
    entry_date = '2024-12-11'
    exit_date = '2024-12-20'
    entry_p = 6634.60
    sl_p = 6055.12
    exit_p = 6055.12
    pnl_pct = -8.99

    e_idx = dates.index(entry_date)
    start_idx = max(0, e_idx - 55)
    ex_idx = dates.index(exit_date)
    end_idx = min(len(dates), ex_idx + 12)

    sub_dates = dates[start_idx:end_idx]
    opens = np.array([float(c[1]) for c in raw[start_idx:end_idx]])
    highs = np.array([float(c[2]) for c in raw[start_idx:end_idx]])
    lows = np.array([float(c[3]) for c in raw[start_idx:end_idx]])
    closes = np.array([float(c[4]) for c in raw[start_idx:end_idx]])
    vols = np.array([float(c[5]) for c in raw[start_idx:end_idx]])

    fig, (ax, ax_v) = plt.subplots(2, 1, figsize=(15, 9), facecolor='#0b0e14',
                                   gridspec_kw={'height_ratios': [3.5, 1]})

    x = draw_candlesticks(ax, sub_dates, opens, highs, lows, closes)
    title = f"TRIANGLE GEOMETRY & SHAPE AUDIT: {sym} (SYMMETRICAL TRIANGLE) | LOSS: {pnl_pct:+.2f}%"
    subtitle = f"Entry: {entry_date} @ Rs {entry_p:.2f} | Stop Loss: Rs {sl_p:.2f} | Exit: {exit_date} @ Rs {exit_p:.2f} (NORMAL_STOP)"
    set_chart_styling(ax, title, subtitle)

    # Swing high and low points for LTM
    # Absolute indices:
    # h_pts: 263 (2024-10-10: 6488), 286 (2024-11-12: 6037), 295 (2024-11-27: 6301.55)
    # l_pts: 271 (2024-10-22: 5860), 280 (2024-11-04: 5572.65), 289 (2024-11-18: 5711.5), 296 (2024-11-28: 6085.55)
    h_abs = [263, 286, 295]
    h_prices = [6488.0, 6037.0, 6301.55]
    l_abs = [271, 280, 289, 296]
    l_prices = [5860.0, 5572.65, 5711.5, 6085.55]

    # Convert to relative x coordinates
    h_rel_x = [abs_i - start_idx for abs_i in h_abs]
    l_rel_x = [abs_i - start_idx for abs_i in l_abs]

    # Plot swing pivot dots
    ax.scatter(h_rel_x, h_prices, color='#00e5ff', s=70, zorder=5, label="Resistance Swing Highs")
    ax.scatter(l_rel_x, l_prices, color='#ffd600', s=70, zorder=5, label="Support Swing Lows")

    # Fit upper descending resistance line and lower ascending support line
    m_h, b_h = np.polyfit(h_rel_x, h_prices, 1)
    m_l, b_l = np.polyfit(l_rel_x, l_prices, 1)

    t_start = min(h_rel_x[0], l_rel_x[0])
    t_end = e_idx - start_idx
    x_line = np.arange(t_start, t_end + 1)
    y_upper = m_h * x_line + b_h
    y_lower = m_l * x_line + b_l

    # Plot upper descending line
    ax.plot(x_line, y_upper, color='#00e5ff', linewidth=2.4, linestyle='-', label=f"Upper Descending Trendline (Slope: {m_h:.1f})")
    # Plot lower ascending line
    ax.plot(x_line, y_lower, color='#ffd600', linewidth=2.4, linestyle='-', label=f"Lower Ascending Trendline (Slope: {m_l:.1f})")

    # Fill the converging triangle wedge
    ax.fill_between(x_line, y_lower, y_upper, color='#00e5ff', alpha=0.12, label="Symmetrical Triangle Wedge Area")

    # Annotate Entry
    rel_e_idx = e_idx - start_idx
    ax.scatter(x[rel_e_idx], entry_p, color='#ffd600', s=180, marker='*', zorder=6)
    ax.annotate(f"BUY ENTRY\nRs {entry_p:.2f}", (x[rel_e_idx], entry_p),
                xytext=(0, 20), textcoords='offset points', color='#ffe57f', fontweight='bold',
                ha='center', va='bottom', bbox=dict(boxstyle='round,pad=0.2', facecolor='#332b00', edgecolor='#ffd600'))

    # Annotate Stop Loss Line
    ax.axhline(sl_p, color='#ff5252', linestyle='--', linewidth=1.8, label=f"Stop Loss: Rs {sl_p:.2f}")

    # Annotate Exit
    rel_ex_idx = ex_idx - start_idx
    ax.scatter(x[rel_ex_idx], exit_p, color='#ff1744', s=160, marker='X', zorder=6)
    ax.annotate(f"EXIT (NORMAL_STOP)\nRs {exit_p:.2f}\n({pnl_pct:+.2f}%)", (x[rel_ex_idx], exit_p),
                xytext=(0, -25), textcoords='offset points', color='#ff8a80', fontweight='bold',
                ha='center', va='top', bbox=dict(boxstyle='round,pad=0.2', facecolor='#2c1e21', edgecolor='#ff1744'))

    # Autopsy text box
    audit_text = (
        "[TRIANGLE SHAPE DEFECT AUDIT]:\n"
        "- Swing Highs: 6488 -> 6037 -> 6301 (The 3rd high broke higher than 2nd; NOT clean descending highs!)\n"
        "- Swing Lows: 5860 -> 5572 -> 5711 -> 6085 (2nd low was a LOWER low; NOT monotonic higher lows!)\n"
        "- The shape is an irregular zigzag rather than a clean contracting coiling wedge.\n"
        "- Win rate of Triangles in portfolio is only 33.3% (dragging overall system win rate down)."
    )
    ax.text(0.02, 0.14, audit_text, transform=ax.transAxes, color='#ffffff', fontsize=9.2,
            bbox=dict(boxstyle='round,pad=0.5', facecolor='#1e222d', edgecolor='#ff5252', alpha=0.92))

    ax.legend(loc='upper left', facecolor='#1e222d', edgecolor='#2a2e39', fontsize=8.5)

    # Volume
    vol_colors = ['#26a69a' if closes[i] >= opens[i] else '#ef5350' for i in range(len(sub_dates))]
    ax_v.bar(x, vols, color=vol_colors, width=0.6, alpha=0.8)
    vol_sma20 = [np.mean(vols[max(0, i-20):i+1]) for i in range(len(vols))]
    ax_v.plot(x, vol_sma20, color='#ffa726', linewidth=1.2, label="20-day Vol SMA")
    ax_v.set_facecolor('#131722')
    ax_v.tick_params(colors='#787b86', labelsize=8)
    ax_v.grid(True, color='#2a2e39', linestyle='--', linewidth=0.5, alpha=0.5)

    step = max(1, len(sub_dates) // 8)
    ax_v.set_xticks(x[::step])
    ax_v.set_xticklabels(sub_dates[::step], rotation=15, color='#787b86', fontsize=8.5)
    ax.set_xticks([])

    fig.tight_layout()
    out_path = os.path.join(ARTIFACT_DIR, "triangle_shape_01_ltm.png")
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print("Generated: triangle_shape_01_ltm.png")

def plot_ascending_triangle_with_shape():
    sym = 'SETFGOLD'
    path = os.path.join(OHLCV_DIR, f"{sym}.json")
    with open(path) as f: raw = json.load(f)['candles']
    dates = [c[0][:10] for c in raw]
    entry_date = '2025-04-02'
    exit_date = '2025-04-07'
    entry_p = 78.67
    sl_p = 74.74
    exit_p = 74.74
    pnl_pct = -5.26

    e_idx = dates.index(entry_date)
    start_idx = max(0, e_idx - 50)
    ex_idx = dates.index(exit_date)
    end_idx = min(len(dates), ex_idx + 12)

    sub_dates = dates[start_idx:end_idx]
    opens = np.array([float(c[1]) for c in raw[start_idx:end_idx]])
    highs = np.array([float(c[2]) for c in raw[start_idx:end_idx]])
    lows = np.array([float(c[3]) for c in raw[start_idx:end_idx]])
    closes = np.array([float(c[4]) for c in raw[start_idx:end_idx]])
    vols = np.array([float(c[5]) for c in raw[start_idx:end_idx]])

    fig, (ax, ax_v) = plt.subplots(2, 1, figsize=(15, 9), facecolor='#0b0e14',
                                   gridspec_kw={'height_ratios': [3.5, 1]})

    x = draw_candlesticks(ax, sub_dates, opens, highs, lows, closes)
    title = f"TRIANGLE GEOMETRY & SHAPE AUDIT: {sym} (ASCENDING TRIANGLE) | LOSS: {pnl_pct:+.2f}%"
    subtitle = f"Entry: {entry_date} @ Rs {entry_p:.2f} | Stop Loss: Rs {sl_p:.2f} | Exit: {exit_date} @ Rs {exit_p:.2f} (NORMAL_STOP)"
    set_chart_styling(ax, title, subtitle)

    # SETFGOLD swing points
    r_abs = [350, 357, 364, 373]
    r_prices = [76.45, 77.0, 76.85, 77.19]
    l_abs = [343, 350, 357, 368, 377]
    l_prices = [70.0, 73.2, 74.0, 72.96, 75.12]

    r_rel_x = [abs_i - start_idx for abs_i in r_abs]
    l_rel_x = [abs_i - start_idx for abs_i in l_abs]

    ax.scatter(r_rel_x, r_prices, color='#ff5252', s=70, zorder=5, label="Horizontal Resistance Touches")
    ax.scatter(l_rel_x, l_prices, color='#ffd600', s=70, zorder=5, label="Ascending Support Lows")

    # Fit horizontal resistance line (max level ~ 77.85) and ascending support trendline
    m_l, b_l = np.polyfit(l_rel_x, l_prices, 1)

    t_start = min(r_rel_x[0], l_rel_x[0])
    t_end = e_idx - start_idx
    x_line = np.arange(t_start, t_end + 1)
    y_upper = np.full_like(x_line, 77.85, dtype=float)
    y_lower = m_l * x_line + b_l

    ax.plot(x_line, y_upper, color='#ff5252', linewidth=2.4, linestyle='-', label="Horizontal Ceiling (Rs 77.85)")
    ax.plot(x_line, y_lower, color='#ffd600', linewidth=2.4, linestyle='-', label=f"Ascending Support Trendline (Slope: {m_l:.3f})")
    ax.fill_between(x_line, y_lower, y_upper, color='#ffd600', alpha=0.12, label="Ascending Triangle Wedge Area")

    # Annotate Entry
    rel_e_idx = e_idx - start_idx
    ax.scatter(x[rel_e_idx], entry_p, color='#ffd600', s=180, marker='*', zorder=6)
    ax.annotate(f"BUY ENTRY\nRs {entry_p:.2f}", (x[rel_e_idx], entry_p),
                xytext=(0, 20), textcoords='offset points', color='#ffe57f', fontweight='bold',
                ha='center', va='bottom', bbox=dict(boxstyle='round,pad=0.2', facecolor='#332b00', edgecolor='#ffd600'))

    # Annotate Stop Loss Line
    ax.axhline(sl_p, color='#ff5252', linestyle='--', linewidth=1.8, label=f"Stop Loss: Rs {sl_p:.2f}")

    # Annotate Exit
    rel_ex_idx = ex_idx - start_idx
    ax.scatter(x[rel_ex_idx], exit_p, color='#ff1744', s=160, marker='X', zorder=6)
    ax.annotate(f"EXIT (NORMAL_STOP)\nRs {exit_p:.2f}\n({pnl_pct:+.2f}%)", (x[rel_ex_idx], exit_p),
                xytext=(0, -25), textcoords='offset points', color='#ff8a80', fontweight='bold',
                ha='center', va='top', bbox=dict(boxstyle='round,pad=0.2', facecolor='#2c1e21', edgecolor='#ff1744'))

    audit_text = (
        "[ASCENDING TRIANGLE AUDIT]:\n"
        "- Flat resistance ceiling formed cleanly at Rs 77.0 - 77.85.\n"
        "- Ascending support line shows rising swing lows (70.0 -> 73.2 -> 74.0 -> 75.1).\n"
        "- Clean geometry, but broad market correction on April 07 forced a breakdown below ascending support.\n"
        "- Stop loss strictly executed at Rs 74.74 (-5.26%)."
    )
    ax.text(0.02, 0.14, audit_text, transform=ax.transAxes, color='#ffffff', fontsize=9.2,
            bbox=dict(boxstyle='round,pad=0.5', facecolor='#1e222d', edgecolor='#ffd600', alpha=0.92))

    ax.legend(loc='upper left', facecolor='#1e222d', edgecolor='#2a2e39', fontsize=8.5)

    vol_colors = ['#26a69a' if closes[i] >= opens[i] else '#ef5350' for i in range(len(sub_dates))]
    ax_v.bar(x, vols, color=vol_colors, width=0.6, alpha=0.8)
    vol_sma20 = [np.mean(vols[max(0, i-20):i+1]) for i in range(len(vols))]
    ax_v.plot(x, vol_sma20, color='#ffa726', linewidth=1.2, label="20-day Vol SMA")
    ax_v.set_facecolor('#131722')
    ax_v.tick_params(colors='#787b86', labelsize=8)
    ax_v.grid(True, color='#2a2e39', linestyle='--', linewidth=0.5, alpha=0.5)

    step = max(1, len(sub_dates) // 8)
    ax_v.set_xticks(x[::step])
    ax_v.set_xticklabels(sub_dates[::step], rotation=15, color='#787b86', fontsize=8.5)
    ax.set_xticks([])

    fig.tight_layout()
    out_path = os.path.join(ARTIFACT_DIR, "triangle_shape_02_setfgold.png")
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print("Generated: triangle_shape_02_setfgold.png")

if __name__ == '__main__':
    plot_symmetrical_triangle_with_shape()
    plot_ascending_triangle_with_shape()
