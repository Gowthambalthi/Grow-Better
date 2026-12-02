"""
scripts/compare_october_gb_vs_all.py
Side-by-side comparison for THIS MONTH (October 1 to October 30, 2026) across:
1. User's GB Original (as written in Pine Script)
2. User's GB Bug-Fixed (marketBull connected, trapStatus checked, stop loss fixed, BE moved after TP1)
3. Qullamaggie HTF Breakout
4. Master Regime-Gated Hybrid
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from scripts.backtest_user_gb_strategy import calculate_rsi, calculate_dmi_adx

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def run_october_comparison():
    print("=" * 110)
    print("      OCTOBER 2026 HEAD-TO-HEAD COMPARISON: USER'S 'GB' vs 'GB FIXED' vs QULLAMAGGIE vs HYBRID      ")
    print("=" * 110, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Load NIFTY tape for marketBull
    with open(f"{TAPE_DIR}/NIFTYBEES.json") as f:
        n_tape = json.load(f)['candles']
    df_n = pd.DataFrame(n_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    df_n['date'] = pd.to_datetime(df_n['ts']).dt.strftime('%Y-%m-%d')
    for col in ['o', 'h', 'l', 'c', 'v']:
        df_n[col] = pd.to_numeric(df_n[col], errors='coerce')
    n_daily = df_n.groupby('date').agg({'c': 'last'}).dropna()
    n_closes = n_daily['c'].values
    n_dates = n_daily.index.tolist()
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_ema20 = pd.Series(n_closes).ewm(span=20).mean().values

    # Daily marketBull map for October: True only if close > ema50
    nifty_bull_map = {n_dates[k]: bool(n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}
    nifty_20_map = {n_dates[k]: bool(n_closes[k] > n_ema20[k]) for k in range(len(n_dates))}

    results = {
        '1. User GB (Original)': [],
        '2. User GB (Bug-Fixed)': [],
        '3. Qullamaggie HTF Breakout': [],
        '4. Master Regime Hybrid': []
    }

    scanned = 0
    valid = 0

    for sym in symbols[:400]:
        p_tape = f"{TAPE_DIR}/{sym}.json"
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p_tape) or not os.path.exists(p_3y):
            continue

        try:
            with open(p_tape) as f:
                c_tape = json.load(f).get('candles', [])
            with open(p_3y) as f:
                c_3y = json.load(f).get('candles', [])
        except:
            continue

        if len(c_tape) < 200 or len(c_3y) < 150:
            continue
        scanned += 1

        # Resample tape to daily for October
        df_t = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df_t['date'] = pd.to_datetime(df_t['ts']).dt.strftime('%Y-%m-%d')
        for col in ['o', 'h', 'l', 'c', 'v']:
            df_t[col] = pd.to_numeric(df_t[col], errors='coerce')
        oct_df = df_t.groupby('date').agg({
            'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
        }).dropna()

        if len(oct_df) < 10:
            continue
        valid += 1

        # Merge pre-October + October
        c_3y_c = [float(c[4]) for c in c_3y]
        c_3y_h = [float(c[2]) for c in c_3y]
        c_3y_l = [float(c[3]) for c in c_3y]
        c_3y_o = [float(c[1]) for c in c_3y]
        c_3y_v = [float(c[5]) for c in c_3y]

        oct_dates = oct_df.index.tolist()
        oct_c = oct_df['c'].values
        oct_h = oct_df['h'].values
        oct_l = oct_df['l'].values
        oct_o = oct_df['o'].values
        oct_v = oct_df['v'].values

        full_c = np.append(c_3y_c, oct_c)
        full_h = np.append(c_3y_h, oct_h)
        full_l = np.append(c_3y_l, oct_l)
        full_o = np.append(c_3y_o, oct_o)
        full_v = np.append(c_3y_v, oct_v)

        offset = len(c_3y_c)
        num_oct_days = len(oct_df)

        # Technical Indicators on full series
        ema20 = pd.Series(full_c).ewm(span=20).mean().values
        ema50 = pd.Series(full_c).ewm(span=50).mean().values
        ema200 = pd.Series(full_c).ewm(span=200).mean().values
        rsi14 = calculate_rsi(full_c, period=14)

        # ATR 14
        tr = np.maximum(full_h[1:] - full_l[1:], np.maximum(abs(full_h[1:] - full_c[:-1]), abs(full_l[1:] - full_c[:-1])))
        tr = np.insert(tr, 0, full_h[0] - full_l[0])
        atr14 = pd.Series(tr).rolling(14).mean().values

        plus_di, minus_di, adx14 = calculate_dmi_adx(full_h, full_l, full_c, length=14)
        avgVol = pd.Series(full_v).rolling(20).mean().values
        volRatio = full_v / (avgVol + 1e-9)

        support30 = pd.Series(full_l).rolling(30).min().values
        resistance30 = pd.Series(full_h).rolling(30).max().values

        # Candle patterns
        body = abs(full_c - full_o)
        upperWick = full_h - np.maximum(full_o, full_c)
        lowerWick = np.minimum(full_o, full_c) - full_l
        cRange = full_h - full_l

        hammer = (cRange > 0) & (lowerWick > body * 2) & (upperWick < body * 0.5)
        bullEngulf = np.zeros(len(full_c), dtype=bool)
        for k in range(1, len(full_c)):
            bullEngulf[k] = (full_c[k] > full_o[k]) and (full_c[k-1] < full_o[k-1]) and (full_o[k] <= full_c[k-1]) and (full_c[k] >= full_o[k-1])

        morningStar = np.zeros(len(full_c), dtype=bool)
        for k in range(2, len(full_c)):
            morningStar[k] = (full_c[k-2] < full_o[k-2]) and (body[k-1] < body[k-2]) and (full_c[k] > full_o[k]) and (full_c[k] > full_o[k-2] + body[k-2]/2)

        doji = (cRange > 0) & (body <= cRange * 0.10)
        marubozu = (cRange > 0) & (body >= cRange * 0.95)
        insideBar = np.zeros(len(full_c), dtype=bool)
        for k in range(1, len(full_c)):
            insideBar[k] = (full_h[k] < full_h[k-1]) and (full_l[k] > full_l[k-1]) and (body[k] < body[k-1] * 0.7)

        candleRating = np.full(len(full_c), 5)
        for k in range(len(full_c)):
            if marubozu[k] or morningStar[k]:
                candleRating[k] = 10
            elif hammer[k]:
                candleRating[k] = 9
            elif bullEngulf[k]:
                candleRating[k] = 8
            elif insideBar[k]:
                candleRating[k] = 6
            elif doji[k]:
                candleRating[k] = 4

        # Iterate over October sessions
        last_exit_orig = -10
        last_exit_fix = -10

        for t in range(0, min(8, num_oct_days - 4)):
            i = offset + t
            date_t = oct_dates[t]
            curr_c = full_c[i]
            curr_atr = atr14[i]
            if np.isnan(curr_atr) or curr_atr <= 0:
                continue

            bullishAlign = (ema20[i] > ema50[i]) and (ema50[i] > ema200[i])
            strongTrend = (curr_c > ema50[i]) and bullishAlign
            nearSupp = abs(curr_c - support30[i]) < (curr_atr * 1.5)

            # 5 Engines
            bScore = (4 if curr_c > resistance30[i] * 1.001 else 0) + (3 if volRatio[i] >= 1.5 else 0) + (2 if adx14[i] >= 20 else 0) + (2 if (rsi14[i] > 55 and rsi14[i] < 80) else 0) + (1 if bullishAlign else 0)
            tScore = (2 if curr_c > ema20[i] else 0) + (2 if ema20[i] > ema50[i] else 0) + (2 if ema50[i] > ema200[i] else 0) + (2 if (rsi14[i] > 55 and rsi14[i] < 75) else 0) + (1 if adx14[i] > 20 else 0) + (1 if bullishAlign else 0) + (2 if (ema20[i] > ema20[i-5]) else 0)
            dryVol = (full_v[i] < full_v[i-1]) and (full_v[i-1] < full_v[i-2])
            pScore = (2 if curr_c > ema50[i] else 0) + (2 if curr_c < ema20[i] else 0) + (2 if strongTrend else 0) + (2 if candleRating[i] >= 6 else 0) + (2 if (rsi14[i] > 45 and rsi14[i] < 65) else 0) + (2 if dryVol else 0)
            rScore = (2 if curr_c > ema200[i] * 0.90 else 0) + (3 if nearSupp else 0) + (3 if (hammer[i] or bullEngulf[i] or morningStar[i]) else 0) + (3 if rsi14[i] < 35 else (1 if rsi14[i] < 45 else 0)) + (3 if volRatio[i] > 1.5 else (1 if volRatio[i] > 1.2 else 0))
            baseRange = ((np.max(full_h[i-20:i+1]) - np.min(full_l[i-20:i+1])) / np.min(full_l[i-20:i+1])) * 100
            tightBase = baseRange < 10
            aScore = (3 if tightBase else 0) + (2 if curr_c > ema200[i] else 0) + (2 if ema200[i] > ema200[i-20] else 0) + (1 if volRatio[i] < 1 else 0)

            engineRate = max(bScore, tScore, pScore, rScore, aScore)

            trap = (rsi14[i] > 80) or (curr_c > ema20[i] * 1.10) or (volRatio[i] < 0.8) or (adx14[i] < 18)
            is_nifty_bull = nifty_bull_map.get(date_t, False)
            is_nifty_20 = nifty_20_map.get(date_t, False)

            # -----------------------------------------------------------------
            # 1. USER GB (ORIGINAL) in October
            # -----------------------------------------------------------------
            buySignal_orig = (engineRate >= 7) and (volRatio[i] > 1.2)
            if buySignal_orig and (i - last_exit_orig >= 3):
                entry_p = curr_c
                sl_orig = min(support30[i], full_l[i] - curr_atr)
                risk_orig = max(entry_p - sl_orig, curr_atr * 0.5)
                t1_orig = entry_p + risk_orig * 1.5
                t2_orig = entry_p + risk_orig * 4.0

                p1_hit = False
                exit_p = 0.0
                h_days = 0
                for d in range(1, num_oct_days - t):
                    h_days = d
                    curr_d = i + d
                    if full_h[curr_d] >= t1_orig and not p1_hit:
                        p1_hit = True
                    if full_l[curr_d] <= sl_orig:
                        exit_p = sl_orig
                        last_exit_orig = curr_d
                        break
                    if full_h[curr_d] >= t2_orig:
                        exit_p = t2_orig
                        last_exit_orig = curr_d
                        break
                if exit_p == 0.0:
                    exit_p = oct_c[-1]

                ret_tot = (0.5 * ((t1_orig - entry_p)/entry_p) + 0.5 * ((exit_p - entry_p)/entry_p)) if p1_hit else ((exit_p - entry_p)/entry_p)
                r_tot = ret_tot / (risk_orig / entry_p)
                results['1. User GB (Original)'].append({'sym': sym, 'ret': ret_tot * 100, 'r': r_tot, 'win': 1 if r_tot > 0 else 0, 'days': h_days})

            # -----------------------------------------------------------------
            # 2. USER GB (BUG-FIXED) in October
            # Connects marketBull (Nifty > 50 EMA), trapStatus == NO, tighter stop, BE move
            # -----------------------------------------------------------------
            buySignal_fix = buySignal_orig and (not trap) and is_nifty_bull
            if buySignal_fix and (i - last_exit_fix >= 3):
                entry_p = curr_c
                sl_fix = max(support30[i], entry_p - 2.0 * curr_atr)
                if sl_fix >= entry_p * 0.99:
                    sl_fix = entry_p - 1.5 * curr_atr
                risk_fix = entry_p - sl_fix
                t1_fix = entry_p + risk_fix * 1.5
                t2_fix = entry_p + risk_fix * 3.5

                p1_hit = False
                curr_sl_fix = sl_fix
                exit_p = 0.0
                h_days = 0
                for d in range(1, num_oct_days - t):
                    h_days = d
                    curr_d = i + d
                    if full_h[curr_d] >= t1_fix and not p1_hit:
                        p1_hit = True
                        curr_sl_fix = max(curr_sl_fix, entry_p) # Move to BE!
                    if full_l[curr_d] <= curr_sl_fix:
                        exit_p = curr_sl_fix
                        last_exit_fix = curr_d
                        break
                    if full_h[curr_d] >= t2_fix:
                        exit_p = t2_fix
                        last_exit_fix = curr_d
                        break
                if exit_p == 0.0:
                    exit_p = oct_c[-1]

                ret_tot = (0.5 * ((t1_fix - entry_p)/entry_p) + 0.5 * ((exit_p - entry_p)/entry_p)) if p1_hit else ((exit_p - entry_p)/entry_p)
                r_tot = ret_tot / (risk_fix / entry_p)
                results['2. User GB (Bug-Fixed)'].append({'sym': sym, 'ret': ret_tot * 100, 'r': r_tot, 'win': 1 if r_tot > 0 else 0, 'days': h_days})

            # -----------------------------------------------------------------
            # 3. QULLAMAGGIE HTF BREAKOUT in October
            # -----------------------------------------------------------------
            high_8d = np.max(full_h[i-8:i])
            vol_sp = full_v[i] > 1.25 * avgVol[i] if not np.isnan(avgVol[i]) else False
            if full_c[i] > high_8d and vol_sp and (i - 40 >= 0) and ((full_c[i] - full_c[i-40])/full_c[i-40] >= 0.15):
                entry_p = curr_c
                sl_qm = np.min(full_l[i-2:i+1]) * 0.995
                risk_qm = entry_p - sl_qm
                p1_hit = False
                curr_sl_qm = sl_qm
                exit_p = 0.0
                h_days = 0
                for d in range(1, num_oct_days - t):
                    h_days = d
                    curr_d = i + d
                    if full_h[curr_d] >= entry_p * 1.07 and not p1_hit:
                        p1_hit = True
                        curr_sl_qm = max(curr_sl_qm, entry_p)
                    if full_l[curr_d] <= curr_sl_qm:
                        exit_p = curr_sl_qm
                        break
                    if d >= 4 and p1_hit and full_c[curr_d] < ema20[curr_d]:
                        exit_p = full_c[curr_d]
                        break
                if exit_p == 0.0:
                    exit_p = oct_c[-1]

                ret_tot = (0.5 * 0.07 + 0.5 * ((exit_p - entry_p)/entry_p)) if p1_hit else ((exit_p - entry_p)/entry_p)
                r_tot = ret_tot / (risk_qm / entry_p)
                results['3. Qullamaggie HTF Breakout'].append({'sym': sym, 'ret': ret_tot * 100, 'r': r_tot, 'win': 1 if r_tot > 0 else 0, 'days': h_days})
                if is_nifty_20:
                    results['4. Master Regime Hybrid'].append({'sym': sym, 'ret': ret_tot * 100, 'r': r_tot, 'win': 1 if r_tot > 0 else 0, 'days': h_days})

    print(f"Scanned {scanned} stocks, {valid} met October complete tape criteria.\n")
    print("-" * 110)
    print(f"{'Strategy Name':<32} {'October Trades':<16} {'Win Rate %':<12} {'Profit Factor':<15} {'Total Net Return (R)':<22} {'Avg Win %':<12} {'Avg Loser %'}")
    print("-" * 110)

    for name, data in results.items():
        if not data:
            print(f"{name:<32} {'0 Trades':<16} {'N/A':<12} {'N/A':<15} {'0.00 R (100% Cash)':<22} {'0.00%':<12} {'0.00%'}")
            continue
        df = pd.DataFrame(data)
        wins = df[df['r'] > 0]
        losses = df[df['r'] <= 0]
        wr = (len(wins) / len(df)) * 100 if len(df) else 0
        gw = wins['r'].sum()
        gl = abs(losses['r'].sum())
        pf = gw / gl if gl > 0 else 0
        tot_r = df['r'].sum()
        aw = wins['ret'].mean() if len(wins) else 0
        al = losses['ret'].mean() if len(losses) else 0
        print(f"{name:<32} {len(df):<16} {wr:<11.1f}% {pf:<15.2f} {tot_r:+18.2f} R     {aw:+10.2f}% {al:10.2f}%")
    print("=" * 110)
    with open('data/gb_october_tape_trades.json', 'w') as f:
        json.dump(results, f, indent=2)

if __name__ == '__main__':
    run_october_comparison()
