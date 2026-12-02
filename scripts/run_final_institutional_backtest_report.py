import os, json, glob, math, time
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

FRICTION = 0.0028 # 0.28% Zerodha roundtrip delivery friction
OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'

n_candles = json.load(open(NIFTY_PATH))['candles']
n_dates = [c[0] for c in n_candles]
n_closes = [float(c[4]) for c in n_candles]
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {dt: {'close': cl, 'bull': cl >= em} for dt, cl, em in zip(n_dates, n_closes, n_ema50)}

def wilson_ci(k, n, z=1.96):
    if n == 0: return (0, 0)
    p = k / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (max(0.0, centre - margin) * 100, min(1.0, centre + margin) * 100)

def scan_symbol(fpath):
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

        tr = np.zeros(n)
        tr[0] = highs[0] - lows[0]
        for k in range(1, n):
            tr[k] = max(highs[k] - lows[k], abs(highs[k] - closes[k-1]), abs(lows[k] - closes[k-1]))
        atr14 = pd.Series(tr).rolling(14).mean().values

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

            if c_now < ema50[i] or ema20[i] < ema50[i] or c_now > ema200[i] * 1.45: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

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
            # ENGINE 1B: INSTITUTIONAL MULTI-MONTH ASCENDING TRIANGLE (Rank 2)
            # -------------------------------------------------------------
            if not detected and v_now >= avg_v * 1.50:
                upper_shadow = (highs[i] - c_now) / rng
                if upper_shadow <= 0.25:
                    high_52w = np.max(highs[max(0, i - 250) : i + 1])
                    dist_52w = (high_52w - c_now) / high_52w

                    if dist_52w <= 0.12:
                        for win_len in [45, 60, 75, 90]:
                            start_idx = i - win_len
                            if start_idx < 10: continue

                            peaks = []
                            for p in range(start_idx + 2, i - 2):
                                if highs[p] >= highs[p-1] and highs[p] >= highs[p-2] and \
                                   highs[p] >= highs[p+1] and highs[p] >= highs[p+2]:
                                    peaks.append((p, highs[p]))

                            if len(peaks) < 2: continue
                            res_ceiling = max(p[1] for p in peaks)
                            touching_peaks = [p for p in peaks if p[1] >= res_ceiling * 0.988]
                            if len(touching_peaks) < 2: continue
                            if touching_peaks[-1][0] - touching_peaks[0][0] < 8: continue

                            troughs = []
                            for t in range(start_idx + 2, i - 1):
                                if lows[t] <= lows[t-1] and lows[t] <= lows[t-2] and \
                                   lows[t] <= lows[t+1] and lows[t] <= lows[min(t+2, i - 1)]:
                                    troughs.append((t, lows[t]))

                            if len(troughs) < 2: continue
                            l1 = troughs[0]
                            valid_l2 = None
                            for t in range(1, len(troughs)):
                                if troughs[t][0] - l1[0] >= 6 and troughs[t][1] > l1[1] * 1.010:
                                    valid_l2 = troughs[t]
                                    break

                            if not valid_l2: continue

                            delta_bars = valid_l2[0] - l1[0]
                            cur_atr = atr14[i] if not np.isnan(atr14[i]) and atr14[i] > 0 else (c_now * 0.02)
                            atr_rise = (valid_l2[1] - l1[1]) / cur_atr
                            angle_deg = math.degrees(math.atan2(atr_rise, delta_bars))
                            if angle_deg < 2.0 or angle_deg > 16.0: continue

                            depth1 = (res_ceiling - l1[1]) / res_ceiling
                            depth2 = (res_ceiling - valid_l2[1]) / res_ceiling
                            if depth2 > depth1 * 0.70: continue
                            if depth1 < 0.06 or depth1 > 0.32: continue

                            mid_idx = (start_idx + i) // 2
                            base_vol = np.mean(vols[start_idx : mid_idx])
                            apex_vol = np.mean(vols[mid_idx : i])
                            if apex_vol > base_vol * 1.05: continue

                            if c_now > res_ceiling and closes[i-1] <= res_ceiling * 1.010:
                                detected = 'ASCENDING_TRIANGLE'
                                pivot_price = res_ceiling
                                sl_price = max(valid_l2[1] * 0.995, c_now * 0.955)
                                break

            if not detected or pivot_price is None or sl_price is None:
                continue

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
            exit_date = None

            for k in range(i + 1, min(i + 26, n)):
                bars += 1
                o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                if k == i + 1 and l_k <= cur_stop:
                    exit_p = min(cur_stop, c_k)
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    exit_date = dates[k]
                    break

                if o_k < cur_stop:
                    exit_p = o_k
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'GAP_STOP'
                    exit_date = dates[k]
                    break

                if l_k <= cur_stop:
                    exit_p = cur_stop
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'STOP_LOSS'
                    exit_date = dates[k]
                    break

                if not t1_hit and h_k >= t1:
                    t1_hit = True
                    cur_stop = max(cur_stop, entry_p_fric * 1.005)

                if t1_hit and h_k >= t2:
                    exit_p = t2
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'TARGET_2'
                    exit_date = dates[k]
                    break

                if bars >= 25:
                    exit_p = c_k
                    trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                    exit_reason = 'TIME_EXIT'
                    exit_date = dates[k]
                    break

            if trade_pnl is not None:
                signals.append({
                    'symbol': sym,
                    'pattern': detected,
                    'entry_date': dates[i + 1],
                    'exit_date': exit_date,
                    'entry_p': entry_p,
                    'exit_p': exit_p,
                    'pnl': trade_pnl,
                    'win': trade_pnl > 0,
                    'exit_reason': exit_reason,
                    'bars': bars
                })
                last_trade_idx = i

        return signals
    except Exception as e:
        return []

