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

def simulate_v_c(opens, highs, lows, closes, i, pivot_price, sl_price):
    n = len(closes)
    if i + 1 >= n: return None

    next_o = opens[i + 1]
    if next_o > pivot_price * 1.030:
        entry_p = pivot_price * 1.018
    else:
        entry_p = next_o

    entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
    cur_stop = max(sl_price, entry_p_fric * 0.955)

    t1 = entry_p_fric * 1.065
    t2 = entry_p_fric * 1.160
    t1_hit = False

    for k in range(i + 1, min(i + 26, n)):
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

def process_file_all_grids(f_path):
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
        atr14 = calculate_atr(highs, lows, closes, 14)

        results = []

        for i in range(120, n - 26):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue
            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue

            # RS
            if dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            # Prior advance >= 20%
            prior_gain = (closes[i] - np.min(lows[i-120:i-30])) / np.min(lows[i-120:i-30])
            if prior_gain < 0.20: continue

            # ---------------------------------------------------------
            # 1. ASCENDING TRIANGLE GRID
            # ---------------------------------------------------------
            for win in [45, 55, 65, 75, 85]:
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
                    ceil_var = (np.max([p['price'] for p in r_pts]) - np.min([p['price'] for p in r_pts])) / ceil
                    if ceil_var <= 0.018 and (l_pts[-3]['price'] < l_pts[-2]['price'] < l_pts[-1]['price']):
                        if c_now > ceil and closes[i-1] <= ceil * 1.008:
                            raw_slope, _ = np.polyfit([p['idx'] for p in l_pts], [p['price'] for p in l_pts], 1)
                            atr_slope = raw_slope / max(1e-4, atr14[i])
                            for min_slope in [0.05, 0.07, 0.09, 0.11]:
                                if atr_slope >= min_slope:
                                    pnl = simulate_v_c(opens, highs, lows, closes, i, ceil, l_pts[-1]['price'] * 0.995)
                                    if pnl is not None:
                                        results.append(('ASC', f'Win_{win}_Slope_{min_slope}', pnl))

            # ---------------------------------------------------------
            # 2. CUP AND HANDLE GRID
            # ---------------------------------------------------------
            for clen in [45, 55, 65, 75]:
                for hlen in [10, 15, 20]:
                    tot = clen + hlen
                    if i < tot: continue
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

                    h_bot = np.min(lows[ce : i])
                    cup_vol = np.mean(vols[cs:ce])
                    h_vol = np.mean(vols[ce:i])
                    if h_vol > cup_vol * 1.0: continue

                    if c_now > rim and closes[i-1] <= rim * 1.008:
                        h_pullback_ratio = (rim - h_bot) / rim / depth
                        for max_ratio in [0.35, 0.45]:
                            if h_pullback_ratio <= max_ratio:
                                pnl = simulate_v_c(opens, highs, lows, closes, i, rim, h_bot * 0.995)
                                if pnl is not None:
                                    results.append(('CH', f'Cup_{clen}_Hndl_{hlen}_Ratio_{max_ratio}', pnl))

            # ---------------------------------------------------------
            # 3. MULTI-MONTH BASE GRID
            # ---------------------------------------------------------
            for blen in [45, 55, 75, 100]:
                w_h = highs[i - blen : i]
                w_l = lows[i - blen : i]
                bh = np.max(w_h)
                bl = np.min(w_l)
                depth = (bh - bl) / bh
                if depth < 0.08 or depth > 0.28: continue
                touches = [p for p in range(len(w_h)) if w_h[p] >= bh * 0.982]
                if len(touches) >= 3 and (touches[-1] - touches[0] >= 18):
                    if c_now > bh and closes[i-1] <= bh * 1.008:
                        pnl = simulate_v_c(opens, highs, lows, closes, i, bh, np.min(lows[max(0, i - 18) : i]) * 0.995)
                        if pnl is not None:
                            results.append(('BASE', f'BaseLen_{blen}', pnl))

        return results
    except:
        return []

def main():
    print("=" * 95)
    print("  EXHAUSTIVE HIGH-PERFORMANCE GRID SEARCH FOR LENGTHS & ANGLES (ALL SHAPES)")
    print("  997 NSE STOCKS | 3 FULL YEARS | REALISTIC VERSION C EXECUTION")
    print("=" * 95)
    t0 = time.time()
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]

    with ProcessPoolExecutor(max_workers=12) as ex:
        all_results = list(ex.map(process_file_all_grids, files))

    flat = [item for sub in all_results for item in sub]
    print(f"Executed across {len(files)} stocks in {time.time()-t0:.2f}s | Processed {len(flat)} signal points.")

    for shape, title in [('ASC', 'ASCENDING TRIANGLES (Window Length vs ATR Slope Angle)'),
                         ('CH', 'CUP & HANDLE (Cup Length vs Handle Length vs Pullback Ratio)'),
                         ('BASE', 'MULTI-MONTH BASE (Consolidation Length)')]:
        sub = [item for item in flat if item[0] == shape]
        params = sorted(list(set(item[1] for item in sub)))
        
        table = []
        for p in params:
            pnls = [item[2] for item in sub if item[1] == p]
            tot = len(pnls)
            if tot < 20: continue
            wins = [x for x in pnls if x > 0]
            losses = [x for x in pnls if x <= 0]
            wr = len(wins) / tot * 100.0
            gg = sum(wins)
            gl = abs(sum(losses))
            pf = gg / gl if gl > 0 else 999.0
            aw = np.mean(wins) if wins else 0
            al = np.mean(losses) if losses else 0
            payoff = abs(aw / al) if al != 0 else 0
            exp = (wr / 100.0 * aw) - ((100.0 - wr) / 100.0 * abs(al))
            table.append({
                'param': p, 'trades': tot, 'wr': wr, 'pf': pf,
                'aw': aw, 'al': al, 'payoff': payoff, 'exp': exp,
                'net_pnl': sum(pnls)
            })

        table.sort(key=lambda x: x['pf'], reverse=True)

        print("\n" + "=" * 95)
        print(f"  OPTIMAL GRID RESULTS FOR: {title}")
        print("=" * 95)
        print(f"{'Configuration':<30} | {'Trades':<8} | {'WinRate':<8} | {'PF':<6} | {'AvgWin':<8} | {'AvgLoss':<8} | {'Payoff':<7} | {'Expectancy':<10} | {'NetPnL':<8}")
        print("-" * 95)
        for r in table[:8]:
            print(f"{r['param']:<30} | {r['trades']:<8d} | {r['wr']:<7.2f}% | {r['pf']:<6.2f} | {r['aw']:<7.2f}% | {r['al']:<7.2f}% | {r['payoff']:<6.2f}x | {r['exp']:<9.2f}% | {r['net_pnl']:<+7.1f}%")

if __name__ == '__main__':
    main()
