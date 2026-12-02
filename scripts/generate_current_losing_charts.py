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

def plot_losing_trade(sym, entry_date, exit_date, pattern, entry_p, sl_p, exit_p, pnl_pct,
                      exit_reason, observed, measured, inferred, filename):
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
    start_idx = max(0, e_idx - 45)
    ex_idx = dates.index(exit_date) if exit_date in dates else e_idx + 10
    end_idx = min(len(dates), ex_idx + 15)

    sub_dates = dates[start_idx:end_idx]
    opens = np.array([float(c[1]) for c in raw[start_idx:end_idx]])
    highs = np.array([float(c[2]) for c in raw[start_idx:end_idx]])
    lows = np.array([float(c[3]) for c in raw[start_idx:end_idx]])
    closes = np.array([float(c[4]) for c in raw[start_idx:end_idx]])
    vols = np.array([float(c[5]) for c in raw[start_idx:end_idx]])

    fig, (ax, ax_v) = plt.subplots(2, 1, figsize=(15, 8.5), facecolor='#0b0e14',
                                   gridspec_kw={'height_ratios': [3.5, 1]})

    x = draw_candlesticks(ax, sub_dates, opens, highs, lows, closes)
    title = f"LOSING TRADE AUDIT: {sym} ({pattern}) | LOSS: {pnl_pct:+.2f}%"
    subtitle = f"Entry: {entry_date} @ Rs {entry_p:.2f} | Stop Loss: Rs {sl_p:.2f} | Exit: {exit_date} @ Rs {exit_p:.2f} ({exit_reason})"
    set_chart_styling(ax, title, subtitle)

    # Volume subplot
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
    rel_ex_idx = ex_idx - start_idx
    ax.scatter(x[rel_ex_idx], exit_p, color='#ff1744', s=160, marker='X', zorder=6, label=f"Exit: Rs {exit_p:.2f}")
    ax.annotate(f"EXIT ({exit_reason})\nRs {exit_p:.2f}\n({pnl_pct:+.2f}%)", (x[rel_ex_idx], exit_p),
                xytext=(0, -25), textcoords='offset points', color='#ff8a80', fontweight='bold',
                ha='center', va='top', bbox=dict(boxstyle='round,pad=0.2', facecolor='#2c1e21', edgecolor='#ff1744'))

    # Structured Audit Box (Observed vs Measured vs Inferred)
    audit_text = (
        f"[OBSERVED]: {observed}\n"
        f"[MEASURED]: {measured}\n"
        f"[INFERRED]: {inferred}"
    )
    ax.text(0.02, 0.16, audit_text, transform=ax.transAxes, color='#ffffff', fontsize=9.2,
            bbox=dict(boxstyle='round,pad=0.5', facecolor='#1e222d', edgecolor='#ff5252', alpha=0.92))

    ax.legend(loc='upper left', facecolor='#1e222d', edgecolor='#2a2e39', fontsize=9)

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
    with open('data/unified_backtest_trades.json') as f:
        trades = json.load(f)

    # 1. SBICARD
    plot_losing_trade(
        sym='SBICARD', entry_date='2025-04-01', exit_date='2025-04-07', pattern='MULTI_MONTH_BASE',
        entry_p=881.0, sl_p=810.63, exit_p=763.50, pnl_pct=-13.58, exit_reason='GAP_DOWN_STOP',
        observed="Stock broke out above 880, then 4 sessions later gapped down severely to open at 763.50, bypassing the 810.63 stop.",
        measured="Gap down open was -5.8% below stop price. Total loss -13.58% after 0.28% friction. Held 5 sessions.",
        inferred="Overnight macro/earnings surprise caused an air-pocket gap. The backtester accurately filled at Open rather than synthetic stop.",
        filename="current_loser_01_sbicard_gapstop.png"
    )

    # 2. GAIL
    plot_losing_trade(
        sym='GAIL', entry_date='2025-06-12', exit_date='2025-06-19', pattern='MULTI_MONTH_BASE',
        entry_p=202.40, sl_p=181.94, exit_p=181.94, pnl_pct=-10.36, exit_reason='NORMAL_STOP',
        observed="Entered on breakout above 200 base. Reversed on Day 2 with consecutive red distribution candles down to stop 181.94.",
        measured="Structural stop distance was 10.11% (181.94 vs 202.40). Breakout candle volume was 1.4x 20-day SMA.",
        inferred="Bull trap failure. Structural stop was wider than desired (10.11% vs 6.5% ideal), amplifying the dollar loss.",
        filename="current_loser_02_gail_stop.png"
    )

    # 3. KROSS
    plot_losing_trade(
        sym='KROSS', entry_date='2026-02-17', exit_date='2026-02-23', pattern='CUP_AND_HANDLE',
        entry_p=224.40, sl_p=203.97, exit_p=203.97, pnl_pct=-9.36, exit_reason='NORMAL_STOP',
        observed="Cup with shallow handle formed. Entered on breakout at 224.40. Stalled immediately and broke below handle low.",
        measured="Handle length 6 bars; stop distance 9.10%. Exit triggered at 203.97 after 5 sessions.",
        inferred="Lack of institutional follow-through volume after breakout; failed breakout turned into handle breakdown.",
        filename="current_loser_03_kross_cuphandle.png"
    )

    # 4. BHARATFORG
    plot_losing_trade(
        sym='BHARATFORG', entry_date='2026-08-10', exit_date='2026-08-10', pattern='MULTI_MONTH_BASE',
        entry_p=2278.80, sl_p=2071.59, exit_p=2071.59, pnl_pct=-9.35, exit_reason='DAY1_INTRADAY_STOP',
        observed="Entered on breakout morning at 2278.80. Massive intraday reversal plunge touched the 2071.59 stop on the same session.",
        measured="Day-1 high-to-low range exceeded 10.5%. Exited at exact stop level 2071.59 on Day 1.",
        inferred="Immediate false breakout with violent intraday rejection. Engine's Day-1 stop protection prevented an even larger drawdown.",
        filename="current_loser_04_bharatforg_day1stop.png"
    )

    # 5. FIEMIND
    plot_losing_trade(
        sym='FIEMIND', entry_date='2025-12-22', exit_date='2025-12-30', pattern='MULTI_MONTH_BASE',
        entry_p=2428.00, sl_p=2189.00, exit_p=2189.00, pnl_pct=-10.10, exit_reason='NORMAL_STOP',
        observed="Broke out of consolidation base at 2428.00. Formed three distribution bars and fell straight into 2189.00 stop.",
        measured="Stop distance was 9.84%. Held 6 bars. Total realized loss -10.10% with friction.",
        inferred="Breakout failure from overhead resistance. Base was insufficiently consolidated before breakout attempt.",
        filename="current_loser_05_fiemind_stop.png"
    )

    # 6. LTM
    plot_losing_trade(
        sym='LTM', entry_date='2024-12-11', exit_date='2024-12-20', pattern='SYMMETRICAL_TRIANGLE',
        entry_p=6634.60, sl_p=6055.12, exit_p=6055.12, pnl_pct=-8.99, exit_reason='NORMAL_STOP',
        observed="Entered on upper trendline breakout of symmetrical triangle at 6634.60. Rolled over and breached lower support trendline.",
        measured="Bars held: 8 sessions. PnL: -8.99% after friction. Stop hit at 6055.12.",
        inferred="Triangle failed to sustain directional bias; breakdown occurred through the apex support.",
        filename="current_loser_06_ltm_symtriangle.png"
    )

    # 7. MUTHOOTMF
    plot_losing_trade(
        sym='MUTHOOTMF', entry_date='2025-07-24', exit_date='2025-07-29', pattern='CUP_AND_HANDLE',
        entry_p=176.49, sl_p=161.47, exit_p=161.47, pnl_pct=-8.77, exit_reason='NORMAL_STOP',
        observed="Passed Cup & Handle criteria. Entered at 176.49. Next day gapped down and hit stop at 161.47.",
        measured="Held 4 sessions. Loss -8.77%. Stop distance was 8.51%.",
        inferred="Handle retest failed to hold right rim pivot; rejection led directly to stop breach.",
        filename="current_loser_07_muthootmf_cuphandle.png"
    )

    # 8. SETFGOLD
    plot_losing_trade(
        sym='SETFGOLD', entry_date='2025-04-02', exit_date='2025-04-07', pattern='ASCENDING_TRIANGLE',
        entry_p=78.67, sl_p=74.74, exit_p=74.74, pnl_pct=-5.26, exit_reason='NORMAL_STOP',
        observed="Ascending triangle breakout at 78.67. Reversed alongside broad market on Day 3 and hit 74.74 stop.",
        measured="Stop distance was 5.00%. Loss -5.26% with friction. Held 4 sessions.",
        inferred="Ascending support trendline failed to provide buying support on pullback.",
        filename="current_loser_08_setfgold_asctriangle.png"
    )

if __name__ == '__main__':
    main()
