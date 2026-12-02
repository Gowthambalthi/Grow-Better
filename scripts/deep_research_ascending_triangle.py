"""
scripts/deep_research_ascending_triangle.py
-------------------------------------------
Deep Empirical Quantitative Research on ASCENDING TRIANGLES in NSE Equities:
1. Discovers and extracts all textbook ascending triangle formations across 997 stocks (3 Years)
2. Studies the exact anatomy of the Winners vs Losers:
   - Where do they form? (Stage 2 trend status, distance above 200 EMA, prior advance %)
   - How are they formed? (Duration, number of ceiling touches, ascending low spacing, volume decay)
   - How do they burst? (Breakout volume surge, range expansion, upper wick %, follow-through)
3. Outputs statistical distributions and identifies the golden institutional rules.
"""

import os, glob, json, math, sys, time
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def analyze_symbol_triangles(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp)['candles']
        if len(c) < 220: return []
        dates = [x[0][:10] for x in c]
        opens = np.array([float(x[1]) for x in c])
        highs = np.array([float(x[2]) for x in c])
        lows = np.array([float(x[3]) for x in c])
        closes = np.array([float(x[4]) for x in c])
        vols = np.array([float(x[5]) for x in c])
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        atr14 = calculate_atr(highs, lows, closes, 14)

        patterns = []

        # Scan for all potential ascending triangle bases (duration 30 to 80 bars)
        for i in range(70, n - 26):
            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0: continue

            # Basic breakout criteria: closing at or above a multi-week ceiling on volume expansion
            if v_now < avg_v * 1.30: continue

            for w in [35, 50, 65, 80]:
                if i < w: continue
                w_h = highs[i - w : i]
                w_l = lows[i - w : i]
                w_v = vols[i - w : i]
                w_c = closes[i - w : i]

                ceil = np.max(w_h)
                floor = np.min(w_l)
                depth = (ceil - floor) / ceil
                if depth < 0.08 or depth > 0.35: continue

                # Breakout condition: current close breaks ceiling
                if not (c_now > ceil and closes[i-1] <= ceil * 1.010):
                    continue

                # Detect touches at resistance (within 2.5% of ceil)
                r_touches = []
                for p in range(2, w - 2):
                    if w_h[p] >= ceil * 0.975 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p+1]:
                        if len(r_touches) == 0 or (p - r_touches[-1] >= 5):
                            r_touches.append(p)

                # Detect swing lows
                s_lows = []
                for p in range(2, w - 2):
                    if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                        if len(s_lows) == 0 or (p - s_lows[-1]['idx'] >= 5):
                            s_lows.append({'idx': p, 'price': w_l[p], 'vol': w_v[p]})

                if len(r_touches) >= 2 and len(s_lows) >= 2:
                    first_low = s_lows[0]['price']
                    last_low = s_lows[-1]['price']

                    # Pure ascending check: final low is higher than first low
                    if last_low <= first_low * 1.015: continue

                    # Contraction measurement: spread between ceiling and low
                    first_spread = ceil - first_low
                    last_spread = ceil - last_low
                    contraction_ratio = last_spread / first_spread if first_spread > 0 else 1.0

                    # Preceding trend (prior 100 bars)
                    prior_min = np.min(lows[max(0, i-100):max(1, i-25)])
                    prior_gain = (closes[i] - prior_min) / prior_min

                    # Volume dry-up on the pullbacks
                    pullback_vols = [p['vol'] for p in s_lows]
                    mean_pullback_vol = np.mean(pullback_vols)
                    vdu_ratio = mean_pullback_vol / np.mean(w_v)

                    # Breakout candle characteristics
                    bo_rng = highs[i] - lows[i]
                    bo_close_pos = (c_now - lows[i]) / bo_rng if bo_rng > 0 else 0.5
                    bo_vol_mult = v_now / avg_v
                    bo_rng_mult = bo_rng / atr14[i] if atr14[i] > 0 else 1.0
                    dist_to_ema20 = (c_now - ema20[i]) / ema20[i]
                    dist_to_ema200 = (c_now - ema200[i]) / ema200[i] if ema200[i] > 0 else 0

                    # Relative Strength vs Nifty
                    dt = dates[i]
                    rs_60 = 0.0
                    if i >= 60 and dt in n_map and dates[i-60] in n_map:
                        s_r = (c_now - closes[i-60]) / closes[i-60]
                        n_r = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                        rs_60 = (s_r - n_r) * 100.0

                    # Forward simulation: 25 bars post-breakout
                    entry_p = opens[i+1] if i + 1 < n else closes[i]
                    future_closes = closes[i+1 : min(i+26, n)]
                    future_highs = highs[i+1 : min(i+26, n)]
                    future_lows = lows[i+1 : min(i+26, n)]

                    max_gain = (np.max(future_highs) - entry_p) / entry_p * 100.0 if len(future_highs) > 0 else 0.0
                    max_drawdown = (np.min(future_lows) - entry_p) / entry_p * 100.0 if len(future_lows) > 0 else 0.0
                    close_25 = (future_closes[-1] - entry_p) / entry_p * 100.0 if len(future_closes) > 0 else 0.0

                    # Successful breakout classification
                    is_big_winner = bool(max_gain >= 12.0 and max_drawdown > -6.0)
                    is_winner = bool(max_gain >= 6.5 and max_drawdown > -5.0)
                    is_failed = bool(max_drawdown <= -5.0 and max_gain < 5.0)

                    patterns.append({
                        'sym': sym,
                        'date': dates[i],
                        'ceil': round(float(ceil), 2),
                        'depth_pct': round(float(depth * 100), 2),
                        'duration_bars': w,
                        'r_touches': len(r_touches),
                        's_lows_count': len(s_lows),
                        'contraction_ratio': round(float(contraction_ratio), 3),
                        'prior_gain_pct': round(float(prior_gain * 100), 1),
                        'vdu_ratio': round(float(vdu_ratio), 3),
                        'bo_close_pos': round(float(bo_close_pos), 3),
                        'bo_vol_mult': round(float(bo_vol_mult), 2),
                        'bo_rng_mult': round(float(bo_rng_mult), 2),
                        'dist_to_ema20': round(float(dist_to_ema20 * 100), 1),
                        'dist_to_ema200': round(float(dist_to_ema200 * 100), 1),
                        'rs_60': round(float(rs_60), 1),
                        'max_gain_pct': round(float(max_gain), 2),
                        'max_dd_pct': round(float(max_drawdown), 2),
                        'is_winner': is_winner,
                        'is_big_winner': is_big_winner,
                        'is_failed': is_failed
                    })
                    break # Take longest match

        return patterns
    except Exception as e:
        return []

