"""
scripts/test_racing_with_nifty_and_filters.py
---------------------------------------------
Implements:
1. "Racing with NIFTY": RS Line (Stock / NIFTY) must be making a 20-day High on breakout bar.
2. Macro Relative Strength: 60-day outperformance vs NIFTY >= +10.0%.
3. Institutional Leader: Stock within 15% of 52-week High, Close > 50 EMA, 20 EMA > 50 EMA.
4. Follow-Through Confirmation: Day +1 Close must be strictly > Breakout Pivot (Rejects Day-1 bull traps).
5. Tested on BOTH:
   A) Out-of-Sample Forward Real-Time Tape (September 16 to October 30, 2026)
   B) 3-Year Historical Dataset (2023 - 2026)
"""

import os, glob, json, math, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from collections import defaultdict
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock
from scripts.test_upgraded_engine_prototype import find_distinct_pivots, calculate_atr, FRICTION

def scan_symbol_racing_nifty(sym, n_candles_map, oos_only=False, require_follow_through=True):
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

    # Calculate RS Ratio vs NIFTY: Stock_Close / NIFTY_Close
    rs_line = np.zeros(n)
    for i in range(n):
        dt = dates[i]
        n_c = n_candles_map.get(dt, None)
        if n_c and n_c > 0:
            rs_line[i] = closes[i] / n_c
        else:
            rs_line[i] = rs_line[i-1] if i > 0 else 1.0

    signals = []
    last_trade_idx = -999

    start_scan = 85
    for i in range(start_scan, n - 2):
        if i - last_trade_idx < 15: continue
        dt = dates[i]

        if oos_only and dt < '2026-09-16': continue
        if not oos_only and dt >= '2026-09-16': continue # In-sample only

        c_now = closes[i]
        v_now = vols[i]
        avg_v = vol_sma20[i - 1]
        if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue

        # Stage 2 Trend Stack
        if c_now < ema50[i] or ema20[i] < ema50[i] or c_now < ema200[i]: continue

        # 52-Week High Leader Gate (within 15% of 250-bar high)
        h_52w = np.max(highs[max(0, i-250):i])
        if (h_52w - c_now) / h_52w > 0.15: continue

        # "RACING WITH NIFTY" Filter 1: RS Line at 20-Day High
        if i >= 20:
            rs_20d_max = np.max(rs_line[i-20:i])
            if rs_line[i] < rs_20d_max * 0.995: continue # RS line must be matching/breaking 20d high
        else: continue

        # "RACING WITH NIFTY" Filter 2: 60-day relative gain vs NIFTY >= +10.0%
        if i >= 60 and dt in n_candles_map and dates[i-60] in n_candles_map:
            s_ret = (c_now - closes[i-60]) / closes[i-60]
            n_ret = (n_candles_map[dt] - n_candles_map[dates[i-60]]) / n_candles_map[dates[i-60]]
            if (s_ret - n_ret) * 100 < 10.0: continue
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
            
            # 3B. RECTANGLE (60 to 100 bars)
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

        # FOLLOW-THROUGH CONFIRMATION GATE
        # Day +1 (bar i+1): Close must be strictly > pivot_price
        if i + 1 >= n: continue
        d1_close = closes[i+1]
        if require_follow_through:
            if d1_close <= pivot_price:
                # Rejected bull trap!
                continue
            # Enter on Day +2
            if i + 2 >= n: continue
            entry_p = max(opens[i+2], highs[i+1] * 1.001)
            trade_start_k = i + 2
        else:
            # Immediate entry on Day +1
            next_o = opens[i+1]
            if next_o > pivot_price * 1.030:
                entry_p = pivot_price * 1.018
            else:
                entry_p = next_o
            trade_start_k = i + 1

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

        for k in range(trade_start_k, min(trade_start_k + 25, n)):
            bars += 1
            o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

            # Day 1 Conservative Intraday Stop
            if k == trade_start_k:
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
            last_idx = min(trade_start_k + 24, n - 1)
            exit_date = dates[last_idx]
            exit_price_actual = closes[last_idx]
            exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'TIME_EXIT' if (last_idx == trade_start_k + 24) else 'OPEN_TRADE'

        signals.append({
            'sym': sym, 'pattern': detected,
            'signal_date': dt,
            'entry_date': dates[trade_start_k],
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

def main():
    n_candles = build_extended_stock('NIFTYBEES')
    n_dates = [c[0][:10] for c in n_candles]
    n_candles_map = {n_dates[i]: float(n_candles[i][4]) for i in range(len(n_dates))}

    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    print("=" * 100)
    print("  TEST 1: OUT-OF-SAMPLE FORWARD REAL-TIME TAPE (SEP 16 - OCT 30, 2026)")
    print("  'Racing with NIFTY' (RS Line at 20d High) + Follow-Through Confirmation Entry")
    print("=" * 100)

    oos_trades = []
    for s in symbols:
        oos_trades.extend(scan_symbol_racing_nifty(s, n_candles_map, oos_only=True, require_follow_through=True))

    wins = [t for t in oos_trades if t['win']]
    losses = [t for t in oos_trades if not t['win']]
    wr = (len(wins)/len(oos_trades)*100) if oos_trades else 0
    gw = sum(t['pnl_pct'] for t in wins)
    gl = abs(sum(t['pnl_pct'] for t in losses))
    pf = gw / gl if gl > 0 else 0
    exp = np.mean([t['pnl_pct'] for t in oos_trades]) if oos_trades else 0
    tot = sum(t['pnl_pct'] for t in oos_trades)

    print(f"Total Trades: {len(oos_trades)} | Wins: {len(wins)} | Losses: {len(losses)} | Win Rate: {wr:.1f}%")
    print(f"Profit Factor: {pf:.2f} | Net Expectancy: {exp:+.2f}% | Cumulative PnL: {tot:+.2f}%")
    print("\nReal-Time Executed Trades:")
    for idx, t in enumerate(oos_trades, 1):
        print(f"  {idx:02d}. {t['sym']:<12} | {t['pattern']:<20} | Entry: {t['entry_date']} @ Rs.{t['entry_price']} | Exit: {t['exit_date']} @ Rs.{t['exit_price']} | PnL: {t['pnl_pct']:+6.2f}% ({t['exit_reason']})")

    print("\n" + "=" * 100)
    print("  TEST 2: 3-YEAR MULTI-YEAR IN-SAMPLE BACKTEST (2023 - SEP 2026)")
    print("  'Racing with NIFTY' + Follow-Through Confirmation Entry")
    print("=" * 100)

    is_trades = []
    for s in symbols:
        is_trades.extend(scan_symbol_racing_nifty(s, n_candles_map, oos_only=False, require_follow_through=True))

    is_w = [t for t in is_trades if t['win']]
    is_l = [t for t in is_trades if not t['win']]
    is_wr = (len(is_w)/len(is_trades)*100) if is_trades else 0
    is_gw = sum(t['pnl_pct'] for t in is_w)
    is_gl = abs(sum(t['pnl_pct'] for t in is_l))
    is_pf = is_gw / is_gl if is_gl > 0 else 0
    is_exp = np.mean([t['pnl_pct'] for t in is_trades]) if is_trades else 0
    is_tot = sum(t['pnl_pct'] for t in is_trades)

    print(f"Total Trades: {len(is_trades)} (Pace: {len(is_trades)/150:.1f} calls/wk)")
    print(f"Wins: {len(is_w)} | Losses: {len(is_l)} | Win Rate: {is_wr:.2f}%")
    print(f"Profit Factor: {is_pf:.2f} | Net Expectancy: {is_exp:+.2f}% | Cumulative PnL: {is_tot:+.2f}%")

if __name__ == '__main__':
    main()
