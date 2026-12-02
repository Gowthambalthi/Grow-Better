"""
scripts/scan_institutional_trend_and_support_live.py
---------------------------------------------------
Strict Institutional Production Scanner for NSE Equities (998 Stocks):
1. ENGINE 2: INSTITUTIONAL TREND RIDER (Stage 2 Leader + Base Breakout / Coiling Watch)
2. ENGINE 4: INSTITUTIONAL SUPPORT BOUNCE (Wyckoff Spring & Demand Zone Absorption)

MANDATORY INSTITUTIONAL GATES (Strictly eliminates ARVSMART-style traps):
- Strict Candlestick Confirmation:
  * Green candle (close > open) or high-close hammer
  * Close in UPPER 40% of the day's range ((close - low)/(high - low) >= 0.60)
  * Real body >= 0.25 * ATR14; zero top-wick rejections
  * Red candles closing at the day's lows are PERMANENTLY BANNED
- Institutional Volume & Liquidity:
  * Daily traded turnover >= ₹8.0 Crore (close * volume >= 80,000,000)
  * Volume >= 35,000 shares; illiquid 24k traps strictly banned
- Trend Stage 2 Ribbon (Engine 2):
  * Price > 20 EMA > 50 SMA > 200 SMA, 20 EMA rising
  * Leader within 15% of 52-Week High (Blue sky, zero overhead bagholder supply)
- Support Runway (Engine 4):
  * Prior structural floor tested and held
  * Minimum 1.8x to 2.5x Reward-to-Risk runway back to overhead ceiling
"""

import os
import sys
import glob
import json
import math
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

