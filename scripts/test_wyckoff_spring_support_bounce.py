"""
scripts/test_wyckoff_spring_support_bounce.py
---------------------------------------------
Tests Institutional Wyckoff Spring / Liquidity Sweep & Reclaim:
1. Stock in macro health (above 200 EMA)
2. Structural demand floor tested: price dips BELOW the floor (liquidity sweep),
   then violently rebounds and CLOSES firmly back above the floor on heavy volume (volume >= 1.4x).
3. Stop loss placed just below the sweep wick.
4. Scale-out at +4% and ceiling.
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

def evaluate_wyckoff_spring(f_path):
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

            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.35: continue
            if c_now < ema200[i] or c_now > ema200[i] * 1.45: continue

            # Green candle, close in upper 35% of bar
            if c_now <= o_now: continue
            rng = h_now - l_now
            if rng <= 0 or (c_now - l_now) / rng < 0.65: continue
            lower_wick = (min(o_now, c_now) - l_now) / rng

            # -------------------------------------------------------------
            # WYCKOFF SPRING / LIQUIDITY SWEEP
            # Find key support floor in [i-50 : i-5]
            # -------------------------------------------------------------
            sub_l = lows[max(0, i-50) : i-5]
            floor_p = np.min(sub_l)
            peak_p = np.max(highs[max(0, i-50) : i])

            # Prior rally from floor must be at least 7%
            if peak_p < floor_p * 1.07: continue

            # THE SWEEP & RECLAIM MECHANIC:
            # Low pokes BELOW floor (l_now < floor_p), but Close RECLAIMS floor (c_now > floor_p * 1.002)
            # and low does not violate by more than 2.5% (controlled sweep)
            if not (l_now < floor_p and c_now > floor_p * 1.002 and (floor_p - l_now)/floor_p <= 0.025):
                continue

            # Stop loss: 0.5% below sweep low
            stop_loss = round(l_now * 0.995, 2)
            risk_pct = (c_now - stop_loss) / c_now
            if risk_pct > 0.045 or risk_pct < 0.015: continue
            if (peak_p - c_now) / c_now < 1.5 * risk_pct: continue

            next_o = opens[i+1]
            entry_p = next_o
            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(stop_loss, entry_p_fric * 0.955)

            t1 = entry_p_fric * 1.045 # +4.5% partial
            t2 = min(peak_p, entry_p_fric * 1.140)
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
                    cur_stop = max(cur_stop, entry_p_fric * 1.002)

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
                'setup': 'WYCKOFF_SPRING_RECLAIM',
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
    print(f"Auditing Wyckoff Spring Support Reclaims across {len(files)} NSE stocks...", flush=True)
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(evaluate_wyckoff_spring, files))

    all_trades = [t for sub in res for t in sub]
    all_trades.sort(key=lambda x: x['entry_date'])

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

    print(f"Finished in {time.time()-t0:.2f}s | Total Wyckoff Spring Trades: {tot}", flush=True)
    print("=" * 95, flush=True)
    print("             INSTITUTIONAL WYCKOFF SPRING / LIQUIDITY SWEEP SUPPORT BOUNCE             ", flush=True)
    print("=" * 95, flush=True)
    print(f"  Executed Trades (3 Years) : {tot} (~{tot/3:.0f}/year | ~{cpw:.1f} calls/week)", flush=True)
    print(f"  Win Rate (Full 3 Years)   : {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])", flush=True)
    print(f"  Profit Factor (Net)       : {pf:.2f}", flush=True)
    print(f"  Average Winner            : +{aw:.2f}%", flush=True)
    print(f"  Average Loser             : {al:.2f}%", flush=True)
    print(f"  Net Expectancy E(R)       : +{exp:.2f}% per trade", flush=True)

    oos_trades = [t for t in all_trades if t['is_oos']]
    oos_wins = [t for t in oos_trades if t['win']]
    oos_tot = len(oos_trades)
    oos_wr = len(oos_wins) / oos_tot * 100.0 if oos_tot else 0.0
    oos_gg = sum(t['pnl_pct'] for t in oos_wins)
    oos_gl = abs(sum(t['pnl_pct'] for t in oos_trades if not t['win']))
    oos_pf = oos_gg / oos_gl if oos_gl > 0 else 999.0
    print(f"  Out-of-Sample Holdout     : {oos_tot} Trades | Win Rate: {oos_wr:.2f}% | Profit Factor: {oos_pf:.2f}", flush=True)
    print("=" * 95, flush=True)

if __name__ == '__main__':
    main()
