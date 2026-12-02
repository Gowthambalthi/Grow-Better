import os
import json
import math
import numpy as np
import pandas as pd

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def run_resistance_system_numpy():
    print("Loading 3-year OHLCV data into numpy arrays...", flush=True)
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
            
    print(f"Loaded {len(stock_data)} liquid stocks.", flush=True)
    split_date = '2025-09-16'
    
    # -------------------------------------------------------------
    # PART 1: 3-YEAR HISTORICAL BACKTEST
    # -------------------------------------------------------------
    trades = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema200 = d['ema200']
        n = len(dates)
        
        last_trade_bar = -99
        for i in range(80, n - 22):
            if i <= last_trade_bar + 10:
                continue
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if c <= o: # Must be green candle
                continue
            if c < ema200[i]: # Above 200 EMA
                continue
                
            # Base over past 45 bars
            base_window = mat[max(0, i-45) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            if base_depth > 0.18 or base_depth < 0.04:
                continue
                
            # 52W high check
            w52_high = np.max(mat[max(0, i-250) : i, 1])
            if ceil < w52_high * 0.965:
                continue
                
            # Breakout confirmation
            if c <= ceil * 1.002:
                continue
            if c > ceil + 0.6 * cur_atr:
                continue
                
            rng = max(h - l, 1e-4)
            upper_wick = (h - max(o, c)) / rng
            if upper_wick > 0.28:
                continue
                
            vol_surge = v / sma_v
            if vol_surge < 1.35:
                continue
                
            # Gap check
            prev_c = mat[i-1, 3]
            if (o - prev_c) / prev_c >= 0.02:
                continue
                
            # Next day entry
            entry_date = dates[i+1]
            entry_p = mat[i+1, 0]
            
            # Floor stop loss
            stop_p = max(floor, ceil - 0.9 * cur_atr)
            risk_pct = (entry_p - stop_p) / entry_p
            if risk_pct > 0.055 or risk_pct < 0.015:
                continue
                
            t1_p = entry_p * 1.035
            runner_target = max(entry_p * 1.12, entry_p + (ceil - floor))
            
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(i+1, min(n, i+22)):
                bj_h = mat[j, 1]
                bj_l = mat[j, 2]
                bj_o = mat[j, 0]
                bj_c = mat[j, 3]
                
                if not hit_t1:
                    if bj_l <= stop_p:
                        pnl = (min(bj_o, stop_p) - entry_p) / entry_p - 0.0028
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                        last_trade_bar = j
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                        stop_p = entry_p * 1.0028
                else:
                    prior_bar_l = mat[j-1, 2]
                    if bj_h >= runner_target:
                        t2_ret = (runner_target - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': True, 'reason': 'Ceiling Target Hit', 'is_oos': entry_date >= split_date})
                        last_trade_bar = j
                        break
                    elif bj_c < prior_bar_l and (bj_c - entry_p)/entry_p >= 0.035:
                        t2_ret = (bj_c - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': True, 'reason': 'Reversal Profit Lock', 'is_oos': entry_date >= split_date})
                        last_trade_bar = j
                        break
                    elif bj_l <= stop_p:
                        pnl = 0.5 * t1_ret
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': True, 'reason': 'BE Trailed', 'is_oos': entry_date >= split_date})
                        last_trade_bar = j
                        break
            else:
                last_c = mat[min(n-1, i+21), 3]
                if not hit_t1:
                    pnl = (last_c - entry_p) / entry_p - 0.0028
                else:
                    t2_ret = (last_c - entry_p) / entry_p - 0.0028
                    pnl = 0.5 * t1_ret + 0.5 * t2_ret
                trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                last_trade_bar = i + 21

    tdf = pd.DataFrame(trades)
    print("\n================================================================================")
    print("       ENGINE 1: RESISTANCE BREAKOUT 3-YEAR HISTORICAL BACKTEST                 ")
    print("================================================================================")
    print(f"Total Historical Trades: {len(tdf)}")
    
    for sub_name, sub in [("ALL 3 YEARS (2023-2026)", tdf), 
                          ("IN-SAMPLE (2023-Sep 2025)", tdf[~tdf['is_oos']]), 
                          ("OUT-OF-SAMPLE (Sep 2025-2026)", tdf[tdf['is_oos']])]:
        nt = len(sub)
        if nt == 0:
            continue
        wins = sub[sub['win']]
        losses = sub[~sub['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(wins), nt)
        tot_w = wins['pnl'].sum()
        tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
        pf = tot_w / tot_l
        print(f"\n[{sub_name}]")
        print(f"  Trades:        {nt} ({nt/3.0:.1f} trades/yr | {nt/(3.0*52):.1f} calls/wk)")
        print(f"  Win Rate:      {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Avg Win:       +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
        print(f"  Expectancy:    +{sub['pnl'].mean()*100:.2f}% per trade")
        print(f"  Exit Breakdown:")
        for r, c in sub['reason'].value_counts().items():
            print(f"    - {r}: {c} ({c/nt*100:.1f}%)")

    # -------------------------------------------------------------
    # PART 2: SCAN RECENT / ACTIVE MARKET FOR RESISTANCE BREAKOUT CALLS
    # -------------------------------------------------------------
    print("\nScanning recent market sessions (latest 10 days) for all active Resistance Breakout calls...", flush=True)
    all_calls = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        n = len(dates)
        if n < 80:
            continue
            
        for offset in range(0, 10):
            idx = n - 1 - offset
            o, h, l, c, v = mat[idx, 0], mat[idx, 1], mat[idx, 2], mat[idx, 3], mat[idx, 4]
            sma_v = v_sma[idx]
            cur_atr = atr[idx]
            date_str = dates[idx]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr):
                continue
                
            base_window = mat[max(0, idx-45) : idx, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            if base_depth > 0.18 or base_depth < 0.04:
                continue
                
            w52_high = np.max(mat[max(0, idx-250) : idx, 1])
            if ceil < w52_high * 0.95:
                continue
                
            rng = max(h - l, 1e-4)
            upper_wick = (h - max(o, c)) / rng
            vol_surge = v / sma_v if sma_v > 0 else 1.0
            
            # Check Breakout
            if c >= ceil * 1.002 and c > o and upper_wick <= 0.28 and vol_surge >= 1.3:
                latest_c = mat[-1, 3]
                stop_loss = round(max(floor, ceil - 0.9 * cur_atr), 2)
                t1 = round(c * 1.035, 2)
                t2 = round(c + (ceil - floor), 2)
                risk_pct = round((c - stop_loss) / c * 100, 2)
                reward_pct = round((t2 - c) / c * 100, 2)
                
                # Check Throwback Retest
                is_retest = False
                if offset > 0:
                    curr_bar = mat[-1]
                    if abs(curr_bar[2] - ceil) / ceil <= 0.018 and curr_bar[3] >= ceil * 0.992:
                        is_retest = True
                        
                all_calls.append({
                    'symbol': sym,
                    'status': 'REAL_BREAKOUT_RETEST' if is_retest else 'REAL_BREAKOUT',
                    'badge': '[REAL BREAKOUT - THROWBACK RETEST]' if is_retest else '[CONFIRMED REAL BREAKOUT]',
                    'breakout_date': date_str,
                    'days_ago': offset,
                    'breakout_price': round(c, 2),
                    'current_price': round(latest_c, 2),
                    'ceiling_resistance': round(ceil, 2),
                    'base_floor': round(floor, 2),
                    'base_depth_pct': round(base_depth * 100, 1),
                    'vol_surge': round(vol_surge, 2),
                    'stop_loss': stop_loss,
                    'risk_pct': risk_pct,
                    'target_1': t1,
                    'target_2': t2,
                    'reward_pct': reward_pct,
                    'rr_ratio': round(reward_pct / max(risk_pct, 0.1), 1)
                })
                break
                
            elif h >= ceil * 0.985 and c >= ceil * 0.97 and offset == 0:
                if upper_wick >= 0.40 or c <= o:
                    status = 'BREAKOUT_ATTEMPT_REJECTED'
                    badge = '[REJECTED AT CEILING / BULL TRAP]'
                else:
                    status = 'BREAKOUT_ATTEMPT_PROMISING'
                    badge = '[PROMISING BREAKOUT ATTEMPT]'
                    
                all_calls.append({
                    'symbol': sym,
                    'status': status,
                    'badge': badge,
                    'breakout_date': date_str,
                    'days_ago': 0,
                    'breakout_price': round(c, 2),
                    'current_price': round(c, 2),
                    'ceiling_resistance': round(ceil, 2),
                    'base_floor': round(floor, 2),
                    'base_depth_pct': round(base_depth * 100, 1),
                    'vol_surge': round(vol_surge, 2),
                    'stop_loss': round(floor, 2),
                    'risk_pct': round((c - floor) / c * 100, 2),
                    'target_1': round(ceil * 1.035, 2),
                    'target_2': round(ceil * 1.12, 2),
                    'reward_pct': 12.0,
                    'rr_ratio': round(12.0 / max((c - floor) / c * 100, 0.1), 1)
                })
                break

    with open('data/active_resistance_breakout_calls.json', 'w') as fp:
        json.dump(all_calls, fp, indent=2)
        
    real_calls = [c for c in all_calls if 'REAL_BREAKOUT' in c['status']]
    promising_calls = [c for c in all_calls if c['status'] == 'BREAKOUT_ATTEMPT_PROMISING']
    rejected_calls = [c for c in all_calls if c['status'] == 'BREAKOUT_ATTEMPT_REJECTED']
    
    print("\n================================================================================")
    print(f"       ACTIVE RESISTANCE BREAKOUT CALLS ({len(real_calls)} CONFIRMED)           ")
    print("================================================================================")
    for c in real_calls:
        print(f"\n{c['badge']} :: [{c['symbol']}]")
        print(f"  Breakout Date:      {c['breakout_date']} ({c['days_ago']} days ago)")
        print(f"  Breakout Price:     Rs {c['breakout_price']:.2f} (Current: Rs {c['current_price']:.2f})")
        print(f"  Ceiling Resistance: Rs {c['ceiling_resistance']:.2f} (Base: 45 days, Depth: {c['base_depth_pct']}%)")
        print(f"  Volume Surge:       {c['vol_surge']}x SMA20")
        print(f"  Stop Loss:          Rs {c['stop_loss']:.2f} (-{c['risk_pct']}%)")
        print(f"  Target 1 (50%):     Rs {c['target_1']:.2f} (+3.5%) -> Trail to Breakeven")
        print(f"  Target 2 (Runner):   Rs {c['target_2']:.2f} (+{c['reward_pct']}%)")
        print(f"  Risk : Reward:      1 : {c['rr_ratio']}")

    print("\n================================================================================")
    print(f"       PROMISING BREAKOUT ATTEMPTS TESTING CEILING ({len(promising_calls)})     ")
    print("================================================================================")
    for c in promising_calls:
        print(f"  - {c['symbol']:12} Current: Rs {c['current_price']:<8.2f} | Ceiling: Rs {c['ceiling_resistance']:<8.2f} | Vol: {c['vol_surge']}x | Base Depth: {c['base_depth_pct']}%")

    print("\n================================================================================")
    print(f"       REJECTED BREAKOUT ATTEMPTS / BULL TRAPS ({len(rejected_calls)} AVOID)   ")
    print("================================================================================")
    for c in rejected_calls:
        print(f"  - {c['symbol']:12} Tested Rs {c['ceiling_resistance']:<8.2f} -> Rejected with upper wick / red bar")

if __name__ == '__main__':
    run_resistance_system_numpy()
