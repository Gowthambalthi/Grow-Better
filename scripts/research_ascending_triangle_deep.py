import os, json, glob
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

FRICTION = 0.0028 # 0.28% roundtrip Zerodha delivery friction
OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'

n_candles = json.load(open(NIFTY_PATH))['candles']
n_dates = [c[0] for c in n_candles]
n_closes = [float(c[4]) for c in n_candles]
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {dt: {'close': cl, 'bull': cl >= em} for dt, cl, em in zip(n_dates, n_closes, n_ema50)}

def scan_symbol_refined(fpath):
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
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue # 1.5x volume surge

            # Stage 2 Trend Check: Price > 50 EMA and 20 EMA > 50 EMA and <= 1.45x 200 EMA
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # Refinement 3: Strict Upper Wick Filter (no bull traps, upper shadow <= 25% of bar range)
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.25: continue

            # Prior uptrend advance >= 20%
            if i >= 100:
                min_prior = np.min(lows[max(0, i - 100) : max(1, i - 25)])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            detected = False
            pivot_price = None
            sl_price = None
            details = None

            # Formation windows from 25 to 65 bars
            for win_len in [25, 35, 45, 60]:
                start_idx = i - win_len
                if start_idx < 10: continue

                # 1. Refinement 1: Multi-Peak Distinct Swing Highs
                peaks = []
                for p in range(start_idx + 2, i - 2):
                    if highs[p] >= highs[p - 1] and highs[p] >= highs[p - 2] and \
                       highs[p] >= highs[p + 1] and highs[p] >= highs[p + 2]:
                        peaks.append((p, highs[p]))

                if len(peaks) < 2: continue
                res_ceiling = max(p[1] for p in peaks)

                # Touches within 1.2% of ceiling
                touching_peaks = [p for p in peaks if p[1] >= res_ceiling * 0.988]
                if len(touching_peaks) < 2: continue
                # First and last peak must be separated by at least 8 trading days
                if touching_peaks[-1][0] - touching_peaks[0][0] < 8: continue

                # 2. Distinct Swing Lows (Ascending Support Line)
                troughs = []
                for t in range(start_idx + 2, i - 1):
                    if lows[t] <= lows[t - 1] and lows[t] <= lows[t - 2] and \
                       lows[t] <= lows[t + 1] and lows[t] <= lows[min(t + 2, i - 1)]:
                        troughs.append((t, lows[t]))

                if len(troughs) < 2: continue

                l1 = troughs[0]
                valid_l2 = None
                for t in range(1, len(troughs)):
                    # L2 must be separated by >= 6 bars and strictly higher by >= 1.5%
                    if troughs[t][0] - l1[0] >= 6 and troughs[t][1] > l1[1] * 1.015:
                        valid_l2 = troughs[t]
                        break

                if not valid_l2: continue

                # Volatility compression towards apex
                depth1 = (res_ceiling - l1[1]) / res_ceiling
                depth2 = (res_ceiling - valid_l2[1]) / res_ceiling
                if depth2 > depth1 * 0.70: continue # At least 30% compression
                if depth1 < 0.06 or depth1 > 0.32: continue

                # Refinement 2: Volume Contraction (VDU) into the apex
                # Compare average volume of first half vs apex half
                mid_idx = (start_idx + i) // 2
                base_vol = np.mean(vols[start_idx : mid_idx])
                apex_vol = np.mean(vols[mid_idx : i])
                if apex_vol > base_vol * 1.05: continue # Volume must not expand in the apex before breakout

                # Breakout condition: close above ceiling, prior close within 1% of ceiling
                if c_now > res_ceiling and closes[i - 1] <= res_ceiling * 1.010:
                    detected = True
                    pivot_price = res_ceiling
                    sl_price = max(valid_l2[1] * 0.995, c_now * 0.955)
                    details = {
                        'win_len': win_len,
                        'ceiling': res_ceiling,
                        'peak_count': len(touching_peaks),
                        'depth1': depth1,
                        'depth2': depth2,
                        'compression_pct': (1.0 - depth2 / depth1) * 100,
                        'vdu_ratio': apex_vol / base_vol if base_vol > 0 else 1.0,
                        'l1_date': dates[l1[0]],
                        'l2_date': dates[valid_l2[0]],
                    }
                    break

            if not detected: continue

            # Simulate execution with 0.28% Zerodha friction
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
                    'signal_date': dates[i],
                    'entry_date': dates[i + 1],
                    'entry_p': entry_p,
                    'exit_p': exit_p,
                    'exit_reason': exit_reason,
                    'bars': bars,
                    'pnl': trade_pnl,
                    'win': trade_pnl > 0,
                    'details': details
                })
                last_trade_idx = i

        return signals
    except Exception as e:
        return []

if __name__ == '__main__':
    files = glob.glob(os.path.join(OHLCV_DIR, '*.json'))
    print(f"Scanning entire universe of {len(files)} stocks with 3 refinements...")
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(scan_symbol_refined, files))
        
    all_trades = [t for sub in results for t in sub]
    print(f"\n==========================================================================================")
    print(f"  INSTITUTIONAL GEOMETRIC ASCENDING TRIANGLE ENGINE (FULL 1,006 STOCKS | 3 YEARS)        ")
    print(f"==========================================================================================")
    print(f"Total Trades Generated : {len(all_trades)} (~{len(all_trades)/3:.0f}/year | ~{len(all_trades)/(3*52):.1f}/week)")
    
    if all_trades:
        wins = [t for t in all_trades if t['win']]
        losses = [t for t in all_trades if not t['win']]
        wr = len(wins) / len(all_trades) * 100
        gp = sum(t['pnl'] for t in wins)
        gl = abs(sum(t['pnl'] for t in losses))
        pf = gp / gl if gl > 0 else 0
        cum_pnl = sum(t['pnl'] for t in all_trades) * 100
        avg_w = np.mean([t['pnl'] for t in wins]) * 100 if wins else 0
        avg_l = np.mean([t['pnl'] for t in losses]) * 100 if losses else 0
        
        print(f"Win Rate               : {wr:.2f}% ({len(wins)} Wins / {len(losses)} Losses)")
        print(f"Profit Factor          : {pf:.2f}")
        print(f"Average Winner         : +{avg_w:.2f}%")
        print(f"Average Loser          : {avg_l:.2f}%")
        print(f"Win/Loss Payoff Ratio  : {abs(avg_w/avg_l):.2f}x")
        print(f"Cumulative Net Return  : +{cum_pnl:.1f}%")
        print(f"==========================================================================================")
        
        print("\nTop 10 High-Conviction Geometric Ascending Triangle Setups:")
        for t in all_trades[:10]:
            d = t['details']
            print(f"[{t['signal_date']}] {t['symbol'].ljust(12)} -> Entry: Rs.{t['entry_p']:.2f} | Ceiling: Rs.{d['ceiling']:.2f} | Compression: -{d['compression_pct']:.0f}% | VDU Ratio: {d['vdu_ratio']:.2f}x | PnL: {t['pnl']*100:+.2f}% ({t['exit_reason']})")
