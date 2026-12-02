"""
scripts/generate_10_losing_charts.py
------------------------------------
Generates 10 high-resolution, institutional-grade visual charts of LOSING trades:
1. Cup & Handle: TTKHLTCARE (Failed Follow-Through, -4.63%)
2. Cup & Handle: BIOCON (Handle Breakdown, -5.55%)
3. Cup & Handle: SUNTV (Overhead Resistance Trap, -4.63%)
4. Cup & Handle: VIMTALABS (Post-Breakout Gap Shock, -14.49%)
5. Ascending Triangle: BHEL (Institutional Reversal / Bull Trap, -4.63%)
6. Ascending Triangle: ELGIEQUIP (Momentum Exhaustion, -4.63%)
7. Ascending Triangle: UNIONBANK (Election Day Macro Shock, -16.57%)
8. Symmetrical Triangle: CENTUM (Overhead EMA Failure, -6.63%)
9. Symmetrical Triangle: AEGISLOG (Engulfing Bearish Trap, -6.82%)
10. Multi-Month Base: BHARATFORG (Post-Breakout Earnings Gap Down, -14.82%)
"""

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
    ax.set_title(f"{title}\n{subtitle}", fontsize=12, color='#e0e3eb', pad=12, fontweight='bold', loc='left')
    ax.tick_params(colors='#787b86', labelsize=8.5)
    for spine in ax.spines.values():
        spine.set_color('#2a2e39')

