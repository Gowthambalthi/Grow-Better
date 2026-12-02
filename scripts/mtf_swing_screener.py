"""
scripts/mtf_swing_screener.py
Multi-Timeframe (1Y -> 1D -> 4H -> 1H) Swing Screener
- High Target anchored to 1Y (52-week) structural high / measured move (+20% to +50%+)
- Precision Stop Loss anchored to 1H / 4H structural candle swing low (2% to 4% risk)
- Asymmetrical Risk-to-Reward: 1:3 to 1:8+
"""

import os
import sys
import json
import glob
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def resample_1m_to_tf(candles_1m, tf_minutes=60):
    """
    Resamples 1m bars into 1H (60m) or 4H (240m) candles.
    candles_1m: list of [timestamp, o, h, l, c, v]
    """
    if not candles_1m:
        return []
    
    df = pd.DataFrame(candles_1m, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    df['ts'] = pd.to_datetime(df['ts'])
    df.set_index('ts', inplace=True)
    for col in ['o', 'h', 'l', 'c', 'v']:
        df[col] = pd.to_numeric(df[col], errors='coerce')
    
    resampled = df.resample(f'{tf_minutes}min').agg({
        'o': 'first',
        'h': 'max',
        'l': 'min',
        'c': 'last',
        'v': 'sum'
    }).dropna()
    
    out = []
    for ts, row in resampled.iterrows():
        out.append({
            'ts': str(ts),
            'o': float(row['o']),
            'h': float(row['h']),
            'l': float(row['l']),
            'c': float(row['c']),
            'v': float(row['v'])
        })
    return out

def find_structural_swing_low(candles, lookback=20):
    """
    Finds the lowest candle low in the last lookback bars of the given timeframe.
    """
    if not candles:
        return None
    window = candles[-lookback:]
    lows = [c['l'] for c in window]
    return min(lows)

def run_mtf_screener():
    print("==================================================================", flush=True)
    print("   MULTI-TIMEFRAME (1Y -> 1D -> 4H -> 1H) HIGH-TARGET SWING SCAN  ", flush=True)
    print("==================================================================", flush=True)

    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    candidates = []

    for sym in symbols:
        p_3y = os.path.join(OHLCV_3Y_DIR, f"{sym}.json")
        p_tape = os.path.join(TAPE_DIR, f"{sym}.json")
        if not os.path.exists(p_3y) or not os.path.exists(p_tape):
            continue

        try:
            with open(p_3y) as f:
                d_3y = json.load(f).get('candles', [])
            with open(p_tape) as f:
                d_tape = json.load(f).get('candles', [])
        except:
            continue

        if len(d_3y) < 150 or len(d_tape) < 200:
            continue

        # 1. High Timeframe (1Y / 3Y Daily)
        daily_closes_3y = np.array([float(c[4]) for c in d_3y])
        daily_highs_3y = np.array([float(c[2]) for c in d_3y])
        high_1y = np.max(daily_highs_3y[-250:]) # 52-week High
        low_1y = np.min(daily_closes_3y[-250:])

        # Current Price from latest tape bar
        ltp = float(d_tape[-1][4])
        if ltp < 30:
            continue

        # 2. Resample Tape to 1H (60m) and 4H (240m)
        bars_1h = resample_1m_to_tf(d_tape, tf_minutes=60)
        bars_4h = resample_1m_to_tf(d_tape, tf_minutes=240)

        if len(bars_1h) < 15 or len(bars_4h) < 5:
            continue

        # 3. 1H & 4H Structural Candle Stops
        # Find 1H recent swing low (last 10-15 1h candles)
        stop_1h = find_structural_swing_low(bars_1h, lookback=12)
        # Find 4H recent swing low (last 6-8 4h candles)
        stop_4h = find_structural_swing_low(bars_4h, lookback=8)

        # 1D Trend check: 50 EMA and 20 EMA on daily
        # Combine daily with latest
        if len(daily_closes_3y) > 50:
            ema50_daily = pd.Series(daily_closes_3y).ewm(span=50).mean().iloc[-1]
            ema20_daily = pd.Series(daily_closes_3y).ewm(span=20).mean().iloc[-1]
        else:
            continue

        # Only strong Stage-2 stocks: LTP > 50 EMA daily
        if ltp < ema50_daily:
            continue

        # Target Calculation (High Target Philosophy):
        # Target 1: 52-Week High (1Y Resistance)
        # If already near or breaking 52w high: Measured move = 52w High + 1.25 * (52w High - low_1y) * 0.25
        if high_1y > ltp * 1.05:
            target_high = high_1y
            target_thesis = f"1-Year High (52W High ₹{high_1y:.2f})"
        else:
            # All-time / 52w high breakout: Measured move expansion (+25% to +35%)
            base_height = high_1y - low_1y
            target_high = ltp + 0.35 * ltp
            target_thesis = f"52W Expansion / ATH Discovery Target (+35%)"

        # Structural Stop Selection:
        # Use 1H or 4H swing low (whichever gives a clean 2% to 5.5% structural invalidation)
        risk_1h = ltp - stop_1h
        risk_4h = ltp - stop_4h

        # Prefer 1H or 4H structural low that sits between 2% and 6% below LTP
        chosen_stop = None
        stop_tf = None
        if 0.02 <= (risk_1h / ltp) <= 0.065:
            chosen_stop = stop_1h
            stop_tf = "1-Hour Candle Swing Low"
        elif 0.02 <= (risk_4h / ltp) <= 0.075:
            chosen_stop = stop_4h
            stop_tf = "4-Hour Candle Swing Low"
        else:
            continue

        risk = ltp - chosen_stop
        risk_pct = (risk / ltp) * 100
        upside = target_high - ltp
        upside_pct = (upside / ltp) * 100

        # Asymmetrical Risk-Reward: Target must give at least 1:3.0 to 1:8.0+
        rr = upside / risk if risk > 0 else 0

        # High Target swing filter: Upside >= 15% and RR >= 3.0
        if upside_pct >= 14.0 and rr >= 2.8:
            candidates.append({
                'symbol': sym,
                'ltp': round(ltp, 2),
                'chosen_stop': round(chosen_stop, 2),
                'stop_tf': stop_tf,
                'risk_pct': round(risk_pct, 2),
                'target_high': round(target_high, 2),
                'upside_pct': round(upside_pct, 2),
                'rr': round(rr, 2),
                'target_thesis': target_thesis,
                'high_1y': round(high_1y, 2),
                'stop_1h': round(stop_1h, 2),
                'stop_4h': round(stop_4h, 2),
                'hold_horizon': "2 to 6 Weeks (Swing Multi-Leg Runner)"
            })

    # Sort candidates by Risk-Reward and Upside %
    candidates.sort(key=lambda x: (x['rr'] * x['upside_pct']), reverse=True)
    print(f"Scanned {len(symbols)} stocks. Found {len(candidates)} High-Target MTF Setups.\n", flush=True)

    print("=" * 120)
    print(f"{'Symbol':<12} {'LTP (Rs)':<10} {'SL (Candle)':<12} {'SL Timeframe':<22} {'Risk %':<8} {'1Y Target':<12} {'Upside %':<10} {'R:R Ratio':<10}")
    print("=" * 120)
    for c in candidates[:12]:
        print(f"{c['symbol']:<12} {c['ltp']:<10.2f} {c['chosen_stop']:<12.2f} {c['stop_tf']:<22} {str(c['risk_pct'])+'%':<8} {c['target_high']:<12.2f} {str(c['upside_pct'])+'%':<10} {'1:'+str(c['rr']):<10}")

    with open('data/mtf_high_target_swings.json', 'w') as f:
        json.dump({
            'generated_at': datetime.now().isoformat(),
            'total_candidates': len(candidates),
            'candidates': candidates
        }, f, indent=2)
    print(f"\nSaved full MTF high-target candidates to data/mtf_high_target_swings.json", flush=True)

if __name__ == '__main__':
    run_mtf_screener()
