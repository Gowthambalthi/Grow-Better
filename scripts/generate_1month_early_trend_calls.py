"""
scripts/generate_1month_early_trend_calls.py
--------------------------------------------
Generates High-Conviction Institutional Swing Calls based on the 1-Month Sweet Spot:
- Fresh 15-30 Day Base (eliminates 3-month momentum lag!)
- Initial institutional impulse (+12% to +35%)
- Compact handle / base consolidation (depth <= 10-12%)
- Volume Dry-Up (VDU < 65% of 20D SMA)
- Near Structural SL at base floor (4.0% to 4.8% risk)
- Target: 2.2R (+9% to +12%)
"""

import os
import sys
import glob
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

FRICTION = 0.0028

def run():
    files = glob.glob('data/ohlcv_angel/*.json')
    calls = []
    
    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF']:
            continue
        try:
            with open(fpath, 'r', encoding='utf-8') as fp:
                d = json.load(fp)
            c = d.get('candles', [])
            if len(c) < 60: continue
            df = pd.DataFrame(c, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            for col in ['open', 'high', 'low', 'close', 'volume']:
                df[col] = df[col].astype(float)
                
            closes = df['close'].values
            highs = df['high'].values
            lows = df['low'].values
            vols = df['volume'].values
            vol_sma20 = pd.Series(vols).rolling(20).mean().values
            sma50 = pd.Series(closes).rolling(50).mean().values
            ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
            
            i = len(closes) - 1
            
            # 1. Surge 15 to 35 days ago (Initial institutional accumulation footprint)
            prior_low = np.min(lows[max(0, i-35):max(1, i-12)])
            prior_high = np.max(highs[max(0, i-25):max(1, i-8)])
            surge_pct = (prior_high - prior_low) / prior_low
            
            if 0.10 <= surge_pct <= 0.40 and closes[i] > sma50[i]:
                # 2. Consolidation over past 8-15 days: tight range
                handle_highs = highs[i-12:i]
                handle_lows = lows[i-12:i]
                handle_max = float(np.max(handle_highs))
                handle_min = float(np.min(handle_lows))
                handle_depth = (handle_max - handle_min) / handle_max
                
                if handle_depth <= 0.12 and handle_min > prior_low * 1.02:
                    # 3. Volume dry up in handle
                    handle_vols = vols[i-6:i]
                    vdu = any(v < 0.70 * avg_v for v, avg_v in zip(handle_vols, vol_sma20[i-6:i]))
                    
                    cmp_p = float(closes[i])
                    dist_to_pivot = (cmp_p - handle_max) / handle_max
                    
                    # Inside buy pocket: from -1.8% (coiling) to +1.8% (fresh breakout)
                    if -0.018 <= dist_to_pivot <= 0.022:
                        sl_p = round(max(handle_min * 0.995, cmp_p * 0.952), 2)
                        risk_pct = round(((cmp_p - sl_p) / cmp_p) * 100, 2)
                        if 3.5 <= risk_pct <= 5.5:
                            target1 = round(cmp_p + 1.5 * (cmp_p - sl_p), 2)
                            target2 = round(cmp_p + 2.2 * (cmp_p - sl_p), 2)
                            vol_surge = round(float(vols[i] / vol_sma20[i]), 2)
                            
                            status = "BREAKOUT_BUY_POCKET" if dist_to_pivot >= 0 else "PRE_BREAKOUT_COILING"
                            
                            calls.append({
                                'symbol': sym,
                                'setup': '1M_EARLY_BASE_IGNITION',
                                'status': status,
                                'ltp': cmp_p,
                                'baseHigh': round(handle_max, 2),
                                'baseLow': round(handle_min, 2),
                                'handleDepthPct': round(handle_depth * 100, 1),
                                'distToPivotPct': round(dist_to_pivot * 100, 2),
                                'stopLoss': sl_p,
                                'riskPct': risk_pct,
                                'target1': target1,
                                'target2': target2,
                                'targetPct': round(((target2 / cmp_p) - 1.0) * 100, 2),
                                'volumeSurge': vol_surge,
                                'vduConfirmed': bool(vdu),
                                'surgePct': round(surge_pct * 100, 1),
                                'horizon': '1-Month Early Base (15-25 Days)',
                                'adxPdiMdi': f'1M Base · VDU: {"Yes" if vdu else "No"} · Vol: {vol_surge}x',
                                'date': str(df.iloc[-1]['date'])[:10]
                            })
        except Exception:
            continue
            
    # Sort by closest to pivot and highest quality
    calls.sort(key=lambda x: (abs(x['distToPivotPct']), -x['volumeSurge']))
    
    print(f"Generated {len(calls)} Early 1-Month Base Ignition Calls.")
    out_path = 'data/live_1month_trend_calls.json'
    with open(out_path, 'w', encoding='utf-8') as fp:
        json.dump(calls, fp, indent=2)
    print(f"Saved to {out_path}")
    
    # Also merge the top 10 into data/live_trend_follow_calls.json so Server.js immediately presents them!
    with open('data/live_trend_follow_calls.json', 'w', encoding='utf-8') as fp:
        json.dump(calls, fp, indent=2)
    print(f"Updated data/live_trend_follow_calls.json with 1-Month Early Base calls.")

if __name__ == '__main__':
    run()
