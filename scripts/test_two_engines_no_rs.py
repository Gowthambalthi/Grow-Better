"""
scripts/test_two_engines_no_rs.py

Evaluates the Two Institutional Engines without any NIFTY Relative Strength filter:
- Engine 1: Pure Breakouts (Cup and Handle + Ascending Triangle)
- Engine 2: Structural Support Bounces (20-EMA, 50-EMA, Prior Breakout Polarity Flips)

Universe: Full 1,006 NSE liquid stocks (3Y data)
Friction: 0.28% round-trip Zerodha/NSE friction
Execution: Version C Realistic Engine (Next-day Open, -4.5% max risk floor, +6.5% T1, trailing runner)
"""

import os
import sys
import glob
import json
import numpy as np
import pandas as pd
from datetime import datetime
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
FRICTION = 0.0028

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period).mean().values

def scan_symbol_two_engines(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as f:
            raw = json.load(f)
        c = raw.get('candles', [])
        if not c or len(c) < 220:
            return []

        n = len(c)
        dates = [x[0][:10] for x in c]
        opens = np.array([float(x[1]) for x in c])
        highs = np.array([float(x[2]) for x in c])
        lows = np.array([float(x[3]) for x in c])
        closes = np.array([float(x[4]) for x in c])
        vols = np.array([float(x[5]) for x in c])

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        atr14 = calculate_atr(highs, lows, closes, 14)
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        signals = []
        last_trade_idx = -25

        for i in range(120, n - 1):
            if i - last_trade_idx < 15:
                continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.30:
                continue

            # Stage 2 Trend Check
            if c_now < ema50[i] or ema50[i] < ema200[i]:
                continue
            if c_now > ema200[i] * 1.45: # Capped extension
                continue

            # Prior Uptrend Gate: >= 20% prior advance
            min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
            prior_gain = (closes[i] - min_prior) / min_prior
            if prior_gain < 0.20:
                continue

            rng = highs[i] - lows[i]
            if rng <= 0:
                continue
            close_loc = (c_now - lows[i]) / rng

            detected = None
            engine_type = None
            pivot_price = None
            sl_price = None

            # =================================================================
            # ENGINE 1A: CUP AND HANDLE BREAKOUT
            # =================================================================
            if v_now >= avg_v * 1.50 and close_loc >= 0.65 and ema20[i] >= ema50[i]:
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
                            engine_type = 'ENGINE_1_BREAKOUT'
                            pivot_price = rim
                            sl_price = h_bot * 0.995
                            break
                    if detected: break

            # =================================================================
            # ENGINE 1B: ASCENDING TRIANGLE BREAKOUT
            # =================================================================
            if not detected and v_now >= avg_v * 1.75 and close_loc >= 0.65 and ema20[i] >= ema50[i] and prior_gain >= 0.25:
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
                                engine_type = 'ENGINE_1_BREAKOUT'
                                pivot_price = ceil
                                sl_price = last_low * 0.995
                                break
                    if detected: break

            # =================================================================
            # ENGINE 2: STRUCTURAL SUPPORT BOUNCE
            # =================================================================
            if not detected and v_now >= avg_v * 1.35 and close_loc >= 0.65:
                e20 = ema20[i]
                e50 = ema50[i]
                prior_base_h = np.max(highs[max(0, i-35):max(1, i-5)])

                tested_support = None
                # Test 20 EMA
                if abs(lows[i] - e20) / e20 <= 0.015 and c_now >= e20:
                    tested_support = e20
                # Test 50 EMA
                elif abs(lows[i] - e50) / e50 <= 0.015 and c_now >= e50:
                    tested_support = e50
                # Test Breakout Pivot Polarity
                elif abs(lows[i] - prior_base_h) / prior_base_h <= 0.015 and c_now >= prior_base_h:
                    tested_support = prior_base_h

                if tested_support is not None:
                    # Candlestick reversal check
                    body = abs(c_now - opens[i])
                    lower_wick = min(opens[i], c_now) - lows[i]
                    is_bullish = c_now > opens[i] and close_loc >= 0.65
                    is_hammer = (lower_wick >= 1.4 * body) and (close_loc >= 0.60)

                    if is_bullish or is_hammer:
                        detected = 'SUPPORT_BOUNCE'
                        engine_type = 'ENGINE_2_SUPPORT'
                        pivot_price = c_now
                        sl_price = lows[i] * 0.995

            if not detected or pivot_price is None or sl_price is None:
                continue

            # =================================================================
            # VERSION C REALISTIC EXECUTION ENGINE
            # =================================================================
            next_o = opens[i+1]
            if next_o > pivot_price * 1.030:
                entry_p = pivot_price * 1.018
            else:
                entry_p = next_o

            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(sl_price, entry_p_fric * 0.955) # 4.5% risk floor

            # Strict risk band: 1.5% to 4.5%
            risk_pct = (entry_p_fric - cur_stop) / entry_p_fric * 100.0
            if risk_pct < 1.5 or risk_pct > 4.5:
                continue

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

                # Target 1 hit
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
                    if trail_low > cur_stop:
                        cur_stop = trail_low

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
                'sym': sym,
                'engine': engine_type,
                'pattern': detected,
                'entry_date': dates[i+1],
                'entry_price': round(float(entry_p), 2),
                'stop_price': round(float(cur_stop), 2),
                'exit_date': exit_date,
                'exit_price': round(float(exit_price_actual), 2),
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'bars_held': bars,
                'exit_reason': exit_reason
            })
            last_trade_idx = i

        return signals
    except:
        return []

