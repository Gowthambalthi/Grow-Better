"""
scripts/grid_search_shape_lengths_angles.py
-------------------------------------------
Exhaustive Grid Search across 997 NSE Stocks (3 Years, 0.28% Friction)
Finds the mathematically optimal length and angle/slope parameters
for EACH SEPARATE SHAPE:
1. Ascending Triangle (Window length vs ATR support slope)
2. Cup & Handle (Cup length vs Handle length vs Pullback depth)
3. Symmetrical Triangle (Window length vs Upper/Lower converging ATR slopes)
4. Multi-Month Base (Base length vs Pre-breakout handle duration)
"""

import os, glob, json, math, time, sys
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

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def calculate_wilder_rsi(closes, period=14):
    n = len(closes)
    if n < period + 2: return np.full(n, 50.0)
    diff = np.diff(closes)
    gains = np.maximum(diff, 0)
    losses = np.maximum(-diff, 0)
    avg_g = pd.Series(gains).ewm(alpha=1.0/period, adjust=False).mean().values
    avg_l = pd.Series(losses).ewm(alpha=1.0/period, adjust=False).mean().values
    rs = np.divide(avg_g, avg_l, out=np.zeros_like(avg_g), where=avg_l != 0)
    rsi = 100.0 - (100.0 / (1.0 + rs))
    return np.insert(rsi, 0, 50.0)

def load_data():
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    data = {}
    for f in files:
        sym = os.path.basename(f).replace('.json', '')
        try:
            with open(f) as fp: c = json.load(fp)['candles']
            if len(c) < 220: continue
            dates = [x[0][:10] for x in c]
            opens = np.array([float(x[1]) for x in c])
            highs = np.array([float(x[2]) for x in c])
            lows = np.array([float(x[3]) for x in c])
            closes = np.array([float(x[4]) for x in c])
            vols = np.array([float(x[5]) for x in c])
            ema20 = pd.Series(closes).ewm(span=20).mean().values
            ema50 = pd.Series(closes).ewm(span=50).mean().values
            ema200 = pd.Series(closes).ewm(span=200).mean().values
            vol_sma20 = pd.Series(vols).rolling(20).mean().values
            atr14 = calculate_atr(highs, lows, closes, 14)
            data[sym] = {
                'dates': dates, 'opens': opens, 'highs': highs,
                'lows': lows, 'closes': closes, 'vols': vols,
                'ema20': ema20, 'ema50': ema50, 'ema200': ema200,
                'vol_sma20': vol_sma20, 'atr14': atr14
            }
        except: pass
    return data

def simulate_trade_v_c(d, i, pivot_price, sl_price):
    dates, opens, highs, lows, closes = d['dates'], d['opens'], d['highs'], d['lows'], d['closes']
    n = len(dates)
    if i + 1 >= n: return None

    next_o = opens[i + 1]
    if next_o > pivot_price * 1.030:
        entry_p = pivot_price * 1.018
    else:
        entry_p = next_o

    entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
    cur_stop = max(sl_price, entry_p_fric * 0.955) # 4.5% risk floor

    t1 = entry_p_fric * 1.065
    t2 = entry_p_fric * 1.160
    t1_hit = False
    trade_pnl = None
    bars = 0
    gap_loss = False

    for k in range(i + 1, min(i + 26, n)):
        bars += 1
        o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

        if k == i + 1:
            if l_k <= cur_stop:
                exit_price_actual = min(cur_stop, c_k)
                exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                return (exit_p - entry_p_fric) / entry_p_fric * 100.0
            continue

        if o_k < cur_stop:
            exit_p = o_k * (1.0 - FRICTION / 2.0)
            return (exit_p - entry_p_fric) / entry_p_fric * 100.0

        if not t1_hit and h_k >= t1:
            t1_hit = True
            cur_stop = max(cur_stop, entry_p_fric * 1.0028)

        if l_k <= cur_stop:
            exit_p = cur_stop * (1.0 - FRICTION / 2.0)
            if t1_hit:
                return (0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)) * 100.0
            else:
                return (exit_p - entry_p_fric) / entry_p_fric * 100.0

        if t1_hit:
            trail_low = np.min(lows[max(0, k-3):k])
            if trail_low > cur_stop: cur_stop = trail_low

        if h_k >= t2:
            exit_p = t2 * (1.0 - FRICTION / 2.0)
            return (0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)) * 100.0

    last_k = min(i + 25, n - 1)
    exit_p = closes[last_k] * (1.0 - FRICTION / 2.0)
    if t1_hit:
        return (0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)) * 100.0
    else:
        return (exit_p - entry_p_fric) / entry_p_fric * 100.0

