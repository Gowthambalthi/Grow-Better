"""
scripts/simulate_unified_gtf_portfolio.py
-----------------------------------------
Simulates the Unified Multi-Pattern Institutional Breakout Suite:
Combining the top-performing GTF patterns:
1. Double Bottom Neckline Breakout (Rank 1 - PF 2.05)
2. Cup & Handle (Rank 2 - PF 1.88)
3. Falling Wedge (Rank 3 - PF 1.83)
4. Bull Flag & Pennant (Rank 4 - PF 1.58)

Testing on 923 NSE liquid stocks over 3 years with 0.28% Zerodha delivery friction.
Calibrating strictly to 4 to 5 high-conviction calls per week.
"""

import os, glob, json, math, sys, time
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028
SPLIT_DATE = "2025-09-16"

with open(NIFTY_PATH) as f:
    n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0: return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def scan_symbol_unified(f_path):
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

        for i in range(80, n - 26):
            if i - last_trade_idx < 18: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 2.0: continue # Institutional volume surge >= 2.0x
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # RS Gate: 60-day relative return vs Nifty >= 10.0% (True market leaders)
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 10.0: continue
            else: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.25: continue # Close in top 25% of candle

            selected_pattern = None
            pivot_price = None
            sl_price = None

            # PRIORITY 1: DOUBLE BOTTOM NECKLINE BREAKOUT (Highest PF: 2.05)
            for w in [35, 55]:
                if i < w: continue
                sub_l = lows[i - w : i - 5]
                l_troughs = []
                for p in range(2, len(sub_l) - 2):
                    if sub_l[p] <= sub_l[p-1] and sub_l[p] <= sub_l[p+1]:
                        if len(l_troughs) == 0 or p - l_troughs[-1]['p'] >= 8:
                            l_troughs.append({'p': p, 'price': sub_l[p]})
                if len(l_troughs) >= 2:
                    l_sorted = sorted(l_troughs, key=lambda x: x['price'])[:2]
                    l_sorted.sort(key=lambda x: x['p'])
                    b1, b2 = l_sorted[0], l_sorted[1]
                    if abs(b1['price'] - b2['price']) / b1['price'] <= 0.028:
                        p1, p2 = b1['p'], b2['p']
                        if p2 - p1 >= 8:
                            neckline = np.max(highs[i - w + p1 : i - w + p2 + 1])
                            if (neckline - min(b1['price'], b2['price'])) / neckline >= 0.07:
                                if c_now > neckline and closes[i-1] <= neckline * 1.01:
                                    selected_pattern = 'DOUBLE_BOTTOM_NECKLINE'
                                    pivot_price = neckline
                                    sl_price = b2['price'] * 0.995
                                    break
                if selected_pattern: break

            # PRIORITY 2: CUP AND HANDLE (PF: 1.88)
            if not selected_pattern:
                for clen in [45, 55, 65, 75]:
                    for hlen in [8, 10, 15]:
                        tot = clen + hlen
                        if i < tot: continue
                        cs = i - tot
                        ce = i - hlen
                        lr = np.max(highs[cs : cs + 15])
                        l_idx = cs + np.argmax(highs[cs : cs + 15])
                        rr = np.max(highs[ce - 10 : ce + 1])
                        r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])
                        if r_idx - l_idx < 18 or abs(rr - lr) / lr > 0.038: continue
                        rim = max(lr, rr)
                        cup_bot = np.min(lows[l_idx : r_idx + 1])
                        depth = (rim - cup_bot) / rim
                        if depth < 0.10 or depth > 0.36: continue
                        h_bot = np.min(lows[ce : i])
                        if (rim - h_bot) / rim > depth * 0.45: continue
                        cup_vol = np.mean(vols[cs:ce])
                        h_vol = np.mean(vols[ce:i])
                        if h_vol > cup_vol * 1.05: continue
                        if c_now > rim and closes[i-1] <= rim * 1.008:
                            selected_pattern = 'CUP_AND_HANDLE'
                            pivot_price = rim
                            sl_price = h_bot * 0.995
                            break
                    if selected_pattern: break

            # PRIORITY 3: FALLING WEDGE (PF: 1.83)
            if not selected_pattern:
                for w in [30, 45]:
                    if i < w: continue
                    sub_h = highs[i - w : i]
                    sub_l = lows[i - w : i]
                    h_peaks = []
                    l_troughs = []
                    for p in range(2, w - 2):
                        if sub_h[p] >= sub_h[p-1] and sub_h[p] >= sub_h[p+1] and sub_h[p] >= sub_h[p-2] and sub_h[p] >= sub_h[p+2]:
                            if len(h_peaks) == 0 or p - h_peaks[-1]['p'] >= 5: h_peaks.append({'p': p, 'price': sub_h[p]})
                        if sub_l[p] <= sub_l[p-1] and sub_l[p] <= sub_l[p+1] and sub_l[p] <= sub_l[p-2] and sub_l[p] <= sub_l[p+2]:
                            if len(l_troughs) == 0 or p - l_troughs[-1]['p'] >= 5: l_troughs.append({'p': p, 'price': sub_l[p]})
                    if len(h_peaks) >= 2 and len(l_troughs) >= 2:
                        highs_falling = h_peaks[-1]['price'] < h_peaks[0]['price'] * 0.985
                        spread_start = h_peaks[0]['price'] - l_troughs[0]['price']
                        spread_end = h_peaks[-1]['price'] - l_troughs[-1]['price']
                        is_wedging = (spread_end < spread_start * 0.65) and (spread_end > 0)
                        if highs_falling and is_wedging:
                            last_peak_p = h_peaks[-1]['price']
                            if c_now > last_peak_p and closes[i-1] <= last_peak_p * 1.01:
                                selected_pattern = 'FALLING_WEDGE'
                                pivot_price = last_peak_p
                                sl_price = l_troughs[-1]['price'] * 0.992
                                break
                    if selected_pattern: break

            # PRIORITY 4: BULL FLAG & PENNANT (PF: 1.58)
            if not selected_pattern:
                for pole_len in [8, 12]:
                    for flag_len in [6, 10]:
                        tot_len = pole_len + flag_len
                        if i < tot_len: continue
                        pole_start = i - tot_len
                        pole_end = i - flag_len
                        pole_low = np.min(lows[pole_start : pole_start + 4])
                        pole_high = np.max(highs[pole_end - 4 : pole_end])
                        pole_gain = (pole_high - pole_low) / pole_low
                        if pole_gain < 0.14 or pole_gain > 0.40: continue
                        flag_highs = highs[pole_end : i]
                        flag_lows = lows[pole_end : i]
                        flag_top = np.max(flag_highs)
                        flag_bot = np.min(flag_lows)
                        retrace = (pole_high - flag_bot) / (pole_high - pole_low)
                        if retrace > 0.40 or retrace < 0.05: continue
                        avg_flag_vol = np.mean(vols[pole_end : i])
                        if avg_flag_vol > avg_v * 0.90: continue
                        if c_now > flag_top and closes[i-1] <= flag_top * 1.01:
                            selected_pattern = 'BULL_FLAG_PENNANT'
                            pivot_price = flag_top
                            sl_price = flag_bot * 0.995
                            break
                    if selected_pattern: break

            if not selected_pattern or pivot_price is None or sl_price is None:
                continue

            next_o = opens[i+1]
            entry_p = pivot_price * 1.018 if next_o > pivot_price * 1.030 else next_o
            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(sl_price, entry_p_fric * 0.955)

            t1 = entry_p_fric * 1.065
            t2 = entry_p_fric * 1.160
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0
            exit_p_actual = None
            exit_date = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                if k == i + 1 and l_k <= cur_stop:
                    exit_p_actual = min(cur_stop, c_k)
                    exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'DAY1_INTRADAY_STOP'
                    exit_date = dates[k]
                    break

                if o_k < cur_stop:
                    exit_p_actual = o_k
                    exit_p = o_k * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'GAP_DOWN_STOP'
                    exit_date = dates[k]
                    break

                if l_k <= cur_stop:
                    exit_p_actual = cur_stop
                    exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    exit_date = dates[k]
                    break

                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.002)

                if t1_hit:
                    trail_low = np.min(lows[max(0, k-3):k])
                    if trail_low > cur_stop: cur_stop = trail_low

                if h_k >= t2:
                    exit_p_actual = t2
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                    exit_reason = 'TARGET_2'
                    exit_date = dates[k]
                    break

            if trade_pnl is None:
                exit_date = dates[min(i + 25, n - 1)]
                exit_p_actual = closes[min(i + 25, n - 1)]
                exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                exit_reason = 'TIME_EXIT'

            signals.append({
                'sym': sym,
                'pattern': selected_pattern,
                'entry_date': dates[i+1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_date': exit_date,
                'exit_price': round(float(exit_p_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'bars_held': bars,
                'exit_reason': exit_reason,
                'is_oos': bool(dates[i+1] >= SPLIT_DATE)
            })

            last_trade_idx = i

        return signals
    except Exception as e:
        return []

def main():
    t0 = time.time()
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    print(f"Executing Unified Institutional Breakout Suite across {len(files)} stocks...", flush=True)
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol_unified, files))

    trades = [t for sub in res for t in sub]
    trades.sort(key=lambda x: x['entry_date'])

    tot = len(trades)
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr, ci_l, ci_h = calculate_wilson_ci(len(wins), tot)
    pnls = [t['pnl_pct'] for t in trades]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr * aw) - ((1.0 - wr) * abs(al))

    cum = np.cumsum(pnls)
    peak = np.maximum.accumulate(cum)
    dd = peak - cum
    max_dd = np.max(dd) if len(dd) > 0 else 0

    p_counts = {}
    for t in trades:
        p_counts[t['pattern']] = p_counts.get(t['pattern'], 0) + 1

    oos_trades = [t for t in trades if t['is_oos']]
    oos_tot = len(oos_trades)
    oos_wins = [t for t in oos_trades if t['win']]
    oos_losses = [t for t in oos_trades if not t['win']]
    oos_wr = len(oos_wins) / oos_tot * 100.0 if oos_tot else 0.0
    oos_gg = sum(t['pnl_pct'] for t in oos_wins)
    oos_gl = abs(sum(t['pnl_pct'] for t in oos_losses))
    oos_pf = (oos_gg / oos_gl) if oos_gl > 0 else 999.0

    print(f"Finished in {time.time()-t0:.2f}s | Total trades generated: {tot}", flush=True)
    print("\n" + "=" * 95, flush=True)
    print("       UNIFIED MULTI-PATTERN INSTITUTIONAL BREAKOUT SUITE PERFORMANCE SUMMARY       ", flush=True)
    print("       (DOUBLE BOTTOM NECKLINE + CUP & HANDLE + FALLING WEDGE + BULL FLAG)       ", flush=True)
    print("=" * 95, flush=True)
    print(f"  Executed Trades (3 Years) : {tot} (~{tot/3:.0f}/year | ~{tot/150:.1f} calls/week)", flush=True)
    for p, c in sorted(p_counts.items(), key=lambda x: -x[1]):
        print(f"    - {p:<25}: {c} trades ({c/tot*100:.1f}%)", flush=True)
    print(f"  Win Rate (Full 3 Years)   : {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])", flush=True)
    print(f"  Profit Factor (Net)       : {pf:.2f}", flush=True)
    print(f"  Average Winner            : +{aw:.2f}%", flush=True)
    print(f"  Average Loser             : {al:.2f}%", flush=True)
    print(f"  Win/Loss Payoff Ratio     : {abs(aw/al):.2f}x", flush=True)
    print(f"  Net Expectancy E(R)       : +{exp:.2f}% per trade", flush=True)
    print(f"  Max Drawdown              : {max_dd:.1f}%", flush=True)
    print(f"  Cumulative Net Return     : +{sum(pnls):.1f}%", flush=True)
    print("-" * 95, flush=True)
    print(f"  Out-of-Sample Holdout (Sep 2025 - 2026):", flush=True)
    print(f"    - OOS Trades            : {oos_tot} (~{oos_tot/50:.1f} calls/week)", flush=True)
    print(f"    - OOS Win Rate          : {oos_wr:.2f}%", flush=True)
    print(f"    - OOS Profit Factor     : {oos_pf:.2f}", flush=True)
    print("=" * 95, flush=True)

if __name__ == '__main__':
    main()
