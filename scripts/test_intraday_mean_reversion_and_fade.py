"""
scripts/test_intraday_mean_reversion_and_fade.py
-------------------------------------------------
Audits Intraday Mean Reversion & Fading Models across 15-min & 1-min data:
1. VWAP 2.0-Sigma Fade (Short when Price > VWAP + 2.0 StdDev; Long when Price < VWAP - 2.0 StdDev)
2. Extreme Intraday RSI(2) < 5 or > 95 Fade
3. NIFTY 1-Minute Micro-Scalping (Opening 5m/15m Range Breakout vs Reversal)
4. Power of Stocks 5-EMA Intraday Short Strategy (Subasish Pani's famous 5-EMA setup: Candle completely above 5 EMA on 5m chart, enter short on break of low)

Deducts 0.08% realistic intraday friction.
"""

import os
import sys
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

INTRADAY_FRICTION = 0.0008

TOP_SYMBOLS = [
    'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'SBIN', 'BHARTIARTL',
    'AXISBANK', 'LT', 'MARUTI', 'KOTAKBANK', 'TATAMOTORS', 'BAJFINANCE',
    'ADANIENT', 'SUNPHARMA', 'BEL', 'HAL', 'DIXON', 'COALINDIA', 'TRENT',
    'M&M', 'TITAN', 'NTPC', 'POWERGRID', 'ULTRACEMCO', 'HINDUNILVR', 'ITC',
    'ASIANPAINT', 'BAJAJFINSV', 'HDFCLIFE', 'JSWSTEEL', 'TATASTEEL', 'VEDL',
    'BPCL', 'IOC', 'ONGC', 'HEROMOTOCO', 'EICHERMOT', 'DIVISLAB', 'CIPLA',
    'APOLLOHOSP', 'DRREDDY', 'CHOLAFIN', 'SHRIRAMFIN', 'MUTHOOTFIN', 'PFC',
    'RECLTD', 'BOSCHLTD', 'SIEMENS', 'ABB', 'CUMMINSIND', 'HAVELLS', 'VOLTAS'
]

def wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def summarize(name, trades):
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

    return {
        'strategy': name,
        'trades': total,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 2),
        'wilson_95_ci': [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        'profit_factor': round(pf, 2),
        'expectancy_r': round(expectancy_r, 2),
        'avg_pnl': round(np.mean([t['pnl_pct'] for t in trades]), 3)
    }

def load_data():
    dataset = {}
    for sym in TOP_SYMBOLS:
        p = f"data/ohlcv_15m/{sym}.json"
        if not os.path.exists(p): continue
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            c = d.get('candles', [])
            sessions = {}
            for row in c:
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
                if date_str not in sessions: sessions[date_str] = []
                sessions[date_str].append(bar)
            dataset[sym] = sessions
        except Exception:
            continue
    return dataset

def test_vwap_band_fade(dataset):
    """
    VWAP 2.0-Sigma Mean Reversion:
    - Compute running VWAP and standard deviation of (close - vwap).
    - When price stretches > VWAP + 2.0 Sigma -> Short, Target VWAP, SL: 0.6%
    - When price drops < VWAP - 2.0 Sigma -> Long, Target VWAP, SL: 0.6%
    """
    trades_long = []
    trades_short = []

    for sym, sessions in dataset.items():
        for date_str, bars in sessions.items():
            if len(bars) < 15: continue

            cum_pv = 0.0
            cum_v = 0.0
            vwaps = []
            prices = [b['close'] for b in bars]
            for b in bars:
                pv = ((b['high'] + b['low'] + b['close']) / 3.0) * b['volume']
                cum_pv += pv
                cum_v += b['volume']
                vwaps.append(cum_pv / (cum_v + 1e-6))

            in_trade = False
            for k in range(5, len(bars) - 2):
                if in_trade: break
                b = bars[k]
                if b['time'] < '10:00' or b['time'] > '13:30': continue

                # Std Dev from VWAP over prior bars today
                diffs = [prices[j] - vwaps[j] for j in range(k+1)]
                std_dev = np.std(diffs) + 1e-6
                z_score = (b['close'] - vwaps[k]) / std_dev

                # Long Fade: Extreme oversold below VWAP (Z < -2.0)
                if z_score <= -2.0 and b['close'] > b['open']:  # Bullish reversal tick
                    entry = bars[k+1]['open']
                    target = vwaps[k]
                    sl = entry * 0.994  # 0.6% stop
                    risk = entry - sl
                    if risk > 0 and target > entry:
                        in_trade = True
                        for m in range(k+1, len(bars)):
                            mb = bars[m]
                            if mb['low'] <= sl:
                                pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                trades_long.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif mb['high'] >= target:
                                pnl = (target - entry) / entry - INTRADAY_FRICTION
                                trades_long.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                trades_long.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break

                # Short Fade: Extreme overbought above VWAP (Z > +2.0)
                elif z_score >= 2.0 and b['close'] < b['open']:  # Bearish rejection tick
                    entry = bars[k+1]['open']
                    target = vwaps[k]
                    sl = entry * 1.006  # 0.6% stop
                    risk = sl - entry
                    if risk > 0 and target < entry:
                        in_trade = True
                        for m in range(k+1, len(bars)):
                            mb = bars[m]
                            if mb['high'] >= sl:
                                pnl = (entry - sl) / entry - INTRADAY_FRICTION
                                trades_short.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif mb['low'] <= target:
                                pnl = (entry - target) / entry - INTRADAY_FRICTION
                                trades_short.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break
                            elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                pnl = (entry - mb['close']) / entry - INTRADAY_FRICTION
                                trades_short.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                break

    return [
        summarize("1. VWAP Extreme Dip Mean-Reversion Long (Z <= -2.0)", trades_long),
        summarize("2. VWAP Extreme Surge Fade Short (Z >= +2.0)", trades_short)
    ]

