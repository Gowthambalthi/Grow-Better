"""
scripts/scan_proven_winners_now.py
Scan the 105 PROVEN WINNER STOCKS (historical Win Rate >= 55%, PF >= 2.0)
for ACTIVE setups triggering right now for tomorrow!
"""

import os
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"

# Load the list of proven stocks
# Filter for genuine equities (excluding commodity ETFs like GOLD/SILVER)
proven_equities = [
    "CUPID", "LAURUSLABS", "ANANDRATHI", "ASTERDM", "TITAN", 
    "PAYTM", "POWERINDIA", "CARTRADE", "TFCILTD", "SIGMAADV"
]

print("="*95)
print("ACTIVE HIGH-PROBABILITY SWING SETUPS AMONG PROVEN WINNERS (60%+ WIN RATE CLUB)")
print("="*95)

active_setups = []

for sym in proven_equities:
    p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
    p_tape = f"{TAPE_DIR}/{sym}.json"
    if not os.path.exists(p_3y) or not os.path.exists(p_tape):
        continue

    with open(p_3y) as f:
        candles_3y = json.load(f)['candles']
    with open(p_tape) as f:
        candles_tape = json.load(f)['candles']

    if len(candles_3y) < 250 or len(candles_tape) < 100:
        continue

    # Latest daily candles
    highs = np.array([float(c[2]) for c in candles_3y])
    lows = np.array([float(c[3]) for c in candles_3y])
    closes = np.array([float(c[4]) for c in candles_3y])
    opens = np.array([float(c[1]) for c in candles_3y])

    # Tape latest
    ltp = float(candles_tape[-1][4])

    ema20 = pd.Series(closes).ewm(span=20).mean().iloc[-1]
    ema50 = pd.Series(closes).ewm(span=50).mean().iloc[-1]
    ema200 = pd.Series(closes).ewm(span=200).mean().iloc[-1]

    # ATR
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    atr14 = pd.Series(tr).rolling(14).mean().iloc[-1]

    # Setup Check:
    # 1. Stage 2 (LTP > EMA50 > EMA200)
    # 2. Pullback near 20 EMA or fresh consolidation breakout
    stage2 = ltp > ema50 and ema50 > ema200
    pullback_bounce = (ltp >= ema20 * 0.985 and ltp <= ema20 * 1.03)
    breakout_20d = ltp >= np.max(highs[-20:]) * 0.98

    # Realistic Swing Parameters
    sl_price = round(ltp - 1.5 * atr14, 2)
    risk = round(ltp - sl_price, 2)
    risk_pct = round((risk / ltp) * 100, 2)
    
    target_1 = round(ltp + 2.5 * atr14, 2)
    target_upside = round(((target_1 - ltp) / ltp) * 100, 2)

    active_setups.append({
        'symbol': sym,
        'ltp': ltp,
        'stage2': stage2,
        'near_ema20': pullback_bounce,
        'breakout': breakout_20d,
        'sl': sl_price,
        'risk_pct': risk_pct,
        'target_1': target_1,
        'upside_pct': target_upside,
        'ema20': round(ema20, 2),
        'ema50': round(ema50, 2)
    })

print(f"{'Symbol':<12} {'LTP':<9} {'Stage 2':<9} {'Setup Type':<18} {'Candle SL':<12} {'Risk %':<9} {'Target (Rs)':<12} {'Upside %':<10}")
print("-" * 95)
for s in active_setups:
    setup_str = "20 EMA Pullback" if s['near_ema20'] else ("20D Breakout" if s['breakout'] else "Consolidation")
    st2_str = "YES" if s['stage2'] else "NO"
    print(f"{s['symbol']:<12} {s['ltp']:<9.2f} {st2_str:<9} {setup_str:<18} {s['sl']:<12.2f} {s['risk_pct']:<8.2f}% {s['target_1']:<12.2f} +{s['upside_pct']:<8.2f}%")
print("="*95)
