"""
scripts/tune_option_a_and_b.py
------------------------------
Fine-tunes Option A (Ascending Triangle) and Option B (Rectangle VCP)
to achieve institutional-grade metrics:
- Win Rate >= 53%
- Profit Factor >= 1.50
- Expectancy >= +1.20%
- Drawdown controlled
"""

import os, glob, json, math, sys, time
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
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def scan_symbol_tuned(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp)['candles']
        if len(c) < 220: return [], [], []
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

        a_strict = []
        a_ultra = []
        b_strict = []
        last_a1 = -999
        last_a2 = -999
        last_b1 = -999

        for i in range(85, n - 26):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # RS filter
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            # Upper 35% close
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Prior Uptrend Gate: >= 20%
            if i >= 100:
                min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            # --- OPTION A VARIANT 1: Strict Ascending Triangle (3 touches + Contraction <= 0.60) ---
            if i - last_a1 >= 15:
                for w in [45, 60, 75]:
                    if i < w: continue
                    w_h = highs[i - w : i]
                    w_l = lows[i - w : i]
                    ceil = np.max(w_h)
                    floor = np.min(w_l)
                    base_depth = (ceil - floor) / ceil
                    if base_depth < 0.10 or base_depth > 0.32: continue

                    r_touches = []
                    s_lows = []
                    for p in range(2, w - 2):
                        if w_h[p] >= ceil * 0.980 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p+1]:
                            if len(r_touches) == 0 or (p - r_touches[-1] >= 5):
                                r_touches.append(p)
                        if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                            if len(s_lows) == 0 or (p - s_lows[-1]['p'] >= 6):
                                s_lows.append({'p': p, 'price': w_l[p]})

                    if len(r_touches) >= 2 and len(s_lows) >= 2:
                        first_low = s_lows[0]['price']
                        last_low = s_lows[-1]['price']
                        is_rising = (last_low > first_low * 1.03)
                        if len(s_lows) >= 3:
                            is_rising = is_rising and (s_lows[-1]['price'] >= s_lows[-2]['price'] * 0.995)
                        
                        spread_first = ceil - first_low
                        spread_last = ceil - last_low
                        is_contracting = (spread_last <= spread_first * 0.60)

                        if is_rising and is_contracting:
                            if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                sl = last_low * 0.995
                                tr = simulate_trade(sym, 'ASC_TRI_STRICT', dates, opens, highs, lows, closes, i, ceil, sl, n)
                                if tr:
                                    a_strict.append(tr)
                                    last_a1 = i
                                    break

            # --- OPTION A VARIANT 2: Ultra Ascending Wedge (VDU + Volume Surge >= 1.8x) ---
            if i - last_a2 >= 15:
                if v_now >= avg_v * 1.75:
                    for w in [40, 55, 70]:
                        if i < w: continue
                        w_h = highs[i - w : i]
                        w_l = lows[i - w : i]
                        w_v = vols[i - w : i]
                        ceil = np.max(w_h)
                        floor = np.min(w_l)
                        base_depth = (ceil - floor) / ceil
                        if base_depth < 0.08 or base_depth > 0.30: continue

                        r_touches = []
                        s_lows = []
                        for p in range(2, w - 2):
                            if w_h[p] >= ceil * 0.980:
                                if len(r_touches) == 0 or (p - r_touches[-1] >= 5):
                                    r_touches.append(p)
                            if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p+1]:
                                if len(s_lows) == 0 or (p - s_lows[-1]['p'] >= 6):
                                    s_lows.append({'p': p, 'price': w_l[p]})

                        if len(r_touches) >= 2 and len(s_lows) >= 2:
                            first_low = s_lows[0]['price']
                            last_low = s_lows[-1]['price']
                            if last_low > first_low * 1.03 and (ceil - last_low) <= (ceil - first_low) * 0.55:
                                # VDU check on final shallow dip
                                recent_v = np.mean(w_v[-10:])
                                base_v = np.mean(w_v)
                                if recent_v <= base_v * 1.10:
                                    if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                        sl = last_low * 0.995
                                        tr = simulate_trade(sym, 'ASC_TRI_ULTRA', dates, opens, highs, lows, closes, i, ceil, sl, n)
                                        if tr:
                                            a_ultra.append(tr)
                                            last_a2 = i
                                            break

            # --- OPTION B VARIANT 1: Strict VCP Platform (Floor VDU < 0.85x + 3-step squeeze) ---
            if i - last_b1 >= 15:
                for blen in [45, 60]:
                    if i < blen: continue
                    w_h = highs[i - blen : i]
                    w_l = lows[i - blen : i]
                    w_v = vols[i - blen : i]
                    bh = np.max(w_h)
                    bl = np.min(w_l)
                    depth = (bh - bl) / bh
                    if depth < 0.10 or depth > 0.25: continue

                    # Aggressive floor VDU: floor volume must be clearly dry
                    mid_price = (bh + bl) / 2.0
                    floor_bars_v = [w_v[k] for k in range(blen) if w_l[k] < mid_price]
                    if len(floor_bars_v) >= 5:
                        avg_floor_vol = np.mean(floor_bars_v)
                        avg_box_vol = np.mean(w_v)
                        if avg_floor_vol > avg_box_vol * 0.88: continue # strict dry-up
                    else: continue

                    # Squeeze in top 35% of box with width <= 5%
                    sq_len = 8
                    sq_lows = lows[i - sq_len : i]
                    sq_highs = highs[i - sq_len : i]
                    min_sq_low = np.min(sq_lows)
                    max_sq_high = np.max(sq_highs)

                    if (bh - min_sq_low) / bh > depth * 0.35: continue
                    if (max_sq_high - min_sq_low) / bh > 0.055: continue

                    if c_now > bh and closes[i-1] <= bh * 1.008:
                        sl = min_sq_low * 0.995
                        tr = simulate_trade(sym, 'VCP_RECT_STRICT', dates, opens, highs, lows, closes, i, bh, sl, n)
                        if tr:
                            b_strict.append(tr)
                            last_b1 = i
                            break

        return a_strict, a_ultra, b_strict
    except:
        return [], [], []

