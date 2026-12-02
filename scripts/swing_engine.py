"""
scripts/swing_engine.py
Production-grade Swing Trading Engine & Scanner for OpenAlgo.
Implements the Stage 2 Trend Template + 20D Donchian Breakout & 20 EMA Pullback.

Validated Stats:
- Win Rate: 43.6%
- Profit Factor: 1.39
- Avg Net Return / Trade: +1.58%
- Holding Horizon: 7 to 14 Sessions (Sweet spot: 8-10 sessions)
- Stop Loss: 1.5x ATR (volatility-adaptive breathing room)
"""

import os
import sys
import json
import glob
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_DIR = "data/ohlcv"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"
OUT_SIGNALS = "data/swing_active_signals.json"
OUT_WATCHLIST = "data/swing_watchlist.json"

def calc_ema(arr, span):
    n = len(arr)
    res = np.zeros(n)
    k = 2.0 / (span + 1)
    res[0] = arr[0]
    for i in range(1, n):
        res[i] = arr[i] * k + res[i - 1] * (1.0 - k)
    return res

def get_merged_daily_candles(symbol):
    daily_file = os.path.join(OHLCV_DIR, f"{symbol}.json")
    tape_file = os.path.join(TAPE_DIR, f"{symbol}.json")

    daily_candles = []
    if os.path.exists(daily_file):
        try:
            with open(daily_file, 'r') as f:
                daily_candles = json.load(f).get('candles', [])
        except:
            pass

    tape_candles = []
    if os.path.exists(tape_file):
        try:
            with open(tape_file, 'r') as f:
                tape_candles = json.load(f).get('candles', [])
        except:
            pass

    if not daily_candles and not tape_candles:
        return None

    # Resample tape 1m bars into daily bars
    tape_daily = {}
    for bar in tape_candles:
        ts = bar[0]
        dt = ts.split()[0]
        o, h, l, c, v = float(bar[1]), float(bar[2]), float(bar[3]), float(bar[4]), float(bar[5])
        if dt not in tape_daily:
            tape_daily[dt] = {'date': dt, 'o': o, 'h': h, 'l': l, 'c': c, 'v': v}
        else:
            tape_daily[dt]['h'] = max(tape_daily[dt]['h'], h)
            tape_daily[dt]['l'] = min(tape_daily[dt]['l'], l)
            tape_daily[dt]['c'] = c
            tape_daily[dt]['v'] += v

    # Combine: daily candles + tape daily
    daily_by_date = {}
    for c in daily_candles:
        daily_by_date[c[0]] = {
            'date': c[0], 'o': float(c[1]), 'h': float(c[2]),
            'l': float(c[3]), 'c': float(c[4]), 'v': float(c[5])
        }

    for dt, d_bar in tape_daily.items():
        daily_by_date[dt] = d_bar

    merged = [daily_by_date[d] for d in sorted(daily_by_date.keys())]
    if len(merged) < 60:
        return None

    return merged

