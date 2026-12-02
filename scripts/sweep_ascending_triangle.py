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

def evaluate_stock_sweep(fpath):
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

            # Upper shadow filter
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.25: continue

            # Prior uptrend
            if i >= 100:
                min_prior = np.min(lows[max(0, i - 100) : max(1, i - 25)])
                if (closes[i] - min_prior) / min_prior < 0.20: continue
            else: continue

            # 52-week high proximity (within 12% of 250-bar high)
            high_52w = np.max(highs[max(0, i - 250) : i + 1])
            dist_52w = (high_52w - c_now) / high_52w

            detected = False
            pivot_price = None
            sl_price = None
            vol_ratio = v_now / avg_v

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
                    detected = True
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
            bars = 0
            exit_p = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                if k == i + 1 and l_k <= cur_stop:
                    exit_p = min(cur_stop, c_k)
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    break
                if o_k < cur_stop:
                    exit_p = o_k
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    break
                if l_k <= cur_stop:
                    exit_p = cur_stop
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    break
                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.005)
                if t1_hit and h_k >= t2:
                    exit_p = t2
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    break
                if bars >= 25:
                    exit_p = c_k
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    break

            if trade_pnl is not None:
                signals.append({
                    'symbol': sym,
                    'pnl': trade_pnl,
                    'win': trade_pnl > 0,
                    'vol_ratio': vol_ratio,
                    'dist_52w': dist_52w
                })
                last_trade_idx = i

        return signals
    except:
        return []

if __name__ == '__main__':
    files = glob.glob(os.path.join(OHLCV_DIR, '*.json'))
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(evaluate_stock_sweep, files))
    all_trades = [t for sub in results for t in sub]
    print(f"Total base signals found: {len(all_trades)}")

    # Test different filter thresholds
    print("\n---------------- PARAMETER SWEEP ON ASCENDING TRIANGLE ----------------")
    for min_vol in [1.4, 1.6, 1.8, 2.0]:
        for max_52w in [0.10, 0.15, 0.25, 1.0]:
            subset = [t for t in all_trades if t['vol_ratio'] >= min_vol and t['dist_52w'] <= max_52w]
            if len(subset) < 30: continue
            wins = [t for t in subset if t['win']]
            losses = [t for t in subset if not t['win']]
            wr = len(wins) / len(subset) * 100
            gp = sum(t['pnl'] for t in wins)
            gl = abs(sum(t['pnl'] for t in losses))
            pf = gp / gl if gl > 0 else 0
            cum = sum(t['pnl'] for t in subset) * 100
            print(f"Vol >= {min_vol:.1f}x | 52W High <= {max_52w*100:4.0f}% | Trades: {len(subset):4d} (~{len(subset)/(3*52):.1f}/wk) | WR: {wr:.1f}% | PF: {pf:.2f} | Cum PnL: +{cum:.1f}%")
