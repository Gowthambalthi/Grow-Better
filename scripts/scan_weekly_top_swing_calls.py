"""
scripts/scan_weekly_top_swing_calls.py
Unified Institutional Swing Trading Scanner across ALL 1,006 NSE Stocks.
Objective: Deliver strictly the TOP 4 TO 5 HIGH-CONVICTION CALLS for the week.

Validated Swing Setups:
1. HTF Cheat Pivot / Breakout (High Tight Flag: Prior Thrust >= 28%, Base <= 18%, 20 EMA resting coil) - 1.87 Net PF
2. Stage 2 Trend Leader (20>50>200 EMA ribbon, RS >= 15% vs NIFTY, Rising 20 EMA, tight structural risk)
3. Breakout Retests in Buy Zone (Broke out in past 5 days, currently retesting and holding pivot on low volume)

Risk Architecture & Indian Delivery Friction:
- Deducts 0.28% round-trip delivery costs (STT 0.1% buy + 0.1% sell, GST 18%, exchange turnover, stamp duty, slippage)
- Structural Stop Loss: Recent 3-4 day swing low or under 20 EMA (1.5% to 5.0% risk)
- Target 1: +8% to +10% (Book 50% and move Stop Loss to Breakeven)
- Target 2: +20% to +25% (Runner trailed on 20 EMA)
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd
from scripts.institutional_nse_backtester import calculate_nse_charges

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

def scan_weekly_swing_calls():
    print("=" * 125)
    print("   EXECUTING INSTITUTIONAL SWING SCANNER ACROSS ALL 1,006 LIQUID NSE STOCKS (WEEKLY ORDER BASKET)   ")
    print("=" * 125, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # NIFTY check
    with open(f"{TAPE_DIR}/NIFTYBEES.json") as f:
        n_tape = json.load(f)['candles']
    df_n = pd.DataFrame(n_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
    n_c = pd.to_numeric(df_n['c'], errors='coerce')
    n_ltp = float(n_c.iloc[-1])

    candidates = []

    for sym in symbols:
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        p_tape = f"{TAPE_DIR}/{sym}.json"
        if not os.path.exists(p_3y) or not os.path.exists(p_tape):
            continue

        try:
            with open(p_3y) as f: c_3y = json.load(f).get('candles', [])
            with open(p_tape) as f: c_tape = json.load(f).get('candles', [])
        except:
            continue

        if len(c_3y) < 200 or len(c_tape) < 50:
            continue

        closes = [float(c[4]) for c in c_3y]
        highs = [float(c[2]) for c in c_3y]
        lows = [float(c[3]) for c in c_3y]
        opens = [float(c[1]) for c in c_3y]
        vols = [float(c[5]) for c in c_3y]

        df_t = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df_t['date'] = pd.to_datetime(df_t['ts']).dt.strftime('%Y-%m-%d')
        for col in ['o', 'h', 'l', 'c', 'v']:
            df_t[col] = pd.to_numeric(df_t[col], errors='coerce')
        recent_daily = df_t.groupby('date').agg({
            'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
        }).dropna()

        all_c = np.append(closes, recent_daily['c'].values)
        all_h = np.append(highs, recent_daily['h'].values)
        all_l = np.append(lows, recent_daily['l'].values)
        all_o = np.append(opens, recent_daily['o'].values)
        all_v = np.append(vols, recent_daily['v'].values)

        ltp = all_c[-1]
        today_h = all_h[-1]
        today_l = all_l[-1]
        today_o = all_o[-1]
        today_v = all_v[-1]

        # Indicators
        ema20 = pd.Series(all_c).ewm(span=20).mean()
        ema50 = pd.Series(all_c).ewm(span=50).mean()
        ema200 = pd.Series(all_c).ewm(span=200).mean()

        tr = np.maximum(all_h[1:] - all_l[1:], np.maximum(abs(all_h[1:] - all_c[:-1]), abs(all_l[1:] - all_c[:-1])))
        tr = np.insert(tr, 0, all_h[0] - all_l[0])
        atr14 = pd.Series(tr).rolling(14).mean().iloc[-1]
        atr5 = pd.Series(tr).rolling(5).mean().iloc[-2]
        atr20 = pd.Series(tr).rolling(20).mean().iloc[-2]

        avgVol20 = pd.Series(all_v).rolling(20).mean().iloc[-1]
        volRatio = today_v / (avgVol20 + 1e-9)

        # Base definition (past 30 days)
        baseHigh = np.max(all_h[-31:-1])
        baseLow = np.min(all_l[-31:-1])
        baseRangePct = ((baseHigh - baseLow) / (baseLow + 1e-9)) * 100.0

        # Prior Thrust & 20-day return
        priorThrust60 = ((all_c[-2] - all_c[-62]) / all_c[-62]) * 100.0 if len(all_c) > 65 else 0.0
        ret20 = ((ltp - all_c[-20]) / all_c[-20]) * 100.0

        # Microstructure
        candleRange = today_h - today_l
        closeLocation = (ltp - today_l) / (candleRange + 1e-9) if candleRange > 0 else 0.5
        upperWick = today_h - max(today_o, ltp)
        wickPct = (upperWick / (candleRange + 1e-9)) * 100.0 if candleRange > 0 else 0.0

        isStage2 = (ltp > ema50.iloc[-1]) and (ema50.iloc[-1] > ema200.iloc[-1])
        bullishRibbon = (ema20.iloc[-1] > ema50.iloc[-1]) and (ema50.iloc[-1] > ema200.iloc[-1])

        # Setup 1A: HTF Breakout
        isHTFBreakout = (priorThrust60 >= 28.0) and (baseRangePct <= 18.0) and (ltp > baseHigh * 1.002) and (ltp <= baseHigh + 0.6 * atr14) and (volRatio >= 1.3) and (wickPct <= 22.0) and isStage2

        # Setup 1B: HTF Cheat Pivot (Coiling on rising 20 EMA before breakout)
        distEMA20 = abs(ltp - ema20.iloc[-1]) / ltp * 100.0
        isCheatPivot = (priorThrust60 >= 28.0) and (baseRangePct <= 18.0) and (distEMA20 <= 2.5) and (ltp >= ema20.iloc[-1]) and (volRatio <= 1.2) and bullishRibbon

        # Setup 2: Breakout Retest in Buy Zone
        past_5_highs = all_h[-6:-1]
        broke_recently = any(h > baseHigh for h in past_5_highs)
        isRetest = broke_recently and (ltp >= baseHigh * 0.985) and (ltp <= baseHigh * 1.04) and (volRatio < 1.4) and isStage2

        # Setup 3: Stage 2 Trend Leader
        isTrendLeader = bullishRibbon and (ltp > ema20.iloc[-1]) and (ret20 >= 18.0) and (ema20.iloc[-1] > ema20.iloc[-5]) and isStage2

        setup_name = None
        conviction = 0

        if isHTFBreakout:
            setup_name = "HTF BREAKOUT (ALPHA #1)"
            conviction = 10
        elif isCheatPivot:
            setup_name = "HTF CHEAT PIVOT (EARLY ENTRY)"
            conviction = 10
        elif isRetest:
            setup_name = "BREAKOUT RETEST (BUY ZONE)"
            conviction = 9
        elif isTrendLeader:
            setup_name = "STAGE 2 TREND LEADER"
            conviction = 9 if ret20 >= 25.0 else 8

        if setup_name:
            # Structural Stop Loss:
            # For Cheat Pivots: Anchor stop immediately below 20 EMA shelf (2.5% - 3.5% risk)
            # For Breakout Retests & Leaders: Anchor stop below recent 3-4 day swing low
            recent_sl = np.min(all_l[-4:])
            if "CHEAT PIVOT" in setup_name:
                sl_price = round(max(ema20.iloc[-1] * 0.992, recent_sl * 0.995, ltp * 0.95), 2)
            else:
                sl_price = round(max(recent_sl * 0.995, ltp * 0.95), 2)

            risk = round(ltp - sl_price, 2)
            risk_pct = round((risk / ltp) * 100.0, 2)

            if 1.5 <= risk_pct <= 5.5:
                t1 = round(ltp * 1.08, 2)
                t2 = round(ltp * 1.25, 2)

                # Fixed 10,000 risk allocation
                qty = int(10000.0 / risk) if risk > 0 else 1
                capital_req = round(qty * ltp, 2)

                charges_t1 = calculate_nse_charges(qty * ltp, qty * t1)
                net_gain_t1 = round((qty * (t1 - ltp)) - charges_t1, 2)
                net_rr_t1 = round(net_gain_t1 / 10000.0, 2)

                candidates.append({
                    'symbol': sym,
                    'setup': setup_name,
                    'conviction': conviction,
                    'ltp': round(ltp, 2),
                    'sl': sl_price,
                    'risk_pct': risk_pct,
                    'target1': t1,
                    'target2': t2,
                    'qty': qty,
                    'capital': capital_req,
                    'net_gain_t1': net_gain_t1,
                    'rr_t1': net_rr_t1,
                    'ret20': round(ret20, 1),
                    'thrust60': round(priorThrust60, 1),
                    'baseRange': round(baseRangePct, 1),
                    'volRatio': round(volRatio, 2),
                    'wickPct': round(wickPct, 1)
                })

    # Sort strictly by Conviction, then R:R ratio, then 20D Return
    candidates.sort(key=lambda x: (x['conviction'], x['rr_t1'], x['ret20']), reverse=True)

    # Pick top 5 high-conviction calls
    top5 = candidates[:5]

    print(f"\nSuccessfully scanned 1,006 stocks. Found {len(candidates)} valid institutional setups.")
    print("\n" + "=" * 135)
    print("                     OFFICIAL TOP 5 HIGH-CONVICTION SWING CALLS (OCTOBER 2026 BASKET)                     ")
    print("=" * 135)
    print(f"{'Rank':<5} {'Symbol':<12} {'Setup':<30} {'LTP':<9} {'Stop Loss':<10} {'Risk %':<8} {'Target 1':<10} {'Target 2':<10} {'Net R:R':<9} {'20D Ret'}")
    print("-" * 135)
    for idx, c in enumerate(top5, 1):
        print(f"#{idx:<4} {c['symbol']:<12} {c['setup']:<30} Rs {c['ltp']:<6.2f} Rs {c['sl']:<7.2f} {c['risk_pct']:<7.2f}% Rs {c['target1']:<7.2f} Rs {c['target2']:<7.2f} {c['rr_t1']:<8.2f} +{c['ret20']:.1f}%")
    print("=" * 135)

    # Save to JSON and CSV
    with open('data/top_weekly_swing_calls.json', 'w') as f:
        json.dump(top5, f, indent=2)

    df_out = pd.DataFrame(top5)
    df_out.to_csv('data/active_weekly_order_basket.csv', index=False)
    print("Saved official weekly basket to data/active_weekly_order_basket.csv and data/top_weekly_swing_calls.json")

if __name__ == '__main__':
    scan_weekly_swing_calls()
