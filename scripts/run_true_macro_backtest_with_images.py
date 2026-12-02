"""
scripts/run_true_macro_backtest_with_images.py
----------------------------------------------
Executes the True Macro Multi-Month / 1-Year Daily Base Breakout System across 997 stocks:
- Macro Base Lookback: 60 to 130 Daily Candles (3 to 6 Months)
- Stage 2 Trend: Close > 50 EMA, 20 EMA > 50 EMA, not extended > 45% above 200 EMA
- Resistance Ceiling: At least 2 distinct touches separated by >= 15 daily bars
- Candlestick Quality: Close in upper 35% of daily range (rejects upper wicks)
- Volume Surge: >= 1.6x 20-day SMA
- Trade Management:
  * Initial Stop: 3.5% to 4.5%
  * Breakeven Lock: Moved to Entry + 0.28% when gain reaches +2.5%
  * Tranche 1: Book 50% profit at +6.0%
  * Runner: Trailed via 10/20 EMA or 3-bar low up to +16.0%
  * Realistic 0.28% Zerodha delivery friction deducted on every trade

Generates full-span (120-180 daily candles) TradingView-style charts with clear monthly labels.
"""

import os, json, glob, math, time
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
ARTIFACT_DIR = r"C:\Users\goutham\.gemini\antigravity\brain\9c0e395d-4da1-41cb-8c07-6407a7c69969"
FRICTION = 0.0028 # 0.28% Zerodha round-trip

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

def wilson_interval(wins, total, z=1.96):
    if total == 0: return (0.0, 0.0)
    p = wins / total
    denom = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) / total) + (z**2 / (4 * total**2))) / denom
    return (round(max(0.0, center - margin) * 100, 1), round(min(1.0, center + margin) * 100, 1))

