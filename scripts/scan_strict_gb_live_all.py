"""
scripts/scan_strict_gb_live_all.py
Scan ALL 1,006 STOCKS in the universe for ACTIVE Strict 'GB' Setups
Target: 4 to 5 high-conviction weekly calls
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

def scan_strict_all():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # NIFTY tape check
    with open(f"{TAPE_DIR}/NIFTYBEES.json") as f:
        n_tape = json.load(f)['candles']
    df_n = pd.DataFrame(n_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    n_ltp = float(df_n.iloc[-1]['c'])
    n_c = pd.to_numeric(df_n['c'], errors='coerce')
    n_ema = n_c.ewm(span=200).mean().iloc[-1]
    nifty_bull = n_ltp > n_ema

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

        closes = np.array([float(c[4]) for c in c_3y])
        highs = np.array([float(c[2]) for c in c_3y])
        lows = np.array([float(c[3]) for c in c_3y])
        opens = np.array([float(c[1]) for c in c_3y])
        volumes = np.array([float(c[5]) for c in c_3y])

        ltp = float(c_tape[-1][4])

        # Technicals
        ema20 = pd.Series(closes).ewm(span=20).mean().iloc[-1]
        ema50 = pd.Series(closes).ewm(span=50).mean().iloc[-1]
        ema200 = pd.Series(closes).ewm(span=200).mean().iloc[-1]
        rsi14 = calculate_rsi(closes, period=14)[-1]

        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().iloc[-1]

        plus_di, minus_di, adx14 = calculate_dmi_adx(highs, lows, closes, length=14)
        adx_val = adx14[-1]

        avgVol = pd.Series(volumes).rolling(20).mean().iloc[-1]
        volRatio = volumes[-1] / (avgVol + 1e-9)

        support30 = np.min(lows[-30:])
        resistance30 = np.max(highs[-30:])

        # Weekly check
        df_sym = pd.DataFrame({'date': pd.to_datetime([c[0] for c in c_3y]), 'c': closes})
        df_sym.set_index('date', inplace=True)
        w_df = df_sym.resample('W-FRI').agg({'c': 'last'}).dropna()
        w_ema20 = w_df['c'].ewm(span=20).mean().iloc[-1]
        w_rsi = calculate_rsi(w_df['c'].values, 14)[-1]
        weeklyBull = (ltp > w_ema20) and (w_rsi > 50)

        bullishAlign = (ema20 > ema50) and (ema50 > ema200)
        strongTrend = (ltp > ema50) and bullishAlign
        nearSupp = abs(ltp - support30) < (atr14 * 1.5)

        # 5 Engines Calculation
        bScore = (4 if ltp > resistance30 * 1.001 else 0) + (3 if volRatio >= 1.5 else 0) + (2 if adx_val >= 20 else 0) + (2 if (rsi14 > 55 and rsi14 < 80) else 0) + (1 if bullishAlign else 0)
        tScore = (2 if ltp > ema20 else 0) + (2 if ema20 > ema50 else 0) + (2 if ema50 > ema200 else 0) + (2 if (rsi14 > 55 and rsi14 < 75) else 0) + (1 if adx_val > 20 else 0) + (1 if bullishAlign else 0) + (1 if (ltp > w_ema20) else 0)
        dryVol = (volumes[-1] < volumes[-2]) and (volumes[-2] < volumes[-3])
        pScore = (2 if ltp > ema50 else 0) + (2 if ltp < ema20 else 0) + (2 if strongTrend else 0) + (2 if (rsi14 > 45 and rsi14 < 65) else 0) + (2 if dryVol else 0)
        rScore = (2 if ltp > ema200 * 0.90 else 0) + (3 if nearSupp else 0) + (3 if rsi14 < 35 else (1 if rsi14 < 45 else 0)) + (3 if volRatio > 1.5 else (1 if volRatio > 1.2 else 0))
        baseRange = ((np.max(highs[-20:]) - np.min(lows[-20:])) / np.min(lows[-20:])) * 100
        tightBase = baseRange < 10
        aScore = (3 if tightBase else 0) + (2 if ltp > ema200 else 0) + (2 if weeklyBull else 0) + (1 if volRatio < 1 else 0)

        engineRate = max(bScore, tScore, pScore, rScore, aScore)
        engineName = "BREAKOUT" if engineRate == bScore else ("TREND" if engineRate == tScore else ("PULLBACK" if engineRate == pScore else ("SUPPORT" if engineRate == rScore else "ACCUMULATION")))

        # Trap Check
        is_trap = (rsi14 > 78) or (ltp > ema20 * 1.08) or (volRatio < 0.9) or (adx_val < 18)
        if is_trap:
            continue

        # Relative Strength
        stock_ret_20 = ((ltp - closes[-20]) / closes[-20]) * 100
        relativeStrength = stock_ret_20 - 1.5  # Approx Nifty benchmark return

        # Strict Filters: engineRate >= 8, volRatio >= 1.2, RS >= 3.5%, weeklyBull
        if engineRate >= 8 and volRatio >= 1.2 and relativeStrength >= 3.5 and weeklyBull:
            sl_price = round(np.min(lows[-3:]) * 0.995, 2)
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
                    'rs': round(relativeStrength, 1),
                    'rsi': round(rsi14, 1)
                })

    candidates.sort(key=lambda x: (x['score'], x['rs']), reverse=True)

    print("=" * 115)
    print(f"      STRICT 'GB ULTRA' LIVE SCAN ACROSS ALL 1,006 STOCKS (FOUND {len(candidates)} CALLS)      ")
    print("=" * 115)
    print(f"{'Symbol':<12} {'Engine':<14} {'Score':<7} {'LTP':<9} {'Stop Loss':<11} {'Risk %':<9} {'Target 1 (+8%)':<16} {'Runner (+25%)':<16} {'Vol':<6} {'RS %'}")
    print("-" * 115)
    for c in candidates[:10]:
        print(f"{c['symbol']:<12} {c['engine']:<14} {c['score']:<7} {c['ltp']:<9.2f} Rs {c['sl']:<8.2f} {c['risk_pct']:<8.2f}% Rs {c['target_p1']:<13.2f} Rs {c['target_runner']:<13.2f} {c['volRatio']:<5.1f}x +{c['rs']:.1f}%")
    print("=" * 115)

    with open('data/strict_gb_top_calls.json', 'w') as f:
        json.dump(candidates[:10], f, indent=2)

if __name__ == '__main__':
    scan_strict_all()
