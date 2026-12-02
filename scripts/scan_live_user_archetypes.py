import os
import json
import glob
import pandas as pd
import numpy as np

from breakout_classifier import classify_breakout_candle

def scan_live_market_archetypes():
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    print(f"Scanning latest market tape for all {len(symbols)} liquid NSE stocks with 3-State Classifier...")
    
    real_breakouts = []
    fake_breakouts = []
    breakout_attempts = []
    support_bounces = []
    
    for sym in symbols:
        p_3y = f"data/ohlcv_3y/{sym}.json"
        p_tape = f"data/ohlcv_1m_tape14/{sym}.json"
        
        candles = []
        if os.path.exists(p_3y):
            try:
                with open(p_3y) as f:
                    candles = json.load(f).get('candles', [])
            except:
                pass
                
        # Tape bars
        tape_daily = {}
        if os.path.exists(p_tape):
            try:
                with open(p_tape) as f:
                    tc = json.load(f).get('candles', [])
                for b in tc:
                    d = b[0].split()[0]
                    o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
                    if d not in tape_daily:
                        tape_daily[d] = {'d': d, 'o': o, 'h': h, 'l': l, 'c': c, 'v': v}
                    else:
                        tape_daily[d]['h'] = max(tape_daily[d]['h'], h)
                        tape_daily[d]['l'] = min(tape_daily[d]['l'], l)
                        tape_daily[d]['c'] = c
                        tape_daily[d]['v'] += v
            except:
                pass
                
        if not candles and not tape_daily:
            continue
            
        # Merge daily candles
        merged = {}
        for c in candles:
            merged[c[0]] = {'d': c[0], 'o': float(c[1]), 'h': float(c[2]), 'l': float(c[3]), 'c': float(c[4]), 'v': float(c[5])}
        for d, vals in tape_daily.items():
            merged[d] = vals
            
        all_bars = [merged[k] for k in sorted(merged.keys())]
        if len(all_bars) < 100:
            continue
            
        df = pd.DataFrame(all_bars)
        df['vol_sma20'] = df['v'].rolling(20).mean()
        df['ema50'] = df['c'].ewm(span=50).mean()
        df['ema200'] = df['c'].ewm(span=200).mean()
        
        last_row = df.iloc[-1]
        c = last_row['c']
        o = last_row['o']
        h = last_row['h']
        l = last_row['l']
        v = last_row['v']
        vol_sma = last_row['vol_sma20']
        curr_date = last_row['d']
        
        if pd.isna(vol_sma) or vol_sma <= 0:
            continue
            
        # Base lookback: prior 45 bars
        prev_45 = df.iloc[-46 : -1]
        if len(prev_45) < 30:
            continue
            
        ceil = prev_45['h'].max()
        floor = prev_45['l'].min()
        base_depth = (ceil - floor) / ceil
        
        # 52-week high (250 bars)
        prev_250 = df.iloc[-250 : -1] if len(df) >= 250 else prev_45
        high_52w = prev_250['h'].max()
        is_near_52w = (ceil >= high_52w * 0.95) # within 5% of 52W high
        
        # 1. Multi-touch horizontal ceiling check
        touch_mask = (prev_45['h'] >= ceil * 0.985)
        touch_indices = np.where(touch_mask)[0]
        distinct_ceil_touches = 0
        last_idx = -99
        for t_idx in touch_indices:
            if t_idx - last_idx >= 4:
                distinct_ceil_touches += 1
                last_idx = t_idx
                
        # 2. Multi-touch horizontal floor check
        floor_mask = (prev_45['l'] <= floor * 1.015)
        floor_indices = np.where(floor_mask)[0]
        distinct_floor_touches = 0
        last_f_idx = -99
        for f_idx in floor_indices:
            if f_idx - last_f_idx >= 4:
                distinct_floor_touches += 1
                last_f_idx = f_idx
                
        # Apply Institutional 3-State Classifier
        if is_near_52w and 0.04 <= base_depth <= 0.18 and distinct_ceil_touches >= 3:
            ceil_low = ceil * 0.985
            ceil_high = ceil
            c_res = classify_breakout_candle(last_row, prev_45.iloc[-1], ceil_low, ceil_high, vol_sma)
            
            cand_info = {
                'sym': sym, 'ltp': c, 'ceiling': ceil, 'floor': floor,
                'depth_pct': base_depth * 100, 'touches': distinct_ceil_touches,
                'metrics': c_res.get('metrics', {}),
                'desc': c_res['description'],
                'date': curr_date
            }
            
            if c_res['status'] == 'REAL_BREAKOUT':
                cand_info['target'] = ceil + (ceil - floor)
                cand_info['stop_loss'] = max(floor * 0.985, ceil * 0.975)
                real_breakouts.append(cand_info)
            elif c_res['status'] == 'FAKE_BREAKOUT':
                fake_breakouts.append(cand_info)
            elif c_res['status'] == 'BREAKOUT_ATTEMPT':
                breakout_attempts.append(cand_info)
                
        # Setup C: Structural Support Bounce Live (At the Floor, like TATATECH @ 656)
        if 0.06 <= base_depth <= 0.22 and distinct_floor_touches >= 3:
            if floor <= c <= floor * 1.025 and c >= o:
                support_bounces.append({
                    'sym': sym, 'ltp': c, 'floor': floor, 'ceiling': ceil,
                    'range_pct': base_depth * 100, 'touches': distinct_floor_touches,
                    'stop_loss': floor * 0.985, 'target': ceil,
                    'risk_pct': (c - floor * 0.985) / c * 100,
                    'reward_pct': (ceil - c) / c * 100,
                    'date': curr_date
                })

    print(f"\n==========================================================================================")
    print(f"STATE 1: REAL BREAKOUT (Confirmed Acceptance Above Resistance)")
    print(f"==========================================================================================")
    print(f"Total Found: {len(real_breakouts)}")
    for b in real_breakouts:
        print(f"Sym: {b['sym']:<12} | LTP: Rs {b['ltp']:<8.2f} | Ceiling: Rs {b['ceiling']:<8.2f} | Stop: Rs {b['stop_loss']:<8.2f} | Target: Rs {b['target']:<8.2f}")

    print(f"\n==========================================================================================")
    print(f"STATE 2: FAKE BREAKOUT (Bull Trap / Upthrust / Heavy Rejection Wick)")
    print(f"==========================================================================================")
    print(f"Total Found: {len(fake_breakouts)}")
    for fb in fake_breakouts:
        m = fb['metrics']
        print(f"Sym: {fb['sym']:<12} | LTP: Rs {fb['ltp']:<8.2f} | Ceiling: Rs {fb['ceiling']:<8.2f} | Upper Wick: {m.get('upper_wick',0)*100:.1f}% | CloseLoc: {m.get('close_loc',0):.2f} -> {fb['desc']}")

    print(f"\n==========================================================================================")
    print(f"STATE 3: BREAKOUT ATTEMPT / RESISTANCE TEST (Watchlist Coiling - No Acceptance Yet)")
    print(f"==========================================================================================")
    print(f"Total Found: {len(breakout_attempts)}")
    for ba in breakout_attempts:
        dist = (ba['ceiling'] - ba['ltp']) / ba['ltp'] * 100
        print(f"Sym: {ba['sym']:<12} | LTP: Rs {ba['ltp']:<8.2f} | Ceiling: Rs {ba['ceiling']:<8.2f} | Dist to Break: {dist:+.2f}% | Depth: {ba['depth_pct']:.1f}% -> {ba['desc']}")

    print(f"\n==========================================================================================")
    print(f"ENGINE 4: STRUCTURAL SUPPORT BOUNCES (Sitting at Macro Floor like TATATECH)")
    print(f"==========================================================================================")
    print(f"Total Found: {len(support_bounces)}")
    for s in support_bounces:
        rr = s['reward_pct'] / (s['risk_pct'] + 1e-4)
        print(f"Sym: {s['sym']:<12} | LTP: Rs {s['ltp']:<8.2f} | Floor: Rs {s['floor']:<8.2f} | Target: Rs {s['ceiling']:<8.2f} | Risk: {s['risk_pct']:.1f}% | Upside: +{s['reward_pct']:.1f}% | R:R: {rr:.1f}:1")

if __name__ == '__main__':
    scan_live_market_archetypes()