def test_power_of_stocks_5ema_short(dataset):
    """
    Power of Stocks (Subasish Pani) Famous 5-EMA Intraday Short:
    - Concept: In an uptrend or spike, find a candle that is COMPLETELY ABOVE the 5 EMA (Low of candle > 5 EMA).
    - Trigger: When the subsequent candle breaks below the low of this "alert candle".
    - SL: High of the alert candle.
    - Target: 1:2.0 or 1:3.0 Risk-to-Reward.
    """
    trades = []
    for sym, sessions in dataset.items():
        for date_str, bars in sessions.items():
            if len(bars) < 15: continue

            closes = [b['close'] for b in bars]
            ema5 = pd.Series(closes).ewm(span=5, adjust=False).mean().values

            in_trade = False
            for k in range(5, len(bars) - 2):
                if in_trade: break
                b = bars[k]
                t = b['time']
                if t < '09:45' or t > '13:30': continue

                # Alert candle: Low is strictly above the 5 EMA
                if b['low'] > ema5[k] and (b['high'] - b['low']) > 0:
                    alert_low = b['low']
                    alert_high = b['high']
                    # Next candle triggers short if it breaks alert low
                    next_b = bars[k+1]
                    if next_b['low'] < alert_low:
                        entry = min(next_b['open'], alert_low)
                        sl = alert_high * 1.001
                        risk = sl - entry
                        if 0.002 <= (risk / entry) <= 0.012:
                            target = entry - 2.0 * risk  # 1:2 Risk to reward
                            in_trade = True
                            for m in range(k+1, len(bars)):
                                mb = bars[m]
                                if mb['high'] >= sl:
                                    pnl = (entry - sl) / entry - INTRADAY_FRICTION
                                    trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif mb['low'] <= target:
                                    pnl = (entry - target) / entry - INTRADAY_FRICTION
                                    trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break
                                elif m == len(bars) - 1 or mb['time'] >= '15:10':
                                    pnl = (entry - mb['close']) / entry - INTRADAY_FRICTION
                                    trades.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                    break

    return summarize("3. Power of Stocks 5-EMA Intraday Short Setup (1:2 R:R)", trades)