def main():
    print("=" * 105)
    print("  TESTING TWO ENGINES ON FULL UNIVERSE (NO NIFTY RS FILTER)")
    print("=" * 105, flush=True)

    files = glob.glob(f"{OHLCV_DIR}/*.json")
    print(f"Scanning {len(files)} universe stocks...")

    all_signals = []
    # Sequential or fast pool
    for f in files:
        sigs = scan_symbol_two_engines(f)
        if sigs:
            all_signals.extend(sigs)

    print(f"\nTotal Trades Generated across Full Universe: {len(all_signals)}")

    def report(name, trades):
        if not trades:
            print(f"{name}: 0 trades.")
            return
        n = len(trades)
        wins = [t for t in trades if t['win']]
        losses = [t for t in trades if not t['win']]
        wr = len(wins) / n * 100
        g = sum(t['pnl_pct'] for t in wins)
        l = abs(sum(t['pnl_pct'] for t in losses))
        pf = g / l if l > 0 else 999
        avg_w = g / len(wins) if wins else 0
        avg_l = l / len(losses) if losses else 0
        payoff = avg_w / avg_l if avg_l > 0 else 0

        # Cumulative & Drawdown
        equity = 1.0
        peak = 1.0
        max_dd = 0.0
        for t in trades:
            equity *= (1.0 + t['pnl_pct'] / 100.0)
            if equity > peak: peak = equity
            dd = (peak - equity) / peak
            if dd > max_dd: max_dd = dd

        cum_ret = (equity - 1.0) * 100.0

        print(f"\n--- {name} ---")
        print(f"Trades Count       : {n} (~{n/3/52:.1f} trades/week)")
        print(f"Win Rate           : {wr:.2f}% ({len(wins)}W / {len(losses)}L)")
        print(f"Profit Factor (PF) : {pf:.2f}")
        print(f"Avg Win / Avg Loss : +{avg_w:.2f}% / -{avg_l:.2f}% (Payoff: {payoff:.2f})")
        print(f"Max Drawdown       : {max_dd * 100.0:.2f}%")
        print(f"Cumulative Return  : {cum_ret:+.2f}%")

    b_trades = [t for t in all_signals if t['engine'] == 'ENGINE_1_BREAKOUT']
    s_trades = [t for t in all_signals if t['engine'] == 'ENGINE_2_SUPPORT']

    report("1. ENGINE 1 (PURE BREAKOUTS: CUP & HANDLE + ASCENDING TRIANGLE)", b_trades)
    report("2. ENGINE 2 (STRUCTURAL SUPPORT BOUNCE)", s_trades)
    report("3. COMBINED TWO ENGINES (BREAKOUT + SUPPORT)", all_signals)

if __name__ == '__main__':
    main()
