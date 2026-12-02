"""
scripts/backtest_all_gtf_breakout_patterns.py
---------------------------------------------
Deep Quantitative Audit of All 7 GTF Bullish Breakout Patterns:
1. Cup and Handle
2. Ascending Triangle
3. Bull Flag & Pennant
4. Falling Wedge
5. Symmetrical Triangle
6. Rectangle / Range Breakout (Darvas Box)
7. Double Bottom Neckline Breakout (W-Pattern)

Tested across 923 Liquid NSE Stocks over 3 Years (2023-2026)
Accounting for realistic Zerodha 0.28% delivery friction and In-Sample / Out-of-Sample validation.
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

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0: return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def evaluate_stock_patterns(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp:
            c = json.load(fp)['candles']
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
        atr14 = calculate_atr(highs, lows, closes, 14)

        signals = []
        last_trade_idx = -999

        for i in range(80, n - 26):
            if i - last_trade_idx < 15: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.50: continue

            # RS Gate: 60-day relative return vs Nifty >= 2.0%
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 2.0: continue
            else: continue

            # Close in upper 35% of daily candle
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            detected_patterns = []

            # =========================================================================
            # 1. CUP AND HANDLE
            # =========================================================================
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
                        detected_patterns.append(('CUP_AND_HANDLE', rim, h_bot * 0.995))
                        break
                if any(p[0] == 'CUP_AND_HANDLE' for p in detected_patterns): break

            # =========================================================================
            # 2. ASCENDING TRIANGLE
            # =========================================================================
            for w in [40, 55, 70]:
                if i < w: continue
                w_h = highs[i - w : i]
                w_l = lows[i - w : i]
                ceil = np.max(w_h)
                floor = np.min(w_l)
                base_depth = (ceil - floor) / ceil
                if base_depth < 0.08 or base_depth > 0.28: continue
                r_touches = []
                s_lows = []
                for p in range(2, w - 2):
                    if w_h[p] >= ceil * 0.980 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p+1]:
                        if len(r_touches) == 0 or (p - r_touches[-1] >= 5): r_touches.append(p)
                    if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                        if len(s_lows) == 0 or (p - s_lows[-1]['p'] >= 6): s_lows.append({'p': p, 'price': w_l[p]})
                if len(r_touches) >= 2 and len(s_lows) >= 2:
                    is_rising = (s_lows[-1]['price'] > s_lows[0]['price'] * 1.03)
                    spread_first = ceil - s_lows[0]['price']
                    spread_last = ceil - s_lows[-1]['price']
                    is_contracting = (spread_last <= spread_first * 0.60)
                    if is_rising and is_contracting:
                        if c_now > ceil and closes[i-1] <= ceil * 1.008:
                            detected_patterns.append(('ASCENDING_TRIANGLE', ceil, s_lows[-1]['price'] * 0.995))
                            break

            # =========================================================================
            # 3. BULL FLAG & PENNANT (Continuation)
            # =========================================================================
            for pole_len in [8, 12]:
                for flag_len in [6, 10]:
                    tot_len = pole_len + flag_len
                    if i < tot_len: continue
                    pole_start = i - tot_len
                    pole_end = i - flag_len
                    pole_low = np.min(lows[pole_start : pole_start + 4])
                    pole_high = np.max(highs[pole_end - 4 : pole_end])
                    pole_gain = (pole_high - pole_low) / pole_low
                    if pole_gain < 0.12 or pole_gain > 0.45: continue

                    flag_highs = highs[pole_end : i]
                    flag_lows = lows[pole_end : i]
                    flag_top = np.max(flag_highs)
                    flag_bot = np.min(flag_lows)
                    retrace = (pole_high - flag_bot) / (pole_high - pole_low)
                    if retrace > 0.45 or retrace < 0.05: continue

                    avg_flag_vol = np.mean(vols[pole_end : i])
                    if avg_flag_vol > avg_v * 0.95: continue

                    if c_now > flag_top and closes[i-1] <= flag_top * 1.01:
                        detected_patterns.append(('BULL_FLAG_PENNANT', flag_top, flag_bot * 0.995))
                        break
                if any(p[0] == 'BULL_FLAG_PENNANT' for p in detected_patterns): break

            # =========================================================================
            # 4. FALLING WEDGE
            # =========================================================================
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
                            detected_patterns.append(('FALLING_WEDGE', last_peak_p, l_troughs[-1]['price'] * 0.992))
                            break

            # =========================================================================
            # 5. SYMMETRICAL TRIANGLE
            # =========================================================================
            for w in [30, 45]:
                if i < w: continue
                sub_h = highs[i - w : i]
                sub_l = lows[i - w : i]
                h_peaks = []
                l_troughs = []
                for p in range(2, w - 2):
                    if sub_h[p] >= sub_h[p-1] and sub_h[p] >= sub_h[p+1]:
                        if len(h_peaks) == 0 or p - h_peaks[-1]['p'] >= 5: h_peaks.append({'p': p, 'price': sub_h[p]})
                    if sub_l[p] <= sub_l[p-1] and sub_l[p] <= sub_l[p+1]:
                        if len(l_troughs) == 0 or p - l_troughs[-1]['p'] >= 5: l_troughs.append({'p': p, 'price': sub_l[p]})

                if len(h_peaks) >= 2 and len(l_troughs) >= 2:
                    highs_falling = h_peaks[-1]['price'] < h_peaks[0]['price'] * 0.985
                    lows_rising = l_troughs[-1]['price'] > l_troughs[0]['price'] * 1.025
                    spread_start = h_peaks[0]['price'] - l_troughs[0]['price']
                    spread_end = h_peaks[-1]['price'] - l_troughs[-1]['price']
                    is_contracting = (spread_end <= spread_start * 0.60) and (spread_end > 0)

                    if highs_falling and lows_rising and is_contracting:
                        last_peak_p = h_peaks[-1]['price']
                        if c_now > last_peak_p and closes[i-1] <= last_peak_p * 1.01:
                            detected_patterns.append(('SYMMETRICAL_TRIANGLE', last_peak_p, l_troughs[-1]['price'] * 0.995))
                            break

            # =========================================================================
            # 6. RECTANGLE / RANGE BREAKOUT (Darvas Box)
            # =========================================================================
            for w in [25, 40]:
                if i < w: continue
                sub_h = highs[i - w : i]
                sub_l = lows[i - w : i]
                ceil = np.max(sub_h)
                floor = np.min(sub_l)
                box_height = (ceil - floor) / ceil
                if box_height < 0.07 or box_height > 0.18: continue

                ceil_touches = np.sum(sub_h >= ceil * 0.982)
                floor_touches = np.sum(sub_l <= floor * 1.020)
                if ceil_touches >= 2 and floor_touches >= 2:
                    if c_now > ceil and closes[i-1] <= ceil * 1.008:
                        mid_box = (ceil + floor) / 2.0
                        sl = max(floor * 0.995, mid_box)
                        detected_patterns.append(('RECTANGLE_BOX', ceil, sl))
                        break

            # =========================================================================
            # 7. DOUBLE BOTTOM (W-Pattern) NECKLINE BREAKOUT
            # =========================================================================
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
                    b1 = l_sorted[0]
                    b2 = l_sorted[1]
                    if abs(b1['price'] - b2['price']) / b1['price'] <= 0.028:
                        p1 = b1['p']
                        p2 = b2['p']
                        if p2 - p1 >= 8:
                            neckline = np.max(highs[i - w + p1 : i - w + p2 + 1])
                            if (neckline - min(b1['price'], b2['price'])) / neckline >= 0.07:
                                if c_now > neckline and closes[i-1] <= neckline * 1.01:
                                    detected_patterns.append(('DOUBLE_BOTTOM_NECKLINE', neckline, b2['price'] * 0.995))
                                    break

            if not detected_patterns:
                continue

            for pat_name, pivot_price, sl_price in detected_patterns:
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
                gap_loss = False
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
                        gap_loss = True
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
                    'pattern': pat_name,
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
    print(f"Deep Auditing All 7 GTF Breakout Patterns across {len(files)} NSE stocks...", flush=True)
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(evaluate_stock_patterns, files))

    all_trades = [t for sub in res for t in sub]
    print(f"Finished scan in {time.time()-t0:.2f}s | Total signals across all patterns: {len(all_trades)}", flush=True)

    patterns = [
        'CUP_AND_HANDLE',
        'ASCENDING_TRIANGLE',
        'BULL_FLAG_PENNANT',
        'FALLING_WEDGE',
        'SYMMETRICAL_TRIANGLE',
        'RECTANGLE_BOX',
        'DOUBLE_BOTTOM_NECKLINE'
    ]

    report = []
    print("\n" + "=" * 125, flush=True)
    print("                    DEEP QUANTITATIVE AUDIT OF ALL 7 GTF BREAKOUT PATTERNS (3-YEAR NSE DATA)                    ", flush=True)
    print("=" * 125, flush=True)
    print(f"{'Pattern Name':<25} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'Wilson 95% CI':<16} {'Profit Factor':<15} {'Avg Win':<10} {'Avg Loss':<10} {'Expectancy'}", flush=True)
    print("-" * 125, flush=True)

    for p in patterns:
        p_trades = [t for t in all_trades if t['pattern'] == p]
        tot = len(p_trades)
        if tot == 0:
            print(f"{p:<25} 0 trades", flush=True)
            continue
        wins = [t for t in p_trades if t['win']]
        losses = [t for t in p_trades if not t['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(wins), tot)
        pnls = [t['pnl_pct'] for t in p_trades]
        gg = sum(x for x in pnls if x > 0)
        gl = abs(sum(x for x in pnls if x < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        aw = np.mean([x for x in pnls if x > 0]) if wins else 0.0
        al = np.mean([x for x in pnls if x < 0]) if losses else 0.0
        exp = (wr * aw) - ((1.0 - wr) * abs(al))
        cpw = tot / 150.0

        oos_trades = [t for t in p_trades if t['is_oos']]
        oos_tot = len(oos_trades)
        oos_wins = [t for t in oos_trades if t['win']]
        oos_losses = [t for t in oos_trades if not t['win']]
        oos_wr = len(oos_wins) / oos_tot * 100.0 if oos_tot else 0.0
        oos_gg = sum(t['pnl_pct'] for t in oos_wins)
        oos_gl = abs(sum(t['pnl_pct'] for t in oos_losses))
        oos_pf = (oos_gg / oos_gl) if oos_gl > 0 else 999.0

        ci_str = f"[{ci_l*100:.1f}%, {ci_h*100:.1f}%]"
        print(f"{p:<25} {tot:<8} {cpw:<9.1f}  {wr*100:<9.2f}% {ci_str:<16} {pf:<14.2f} {aw:+9.2f}% {al:9.2f}% {exp:+9.2f}%", flush=True)

        report.append({
            'pattern': p,
            'total_trades': tot,
            'calls_per_week': round(cpw, 2),
            'win_rate': round(wr * 100.0, 2),
            'wilson_ci_lower': round(ci_l * 100.0, 2),
            'wilson_ci_upper': round(ci_h * 100.0, 2),
            'profit_factor': round(pf, 2),
            'avg_winner': round(aw, 2),
            'avg_loser': round(al, 2),
            'expectancy': round(exp, 2),
            'oos_trades': oos_tot,
            'oos_win_rate': round(oos_wr, 2),
            'oos_profit_factor': round(oos_pf, 2)
        })

    print("=" * 125, flush=True)

    with open('data/all_gtf_breakout_patterns_study.json', 'w') as fp:
        json.dump(report, fp, indent=2)
    print("Report saved to data/all_gtf_breakout_patterns_study.json", flush=True)

if __name__ == '__main__':
    main()
