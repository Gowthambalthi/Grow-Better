"""
scripts/test_oos_realtime_version_c.py
--------------------------------------
Evaluates the Authoritative Version C Engine on completely untested,
out-of-sample forward real-time data: September 16, 2026 to October 30, 2026.

Compares:
Mode 1: Strict Version C (with NIFTY Market Regime Filter)
Mode 2: Standalone Pattern Execution (without NIFTY Market Regime Gate)
to measure pure real-time edge, win rate, and losing trade anatomy.
"""

import os, glob, json, math, time, sys
import numpy as np
import pandas as pd
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

FRICTION = 0.0028 # 0.28% Zerodha delivery friction round-trip

def build_extended_stock(sym):
    candles = []
    p_3y = f'data/ohlcv_3y/{sym}.json'
    if os.path.exists(p_3y):
        try:
            with open(p_3y) as fp: candles.extend(json.load(fp).get('candles', []))
        except: pass
    seen = set([c[0][:10] for c in candles])
    
    p_1m = f'data/ohlcv_1m_full/{sym}.json'
    if os.path.exists(p_1m):
        try:
            with open(p_1m) as fp:
                d = json.load(fp)
                daily = defaultdict(lambda: {'o': None, 'h': -float('inf'), 'l': float('inf'), 'c': None, 'v': 0})
                for c in d.get('candles', []):
                    day = c[0][:10]
                    if day not in seen:
                        o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
                        r = daily[day]
                        if r['o'] is None: r['o'] = o
                        if h > r['h']: r['h'] = h
                        if l < r['l']: r['l'] = l
                        r['c'] = cl
                        r['v'] += v
                for day in sorted(daily.keys()):
                    candles.append([day, daily[day]['o'], daily[day]['h'], daily[day]['l'], daily[day]['c'], int(daily[day]['v'])])
                    seen.add(day)
        except: pass

    p_oct = f'data/oct_2026_daily/{sym}.json'
    if os.path.exists(p_oct):
        try:
            with open(p_oct) as fp:
                for c in json.load(fp).get('candles', []):
                    day = c[0][:10]
                    if day not in seen:
                        candles.append([day, float(c[1]), float(c[2]), float(c[3]), float(c[4]), int(c[5])])
                        seen.add(day)
        except: pass

    candles.sort(key=lambda x: x[0])
    return candles

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def scan_symbol(sym, n_map, require_nifty_bull=True):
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
    atr14 = calculate_atr(highs, lows, closes, 14)

    signals = []
    last_trade_idx = -999

    for i in range(85, n - 1): # Scan up to recent bar
        if i - last_trade_idx < 18: continue
        dt = dates[i]
        
        # NIFTY filter
        if require_nifty_bull:
            if dt not in n_map or not n_map[dt]['bull']: continue

        c_now = closes[i]
        v_now = vols[i]
        avg_v = vol_sma20[i - 1]
        if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue

        if c_now < ema50[i] or ema20[i] < ema50[i]: continue
        if c_now > ema200[i] * 1.45: continue

        # RS filter (>= +3.0% vs NIFTY over 60 bars)
        if i >= 60 and dt in n_map and dates[i-60] in n_map:
            s_ret = (c_now - closes[i-60]) / closes[i-60]
            n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
            if (s_ret - n_ret) * 100 < 3.0: continue
        else:
            if require_nifty_bull: continue

        # Upper 35% close
        rng = highs[i] - lows[i]
        if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

        # Prior Uptrend Gate: >= 20% prior advance
        if i >= 120:
            prior_gain = (closes[i] - np.min(lows[i-120:i-30])) / np.min(lows[i-120:i-30])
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

        # Pattern 3: MULTI-MONTH BASE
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

        if not detected or pivot_price is None or sl_price is None:
            continue

        # VERSION C REALISTIC EXECUTION ENGINE
        if i + 1 >= n: continue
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

        # If trade reached end of data or max hold
        if trade_pnl is None:
            last_idx = min(i + 25, n - 1)
            exit_date = dates[last_idx]
            exit_price_actual = closes[last_idx]
            exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'TIME_EXIT' if (last_idx == i + 25) else 'OPEN_TRADE'

        signals.append({
            'sym': sym, 'pattern': detected,
            'signal_date': dt,
            'entry_date': dates[i+1],
            'entry_price': round(float(entry_p), 2),
            'stop_price': round(float(cur_stop), 2),
            'exit_date': exit_date,
            'exit_price': round(float(exit_price_actual), 2),
            'pnl_pct': round(float(trade_pnl * 100), 2),
            'win': bool(trade_pnl > 0),
            'was_gap_loss': gap_loss,
            'bars_held': bars,
            'exit_reason': exit_reason,
            'is_oos': bool(dt >= '2026-09-16')
        })
        last_trade_idx = i

    return signals

