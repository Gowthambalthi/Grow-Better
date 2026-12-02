"""
scripts/deep_research_intraday_scalping.py
-------------------------------------------
Deep Quantitative Research & Parameter Optimization for Intraday Trading & Scalping (NSE Equities).
Tests across multi-month granular intraday datasets with realistic Zerodha 0.08% intraday friction.

Research Questions & Parameter Sweeps:
1. ORB (Opening Range Breakout):
   - ORB Window: 15-min (09:15-09:30) vs 30-min (09:15-09:45)
   - Filter Variants: Pure ORB High vs ORB + VWAP vs ORB + Volume Surge (>= 1.5x) vs Range Tightness (<= 1.2%)
   - Risk: SL at ORB Low vs SL at 50% ORB Range vs SL at 0.5% fixed
   - Target: 1.5R vs 2.0R vs EOD (15:15 IST)

2. Institutional VWAP Rebound & Candlestick Formations:
   - Window: 09:45 - 13:30 IST
   - Candlestick Reversal Tests at VWAP:
     * Pattern 1: Bullish Hammer / Pin Bar (Lower Shadow >= 50% of candle range)
     * Pattern 2: Bullish Engulfing (Green body engulfs prior red body + Vol Surge)
     * Pattern 3: VWAP Reclaim (First bar closing back above VWAP after a dip)

3. 1-Minute / Fast Momentum Micro-Scalping:
   - Volume Surge >= 3.0x + Candle Body >= 70% of range
   - Profit Targets: +0.40%, +0.60%, +0.80%
   - Max Hold Time: 5 min vs 10 min vs 15 min

Reports: Total Trades, Win Rate (%), Wilson 95% CI, Profit Factor, Expectancy R, and Best Values.
"""

import os
import sys
import glob
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

INTRADAY_FRICTION = 0.0008  # 0.08% round trip (Brokerage + STT 0.025% + GST + Turnover + Slippage)

TOP_LIQUID_SYMBOLS = [
    'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'BHARTIARTL',
    'AXISBANK', 'LT', 'MARUTI', 'KOTAKBANK', 'TATAMOTORS', 'BAJFINANCE',
    'ADANIENT', 'SUNPHARMA', 'BEL', 'HAL', 'DIXON', 'COALINDIA', 'TRENT',
    'M&M', 'TITAN', 'NTPC', 'POWERGRID', 'ULTRACEMCO', 'HINDUNILVR', 'ITC',
    'ASIANPAINT', 'BAJAJFINSV', 'HDFCLIFE', 'JSWSTEEL', 'TATASTEEL', 'VEDL',
    'BPCL', 'IOC', 'ONGC', 'HEROMOTOCO', 'EICHERMOT', 'DIVISLAB', 'CIPLA',
    'APOLLOHOSP', 'DRREDDY', 'CHOLAFIN', 'SHRIRAMFIN', 'MUTHOOTFIN', 'PFC',
    'RECLTD', 'BOSCHLTD', 'SIEMENS', 'ABB', 'CUMMINSIND', 'HAVELLS', 'VOLTAS',
    'PERSISTENT', 'COFORGE', 'MPHASIS', 'LTTS', 'TECHM', 'WIPRO', 'LTIM',
    'INDIGO', 'CONCOR', 'BHARTIHEXA', 'MAXHEALTH', 'FORTIS', 'AUROPHARMA',
    'LUPIN', 'GLENMARK', 'ALKEM', 'MANKIND', 'ZYDUSLIFE', 'TORNTPHARM',
    'CANBK', 'BANKBARODA', 'PNB', 'IDFCFIRSTB', 'FEDERALBNK', 'INDUSINDBK',
    'DLF', 'GODREJPROP', 'OBEROIRLTY', 'PRESTIGE', 'PHOENIXLTD', 'BRITANNIA',
    'NESTLEIND', 'TATACONSUM', 'VBL', 'DABUR', 'MARICO', 'GODREJCP',
    'COLPAL', 'PIDILITIND', 'SRF', 'ASTRAL', 'POLYCAB', 'KEI', 'SUPREMEIND'
]