def eval_trades(trades):
    tot = len(trades)
    if tot < 15: return None
    wins = [p for p in trades if p > 0]
    losses = [p for p in trades if p <= 0]
    wr = len(wins) / tot * 100.0
    gg = sum(wins)
    gl = abs(sum(losses))
    pf = gg / gl if gl > 0 else 999.0
    aw = np.mean(wins) if wins else 0
    al = np.mean(losses) if losses else 0
    exp = (wr / 100.0 * aw) - ((100.0 - wr) / 100.0 * abs(al))
    return {
        'trades': tot, 'wr': wr, 'pf': pf, 'aw': aw, 'al': al,
        'payoff': abs(aw / al) if al != 0 else 0,
        'exp': exp, 'net_pnl': sum(trades)
    }

# ==============================================================================
# 1. GRID SEARCH: ASCENDING TRIANGLE (Length vs Slope)
# ==============================================================================
def grid_search_ascending_triangle(data):
    print("\n" + "=" * 95)
    print("  GRID SEARCH 1: ASCENDING TRIANGLE (Window Length vs Support ATR Slope)")
    print("=" * 95)
    results = []

    for win in [45, 55, 65, 75, 85]:
        for min_atr_slope in [0.04, 0.06, 0.07, 0.08, 0.10, 0.12]:
            trades = []
            for sym, d in data.items():
                dates, opens, highs, lows, closes, vols = d['dates'], d['opens'], d['highs'], d['lows'], d['closes'], d['vols']
                n = len(dates)
                ema20, ema50, ema200, vol_sma20, atr14 = d['ema20'], d['ema50'], d['ema200'], d['vol_sma20'], d['atr14']

                for i in range(win + 10, n - 26):
                    dt = dates[i]
                    if dt not in n_map or not n_map[dt]['bull']: continue
                    c_now = closes[i]
                    v_now = vols[i]
                    avg_v = vol_sma20[i - 1]
                    if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
                    if c_now < ema50[i] or ema20[i] < ema50[i]: continue

                    # RS filter
                    if i >= 60 and dt in n_map and dates[i-60] in n_map:
                        s_ret = (c_now - closes[i-60]) / closes[i-60]
                        n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                        if (s_ret - n_ret) * 100 < 3.0: continue
                    else: continue

                    # Prior advance >= 20%
                    if i >= 120:
                        prior_gain = (closes[i] - np.min(lows[i-120:i-30])) / np.min(lows[i-120:i-30])
                        if prior_gain < 0.20: continue
                    else: continue

                    w_h = highs[i - win : i]
                    w_l = lows[i - win : i]
                    ceil = np.max(w_h)

                    r_pts = []
                    l_pts = []
                    for p in range(2, win - 3):
                        abs_p = i - win + p
                        if highs[abs_p] >= ceil * 0.982 and highs[abs_p] >= highs[abs_p-1] and highs[abs_p] >= highs[abs_p-2] and highs[abs_p] >= highs[abs_p+1] and highs[abs_p] >= highs[abs_p+2]:
                            if len(r_pts) == 0 or (p - r_pts[-1]['idx'] >= 6):
                                r_pts.append({'idx': p, 'price': highs[abs_p]})
                        if lows[abs_p] <= lows[abs_p-1] and lows[abs_p] <= lows[abs_p-2] and lows[abs_p] <= lows[abs_p+1] and lows[abs_p] <= lows[abs_p+2]:
                            if len(l_pts) == 0 or (p - l_pts[-1]['idx'] >= 6):
                                l_pts.append({'idx': p, 'price': lows[abs_p]})

                    if len(r_pts) >= 3 and len(l_pts) >= 3 and (r_pts[-1]['idx'] - r_pts[0]['idx'] >= 18):
                        x_pts = [p['idx'] for p in l_pts]
                        y_pts = [p['price'] for p in l_pts]
                        raw_slope, _ = np.polyfit(x_pts, y_pts, 1)
                        atr_slope = raw_slope / max(1e-4, atr14[i])
                        ceil_var = (np.max([p['price'] for p in r_pts]) - np.min([p['price'] for p in r_pts])) / ceil

                        if ceil_var <= 0.020 and atr_slope >= min_atr_slope:
                            if l_pts[-3]['price'] < l_pts[-2]['price'] < l_pts[-1]['price']:
                                if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                    pnl = simulate_trade_v_c(d, i, ceil, l_pts[-1]['price'] * 0.995)
                                    if pnl is not None: trades.append(pnl)

            res = eval_trades(trades)
            if res:
                results.append({
                    'win': win, 'slope': min_atr_slope,
                    **res
                })

    results.sort(key=lambda x: x['pf'], reverse=True)
    print(f"{'Window':<8} | {'MinSlope':<10} | {'Trades':<8} | {'WinRate':<8} | {'PF':<6} | {'AvgWin':<8} | {'AvgLoss':<8} | {'Payoff':<7} | {'Expectancy':<10} | {'NetPnL':<8}")
    print("-" * 95)
    for r in results[:10]:
        print(f"{r['win']:<8d} | {r['slope']:<10.3f} | {r['trades']:<8d} | {r['wr']:<7.2f}% | {r['pf']:<6.2f} | {r['aw']:<7.2f}% | {r['al']:<7.2f}% | {r['payoff']:<6.2f}x | {r['exp']:<9.2f}% | {r['net_pnl']:<+7.1f}%")

    return results[0] if results else None

