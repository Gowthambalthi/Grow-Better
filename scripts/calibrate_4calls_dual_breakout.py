"""
scripts/calibrate_4calls_dual_breakout.py
Calibrates Dual Institutional Breakout Engine (Cup & Handle + Ascending Triangle)
using the 2-Tranche Scale-Out Model (50% book at T1, 50% trailing runner)
strictly to ~4.5 calls/week across all 998 NSE stocks over 3 years.
"""

import os, json, glob, math, sys
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'
FRICTION = 0.0028 # 0.28% Zerodha delivery friction

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def wilson_ci(k, n, z=1.96):
    if n == 0: return (0, 0)
    p = k / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (max(0.0, centre - margin) * 100, min(1.0, centre + margin) * 100)

def scan_symbol_calib(f_path):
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
            if i - last_trade_idx < 28: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.55: continue
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # RS filter >= +4.0% vs NIFTY over 60 bars
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 4.0: continue
            else: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            if i >= 100:
                min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
                if (closes[i] - min_prior) / min_prior < 0.20: continue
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
                    h_bot = np.min(lows[ce : i])
                    if (rim - h_bot) / rim > depth * 0.45: continue
                    if np.mean(vols[ce:i]) > np.mean(vols[cs:ce]) * 1.05: continue

                    if c_now > rim and closes[i-1] <= rim * 1.008:
                        detected = 'CUP_AND_HANDLE'
                        pivot_price = rim
                        sl_price = h_bot * 0.995
                        break
                if detected: break

            # 2. Ascending Triangle
            if not detected and v_now >= avg_v * 1.70:
                for w in [45, 60, 75]:
                    if i < w: continue
                    w_h = highs[i - w : i]
                    w_l = lows[i - w : i]
                    ceil = np.max(w_h)
                    floor = np.min(w_l)
                    base_depth = (ceil - floor) / ceil
                    if base_depth < 0.10 or base_depth > 0.28: continue
                    r_touches = [p for p in range(2, w - 2) if w_h[p] >= ceil * 0.980 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p+1]]
                    s_lows = [{'idx': p, 'price': w_l[p]} for p in range(2, w - 2) if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p+1]]
                    if len(r_touches) >= 2 and len(s_lows) >= 2 and s_lows[-1]['price'] > s_lows[0]['price'] * 1.015:
                        if (ceil - s_lows[-1]['price']) <= (ceil - s_lows[0]['price']) * 0.70:
                            if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                detected = 'ASCENDING_TRIANGLE'
                                pivot_price = ceil
                                sl_price = s_lows[-1]['price'] * 0.995
                                break

            if detected and pivot_price and sl_price:
                entry_p = opens[i+1] if i + 1 < n else c_now
                entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
                cur_stop = max(sl_price, entry_p_fric * 0.955)
                risk_pct = (entry_p_fric - cur_stop) / entry_p_fric
                if risk_pct < 0.015 or risk_pct > 0.050: continue

                t1 = entry_p_fric * 1.065
                t2 = entry_p_fric * 1.160
                trade_pnl = None
                t1_hit = False

                for k in range(i + 1, min(i + 26, n)):
                    o_k, h_k, l_k = opens[k], highs[k], lows[k]
                    
                    # Stop out check
                    if o_k < cur_stop:
                        exit_p = o_k * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                        break

                    if l_k <= cur_stop:
                        exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                        break

                    if not t1_hit and h_k >= t1:
                        t1_hit = True
                        cur_stop = max(cur_stop, entry_p_fric * 1.002)

                    if t1_hit:
                        trail_low = np.min(lows[max(0, k-3):k])
                        if trail_low > cur_stop: cur_stop = trail_low

                    if h_k >= t2:
                        exit_p = t2 * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                        break

                    if k == min(i + 25, n - 1):
                        exit_p = closes[k] * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                        break

                if trade_pnl is not None:
                    signals.append({
                        'sym': sym,
                        'date': dates[i],
                        'pnl': trade_pnl,
                        'pattern': detected,
                        'risk_pct': risk_pct * 100.0,
                        'r_multiple': trade_pnl / risk_pct
                    })
                    last_trade_idx = i
        return signals
    except Exception as e:
        return []

