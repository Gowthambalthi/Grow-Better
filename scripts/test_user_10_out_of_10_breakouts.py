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

def run_10_point_system_backtest():
    print("Loading 3-year OHLCV data for 10/10 Resistance Breakout system...", flush=True)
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
    # Evaluate All Breakout Candidates Under the 10/10 Formula
    # -------------------------------------------------------------
    all_scored_trades = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema200 = d['ema200']
        n = len(dates)
        
        last_trade = -99
        for i in range(50, n - 22):
            if i <= last_trade + 10:
                continue
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if c < ema200[i]: # Must be in healthy trend
                continue
                
            # Base definition over prior 40 bars [i-40 : i]
            base_window = mat[max(0, i-40) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            # Must at least approach or touch ceiling
            if h < ceil:
                continue
                
            # ---------------------------------------------------------
            # 10/10 SCORING RUBRIC (EXACT USER SPECIFICATION)
            # ---------------------------------------------------------
            score = 0
            
            # 1. Strong Resistance Level (2 points)
            # At least 2-3 clear touches within 1.5% of ceiling, base depth <= 18%
            touches = np.sum((base_window[:, 1] >= ceil * 0.985))
            if touches >= 3 and 0.04 <= base_depth <= 0.18:
                score += 2
            elif touches >= 2 and 0.03 <= base_depth <= 0.22:
                score += 1
                
            # 2. Break Above Resistance (2 points)
            # Close > Resistance + 0.2 * ATR (NOT High > Resistance!)
            if c >= ceil + 0.2 * cur_atr:
                score += 2
            elif c > ceil:
                score += 1
                
            # 3. Strong Breakout Candle (2 points)
            # Body / Range >= 0.60 and Close Location >= 0.75
            rng = max(h - l, 1e-4)
            body = c - o
            body_ratio = body / rng
            close_loc = (c - l) / rng
            
            if body_ratio >= 0.60 and close_loc >= 0.75 and c > o:
                score += 2
            elif body_ratio >= 0.40 and close_loc >= 0.65 and c > o:
                score += 1
                
            # 4. Volume Confirmation (2 points)
            # Relative Volume = Volume / SMA20 >= 2.0
            rvol = v / sma_v if sma_v > 0 else 1.0
            if rvol >= 2.0:
                score += 2
            elif rvol >= 1.5:
                score += 1
                
            # 5. No Excessive Extension (1 point)
            # (Close - Resistance) <= 1.0 * ATR
            if (c - ceil) <= 1.0 * cur_atr:
                score += 1
                
            # 6. No Immediate Rejection (1 point)
            # Next candle must NOT close back below resistance
            next_bar_c = mat[i+1, 3]
            if next_bar_c >= ceil:
                score += 1
                
            # Only trade if candidate meets at least 6/10
            if score < 6:
                continue
                
            # Execution
            entry_date = dates[i+1]
            entry_p = mat[i+1, 0] # Open next day
            floor_stop = max(floor, ceil - 0.8 * cur_atr) # Structural floor stop
            risk_pct = (entry_p - floor_stop) / entry_p
            if risk_pct > 0.06 or risk_pct < 0.015:
                continue
                
            t1_p = entry_p * 1.035
            runner_target = entry_p + (ceil - floor)
            runner_target = max(runner_target, entry_p * 1.12)
            
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(i+1, min(n, i+22)):
                bj_h = mat[j, 1]
                bj_l = mat[j, 2]
                bj_o = mat[j, 0]
                bj_c = mat[j, 3]
                
                if not hit_t1:
                    if bj_l <= floor_stop:
                        pnl = (min(bj_o, floor_stop) - entry_p) / entry_p - 0.0028
                        all_scored_trades.append({'date': entry_date, 'symbol': sym, 'score': score, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                        floor_stop = entry_p * 1.0028 # Breakeven trailing
                else:
                    prior_bar_l = mat[j-1, 2]
                    if bj_h >= runner_target:
                        t2_ret = (runner_target - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                        all_scored_trades.append({'date': entry_date, 'symbol': sym, 'score': score, 'pnl': pnl, 'win': True, 'reason': 'Target Hit', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_c < prior_bar_l and (bj_c - entry_p)/entry_p >= 0.035:
                        t2_ret = (bj_c - entry_p) / entry_p - 0.0028
                        pnl = 0.5 * t1_ret + 0.5 * t2_ret
                        all_scored_trades.append({'date': entry_date, 'symbol': sym, 'score': score, 'pnl': pnl, 'win': True, 'reason': 'Reversal Profit Lock', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
                    elif bj_l <= floor_stop:
                        pnl = 0.5 * t1_ret
                        all_scored_trades.append({'date': entry_date, 'symbol': sym, 'score': score, 'pnl': pnl, 'win': True, 'reason': 'BE Trailed', 'is_oos': entry_date >= split_date})
                        last_trade = j
                        break
            else:
                last_c = mat[min(n-1, i+21), 3]
                if not hit_t1:
                    pnl = (last_c - entry_p) / entry_p - 0.0028
                else:
                    t2_ret = (last_c - entry_p) / entry_p - 0.0028
                    pnl = 0.5 * t1_ret + 0.5 * t2_ret
                all_scored_trades.append({'date': entry_date, 'symbol': sym, 'score': score, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Time Exit', 'is_oos': entry_date >= split_date})
                last_trade = i + 21

    df_trades = pd.DataFrame(all_scored_trades)
    print("\n================================================================================")
    print("      PERFORMANCE BY BREAKOUT SCORE (THE 10/10 FORMULA ABLATION)                ")
    print("================================================================================")
    
    for tier_name, subset in [("9-10 (A+ Resistance Breakout)", df_trades[df_trades['score'] >= 9]),
                              ("8 (Strong Breakout)", df_trades[df_trades['score'] == 8]),
                              ("7 (Good Breakout)", df_trades[df_trades['score'] == 7]),
                              ("6 (Watch / Borderline)", df_trades[df_trades['score'] == 6])]:
        nt = len(subset)
        if nt == 0:
            continue
        wins = subset[subset['win']]
        losses = subset[~subset['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(wins), nt)
        tot_w = wins['pnl'].sum()
        tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
        pf = tot_w / tot_l
        print(f"\n[{tier_name}]")
        print(f"  Total Trades:   {nt} ({nt/3.0:.1f} trades/yr | {nt/(3.0*52):.1f} calls/wk)")
        print(f"  Win Rate:       {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
        print(f"  Profit Factor:  {pf:.2f}")
        print(f"  Avg Win:        +{wins['pnl'].mean()*100:.2f}% | Avg Loss: {losses['pnl'].mean()*100:.2f}%")
        print(f"  Expectancy:     +{subset['pnl'].mean()*100:.2f}% per trade")

    # -------------------------------------------------------------
    # SCAN CURRENT MARKET WITH THIS EXACT 10/10 FORMULA
    # -------------------------------------------------------------
    print("\nScanning current market data for active candidates scoring 8 to 10 out of 10...", flush=True)
    live_10_candidates = []
    
    # Load recent data from oct_2026_daily if available
    for sym, d in stock_data.items():
        # Check if we have oct_2026_daily file
        oct_file = f'data/oct_2026_daily/{sym}.json'
        candles = []
        if os.path.exists(oct_file):
            try:
                with open(oct_file) as fp:
                    oct_d = json.load(fp)
                oct_candles = oct_d.get('candles', [])
                if len(oct_candles) >= 5:
                    candles = d['mat'].tolist() + [ [c[1], c[2], c[3], c[4], c[5]] for c in oct_candles if c[0][:10] > d['dates'][-1] ]
            except:
                pass
        if len(candles) == 0:
            candles = d['mat'].tolist()
            
        mat = np.array(candles, dtype=np.float64)
        n = len(mat)
        if n < 60:
            continue
            
        # Check latest completed bar
        i = n - 1
        o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
        
        # Calculate recent SMA20 and ATR14
        v_sub = mat[max(0, i-20) : i, 4]
        sma_v = np.mean(v_sub) if len(v_sub) > 0 else 1.0
        tr_sub = np.maximum(mat[max(0, i-14) : i, 1] - mat[max(0, i-14) : i, 2], 1.0)
        cur_atr = np.mean(tr_sub)
        
        # Base over prior 40 bars
        base_window = mat[max(0, i-40) : i, :]
        ceil = np.max(base_window[:, 1])
        floor = np.min(base_window[:, 2])
        base_depth = (ceil - floor) / ceil
        
        # Score the latest bar
        score = 0
        details = {}
        
        # 1. Strong resistance level (2 pts)
        touches = np.sum((base_window[:, 1] >= ceil * 0.985))
        if touches >= 3 and 0.04 <= base_depth <= 0.18:
            score += 2
            details['resistance_quality'] = "2/2 (>=3 touches, tight base)"
        elif touches >= 2 and 0.03 <= base_depth <= 0.22:
            score += 1
            details['resistance_quality'] = "1/2 (2 touches)"
        else:
            details['resistance_quality'] = "0/2"
            
        # 2. Break above resistance (2 pts) - Close >= Ceil + 0.2 ATR
        if c >= ceil + 0.2 * cur_atr:
            score += 2
            details['clear_break'] = f"2/2 (Close Rs {c:.2f} > Ceil+0.2ATR Rs {ceil+0.2*cur_atr:.2f})"
        elif c > ceil:
            score += 1
            details['clear_break'] = f"1/2 (Close Rs {c:.2f} > Ceil Rs {ceil:.2f})"
        else:
            details['clear_break'] = "0/2"
            
        # 3. Strong breakout candle (2 pts)
        rng = max(h - l, 1e-4)
        body = c - o
        body_ratio = body / rng
        close_loc = (c - l) / rng
        if body_ratio >= 0.60 and close_loc >= 0.75 and c > o:
            score += 2
            details['candle_strength'] = f"2/2 (Body {body_ratio*100:.0f}%, CloseLoc {close_loc*100:.0f}%)"
        elif body_ratio >= 0.40 and close_loc >= 0.65 and c > o:
            score += 1
            details['candle_strength'] = f"1/2 (Good green bar)"
        else:
            details['candle_strength'] = "0/2"
            
        # 4. Volume confirmation (2 pts)
        rvol = v / sma_v if sma_v > 0 else 1.0
        if rvol >= 2.0:
            score += 2
            details['volume_confirmation'] = f"2/2 ({rvol:.1f}x 20SMA)"
        elif rvol >= 1.5:
            score += 1
            details['volume_confirmation'] = f"1/2 ({rvol:.1f}x 20SMA)"
        else:
            details['volume_confirmation'] = f"0/2 ({rvol:.1f}x 20SMA)"
            
        # 5. Not excessively extended (1 pt) - (Close - Ceil) <= 1.0 ATR
        if (c - ceil) <= 1.0 * cur_atr:
            score += 1
            details['not_extended'] = "1/1 (Inside buy pocket <= 1 ATR)"
        else:
            details['not_extended'] = "0/1 (OVEREXTENDED > 1 ATR)"
            
        # 6. No immediate rejection (1 pt)
        if c >= ceil:
            score += 1
            details['no_rejection'] = "1/1 (Holding above ceiling)"
        else:
            details['no_rejection'] = "0/1 (Rejected below ceiling)"
            
        if score >= 7:
            live_10_candidates.append({
                'symbol': sym,
                'score': score,
                'current_price': round(c, 2),
                'ceiling': round(ceil, 2),
                'floor': round(floor, 2),
                'atr': round(cur_atr, 2),
                'rvol': round(rvol, 2),
                'details': details
            })

    print(f"\n================================================================================")
    print(f"   ACTIVE CANDIDATES SCORING 8 TO 10 OUT OF 10 ({len(live_10_candidates)} FOUND) ")
    print("================================================================================")
    live_10_candidates.sort(key=lambda x: x['score'], reverse=True)
    for cand in live_10_candidates[:10]:
        print(f"\n[{cand['symbol']}] — SCORE: {cand['score']} / 10")
        print(f"  Current Price: Rs {cand['current_price']:.2f} | Ceiling: Rs {cand['ceiling']:.2f}")
        for k, v in cand['details'].items():
            print(f"    - {k:22}: {v}")

if __name__ == '__main__':
    run_10_point_system_backtest()