def main():
    t0 = time.time()
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    print(f"Deep Research: Mining and extracting Ascending Triangles across {len(files)} stocks...")

    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(analyze_symbol_triangles, files))

    data = [p for sub in res for p in sub]
    print(f"Total Ascending Triangle Candidates Discovered: {len(data)} (in {time.time()-t0:.2f}s)")

    df = pd.DataFrame(data)
    with open("data/ascending_triangle_deep_study.json", "w") as f:
        json.dump(data, f, indent=2)

    winners = df[df['is_winner'] == True]
    losers = df[df['is_failed'] == True]
    big_winners = df[df['is_big_winner'] == True]

    print("\n" + "=" * 90)
    print(f"  ASCENDING TRIANGLE QUANTITATIVE ANATOMY: WINNERS VS LOSERS")
    print("=" * 90)
    print(f"  Total Extracted Samples : {len(df)}")
    print(f"  Winners (>= +6.5% run)  : {len(winners)} ({len(winners)/len(df)*100:.1f}%)")
    print(f"  Big Winners (>= +12.0%) : {len(big_winners)} ({len(big_winners)/len(df)*100:.1f}%)")
    print(f"  Failed (Stopped out)    : {len(losers)} ({len(losers)/len(df)*100:.1f}%)")

    features = [
        ('prior_gain_pct', 'Prior Trend Advance (%)', 'Higher is better (Stage 2)'),
        ('dist_to_ema200', 'Distance to 200 EMA (%)', 'Base above rising 200 EMA'),
        ('dist_to_ema20', 'Distance to 20 EMA (%)', 'Overextension risk if > 8%'),
        ('rs_60', '60-Day Relative Strength vs NIFTY (%)', 'Institutional sponsorship'),
        ('contraction_ratio', 'Spread Contraction Ratio (Spread_Last / Spread_First)', 'Lower means tighter squeeze'),
        ('vdu_ratio', 'Pullback Volume Dry-Up Ratio (Low Vol / Base Vol)', 'Lower means less supply on dips'),
        ('bo_vol_mult', 'Breakout Candle Volume Multiplier (x SMA20)', 'Higher means institutional burst'),
        ('bo_rng_mult', 'Breakout Candle Range Multiplier (x ATR14)', 'Higher means true range expansion'),
        ('bo_close_pos', 'Breakout Candle Close Position (0=Low, 1=High)', 'Upper 25% (> 0.75)'),
        ('depth_pct', 'Base Depth (%)', 'Optimal depth range'),
        ('duration_bars', 'Base Duration (Daily Bars)', 'Consolidation time')
    ]

    print("\n" + "-" * 90)
    print(f"{'Feature':<30} | {'Winners (Mean)':<15} | {'Losers (Mean)':<15} | {'Discriminant Delta':<18}")
    print("-" * 90)

    for col, label, note in features:
        w_m = winners[col].mean() if len(winners) else 0
        l_m = losers[col].mean() if len(losers) else 0
        diff = w_m - l_m
        print(f"{label:<30} | {w_m:<15.2f} | {l_m:<15.2f} | {diff:+15.2f} ({note})")

    print("-" * 90)

if __name__ == '__main__':
    main()