# ==============================================================================
# 2. GRID SEARCH: CUP AND HANDLE (Cup Len vs Handle Len vs Pullback)
# ==============================================================================
def grid_search_cup_and_handle(data):
    print("\n" + "=" * 95)
    print("  GRID SEARCH 2: CUP AND HANDLE (Cup Length vs Handle Length vs Pullback Depth)")
    print("=" * 95)
    results = []

    for clen in [45, 55, 65, 75]:
        for hlen in [8, 12, 15, 18]:
            for max_h_depth_ratio in [0.35, 0.40, 0.45]:
                trades = []
                for sym, d in data.items():
                    dates, opens, highs, lows, closes, vols = d['dates'], d['opens'], d['highs'], d['lows'], d['closes'], d['vols']
                    n = len(dates)
                    ema20, ema50, ema200, vol_sma20 = d['ema20'], d['ema50'], d['ema200'], d['vol_sma20']

                    tot = clen + hlen
                    for i in range(tot + 15, n - 26):
                        dt = dates[i]
                        if dt not in n_map or not n_map[dt]['bull']: continue
                        c_now = closes[i]
                        v_now = vols[i]
                        avg_v = vol_sma20[i - 1]
                        if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
                        if c_now < ema50[i] or ema20[i] < ema50[i]: continue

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

                        h_highs = highs[ce : i]
                        h_lows = lows[ce : i]
                        h_bot = np.min(h_lows)
                        if (rim - h_bot) / rim > depth * max_h_depth_ratio: continue

                        # VDU check
                        cup_vol = np.mean(vols[cs:ce])
                        h_vol = np.mean(vols[ce:i])
                        if h_vol > cup_vol * 1.0: continue

                        if c_now > rim and closes[i-1] <= rim * 1.008:
                            pnl = simulate_trade_v_c(d, i, rim, h_bot * 0.995)
                            if pnl is not None: trades.append(pnl)

                res = eval_trades(trades)
                if res:
                    results.append({
                        'clen': clen, 'hlen': hlen, 'h_ratio': max_h_depth_ratio,
                        **res
                    })

    results.sort(key=lambda x: x['pf'], reverse=True)
    print(f"{'CupLen':<8} | {'HndlLen':<8} | {'MaxHRatio':<10} | {'Trades':<8} | {'WinRate':<8} | {'PF':<6} | {'AvgWin':<8} | {'AvgLoss':<8} | {'Payoff':<7} | {'Expectancy':<10} | {'NetPnL':<8}")
    print("-" * 95)
    for r in results[:10]:
        print(f"{r['clen']:<8d} | {r['hlen']:<8d} | {r['h_ratio']:<10.2f} | {r['trades']:<8d} | {r['wr']:<7.2f}% | {r['pf']:<6.2f} | {r['aw']:<7.2f}% | {r['al']:<7.2f}% | {r['payoff']:<6.2f}x | {r['exp']:<9.2f}% | {r['net_pnl']:<+7.1f}%")

    return results[0] if results else None