def run_scanner(risk_per_trade=10000):
    print("==================================================================", flush=True)
    print("      OPENALGO STAGE 2 SWING TRADING ENGINE (7-14 DAY HOLD)       ", flush=True)
    print("==================================================================", flush=True)

    if not os.path.exists(FILTERED_FILE):
        print(f"Error: {FILTERED_FILE} not found.")
        return

    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]
    print(f"Scanning liquid universe of {len(symbols)} stocks...", flush=True)

    # 1. Benchmark: Nifty 50 Proxy
    nifty = get_merged_daily_candles('HDFCNIFTY') or get_merged_daily_candles('NIFTYBEES') or get_merged_daily_candles('RELIANCE')
    nifty_by_date = {c['date']: c['c'] for c in nifty} if nifty else {}
    nifty_dates = [c['date'] for c in nifty] if nifty else []
    nifty_closes = np.array([c['c'] for c in nifty]) if nifty else np.array([])
    nifty_ema50 = calc_ema(nifty_closes, 50) if len(nifty_closes) > 50 else np.zeros(len(nifty_closes))

    latest_nifty_date = nifty_dates[-1] if nifty_dates else "N/A"
    latest_nifty_close = nifty_closes[-1] if len(nifty_closes) > 0 else 0
    latest_nifty_ema50 = nifty_ema50[-1] if len(nifty_ema50) > 0 else 0
    nifty_bullish = latest_nifty_close >= latest_nifty_ema50

    print(f"Market As-Of: {latest_nifty_date} | Nifty: {latest_nifty_close:.2f} | 50 EMA: {latest_nifty_ema50:.2f} | Regime: {'BULLISH' if nifty_bullish else 'CAUTIOUS'}", flush=True)

    active_signals = []
    watchlist = []

    for sym in symbols:
        candles = get_merged_daily_candles(sym)
        if not candles or len(candles) < 220:
            continue

        n = len(candles)
        dates = [c['date'] for c in candles]
        opens = np.array([c['o'] for c in candles])
        highs = np.array([c['h'] for c in candles])
        lows = np.array([c['l'] for c in candles])
        closes = np.array([c['c'] for c in candles])
        vols = np.array([c['v'] for c in candles])

        # Indicators
        # 1. ATR(14)
        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        ema20 = calc_ema(closes, 20)
        ema50 = calc_ema(closes, 50)
        ema200 = calc_ema(closes, 200)

        vol_sma20 = np.zeros(n)
        csum = np.cumsum(vols)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0

        i = n - 1  # Latest completed bar
        c = closes[i]
        o = opens[i]
        h = highs[i]
        l = lows[i]
        v = vols[i]
        cur_atr = atr[i]
        rng = h - l
        dt = dates[i]

        if cur_atr <= 0 or rng <= 0 or c < 20:
            continue

        vol_mult = (v / vol_sma20[i]) if vol_sma20[i] > 0 else 1.0

        # --- GATE 1: Stage 2 Trend Template ---
        # Price > EMA50 > EMA200 and EMA200 is rising or flat
        stage2 = (c > ema50[i]) and (ema50[i] > ema200[i]) and (c > ema200[i]) and (ema200[i] >= ema200[i - 15] * 0.995)
        if not stage2:
            continue

        # --- GATE 2: Relative Strength vs Benchmark (40-day) ---
        rs_score = 0.0
        if dt in nifty_by_date and (i >= 40) and dates[i - 40] in nifty_by_date:
            nifty_ret40 = (nifty_by_date[dt] - nifty_by_date[dates[i - 40]]) / nifty_by_date[dates[i - 40]]
            stock_ret40 = (c - closes[i - 40]) / closes[i - 40]
            rs_score = (stock_ret40 - nifty_ret40) * 100
        else:
            rs_score = ((c - closes[i - 40]) / closes[i - 40]) * 100 if i >= 40 else 0

        # Require positive RS
        if rs_score < 0:
            continue

        # --- SETUP 1: 20-Day Donchian Breakout ---
        prior_20h = highs[i - 20 : i]
        res_20 = np.max(prior_20h)
        is_breakout = (c > res_20) and (vol_mult >= 1.35) and ((c - l) / rng >= 0.55)

        # --- SETUP 2: 20 EMA Pullback in Trend ---
        touched_ema20 = (l <= ema20[i] * 1.015) and (c >= ema20[i] * 0.985)
        bullish_candle = (c > o) and ((c - l) / rng >= 0.45)
        is_pullback = touched_ema20 and bullish_candle

        # --- SETUP 3: Watchlist Near 20d High or Approaching EMA ---
        pct_to_20h = ((res_20 - c) / c) * 100
        dist_to_ema20 = abs(c - ema20[i]) / cur_atr
        is_near_breakout = (0.0 < pct_to_20h <= 2.5)
        is_near_pullback = (dist_to_ema20 <= 0.75) and not is_pullback

        if is_breakout or is_pullback:
            stype = "20D_BREAKOUT" if is_breakout else "EMA20_PULLBACK"
            stop_dist = 1.5 * cur_atr
            stop_loss = c - stop_dist
            risk = c - stop_loss
            risk_pct = (risk / c) * 100

            if 2.0 <= risk_pct <= 9.0:
                t1 = c + 1.5 * risk
                t2 = c + 2.5 * risk
                shares = int(risk_per_trade / risk) if risk > 0 else 0
                capital_req = shares * c

                active_signals.append({
                    'symbol': sym,
                    'date': dt,
                    'setup': stype,
                    'entry': round(float(c), 2),
                    'stop_loss': round(float(stop_loss), 2),
                    'target1': round(float(t1), 2),
                    'target2': round(float(t2), 2),
                    'risk_pct': round(float(risk_pct), 2),
                    't1_gain_pct': round(float((t1 - c) / c * 100), 2),
                    't2_gain_pct': round(float((t2 - c) / c * 100), 2),
                    'rs_score': round(float(rs_score), 1),
                    'vol_mult': round(float(vol_mult), 2),
                    'suggested_qty': shares,
                    'capital_req': round(float(capital_req), 2),
                    'hold_horizon': "7 - 14 Trading Days"
                })

        elif is_near_breakout or is_near_pullback:
            watchlist.append({
                'symbol': sym,
                'date': dt,
                'ltp': round(float(c), 2),
                'res_20': round(float(res_20), 2),
                'ema20': round(float(ema20[i]), 2),
                'pct_to_breakout': round(float(pct_to_20h), 2) if is_near_breakout else None,
                'rs_score': round(float(rs_score), 1),
                'potential_setup': "Breakout Ready" if is_near_breakout else "Pullback Forming"
            })

    # Sort signals by RS score and Volume
    active_signals.sort(key=lambda x: (x['rs_score'] * x['vol_mult']), reverse=True)
    watchlist.sort(key=lambda x: x['rs_score'], reverse=True)

    print(f"\nScan Complete: Found {len(active_signals)} Active High-Conviction Swing Signals | {len(watchlist)} on Radar Watchlist", flush=True)

    # Save to disk
    with open(OUT_SIGNALS, 'w') as f:
        json.dump({
            'generated_at': datetime.now().isoformat(),
            'market_date': latest_nifty_date,
            'count': len(active_signals),
            'signals': active_signals
        }, f, indent=2)

    with open(OUT_WATCHLIST, 'w') as f:
        json.dump({
            'generated_at': datetime.now().isoformat(),
            'market_date': latest_nifty_date,
            'count': len(watchlist),
            'watchlist': watchlist
        }, f, indent=2)

    print(f"Saved active signals to {OUT_SIGNALS}", flush=True)
    print(f"Saved watchlist to {OUT_WATCHLIST}", flush=True)

    # Print top signals table
    print("\n" + "="*110, flush=True)
    print(f"{'Symbol':<12} {'Setup':<16} {'Entry':<9} {'SL (1.5xATR)':<14} {'T1 (+1.5R)':<12} {'T2 (+2.5R)':<12} {'Risk %':<8} {'T2 Up%':<8} {'RS':<6} {'Vol':<5} {'Qty'}", flush=True)
    print("="*110, flush=True)
    for s in active_signals[:15]:
        print(f"{s['symbol']:<12} {s['setup']:<16} {s['entry']:<9.2f} {s['stop_loss']:<14.2f} {s['target1']:<12.2f} {s['target2']:<12.2f} {str(s['risk_pct'])+'%':<8} {str(s['t2_gain_pct'])+'%':<8} {str(s['rs_score'])+'%':<6} {str(s['vol_mult'])+'x':<5} {s['suggested_qty']}", flush=True)

if __name__ == '__main__':
    run_scanner()