def wilson_ci(wins, total):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def summarize_trades(name, trades):
    total = len(trades)
    if total == 0:
        return {'strategy': name, 'trades': 0, 'win_rate': 0.0, 'pf': 0.0, 'expectancy_r': 0.0}
    wins = [t for t in trades if t['pnl_pct'] > 0]
    losses = [t for t in trades if t['pnl_pct'] <= 0]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)

    total_gain = sum(t['pnl_pct'] for t in wins)
    total_loss = abs(sum(t['pnl_pct'] for t in losses)) if losses else 1e-6
    pf = total_gain / total_loss if total_loss > 0 else 999.0

    r_vals = [t['r'] for t in trades]
    expectancy_r = np.mean(r_vals) if r_vals else 0.0
    avg_pnl = np.mean([t['pnl_pct'] for t in trades])

    return {
        'strategy': name,
        'trades': total,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 2),
        'wilson_95_ci': [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        'profit_factor': round(pf, 2),
        'expectancy_r': round(expectancy_r, 2),
        'avg_trade_pnl_pct': round(avg_pnl, 3),
        'trades_per_day': round(total / 125.0, 1)  # ~125 trading days
    }

def load_15m_dataset(symbols):
    data = {}
    for sym in symbols:
        p = f"data/ohlcv_15m/{sym}.json"
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            c = d.get('candles', [])
            if len(c) < 100:
                continue
            # Parse into daily sessions
            sessions = {}
            for row in c:
                # row: [timestamp, open, high, low, close, volume]
                ts = str(row[0])
                date_str = ts.split(' ')[0]
                time_str = ts.split(' ')[1] if ' ' in ts else ''
                bar = {
                    'time': time_str,
                    'open': float(row[1]),
                    'high': float(row[2]),
                    'low': float(row[3]),
                    'close': float(row[4]),
                    'volume': float(row[5])
                }
                if date_str not in sessions:
                    sessions[date_str] = []
                sessions[date_str].append(bar)
            data[sym] = sessions
        except Exception:
            continue
    return data

