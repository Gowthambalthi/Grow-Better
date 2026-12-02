"""
scripts/test_visible_cup_and_war_rs.py
--------------------------------------
Tests the impact of:
1. Strict Visible Cup & Handle Geometry (Parabolic U-Curvature r >= 0.30, Left/Right Rim Symmetry, Strict Handle)
2. War / Correction Relative Strength Gate (60d RS >= +15%, Stock within 12% of 52w High, Stage 2 EMA stack)
on the Unseen Out-of-Sample Forward Real-Time Tape (September 16 to October 30, 2026).
"""

import os, glob, json, math, sys
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from collections import defaultdict
from scripts.audit_19_losers_geometry_and_rs import build_extended_stock

FRICTION = 0.0028 # 0.28% Zerodha delivery friction round-trip

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def scan_symbol_visible_cup(sym, n_map, min_rs=15.0, min_u_curv=0.30):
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

    for i in range(85, n - 1):
        if i - last_trade_idx < 15: continue
        dt = dates[i]
        
        # Only evaluate out-of-sample forward real-time data
        if dt < '2026-09-16': continue

        c_now = closes[i]
        v_now = vols[i]
        avg_v = vol_sma20[i - 1]
        if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue

        # Stage 2 Trend stack
        if c_now < ema50[i] or ema20[i] < ema50[i] or c_now < ema200[i]: continue

        # 52-week High leader check: within 12% of 250-bar high
        h_52w = np.max(highs[max(0, i-250):i])
        if (h_52w - c_now) / h_52w > 0.12: continue

        # War / Macro Relative Strength filter (>= min_rs vs NIFTY over 60 bars)
        if i >= 60 and dt in n_map and dates[i-60] in n_map:
            s_ret = (c_now - closes[i-60]) / closes[i-60]
            n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
            rs_val = (s_ret - n_ret) * 100
            if rs_val < min_rs: continue
        else: continue

        # Upper 35% close
        rng = highs[i] - lows[i]
        if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

        # Prior Uptrend Gate: >= 20% prior advance
        prior_gain = (closes[i] - np.min(lows[max(0, i-120):max(1, i-30)])) / np.min(lows[max(0, i-120):max(1, i-30)])
        if prior_gain < 0.20: continue

        detected = None
        pivot_price = None
        sl_price = None
        u_correlation = None

        # STRICT VISIBLE CUP AND HANDLE
        for clen in [55, 75]:
            for hlen in [10, 15]:
                tot = clen + hlen
                if i < tot: continue
                cs = i - tot
                ce = i - hlen
                
                # Left rim & Right rim
                lr = np.max(highs[cs : cs + 15])
                l_idx = cs + np.argmax(highs[cs : cs + 15])
                rr = np.max(highs[ce - 10 : ce + 1])
                r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])
                
                if r_idx - l_idx < 22 or abs(rr - lr) / lr > 0.04: continue
                rim = max(lr, rr)
                cup_bot = np.min(lows[l_idx : r_idx + 1])
                depth = (rim - cup_bot) / rim
                if depth < 0.10 or depth > 0.35: continue

                # U-Shape Curvature check (Pearson correlation with parabola x^2)
                cup_closes = closes[l_idx : r_idx + 1]
                if len(cup_closes) < 15: continue
                x_vals = np.linspace(-1, 1, len(cup_closes))
                ideal_u = x_vals**2
                poly = np.polyfit(x_vals, cup_closes, 2)
                corr = np.corrcoef(cup_closes, ideal_u)[0, 1]
                
                # Must be a true U-cup (curvature > 0 and correlation >= min_u_curv)
                if poly[0] <= 0 or corr < min_u_curv: continue

                # Handle check
                h_highs = highs[ce : i]
                h_lows = lows[ce : i]
                h_bot = np.min(h_lows)
                h_top = np.max(h_highs)
                
                # Handle cannot exceed rim + 1%
                if h_top > rim * 1.01: continue
                # Handle pullback <= 45% of cup depth
                if (rim - h_bot) / rim > depth * 0.45: continue

                # Volume Dry-Up (VDU)
                cup_vol = np.mean(vols[cs:ce])
                h_vol = np.mean(vols[ce:i])
                if h_vol > cup_vol * 1.0: continue

                # Breakout on bar i
                if c_now > rim and closes[i-1] <= rim * 1.008:
                    detected = 'VISIBLE_CUP_AND_HANDLE'
                    pivot_price = rim
                    sl_price = h_bot * 0.995
                    u_correlation = round(float(corr), 2)
                    break
            if detected: break

        if not detected: continue

        # REALISTIC VERSION C EXECUTION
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
            'u_curv': u_correlation,
            'rs_val': round(float(rs_val), 1)
        })
        last_trade_idx = i

    return signals

def main():
    print("=" * 95)
    print("  TESTING STRICT VISIBLE CUP & HANDLE + WAR-TIME RELATIVE STRENGTH ON REAL-TIME TAPE  ")
    print("  Out-of-Sample Forward Window: September 16, 2026 to October 30, 2026               ")
    print("=" * 95)

    n_candles = build_extended_stock('NIFTYBEES')
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Test RS tiers: 10%, 15%, 20%
    for rs_thresh in [10.0, 15.0, 20.0]:
        print(f"\nScanning Universe with RS >= +{rs_thresh}% and Strict Visible Cup Curvature...")
        trades = []
        for s in symbols:
            trades.extend(scan_symbol_visible_cup(s, n_map, min_rs=rs_thresh, min_u_curv=0.30))
        
        wins = [t for t in trades if t['win']]
        losses = [t for t in trades if not t['win']]
        wr = (len(wins)/len(trades)*100) if trades else 0.0
        gw = sum(t['pnl_pct'] for t in wins)
        gl = abs(sum(t['pnl_pct'] for t in losses))
        pf = (gw / gl) if gl > 0 else (float('inf') if gw > 0 else 0)
        exp = np.mean([t['pnl_pct'] for t in trades]) if trades else 0

        print(f"Results (RS >= {rs_thresh}%): {len(trades)} Trades | Win Rate: {wr:.1f}% ({len(wins)}W / {len(losses)}L) | PF: {pf:.2f} | Exp: {exp:+.2f}%")
        for idx, t in enumerate(trades, 1):
            print(f"  {idx}. {t['sym']:<10} | RS: {t['rs_val']:+5.1f}% | U-Curv: {t['u_curv']:.2f} | Entry: {t['entry_date']} @ {t['entry_price']} | Exit: {t['exit_date']} @ {t['exit_price']} | PnL: {t['pnl_pct']:+6.2f}% ({t['exit_reason']})")

if __name__ == '__main__':
    main()
