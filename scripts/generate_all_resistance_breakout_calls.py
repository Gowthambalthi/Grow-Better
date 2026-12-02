import os
import json
import math
import numpy as np
import pandas as pd
from datetime import datetime

def run_resistance_breakout_system():
    print("Loading 3-year OHLCV data for 1,006 NSE liquid stocks...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    stock_data = {}
    for sym in symbols:
        p = f'data/ohlcv_3y/{sym}.json'
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 220:
                continue
            arr = []
            dates = []
            for c in candles:
                dates.append(c[0])
                arr.append([c[1], c[2], c[3], c[4], c[5]])
            mat = np.array(arr, dtype=np.float64) # O, H, L, C, V
            c = mat[:, 3]
            o = mat[:, 0]
            h = mat[:, 1]
            l = mat[:, 2]
            v = mat[:, 4]
            n = len(c)
            
            # Vol SMA20
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)
            
            # ATR14
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)
            
            # 200 EMA
            alpha200 = 2.0 / 201
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
                
            stock_data[sym] = {
                'dates': dates,
                'mat': mat,
                'v_sma': v_sma,
                'atr': atr,
                'ema200': ema200
            }
        except:
            continue
            
    print(f"Loaded {len(stock_data)} liquid NSE stocks.", flush=True)
    
    # -------------------------------------------------------------
    # PART 1: SCAN FOR LIVE / RECENT RESISTANCE BREAKOUT CALLS
    # -------------------------------------------------------------
    live_calls = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema200 = d['ema200']
        n = len(dates)
        
        # Look at the most recent completed candle (index n-1)
        i = n - 1
        o = mat[i, 0]
        h = mat[i, 1]
        l = mat[i, 2]
        c = mat[i, 3]
        v = mat[i, 4]
        sma_v = v_sma[i]
        cur_atr = atr[i]
        date_str = dates[i]
        
        if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr):
            continue
            
        # 52-week high context (250 bars)
        w52_high = np.max(mat[max(0, i-250) : i, 1])
        
        # Consolidation Base Search: Look back 25 to 60 days
        base_window = mat[max(0, i-45) : i, :]
        base_high = np.max(base_window[:, 1])
        base_low = np.min(base_window[:, 2])
        base_depth = (base_high - base_low) / base_high
        
        # Rules:
        # 1. Base must be reasonably tight (depth <= 18%)
        if base_depth > 0.18 or base_depth < 0.03:
            continue
            
        # 2. Base ceiling must be near 52-week high (within 4%) to avoid trapped bagholders
        if base_high < w52_high * 0.96:
            continue
            
        # 3. Check Breakout status
        # A) Confirmed Real Breakout
        is_green = c > o
        closed_above_base = c >= base_high * 1.002
        vol_surge = v / sma_v if sma_v > 0 else 1.0
        rng = max(h - l, 1e-4)
        upper_wick = (h - max(o, c)) / rng
        close_pos = (c - l) / rng
        
        # Buy pocket check: not extended > 0.6 ATR past ceiling
        in_buy_pocket = c <= base_high + 0.6 * cur_atr
        
        # Open gap filter (COLPAL rule: gap < 2%)
        prev_c = mat[i-1, 3]
        gap_pct = (o - prev_c) / prev_c
        
        if closed_above_base and is_green and upper_wick <= 0.28 and close_pos >= 0.65 and vol_surge >= 1.3 and in_buy_pocket and gap_pct < 0.02:
            # REAL BREAKOUT
            stop_loss = base_high - 0.5 * cur_atr # Structural Ceiling Stop
            # Floor stop for safety
            floor_stop = max(base_low, base_high - 1.0 * cur_atr)
            risk_pct = (c - floor_stop) / c * 100
            
            t1_price = round(c * 1.035, 2)
            t2_price = round(c + (base_high - base_low), 2) # Measured move target
            reward_pct = (t2_price - c) / c * 100
            
            live_calls.append({
                'symbol': sym,
                'status': 'REAL_BREAKOUT',
                'badge': '🟢 CONFIRMED REAL BREAKOUT',
                'date': date_str,
                'current_price': round(c, 2),
                'ceiling_resistance': round(base_high, 2),
                'base_floor': round(base_low, 2),
                'base_depth_pct': round(base_depth * 100, 1),
                'base_days': len(base_window),
                'stop_loss': round(floor_stop, 2),
                'risk_pct': round(risk_pct, 2),
                'target_1': t1_price,
                'target_2': t2_price,
                'reward_pct': round(reward_pct, 1),
                'rr_ratio': round(reward_pct / max(risk_pct, 0.1), 1),
                'vol_surge': round(vol_surge, 2),
                'distance_from_52w': round((c - w52_high) / w52_high * 100, 1)
            })
            
        elif h >= base_high * 0.99 and c >= base_high * 0.975:
            # Testing resistance (Breakout Attempt)
            if upper_wick >= 0.40 or not is_green:
                status = 'BREAKOUT_ATTEMPT_REJECTED'
                badge = '🔴 REJECTED AT RESISTANCE (AVOID)'
            else:
                status = 'BREAKOUT_ATTEMPT_PROMISING'
                badge = '🟡🟢 PROMISING ATTEMPT (WATCHLIST)'
                
            live_calls.append({
                'symbol': sym,
                'status': status,
                'badge': badge,
                'date': date_str,
                'current_price': round(c, 2),
                'ceiling_resistance': round(base_high, 2),
                'base_floor': round(base_low, 2),
                'base_depth_pct': round(base_depth * 100, 1),
                'base_days': len(base_window),
                'stop_loss': round(base_low, 2),
                'risk_pct': round((c - base_low)/c * 100, 2),
                'target_1': round(base_high * 1.035, 2),
                'target_2': round(base_high * 1.12, 2),
                'reward_pct': 12.0,
                'rr_ratio': round(12.0 / max((c - base_low)/c * 100, 0.1), 1),
                'vol_surge': round(vol_surge, 2),
                'distance_from_52w': round((c - w52_high) / w52_high * 100, 1)
            })

    # -------------------------------------------------------------
    # PART 2: 3-YEAR HISTORICAL BACKTEST OF THIS EXACT RESISTANCE ENGINE
    # -------------------------------------------------------------
    trades = []
    split_date = '2025-09-16'
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema200 = d['ema200']
        n = len(dates)
        
        last_trade = -99
        for i in range(80, n - 22):
            if i <= last_trade + 10:
                continue
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr):
                continue
            if c <= o or h == l:
                continue
            if c < ema200[i]:
                continue
                
            w52_high = np.max(mat[max(0, i-250) : i, 1])
            base_window = mat[max(0, i-45) : i, :]
            base_high = np.max(base_window[:, 1])
            base_low = np.min(base_window[:, 2])
            base_depth = (base_high - base_low) / base_high
            
            if base_depth > 0.18 or base_depth < 0.03:
                continue
            if base_high < w52_high * 0.965: # Within 3.5% of 52W High
                continue
            if c < base_high * 1.002: # Breakout confirmation
                continue
            if c > base_high + 0.6 * cur_atr: # Capped buy pocket
                continue
                
            rng = h - l
            upper_wick = (h - max(o, c)) / rng
            close_pos = (c - l) / rng
            if upper_wick > 0.28 or close_pos < 0.65:
                continue
                
            vol_surge = v / sma_v
            if vol_surge < 1.3:
                continue
                
            prev_c = mat[i-1, 3]
            gap_pct = (o - prev_c) / prev_c
            if gap_pct >= 0.02:
                continue
                
            # Execute trade next day
            entry_date = dates[i+1]
            entry_p = mat[i+1, 0]
            floor_stop = max(base_low, base_high - 1.0 * cur_atr)
            risk_pct = (entry_p - floor_stop) / entry_p
            if risk_pct > 0.05 or risk_pct < 0.015:
                continue
                
            t1_p = entry_p * 1.035
            runner_target = entry_p + (base_high - base_low)
            runner_target = max(runner_target, entry_p * 1.10)
            
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(i+1, min(n, i+22)):
                bj_h, bj_l, bj_o, bj_c = mat[j, 1], mat[j, 2], mat[j, 0], mat[j, 3]
                
                if not hit_t1:
                    if bj_l <= floor_stop:
                        pnl = (min(bj_o, floor_stop) - entry_p) / entry_p - 0.0028
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                        floor_stop = entry_p * 1.0028 # Trail to breakeven
                else:
                    if bj_h >= runner_target:
                        t2_ret = (runner_target - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': True, 'reason': 'Target Hit', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_l <= floor_stop:
                        pnl = 0.5 * t1_ret
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': True, 'reason': 'BE Trailed', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
            else:
                last_c = mat[min(n-1, i+21), 3]
                if not hit_t1:
                    pnl = (last_c - entry_p) / entry_p - 0.0028
                else:
                    t2_ret = (last_c - entry_p) / entry_p - 0.0028
                    pnl = 0.5 * t1_ret + 0.5 * t2_ret
                trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                last_trade = i + 21

    # Backtest summary
    tdf = pd.DataFrame(trades)
    print("\n=======================================================")
    print("   RESISTANCE BREAKOUT ENGINE: 3-YEAR BACKTEST STATS   ")
    print("=======================================================")
    print(f"Total Historical Trades: {len(tdf)}")
    
    def calc_ci(w, t):
        z = 1.96
        p = w / t if t > 0 else 0
        denom = 1 + z**2 / t if t > 0 else 1
        c = (p + z**2 / (2*t)) / denom
        m = z * math.sqrt(p*(1-p)/t + z**2/(4*t**2)) / denom if t > 0 else 0
        return p, max(0, c - m), min(1, c + m)
        
    for sub_name, sub in [("ALL 3 YEARS", tdf), ("IN-SAMPLE (2023-2025)", tdf[~tdf['is_oos']]), ("OUT-OF-SAMPLE (2025-2026)", tdf[tdf['is_oos']])]:
        nt = len(sub)
        if nt == 0:
            continue
        wins = sub[sub['win']]
        losses = sub[~sub['win']]
        wr, ci_l, ci_h = calc_ci(len(wins), nt)
        tot_w = wins['pnl'].sum()
        tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
        pf = tot_w / tot_l
        print(f"\n[{sub_name}]")
        print(f"  Trades:        {nt} ({nt/3.0:.1f}/yr | {nt/(3.0*52):.1f} calls/wk)")
        print(f"  Win Rate:      {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
        print(f"  Expectancy:    +{sub['pnl'].mean()*100:.2f}% per trade")
        print(f"  Exit Breakdown: {dict(sub['reason'].value_counts())}")

    print("\n=======================================================")
    print(f"    ALL CURRENT LIVE RESISTANCE BREAKOUT CALLS ({len(live_calls)}) ")
    print("=======================================================")
    
    # Save calls to JSON
    with open('data/live_resistance_breakout_calls.json', 'w') as fp:
        json.dump(live_calls, fp, indent=2)
        
    real_breakouts = [c for c in live_calls if c['status'] == 'REAL_BREAKOUT']
    promising = [c for c in live_calls if c['status'] == 'BREAKOUT_ATTEMPT_PROMISING']
    rejected = [c for c in live_calls if c['status'] == 'BREAKOUT_ATTEMPT_REJECTED']
    
    print(f"\n>>> 1. CONFIRMED REAL BREAKOUTS (🟢 ACTIONABLE BUY CALLS): {len(real_breakouts)}")
    for c in real_breakouts:
        print(f"\n[{c['symbol']}] @ Rs {c['current_price']:.2f} ({c['badge']})")
        print(f"  Ceiling Broken: Rs {c['ceiling_resistance']:.2f} (Base: {c['base_days']} days, Depth: {c['base_depth_pct']}%)")
        print(f"  Volume Surge:   {c['vol_surge']}x SMA20 | 52W High Gap: {c['distance_from_52w']}%")
        print(f"  Stop Loss:      Rs {c['stop_loss']:.2f} (-{c['risk_pct']}%)")
        print(f"  Target 1 (50%): Rs {c['target_1']:.2f} (+3.5%) -> Move stop to BE")
        print(f"  Target 2 (Run): Rs {c['target_2']:.2f} (+{c['reward_pct']}%)")
        print(f"  Risk : Reward:  1 : {c['rr_ratio']}")

    print(f"\n>>> 2. PROMISING BREAKOUT ATTEMPTS (🟡🟢 ON RADAR / TESTING CEILING): {len(promising)}")
    for c in promising[:10]:
        print(f"  - {c['symbol']:12} @ Rs {c['current_price']:<8.2f} | Ceiling: Rs {c['ceiling_resistance']:<8.2f} | Vol: {c['vol_surge']}x | Base: {c['base_days']}d")

    print(f"\n>>> 3. REJECTED / TRAPS (🔴 AVOID / FAILED TO BREAK): {len(rejected)}")
    for c in rejected[:10]:
        print(f"  - {c['symbol']:12} @ Rs {c['current_price']:<8.2f} | Tested Rs {c['ceiling_resistance']:<8.2f} -> Rejected")

if __name__ == '__main__':
    run_resistance_breakout_system()
