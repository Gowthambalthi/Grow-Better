"""
scripts/test_upgraded_engine_prototype.py
-----------------------------------------
Prototypes the 5-Pattern Upgraded Institutional Engine:
1. ASCENDING_TRIANGLE
2. CUP_AND_HANDLE
3. LONG_TERM_BASE (90-180d, >= 3 res pivots, >= 2 sup pivots)
4. RECTANGLE (60-120d, >= 3 res pivots, >= 3 sup pivots)
5. BULLISH_CONTINUATION (35-65d, prior advance >= 35%, tight depth)
"""

import os, glob, json, math, sys
sys.path.append(os.getcwd())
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

def find_distinct_pivots(highs, lows, ceil, floor):
    r_pts = []
    s_pts = []
    n = len(highs)
    for p in range(2, n - 2):
        # Swing High
        if highs[p] >= highs[p-1] and highs[p] >= highs[p-2] and highs[p] >= highs[p+1] and highs[p] >= highs[p+2]:
            if highs[p] >= ceil * 0.975: # within 2.5% of ceil
                if len(r_pts) == 0 or (p - r_pts[-1] >= 6):
                    r_pts.append(p)
        # Swing Low
        if lows[p] <= lows[p-1] and lows[p] <= lows[p-2] and lows[p] <= lows[p+1] and lows[p] <= lows[p+2]:
            if lows[p] <= floor * 1.030: # within 3.0% of floor
                if len(s_pts) == 0 or (p - s_pts[-1] >= 6):
                    s_pts.append(p)
    return r_pts, s_pts