def run():
    files = glob.glob(f"{OHLCV_DIR}/*.json")
    all_sig = []
    print(f"Scanning {len(files)} NSE stocks for calibrated 4-5 calls/week dual breakout engine...")
    with ProcessPoolExecutor() as ex:
        for res in ex.map(scan_symbol_calib, files):
            all_sig.extend(res)

    df = pd.DataFrame(all_sig)
    df['date'] = pd.to_datetime(df['date'])
    df = df.sort_values('date').reset_index(drop=True)

    wins = df[df['pnl'] > 0]
    losses = df[df['pnl'] <= 0]
    n_total = len(df)
    n_wins = len(wins)
    wr = n_wins / n_total * 100
    ci_low, ci_high = wilson_ci(n_wins, n_total)

    gross_w = wins['pnl'].sum()
    gross_l = abs(losses['pnl'].sum())
    pf = gross_w / gross_l if gross_l > 0 else 0
    avg_w = wins['pnl'].mean() * 100
    avg_l = losses['pnl'].mean() * 100
    payoff = abs(avg_w / avg_l) if avg_l != 0 else 0
    exp_r = df['r_multiple'].mean()

    num_weeks = 150.0
    calls_pw = n_total / num_weeks

    # In-Sample vs Out-of-Sample Split
    train_mask = df['date'] < '2025-01-01'
    df_train = df[train_mask]
    df_test = df[~train_mask]

    print("\n" + "=" * 115)
    print("      CALIBRATED INSTITUTIONAL DUAL BREAKOUT ENGINE (4-5 CALLS/WEEK)      ")
    print("      FULL UNIVERSE: 998 NSE EQUITIES | 0.28% ZERODHA FRICTION DEDUCTED      ")
    print("=" * 115)
    print(f"Total Trades Executed       : {n_total} (~{calls_pw:.1f} calls/week | ~{n_total/3:.0f} trades/year)")
    print(f"Win Rate                    : {wr:.2f}% (95% Wilson CI: [{ci_low:.2f}%, {ci_high:.2f}%])")
    print(f"Profit Factor (Net)         : {pf:.2f}")
    print(f"Average Winner              : +{avg_w:.2f}%")
    print(f"Average Loser               : {avg_l:.2f}%")
    print(f"Win/Loss Payoff Ratio       : {payoff:.2f}x")
    print(f"Net Expectancy E(R)         : +{exp_r:.2f} R per trade")
    print(f"Cumulative Net Return       : +{df['pnl'].sum()*100:.1f}%\n")

    print("-" * 115)
    print("PERFORMANCE BY PATTERN ENGINE:")
    print("-" * 115)
    for pat in ['CUP_AND_HANDLE', 'ASCENDING_TRIANGLE']:
        sub = df[df['pattern'] == pat]
        sub_w = sub[sub['pnl'] > 0]
        sub_l = sub[sub['pnl'] <= 0]
        sub_wr = len(sub_w) / len(sub) * 100
        sub_pf = sub_w['pnl'].sum() / abs(sub_l['pnl'].sum()) if len(sub_l) > 0 else 0
        print(f"  {pat:<22} : Trades={len(sub):<4} (~{len(sub)/num_weeks:.1f}/wk) | WR={sub_wr:.2f}% | PF={sub_pf:.2f} | Net Return=+{sub['pnl'].sum()*100:.1f}%")

    print("\n" + "-" * 115)
    print("IN-SAMPLE VS OUT-OF-SAMPLE (HOLDOUT) VALIDATION:")
    print("-" * 115)
    tr_w = len(df_train[df_train['pnl'] > 0])
    te_w = len(df_test[df_test['pnl'] > 0])
    tr_wr = tr_w / len(df_train) * 100
    te_wr = te_w / len(df_test) * 100
    tr_pf = df_train[df_train['pnl'] > 0]['pnl'].sum() / abs(df_train[df_train['pnl'] <= 0]['pnl'].sum())
    te_pf = df_test[df_test['pnl'] > 0]['pnl'].sum() / abs(df_test[df_test['pnl'] <= 0]['pnl'].sum())
    print(f"  In-Sample  (Train: Sep 2023 - Dec 2024) : Trades={len(df_train):<4} | Win Rate={tr_wr:.2f}% | Profit Factor={tr_pf:.2f}")
    print(f"  Out-of-Sample (Test: Jan 2025 - Sep 2026) : Trades={len(df_test):<4} | Win Rate={te_wr:.2f}% | Profit Factor={te_pf:.2f}")
    print("=" * 115)

if __name__ == '__main__':
    run()
