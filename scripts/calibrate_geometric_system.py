"""
scripts/calibrate_geometric_system.py
--------------------------------------
Calibrate the Geometric Angle Trading System to strictly 4 to 5 calls per week
(~200-250 trades/year) across the 997 NSE stock universe.
Tests multiple RS gates and volume surge multipliers to find the optimal frontier.
"""

import os, json, glob, math, time
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028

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

def calculate_angle(x_pts, y_pts, total_bars, min_p, max_p):
    if len(x_pts) < 2 or max_p <= min_p or total_bars <= 0: return 0.0
    norm_x = np.array(x_pts) / total_bars
    norm_y = (np.array(y_pts) - min_p) / (max_p - min_p)
    slope, _ = np.polyfit(norm_x, norm_y, 1)
    return float(np.degrees(np.arctan(slope)))

def scan_symbol_calib(args):
    f_path, rs_threshold, vol_surge_thresh = args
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
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * vol_surge_thresh: continue

            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.40: continue

            # RS outperformance
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < rs_threshold: continue
            else: continue

            # Upper 35% close
            rng = highs[i] - lows[i]
            if rng > 0 and (highs[i] - c_now) / rng > 0.35: continue

            detected = None
            pivot_price = None
            sl_price = None

            # 1. ASCENDING TRIANGLE
            win = 65
            if i >= win:
                w_h = highs[i - win : i]
                w_l = lows[i - win : i]
                ceil = np.max(w_h)
                min_w = np.min(w_l)
                r_pts = []
                for p in range(2, win - 2):
                    if w_h[p] >= ceil * 0.985:
                        if w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p-2] and w_h[p] >= w_h[p+1] and w_h[p] >= w_h[p+2]:
                            if len(r_pts) == 0 or (p - r_pts[-1]['idx'] >= 6):
                                r_pts.append({'idx': p, 'price': w_h[p]})
                l_pts = []
                for p in range(2, win - 2):
                    if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                        if len(l_pts) == 0 or (p - l_pts[-1]['idx'] >= 6):
                            l_pts.append({'idx': p, 'price': w_l[p]})

                if len(r_pts) >= 3 and len(l_pts) >= 3 and (r_pts[-1]['idx'] - r_pts[0]['idx'] >= 20):
                    if l_pts[-3]['price'] * 1.012 <= l_pts[-2]['price'] and l_pts[-2]['price'] * 1.012 <= l_pts[-1]['price']:
                        ang_res = calculate_angle([pt['idx'] for pt in r_pts], [pt['price'] for pt in r_pts], win, min_w, ceil)
                        ang_sup = calculate_angle([pt['idx'] for pt in l_pts], [pt['price'] for pt in l_pts], win, min_w, ceil)
                        if abs(ang_res) <= 6.0 and ang_sup >= 12.0:
                            if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                detected = 'ASCENDING_TRIANGLE'
                                pivot_price = ceil
                                sl_price = l_pts[-1]['price'] * 0.995

            # 2. CUP AND HANDLE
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
                    if r_idx - l_idx < 25 or abs(rr - lr) / lr > 0.035: continue
                    rim = max(lr, rr)
                    cup_bot = np.min(lows[l_idx : r_idx + 1])
                    depth = (rim - cup_bot) / rim
                    if depth < 0.10 or depth > 0.35: continue
                    h_highs = highs[ce : i]
                    h_lows = lows[ce : i]
                    h_bot = np.min(h_lows)
                    if (rim - h_bot) / rim > depth * 0.45: continue
                    ang_handle = calculate_angle(list(range(len(h_highs))), h_highs, hlen, h_bot, rim)
                    if ang_handle <= 2.0:
                        if c_now > rim and closes[i-1] <= rim * 1.008:
                            detected = 'CUP_AND_HANDLE'
                            pivot_price = rim
                            sl_price = h_bot * 0.995
                            break

            # 3. MULTI-MONTH BASE
            if not detected and i >= 70:
                for blen in [100, 75, 55]:
                    if i < blen: continue
                    w_h = highs[i - blen : i]
                    w_l = lows[i - blen : i]
                    bh = np.max(w_h)
                    bl = np.min(w_l)
                    depth = (bh - bl) / bh
                    if depth < 0.08 or depth > 0.28: continue
                    touches = [p for p in range(len(w_h)) if w_h[p] >= bh * 0.982]
                    if len(touches) >= 3 and (touches[-1] - touches[0] >= 18):
                        if c_now > bh and closes[i-1] <= bh * 1.008:
                            detected = 'MULTI_MONTH_BASE'
                            pivot_price = bh
                            sl_price = np.min(lows[max(0, i - 18) : i]) * 0.995
                            break

            # 4. SYMMETRICAL TRIANGLE
            if not detected and i >= 50:
                coil_len = 45
                w_h = highs[i - coil_len : i]
                w_l = lows[i - coil_len : i]
                h1, h2 = np.max(w_h[:22]), np.max(w_h[22:])
                l1, l2 = np.min(w_l[:22]), np.min(w_l[22:])
                if l2 >= l1 * 1.020 and h2 <= h1 * 1.002 and (h1 - l1) > (h2 - l2) * 1.15:
                    res = max(h1, h2)
                    min_coil = min(l1, l2)
                    ang_h = calculate_angle([10, 32], [h1, h2], coil_len, min_coil, res)
                    ang_l = calculate_angle([10, 32], [l1, l2], coil_len, min_coil, res)
                    if ang_h <= -6.0 and ang_l >= 6.0:
                        if c_now > res and closes[i-1] <= res * 1.008:
                            detected = 'SYMMETRICAL_TRIANGLE'
                            pivot_price = res
                            sl_price = l2 * 0.995

            if detected and pivot_price is not None and sl_price is not None:
                next_o = opens[i+1]
                if next_o > pivot_price * 1.030:
                    entry_p = pivot_price * 1.018
                else:
                    entry_p = next_o

                entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
                cur_stop = max(sl_price, entry_p_fric * 0.955)

                t1 = entry_p_fric * 1.065
                t2 = entry_p_fric * 1.160
                t1_hit = False
                trade_pnl = None
                bars = 0
                exit_reason = None

                for k in range(i + 1, min(i + 26, n)):
                    bars += 1
                    h = highs[k]
                    l = lows[k]
                    c = closes[k]

                    if k == i + 1:
                        if c <= cur_stop:
                            exit_p = c * (1.0 - FRICTION / 2.0)
                            trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                            exit_reason = 'DAY1_CLOSE_STOP'
                            break
                        continue

                    if not t1_hit and h >= t1:
                        t1_hit = True
                        cur_stop = max(cur_stop, entry_p_fric * 1.0028)

                    if l <= cur_stop:
                        exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                        if t1_hit:
                            trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                        else:
                            trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                        exit_reason = 'STOP' if not t1_hit else 'RUNNER_BREAKEVEN'
                        break

                    if t1_hit:
                        trail_low = np.min(lows[max(0, k - 3) : k])
                        if trail_low > cur_stop: cur_stop = trail_low

                    if h >= t2:
                        exit_p = t2 * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                        exit_reason = 'TARGET_2'
                        break

                if trade_pnl is None:
                    exit_p = closes[min(i + 25, n - 1)] * (1.0 - FRICTION / 2.0)
                    if t1_hit:
                        trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                    else:
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'TIME_EXIT'

                signals.append({
                    'sym': sym, 'pattern': detected, 'date': dates[i+1],
                    'entry_price': round(float(entry_p), 2),
                    'pnl_pct': round(float(trade_pnl * 100), 2),
                    'win': bool(trade_pnl > 0),
                    'bars': bars, 'exit_reason': exit_reason
                })
                last_trade_idx = i

        return signals
    except: return []

