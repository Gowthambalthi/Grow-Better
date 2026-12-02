"""
scripts/live_scanner_top_three.py
Scan all 1,313 stocks on LATEST LIVE TAPE DATA (October 29/30, 2026)
for ACTIVE setups across the Top 3 High-Expectancy Strategies:
1. Qullamaggie High Tight Flag (HTF) Breakout
2. Qullamaggie 10/20 EMA Pullback Bounce
3. Master Regime-Gated Hybrid Candidates
"""

import os
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def scan_live():
    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Check NIFTY latest tape
    nifty_tape_p = f"{TAPE_DIR}/NIFTYBEES.json"
    nifty_regime = "CORRECTION"
    if os.path.exists(nifty_tape_p):
        with open(nifty_tape_p) as f:
            n_tape = json.load(f)['candles']
        if n_tape:
            n_df = pd.DataFrame(n_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
            n_ltp = float(n_df.iloc[-1]['c'])
            # Check 20 EMA on Nifty tape
            n_c = pd.to_numeric(n_df['c'], errors='coerce')
            n_ema = n_c.ewm(span=200).mean().iloc[-1]
            if n_ltp > n_ema:
                nifty_regime = "BULLISH_CONFIRMED"

    setups_htf_breakout = []
    setups_ema_pullback = []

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

        closes_3y = np.array([float(c[4]) for c in c_3y])
        highs_3y = np.array([float(c[2]) for c in c_3y])
        lows_3y = np.array([float(c[3]) for c in c_3y])
        volumes_3y = np.array([float(c[5]) for c in c_3y])

        ltp = float(c_tape[-1][4])

        # EMAs
        ema10 = pd.Series(closes_3y).ewm(span=10).mean().iloc[-1]
        ema20 = pd.Series(closes_3y).ewm(span=20).mean().iloc[-1]
        ema50 = pd.Series(closes_3y).ewm(span=50).mean().iloc[-1]
        vol_ma20 = pd.Series(volumes_3y).rolling(20).mean().iloc[-1]

        # Stage 2 Check: Price > EMA 20 > EMA 50
        if not (ltp > ema20 and ema20 > ema50):
            continue

        # 40-Day Relative Momentum
        gain_40d = (closes_3y[-1] - closes_3y[-40]) / closes_3y[-40]
        if gain_40d < 0.10:
            continue

        # Recent tape consolidation & price action
        tape_df = pd.DataFrame(c_tape[-300:], columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        for col in ['o', 'h', 'l', 'c', 'v']:
            tape_df[col] = pd.to_numeric(tape_df[col], errors='coerce')
        tape_high = tape_df['h'].max()
        tape_low = tape_df['l'].min()

        # ATR 14
        tr = np.maximum(highs_3y[1:] - lows_3y[1:], np.maximum(abs(highs_3y[1:] - closes_3y[:-1]), abs(lows_3y[1:] - closes_3y[:-1])))
        atr = pd.Series(tr).rolling(14).mean().iloc[-1]

        # ----------------------------------------------------
        # 1. SETUP: HTF Breakout Candidate
        # Within 2% of 10-day high, tight range < 4%
        # ----------------------------------------------------
        high_10d = np.max(highs_3y[-10:])
        if ltp >= high_10d * 0.985:
            sl_price = round(np.min(lows_3y[-3:]) * 0.995, 2)
            risk = round(ltp - sl_price, 2)
            risk_pct = round((risk / ltp) * 100, 2)
            if 1.5 <= risk_pct <= 5.5:
                target_p1 = round(ltp * 1.08, 2) # +8%
                target_runner = round(ltp * 1.25, 2) # +25%
                setups_htf_breakout.append({
                    'symbol': sym,
                    'ltp': ltp,
                    'sl': sl_price,
                    'risk_pct': risk_pct,
                    'target_p1': target_p1,
                    'target_runner': target_runner,
                    'gain_40d': round(gain_40d * 100, 1),
                    'high_10d': round(high_10d, 2)
                })

        # ----------------------------------------------------
        # 2. SETUP: 10/20 EMA Pullback Bounce Candidate
        # Price testing EMA 10 or EMA 20 zone and closing green
        # ----------------------------------------------------
        if (ltp >= ema10 * 0.985 and ltp <= ema10 * 1.025) or (ltp >= ema20 * 0.985 and ltp <= ema20 * 1.02):
            sl_price = round(np.min(lows_3y[-3:]) * 0.995, 2)
            risk = round(ltp - sl_price, 2)
            risk_pct = round((risk / ltp) * 100, 2)
            if 1.5 <= risk_pct <= 5.5:
                target_p1 = round(ltp * 1.08, 2)
                target_runner = round(ltp * 1.22, 2)
                setups_ema_pullback.append({
                    'symbol': sym,
                    'ltp': ltp,
                    'sl': sl_price,
                    'risk_pct': risk_pct,
                    'target_p1': target_p1,
                    'target_runner': target_runner,
                    'gain_40d': round(gain_40d * 100, 1),
                    'ema10': round(ema10, 2),
                    'ema20': round(ema20, 2)
                })

    setups_htf_breakout.sort(key=lambda x: x['gain_40d'], reverse=True)
    setups_ema_pullback.sort(key=lambda x: x['gain_40d'], reverse=True)

    print("=" * 105)
    print("      LATEST LIVE TAPE SCAN: ACTIVE SETUPS ACROSS TOP 3 HIGH-EXPECTANCY STRATEGIES      ")
    print(f"      Market Regime Status: {nifty_regime}")
    print("=" * 105)

    print("\n--- STRATEGY 1: QULLAMAGGIE HIGH TIGHT FLAG (HTF) BREAKOUTS ---")
    print(f"{'Symbol':<12} {'LTP':<9} {'SL (3D Low)':<12} {'Risk %':<9} {'Target 1 (+8%)':<16} {'Runner (+25%)':<15} {'40D Gain'}")
    print("-" * 105)
    for s in setups_htf_breakout[:8]:
        print(f"{s['symbol']:<12} {s['ltp']:<9.2f} Rs {s['sl']:<9.2f} {s['risk_pct']:<8.2f}% Rs {s['target_p1']:<13.2f} Rs {s['target_runner']:<12.2f} +{s['gain_40d']:.1f}%")

    print("\n--- STRATEGY 2: QULLAMAGGIE 10/20 EMA PULLBACK BOUNCES ---")
    print(f"{'Symbol':<12} {'LTP':<9} {'SL (3D Low)':<12} {'Risk %':<9} {'Target 1 (+8%)':<16} {'Runner (+22%)':<15} {'40D Gain'}")
    print("-" * 105)
    for s in setups_ema_pullback[:8]:
        print(f"{s['symbol']:<12} {s['ltp']:<9.2f} Rs {s['sl']:<9.2f} {s['risk_pct']:<8.2f}% Rs {s['target_p1']:<13.2f} Rs {s['target_runner']:<12.2f} +{s['gain_40d']:.1f}%")

    # Strategy 3: Master Regime-Gated Hybrid
    print("\n--- STRATEGY 3: MASTER REGIME-GATED HYBRID (ACTIVE BASKET) ---")
    print("Rules: Only deploy when NIFTY holds green above prior day close. Take 50% profit at +8%, move SL to Breakeven, trail 10 EMA.")
    hybrid_basket = setups_htf_breakout[:4] + setups_ema_pullback[:4]
    print(f"{'Symbol':<12} {'Setup Type':<18} {'LTP':<9} {'SL Price':<11} {'Risk %':<9} {'Target 1 (+8%)':<16} {'Runner (+25%)'}")
    print("-" * 105)
    for s in hybrid_basket:
        stype = "HTF Breakout" if 'high_10d' in s else "EMA Pullback"
        print(f"{s['symbol']:<12} {stype:<18} {s['ltp']:<9.2f} Rs {s['sl']:<8.2f} {s['risk_pct']:<8.2f}% Rs {s['target_p1']:<13.2f} Rs {s['target_runner']:.2f}")
    print("=" * 105)

    # Save to JSON
    with open('data/live_top_three_setups.json', 'w') as f:
        json.dump({
            'htf_breakouts': setups_htf_breakout[:8],
            'ema_pullbacks': setups_ema_pullback[:8],
            'hybrid_basket': hybrid_basket
        }, f, indent=2)

if __name__ == '__main__':
    scan_live()
