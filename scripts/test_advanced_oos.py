"""
scripts/test_advanced_oos.py
----------------------------
Tests the newly engineered Option A and Option B 2.0 on the out-of-sample forward tape (Sep 16 - Oct 30, 2026).
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock
from scripts.test_pure_breakout_ch_engine import FRICTION

n_candles = build_extended_stock('NIFTYBEES')
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def scan_symbol_oos(sym):
    try:
        candles = build_extended_stock(sym)
        if len(candles) < 220: return [], []
        dates = [x[0][:10] for x in candles]
        opens = np.array([float(x[1]) for x in candles])
        highs = np.array([float(x[2]) for x in candles])
        lows = np.array([float(x[3]) for x in candles])
        closes = np.array([float(x[4]) for x in candles])
        vols = np.array([float(x[5]) for x in candles])
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        sigs_a = []
        sigs_b = []
        last_a = -999
        last_b = -999

        for i in range(75, n - 1):
            dt = dates[i]
            if dt < '2026-09-16': continue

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

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            if i >= 100:
                min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            # Option A (Dynamic Wedge)
            if i - last_a >= 15:
                for w in [40, 55, 70]:
                    if i < w: continue
                    w_h = highs[i - w : i]
                    w_l = lows[i - w : i]
                    ceil = np.max(w_h)
                    floor = np.min(w_l)
                    base_depth = (ceil - floor) / ceil
                    if base_depth < 0.08 or base_depth > 0.32: continue

                    r_touches = []
                    s_lows = []
                    for p in range(2, w - 2):
                        if w_h[p] >= ceil * 0.975 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p+1]:
                            if len(r_touches) == 0 or (p - r_touches[-1] >= 5):
                                r_touches.append(p)
                        if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                            if len(s_lows) == 0 or (p - s_lows[-1]['p'] >= 6):
                                s_lows.append({'p': p, 'price': w_l[p]})

                    if len(r_touches) >= 2 and len(s_lows) >= 2:
                        first_low = s_lows[0]['price']
                        last_low = s_lows[-1]['price']
                        if last_low > first_low * 1.02 and (ceil - last_low) <= (ceil - first_low) * 0.75:
                            if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                sl = last_low * 0.995
                                tr = sim_trade(sym, 'OPTION_A', dates, opens, highs, lows, closes, i, ceil, sl, n)
                                if tr:
                                    sigs_a.append(tr)
                                    last_a = i
                                    break

            # Option B 2.0 (VCP Platform Squeeze with Left-to-Right Vol Fade)
            if i - last_b >= 15 and prior_gain >= 0.25:
                for blen in [35, 50, 65]:
                    if i < blen: continue
                    w_h = highs[i - blen : i]
                    w_l = lows[i - blen : i]
                    w_v = vols[i - blen : i]
                    bh = np.max(w_h)
                    bl = np.min(w_l)
                    depth = (bh - bl) / bh
                    if depth < 0.08 or depth > 0.24: continue

                    half = blen // 2
                    v_left = np.mean(w_v[:half])
                    v_right = np.mean(w_v[half:])
                    if v_right > v_left * 0.95: continue

                    sq_len = min(8, blen // 4)
                    sq_lows = lows[i - sq_len : i]
                    sq_highs = highs[i - sq_len : i]
                    sq_vols = vols[i - sq_len : i]
                    min_sq_low = np.min(sq_lows)
                    max_sq_high = np.max(sq_highs)

                    if (bh - min_sq_low) / bh > depth * 0.38: continue
                    if (max_sq_high - min_sq_low) / bh > 0.055: continue
                    if np.mean(sq_vols) > vol_sma20[i-1] * 0.95: continue

                    if c_now > bh and closes[i-1] <= bh * 1.008:
                        sl = min_sq_low * 0.995
                        tr = sim_trade(sym, 'OPTION_B_2.0', dates, opens, highs, lows, closes, i, bh, sl, n)
                        if tr:
                            sigs_b.append(tr)
                            last_b = i
                            break

        return sigs_a, sigs_b
    except:
        return [], []

def sim_trade(sym, pattern, dates, opens, highs, lows, closes, i, pivot_price, sl_price, n):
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
    exit_price_actual = None
    exit_date = None

    for k in range(i + 1, min(i + 26, n)):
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
        last_k = min(i + 25, n - 1)
        exit_date = dates[last_k]
        exit_price_actual = closes[last_k]
        exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
        exit_reason = 'TIME_EXIT' if (last_k == i + 25) else 'OPEN_TRADE'

    return {
        'sym': sym, 'pattern': pattern,
        'entry_date': dates[i+1],
        'entry_price': round(float(entry_p), 2),
        'stop_price': round(float(cur_stop), 2),
        'exit_date': exit_date,
        'exit_price': round(float(exit_price_actual), 2),
        'pnl_pct': round(float(trade_pnl * 100), 2),
        'win': bool(trade_pnl > 0),
        'exit_reason': exit_reason
    }

def main():
    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol_oos, symbols))

    trades_a = [t for sub in res for t in sub[0]]
    trades_b = [t for sub in res for t in sub[1]]

    print("=" * 80)
    print("  OUT-OF-SAMPLE REAL-TIME TAPE RESULTS (Sep 16 - Oct 30, 2026 War Shock)")
    print("=" * 80)
    print(f"\nOption A (Ascending Wedge): {len(trades_a)} trades")
    wins_a = [t for t in trades_a if t['win']]
    pnl_a = sum(t['pnl_pct'] for t in trades_a)
    wr_a = len(wins_a)/len(trades_a)*100 if trades_a else 0
    print(f"Win Rate: {wr_a:.1f}% ({len(wins_a)}W / {len(trades_a)-len(wins_a)}L) | Net PnL: {pnl_a:+.2f}%")

    print(f"\nOption B 2.0 (VCP Platform): {len(trades_b)} trades")
    wins_b = [t for t in trades_b if t['win']]
    pnl_b = sum(t['pnl_pct'] for t in trades_b)
    wr_b = len(wins_b)/len(trades_b)*100 if trades_b else 0
    print(f"Win Rate: {wr_b:.1f}% ({len(wins_b)}W / {len(trades_b)-len(wins_b)}L) | Net PnL: {pnl_b:+.2f}%")
    for t in trades_b:
        print(f"  {t['sym']:<10} | Entry: {t['entry_date']} @ {t['entry_price']} | Exit: {t['exit_date']} @ {t['exit_price']} | PnL: {t['pnl_pct']:+6.2f}% ({t['exit_reason']})")

if __name__ == '__main__':
    main()
