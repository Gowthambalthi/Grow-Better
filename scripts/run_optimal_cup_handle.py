"""
scripts/run_optimal_cup_handle.py
---------------------------------
Executes the Authoritative Optimal Cup & Handle Strategy:
- Cup Length: 75 bars (~3.5 months)
- Handle Length: 10 bars (2 weeks)
- Max Handle Depth Ratio: <= 0.45 of cup depth
- Strict Handle Ceiling: highs inside handle < Right Rim * 0.998
- Volume Dry-Up (VDU): handle avg volume <= cup avg volume
- Version C Realistic Execution: Gap-down open stop, Day-1 intraday stop, 4.5% risk floor, 0.28% friction
"""

import os, glob, json, math, time
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor
import matplotlib.pyplot as plt
import matplotlib.patches as patches

ARTIFACT_DIR = r"C:\Users\goutham\.gemini\antigravity\brain\9c0e395d-4da1-41cb-8c07-6407a7c69969"
OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

def scan_symbol_ch(f_path):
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
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        signals = []
        last_trade_idx = -999

        clen = 75
        hlen = 10
        tot = clen + hlen

        for i in range(tot + 15, n - 26):
            if i - last_trade_idx < 15: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue

            # RS
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            # Prior uptrend >= 20%
            if i >= 120:
                prior_gain = (closes[i] - np.min(lows[i-120:i-30])) / np.min(lows[i-120:i-30])
                if prior_gain < 0.20: continue
            else: continue

            # Cup & Handle Detection (clen=75, hlen=10)
            cs = i - tot
            ce = i - hlen
            lr = np.max(highs[cs : cs + 15])
            l_idx = cs + np.argmax(highs[cs : cs + 15])
            rr = np.max(highs[ce - 10 : ce + 1])
            r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])
            if r_idx - l_idx < 20 or abs(rr - lr) / lr > 0.035: continue

            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            depth = (rim - cup_bot) / rim
            if depth < 0.10 or depth > 0.35: continue

            # Handle
            h_highs = highs[ce : i]
            h_lows = lows[ce : i]
            h_bot = np.min(h_lows)
            h_pullback = (rim - h_bot) / rim
            if h_pullback > depth * 0.45: continue # Max 45% of cup depth

            # Strict handle ceiling: no bar in handle can exceed right rim
            if np.max(h_highs) >= rr * 0.998: continue

            # VDU check
            cup_vol = np.mean(vols[cs:ce])
            h_vol = np.mean(vols[ce:i])
            if h_vol > cup_vol * 1.0: continue

            # Breakout on bar i
            if not (c_now > rim and closes[i-1] <= rim * 1.008): continue

            # Execution simulation
            next_o = opens[i + 1]
            entry_p = pivot_p = rim
            if next_o > rim * 1.030:
                entry_p = rim * 1.018
            else:
                entry_p = next_o

            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            sl_price = h_bot * 0.995
            cur_stop = max(sl_price, entry_p_fric * 0.955)

            t1 = entry_p_fric * 1.065
            t2 = entry_p_fric * 1.160
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0
            was_gap_loss = False
            exit_p_actual = None
            exit_d = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                # Day 1 intraday stop
                if k == i + 1:
                    if l_k <= cur_stop:
                        exit_p_actual = min(cur_stop, c_k)
                        exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                        exit_reason = 'DAY1_INTRADAY_STOP'
                        exit_d = dates[k]
                        break
                    continue

                # Gap down stop
                if o_k < cur_stop:
                    was_gap_loss = True
                    exit_p_actual = o_k
                    exit_p = o_k * (1.0 - FRICTION / 2.0)
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'GAP_DOWN_STOP'
                    exit_d = dates[k]
                    break

                # Target 1
                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.0028)

                # Normal stop
                if l_k <= cur_stop:
                    exit_p_actual = cur_stop
                    exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric) if t1_hit else (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'NORMAL_STOP'
                    exit_d = dates[k]
                    break

                # Trailing runner
                if t1_hit:
                    trail_low = np.min(lows[max(0, k-3):k])
                    if trail_low > cur_stop: cur_stop = trail_low

                if h_k >= t2:
                    exit_p_actual = t2
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                    exit_reason = 'TARGET_2'
                    exit_d = dates[k]
                    break

            if trade_pnl is None:
                last_k = min(i + 25, n - 1)
                exit_d = dates[last_k]
                exit_p_actual = closes[last_k]
                exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric) if t1_hit else (exit_p - entry_p_fric) / entry_p_fric
                exit_reason = 'TIME_EXIT'

            signals.append({
                'sym': sym, 'pattern': 'CUP_AND_HANDLE',
                'entry_date': dates[i + 1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_date': exit_d,
                'exit_price': round(float(exit_p_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'was_gap_loss': was_gap_loss,
                'bars_held': bars,
                'exit_reason': exit_reason,
                'left_rim': round(float(lr), 2),
                'right_rim': round(float(rr), 2),
                'cup_depth_pct': round(float(depth * 100), 1),
                'handle_low': round(float(h_bot), 2)
            })
            last_trade_idx = i

        return signals
    except: return []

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

def plot_ch_loser(sym, entry_date, exit_date, entry_p, sl_p, exit_p, pnl_pct, exit_reason,
                  lr, rr, h_bot, filename):
    path = os.path.join(OHLCV_DIR, f"{sym}.json")
    if not os.path.exists(path): return
    with open(path) as f: raw = json.load(f)['candles']
    dates = [c[0][:10] for c in raw]
    if entry_date not in dates: return

    e_idx = dates.index(entry_date)
    start_idx = max(0, e_idx - 85) # Show full 75-bar cup
    ex_idx = dates.index(exit_date) if exit_date in dates else e_idx + 10
    end_idx = min(len(dates), ex_idx + 12)

    sub_dates = dates[start_idx:end_idx]
    opens = np.array([float(c[1]) for c in raw[start_idx:end_idx]])
    highs = np.array([float(c[2]) for c in raw[start_idx:end_idx]])
    lows = np.array([float(c[3]) for c in raw[start_idx:end_idx]])
    closes = np.array([float(c[4]) for c in raw[start_idx:end_idx]])
    vols = np.array([float(c[5]) for c in raw[start_idx:end_idx]])

    fig, (ax, ax_v) = plt.subplots(2, 1, figsize=(15, 8.5), facecolor='#0b0e14',
                                   gridspec_kw={'height_ratios': [3.5, 1]})

    x = draw_candlesticks(ax, sub_dates, opens, highs, lows, closes)
    ax.set_facecolor('#131722')
    ax.grid(True, color='#2a2e39', linestyle='--', linewidth=0.5, alpha=0.7)
    title = f"OPTIMAL CUP & HANDLE LOSER AUDIT: {sym} | LOSS: {pnl_pct:+.2f}%"
    subtitle = f"Entry: {entry_date} @ Rs {entry_p:.2f} | Stop: Rs {sl_p:.2f} | Exit: {exit_date} @ Rs {exit_p:.2f} ({exit_reason})"
    ax.set_title(f"{title}\n{subtitle}", fontsize=11.5, color='#e0e3eb', pad=12, fontweight='bold', loc='left')
    ax.tick_params(colors='#787b86', labelsize=8.5)

    # Annotate Rim Ceiling
    rim_level = max(lr, rr)
    ax.axhline(rim_level, color='#00e5ff', linestyle=':', linewidth=1.5, label=f"Right Rim Resistance: Rs {rim_level:.2f}")

    # Annotate Entry
    rel_e_idx = e_idx - start_idx
    ax.scatter(x[rel_e_idx], entry_p, color='#ffd600', s=180, marker='*', zorder=6, label=f"Buy Entry: Rs {entry_p:.2f}")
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
    out_path = os.path.join(ARTIFACT_DIR, filename)
    fig.savefig(out_path, dpi=160)
    plt.close(fig)
    print(f"Generated chart: {filename}")

def main():
    print("=" * 95)
    print("  RUNNING OPTIMAL CUP & HANDLE STRATEGY (75-BAR CUP, 10-BAR HANDLE, 0.45 RATIO)")
    print("  997 NSE STOCKS | 3 YEARS (2023-2026) | REALISTIC ZERODHA FRICTION 0.28%")
    print("=" * 95)
    t0 = time.time()
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]

    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol_ch, files))

    trades = [t for sub in res for t in sub]
    trades.sort(key=lambda x: x['entry_date'])

    tot = len(trades)
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / tot * 100.0 if tot else 0
    pnls = [t['pnl_pct'] for t in trades]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = gg / gl if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr / 100.0 * aw) - ((100.0 - wr) / 100.0 * abs(al))

    print(f"Scanned {len(files)} stocks in {time.time()-t0:.2f}s | Executed Cup & Handle trades: {tot}")
    print("\n" + "=" * 95)
    print("  OPTIMAL CUP & HANDLE PERFORMANCE SUMMARY")
    print("=" * 95)
    print(f"  Total Trades (3 Years) : {tot} (~{tot/3:.0f}/year | ~{tot/150:.1f} calls/week)")
    print(f"  Win Rate               : {wr:.2f}% ({len(wins)} Wins / {len(losses)} Losses)")
    print(f"  Profit Factor          : {pf:.2f}")
    print(f"  Average Winner         : +{aw:.2f}%")
    print(f"  Average Loser          : {al:.2f}%")
    print(f"  Win/Loss Payoff Ratio  : {abs(aw/al):.2f}x")
    print(f"  Net Expectancy E(R)    : +{exp:.2f}% per trade")
    print(f"  Cumulative Net Return  : +{sum(pnls):.1f}%")
    print("=" * 95)

    with open("data/optimal_cup_handle_trades.json", "w") as fp:
        json.dump(trades, fp, indent=2)

    # Inspect and plot top losing trades
    losses.sort(key=lambda x: x['pnl_pct'])
    print(f"\nFound {len(losses)} losing trades. Plotting top 5 losers for visual audit...")

    for idx, t in enumerate(losses[:5], 1):
        filename = f"optimal_ch_loser_0{idx}_{t['sym'].lower()}.png"
        plot_ch_loser(
            sym=t['sym'], entry_date=t['entry_date'], exit_date=t['exit_date'],
            entry_p=t['entry_price'], sl_p=t['stop_price'], exit_p=t['exit_price'],
            pnl_pct=t['pnl_pct'], exit_reason=t['exit_reason'],
            lr=t['left_rim'], rr=t['right_rim'], h_bot=t['handle_low'],
            filename=filename
        )

if __name__ == '__main__':
    main()
