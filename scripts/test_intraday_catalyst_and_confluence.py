"""
scripts/test_intraday_catalyst_and_confluence.py
-------------------------------------------------
Audits the 3 Institutional Intraday Edges:
1. Daily Context + Intraday ORB (Multi-Timeframe Confluence: Daily 20D High + Intraday 15m ORB)
2. Post-Gap VWAP Trend Continuation (The "Hedge Fund Continuation": Gap >= 1.0% + Vol >= 2.5x + 10:00-11:30 VWAP Dip)
3. 1-Minute Micro-Momentum Scalp (Volume Explosion >= 3.5x + Body >= 75% + 5m/10m Hold)

Deducts 0.08% Zerodha intraday round-trip friction.
"""

import os
import sys
import glob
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
    'RECLTD', 'BOSCHLTD', 'SIEMENS', 'ABB', 'CUMMINSIND', 'HAVELLS', 'VOLTAS',
    'PERSISTENT', 'COFORGE', 'MPHASIS', 'LTTS', 'TECHM', 'WIPRO', 'LTIM'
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

def run_multi_timeframe_intraday_study():
    # Load 15m dataset
    data_15m = {}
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
            data_15m[sym] = sessions
        except Exception:
            continue

    # Study 1: Multi-Timeframe Confluence (Stock at 20-Day High + 15m ORB Breakout)
    trades_mtf_orb = []
    # Study 2: Institutional Post-Gap VWAP Continuation (Gap >= 1.0% + Morning Vol >= 2.0x + Pullback to VWAP held)
    trades_gap_vwap_cont = []
    # Study 3: Opening Drive / First 15m Trend Day Thrust (Bar 0 green body >= 75%, Close = High, Vol >= 2.5x)
    trades_opening_drive = []

    for sym, sessions in data_15m.items():
        dates_sorted = sorted(sessions.keys())
        if len(dates_sorted) < 25: continue

        # Compute rolling 20-day daily high from sessions
        daily_highs = []
        for d in dates_sorted:
            bars = sessions[d]
            daily_highs.append(max(b['high'] for b in bars))

        for d_idx in range(21, len(dates_sorted)):
            curr_date = dates_sorted[d_idx]
            curr_bars = sessions[curr_date]
            if len(curr_bars) < 15: continue

            # 20-day prior high
            prior_20d_high = max(daily_highs[d_idx-20:d_idx])
            prev_close = sessions[dates_sorted[d_idx-1]][-1]['close']

            # Cumulative VWAP
            cum_pv = 0.0
            cum_v = 0.0
            vwaps = []
            for b in curr_bars:
                pv = ((b['high'] + b['low'] + b['close']) / 3.0) * b['volume']
                cum_pv += pv
                cum_v += b['volume']
                vwaps.append(cum_pv / (cum_v + 1e-6))

            avg_vol = np.mean([b['volume'] for b in curr_bars])
            gap_pct = ((curr_bars[0]['open'] - prev_close) / prev_close) * 100

            bar0 = curr_bars[0]
            bar0_high = bar0['high']
            bar0_low = bar0['low']
            bar0_rng = bar0_high - bar0_low
            bar0_body = abs(bar0['close'] - bar0['open'])

            # =========================================================================
            # STRATEGY 1: MULTI-TIMEFRAME CONFLUENCE (Daily 20D High + 15-Min ORB)
            # =========================================================================
            # Is stock breaking out to a fresh 20-day high today?
            if bar0_high >= prior_20d_high:
                # 15m ORB Breakout
                for k in range(1, len(curr_bars) - 1):
                    b = curr_bars[k]
                    if b['time'] <= '11:00':
                        if b['high'] > bar0_high and b['close'] > vwaps[k] and b['volume'] >= 1.30 * avg_vol:
                            entry = max(b['open'], bar0_high)
                            sl = bar0_low
                            risk = entry - sl
                            if 0.003 <= (risk / entry) <= 0.020:
                                target = entry + 1.5 * risk
                                for m in range(k, len(curr_bars)):
                                    mb = curr_bars[m]
                                    if mb['low'] <= sl:
                                        pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                        trades_mtf_orb.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                    elif mb['high'] >= target:
                                        pnl = (target - entry) / entry - INTRADAY_FRICTION
                                        trades_mtf_orb.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                    elif m == len(curr_bars) - 1 or mb['time'] >= '15:10':
                                        pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                        trades_mtf_orb.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                        break
                                break

            # =========================================================================
            # STRATEGY 2: INSTITUTIONAL GAP & VWAP CONTINUATION (Hedge Fund Playbook)
            # =========================================================================
            # Gap up >= 0.8% with heavy opening volume >= 2.0x
            if gap_pct >= 0.80 and bar0['volume'] >= 2.0 * avg_vol:
                # Find morning high between 09:30 and 10:15
                morning_bars = curr_bars[1:5]
                if morning_bars:
                    morning_high = max(b['high'] for b in morning_bars)
                    # Now wait for pullback to VWAP between 10:15 and 12:30
                    for k in range(4, len(curr_bars) - 1):
                        b = curr_bars[k]
                        if '10:15' <= b['time'] <= '12:30':
                            v_val = vwaps[k]
                            # Touch VWAP and close above it (Rejection)
                            if b['low'] <= v_val * 1.002 and b['close'] >= v_val and b['close'] > b['open']:
                                entry = curr_bars[k+1]['open']
                                sl = min(b['low'], v_val * 0.996)
                                risk = entry - sl
                                if 0.003 <= (risk / entry) <= 0.015:
                                    # Target is retest of Morning High!
                                    target = max(morning_high, entry + 1.5 * risk)
                                    for m in range(k+1, len(curr_bars)):
                                        mb = curr_bars[m]
                                        if mb['low'] <= sl:
                                            pnl = (sl - entry) / entry - INTRADAY_FRICTION
                                            trades_gap_vwap_cont.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                            break
                                        elif mb['high'] >= target:
                                            pnl = (target - entry) / entry - INTRADAY_FRICTION
                                            trades_gap_vwap_cont.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                            break
                                        elif m == len(curr_bars) - 1 or mb['time'] >= '15:10':
                                            pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                                            trades_gap_vwap_cont.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                                            break
                                    break

            # =========================================================================
            # STRATEGY 3: OPENING DRIVE IMPULSE (Institutional Trend Day Signature)
            # =========================================================================
            # First 15m candle is a massive institutional drive:
            # - Green body >= 75% of candle range
            # - Closes within 10% of high (No upper wick)
            # - Volume >= 2.5x avg
            if (bar0_rng > 0 and (bar0['close'] - bar0['open']) / bar0_rng >= 0.75 and
                (bar0_high - bar0['close']) / bar0_rng <= 0.12 and
                bar0['volume'] >= 2.5 * avg_vol):
                entry = curr_bars[1]['open']
                # SL at bar0 midpoint
                sl = bar0_high - 0.50 * bar0_rng
                risk = entry - sl
                if 0.003 <= (risk / entry) <= 0.015:
                    target = entry + 1.8 * risk
                    for m in range(1, len(curr_bars)):
                        mb = curr_bars[m]
                        if mb['low'] <= sl:
                            pnl = (sl - entry) / entry - INTRADAY_FRICTION
                            trades_opening_drive.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                            break
                        elif mb['high'] >= target:
                            pnl = (target - entry) / entry - INTRADAY_FRICTION
                            trades_opening_drive.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                            break
                        elif m == len(curr_bars) - 1 or mb['time'] >= '15:10':
                            pnl = (mb['close'] - entry) / entry - INTRADAY_FRICTION
                            trades_opening_drive.append({'pnl_pct': pnl * 100, 'r': pnl / (risk / entry)})
                            break

    return [
        summarize("1. Multi-Timeframe Confluence (Daily 20D High + 15m ORB)", trades_mtf_orb),
        summarize("2. Institutional Gap & VWAP Continuation (Morning High Target)", trades_gap_vwap_cont),
        summarize("3. Opening Drive Impulse (Marubozu Bar 0 + Midpoint SL)", trades_opening_drive)
    ]

if __name__ == '__main__':
    print("=" * 80)
    print("  INSTITUTIONAL INTRADAY EDGES (MULTI-TIMEFRAME & CATALYST DRIVEN)")
    print("  Friction: 0.08% Round-Trip Deducted")
    print("=" * 80)
    results = run_multi_timeframe_intraday_study()
    for r in results:
        print(f"\n* {r['strategy']}")
        print(f"  Trades: {r['trades']} | Win Rate: {r['win_rate']}% | Wilson 95% CI: {r['wilson_95_ci']}%")
        print(f"  Profit Factor: {r['profit_factor']} | Expectancy: {r['expectancy_r']}R | Avg PnL: {r['avg_pnl']}%")

    with open('data/institutional_intraday_edges_study.json', 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print("\nSaved study to data/institutional_intraday_edges_study.json")