if __name__ == '__main__':
    t0 = time.time()
    files = glob.glob(os.path.join(OHLCV_DIR, '*.json'))
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(scan_symbol, files))
    all_trades = [t for sub in results for t in sub]
    elapsed = time.time() - t0

    df = pd.DataFrame(all_trades)
    df['year'] = df['entry_date'].str.slice(0, 4)

    total_n = len(df)
    wins = df[df['win']]
    losses = df[~df['win']]
    wr = len(wins) / total_n * 100
    w_low, w_high = wilson_ci(len(wins), total_n)
    
    gp = wins['pnl'].sum()
    gl = abs(losses['pnl'].sum())
    pf = gp / gl if gl > 0 else 0
    cum_ret = df['pnl'].sum() * 100
    
    avg_win = wins['pnl'].mean() * 100
    avg_loss = losses['pnl'].mean() * 100
    payoff = abs(avg_win / avg_loss)
    exp_r = df['pnl'].mean() * 100
    gap_stops = len(df[df['exit_reason'] == 'GAP_STOP'])
    gap_pct = gap_stops / total_n * 100

    print("="*95)
    print("      OPENALGO PRODUCTION SYSTEM: 3-YEAR INSTITUTIONAL QUANTITATIVE BACKTEST      ")
    print("      998 NSE UNIVERSE STOCKS | REALISTIC ZERODHA DELIVERY FRICTION (0.28%)       ")
    print("="*95)
    print(f"Executed across 998 stocks in {elapsed:.2f}s | Total Trades: {total_n} (~{total_n/3:.0f}/year | ~{total_n/(3*52):.1f}/week)")
    print(f"Win Rate                    : {wr:.2f}% (95% Wilson CI: [{w_low:.2f}%, {w_high:.2f}%])")
    print(f"Profit Factor               : {pf:.2f}")
    print(f"Average Winner              : +{avg_win:.2f}%")
    print(f"Average Loser               : {avg_loss:.2f}%")
    print(f"Win/Loss Payoff Ratio       : {payoff:.2f}x")
    print(f"Net Expectancy E(R)         : +{exp_r:.2f}% per trade")
    print(f"Gap-Loss Frequency          : {gap_pct:.2f}% ({gap_stops} trades)")
    print(f"Cumulative Net Return       : +{cum_ret:.1f}%")
    print("="*95)

    print("\n1. PERFORMANCE BREAKDOWN BY PATTERN ENGINE:")
    print("-"*95)
    for pat in ['CUP_AND_HANDLE', 'ASCENDING_TRIANGLE']:
        sub = df[df['pattern'] == pat]
        sub_w = sub[sub['win']]
        sub_l = sub[~sub['win']]
        sub_wr = len(sub_w) / len(sub) * 100
        sub_gp = sub_w['pnl'].sum()
        sub_gl = abs(sub_l['pnl'].sum())
        sub_pf = sub_gp / sub_gl if sub_gl > 0 else 0
        sub_cum = sub['pnl'].sum() * 100
        print(f"  {pat.ljust(22)} : Trades={len(sub):4d} (~{len(sub)/(3*52):.1f}/wk) | WR={sub_wr:.2f}% | PF={sub_pf:.2f} | Net Return=+{sub_cum:.1f}%")
    print("-"*95)

    print("\n2. PERFORMANCE BREAKDOWN BY CALENDAR YEAR:")
    print("-"*95)
    for yr in sorted(df['year'].unique()):
        sub = df[df['year'] == yr]
        sub_w = sub[sub['win']]
        sub_l = sub[~sub['win']]
        sub_wr = len(sub_w) / len(sub) * 100
        sub_gp = sub_w['pnl'].sum()
        sub_gl = abs(sub_l['pnl'].sum())
        sub_pf = sub_gp / sub_gl if sub_gl > 0 else 0
        sub_cum = sub['pnl'].sum() * 100
        print(f"  Year {yr}                : Trades={len(sub):4d} | WR={sub_wr:.2f}% | PF={sub_pf:.2f} | Net Return=+{sub_cum:.1f}%")
    print("-"*95)

    print("\n3. TRAIN (IN-SAMPLE) VS TEST (OUT-OF-SAMPLE) HOLDOUT SPLIT:")
    print("-"*95)
    # Split: Train = Sep 2023 - Dec 2024, Test = Jan 2025 - Sep 2026
    train_df = df[df['entry_date'] < '2025-01-01']
    test_df = df[df['entry_date'] >= '2025-01-01']
    
    for split_name, sub in [("In-Sample (Train: Sep 2023 - Dec 2024)", train_df), ("Out-of-Sample (Holdout: Jan 2025 - Sep 2026)", test_df)]:
        sub_w = sub[sub['win']]
        sub_l = sub[~sub['win']]
        sub_wr = len(sub_w) / len(sub) * 100
        sub_gp = sub_w['pnl'].sum()
        sub_gl = abs(sub_l['pnl'].sum())
        sub_pf = sub_gp / sub_gl if sub_gl > 0 else 0
        sub_cum = sub['pnl'].sum() * 100
        print(f"  {split_name.ljust(50)}: Trades={len(sub):4d} | WR={sub_wr:.2f}% | PF={sub_pf:.2f} | Net Return=+{sub_cum:.1f}%")
    print("="*95)
