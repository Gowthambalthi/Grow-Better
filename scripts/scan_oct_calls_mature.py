import os
import json
import numpy as np
import pandas as pd

with open('data/universe_filtered.json') as f:
    u = json.load(f)
large_caps = [s['symbol'] for s in u['stocks'] if s.get('avgTurnoverCr', 0) >= 50.0]

fresh_calls = []

for sym in large_caps:
    poct = f'data/oct_2026_daily/{sym}.json'
    p3y = f'data/ohlcv_3y/{sym}.json'
    candles = []
    if os.path.exists(p3y):
        with open(p3y) as f: candles = json.load(f).get('candles', [])
    if os.path.exists(poct):
        with open(poct) as f:
            oc = json.load(f).get('candles', [])
            if oc and candles:
                l_dt = candles[-1][0][:10]
                candles += [c for c in oc if c[0][:10] > l_dt]
    if len(candles) < 60: continue
    
    mat = np.array([[c[1], c[2], c[3], c[4], c[5]] for c in candles], dtype=np.float64)
    dates = [c[0][:10] for c in candles]
    c, o, h, l, v = mat[:, 3], mat[:, 0], mat[:, 1], mat[:, 2], mat[:, 4]
    n = len(mat)
    
    v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
    v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
    
    tr = np.zeros(n)
    tr[0] = h[0] - l[0]
    tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
    atr = np.convolve(tr, np.ones(14)/14, mode='valid')
    atr = np.pad(atr, (13, 0), constant_values=np.nan)
    
    alpha200 = 2.0 / 201
    ema200 = np.zeros(n)
    ema200[0] = c[0]
    for t in range(1, n): ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
    
    # Check last 10 bars (late Oct 2026)
    for i in range(max(45, n - 10), n):
        cur_c, cur_o, cur_h, cur_l, cur_v = c[i], o[i], h[i], l[i], v[i]
        cur_atr = atr[i]
        sma_v = v_sma[i]
        if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0: continue
        if cur_c < ema200[i]: continue
        
        base_window = mat[max(0, i-40) : i, :]
        ceil = np.max(base_window[:, 1])
        floor = np.min(base_window[:, 2])
        base_depth = (ceil - floor) / ceil
        
        highest_idx = np.argmax(base_window[:, 1])
        ceil_age = 40 - highest_idx
        prior_20d = (cur_c - c[i-20]) / c[i-20]
        touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
        
        # Microstructure
        rng = max(cur_h - cur_l, 1e-4)
        body = cur_c - cur_o
        body_ratio = body / rng
        close_loc = (cur_c - cur_l) / rng
        upper_wick = (cur_h - max(cur_o, cur_c)) / rng
        rvol = cur_v / sma_v if sma_v > 0 else 1.0
        
        if (
            cur_c >= ceil + 0.15 * cur_atr and
            cur_c > cur_o and
            body_ratio >= 0.45 and
            close_loc >= 0.60 and
            upper_wick <= 0.32 and
            0.04 <= base_depth <= 0.18 and
            touches >= 2 and
            ceil_age >= 8 and
            prior_20d <= 0.10 and
            1.5 <= rvol <= 5.5
        ):
            ext_pct = (cur_c - ceil) / ceil * 100
            init_stop = max(cur_l, cur_c - 1.0 * cur_atr)
            risk = cur_c - init_stop
            risk_pct = (risk / cur_c) * 100
            t1 = cur_c + 1.5 * risk
            fresh_calls.append({
                'symbol': sym,
                'signal_date': dates[i],
                'current_close': cur_c,
                'ceiling': ceil,
                'ceil_age': ceil_age,
                'touches': touches,
                'prior_20d_run': prior_20d * 100,
                'rvol': rvol,
                'stop_loss': init_stop,
                'risk_pct': risk_pct,
                'target1': t1,
                'breakeven': cur_c * 1.003
            })

df_fresh = pd.DataFrame(fresh_calls).drop_duplicates(subset=['symbol', 'signal_date'])
print(f"Total Fresh October 2026 Calls matching all rules: {len(df_fresh)}")
for idx, r in df_fresh.sort_values('signal_date', ascending=False).iterrows():
    print(f"[{r['signal_date']}] {r['symbol']:<12} | Close: Rs {r['current_close']:.2f} (Ceil: Rs {r['ceiling']:.2f}) | CeilAge: {r['ceil_age']}b | 20d_Run: {r['prior_20d_run']:+.1f}% | Stop: Rs {r['stop_loss']:.2f} (-{r['risk_pct']:.2f}%) | Target1: Rs {r['target1']:.2f} | RVOL: {r['rvol']:.1f}x")