def scan_symbol(f_path):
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
        atr14 = calculate_atr(highs, lows, closes, 14)

        signals = []
        last_trade_idx = -999

        for i in range(85, n - 26):
            if i - last_trade_idx < 18: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue

            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # RS filter (>= +3.0% vs NIFTY)
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            # Upper 35% close
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Prior Uptrend Gate: >= 20% prior advance
            if i >= 120:
                min_prior = np.min(lows[i-120:i-30])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            detected = None
            pivot_price = None
            sl_price = None

            # Pattern 1: ASCENDING TRIANGLE
            win = 65
            if i >= win:
                w_h = highs[i - win : i]
                w_l = lows[i - win : i]
                ceil = np.max(w_h)

                r_pts = []
                l_pts = []
                for p in range(2, win - 3):
                    if w_h[p] >= ceil * 0.982 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p-2] and w_h[p] >= w_h[p+1] and w_h[p] >= w_h[p+2]:
                        if len(r_pts) == 0 or (p - r_pts[-1]['idx'] >= 6):
                            r_pts.append({'idx': p, 'price': w_h[p]})
                    if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                        if len(l_pts) == 0 or (p - l_pts[-1]['idx'] >= 6):
                            l_pts.append({'idx': p, 'price': w_l[p]})

                if len(r_pts) >= 3 and len(l_pts) >= 3 and (r_pts[-1]['idx'] - r_pts[0]['idx'] >= 20):
                    x_pts = [p['idx'] for p in l_pts]
                    y_pts = [p['price'] for p in l_pts]
                    raw_slope, _ = np.polyfit(x_pts, y_pts, 1)
                    atr_slope = raw_slope / max(1e-4, atr14[i])
                    ceil_var = (np.max([p['price'] for p in r_pts]) - np.min([p['price'] for p in r_pts])) / ceil
                    if ceil_var <= 0.018 and atr_slope >= 0.07:
                        if l_pts[-3]['price'] < l_pts[-2]['price'] < l_pts[-1]['price']:
                            if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                detected = 'ASCENDING_TRIANGLE'
                                pivot_price = ceil
                                sl_price = l_pts[-1]['price'] * 0.995

            # Pattern 2: CUP AND HANDLE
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
                    if r_idx - l_idx < 22 or abs(rr - lr) / lr > 0.035: continue
                    rim = max(lr, rr)
                    cup_bot = np.min(lows[l_idx : r_idx + 1])
                    depth = (rim - cup_bot) / rim
                    if depth < 0.10 or depth > 0.35: continue

                    h_highs = highs[ce : i]
                    h_lows = lows[ce : i]
                    h_bot = np.min(h_lows)
                    if (rim - h_bot) / rim > depth * 0.45: continue

                    # Volume Dry-Up (VDU)
                    cup_vol = np.mean(vols[cs:ce])
                    h_vol = np.mean(vols[ce:i])
                    if h_vol > cup_vol * 1.0: continue

                    if c_now > rim and closes[i-1] <= rim * 1.008:
                        detected = 'CUP_AND_HANDLE'
                        pivot_price = rim
                        sl_price = h_bot * 0.995
                        break

            # Pattern 3, 4, 5: UPGRADED DISTINCT-PIVOT BASE CLASSIFICATION
            if not detected and i >= 60:
                # 3A. LONG_TERM_BASE (90 to 180 bars)
                for blen in [150, 120, 90]:
                    if i < blen: continue
                    w_h = highs[i - blen : i]
                    w_l = lows[i - blen : i]
                    bh = np.max(w_h)
                    bl = np.min(w_l)
                    depth = (bh - bl) / bh
                    if depth < 0.10 or depth > 0.30: continue
                    r_pivs, s_pivs = find_distinct_pivots(w_h, w_l, bh, bl)
                    if len(r_pivs) >= 3 and len(s_pivs) >= 2 and (r_pivs[-1] - r_pivs[0] >= 25):
                        if c_now > bh and closes[i-1] <= bh * 1.008:
                            detected = 'LONG_TERM_BASE'
                            pivot_price = bh
                            sl_price = np.min(lows[max(0, i - 18) : i]) * 0.995
                            break
                
                # 3B. RECTANGLE (60 to 100 bars, bounded floor & ceiling)
                if not detected:
                    for blen in [90, 75, 60]:
                        if i < blen: continue
                        w_h = highs[i - blen : i]
                        w_l = lows[i - blen : i]
                        bh = np.max(w_h)
                        bl = np.min(w_l)
                        depth = (bh - bl) / bh
                        if depth < 0.08 or depth > 0.25: continue
                        r_pivs, s_pivs = find_distinct_pivots(w_h, w_l, bh, bl)
                        if len(r_pivs) >= 3 and len(s_pivs) >= 3 and (r_pivs[-1] - r_pivs[0] >= 18):
                            if c_now > bh and closes[i-1] <= bh * 1.008:
                                detected = 'RECTANGLE'
                                pivot_price = bh
                                sl_price = np.min(lows[max(0, i - 18) : i]) * 0.995
                                break

                # 3C. BULLISH_CONTINUATION (40 to 65 bars, prior gain >= 35%)
                if not detected and prior_gain >= 0.35:
                    for blen in [65, 50, 40]:
                        if i < blen: continue
                        w_h = highs[i - blen : i]
                        w_l = lows[i - blen : i]
                        bh = np.max(w_h)
                        bl = np.min(w_l)
                        depth = (bh - bl) / bh
                        if depth < 0.08 or depth > 0.22: continue
                        r_pivs, s_pivs = find_distinct_pivots(w_h, w_l, bh, bl)
                        if len(r_pivs) >= 2 and (r_pivs[-1] - r_pivs[0] >= 12):
                            if c_now > bh and closes[i-1] <= bh * 1.008:
                                detected = 'BULLISH_CONTINUATION'
                                pivot_price = bh
                                sl_price = np.min(lows[max(0, i - 18) : i]) * 0.995
                                break

            if not detected or pivot_price is None or sl_price is None:
                continue

            # VERSION C REALISTIC EXECUTION ENGINE
            next_o = opens[i+1]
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
            exit_reason = None
            bars = 0
            gap_loss = False
            exit_price_actual = None
            exit_date = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                # Day 1 Conservative Intraday Stop
                if k == i + 1:
                    if l_k <= cur_stop:
                        exit_price_actual = min(cur_stop, c_k)
                        exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                        exit_reason = 'DAY1_INTRADAY_STOP'
                        exit_date = dates[k]
                        break
                    continue

                # Gap-down stop fill at Open
                if o_k < cur_stop:
                    gap_loss = True
                    exit_price_actual = o_k
                    exit_p = o_k * (1.0 - FRICTION / 2.0)
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'GAP_DOWN_STOP'
                    exit_date = dates[k]
                    break

                # Target 1
                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.0028)

                # Normal intraday stop
                if l_k <= cur_stop:
                    exit_price_actual = cur_stop
                    exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'NORMAL_STOP'
                    exit_date = dates[k]
                    break

                # Trailing runner
                if t1_hit:
                    trail_low = np.min(lows[max(0, k-3):k])
                    if trail_low > cur_stop: cur_stop = trail_low

                if h_k >= t2:
                    exit_price_actual = t2
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                    exit_reason = 'TARGET_2'
                    exit_date = dates[k]
                    break

            if trade_pnl is None:
                exit_date = dates[min(i + 25, n - 1)]
                exit_price_actual = closes[min(i + 25, n - 1)]
                exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                exit_reason = 'TIME_EXIT'

            signals.append({
                'sym': sym, 'pattern': detected,
                'entry_date': dates[i+1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_date': exit_date,
                'exit_price': round(float(exit_price_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'was_gap_loss': gap_loss,
                'bars_held': bars,
                'exit_reason': exit_reason
            })
            last_trade_idx = i

        return signals
    except: return []

def main():
    files = glob.glob(f"{OHLCV_DIR}/*.json")
    print(f"Scanning {len(files)} stocks with Upgraded Classification Engine...")
    t0 = time.time()
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(scan_symbol, files))
    t1 = time.time()
    
    trades = [t for sub in results for t in sub]
    print(f"Done in {t1 - t0:.2f}s! Total Trades: {len(trades)}")

    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / len(trades) * 100
    gw = sum(t['pnl_pct'] for t in wins)
    gl = abs(sum(t['pnl_pct'] for t in losses))
    pf = gw / gl if gl > 0 else 0
    exp = np.mean([t['pnl_pct'] for t in trades])
    tot = sum(t['pnl_pct'] for t in trades)

    print("\n--- UPGRADED CLASSIFICATION 3Y IN-SAMPLE PERFORMANCE ---")
    print(f"Total Trades: {len(trades)} (Weekly Pace: {len(trades)/150:.1f} calls/wk)")
    print(f"Win Rate: {wr:.2f}% ({len(wins)}W / {len(losses)}L)")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Net Expectancy E(R): {exp:+.2f}% / trade")
    print(f"Cumulative PnL: {tot:+.2f}%")

    # Breakdown by pattern
    print("\nBreakdown by Pattern:")
    patterns = set(t['pattern'] for t in trades)
    for pat in sorted(patterns):
        p_trades = [t for t in trades if t['pattern'] == pat]
        p_wins = [t for t in p_trades if t['win']]
        p_wr = len(p_wins) / len(p_trades) * 100
        p_gw = sum(t['pnl_pct'] for t in p_wins)
        p_gl = abs(sum(t['pnl_pct'] for t in p_trades if not t['win']))
        p_pf = p_gw / p_gl if p_gl > 0 else 0
        p_exp = np.mean([t['pnl_pct'] for t in p_trades])
        print(f"  {pat:<22}: {len(p_trades):>4} trades | Win Rate: {p_wr:5.1f}% | PF: {p_pf:.2f} | Exp: {p_exp:+.2f}%")

if __name__ == '__main__':
    import time
    main()