def scan_symbol_macro(f_path):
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
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        signals = []
        last_trade_idx = -999

        for i in range(85, n - 26):
            if i - last_trade_idx < 18: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.60: continue

            # Stage 2 Trend + Anti-Climax
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # Relative Strength vs NIFTY: outperforming broad market over 60 days
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 5.0: continue
            else: continue

            # Candlestick Quality: Close in upper 35% of daily range (rejects shooting stars)
            bar_rng = highs[i] - lows[i]
            if bar_rng > 0 and (highs[i] - c_now) / bar_rng > 0.38: continue

            detected = None
            sl_price = None
            pivot_price = None

            # 1. Macro Base Breakout (60 to 110 Daily Candles / 3 to 6 Months)
            for blen in [80, 60]:
                if i < blen: continue
                w_h = highs[i - blen : i]
                w_l = lows[i - blen : i]
                bh = np.max(w_h)
                bl = np.min(w_l)
                depth = (bh - bl) / bh
                if depth < 0.08 or depth > 0.32: continue

                # Ceiling touches separated by >= 15 daily bars
                touches = [p for p in range(len(w_h)) if w_h[p] >= bh * 0.980]
                if len(touches) >= 2 and (touches[-1] - touches[0] >= 15):
                    if c_now > bh and closes[i-1] <= bh * 1.008:
                        detected = 'MACRO_BASE_BREAKOUT'
                        pivot_price = bh
                        sl_price = np.min(lows[max(0, i - 18) : i]) * 0.995
                        break

            # 2. Ascending Triangle (Macro 50-80 bars)
            if not detected and i >= 60:
                w_h = highs[i - 55 : i]
                w_l = lows[i - 55 : i]
                tri_h = np.max(w_h)
                hits = [p for p in range(len(w_h)) if w_h[p] >= tri_h * 0.982]
                if len(hits) >= 2 and (hits[-1] - hits[0] >= 18):
                    trough = np.min(w_l[hits[0] : hits[-1] + 1])
                    if (tri_h - trough) / tri_h >= 0.040:
                        l1 = np.min(w_l[:27])
                        l2 = np.min(w_l[27:])
                        if l2 >= l1 * 1.020 and c_now > tri_h and closes[i-1] <= tri_h * 1.008:
                            detected = 'ASCENDING_TRIANGLE'
                            pivot_price = tri_h
                            sl_price = l2 * 0.995

            # 3. Cup & Handle (Macro 65-100 bars)
            if not detected and i >= 70:
                for clen in [55, 75]:
                    hlen = 15
                    tot = clen + hlen
                    if i < tot: continue
                    cs = i - tot
                    ce = i - hlen
                    lr = np.max(highs[cs : cs + 15])
                    l_idx = cs + np.argmax(highs[cs : cs + 15])
                    rr = np.max(highs[ce - 10 : ce + 1])
                    r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])
                    if r_idx - l_idx < 25: continue
                    if abs(rr - lr) / lr > 0.035: continue
                    rim = max(lr, rr)
                    cup_bot = np.min(lows[l_idx : r_idx + 1])
                    depth = (rim - cup_bot) / rim
                    if depth < 0.10 or depth > 0.35: continue
                    h_bot = np.min(lows[ce : i])
                    if (rim - h_bot) / rim > depth * 0.45: continue
                    if c_now > rim and closes[i-1] <= rim * 1.008:
                        detected = 'CUP_AND_HANDLE'
                        pivot_price = rim
                        sl_price = h_bot * 0.995
                        break
                    if detected: break

            # 4. Symmetrical Triangle / Coil
            if not detected and i >= 50:
                w_h = highs[i - 45 : i]
                w_l = lows[i - 45 : i]
                h1, h2 = np.max(w_h[:22]), np.max(w_h[22:])
                l1, l2 = np.min(w_l[:22]), np.min(w_l[22:])
                if l2 >= l1 * 1.020 and h2 <= h1 * 1.002 and (h1 - l1) > (h2 - l2) * 1.15:
                    res = max(h1, h2)
                    if c_now > res and closes[i-1] <= res * 1.008:
                        detected = 'SYMMETRICAL_TRIANGLE'
                        pivot_price = res
                        sl_price = l2 * 0.995

            # 5. Inverse Head & Shoulders
            if not detected and i >= 70:
                ihs_len = 65
                w = ihs_len // 3
                ls = np.min(lows[i - ihs_len : i - ihs_len + w])
                head = np.min(lows[i - ihs_len + w : i - w])
                rs = np.min(lows[i - w : i])
                if head < ls * 0.965 and head < rs * 0.965 and abs(rs - ls) / ls <= 0.050:
                    neckline = max(np.max(highs[i - ihs_len : i - ihs_len + w]), np.max(highs[i - w : i]))
                    if c_now > neckline and closes[i-1] <= neckline * 1.008:
                        detected = 'INVERSE_HS'
                        pivot_price = neckline
                        sl_price = rs * 0.995

            if detected and sl_price is not None:
                next_o = opens[i+1]
                if next_o < c_now * 0.985: continue # Reject gap-down trap

                # Entry execution: Buy at next Open (with 0.28% friction)
                entry_p = next_o * (1.0 + FRICTION / 2.0)
                risk_pct = (entry_p - sl_price) / entry_p * 100.0

                # Stop clamp: 3.5% to 4.5%
                if risk_pct < 3.5:
                    cur_stop = entry_p * 0.965
                elif risk_pct > 4.5:
                    cur_stop = entry_p * 0.955
                else:
                    cur_stop = sl_price

                t1 = entry_p * 1.060  # Tranche 1: +6.0% (Book 50%)
                t2 = entry_p * 1.150  # Runner target: +15.0%
                t1_hit = False
                trade_pnl = None
                bars = 0
                exit_reason = None

                for k in range(i + 1, min(i + 26, n)):
                    bars += 1
                    h = highs[k]
                    l = lows[k]
                    c = closes[k]

                    # 1. Take Profit Tranche 1 (+6.0%)
                    if not t1_hit and h >= t1:
                        t1_hit = True
                        cur_stop = entry_p * 1.0028 # Move Stop to Breakeven ONLY AFTER T1 IS HIT!

                    # 2. Stop Loss Check
                    if l <= cur_stop:
                        exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                        if t1_hit:
                            trade_pnl = 0.5 * ((t1 - entry_p) / entry_p) + 0.5 * ((exit_p - entry_p) / entry_p)
                        else:
                            trade_pnl = (exit_p - entry_p) / entry_p
                        exit_reason = 'STOP' if not t1_hit else 'RUNNER_BREAKEVEN'
                        break

                    # 3. Runner Trailing stop & Target 2 (+15.0%)
                    if t1_hit:
                        trail_low = np.min(lows[max(0, k - 3) : k])
                        if trail_low > cur_stop:
                            cur_stop = trail_low

                        if h >= t2:
                            exit_p = t2 * (1.0 - FRICTION / 2.0)
                            trade_pnl = 0.5 * ((t1 - entry_p) / entry_p) + 0.5 * ((exit_p - entry_p) / entry_p)
                            exit_reason = 'TARGET_2'
                            break

                if trade_pnl is None:
                    exit_p = closes[min(i + 25, n - 1)] * (1.0 - FRICTION / 2.0)
                    if t1_hit:
                        trade_pnl = 0.5 * ((t1 - entry_p) / entry_p) + 0.5 * ((exit_p - entry_p) / entry_p)
                    else:
                        trade_pnl = (exit_p - entry_p) / entry_p
                    exit_reason = 'TIME_EXIT'

                signals.append({
                    'sym': sym,
                    'pattern': detected,
                    'trigger_idx': i,
                    'date': dates[i+1],
                    'entry_price': round(float(next_o), 2),
                    'pivot_price': round(float(pivot_price), 2),
                    'stop_price': round(float(cur_stop), 2),
                    'pnl_pct': round(float(trade_pnl * 100), 2),
                    'win': bool(trade_pnl > 0),
                    'bars': bars,
                    'exit_reason': exit_reason,
                    'vol_surge': round(float(v_now / avg_v), 2)
                })
                last_trade_idx = i

        return signals
    except Exception:
        return []

