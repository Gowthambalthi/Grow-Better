import json
import numpy as np

for sym in ['INDUSINDBK', 'TITAN']:
    with open(f'data/ohlcv_3y/{sym}.json') as f:
        d = json.load(f)
    candles = d.get('candles', [])
    mat = np.array([[c[1], c[2], c[3], c[4], c[5]] for c in candles], dtype=np.float64)
    dates = [c[0][:10] for c in candles]
    c, o, h, l, v = mat[:, 3], mat[:, 0], mat[:, 1], mat[:, 2], mat[:, 4]
    
    v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
    v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
    
    tr = np.zeros(len(c))
    tr[0] = h[0] - l[0]
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr = np.convolve(tr, np.ones(14)/14, mode='valid')
    atr = np.pad(atr, (13, 0), constant_values=np.nan)
    
    alpha200 = 2.0 / 201
    ema200 = np.zeros(len(c))
    ema200[0] = c[0]
    for t in range(1, len(c)):
        ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
        
    print(f"\n==================== {sym} ====================")
    for i in range(50, len(c) - 20):
        dt = dates[i]
        if not ('2026-06' in dt or '2026-07' in dt or '2026-08' in dt):
            continue
            
        cur_c, cur_o, cur_h, cur_l, cur_v = c[i], o[i], h[i], l[i], v[i]
        cur_atr = atr[i]
        cur_vsma = v_sma[i]
        
        # 40-bar base window
        base_window = mat[max(0, i-40) : i, :]
        ceil = np.max(base_window[:, 1])
        floor = np.min(base_window[:, 2])
        base_depth = (ceil - floor) / ceil
        
        # Ceil age: when was the highest point of the base formed?
        highest_bar_idx = np.argmax(base_window[:, 1]) # index inside [0..39]
        ceil_age = 40 - highest_bar_idx # how many bars ago was the ceiling high set
        
        # Runaway check: price move over the last 20 bars
        prior_20d_pct = (cur_c - c[i-20]) / c[i-20]
        
        # Candle shape
        rng = max(cur_h - cur_l, 1e-4)
        body = cur_c - cur_o
        body_ratio = body / rng
        close_loc = (cur_c - cur_l) / rng
        upper_wick = (cur_h - max(cur_o, cur_c)) / rng
        rvol = cur_v / cur_vsma if cur_vsma > 0 else 1.0
        
        touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
        
        # Condition for Clean Base Breakout:
        # 1. Close > Ceil
        # 2. Base Depth <= 18%
        # 3. Touches >= 2
        # 4. Ceil Age >= 8 (The ceiling must be an established level from at least 8 bars ago, not set yesterday!)
        # 5. Anti-Runaway: prior 20-day run <= 10% (stock must NOT be in an ongoing +15% vertical sprint!)
        # 6. RVOL >= 1.5x (allows 03 Jul at 1.67x)
        # 7. Strong green candle
        
        is_breakout = (
            cur_c >= ceil + 0.15 * cur_atr and
            cur_c > cur_o and
            body_ratio >= 0.50 and
            close_loc >= 0.65 and
            upper_wick <= 0.30 and
            0.04 <= base_depth <= 0.18 and
            touches >= 2 and
            ceil_age >= 8 and
            prior_20d_pct <= 0.10 and
            1.5 <= rvol <= 6.0
        )
        
        if is_breakout:
            print(f"--> [BREAKOUT DETECTED] {dt} | Close: {cur_c:.2f} | Ceil: {ceil:.2f} | RVOL: {rvol:.2f}x | Ceil_Age: {ceil_age} bars | Prior 20d Run: {prior_20d_pct*100:+.1f}% | Touches: {touches}")
        elif cur_c > ceil and rvol >= 1.5:
            reasons = []
            if ceil_age < 8: reasons.append(f"Ceil too fresh ({ceil_age} bars ago)")
            if prior_20d_pct > 0.10: reasons.append(f"Runaway trend ({prior_20d_pct*100:+.1f}% in 20d)")
            if touches < 2: reasons.append(f"Only {touches} touches")
            print(f"    [REJECTED] {dt} | Close: {cur_c:.2f} | Ceil: {ceil:.2f} | RVOL: {rvol:.2f}x | Reasons: {', '.join(reasons)}")
