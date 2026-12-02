import os, json, glob, math, time
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'
FRICTION = 0.0028

n_candles = json.load(open(NIFTY_PATH))['candles']
n_dates = [c[0] for c in n_candles]
n_closes = [float(c[4]) for c in n_candles]
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {dt: {'close': cl, 'bull': cl >= em} for dt, cl, em in zip(n_dates, n_closes, n_ema50)}

def scan_symbol(fpath):
    try:
        data = json.load(open(fpath))
        c = data['candles']
        if len(c) < 200: return []
        sym = os.path.basename(fpath).replace('.json', '')
        dates = [x[0] for x in c]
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

        signals = []
        last_trade_idx = -999

        for i in range(85, n - 26):
            if i - last_trade_idx < 35: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue

            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            if i >= 100:
                min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            detected = None
            pivot_price = None
            sl_price = None

            # Expanded Cup & Handle: clen up to 120, hlen down to 5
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

            if not detected: continue

            next_o = opens[i+1]
            if next_o > pivot_price * 1.030:
                entry_p = pivot_price * 1.018
            else:
                entry_p = next_o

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
                    'entry_date': dates[i+1],
                    'pnl': trade_pnl,
                    'win': trade_pnl > 0
                })
                last_trade_idx = i
        return signals
    except Exception as e:
        return []

if __name__ == '__main__':
    files = glob.glob(os.path.join(OHLCV_DIR, '*.json'))
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(scan_symbol, files))
    all_trades = [t for sub in results for t in sub]
    n_t = len(all_trades)
    wins = [t for t in all_trades if t['win']]
    losses = [t for t in all_trades if not t['win']]
    wr = len(wins) / n_t * 100
    gp = sum(t['pnl'] for t in wins)
    gl = abs(sum(t['pnl'] for t in losses))
    pf = gp / gl if gl > 0 else 0
    cum_pnl = sum(t['pnl'] for t in all_trades) * 100
    print(f"Total trades: {n_t}")
    print(f"Win Rate: {wr:.2f}% ({len(wins)}/{n_t})")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Cumulative PnL: +{cum_pnl:.1f}%")
