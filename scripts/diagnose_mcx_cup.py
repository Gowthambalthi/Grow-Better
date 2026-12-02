import json
import numpy as np
import pandas as pd

d = json.load(open('data/ohlcv_angel/MCX.json'))['candles']
dates = [x[0] for x in d]
opens = np.array([float(x[1]) for x in d])
highs = np.array([float(x[2]) for x in d])
lows = np.array([float(x[3]) for x in d])
closes = np.array([float(x[4]) for x in d])
vols = np.array([float(x[5]) for x in d])
n = len(dates)

ema20 = pd.Series(closes).ewm(span=20).mean().values
ema50 = pd.Series(closes).ewm(span=50).mean().values
ema200 = pd.Series(closes).ewm(span=200).mean().values
vol_sma20 = pd.Series(vols).rolling(20).mean().values

print(f"Total MCX bars: {n}, from {dates[0]} to {dates[-1]}")

# Let's inspect what happens around November 3, 4, 5
target_dates = ['2026-11-02', '2026-11-03', '2026-11-04', '2026-11-05']
for td in target_dates:
    if td not in dates: continue
    i = dates.index(td)
    print(f"\n==================== CHECKING MCX ON {td} (idx={i}) ====================")
    c_now = closes[i]
    v_now = vols[i]
    avg_v = vol_sma20[i - 1]
    print(f"Close: {c_now}, Vol: {v_now:,.0f}, AvgVol: {avg_v:,.0f}, Ratio: {v_now/avg_v:.2f}")
    print(f"EMA20: {ema20[i]:.1f}, EMA50: {ema50[i]:.1f}, EMA200: {ema200[i]:.1f}")
    
    # Check filters:
    print("1. Vol surge (>=1.5x):", v_now >= avg_v * 1.50)
    print("2. EMA Trend (c >= ema50 and ema20 >= ema50):", c_now >= ema50[i] and ema20[i] >= ema50[i])
    print("3. EMA200 extension (c <= ema200*1.45):", c_now <= ema200[i] * 1.45, f"({c_now/ema200[i]:.2f}x)")
    
    rng = highs[i] - lows[i]
    upper_35 = (highs[i] - c_now) / rng <= 0.35 if rng > 0 else False
    print("4. Upper 35% close:", upper_35, f"((High-Close)/Rng = {(highs[i]-c_now)/rng:.2f})" if rng>0 else "")
    
    min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
    prior_gain = (closes[i] - min_prior) / min_prior
    print("5. Prior advance (>=20%):", prior_gain >= 0.20, f"({prior_gain*100:.1f}%)")
    
    # Now check Cup & Handle search
    match_found = False
    reasons = []
    for clen in [45, 55, 65, 75, 85, 95, 110, 120]:
        for hlen in [5, 8, 10, 15, 20]:
            tot = clen + hlen
            if i < tot: continue
            cs = i - tot
            ce = i - hlen
            lr = np.max(highs[cs : cs + 15])
            l_idx = cs + np.argmax(highs[cs : cs + 15])
            rr = np.max(highs[ce - 10 : ce + 1])
            r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])
            rim = max(lr, rr)
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            depth = (rim - cup_bot) / rim
            
            h_highs = highs[ce : i]
            h_lows = lows[ce : i]
            h_bot = np.min(h_lows)
            h_depth = (rim - h_bot) / rim
            
            cup_vol = np.mean(vols[cs:ce])
            h_vol = np.mean(vols[ce:i])
            
            cond_r_dist = (r_idx - l_idx >= 18)
            cond_rim_sym = (abs(rr - lr) / lr <= 0.05) # relax slightly to see
            cond_depth = (0.10 <= depth <= 0.40)
            cond_handle = (h_depth <= depth * 0.55)
            cond_vdu = (h_vol <= cup_vol * 1.15)
            cond_breakout = (c_now > rim)
            
            if cond_r_dist and cond_depth and cond_breakout:
                print(f"Potential Match: clen={clen}, hlen={hlen} | LeftRim={lr:.1f}({dates[l_idx]}), RightRim={rr:.1f}({dates[r_idx]}), RimDiff={abs(rr-lr)/lr*100:.1f}%, Depth={depth*100:.1f}%, HandleDepth={h_depth*100:.1f}%, H_Vol/Cup_Vol={h_vol/cup_vol:.2f}")
                match_found = True
                
    if not match_found:
        print("No Cup & Handle parameter matched. Let's see the geometry:")
        # Look back from i to find the highest point in May/June
        recent_high_idx = np.argmax(highs[i-130:i-20]) + (i-130)
        print(f"Major High in window: {highs[recent_high_idx]:.1f} on {dates[recent_high_idx]} (bars ago: {i-recent_high_idx})")
        # Look for the low between then and now
        bot_idx = np.argmin(lows[recent_high_idx:i-15]) + recent_high_idx
        print(f"Lowest bottom: {lows[bot_idx]:.1f} on {dates[bot_idx]} (bars ago: {i-bot_idx})")
        print(f"Cup depth: {(highs[recent_high_idx] - lows[bot_idx]) / highs[recent_high_idx] * 100:.1f}%")