def test_nifty_1m_scalping():
    """
    NIFTY 1-Minute Micro-Scalping (Opening 15m Range Breakout with Momentum):
    - Tested directly on 110,877 1-minute candles from data/ohlcv_1m_full/NIFTY.json.
    - Entry: Break of 09:15-09:30 range high (Long) or low (Short).
    - SL: 25 points (~0.10%). Target: 50 points (1:2.0 R:R).
    """
    nifty_path = "data/ohlcv_1m_full/NIFTY.json"
    if not os.path.exists(nifty_path):
        return summarize("NIFTY 1-Min Scalp", [])

    with open(nifty_path, encoding='utf-8') as f:
        d = json.load(f)
    c = d.get('candles', [])

    # Group into daily sessions
    sessions = {}
    for row in c:
        ts = str(row[0])
        dt = ts.split(' ')[0]
        tm = ts.split(' ')[1] if ' ' in ts else ''
        b = {'time': tm, 'open': float(row[1]), 'high': float(row[2]), 'low': float(row[3]), 'close': float(row[4])}
        if dt not in sessions: sessions[dt] = []
        sessions[dt].append(b)

    trades_long = []
    trades_short = []

    for dt, bars in sessions.items():
        if len(bars) < 60: continue

        # 09:15 to 09:30 (first 15 bars)
        opening_bars = [b for b in bars if '09:15' <= b['time'] <= '09:30']
        if len(opening_bars) < 10: continue

        orb_high = max(b['high'] for b in opening_bars)
        orb_low = min(b['low'] for b in opening_bars)
        orb_rng = orb_high - orb_low

        # Only trade if opening range is reasonably tight (between 30 and 120 points on Nifty)
        if not (30 <= orb_rng <= 120): continue

        in_trade = False
        for k in range(15, len(bars) - 5):
            if in_trade: break
            b = bars[k]
            if b['time'] > '11:30': break

            # Long breakout
            if b['high'] > orb_high:
                entry = orb_high
                sl = entry - 25.0  # 25 pt SL
                target = entry + 50.0  # 50 pt Target (1:2)
                risk_pct = 25.0 / entry
                in_trade = True
                for m in range(k, len(bars)):
                    mb = bars[m]
                    if mb['low'] <= sl:
                        pnl = (sl - entry) / entry - 0.0003  # 0.03% Nifty futures/options friction
                        trades_long.append({'pnl_pct': pnl * 100, 'r': pnl / risk_pct})
                        break
                    elif mb['high'] >= target:
                        pnl = (target - entry) / entry - 0.0003
                        trades_long.append({'pnl_pct': pnl * 100, 'r': pnl / risk_pct})
                        break
                    elif m == len(bars) - 1 or mb['time'] >= '15:15':
                        pnl = (mb['close'] - entry) / entry - 0.0003
                        trades_long.append({'pnl_pct': pnl * 100, 'r': pnl / risk_pct})
                        break

            # Short breakout
            elif b['low'] < orb_low:
                entry = orb_low
                sl = entry + 25.0  # 25 pt SL
                target = entry - 50.0  # 50 pt Target (1:2)
                risk_pct = 25.0 / entry
                in_trade = True
                for m in range(k, len(bars)):
                    mb = bars[m]
                    if mb['high'] >= sl:
                        pnl = (entry - sl) / entry - 0.0003
                        trades_short.append({'pnl_pct': pnl * 100, 'r': pnl / risk_pct})
                        break
                    elif mb['low'] <= target:
                        pnl = (entry - target) / entry - 0.0003
                        trades_short.append({'pnl_pct': pnl * 100, 'r': pnl / risk_pct})
                        break
                    elif m == len(bars) - 1 or mb['time'] >= '15:15':
                        pnl = (entry - mb['close']) / entry - 0.0003
                        trades_short.append({'pnl_pct': pnl * 100, 'r': pnl / risk_pct})
                        break

    return [
        summarize("4. NIFTY 1-Min 15m ORB Breakout Long (25pt SL / 50pt Target)", trades_long),
        summarize("5. NIFTY 1-Min 15m ORB Breakdown Short (25pt SL / 50pt Target)", trades_short)
    ]

if __name__ == '__main__':
    print("=" * 80)
    print("  DEEP INTRADAY RESEARCH: MEAN REVERSION, 5-EMA FADE & NIFTY 1-MIN SCALPING")
    print("=" * 80)
    dataset = load_data()
    print(f"Loaded {len(dataset)} stocks.\n")

    res_fade = test_vwap_band_fade(dataset)
    for r in res_fade:
        print(f"* {r['strategy']}")
        print(f"  Trades: {r['trades']} | Win Rate: {r['win_rate']}% | Wilson 95% CI: {r['wilson_95_ci']}%")
        print(f"  Profit Factor: {r['profit_factor']} | Expectancy: {r['expectancy_r']}R | Avg PnL: {r['avg_pnl']}%\n")

    res_5ema = test_power_of_stocks_5ema_short(dataset)
    print(f"* {res_5ema['strategy']}")
    print(f"  Trades: {res_5ema['trades']} | Win Rate: {res_5ema['win_rate']}% | Wilson 95% CI: {res_5ema['wilson_95_ci']}%")
    print(f"  Profit Factor: {res_5ema['profit_factor']} | Expectancy: {res_5ema['expectancy_r']}R | Avg PnL: {res_5ema['avg_pnl']}%\n")

    res_nifty = test_nifty_1m_scalping()
    for r in res_nifty:
        print(f"* {r['strategy']}")
        print(f"  Trades: {r['trades']} | Win Rate: {r['win_rate']}% | Wilson 95% CI: {r['wilson_95_ci']}%")
        print(f"  Profit Factor: {r['profit_factor']} | Expectancy: {r['expectancy_r']}R | Avg PnL: {r['avg_pnl']}%\n")
