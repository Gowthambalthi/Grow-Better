import os, json, glob
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

FRICTION = 0.0028
OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'

n_candles = json.load(open(NIFTY_PATH))['candles']
n_dates = [c[0] for c in n_candles]
n_closes = [float(c[4]) for c in n_candles]
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {dt: {'close': cl, 'bull': cl >= em} for dt, cl, em in zip(n_dates, n_closes, n_ema50)}

def evaluate_stock_combined(fpath):
    sym = os.path.basename(fpath).replace('.json', '')
    try:
        data = json.load(open(fpath))
        candles = data['candles']
        if len(candles) < 200: return []
        
        dates = [x[0] for x in candles]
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
        last_trade_idx = -999

        for i in range(85, n - 26):
            if i - last_trade_idx < 35: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0: continue

            # Stage 2 Trend Check
            if c_now < ema50[i] or ema20[i] < ema50[i] or c_now > ema200[i] * 1.45: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Prior uptrend >= 20%
            if i >= 100:
                min_prior = np.min(lows[max(0, i - 100) : max(1, i - 25)])
                if (closes[i] - min_prior) / min_prior < 0.20: continue
            else: continue

            detected = None
            pivot_price = None
            sl_price = None

            # -------------------------------------------------------------
            # ENGINE 1A: CUP AND HANDLE (Rank 1 Priority)
            # -------------------------------------------------------------
            if v_now >= avg_v * 1.40:
                for clen in [35, 45, 55, 65, 75, 90, 105, 120]:
                    for hlen in [5, 8, 10, 15]:
                        tot = clen + hlen
                        if i < tot: continue
                        cs = i - tot
                        ce = i - hlen
                        lr = np.max(highs[cs : cs + 15])
                        l_idx = cs + np.argmax(highs[cs : cs + 15])
                        rr = np.max(highs[ce - 10 : ce + 1])
                        r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])
                        if r_idx - l_idx < 18 or abs(rr - lr) / lr > 0.040: continue
                        rim = max(lr, rr)
                        cup_bot = np.min(lows[l_idx : r_idx + 1])
                        depth = (rim - cup_bot) / rim
                        if depth < 0.10 or depth > 0.36: continue

                        h_bot = np.min(lows[ce : i])
                        if (rim - h_bot) / rim > depth * 0.48: continue

                        cup_vol = np.mean(vols[cs:ce])
                        h_vol = np.mean(vols[ce:i])
                        if h_vol > cup_vol * 1.10: continue

                        if c_now > rim and closes[i-1] <= rim * 1.010:
                            detected = 'CUP_AND_HANDLE'
                            pivot_price = rim
                            sl_price = max(h_bot * 0.995, c_now * 0.955)
                            break
                    if detected: break

            # -------------------------------------------------------------
            # ENGINE 1B: HIGH-CONVICTION ASCENDING TRIANGLE (Rank 2 Priority)
            # Strict Geometry + Leader Filter (within 10% of 52W High + Vol >= 1.8x)
            # -------------------------------------------------------------
            if not detected and v_now >= avg_v * 1.80 and (highs[i] - c_now) / rng <= 0.25:
                high_52w = np.max(highs[max(0, i - 250) : i + 1])
                dist_52w = (high_52w - c_now) / high_52w
                if dist_52w <= 0.10: # Leader filter
                    for win_len in [25, 35, 45, 60]:
                        start_idx = i - win_len
                        if start_idx < 10: continue

                        peaks = []
                        for p in range(start_idx + 2, i - 2):
                            if highs[p] >= highs[p - 1] and highs[p] >= highs[p - 2] and \
                               highs[p] >= highs[p + 1] and highs[p] >= highs[p + 2]:
                                peaks.append((p, highs[p]))

                        if len(peaks) < 2: continue
                        res_ceiling = max(p[1] for p in peaks)
                        touching_peaks = [p for p in peaks if p[1] >= res_ceiling * 0.988]
                        if len(touching_peaks) < 2: continue
                        if touching_peaks[-1][0] - touching_peaks[0][0] < 8: continue

                        troughs = []
                        for t in range(start_idx + 2, i - 1):
                            if lows[t] <= lows[t - 1] and lows[t] <= lows[t - 2] and \
                               lows[t] <= lows[t + 1] and lows[t] <= lows[min(t + 2, i - 1)]:
                                troughs.append((t, lows[t]))

                        if len(troughs) < 2: continue
                        l1 = troughs[0]
                        valid_l2 = None
                        for t in range(1, len(troughs)):
                            if troughs[t][0] - l1[0] >= 6 and troughs[t][1] > l1[1] * 1.015:
                                valid_l2 = troughs[t]
                                break

                        if not valid_l2: continue
                        depth1 = (res_ceiling - l1[1]) / res_ceiling
                        depth2 = (res_ceiling - valid_l2[1]) / res_ceiling
                        if depth2 > depth1 * 0.70: continue
                        if depth1 < 0.06 or depth1 > 0.32: continue

                        # VDU into apex
                        mid_idx = (start_idx + i) // 2
                        base_vol = np.mean(vols[start_idx : mid_idx])
                        apex_vol = np.mean(vols[mid_idx : i])
                        if apex_vol > base_vol * 1.05: continue

                        if c_now > res_ceiling and closes[i - 1] <= res_ceiling * 1.010:
                            detected = 'ASCENDING_TRIANGLE'
                            pivot_price = res_ceiling
                            sl_price = max(valid_l2[1] * 0.995, c_now * 0.955)
                            break

            if not detected: continue

            # Simulate
            next_o = opens[i + 1]
            entry_p = pivot_price * 1.018 if next_o > pivot_price * 1.030 else next_o
            entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
            cur_stop = max(sl_price, entry_p_fric * 0.955)

            t1 = entry_p_fric * 1.065
            t2 = entry_p_fric * 1.160
            t1_hit = False
            trade_pnl = None
            exit_reason = None
            bars = 0
            exit_p = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                if k == i + 1 and l_k <= cur_stop:
                    exit_p = min(cur_stop, c_k)
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    break
                if o_k < cur_stop:
                    exit_p = o_k
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    break
                if l_k <= cur_stop:
                    exit_p = cur_stop
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    break
                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.005)
                if t1_hit and h_k >= t2:
                    exit_p = t2
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'TARGET_2'
                    break
                if bars >= 25:
                    exit_p = c_k
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'TIME_EXIT'
                    break

            if trade_pnl is not None:
                signals.append({
                    'symbol': sym,
                    'pattern': detected,
                    'pnl': trade_pnl,
                    'win': trade_pnl > 0,
                })
                last_trade_idx = i

        return signals
    except:
        return []

