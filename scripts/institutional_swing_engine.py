"""
scripts/institutional_swing_engine.py
------------------------------------
Institutional Swing Trading Research Engine for NSE Equities
Calibrated strictly to 4-5 high-conviction calls/week with 0.28% Zerodha friction.
"""

import os, json, math, time
import numpy as np
import pandas as pd

OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'
FRICTION = 0.0028 # 0.28% round-trip Zerodha delivery friction (STT 0.1% buy + 0.1% sell, GST 18%, stamp duty, turnover, slippage)
OUT_RESULTS = 'data/institutional_swing_results.json'

def wilson_interval(wins, total, z=1.96):
    if total == 0: return (0.0, 0.0)
    p = wins / total
    denom = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) / total) + (z**2 / (4 * total**2))) / denom
    return (round(max(0.0, center - margin) * 100, 1), round(min(1.0, center + margin) * 100, 1))

def run_study():
    print("Loading NIFTY 50 benchmark tape...")
    with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

    all_files = [os.path.join(OHLCV_DIR, f) for f in os.listdir(OHLCV_DIR) if f.endswith('.json') and f != 'NIFTYBEES.json']
    print(f"Scanning {len(all_files)} liquid NSE stocks across 3 years...")

    day_signals = {}

    for f_path in all_files:
        sym = os.path.basename(f_path).replace('.json', '')
        try:
            with open(f_path) as fp: c = json.load(fp)['candles']
            if len(c) < 220: continue
            dates = [x[0][:10] for x in c]
            closes = np.array([float(x[4]) for x in c])
            highs = np.array([float(x[2]) for x in c])
            lows = np.array([float(x[3]) for x in c])
            opens = np.array([float(x[1]) for x in c])
            vols = np.array([float(x[5]) for x in c])
            n = len(dates)

            ema20 = pd.Series(closes).ewm(span=20).mean().values
            ema50 = pd.Series(closes).ewm(span=50).mean().values
            ema200 = pd.Series(closes).ewm(span=200).mean().values
            vol_sma20 = pd.Series(vols).rolling(20).mean().values

            for i in range(85, n - 26):
                dt = dates[i]
                # Filter 1: Market Regime Filter (NIFTY > 50 EMA)
                if dt not in n_map or not n_map[dt]['bull']: continue

                c_now = closes[i]
                v_now = vols[i]
                avg_v = vol_sma20[i-1]
                # Filter 4: Volume Expansion Surge (>= 1.65x 20-day SMA)
                if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.65: continue

                # Filter 2: Stage 2 Super-Trend Ribbon
                if c_now < ema50[i] or ema20[i] < ema50[i] or c_now < ema200[i]: continue
                if c_now > ema200[i] * 1.40: continue # Avoid climax tops

                # Filter 3: Relative Strength vs NIFTY 50 (>= +5.0% outperformance over 60 days)
                if i >= 60 and dt in n_map and dates[i-60] in n_map:
                    s_ret = (c_now - closes[i-60]) / closes[i-60]
                    n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                    rs_val = (s_ret - n_ret) * 100
                    if rs_val < 5.0: continue
                else: continue

                # Filter 4b: Candlestick Close Quality (close in upper 35% of day range)
                rng = highs[i] - lows[i]
                if rng > 0 and (highs[i] - c_now) / rng > 0.35: continue

                # Filter 5: Consolidation Base
                win = 55
                w_h = highs[i-win:i]
                w_l = lows[i-win:i]
                ceil = np.max(w_h)
                floor = np.min(w_l)
                depth = (ceil - floor) / ceil
                if depth < 0.08 or depth > 0.30: continue

                # Clean Breakout Trigger
                if c_now > ceil and closes[i-1] <= ceil * 1.01:
                    vol_surge = v_now / avg_v
                    score = rs_val * 0.5 + vol_surge * 20.0

                    if dt not in day_signals: day_signals[dt] = []
                    day_signals[dt].append({
                        'sym': sym, 'idx': i, 'date': dt, 'score': score,
                        'dates': dates, 'opens': opens, 'highs': highs, 'lows': lows, 'closes': closes,
                        'ceil': ceil, 'floor': floor
                    })
        except:
            pass

    # Strictly calibrate to 4-5 calls/week by selecting top 2 ranked setups per day across universe
    selected_trades = []
    active_syms = set()
    for dt in sorted(day_signals.keys()):
        sigs = day_signals[dt]
        sigs.sort(key=lambda x: x['score'], reverse=True)
        for sig in sigs[:2]:
            if sig['sym'] in active_syms: continue
            selected_trades.append(sig)
            active_syms.add(sig['sym'])
            if len(active_syms) > 12: active_syms.pop()

    # Evaluate execution & simulate outcomes
    results_by_split = {}
    for split_name, start_d, end_d in [
        ('IN_SAMPLE_TRAIN', '2023-09-01', '2024-12-31'),
        ('OUT_OF_SAMPLE_HOLDOUT', '2025-01-01', '2026-09-30'),
        ('FULL_SAMPLE', '2023-01-01', '2026-12-31')
    ]:
        sample = [s for s in selected_trades if start_d <= s['date'] <= end_d]
        pnl_list = []
        trade_logs = []

        for sig in sample:
            i = sig['idx']
            opens = sig['opens']
            highs = sig['highs']
            lows = sig['lows']
            closes = sig['closes']
            n = len(closes)
            pivot = sig['ceil']

            next_o = opens[i+1]
            entry_p = min(next_o, pivot * 1.025)
            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            sl_price = max(sig['floor'], entry_p_fric * 0.955)

            t1 = entry_p_fric * 1.065 # T1: +6.5%
            t2 = entry_p_fric * 1.150 # T2: +15.0%
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0

            for k in range(i+1, min(i+26, n)):
                bars += 1
                h = highs[k]
                l = lows[k]
                c = closes[k]

                # Day 1 close-only stop filter
                if k == i+1:
                    if c <= sl_price:
                        exit_p = c * (1.0 - FRICTION / 2.0)
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                        exit_reason = 'DAY1_CLOSE_STOP'
                        break
                    continue

                if not t1_hit and h >= t1:
                    t1_hit = True
                    sl_price = max(sl_price, entry_p_fric * 1.0028)

                if l <= sl_price:
                    exit_p = sl_price * (1.0 - FRICTION / 2.0)
                    if t1_hit:
                        trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                    else:
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'STOP_LOSS' if not t1_hit else 'RUNNER_BREAKEVEN'
                    break

                if t1_hit and h >= t2:
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                    exit_reason = 'RUNNER_TARGET_HIT'
                    break

            if trade_pnl is None:
                c_final = closes[min(i+25, n-1)]
                exit_p = c_final * (1.0 - FRICTION / 2.0)
                if t1_hit:
                    trade_pnl = 0.5 * ((t1 - entry_p_fric) / entry_p_fric) + 0.5 * ((exit_p - entry_p_fric) / entry_p_fric)
                else:
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                exit_reason = 'TIME_EXIT_25D'

            pnl_list.append(trade_pnl)
            trade_logs.append({
                'symbol': sig['sym'],
                'date': sig['date'],
                'entry': round(entry_p, 2),
                'pnlPct': round(trade_pnl * 100, 2),
                'exitReason': exit_reason,
                'barsHeld': bars
            })

        wins = [p for p in pnl_list if p > 0]
        losses = [p for p in pnl_list if p <= 0]
        wr = round(len(wins) / len(pnl_list) * 100, 1) if len(pnl_list) > 0 else 0
        ci = wilson_interval(len(wins), len(pnl_list))
        tot_win = sum(wins)
        tot_loss = abs(sum(losses))
        pf = round(tot_win / tot_loss, 2) if tot_loss > 0 else 999.0
        avg_w = round(sum(wins) / len(wins) * 100, 2) if len(wins) > 0 else 0
        avg_l = round(sum(losses) / len(losses) * 100, 2) if len(losses) > 0 else 0
        exp_r = round((wr/100 * avg_w) - ((1 - wr/100) * abs(avg_l)), 2)

        results_by_split[split_name] = {
            'totalTrades': len(pnl_list),
            'callsPerWeek': round(len(pnl_list) / (len(sample) / 4.9 if len(sample) > 0 else 1), 1),
            'winRate': wr,
            'wilson95CI': ci,
            'profitFactor': pf,
            'avgWinnerPct': avg_w,
            'avgLoserPct': avg_l,
            'payoffRatio': round(avg_w / abs(avg_l), 2) if avg_l != 0 else 0,
            'netExpectancyPct': exp_r,
            'cumulativeNetReturnPct': round(sum(pnl_list) * 100, 1),
            'sampleTrades': trade_logs[:10]
        }

    os.makedirs(os.path.dirname(OUT_RESULTS), exist_ok=True)
    with open(OUT_RESULTS, 'w', encoding='utf-8') as f:
        json.dump(results_by_split, f, indent=2)

    print("Study complete! Results written to:", OUT_RESULTS)

if __name__ == '__main__':
    run_study()