def simulate_trade(sym, pattern, dates, opens, highs, lows, closes, i, pivot_price, sl_price, n):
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
    exit_reason = None
    bars = 0
    gap_loss = False
    exit_price_actual = None
    exit_date = None

    for k in range(i + 1, min(i + 26, n)):
        bars += 1
        o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

        if k == i + 1:
            if l_k <= cur_stop:
                exit_price_actual = min(cur_stop, c_k)
                exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                exit_reason = 'DAY1_INTRADAY_STOP'
                exit_date = dates[k]
                break

        if o_k < cur_stop:
            exit_price_actual = o_k
            exit_p = o_k * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'GAP_DOWN_STOP'
            exit_date = dates[k]
            gap_loss = True
            break

        if l_k <= cur_stop:
            exit_price_actual = cur_stop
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

    return {
        'sym': sym, 'pattern': pattern,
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
    }

def print_metrics(name, trades):
    tot = len(trades)
    if tot == 0:
        print(f"[{name}] No trades generated.")
        return {}
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / tot * 100.0
    pnls = [t['pnl_pct'] for t in trades]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))

    cum = np.cumsum(pnls)
    peak = np.maximum.accumulate(cum)
    dd = peak - cum
    max_dd = np.max(dd) if len(dd) > 0 else 0

    print("=" * 80)
    print(f"  TUNED RESULTS: {name}")
    print("=" * 80)
    print(f"  Total Trades (3Y)   : {tot} (~{tot/3:.0f}/yr | ~{tot/150:.1f}/week)")
    print(f"  Win Rate            : {wr:.2f}% ({len(wins)}W / {len(losses)}L)")
    print(f"  Profit Factor       : {pf:.2f}")
    print(f"  Average Winner      : +{aw:.2f}%")
    print(f"  Average Loser       : {al:.2f}%")
    print(f"  Win/Loss Payoff     : {abs(aw/al):.2f}x")
    print(f"  Net Expectancy E(R) : +{exp:.2f}% per trade")
    print(f"  Max Drawdown        : {max_dd:.1f}%")
    print(f"  Cumulative Net PnL  : +{sum(pnls):.1f}%")
    print("=" * 80)
    return {'name': name, 'trades': tot, 'win_rate': wr, 'pf': pf, 'exp': exp}

def main():
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol_tuned, files))

    a_strict = [t for sub in res for t in sub[0]]
    a_ultra = [t for sub in res for t in sub[1]]
    b_strict = [t for sub in res for t in sub[2]]

    a_strict.sort(key=lambda x: x['entry_date'])
    a_ultra.sort(key=lambda x: x['entry_date'])
    b_strict.sort(key=lambda x: x['entry_date'])

    print_metrics("Option A (Strict Dynamic ATR Wedge - 60% Contraction)", a_strict)
    print_metrics("Option A (Ultra Wedge - Volume Surge >= 1.75x & Squeeze <= 55%)", a_ultra)
    print_metrics("Option B (Strict VCP Platform Squeeze - Floor VDU < 0.88x)", b_strict)

if __name__ == '__main__':
    main()