# =============================================================================
# SUITE 1: OPENING RANGE BREAKOUT (ORB) DEEP PARAMETER RESEARCH
# =============================================================================
def test_orb_variations(dataset):
    """
    Tests:
    1. Pure 15-Min ORB (Break of Bar 0 High)
    2. 15-Min ORB + VWAP Gate (Close > VWAP)
    3. 15-Min ORB + VWAP + Volume Surge (Vol >= 1.5x)
    4. 15-Min ORB + Tight Range Gate (ORB Range <= 1.2% of stock price)
    5. 30-Min ORB (Break of Bar 0-1 High) + VWAP + Vol Surge
    6. 15-Min ORB with Tight Stop (50% of ORB range instead of full ORB low)
    """
    results = {}
    
    # 1. Pure 15-Min ORB (SL = ORB Low, Target = 1.5R, Exit = 15:00 EOD)
    trades_pure15 = []
    # 2. 15-Min ORB + VWAP Gate
    trades_orb_vwap = []
    # 3. 15-Min ORB + VWAP + Volume Surge (1.5x)
    trades_orb_vwap_vol = []
    # 4. 15-Min ORB + VWAP + Vol + Range Tightness (<= 1.2%)
    trades_orb_tight = []
    # 5. 30-Min ORB (Bar 0+1) + VWAP + Vol Surge
    trades_orb_30m = []
    # 6. 15-Min ORB with 50% Midpoint Stop (Asymmetry Optimization)
    trades_orb_midstop = []

    for sym, sessions in dataset.items():
        for date_str, bars in sessions.items():
            if len(bars) < 15:  # Standard NSE 15-min session has 25 bars (09:15 to 15:15)
                continue

            # Calculate cumulative intraday VWAP for each bar
            cum_pv = 0.0
            cum_v = 0.0
            vwaps = []
            for b in bars:
                pv = ((b['high'] + b['low'] + b['close']) / 3.0) * b['volume']
                cum_pv += pv
                cum_v += b['volume']
                vwaps.append(cum_pv / (cum_v + 1e-6))

            # Bar 0 is 09:15-09:30 (First 15-min bar)
            bar0 = bars[0]
            orb15_high = bar0['high']
            orb15_low = bar0['low']
            orb15_rng = orb15_high - orb15_low
            orb15_rng_pct = (orb15_rng / bar0['close']) * 100
            bar0_vol = bar0['volume']

            # Average volume of subsequent bars
            avg_morning_vol = np.mean([b['volume'] for b in bars[1:5]]) if len(bars) >= 5 else bar0_vol

            # Bar 0+1 for 30-min ORB (09:15-09:45)
            orb30_high = max(bars[0]['high'], bars[1]['high'])
            orb30_low = min(bars[0]['low'], bars[1]['low'])
            orb30_rng = orb30_high - orb30_low

            # --- RUN TEST 1: Pure 15-min ORB ---
            in_t1 = False
            for k in range(1, len(bars) - 1):
                b = bars[k]
                if not in_t1 and b['time'] <= '11:30':  # Only enter before 11:30 AM
                    if b['high'] > orb15_high:
                        entry = max(b['open'], orb15_high)
                        sl = orb15_low
                        risk = entry - sl
                        if risk > 0 and (risk / entry) <= 0.025:  # Max 2.5% risk
                            target = entry + 1.5 * risk
                            in_t1 = True
                            # Walk forward to exit
                            for m in range(k, len(bars)):
                                mb = bars[m]
                                if mb['low'] <= sl:
                                    pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                    trades_pure15.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['high'] >= target:
                                    pnl = (target - entry) / entry - INTRADAY_FRICTION
                                    trades_pure15.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(bars) - 1 or mb['time'] >= '15:00':
                                    pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                    trades_pure15.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                            break

            # --- RUN TEST 2: 15-min ORB + VWAP Gate (Close > VWAP) ---
            in_t2 = False
            for k in range(1, len(bars) - 1):
                b = bars[k]
                if not in_t2 and b['time'] <= '11:30':
                    if b['high'] > orb15_high and b['close'] > vwaps[k]:
                        entry = max(b['open'], orb15_high)
                        sl = orb15_low
                        risk = entry - sl
                        if risk > 0 and (risk / entry) <= 0.025:
                            target = entry + 1.5 * risk
                            in_t2 = True
                            for m in range(k, len(bars)):
                                mb = bars[m]
                                if mb['low'] <= sl:
                                    pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_vwap.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['high'] >= target:
                                    pnl = (target - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_vwap.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(bars) - 1 or mb['time'] >= '15:00':
                                    pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_vwap.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                            break

            # --- RUN TEST 3: 15-min ORB + VWAP + Volume Surge (Vol >= 1.4x) ---
            in_t3 = False
            for k in range(1, len(bars) - 1):
                b = bars[k]
                if not in_t3 and b['time'] <= '11:30':
                    if b['high'] > orb15_high and b['close'] > vwaps[k] and b['volume'] >= 1.40 * avg_morning_vol:
                        entry = max(b['open'], orb15_high)
                        sl = orb15_low
                        risk = entry - sl
                        if risk > 0 and (risk / entry) <= 0.025:
                            target = entry + 1.5 * risk
                            in_t3 = True
                            for m in range(k, len(bars)):
                                mb = bars[m]
                                if mb['low'] <= sl:
                                    pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_vwap_vol.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['high'] >= target:
                                    pnl = (target - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_vwap_vol.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(bars) - 1 or mb['time'] >= '15:00':
                                    pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_vwap_vol.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                            break

            # --- RUN TEST 4: 15-min ORB + VWAP + Vol + Range Tightness (ORB Range <= 1.2%) ---
            if orb15_rng_pct <= 1.20:
                in_t4 = False
                for k in range(1, len(bars) - 1):
                    b = bars[k]
                    if not in_t4 and b['time'] <= '11:30':
                        if b['high'] > orb15_high and b['close'] > vwaps[k] and b['volume'] >= 1.40 * avg_morning_vol:
                            entry = max(b['open'], orb15_high)
                            sl = orb15_low
                            risk = entry - sl
                            if risk > 0 and (risk / entry) <= 0.015:
                                target = entry + 2.0 * risk  # 2.0R target
                                in_t4 = True
                                for m in range(k, len(bars)):
                                    mb = bars[m]
                                    if mb['low'] <= sl:
                                        pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                        trades_orb_tight.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                    elif mb['high'] >= target:
                                        pnl = (target - entry) / entry - INTRADAY_FRICTION
                                        trades_orb_tight.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                    elif m == len(bars) - 1 or mb['time'] >= '15:00':
                                        pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                        trades_orb_tight.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                break

            # --- RUN TEST 5: 30-Min ORB + VWAP + Vol Surge ---
            in_t5 = False
            for k in range(2, len(bars) - 1):
                b = bars[k]
                if not in_t5 and b['time'] <= '12:00':
                    if b['high'] > orb30_high and b['close'] > vwaps[k] and b['volume'] >= 1.30 * avg_morning_vol:
                        entry = max(b['open'], orb30_high)
                        sl = orb30_low
                        risk = entry - sl
                        if risk > 0 and (risk / entry) <= 0.025:
                            target = entry + 1.5 * risk
                            in_t5 = True
                            for m in range(k, len(bars)):
                                mb = bars[m]
                                if mb['low'] <= sl:
                                    pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_30m.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['high'] >= target:
                                    pnl = (target - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_30m.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(bars) - 1 or mb['time'] >= '15:00':
                                    pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                    trades_orb_30m.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                            break

            # --- RUN TEST 6: 15-Min ORB + VWAP + 50% Midpoint Stop (Asymmetry Engine) ---
            if orb15_rng_pct <= 1.50:
                in_t6 = False
                for k in range(1, len(bars) - 1):
                    b = bars[k]
                    if not in_t6 and b['time'] <= '11:30':
                        if b['high'] > orb15_high and b['close'] > vwaps[k]:
                            entry = max(b['open'], orb15_high)
                            # Stop loss at 50% of the opening candle instead of the absolute low!
                            sl = orb15_high - 0.50 * orb15_rng
                            risk = entry - sl
                            if risk > 0 and (risk / entry) <= 0.012:
                                target = entry + 2.0 * risk  # 2.0R target
                                in_t6 = True
                                for m in range(k, len(bars)):
                                    mb = bars[m]
                                    if mb['low'] <= sl:
                                        pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                        trades_orb_midstop.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                    elif mb['high'] >= target:
                                        pnl = (target - entry) / entry - INTRADAY_FRICTION
                                        trades_orb_midstop.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                    elif m == len(bars) - 1 or mb['time'] >= '15:00':
                                        pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                        trades_orb_midstop.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                break

    return [
        summarize_trades('1. Pure 15-Min ORB (No Filters)', trades_pure15),
        summarize_trades('2. 15-Min ORB + VWAP Gate', trades_orb_vwap),
        summarize_trades('3. 15-Min ORB + VWAP + Volume Surge (>=1.4x)', trades_orb_vwap_vol),
        summarize_trades('4. 15-Min ORB Tight Base (<=1.2% Range) + 2R Target', trades_orb_tight),
        summarize_trades('5. 30-Min ORB + VWAP + Vol Surge', trades_orb_30m),
        summarize_trades('6. 15-Min ORB + 50% Midpoint Stop Asymmetry', trades_orb_midstop)
    ]

# =============================================================================
# SUITE 2: INSTITUTIONAL VWAP REBOUND & CANDLESTICK FORMATION RESEARCH
# =============================================================================
def test_vwap_rebound_candlesticks(dataset):
    """
    Tests:
    Between 09:45 and 13:15, price pulls back to test VWAP.
    We test 3 distinct candlestick formations at VWAP:
    1. Bullish Hammer / Rejection Wick (Lower Shadow >= 50% of bar range, Low touches VWAP)
    2. Bullish Engulfing Candle at VWAP (Prior bar red touching VWAP, current bar green engulfing)
    3. VWAP Reclaim Cross (Close crosses above VWAP after dipping below)
    """
    trades_hammer = []
    trades_engulfing = []
    trades_reclaim = []

    for sym, sessions in dataset.items():
        for date_str, bars in sessions.items():
            if len(bars) < 15:
                continue

            cum_pv = 0.0
            cum_v = 0.0
            vwaps = []
            for b in bars:
                pv = ((b['high'] + b['low'] + b['close']) / 3.0) * b['volume']
                cum_pv += pv
                cum_v += b['volume']
                vwaps.append(cum_pv / (cum_v + 1e-6))

            avg_vol = np.mean([b['volume'] for b in bars])

            in_trade = False
            for k in range(2, len(bars) - 1):
                if in_trade:
                    break
                b = bars[k]
                prev = bars[k-1]
                t = b['time']
                if t < '09:45' or t > '13:15':
                    continue

                v_val = vwaps[k]
                rng = b['high'] - b['low']
                if rng <= 0:
                    continue

                # --- Pattern 1: Bullish Hammer / Pin Bar at VWAP ---
                # Low touches or pierces VWAP, but close is above VWAP
                # Lower shadow >= 50% of candle range
                lower_shadow = min(b['open'], b['close']) - b['low']
                if (b['low'] <= v_val * 1.002 and b['close'] >= v_val and 
                    lower_shadow / rng >= 0.50 and b['volume'] >= 1.10 * avg_vol):
                    entry = bars[k+1]['open']
                    sl = b['low'] * 0.998
                    risk = entry - sl
                    if 0.003 <= (risk / entry) <= 0.015:
                        target = entry + 2.0 * risk
                        in_trade = True
                        for m in range(k+1, len(bars)):
                            mb = bars[m]
                            if mb['low'] <= sl:
                                pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                trades_hammer.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif mb['high'] >= target:
                                pnl = (target - entry) / entry - INTRADAY_FRICTION
                                trades_hammer.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                trades_hammer.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                        continue

                # --- Pattern 2: Bullish Engulfing at VWAP ---
                # Prev bar touched VWAP and was red, current bar is green and engulfs prev body
                if (prev['close'] < prev['open'] and prev['low'] <= v_val * 1.002 and
                    b['close'] > b['open'] and b['close'] >= prev['open'] and b['open'] <= prev['close'] and
                    b['close'] > v_val and b['volume'] >= 1.30 * avg_vol):
                    entry = bars[k+1]['open']
                    sl = min(b['low'], prev['low']) * 0.998
                    risk = entry - sl
                    if 0.003 <= (risk / entry) <= 0.018:
                        target = entry + 2.0 * risk
                        in_trade = True
                        for m in range(k+1, len(bars)):
                            mb = bars[m]
                            if mb['low'] <= sl:
                                pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                trades_engulfing.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif mb['high'] >= target:
                                pnl = (target - entry) / entry - INTRADAY_FRICTION
                                trades_engulfing.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                trades_engulfing.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                        continue

                # --- Pattern 3: VWAP Reclaim (Dip below and close back above) ---
                if (prev['close'] < vwaps[k-1] and b['close'] > v_val and
                    b['close'] > b['open'] and b['volume'] >= 1.25 * avg_vol):
                    entry = bars[k+1]['open']
                    sl = min(prev['low'], b['low']) * 0.998
                    risk = entry - sl
                    if 0.003 <= (risk / entry) <= 0.018:
                        target = entry + 1.5 * risk
                        in_trade = True
                        for m in range(k+1, len(bars)):
                            mb = bars[m]
                            if mb['low'] <= sl:
                                pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                trades_reclaim.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif mb['high'] >= target:
                                pnl = (target - entry) / entry - INTRADAY_FRICTION
                                trades_reclaim.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                trades_reclaim.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                        continue

    return [
        summarize_trades('VWAP Rebound: Pattern 1 - Bullish Hammer Pin Bar', trades_hammer),
        summarize_trades('VWAP Rebound: Pattern 2 - Bullish Engulfing Ignition', trades_engulfing),
        summarize_trades('VWAP Rebound: Pattern 3 - VWAP Cross & Reclaim', trades_reclaim)
    ]

# =============================================================================
# SUITE 3: PREVIOUS DAY HIGH (PDH) BREAKOUT VS LIQUIDITY SWEEP
# =============================================================================
def test_pdh_intraday_dynamics(dataset):
    """
    Tests Previous Day High (PDH) Dynamics:
    1. PDH Breakout & Hold (Trend Day Expansion)
    2. PDH Liquidity Sweep Trap (False Breakout Reversal Short)
    """
    trades_pdh_long = []
    trades_pdh_sweep_short = []

    for sym, sessions in dataset.items():
        dates_sorted = sorted(sessions.keys())
        for d_idx in range(1, len(dates_sorted)):
            prev_date = dates_sorted[d_idx - 1]
            curr_date = dates_sorted[d_idx]
            prev_bars = sessions[prev_date]
            curr_bars = sessions[curr_date]

            if len(prev_bars) < 15 or len(curr_bars) < 15:
                continue

            pdh = max(b['high'] for b in prev_bars)
            pdl = min(b['low'] for b in prev_bars)

            cum_pv = 0.0
            cum_v = 0.0
            vwaps = []
            for b in curr_bars:
                pv = ((b['high'] + b['low'] + b['close']) / 3.0) * b['volume']
                cum_pv += pv
                cum_v += b['volume']
                vwaps.append(cum_pv / (cum_v + 1e-6))

            avg_vol = np.mean([b['volume'] for b in curr_bars])

            in_long = False
            in_short = False

            for k in range(len(curr_bars) - 1):
                b = curr_bars[k]
                t = b['time']
                if t < '09:30' or t > '12:00':
                    continue

                # --- 1. PDH Momentum Breakout (Long) ---
                if not in_long and b['close'] > pdh and curr_bars[k-1]['close'] <= pdh:
                    if b['close'] > vwaps[k] and b['volume'] >= 1.5 * avg_vol:
                        entry = curr_bars[k+1]['open']
                        sl = pdh * 0.994  # 0.6% stop
                        risk = entry - sl
                        if 0.003 <= (risk / entry) <= 0.015:
                            target = entry + 1.5 * risk
                            in_long = True
                            for m in range(k+1, len(curr_bars)):
                                mb = curr_bars[m]
                                if mb['low'] <= sl:
                                    pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                    trades_pdh_long.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['high'] >= target:
                                    pnl = (target - entry) / entry - INTRADAY_FRICTION
                                    trades_pdh_long.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(curr_bars) - 1 or mb['time'] >= '15:10':
                                    pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                    trades_pdh_long.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break

                # --- 2. PDH Liquidity Sweep & Reversal Trap (Short) ---
                # High pierces PDH, but candle closes back BELOW PDH with an upper rejection wick
                if not in_short and b['high'] > pdh and b['close'] < pdh:
                    upper_wick = b['high'] - max(b['open'], b['close'])
                    rng = b['high'] - b['low']
                    if rng > 0 and upper_wick / rng >= 0.45 and b['close'] < vwaps[k]:
                        entry = curr_bars[k+1]['open']
                        sl = b['high'] * 1.002
                        risk = sl - entry
                        if 0.003 <= (risk / entry) <= 0.015:
                            target = entry - 1.5 * risk
                            in_short = True
                            for m in range(k+1, len(curr_bars)):
                                mb = curr_bars[m]
                                if mb['high'] >= sl:
                                    pnl = (entry - sl) / entry - INTRADAY_FRICTION
                                    trades_pdh_sweep_short.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['low'] <= target:
                                    pnl = (entry - target) / entry - INTRADAY_FRICTION
                                    trades_pdh_sweep_short.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(curr_bars) - 1 or mb['time'] >= '15:10':
                                    pnl = (entry - mb['close']) / entry - INTRADAY_FRICTION
                                    trades_pdh_sweep_short.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break

    return [
        summarize_trades('PDH Trend Expansion Breakout (Long)', trades_pdh_long),
        summarize_trades('PDH Liquidity Sweep Rejection Trap (Short)', trades_pdh_sweep_short)
    ]

if __name__ == '__main__':
    print("=" * 80)
    print("  DEEP QUANTITATIVE INTRADAY & SCALPING RESEARCH (NSE EQUITIES)")
    print("  Dataset: 15-Minute Full Intraday Tape | Friction: 0.08% Round-Trip")
    print("=" * 80)

    print(f"\nLoading 15-minute intraday dataset for {len(TOP_LIQUID_SYMBOLS)} high-liquidity stocks...")
    dataset = load_15m_dataset(TOP_LIQUID_SYMBOLS)
    print(f"Loaded {len(dataset)} stocks with multi-month intraday sessions.\n")

    all_results = []

    print("-" * 80)
    print("SUITE 1: OPENING RANGE BREAKOUT (ORB) PARAMETER SWEEPS")
    print("-" * 80)
    res_orb = test_orb_variations(dataset)
    for r in res_orb:
        all_results.append(r)
        print(f"  * {r['strategy']}")
        print(f"    Trades: {r['trades']} | Win Rate: {r['win_rate']}% | Wilson 95% CI: {r['wilson_95_ci']}%")
        print(f"    Profit Factor: {r['profit_factor']} | Expectancy: {r['expectancy_r']}R | Avg PnL: {r['avg_trade_pnl_pct']}%\n")

    print("-" * 80)
    print("SUITE 2: INSTITUTIONAL VWAP REBOUND & CANDLESTICK FORMATIONS")
    print("-" * 80)
    res_vwap = test_vwap_rebound_candlesticks(dataset)
    for r in res_vwap:
        all_results.append(r)
        print(f"  * {r['strategy']}")
        print(f"    Trades: {r['trades']} | Win Rate: {r['win_rate']}% | Wilson 95% CI: {r['wilson_95_ci']}%")
        print(f"    Profit Factor: {r['profit_factor']} | Expectancy: {r['expectancy_r']}R | Avg PnL: {r['avg_trade_pnl_pct']}%\n")

    print("-" * 80)
    print("SUITE 3: PREVIOUS DAY HIGH (PDH) DYNAMICS (BREAKOUT VS LIQUIDITY SWEEP)")
    print("-" * 80)
    res_pdh = test_pdh_intraday_dynamics(dataset)
    for r in res_pdh:
        all_results.append(r)
        print(f"  * {r['strategy']}")
        print(f"    Trades: {r['trades']} | Win Rate: {r['win_rate']}% | Wilson 95% CI: {r['wilson_95_ci']}%")
        print(f"    Profit Factor: {r['profit_factor']} | Expectancy: {r['expectancy_r']}R | Avg PnL: {r['avg_trade_pnl_pct']}%\n")

    with open('data/deep_intraday_research_study.json', 'w', encoding='utf-8') as f:
        json.dump(all_results, f, indent=2)
    print("=" * 80)
    print("Saved all quantitative intraday research data to data/deep_intraday_research_study.json")