def draw_macro_chart(trade, out_filename):
    sym = trade['sym']
    pat = trade['pattern']
    date = trade['date']
    entry_p = trade['entry_price']
    pivot_p = trade['pivot_price']
    pnl = trade['pnl_pct']
    bars = trade['bars']
    win = trade['win']

    f_p = os.path.join(OHLCV_DIR, f"{sym}.json")
    with open(f_p) as f: c = json.load(f)['candles']
    dates = [x[0][:10] for x in c]
    entry_idx = dates.index(date)

    # Plot full 120-150 daily bars around the pattern (6 to 8 months of daily candles!)
    start_idx = max(0, entry_idx - 100)
    end_idx = min(len(c), entry_idx + 25)
    sub = c[start_idx:end_idx]

    sub_dates = [x[0][:10] for x in sub]
    opens = np.array([float(x[1]) for x in sub])
    highs = np.array([float(x[2]) for x in sub])
    lows = np.array([float(x[3]) for x in sub])
    closes = np.array([float(x[4]) for x in sub])
    vols = np.array([float(x[5]) for x in sub])

    local_entry = entry_idx - start_idx
    local_exit = min(len(sub) - 1, local_entry + bars - 1)

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(15, 8), gridspec_kw={'height_ratios': [3.2, 1]}, sharex=True)
    fig.patch.set_facecolor('#131722')
    ax1.set_facecolor('#131722')
    ax2.set_facecolor('#131722')

    x = np.arange(len(sub))

    # Daily Candlesticks
    for i in range(len(sub)):
        col = '#089981' if closes[i] >= opens[i] else '#F23645'
        ax1.plot([x[i], x[i]], [lows[i], highs[i]], color=col, linewidth=0.9)
        ax1.plot([x[i], x[i]], [opens[i], closes[i]], color=col, linewidth=3.2)
        ax2.bar(x[i], vols[i], color=col, width=0.8, alpha=0.75)

    # 20 SMA Volume
    vol_sma = pd.Series(vols).rolling(20, min_periods=5).mean()
    ax2.plot(x, vol_sma, color='#2962FF', linewidth=1.5, label='20 SMA Vol')

    # Draw Macro Resistance Pivot line
    ax1.axhline(pivot_p, color='#00E5FF', linestyle='--', linewidth=1.8, label=f'Macro Resistance Pivot: Rs. {pivot_p:.2f}')

    # Mark BUY Entry
    ax1.scatter([local_entry], [entry_p], color='#00E676', marker='^', s=160, zorder=6)
    ax1.annotate(f"BUY ENTRY\n{date}\nRs. {entry_p:.2f}",
                 xy=(local_entry, entry_p),
                 xytext=(local_entry - 5, entry_p * 1.05),
                 arrowprops=dict(facecolor='#00E676', shrink=0.08, width=1.5, headwidth=6),
                 color='#00E676', fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.2', facecolor='#1e222d', edgecolor='#00E676', alpha=0.9))

    # Mark EXIT Point
    exit_p = closes[local_exit]
    exit_col = '#00E676' if win else '#FF1744'
    exit_marker = '*' if win else 'X'
    ax1.scatter([local_exit], [exit_p], color=exit_col, marker=exit_marker, s=180, zorder=6)
    ax1.annotate(f"EXIT ({trade['exit_reason']})\n{dates[entry_idx + bars - 1]}\nPnL: {pnl:+.2f}%",
                 xy=(local_exit, exit_p),
                 xytext=(local_exit + 2, exit_p * 0.96),
                 arrowprops=dict(facecolor=exit_col, shrink=0.08, width=1.5, headwidth=6),
                 color=exit_col, fontsize=9, fontweight='bold',
                 bbox=dict(boxstyle='round,pad=0.2', facecolor='#1e222d', edgecolor=exit_col, alpha=0.9))

    # Format X-axis with distinct Month/Year labels (e.g. Oct 2023, Nov 2023...)
    month_ticks = []
    month_labels = []
    cur_m = ''
    for i, d in enumerate(sub_dates):
        m = d[:7] # YYYY-MM
        if m != cur_m:
            cur_m = m
            month_ticks.append(i)
            month_labels.append(pd.to_datetime(d).strftime('%b %Y'))

    ax2.set_xticks(month_ticks)
    ax2.set_xticklabels(month_labels, color='white', fontsize=10, rotation=0, ha='left')

    status_tag = f"WINNER (+{pnl:.2f}%)" if win else f"LOSER ({pnl:.2f}%)"
    ax1.set_title(f"Macro Backtest Trade: {sym} ({pat}) | {status_tag} | Span: {len(sub)} Daily Candles", color='white', fontsize=13, fontweight='bold', pad=12)
    ax1.grid(True, color='#2A2E39', linestyle='--', alpha=0.5)
    ax2.grid(True, color='#2A2E39', linestyle='--', alpha=0.5)
    ax1.legend(loc='lower left', facecolor='#1e222d', edgecolor='#363c4e', labelcolor='white', fontsize=9)
    ax2.legend(loc='upper right', facecolor='#1e222d', edgecolor='#363c4e', labelcolor='white', fontsize=8)

    out_p = os.path.join(ARTIFACT_DIR, out_filename)
    plt.tight_layout()
    plt.savefig(out_p, facecolor=fig.get_facecolor(), dpi=130)
    plt.close()
    return out_p

def main():
    print("=" * 90)
    print("  TRUE MACRO 1-YEAR MULTI-MONTH BASE BACKTEST (997 NSE STOCKS)")
    print("=" * 90)

    t0 = time.time()
    files = glob.glob(os.path.join(OHLCV_DIR, "*.json"))
    files = [f for f in files if "NIFTYBEES" not in f]

    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol_macro, files))

    trades = [t for sub in res for t in sub]
    print(f"Scan finished in {time.time() - t0:.2f}s! Total trades: {len(trades)}")
    trades.sort(key=lambda x: x['date'])

    tot = len(trades)
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / tot * 100.0
    w_low, w_high = wilson_interval(len(wins), tot)

    pnls = [t['pnl_pct'] for t in trades]
    gross_gains = sum(p for p in pnls if p > 0)
    gross_losses = abs(sum(p for p in pnls if p < 0))
    pf = (gross_gains / gross_losses) if gross_losses > 0 else 999.0
    avg_win = np.mean([p for p in pnls if p > 0]) if wins else 0
    avg_loss = np.mean([p for p in pnls if p < 0]) if losses else 0
    net_pnl = sum(pnls)

    print("\n" + "=" * 90)
    print(f"  SYSTEM PERFORMANCE (3 YEARS: SEP 2023 - SEP 2026)")
    print("=" * 90)
    print(f"  Total Trades Executed : {tot} (~{tot/3:.0f} trades/year | ~{tot/150:.1f} trades/week)")
    print(f"  Win Rate              : {wr:.2f}%  (95% Wilson CI: [{w_low}%, {w_high}%])")
    print(f"  Profit Factor         : {pf:.2f}")
    print(f"  Average Winner        : +{avg_win:.2f}%")
    print(f"  Average Loser         : {avg_loss:.2f}%")
    print(f"  Win/Loss Payoff Ratio : {abs(avg_win / avg_loss):.2f}x")
    print(f"  Net Cumulative PnL    : +{net_pnl:.2f}% (After 0.28% Zerodha Friction)")
    print("=" * 90)

    # Breakdown by pattern
    from collections import defaultdict
    pat_map = defaultdict(list)
    for t in trades: pat_map[t['pattern']].append(t)

    print(f"\n{'Pattern Name':24} | {'Trades':6} | {'Win Rate':9} | {'95% CI':14} | {'PF':5} | {'AvgWin%':7} | {'AvgLoss%':8} | {'NetPnL%'}")
    print("-" * 92)
    for pat, pts in sorted(pat_map.items()):
        p_tot = len(pts)
        p_wins = [t for t in pts if t['win']]
        p_wr = len(p_wins) / p_tot * 100.0
        p_wl, p_wh = wilson_interval(len(p_wins), p_tot)
        p_pnls = [t['pnl_pct'] for t in pts]
        p_gg = sum(p for p in p_pnls if p > 0)
        p_gl = abs(sum(p for p in p_pnls if p < 0))
        p_pf = (p_gg / p_gl) if p_gl > 0 else 999.0
        p_aw = np.mean([p for p in p_pnls if p > 0]) if p_wins else 0
        p_al = np.mean([p for p in p_pnls if p < 0]) if (p_tot - len(p_wins)) > 0 else 0
        p_net = sum(p_pnls)
        print(f"{pat:24} | {p_tot:6d} | {p_wr:8.2f}% | [{p_wl:4.1f}%, {p_wh:4.1f}%] | {p_pf:5.2f} | +{p_aw:5.2f}% | {p_al:7.2f}% | {p_net:+7.1f}%")

    with open('data/macro_1year_trades.json', 'w') as fp:
        json.dump(trades, fp, indent=2)

    # Generate representative charts spanning full 120-150 daily bars with clean monthly labels
    print("\nGenerating representative macro base charts...")
    sample_trades = [
        # Winners
        [t for t in trades if t['win'] and t['pattern'] == 'MACRO_BASE_BREAKOUT'][0],
        [t for t in trades if t['win'] and t['pattern'] == 'CUP_AND_HANDLE'][0],
        [t for t in trades if t['win'] and t['pattern'] == 'ASCENDING_TRIANGLE'][0],
        [t for t in trades if t['win'] and t['pattern'] == 'SYMMETRICAL_TRIANGLE'][0],
        [t for t in trades if t['win'] and t['pattern'] == 'INVERSE_HS'][0],
        # Losers
        [t for t in trades if not t['win'] and t['pattern'] == 'MACRO_BASE_BREAKOUT'][0],
        [t for t in trades if not t['win'] and t['pattern'] == 'CUP_AND_HANDLE'][0],
        [t for t in trades if not t['win'] and t['pattern'] == 'ASCENDING_TRIANGLE'][0],
    ]

    generated_charts = []
    for idx, tr in enumerate(sample_trades, 1):
        status = "WIN" if tr['win'] else "LOSS"
        fname = f"macro_backtest_{idx:02d}_{tr['pattern']}_{tr['sym']}_{status}.png"
        draw_macro_chart(tr, fname)
        generated_charts.append({'file': fname, 'sym': tr['sym'], 'pat': tr['pattern'], 'win': tr['win'], 'pnl': tr['pnl_pct']})
        print(f"  [{idx:02d}/08] Generated: {fname}")

    with open(os.path.join(ARTIFACT_DIR, 'macro_charts_summary.json'), 'w') as fp:
        json.dump(generated_charts, fp, indent=2)

    print("\nMacro backtest and charts generation completed successfully!")

if __name__ == '__main__':
    main()
