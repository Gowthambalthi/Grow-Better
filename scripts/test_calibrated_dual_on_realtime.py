"""
scripts/test_calibrated_dual_on_realtime.py
-------------------------------------------
Tests the Calibrated Dual Breakout Engine (Cup & Handle + Ascending Triangle)
on the Out-of-Sample Forward Tape (Sep 16 - Oct 30, 2026 War Shock).
"""

import os, json, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock
from scripts.test_pure_breakout_ch_engine import FRICTION

_G_NMAP = None

def init_worker(n_map):
    global _G_NMAP
    _G_NMAP = n_map

def scan_symbol_oos(sym):
    try:
        candles = build_extended_stock(sym)
        if len(candles) < 220: return []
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

        signals = []
        last_idx = -999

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
            if i >= 60 and dt in _G_NMAP and dates[i-60] in _G_NMAP:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (_G_NMAP[dt]['close'] - _G_NMAP[dates[i-60]]['close']) / _G_NMAP[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            if i >= 100:
                min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            detected = None
            pivot_price = None
            sl_price = None

            # 1. Cup & Handle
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

                    h_highs = highs[ce : i]
                    h_lows = lows[ce : i]
                    h_bot = np.min(h_lows)
                    if (rim - h_bot) / rim > depth * 0.45: continue

                    cup_vol = np.mean(vols[cs:ce])
                    h_vol = np.mean(vols[ce:i])
                    if h_vol > cup_vol * 1.05: continue

                    if c_now > rim and closes[i-1] <= rim * 1.008:
                        detected = 'CUP_AND_HANDLE'
                        pivot_price = rim
                        sl_price = h_bot * 0.995
                        break
                if detected: break

            # 2. Ascending Triangle (Selective)
            if not detected and prior_gain >= 0.25 and v_now >= avg_v * 1.75:
                for w in [45, 60, 75]:
                    if i < w: continue
                    w_h = highs[i - w : i]
                    w_l = lows[i - w : i]
                    ceil = np.max(w_h)
                    floor = np.min(w_l)
                    base_depth = (ceil - floor) / ceil
                    if base_depth < 0.10 or base_depth > 0.28: continue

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
                                detected = 'ASCENDING_TRIANGLE'
                                pivot_price = ceil
                                sl_price = last_low * 0.995
                                break

            if not detected: continue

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

            signals.append({
                'sym': sym, 'pattern': detected,
                'entry_date': dates[i+1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_date': exit_date,
                'exit_price': round(float(exit_price_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'exit_reason': exit_reason
            })
            last_idx = i

        return signals
    except:
        return []

def main():
    n_candles = build_extended_stock('NIFTYBEES')
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    print("Executing Calibrated Dual Breakout Engine on Forward Tape (Sep 16 - Oct 30, 2026)...")
    with ProcessPoolExecutor(max_workers=12, initializer=init_worker, initargs=(n_map,)) as ex:
        res = list(ex.map(scan_symbol_oos, symbols))

    trades = [t for sub in res for t in sub]
    trades.sort(key=lambda x: x['entry_date'])

    tot = len(trades)
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / tot * 100.0 if tot else 0.0
    pnl = sum(t['pnl_pct'] for t in trades)

    print("=" * 85)
    print("  CALIBRATED DUAL BREAKOUT ENGINE: OUT-OF-SAMPLE WAR SHOCK TAPE")
    print("=" * 85)
    print(f"  Total Trades: {tot} | Win Rate: {wr:.1f}% ({len(wins)}W / {len(losses)}L) | Net PnL: {pnl:+.2f}%")
    print("-" * 85)
    for t in trades:
        print(f"  {t['sym']:<12} | {t['pattern']:<18} | Entry: {t['entry_date']} @ {t['entry_price']} | Exit: {t['exit_date']} @ {t['exit_price']} | PnL: {t['pnl_pct']:+6.2f}% ({t['exit_reason']})")
    print("=" * 85)

if __name__ == '__main__':
    main()