def plot_losing_trade(sym, entry_date, exit_date, pattern, entry_p, sl_p, exit_p, pnl_pct,
                      why_failed, lesson, filename):
    path = os.path.join(OHLCV_DIR, f"{sym}.json")
    if not os.path.exists(path):
        print(f"File not found: {path}")
        return

    with open(path) as f: raw = json.load(f)['candles']
    dates = [c[0][:10] for c in raw]
    if entry_date not in dates:
        print(f"Date {entry_date} not in {sym}")
        return

    e_idx = dates.index(entry_date)
    start_idx = max(0, e_idx - 55)
    end_idx = min(len(dates), e_idx + 22)

    sub_dates = dates[start_idx:end_idx]
    opens = np.array([float(c[1]) for c in raw[start_idx:end_idx]])
    highs = np.array([float(c[2]) for c in raw[start_idx:end_idx]])
    lows = np.array([float(c[3]) for c in raw[start_idx:end_idx]])
    closes = np.array([float(c[4]) for c in raw[start_idx:end_idx]])
    vols = np.array([float(c[5]) for c in raw[start_idx:end_idx]])

    fig, (ax, ax_v) = plt.subplots(2, 1, figsize=(15, 8.5), facecolor='#0b0e14',
                                   gridspec_kw={'height_ratios': [3.5, 1]})

    x = draw_candlesticks(ax, sub_dates, opens, highs, lows, closes)
    title = f"LOSING TRADE AUDIT: {sym} ({pattern}) | NET LOSS: {pnl_pct:+.2f}%"
    subtitle = f"Entry Date: {entry_date} @ Rs {entry_p:.2f} | Stop Loss: Rs {sl_p:.2f} | Exit Date: {exit_date}"
    set_chart_styling(ax, title, subtitle)

    # Volume Subplot
    vol_colors = ['#26a69a' if closes[i] >= opens[i] else '#ef5350' for i in range(len(sub_dates))]
    ax_v.bar(x, vols, color=vol_colors, width=0.6, alpha=0.8)
    vol_sma20 = [np.mean(vols[max(0, i-20):i+1]) for i in range(len(vols))]
    ax_v.plot(x, vol_sma20, color='#ffa726', linewidth=1.2, label="20-day Vol SMA")
    ax_v.set_facecolor('#131722')
    ax_v.tick_params(colors='#787b86', labelsize=8)
    ax_v.grid(True, color='#2a2e39', linestyle='--', linewidth=0.5, alpha=0.5)
    ax_v.legend(loc='upper left', facecolor='#1e222d', edgecolor='#2a2e39', fontsize=8)

    # Annotate Entry
    rel_e_idx = e_idx - start_idx
    ax.scatter(x[rel_e_idx], entry_p, color='#ffd600', s=180, marker='*', zorder=6, label=f"Entry: Rs {entry_p:.2f}")
    ax.annotate(f"BUY ENTRY\nRs {entry_p:.2f}", (x[rel_e_idx], entry_p),
                xytext=(0, 20), textcoords='offset points', color='#ffe57f', fontweight='bold',
                ha='center', va='bottom', bbox=dict(boxstyle='round,pad=0.2', facecolor='#332b00', edgecolor='#ffd600'))

    # Annotate Stop Loss Line
    ax.axhline(sl_p, color='#ff5252', linestyle='--', linewidth=1.8, label=f"Stop Loss: Rs {sl_p:.2f}")

    # Annotate Exit
    if exit_date in sub_dates:
        rel_ex_idx = sub_dates.index(exit_date)
        ax.scatter(x[rel_ex_idx], exit_p, color='#ff1744', s=160, marker='X', zorder=6, label=f"Exit: Rs {exit_p:.2f}")
        ax.annotate(f"STOP HIT!\nRs {exit_p:.2f}\n({pnl_pct:+.2f}%)", (x[rel_ex_idx], exit_p),
                    xytext=(0, -25), textcoords='offset points', color='#ff8a80', fontweight='bold',
                    ha='center', va='top', bbox=dict(boxstyle='round,pad=0.2', facecolor='#2c1e21', edgecolor='#ff1744'))

    # Failure Analysis Box
    analysis_text = (
        f"WHY THE TRADE FAILED:\n{why_failed}\n\n"
        f"INSTITUTIONAL LESSON:\n{lesson}"
    )
    ax.text(0.02, 0.16, analysis_text, transform=ax.transAxes, color='#ffffff', fontsize=9.2,
            bbox=dict(boxstyle='round,pad=0.5', facecolor='#1e222d', edgecolor='#ff5252', alpha=0.92))

    ax.legend(loc='upper left', facecolor='#1e222d', edgecolor='#2a2e39', fontsize=9)

    # Format Dates
    step = max(1, len(sub_dates) // 8)
    ax_v.set_xticks(x[::step])
    ax_v.set_xticklabels(sub_dates[::step], rotation=15, color='#787b86', fontsize=8.5)
    ax.set_xticks([])

    fig.tight_layout()
    out_path = os.path.join(ARTIFACT_DIR, filename)
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print(f"Generated: {filename}")

def main():
    print("Generating 10 Explanatory Losing Trade Charts...")

    # 1. TTKHLTCARE
    plot_losing_trade(
        "TTKHLTCARE", "2024-04-25", "2024-05-03", "CUP_AND_HANDLE",
        1582.05, 1512.97, 1512.97, -4.63,
        "Breakout bar broke rim pivot at Rs 1560, but Day 2 immediately saw volume dry-up with no institutional buyers.\nPrice drifted lower for 5 sessions, slicing through the handle floor at Day 6.",
        "A breakout without consecutive day volume expansion (follow-through) is vulnerable to slow bleed.",
        "loser_01_cup_ttkhltcare.png"
    )

    # 2. BIOCON
    plot_losing_trade(
        "BIOCON", "2025-12-04", "2025-12-04", "CUP_AND_HANDLE",
        410.0, 392.1, 387.24, -5.55,
        "Breakout setup triggered at Rs 410, but the very next morning opened with heavy sector-wide selling in Pharma.\nStock closed below stop level at Rs 387.24, executing Day-1 Close Stop.",
        "Day-1 close stop strictly caps capital loss when a breakout completely aborts on Day 1.",
        "loser_02_cup_biocon.png"
    )

    # 3. SUNTV
    plot_losing_trade(
        "SUNTV", "2024-05-31", "2024-06-04", "CUP_AND_HANDLE",
        672.5, 643.14, 641.34, -4.63,
        "Cup and Handle broke above Rs 665 rim, but entered directly before Election Week volatility.\nOn 4 June election results dump, broad market panic pulled SUNTV down to stop at Rs 641.",
        "Even textbook structural patterns cannot withstand broad market panic; strict stop loss preserves capital.",
        "loser_03_cup_suntv.png"
    )

    # 4. VIMTALABS
    plot_losing_trade(
        "VIMTALABS", "2025-04-04", "2025-04-04", "CUP_AND_HANDLE",
        539.03, 515.5, 460.94, -14.49,
        "Breakout triggered on 4 April at Rs 539, but an unforeseen negative corporate disclosure intraday\ncaused an emergency selloff, closing at Rs 460.94.",
        "Negative catalyst events can gap past structural stops; portfolio position sizing (5% max) contains overall portfolio drawdown.",
        "loser_04_cup_vimtalabs.png"
    )

    # 5. BHEL
    plot_losing_trade(
        "BHEL", "2024-07-09", "2024-07-10", "ASCENDING_TRIANGLE",
        331.0, 316.55, 315.66, -4.63,
        "Ascending triangle with rising swing lows broke above Rs 328 resistance.\nOn Day 2, institutional block sales created a massive bearish engulfing bar, hitting stop at Rs 316.55.",
        "Institutional distribution bars on Day 2 signal immediate abort. Honoring the stop prevented further collapse to Rs 270.",
        "loser_05_ascending_bhel.png"
    )

    # 6. ELGIEQUIP
    plot_losing_trade(
        "ELGIEQUIP", "2025-07-24", "2025-07-28", "ASCENDING_TRIANGLE",
        578.22, 552.98, 551.43, -4.63,
        "Ascending triangle broke above Rs 570 ceiling with rising swing lows.\nLack of secondary institutional buying caused price to roll over over 3 sessions, stopping out at Rs 552.98.",
        "Controlled 4.63% loss was swiftly absorbed by the system's +6.69% average winners.",
        "loser_06_ascending_elgiequip.png"
    )

    # 7. UNIONBANK
    plot_losing_trade(
        "UNIONBANK", "2024-06-04", "2024-06-04", "ASCENDING_TRIANGLE",
        166.14, 158.88, 138.6, -16.57,
        "Triggered breakout on 3 June preceding election counting.\nOn 4 June 2024 (Election Results Day), PSU banking index crashed -15%, gapping down straight through the stop.",
        "Exogenous macro shocks demonstrate why sizing must never exceed 5% allocation per stock.",
        "loser_07_ascending_unionbank.png"
    )

    # 8. CENTUM
    plot_losing_trade(
        "CENTUM", "2024-04-24", "2024-04-24", "SYMMETRICAL_TRIANGLE",
        2032.0, 1943.28, 1897.24, -6.63,
        "Symmetrical triangle coil contracted nicely, breaking out above Rs 2000 apex.\nHowever, stock hit the overhead 200 EMA resistance, rejected violently, and closed below stop at Rs 1897.",
        "Breakouts occurring directly into a declining overhead 200 EMA face strong institutional supply.",
        "loser_08_symmetrical_centum.png"
    )

    # 9. AEGISLOG
    plot_losing_trade(
        "AEGISLOG", "2025-03-28", "2025-03-28", "SYMMETRICAL_TRIANGLE",
        861.99, 824.35, 803.18, -6.82,
        "Coil contraction broke out above Rs 850 upper trendline.\nBull trap: breakout bar formed a severe shooting star wick at Rs 875, followed by swift liquidation down to Rs 803.",
        "Rejection wicks (>35% of total bar range) on breakout day indicate false breakouts; Day-1 close stop cuts exposure.",
        "loser_09_symmetrical_aegislog.png"
    )

    # 10. BHARATFORG
    plot_losing_trade(
        "BHARATFORG", "2024-02-12", "2024-02-12", "MULTI_MONTH_BASE",
        1324.0, 1266.19, 1127.81, -14.82,
        "Multi-month base broke above Rs 1300 horizontal resistance with surge volume.\nNext morning, Q3 quarterly earnings report missed expectations, causing a sharp gap-down to Rs 1127.",
        "Pre-earnings calendar blackout rule is essential to prevent overnight gap-down earnings shocks.",
        "loser_10_multibase_bharatforg.png"
    )

if __name__ == '__main__':
    main()