def main():
    print("=" * 90)
    print("  OUT-OF-SAMPLE REAL-TIME PERFORMANCE AUDIT (VERSION C ENGINE)  ")
    print("  Unseen Forward Period: September 16, 2026 - October 30, 2026  ")
    print("=" * 90)

    # 1. Build NIFTY map
    n_candles = build_extended_stock('NIFTYBEES')
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]
    print(f"Total Universe Symbols: {len(symbols)}")

    # Run Mode 1: Strict Version C (with NIFTY Bull gate)
    print("\n[1] Running Mode 1: Strict Version C (with NIFTY Bull Gate)...")
    m1_trades = []
    for s in symbols:
        m1_trades.extend(scan_symbol(s, n_map, require_nifty_bull=True))
    
    m1_oos = [t for t in m1_trades if t['is_oos']]
    m1_is = [t for t in m1_trades if not t['is_oos']]
    print(f"Mode 1 In-Sample Trades (<= 2026-09-15): {len(m1_is)}")
    print(f"Mode 1 Out-of-Sample Trades (> 2026-09-15): {len(m1_oos)}")

    # Run Mode 2: Standalone Pattern Execution (without NIFTY Bull gate)
    print("\n[2] Running Mode 2: Standalone Pattern Signals on Real-Time Data (No Market Filter)...")
    m2_trades = []
    for s in symbols:
        m2_trades.extend(scan_symbol(s, n_map, require_nifty_bull=False))
    
    m2_oos = [t for t in m2_trades if t['is_oos']]
    print(f"Mode 2 Total Out-of-Sample Real-Time Trades (> 2026-09-15): {len(m2_oos)}")

    def report_stats(name, trades):
        if not trades:
            print(f"\n--- {name} ---")
            print("No trades triggered (100% Cash / Capital Preserved).")
            return
        wins = [t for t in trades if t['win']]
        losses = [t for t in trades if not t['win']]
        wr = len(wins) / len(trades) * 100
        gross_w = sum(t['pnl_pct'] for t in wins)
        gross_l = abs(sum(t['pnl_pct'] for t in losses))
        pf = (gross_w / gross_l) if gross_l > 0 else float('inf')
        avg_w = (gross_w / len(wins)) if wins else 0
        avg_l = (-gross_l / len(losses)) if losses else 0
        exp = np.mean([t['pnl_pct'] for t in trades])
        total_pnl = sum(t['pnl_pct'] for t in trades)

        print(f"\n--- {name} ({len(trades)} Trades) ---")
        print(f"Win Rate: {wr:.2f}% ({len(wins)}W / {len(losses)}L)")
        print(f"Profit Factor: {pf:.2f}")
        print(f"Average Winner: +{avg_w:.2f}% | Average Loser: {avg_l:.2f}%")
        print(f"Net Expectancy E(R): {exp:+.2f}% per trade")
        print(f"Cumulative PnL: {total_pnl:+.2f}%")
        
        print("\nAll Real-Time Trades Breakdown:")
        for idx, t in enumerate(trades, 1):
            print(f"  {idx:02d}. {t['sym']:<12} | {t['pattern']:<18} | Entry: {t['entry_date']} @ {t['entry_price']} | Exit: {t['exit_date']} @ {t['exit_price']} | PnL: {t['pnl_pct']:+6.2f}% | Reason: {t['exit_reason']}")

    report_stats("Mode 1: Strict Version C Out-Of-Sample", m1_oos)
    report_stats("Mode 2: Real-Time Standalone Pattern Out-Of-Sample", m2_oos)

    # Save to JSON
    with open('data/oos_realtime_version_c_results.json', 'w') as fp:
        json.dump({
            'mode1_oos': m1_oos,
            'mode2_oos': m2_oos
        }, fp, indent=2)

if __name__ == '__main__':
    main()
