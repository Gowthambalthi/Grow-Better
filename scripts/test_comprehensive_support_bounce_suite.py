"""
scripts/test_comprehensive_support_bounce_suite.py
-------------------------------------------------
Comprehensive Quantitative Backtest of Institutional Support Bounce Engine:
1. Polarity Flip (Prior Breakout Pivot Retest from Above in Stage 2)
2. Major 50-EMA Support Bounce (Institutional Re-accumulation in Stage 2)
3. Structural Multi-Touch Demand Floor (tested >= 2 times in Stage 2 / above 200 EMA)

Tested on 997 liquid NSE stocks over 3 years with Zerodha 0.28% delivery friction.
EMA 20 is strictly OMITTED.
"""

import os, glob, json, math, sys, time
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028
SPLIT_DATE = "2025-09-16"

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0: return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def evaluate_support_bounce(f_path):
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

        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        atr14 = calculate_atr(highs, lows, closes, 14)

        signals = []
        last_trade_idx = -999

        for i in range(80, n - 26):
            if i - last_trade_idx < 12: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            o_now = opens[i]
            h_now = highs[i]
            l_now = lows[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]

            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.25: continue
            # Macro Health Gate: Above 200 EMA (No Stage 4 falling knives!)
            if c_now < ema200[i] or c_now > ema200[i] * 1.50: continue

            # Reversal Candlestick Check: Green candle with either strong close or lower wick hammer
            if c_now <= o_now: continue
            rng = h_now - l_now
            if rng <= 0: continue
            lower_wick = (min(o_now, c_now) - l_now) / rng
            close_loc = (c_now - l_now) / rng
            body = (c_now - o_now) / rng

            is_hammer = lower_wick >= 0.35 and close_loc >= 0.55
            is_strong_rebound = close_loc >= 0.65 and body >= 0.40
            if not (is_hammer or is_strong_rebound): continue

            detected_setup = None
            support_level = None
            target_ceiling = None

            # -----------------------------------------------------------------
            # SETUP 1: POLARITY FLIP (Prior Breakout Pivot Retest from Above)
            # -----------------------------------------------------------------
            # Find prior major resistance base high in [i-40 : i-10]
            prior_base_h = np.max(highs[max(0, i-40) : i-10])
            # Price must have rallied above prior_base_h by at least 5% previously
            intermediate_peak = np.max(highs[i-10 : i])
            if intermediate_peak >= prior_base_h * 1.05:
                # Today's low tests prior_base_h within 2.0% and holds
                if abs(l_now - prior_base_h) / prior_base_h <= 0.020 and c_now >= prior_base_h:
                    detected_setup = 'POLARITY_FLIP'
                    support_level = prior_base_h
                    target_ceiling = intermediate_peak

            # -----------------------------------------------------------------
            # SETUP 2: MAJOR 50-EMA INSTITUTIONAL SUPPORT
            # -----------------------------------------------------------------
            if not detected_setup and ema50[i] > ema200[i]:
                e50 = ema50[i]
                if abs(l_now - e50) / e50 <= 0.018 and c_now >= e50:
                    prior_peak_30 = np.max(highs[max(0, i-30) : i])
                    if prior_peak_30 >= e50 * 1.05:
                        detected_setup = 'MAJOR_50_EMA'
                        support_level = e50
                        target_ceiling = prior_peak_30

            # -----------------------------------------------------------------
            # SETUP 3: MULTI-TOUCH STRUCTURAL DEMAND FLOOR (>= 2 prior touches)
            # -----------------------------------------------------------------
            if not detected_setup:
                sub_l = lows[max(0, i-60) : i-6]
                min_l = np.min(sub_l)
                # Count touches within 1.8% of min_l
                touches = np.sum(sub_l <= min_l * 1.018)
                if touches >= 2:
                    mid_high = np.max(highs[max(0, i-60) : i])
                    if mid_high >= min_l * 1.06:
                        if abs(l_now - min_l) / min_l <= 0.020 and c_now >= min_l:
                            detected_setup = 'DEMAND_FLOOR'
                            support_level = min_l
                            target_ceiling = mid_high

            if not detected_setup or support_level is None: continue

            # Stop Loss: 0.8% below support level (clamped 1.5% to 4.5%)
            proposed_sl = round(support_level * 0.990, 2)
            risk_pct = (c_now - proposed_sl) / c_now
            if risk_pct > 0.045 or risk_pct < 0.015: continue
            if (target_ceiling - c_now) / c_now < 1.4 * risk_pct: continue

            # Execution simulation: Enter next day open
            next_o = opens[i+1]
            entry_p = next_o
            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(proposed_sl, entry_p_fric * 0.955)

            t1 = entry_p_fric * 1.050 # Partial scale-out at +5.0%
            t2 = min(target_ceiling, entry_p_fric * 1.140)
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0
            exit_date = None

            for k in range(i + 1, min(i + 22, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                if k == i + 1 and l_k <= cur_stop:
                    exit_p_actual = min(cur_stop, c_k)
                    exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'DAY1_STOP'
                    exit_date = dates[k]
                    break

                if o_k < cur_stop or l_k <= cur_stop:
                    exit_p_actual = cur_stop if o_k >= cur_stop else o_k
                    exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    exit_date = dates[k]
                    break

                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.002) # Trail stop to Breakeven

                if t1_hit and h_k >= t2:
                    exit_p = t2 * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                    exit_reason = 'TARGET_2_CEILING'
                    exit_date = dates[k]
                    break

            if trade_pnl is None:
                exit_date = dates[min(i + 21, n - 1)]
                exit_p = closes[min(i + 21, n - 1)] * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                exit_reason = 'TIME_EXIT'

            signals.append({
                'sym': sym,
                'setup': detected_setup,
                'entry_date': dates[i+1],
                'pnl_pct': round(float(trade_pnl * 100), 2),
                'win': bool(trade_pnl > 0),
                'is_oos': bool(dates[i+1] >= SPLIT_DATE)
            })

            last_trade_idx = i

        return signals
    except Exception as e:
        return []

def main():
    t0 = time.time()
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    print(f"Benchmarking Comprehensive Institutional Support Bounce Suite across {len(files)} NSE stocks...", flush=True)
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(evaluate_support_bounce, files))

    all_trades = [t for sub in res for t in sub]
    all_trades.sort(key=lambda x: x['entry_date'])

    print(f"Scan completed in {time.time()-t0:.2f}s | Total trades generated: {len(all_trades)}", flush=True)

    setups = ['POLARITY_FLIP', 'MAJOR_50_EMA', 'DEMAND_FLOOR']

    print("\n" + "=" * 115, flush=True)
    print("      INSTITUTIONAL SUPPORT BOUNCE SUITE: HEAD-TO-HEAD AUDIT (3-YEAR NSE DATA)      ", flush=True)
    print("=" * 115, flush=True)
    print(f"{'Setup Name':<25} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'Wilson 95% CI':<16} {'Profit Factor':<15} {'Expectancy'}", flush=True)
    print("-" * 115, flush=True)

    for s in setups:
        s_tr = [t for t in all_trades if t['setup'] == s]
        tot = len(s_tr)
        if tot == 0: continue
        wins = [t for t in s_tr if t['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(wins), tot)
        pnls = [t['pnl_pct'] for t in s_tr]
        gg = sum(x for x in pnls if x > 0)
        gl = abs(sum(x for x in pnls if x < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        aw = np.mean([x for x in pnls if x > 0]) if wins else 0
        al = np.mean([x for x in pnls if x < 0]) if len(wins) < tot else 0
        exp = (wr * aw) - ((1.0 - wr) * abs(al))
        cpw = tot / 150.0
        ci_str = f"[{ci_l*100:.1f}%, {ci_h*100:.1f}%]"
        print(f"{s:<25} {tot:<8} {cpw:<9.1f}  {wr*100:<9.2f}% {ci_str:<16} {pf:<14.2f} {exp:+9.2f}%", flush=True)

    print("-" * 115, flush=True)
    # Total Suite
    tot = len(all_trades)
    wins = [t for t in all_trades if t['win']]
    wr, ci_l, ci_h = calculate_wilson_ci(len(wins), tot)
    pnls = [t['pnl_pct'] for t in all_trades]
    gg = sum(x for x in pnls if x > 0)
    gl = abs(sum(x for x in pnls if x < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([x for x in pnls if x > 0]) if wins else 0
    al = np.mean([x for x in pnls if x < 0]) if len(wins) < tot else 0
    exp = (wr * aw) - ((1.0 - wr) * abs(al))
    cpw = tot / 150.0
    print(f"{'UNIFIED SUPPORT SUITE':<25} {tot:<8} {cpw:<9.1f}  {wr*100:<9.2f}% [{ci_l*100:.1f}%, {ci_h*100:.1f}%]  {pf:<14.2f} {exp:+9.2f}%", flush=True)
    print("=" * 115, flush=True)

    # In-Sample vs Out-of-Sample
    oos_trades = [t for t in all_trades if t['is_oos']]
    oos_wins = [t for t in oos_trades if t['win']]
    oos_tot = len(oos_trades)
    oos_wr = len(oos_wins) / oos_tot * 100.0 if oos_tot else 0.0
    oos_gg = sum(t['pnl_pct'] for t in oos_wins)
    oos_gl = abs(sum(t['pnl_pct'] for t in oos_trades if not t['win']))
    oos_pf = oos_gg / oos_gl if oos_gl > 0 else 999.0
    print(f"\nOut-of-Sample (Sep 2025 - 2026 Holdout): Trades: {oos_tot} | Win Rate: {oos_wr:.2f}% | Profit Factor: {oos_pf:.2f}", flush=True)

if __name__ == '__main__':
    main()