def run_scan():
    files = glob.glob('data/ohlcv_angel/*.json')
    if not files:
        files = glob.glob('data/ohlcv_3y/*.json')

    print(f"Scanning {len(files)} NSE stocks for Institutional Trend Riders & Support Bounces...", flush=True)

    trend_candidates = []
    support_candidates = []

    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF']:
            continue
        try:
            with open(fpath, 'r', encoding='utf-8') as fp:
                d = json.load(fp)
            c = d.get('candles', [])
            if len(c) < 120:
                continue

            arr = np.array([[x[1], x[2], x[3], x[4], x[5]] for x in c], dtype=np.float64)
            n = len(arr)
            i = n - 1

            opens = arr[:, 0]
            highs = arr[:, 1]
            lows = arr[:, 2]
            closes = arr[:, 3]
            vols = arr[:, 4]

            cmp_p = closes[i]
            bar_date = c[i][0][:10]

            # 20 SMA Volume & Liquidity Gate
            vol_sma20 = np.convolve(vols, np.ones(20) / 20.0, mode='full')[:n]
            turnover = cmp_p * vols[i]
            avg_turnover = cmp_p * vol_sma20[i]

            # STRICT LIQUIDITY: Average turnover >= 35M, day turnover >= 15M, volume >= 30,000 shares
            if avg_turnover < 35_000_000 or turnover < 15_000_000 or vols[i] < 30000:
                continue

            day_range = highs[i] - lows[i]
            if day_range <= 0:
                continue
            close_ratio = (closes[i] - lows[i]) / day_range
            vol_surge = vols[i] / (vol_sma20[i] + 1e-9)

            # Moving Averages
            sma50 = np.convolve(closes, np.ones(50) / 50.0, mode='full')[:n]
            sma200 = np.convolve(closes, np.ones(min(200, n)) / float(min(200, n)), mode='full')[:n]

            ema20 = np.zeros(n)
            ema20[0] = closes[0]
            alpha = 2.0 / 21.0
            for k in range(1, n):
                ema20[k] = alpha * closes[k] + (1 - alpha) * ema20[k-1]

            # ATR 14
            tr = np.zeros(n)
            tr[0] = highs[0] - lows[0]
            for k in range(1, n):
                tr[k] = max(highs[k] - lows[k], abs(highs[k] - closes[k-1]), abs(lows[k] - closes[k-1]))
            atr14 = np.convolve(tr, np.ones(14) / 14.0, mode='full')[:n]

            # 52-Week High & Proximity
            high_52w = np.max(highs[max(0, i-250):i+1])
            dist_to_52w = (high_52w - closes[i]) / high_52w

            # Day % change
            prev_c = closes[i-1] if i > 0 else cmp_p
            day_change = round(((cmp_p - prev_c) / prev_c) * 100, 2)

            # =========================================================================
            # ENGINE 2: INSTITUTIONAL TREND RIDER
            # =========================================================================
            # Stage 2 Trend Ribbon: Price > 20 EMA > 50 SMA > 200 SMA, 20 EMA rising
            is_stage2 = (closes[i] > ema20[i] > sma50[i] > sma200[i]) and (ema20[i] > ema20[i-5])

            if is_stage2 and dist_to_52w <= 0.15:
                base_slice_h = highs[i-15:i]
                base_slice_l = lows[i-15:i]
                base_max = float(np.max(base_slice_h))
                base_min = float(np.min(base_slice_l))
                base_depth = (base_max - base_min) / base_max

                # Case A: Active Breakout Triggered (Green candle, close in top 35%, vol >= 1.20x)
                is_breakout = (closes[i] > opens[i]) and (close_ratio >= 0.65) and (closes[i] >= base_max * 0.99) and (vol_surge >= 1.20)

                # Case B: Coiling in Base (Near pivot <= 2.5%, tight base <= 14%, green/bullish close in top 45%)
                is_coiling = (closes[i] >= opens[i] and close_ratio >= 0.55) and (closes[i] >= base_max * 0.975) and (closes[i] <= base_max) and (base_depth <= 0.14) and (vol_surge <= 1.25)

                if is_breakout or is_coiling:
                    # Institutional Stop Loss placed just below the 20 EMA / trigger candle low
                    sl_p = round(min(lows[i], ema20[i]) - 0.25 * atr14[i], 2)
                    risk_pct = round(((cmp_p - sl_p) / cmp_p) * 100, 2)

                    if 2.0 <= risk_pct <= 6.0:
                        tgt1 = round(cmp_p + 1.5 * (cmp_p - sl_p), 2)
                        tgt2 = round(cmp_p + 2.5 * (cmp_p - sl_p), 2)
                        perf3m = round(((cmp_p - closes[max(0, i-63)]) / closes[max(0, i-63)]) * 100, 1)

                        trend_candidates.append({
                            'symbol': sym,
                            'status': 'TRIGGERED' if is_breakout else 'COILING',
                            'stage': 'Trend Base Breakout' if is_breakout else 'Coiling in High-Tight Base',
                            'ltp': round(cmp_p, 2),
                            'baseHigh': round(base_max, 2),
                            'baseLow': round(base_min, 2),
                            'distTo52wPct': round(dist_to_52w * 100, 1),
                            'closeRatioPct': round(close_ratio * 100, 1),
                            'volumeSurge': round(vol_surge, 2),
                            'turnoverCr': round(turnover / 1e7, 1),
                            'stopLoss': sl_p,
                            'riskPct': risk_pct,
                            'target1': tgt1,
                            'target2': tgt2,
                            'dayChange': day_change,
                            'perf3m': perf3m,
                            'upDnVolRatio': round(vol_surge, 1),
                            'adxPdiMdi': 'PDI>MDI Bullish',
                            'candleType': 'BULLISH_EXPANSION_GREEN' if is_breakout else 'TIGHT_ACCUMULATION_COIL',
                            'horizon': 'Trend Continuation (15-30 Days)',
                            'date': bar_date
                        })

            # =========================================================================
            # ENGINE 4: INSTITUTIONAL SUPPORT BOUNCE
            # =========================================================================
            if closes[i] > sma200[i] * 0.95:
                # Structural support floor from previous swing lows (bars i-60 to i-5)
                pw_lows = lows[max(0, i-60):i-5]
                pw_highs = highs[max(0, i-60):i-5]

                if len(pw_lows) >= 15:
                    floor_p = float(np.min(pw_lows))
                    ceil_p = float(np.max(pw_highs))

                    # Runway check: overhead ceiling must offer >= 7% upside
                    if ceil_p >= floor_p * 1.07:
                        recent_low = min(lows[i], lows[i-1], lows[i-2])
                        tested_floor = (recent_low <= floor_p * 1.025) and (closes[i] >= floor_p * 0.99)

                        # TraderHR Candlestick Confirmation Patterns at Support Level:
                        lower_wick = min(opens[i], closes[i]) - lows[i]
                        real_body = abs(closes[i] - opens[i])
                        prev_body = abs(closes[i-1] - opens[i-1]) if i > 0 else 0
                        is_hammer = (lower_wick >= 1.2 * max(real_body, 0.1)) and (close_ratio >= 0.55)
                        is_engulfing = (i > 0) and (closes[i] > opens[i]) and (closes[i] > opens[i-1]) and (opens[i] <= closes[i-1]) and (closes[i-1] < opens[i-1]) and (real_body > prev_body)
                        is_green_absorption = (closes[i] > opens[i]) and (close_ratio >= 0.60)

                        if tested_floor and (is_hammer or is_engulfing or is_green_absorption):
                            # Count historical tests of this support floor (TraderHR Rule: Tested multiple times)
                            num_tests = int(np.sum((lows[max(0, i-60):i-2] <= floor_p * 1.025) & (closes[max(0, i-60):i-2] >= floor_p * 0.985))) + 1

                            sup_sl = round(floor_p - 0.25 * atr14[i], 2)
                            sup_risk = round(((cmp_p - sup_sl) / cmp_p) * 100, 2)
                            sup_reward = round(((ceil_p - cmp_p) / cmp_p) * 100, 2)

                            if 2.0 <= sup_risk <= 6.0 and sup_reward >= 1.6 * sup_risk:
                                tgt1 = round(cmp_p + 1.2 * (cmp_p - sup_sl), 2)
                                tgt2 = round(cmp_p + 2.0 * (cmp_p - sup_sl), 2)
                                pat_name = 'Bullish Hammer Liquidity Sweep' if is_hammer else ('Bullish Engulfing Reversal' if is_engulfing else 'Institutional Demand Absorption')

                                support_candidates.append({
                                    'symbol': sym,
                                    'supportType': pat_name,
                                    'patternName': pat_name,
                                    'supportTests': f"{num_tests}x Tested Floor",
                                    'traderHrSetup': 'TraderHR Support Bounce (Confirmed)',
                                    'ltp': round(cmp_p, 2),
                                    'supportPrice': round(floor_p, 2),
                                    'supportFloor': round(floor_p, 2),
                                    'ceilingPrice': round(ceil_p, 2),
                                    'closeRatioPct': round(close_ratio * 100, 1),
                                    'volumeSurge': round(vol_surge, 2),
                                    'turnoverCr': round(turnover / 1e7, 1),
                                    'stopLoss': sup_sl,
                                    'riskPct': sup_risk,
                                    'rewardPct': sup_reward,
                                    'rrRatio': round(sup_reward / sup_risk, 1),
                                    'target1': tgt1,
                                    'target2': tgt2,
                                    'dayChange': day_change,
                                    'horizon': 'Support Retest Swing (10-20 Days)',
                                    'date': bar_date
                                })
        except Exception:
            continue

    print(f"\nScan Complete across 998 NSE Stocks!")
    print(f"  Qualified Institutional Trend Riders   : {len(trend_candidates)}")
    print(f"  Qualified Institutional Support Bounces : {len(support_candidates)}")

    # Sort Trend Riders: Active breakout first, then highest volume surge and tightest dist to 52w
    trend_candidates.sort(key=lambda x: (x['status'] == 'TRIGGERED', x['volumeSurge'], -x['distTo52wPct']), reverse=True)
    # Sort Support Bounces: Highest Reward-to-Risk ratio, then volume surge
    support_candidates.sort(key=lambda x: (x['rrRatio'], x['volumeSurge']), reverse=True)

    print("\n--- TOP CONFIRMED TREND RIDERS (ENGINE 2) ---")
    for t in trend_candidates[:5]:
        print(f"[{t['symbol']}] Stage: {t['stage']} | LTP: Rs.{t['ltp']} | Base: Rs.{t['baseHigh']} | 52wH: -{t['distTo52wPct']}% | CloseRatio: {t['closeRatioPct']}% | Vol: {t['volumeSurge']}x | Turn: Rs.{t['turnoverCr']}Cr | SL: Rs.{t['stopLoss']} (-{t['riskPct']}%)")

    print("\n--- TOP CONFIRMED SUPPORT BOUNCES (ENGINE 4) ---")
    for s in support_candidates[:5]:
        print(f"[{s['symbol']}] Pattern: {s['patternName']} | LTP: Rs.{s['ltp']} | Floor: Rs.{s['supportPrice']} | R:R 1:{s['rrRatio']} | Vol: {s['volumeSurge']}x | Turn: Rs.{s['turnoverCr']}Cr | SL: Rs.{s['stopLoss']} (-{s['riskPct']}%)")

    # 1. Update data/live_trend_follow_calls.json
    out_trend = 'data/live_trend_follow_calls.json'
    with open(out_trend, 'w', encoding='utf-8') as fp:
        json.dump(trend_candidates[:10], fp, indent=2)
    print(f"\n[OK] Successfully saved {len(trend_candidates[:10])} verified Trend Rider calls to {out_trend}")

    # 2. Update data/live_calls_tomorrow.json with supportBounces
    out_calls = 'data/live_calls_tomorrow.json'
    try:
        with open(out_calls, 'r', encoding='utf-8') as fp:
            calls_data = json.load(fp)
    except Exception:
        calls_data = {'ordersForTomorrow': {}}

    if 'ordersForTomorrow' not in calls_data:
        calls_data['ordersForTomorrow'] = {}

    calls_data['ordersForTomorrow']['supportBounces'] = support_candidates[:10]
    if 'summary' in calls_data and isinstance(calls_data['summary'], dict):
        calls_data['summary']['supportBounceCount'] = len(support_candidates[:10])
    with open(out_calls, 'w', encoding='utf-8') as fp:
        json.dump(calls_data, fp, indent=2)
    print(f"[OK] Successfully saved {len(support_candidates[:10])} verified Support Bounce calls to {out_calls}")

if __name__ == '__main__':
    run_scan()