# ==============================================================================
# 3. GRID SEARCH: MULTI-MONTH BASE (Base Length vs Handle Duration)
# ==============================================================================
def grid_search_multi_month_base(data):
    print("\n" + "=" * 95)
    print("  GRID SEARCH 3: MULTI-MONTH BASE (Base Length vs Touches Spacing)")
    print("=" * 95)
    results = []

    for blen in [45, 55, 75, 100]:
        for min_touches in [2, 3]:
            for touch_dist in [12, 16, 20]:
                trades = []
                for sym, d in data.items():
                    dates, opens, highs, lows, closes, vols = d['dates'], d['opens'], d['highs'], d['lows'], d['closes'], d['vols']
                    n = len(dates)
                    ema20, ema50, ema200, vol_sma20 = d['ema20'], d['ema50'], d['ema200'], d['vol_sma20']

                    for i in range(blen + 10, n - 26):
                        dt = dates[i]
                        if dt not in n_map or not n_map[dt]['bull']: continue
                        c_now = closes[i]
                        v_now = vols[i]
                        avg_v = vol_sma20[i - 1]
                        if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
                        if c_now < ema50[i] or ema20[i] < ema50[i]: continue

                        w_h = highs[i - blen : i]
                        w_l = lows[i - blen : i]
                        bh = np.max(w_h)
                        bl = np.min(w_l)
                        depth = (bh - bl) / bh
                        if depth < 0.08 or depth > 0.28: continue

                        touches = [p for p in range(len(w_h)) if w_h[p] >= bh * 0.982]
                        if len(touches) >= min_touches and (touches[-1] - touches[0] >= touch_dist):
                            if c_now > bh and closes[i-1] <= bh * 1.008:
                                pnl = simulate_trade_v_c(d, i, bh, np.min(lows[max(0, i - 18) : i]) * 0.995)
                                if pnl is not None: trades.append(pnl)

                res = eval_trades(trades)
                if res:
                    results.append({
                        'blen': blen, 'touches': min_touches, 'dist': touch_dist,
                        **res
                    })

    results.sort(key=lambda x: x['pf'], reverse=True)
    print(f"{'BaseLen':<8} | {'MinTouch':<9} | {'MinDist':<8} | {'Trades':<8} | {'WinRate':<8} | {'PF':<6} | {'AvgWin':<8} | {'AvgLoss':<8} | {'Payoff':<7} | {'Expectancy':<10} | {'NetPnL':<8}")
    print("-" * 95)
    for r in results[:10]:
        print(f"{r['blen']:<8d} | {r['touches']:<9d} | {r['dist']:<8d} | {r['trades']:<8d} | {r['wr']:<7.2f}% | {r['pf']:<6.2f} | {r['aw']:<7.2f}% | {r['al']:<7.2f}% | {r['payoff']:<6.2f}x | {r['exp']:<9.2f}% | {r['net_pnl']:<+7.1f}%")

    return results[0] if results else None

def main():
    print("Loading 997 NSE stock datasets...")
    t0 = time.time()
    data = load_data()
    print(f"Loaded {len(data)} stocks in {time.time()-t0:.2f}s")

    best_asc = grid_search_ascending_triangle(data)
    best_ch = grid_search_cup_and_handle(data)
    best_base = grid_search_multi_month_base(data)

    print("\n" + "=" * 95)
    print("  OPTIMAL PARAMETERS SUMMARY (BY INDIVIDUAL SHAPE)")
    print("=" * 95)
    if best_asc:
        print(f"1. ASCENDING TRIANGLE : Optimal Window = {best_asc['win']} bars | Support ATR Slope = >= {best_asc['slope']} | WR: {best_asc['wr']:.1f}% | PF: {best_asc['pf']:.2f} | Net: {best_asc['net_pnl']:+.1f}%")
    if best_ch:
        print(f"2. CUP AND HANDLE     : Optimal Cup = {best_ch['clen']} bars | Handle = {best_ch['hlen']} bars | Max Handle Ratio = {best_ch['h_ratio']} | WR: {best_ch['wr']:.1f}% | PF: {best_ch['pf']:.2f} | Net: {best_ch['net_pnl']:+.1f}%")
    if best_base:
        print(f"3. MULTI-MONTH BASE   : Optimal Base = {best_base['blen']} bars | Resistance Touches = {best_base['touches']} (Spacing >= {best_base['dist']}b) | WR: {best_base['wr']:.1f}% | PF: {best_base['pf']:.2f} | Net: {best_base['net_pnl']:+.1f}%")
    print("=" * 95)

if __name__ == '__main__':
    main()
