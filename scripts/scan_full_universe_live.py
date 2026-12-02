"""
scripts/scan_full_universe_live.py
Scan all 1,006 stocks using full tape data + daily data for Strict GB.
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

def scan():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    candidates = []

    for sym in symbols:
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        p_tape = f"{TAPE_DIR}/{sym}.json"
        if not os.path.exists(p_3y) or not os.path.exists(p_tape):
            continue

        try:
            with open(p_3y) as f:
                c_3y = json.load(f).get('candles', [])
            with open(p_tape) as f:
                c_tape = json.load(f).get('candles', [])
        except:
            continue

        if len(c_3y) < 150 or len(c_tape) < 100:
            continue

        # Extract daily
        closes = [float(c[4]) for c in c_3y]
        highs = [float(c[2]) for c in c_3y]
        lows = [float(c[3]) for c in c_3y]
        vols = [float(c[5]) for c in c_3y]

        # Resample tape to daily for recent sessions
        df_t = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df_t['date'] = pd.to_datetime(df_t['ts']).dt.strftime('%Y-%m-%d')
        for col in ['o', 'h', 'l', 'c', 'v']:
            df_t[col] = pd.to_numeric(df_t[col], errors='coerce')
        recent_daily = df_t.groupby('date').agg({
            'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
        }).dropna()

        # Append tape daily
        all_c = np.append(closes, recent_daily['c'].values)
        all_h = np.append(highs, recent_daily['h'].values)
        all_l = np.append(lows, recent_daily['l'].values)
        all_v = np.append(vols, recent_daily['v'].values)

        ltp = all_c[-1]

        # EMAs
        ema20 = pd.Series(all_c).ewm(span=20).mean().iloc[-1]
        ema50 = pd.Series(all_c).ewm(span=50).mean().iloc[-1]
        ema200 = pd.Series(all_c).ewm(span=200).mean().iloc[-1]
        rsi14 = calculate_rsi(all_c, period=14)[-1]

        tr = np.maximum(all_h[1:] - all_l[1:], np.maximum(abs(all_h[1:] - all_c[:-1]), abs(all_l[1:] - all_c[:-1])))
        tr = np.insert(tr, 0, all_h[0] - all_l[0])
        atr14 = pd.Series(tr).rolling(14).mean().iloc[-1]

        plus_di, minus_di, adx14 = calculate_dmi_adx(all_h, all_l, all_c, length=14)
        adx_val = adx14[-1]

        avgVol = pd.Series(all_v).rolling(20).mean().iloc[-1]
        volRatio = all_v[-1] / (avgVol + 1e-9)

        support30 = np.min(all_l[-30:])
        resistance30 = np.max(all_h[-30:])

        bullishAlign = (ema20 > ema50) and (ema50 > ema200)
        strongTrend = (ltp > ema50) and bullishAlign
        nearSupp = abs(ltp - support30) < (atr14 * 1.5)

        # 5 Engines
        bScore = (4 if ltp > resistance30 * 1.001 else 0) + (3 if volRatio >= 1.5 else 0) + (2 if adx_val >= 20 else 0) + (2 if (rsi14 > 55 and rsi14 < 80) else 0) + (1 if bullishAlign else 0)
        tScore = (2 if ltp > ema20 else 0) + (2 if ema20 > ema50 else 0) + (2 if ema50 > ema200 else 0) + (2 if (rsi14 > 55 and rsi14 < 75) else 0) + (1 if adx_val > 20 else 0) + (1 if bullishAlign else 0)
        dryVol = (all_v[-1] < all_v[-2]) and (all_v[-2] < all_v[-3])
        pScore = (2 if ltp > ema50 else 0) + (2 if ltp < ema20 else 0) + (2 if strongTrend else 0) + (2 if (rsi14 > 45 and rsi14 < 65) else 0) + (2 if dryVol else 0)
        rScore = (2 if ltp > ema200 * 0.90 else 0) + (3 if nearSupp else 0) + (3 if rsi14 < 35 else (1 if rsi14 < 45 else 0)) + (3 if volRatio > 1.5 else (1 if volRatio > 1.2 else 0))
        baseRange = ((np.max(all_h[-20:]) - np.min(all_l[-20:])) / np.min(all_l[-20:])) * 100
        tightBase = baseRange < 10
        aScore = (3 if tightBase else 0) + (2 if ltp > ema200 else 0) + (1 if volRatio < 1 else 0)

        engineRate = max(bScore, tScore, pScore, rScore, aScore)
        engineName = "BREAKOUT" if engineRate == bScore else ("TREND" if engineRate == tScore else ("PULLBACK" if engineRate == pScore else ("SUPPORT" if engineRate == rScore else "ACCUMULATION")))

        # Check traps
        if rsi14 > 78 or ltp > ema20 * 1.08:
            continue

        # Relative Strength vs market over last 20 days
        stock_ret_20 = ((ltp - all_c[-20]) / all_c[-20]) * 100

        # Strict Filters: Engine >= 7, Trend aligned, RS > 4%
        if engineRate >= 7 and stock_ret_20 >= 4.0 and (ltp > ema50):
            sl_price = round(np.min(all_l[-3:]) * 0.995, 2)
            risk = round(ltp - sl_price, 2)
            risk_pct = round((risk / ltp) * 100, 2)

            if 1.5 <= risk_pct <= 5.5:
                target_p1 = round(ltp * 1.08, 2)
                target_runner = round(ltp * 1.25, 2)

                candidates.append({
                    'symbol': sym,
                    'ltp': ltp,
                    'engine': engineName,
                    'score': engineRate,
                    'sl': sl_price,
                    'risk_pct': risk_pct,
                    'target_p1': target_p1,
                    'target_runner': target_runner,
                    'volRatio': round(volRatio, 2),
                    'ret20': round(stock_ret_20, 1),
                    'rsi': round(rsi14, 1)
                })

    candidates.sort(key=lambda x: (x['score'], x['ret20']), reverse=True)

    print("=" * 115)
    print(f"      TOP HIGH-CONVICTION 'GB' CALLS ACROSS ALL 1,006 STOCKS (FOUND {len(candidates)})      ")
    print("=" * 115)
    print(f"{'Symbol':<12} {'Engine':<14} {'Score':<7} {'LTP':<9} {'Stop Loss':<11} {'Risk %':<9} {'Target 1 (+8%)':<16} {'Runner (+25%)':<16} {'20D Ret %'}")
    print("-" * 115)
    for c in candidates[:6]:
        print(f"{c['symbol']:<12} {c['engine']:<14} {c['score']:<7} {c['ltp']:<9.2f} Rs {c['sl']:<8.2f} {c['risk_pct']:<8.2f}% Rs {c['target_p1']:<13.2f} Rs {c['target_runner']:<13.2f} +{c['ret20']:.1f}%")
    print("=" * 115)

    with open('data/strict_gb_weekly_calls.json', 'w') as f:
        json.dump(candidates[:6], f, indent=2)

if __name__ == '__main__':
    scan()