if __name__ == '__main__':
    files = glob.glob(os.path.join(OHLCV_DIR, '*.json'))
    print(f"Running full backtest across {len(files)} stocks with Dual Engine (Cup & Handle + High-Conviction Triangle)...")
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(evaluate_stock_combined, files))
    all_trades = [t for sub in results for t in sub]

    ch_trades = [t for t in all_trades if t['pattern'] == 'CUP_AND_HANDLE']
    at_trades = [t for t in all_trades if t['pattern'] == 'ASCENDING_TRIANGLE']

    print(f"\n==========================================================================================")
    print(f"  DUAL BREAKOUT SYSTEM PERFORMANCE (3 YEARS | FULL 1,006 NSE UNIVERSE)                    ")
    print(f"==========================================================================================")
    for name, subset in [('Cup & Handle', ch_trades), ('Ascending Triangle (High-Conviction)', at_trades), ('TOTAL PORTFOLIO', all_trades)]:
        wins = [t for t in subset if t['win']]
        losses = [t for t in subset if not t['win']]
        wr = len(wins) / len(subset) * 100 if subset else 0
        gp = sum(t['pnl'] for t in wins)
        gl = abs(sum(t['pnl'] for t in losses))
        pf = gp / gl if gl > 0 else 0
        cum = sum(t['pnl'] for t in subset) * 100
        print(f"  {name.ljust(35)}: Trades={len(subset):4d} (~{len(subset)/(3*52):.1f}/wk) | WR={wr:.1f}% | PF={pf:.2f} | Net Return=+{cum:.1f}%")
    print(f"==========================================================================================")
