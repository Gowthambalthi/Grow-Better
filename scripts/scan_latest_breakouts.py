import os
import json
import numpy as np
import pandas as pd

def scan_latest_oct_nov_breakouts():
    print("Scanning October/November 2026 Daily Tape for Active Breakout Calls...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    stocks_meta = {s['symbol']: s for s in u['stocks']}
    
    # We want Large Cap stocks (>= 50 Cr daily turnover)
    large_caps = [s['symbol'] for s in u['stocks'] if s.get('avgTurnoverCr', 0) >= 50.0]
    print(f"Scanning {len(large_caps)} Large Cap liquid stocks...", flush=True)
    
    active_candidates = []
    
    for sym in large_caps:
        p3y = f'data/ohlcv_3y/{sym}.json'
        poct = f'data/oct_2026_daily/{sym}.json'
        
        candles = []
        if os.path.exists(p3y):
            with open(p3y) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            
        if os.path.exists(poct):
            with open(poct) as f:
                od = json.load(f)
            oc = od.get('candles', [])
            if oc and candles:
                last_3y_date = candles[-1][0][:10]
                candles += [c for c in oc if c[0][:10] > last_3y_date]
                
        if len(candles) < 60:
            continue
            
        mat = np.array([[c[1], c[2], c[3], c[4], c[5]] for c in candles], dtype=np.float64)
        dates = [c[0][:10] for c in candles]
        n = len(mat)
        
        c = mat[:, 3]
        o = mat[:, 0]
        h = mat[:, 1]
        l = mat[:, 2]
        v = mat[:, 4]
        
        # Vol SMA20
        v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
        v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
        
        # ATR14
        tr = np.zeros(n)
        tr[0] = h[0] - l[0]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
        atr = np.convolve(tr, np.ones(14)/14, mode='valid')
        atr = np.pad(atr, (13, 0), constant_values=np.nan)
        
        # 20 EMA & 200 EMA
        alpha20 = 2.0 / 21
        ema20 = np.zeros(n)
        ema20[0] = c[0]
        for t in range(1, n):
            ema20[t] = alpha20 * c[t] + (1 - alpha20) * ema20[t-1]
            
        alpha200 = 2.0 / 201
        ema200 = np.zeros(n)
        ema200[0] = c[0]
        for t in range(1, n):
            ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
            
        # Inspect the last 10 trading bars (late October 2026)
        for i in range(max(45, n - 10), n):
            sig_date = dates[i]
            cur_c, cur_o, cur_h, cur_l, cur_v = c[i], o[i], h[i], l[i], v[i]
            cur_atr = atr[i]
            sma_v = v_sma[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if cur_c < ema200[i]:
                continue
                
            base_window = mat[max(0, i-40) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            if not (0.04 <= base_depth <= 0.20):
                continue
            if cur_h < ceil:
                continue
                
            touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
            if touches < 2:
                continue
                
            rng = max(cur_h - cur_l, 1e-4)
            body = cur_c - cur_o
            body_ratio = body / rng
            close_loc = (cur_c - cur_l) / rng
            upper_wick = (cur_h - max(cur_o, cur_c)) / rng
            rvol = cur_v / sma_v if sma_v > 0 else 1.0
            
            # Penetration
            if cur_c < ceil + 0.15 * cur_atr:
                continue
            if cur_c <= cur_o or body_ratio < 0.45 or close_loc < 0.60 or upper_wick > 0.35:
                continue
                
            # Anti-Exhaustion Volume Sweet Spot: 2.0x to 6.0x
            if rvol < 1.8 or rvol > 6.5:
                continue
                
            # Check extension from ceiling
            ext_pct = (cur_c - ceil) / ceil * 100
            if ext_pct > 3.0:
                continue
                
            # Initial stop: max(Low, Close - 1.0 ATR)
            init_stop = max(cur_l, cur_c - 1.0 * cur_atr)
            risk = cur_c - init_stop
            t1 = cur_c + 1.5 * risk
            
            active_candidates.append({
                'symbol': sym,
                'signal_date': sig_date,
                'bar_index_from_end': n - 1 - i,
                'current_close': cur_c,
                'ceiling': ceil,
                'base_floor': floor,
                'base_depth_pct': base_depth * 100,
                'touches': touches,
                'rvol': rvol,
                'ext_pct': ext_pct,
                'stop_loss': init_stop,
                'risk_pct': (risk / cur_c) * 100,
                'target1_1_5r': t1,
                'breakeven_stop': cur_c * 1.003,
                'ema20': ema20[i]
            })

    df_act = pd.DataFrame(active_candidates).drop_duplicates(subset=['symbol', 'signal_date'])
    print(f"\nFound {len(df_act)} High-Conviction Breakout Calls in Late October 2026 Tape:")
    for idx, r in df_act.sort_values('signal_date', ascending=False).iterrows():
        print(f"[{r['signal_date']}] {r['symbol']:<12} | Close: Rs {r['current_close']:.2f} (Ceil: Rs {r['ceiling']:.2f}, +{r['ext_pct']:.1f}%) | Stop: Rs {r['stop_loss']:.2f} (-{r['risk_pct']:.2f}%) | Target1 (+1.5R): Rs {r['target1_1_5r']:.2f} | RVOL: {r['rvol']:.1f}x | 20EMA: Rs {r['ema20']:.2f}")

if __name__ == '__main__':
    scan_latest_oct_nov_breakouts()