if __name__ == '__main__':
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    configs = [
        {'name': 'Config A (RS >= 5.0%, Vol >= 1.8x)', 'rs': 5.0, 'vol': 1.8},
        {'name': 'Config B (RS >= 7.0%, Vol >= 2.0x)', 'rs': 7.0, 'vol': 2.0},
        {'name': 'Config C (RS >= 8.5%, Vol >= 2.2x)', 'rs': 8.5, 'vol': 2.2},
    ]
    print("Running Calibration Grid across 997 NSE Stocks over 3 Years...")
    for c in configs:
        t0 = time.time()
        args_list = [(f, c['rs'], c['vol']) for f in files]
        with ProcessPoolExecutor(max_workers=12) as ex:
            res = list(ex.map(scan_symbol_calib, args_list))
        trades = [t for sub in res for t in sub]
        tot = len(trades)
        wins = [t for t in trades if t['win']]
        wr = len(wins) / tot * 100 if tot else 0
        w_low, w_high = wilson_interval(len(wins), tot)
        pnls = [t['pnl_pct'] for t in trades]
        gg = sum(p for p in pnls if p > 0)
        gl = abs(sum(p for p in pnls if p < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        aw = np.mean([p for p in pnls if p > 0]) if wins else 0
        al = np.mean([p for p in pnls if p < 0]) if (tot - len(wins)) else 0
        exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))
        pace_yr = tot / 3.0
        pace_wk = tot / 150.0
        print(f"\n{c['name']}:")
        print(f"  Trades: {tot} (~{pace_yr:.0f}/yr | ~{pace_wk:.1f}/wk) | Win Rate: {wr:.2f}% [{w_low}%, {w_high}%]")
        print(f"  Profit Factor: {pf:.2f} | Avg Win: +{aw:.2f}% | Avg Loss: {al:.2f}% | Expectancy: +{exp:.2f}%/trade | Net PnL: +{sum(pnls):.1f}%")
