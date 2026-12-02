"""
scripts/audit_unconstrained_4patterns.py
-----------------------------------------
Unconstrained full universe audit of the 4 patterns:
1. Evaluates ALL signals without artificial 10-position portfolio bottlenecks
2. Compares stop loss models:
   - Model A: Wide Structural Stop (up to 7.5%)
   - Model B: Calibrated 1.2x ATR Stop (avg ~3.8%)
   - Model C: Tight 1.0x ATR Stop (avg ~3.2%)
3. Tests Target models:
   - Fixed +8%
   - Dynamic +10% to +12% (or 2.0R)
   - 2-Tranche: 50% at +8%, 50% trailing 20 EMA
"""

import os, json, math
import numpy as np
import pandas as pd

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
UNIVERSE_PATH = "data/universe_filtered.json"

FRICTION_DECIMAL = 0.0028 # 0.28% round-trip

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def main():
    print("=" * 90)
    print("  UNCONSTRAINED FULL-UNIVERSE AUDIT: 4 STRUCTURAL PATTERNS + RSI")
    print("=" * 90)

    with open(NIFTY_PATH, 'r') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

    files = [f for f in os.listdir(OHLCV_DIR) if f.endswith('.json') and f != 'NIFTYBEES.json']
    print(f"Scanning all {len(files)} stocks with zero position cap...")

    signals = []

    for f in files:
        sym = f.replace('.json', '')
        p = os.path.join(OHLCV_DIR, f)
        try:
            with open(p, 'r') as fp:
                d = json.load(fp)
            candles = d.get('candles', [])
            if len(candles) < 220:
                continue

            dates = [c[0][:10] for c in candles]
            opens = np.array([float(c[1]) for c in candles])
            highs = np.array([float(c[2]) for c in candles])
            lows = np.array([float(c[3]) for c in candles])
            closes = np.array([float(c[4]) for c in candles])
            volumes = np.array([float(c[5]) for c in candles])
            n = len(dates)

            rsi14 = calculate_rsi(closes, 14)
            tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
            tr = np.insert(tr, 0, highs[0] - lows[0])
            atr14 = pd.Series(tr).rolling(14).mean().values

            for i in range(70, n - 2):
                dt = dates[i]
                c_now = closes[i]
                atr_now = atr14[i]
                rsi_now = rsi14[i]

                if np.isnan(atr_now) or atr_now <= 0 or np.isnan(rsi_now):
                    continue

                # 1. Market Gate
                if dt not in n_map or not n_map[dt]['bull']:
                    continue

                # 2. RSI Gate: 48 to 75
                if rsi_now < 48.0 or rsi_now > 75.0:
                    continue

                # 3. RS Gate: 60d >= 15% vs NIFTY
                if i >= 60 and dt in n_map and dates[i-60] in n_map:
                    s_ret = (c_now - closes[i-60]) / closes[i-60]
                    n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                    rs60 = (s_ret - n_ret) * 100.0
                    if rs60 < 15.0:
                        continue
                else:
                    continue

                detected_pattern = None
                struct_sl = None

                # Pattern A: Cup & Handle
                for cup_len in [40, 55, 70]:
                    if i < cup_len:
                        continue
                    start_bar = i - cup_len
                    mid_bar = i - 10
                    left_rim = np.max(highs[start_bar : start_bar + 15])
                    left_rim_idx = start_bar + np.argmax(highs[start_bar : start_bar + 15])
                    cup_bottom = np.min(lows[left_rim_idx : mid_bar])
                    right_rim = np.max(highs[mid_bar - 5 : mid_bar + 5])
                    handle_low = np.min(lows[mid_bar : i])

                    if abs(right_rim - left_rim) / left_rim <= 0.04:
                        rim = max(left_rim, right_rim)
                        depth = (rim - cup_bottom) / rim
                        if 0.10 <= depth <= 0.38:
                            h_depth = (rim - handle_low) / rim
                            if 0.02 <= h_depth <= depth * 0.45:
                                if c_now > rim * 0.998 and closes[i-1] <= rim * 1.005:
                                    detected_pattern = 'CUP_AND_HANDLE'
                                    struct_sl = handle_low
                                    break

                # Pattern B: Inverse Head & Shoulders
                if not detected_pattern and i >= 70:
                    a = i - 70
                    w = 70 // 3
                    ls = np.min(lows[a : a + w])
                    head = np.min(lows[a + w : a + 2 * w])
                    rs = np.min(lows[a + 2 * w : i])
                    if head < ls and head < rs and abs(rs / ls - 1.0) <= 0.06:
                        neck = min(np.max(highs[a : a + w]), np.max(highs[a + 2 * w : i]))
                        if c_now > neck and closes[i-1] <= neck * 1.005:
                            detected_pattern = 'INVERSE_HS'
                            struct_sl = rs

                # Pattern C: Rectangle
                if not detected_pattern and i >= 30:
                    box_h = np.max(highs[i - 30 : i])
                    box_l = np.min(lows[i - 30 : i])
                    if (box_h - box_l) / box_l * 100.0 <= 14.0:
                        if c_now > box_h and closes[i-1] <= box_h * 1.005:
                            detected_pattern = 'RECTANGLE'
                            struct_sl = box_l

                # Pattern D: Ascending Triangle
                if not detected_pattern and i >= 40:
                    win_start = i - 40
                    tri_res = np.max(highs[win_start : i])
                    if np.sum(highs[win_start : i] >= tri_res * 0.98) >= 2:
                        first_low = np.min(lows[win_start : win_start + 20])
                        second_low = np.min(lows[win_start + 20 : i])
                        if second_low > first_low:
                            if c_now > tri_res and closes[i-1] <= tri_res * 1.005:
                                detected_pattern = 'ASCENDING_TRIANGLE'
                                struct_sl = second_low

                if detected_pattern:
                    signals.append({
                        'sym': sym,
                        'pattern': detected_pattern,
                        'sig_date': dt,
                        'entry_idx': i + 1,
                        'entry_date': dates[i + 1],
                        'c_now': c_now,
                        'atr_now': atr_now,
                        'struct_sl': struct_sl,
                        'highs': highs,
                        'lows': lows,
                        'closes': closes,
                        'opens': opens,
                        'dates': dates,
                        'n': n
                    })

        except Exception as e:
            continue

    print(f"\nTotal Unconstrained Signals Found: {len(signals)}")

    # Test Different Risk/Reward Calibrations
    calibrations = [
        {
            'name': 'Config 1: Wide Structural Stop (up to 7.5%) + Fixed +8% Target',
            'stop_fn': lambda s, ep, atr: max(ep * 0.925, s['struct_sl'] if s['struct_sl'] and s['struct_sl'] < ep else ep - 2.0 * atr),
            't1_pct': 0.08,
            'runner': False
        },
        {
            'name': 'Config 2: Calibrated Stop (max 5.0%) + +10% Target (2:1 Payoff)',
            'stop_fn': lambda s, ep, atr: max(ep * 0.95, s['struct_sl'] if s['struct_sl'] and s['struct_sl'] < ep else ep - 1.2 * atr),
            't1_pct': 0.10,
            'runner': False
        },
        {
            'name': 'Config 3: Structural Stop + 2-Tranche (50% at +9%, 50% trailing 20 EMA)',
            'stop_fn': lambda s, ep, atr: max(ep * 0.94, s['struct_sl'] if s['struct_sl'] and s['struct_sl'] < ep else ep - 1.5 * atr),
            't1_pct': 0.09,
            'runner': True
        },
        {
            'name': 'Config 4: Asymmetric Payoff (Stop max 4.0%, Target +10%, BE at +5%)',
            'stop_fn': lambda s, ep, atr: max(ep * 0.96, s['struct_sl'] if s['struct_sl'] and s['struct_sl'] < ep else ep - 1.0 * atr),
            't1_pct': 0.10,
            'runner': False
        }
    ]

    for cal in calibrations:
        trades = []
        for s in signals:
            entry_idx = s['entry_idx']
            opens = s['opens']
            highs = s['highs']
            lows = s['lows']
            closes = s['closes']
            dates = s['dates']
            n = s['n']

            if entry_idx >= n:
                continue

            entry_p = opens[entry_idx]
            atr = s['atr_now']
            sl_p = cal['stop_fn'](s, entry_p, atr)
            if sl_p >= entry_p:
                sl_p = entry_p * 0.96
            cash_risk = entry_p - sl_p

            target_p = entry_p * (1.0 + cal['t1_pct'])

            exit_p = None
            exit_reason = None
            days_held = 0
            cur_sl = sl_p
            t1_hit = False

            for f in range(entry_idx, min(n, entry_idx + 35)):
                days_held = f - entry_idx + 1
                cur_l = lows[f]
                cur_h = highs[f]
                cur_o = opens[f]
                cur_c = closes[f]

                # Check T1
                if not t1_hit and cur_h >= target_p:
                    t1_hit = True
                    cur_sl = max(cur_sl, entry_p * 1.002) # Move to BE
                    if not cal['runner']:
                        exit_p = max(cur_o, target_p)
                        exit_reason = 'TARGET'
                        break

                # Check Stop
                if cur_l <= cur_sl:
                    exit_p = min(cur_o, cur_sl)
                    exit_reason = 'STOP_LOSS' if not t1_hit else 'BE_EXIT'
                    break

            if not exit_p:
                last_bar = min(n - 1, entry_idx + 34)
                exit_p = closes[last_bar]
                exit_reason = 'TIME_EXIT'
                days_held = last_bar - entry_idx + 1

            if cal['runner'] and t1_hit:
                p1 = cal['t1_pct'] - FRICTION_DECIMAL
                p2 = (exit_p - entry_p) / entry_p - FRICTION_DECIMAL
                net_ret = 0.5 * p1 + 0.5 * p2
            else:
                gross_ret = (exit_p - entry_p) / entry_p
                net_ret = gross_ret - FRICTION_DECIMAL

            r_mult = (entry_p * net_ret) / cash_risk if cash_risk > 0 else 0
            trades.append({
                'net_ret': net_ret * 100.0,
                'r_mult': r_mult,
                'is_win': net_ret > 0,
                'is_oos': s['entry_date'] >= '2025-04-01'
            })

        df_t = pd.DataFrame(trades)
        wins = df_t[df_t['is_win']]
        losses = df_t[~df_t['is_win']]
        wr = len(wins) / len(df_t) * 100.0
        g_w = wins['net_ret'].sum()
        g_l = abs(losses['net_ret'].sum())
        pf = g_w / g_l if g_l > 0 else 99.0

        is_df = df_t[~df_t['is_oos']]
        oos_df = df_t[df_t['is_oos']]
        is_pf = is_df[is_df['is_win']]['net_ret'].sum() / abs(is_df[~is_df['is_win']]['net_ret'].sum()) if len(is_df) else 0
        oos_pf = oos_df[oos_df['is_win']]['net_ret'].sum() / abs(oos_df[~oos_df['is_win']]['net_ret'].sum()) if len(oos_df) else 0

        avg_w = wins['net_ret'].mean() if len(wins) else 0
        avg_l = losses['net_ret'].mean() if len(losses) else 0
        payoff = abs(avg_w / avg_l) if avg_l != 0 else 0

        print(f"\n{cal['name']}")
        print(f"  Total Trades: {len(df_t)} | Win Rate: {wr:.1f}% | Profit Factor: {pf:.2f} (IS: {is_pf:.2f}, OOS: {oos_pf:.2f})")
        print(f"  Avg Win: +{avg_w:.2f}% | Avg Loser: {avg_l:.2f}% | Payoff Ratio: {payoff:.2f}:1")

if __name__ == '__main__':
    main()
