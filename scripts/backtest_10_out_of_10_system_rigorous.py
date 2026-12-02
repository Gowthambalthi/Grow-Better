import os
import json
import math
import numpy as np
import pandas as pd
from datetime import datetime

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def run_rigorous_10_point_backtest():
    print("================================================================================", flush=True)
    print("   10/10 RESISTANCE BREAKOUT SYSTEM: 3-YEAR RIGOROUS BACKTEST (NSE 1,006)       ", flush=True)
    print("================================================================================", flush=True)
    print("Loading OHLCV data for entire liquid NSE universe...", flush=True)
    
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
            
    print(f"Loaded {len(stock_data)} liquid stocks into numpy matrix.", flush=True)
    split_date = '2025-09-16'
    FRICTION = 0.0028 # 0.28% Zerodha delivery friction
    
    scored_trades = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema200 = d['ema200']
        n = len(dates)
        
        last_trade_bar = -99
        for i in range(50, n - 25):
            if i <= last_trade_bar + 8:
                continue
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if c < ema200[i]: # Must be in Stage 2 uptrend
                continue
                
            # Base Window [i-40 : i]
            base_window = mat[max(0, i-40) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            if h < ceil: # Must at least test the ceiling
                continue
                
            # ---------------------------------------------------------
            # THE 10/10 SCORING FORMULA (USER'S EXACT SPECIFICATION)
            # ---------------------------------------------------------
            score = 0
            
            # Point 1: Strong Resistance Level (2 pts)
            # >= 2-3 touches within 1.5% of ceiling, base depth <= 18%
            touches = np.sum((base_window[:, 1] >= ceil * 0.985))
            if touches >= 3 and 0.04 <= base_depth <= 0.18:
                score += 2
            elif touches >= 2 and 0.03 <= base_depth <= 0.22:
                score += 1
                
            # Point 2: Clear Close Above Resistance (2 pts)
            # Close >= Resistance + 0.2 * ATR (Never High > Resistance!)
            if c >= ceil + 0.2 * cur_atr:
                score += 2
            elif c > ceil:
                score += 1
                
            # Point 3: Strong Breakout Candle (2 pts)
            # Body / Range >= 0.60 and Close Location >= 0.75
            rng = max(h - l, 1e-4)
            body = c - o
            body_ratio = body / rng
            close_loc = (c - l) / rng
            if body_ratio >= 0.60 and close_loc >= 0.75 and c > o:
                score += 2
            elif body_ratio >= 0.40 and close_loc >= 0.65 and c > o:
                score += 1
                
            # Point 4: Relative Volume (2 pts)
            # Relative Volume >= 2.0x SMA20
            rvol = v / sma_v if sma_v > 0 else 1.0
            if rvol >= 2.0:
                score += 2
            elif rvol >= 1.5:
                score += 1
                
            # Point 5: No Excessive Extension (1 pt)
            # (Close - Resistance) <= 1.0 * ATR
            if (c - ceil) <= 1.0 * cur_atr:
                score += 1
                
            # Point 6: No Immediate Rejection (1 pt)
            # Next candle must not close back below resistance
            next_c = mat[i+1, 3]
            if next_c >= ceil:
                score += 1
                
            # We filter out setups scoring < 6 (as specified: < 6 ignore)
            if score < 6:
                continue
                
            # ---------------------------------------------------------
            # TRADE EXECUTION ENGINE
            # ---------------------------------------------------------
            entry_date = dates[i+1]
            entry_p = mat[i+1, 0] # Open next day
            
            # Structural Base Floor Stop
            stop_p = max(floor * 0.985, ceil - 1.2 * cur_atr)
            risk_cash = entry_p - stop_p
            risk_pct = risk_cash / entry_p
            if risk_pct > 0.06 or risk_pct < 0.015:
                continue
                
            t1_p = entry_p * 1.035 # +3.5% Surveillance scale-out
            measured_target = entry_p + (ceil - floor)
            measured_target = max(measured_target, entry_p * 1.12)
            
            hit_t1 = False
            t1_ret = 0.0
            exit_reason = None
            exit_price = 0.0
            pnl_net = 0.0
            r_mult = 0.0
            
            for j in range(i+1, min(n, i+25)):
                bj_h = mat[j, 1]
                bj_l = mat[j, 2]
                bj_o = mat[j, 0]
                bj_c = mat[j, 3]
                
                if not hit_t1:
                    # Check Stop Loss
                    if bj_l <= stop_p:
                        exit_price = min(bj_o, stop_p)
                        pnl_net = (exit_price - entry_p) / entry_p - FRICTION
                        r_mult = pnl_net / risk_pct
                        exit_reason = 'Stop Loss'
                        last_trade_bar = j
                        break
                    # Check Target 1 (+3.5%)
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - FRICTION
                        stop_p = entry_p * (1.0 + FRICTION) # Trail to breakeven
                else:
                    # After T1 hit: Active Surveillance on remaining 50%
                    prior_l = mat[j-1, 2]
                    candle_r = max(bj_h - bj_l, 1e-4)
                    c_body = abs(bj_c - bj_o)
                    c_wick = bj_h - max(bj_o, bj_c)
                    
                    is_doji = (c_body / bj_o) <= 0.0035
                    is_shooting_star = (c_wick / candle_r) >= 0.50
                    is_breakdown = (bj_c < prior_l)
                    
                    if bj_h >= measured_target:
                        t2_ret = (measured_target - entry_p) / entry_p - FRICTION
                        pnl_net = 0.5 * t1_ret + 0.5 * t2_ret
                        r_mult = pnl_net / risk_pct
                        exit_reason = 'Measured Target Hit'
                        last_trade_bar = j
                        break
                    elif (is_doji or is_shooting_star or is_breakdown) and (bj_c - entry_p)/entry_p >= 0.03:
                        t2_ret = (bj_c - entry_p) / entry_p - FRICTION
                        pnl_net = 0.5 * t1_ret + 0.5 * t2_ret
                        r_mult = pnl_net / risk_pct
                        exit_reason = 'Surveillance Profit Lock'
                        last_trade_bar = j
                        break
                    elif bj_l <= stop_p:
                        # Breakeven trailed
                        pnl_net = 0.5 * t1_ret
                        r_mult = pnl_net / risk_pct
                        exit_reason = 'Breakeven Trailed'
                        last_trade_bar = j
                        break
            else:
                last_c = mat[min(n-1, i+24), 3]
                if not hit_t1:
                    pnl_net = (last_c - entry_p) / entry_p - FRICTION
                else:
                    t2_ret = (last_c - entry_p) / entry_p - FRICTION
                    pnl_net = 0.5 * t1_ret + 0.5 * t2_ret
                r_mult = pnl_net / risk_pct
                exit_reason = 'Time Exit (25d)'
                last_trade_bar = i + 24
                
            scored_trades.append({
                'date': entry_date,
                'symbol': sym,
                'score': score,
                'entry_p': entry_p,
                'pnl': pnl_net,
                'r_multiple': r_mult,
                'win': pnl_net > 0,
                'reason': exit_reason,
                'is_oos': entry_date >= split_date
            })

    tdf = pd.DataFrame(scored_trades)
    
    # -------------------------------------------------------------
    # STATISTICAL REPORTING BY SCORE TIER
    # -------------------------------------------------------------
    tiers = [
        ("TIER 1: A+ BREAKOUTS (Score 9-10/10)", tdf[tdf['score'] >= 9]),
        ("TIER 2: STRONG BREAKOUTS (Score 8/10)", tdf[tdf['score'] == 8]),
        ("TIER 3: GOOD BREAKOUTS (Score 7/10)", tdf[tdf['score'] == 7]),
        ("TIER 4: BORDERLINE (Score 6/10)", tdf[tdf['score'] == 6]),
        ("ALL QUALIFIED (Score 8-10)", tdf[tdf['score'] >= 8]),
    ]
    
    for title, subset in tiers:
        print("\n" + "="*80)
        print(f" {title} ")
        print("="*80)
        
        for name, sub in [("ALL 3 YEARS (2023-2026)", subset),
                          ("IN-SAMPLE (Train: 2023-Sep 2025)", subset[~subset['is_oos']]),
                          ("OUT-OF-SAMPLE (Holdout: Sep 2025-2026)", subset[subset['is_oos']])]:
            nt = len(sub)
            if nt == 0:
                continue
            wins = sub[sub['win']]
            losses = sub[~sub['win']]
            n_w = len(wins)
            n_l = len(losses)
            wr, ci_l, ci_h = calculate_wilson_ci(n_w, nt)
            
            tot_w = wins['pnl'].sum()
            tot_l = abs(losses['pnl'].sum()) if n_l > 0 else 1e-4
            pf = tot_w / tot_l
            
            avg_w = wins['pnl'].mean() * 100 if n_w > 0 else 0.0
            avg_l = losses['pnl'].mean() * 100 if n_l > 0 else 0.0
            payoff = abs(avg_w / avg_l) if avg_l != 0 else 0.0
            
            exp_pct = sub['pnl'].mean() * 100
            exp_r = sub['r_multiple'].mean()
            
            # Cumulative drawdown
            cum_returns = (1 + sub['pnl']).cumprod()
            peak = cum_returns.cummax()
            dd = (cum_returns - peak) / peak
            max_dd = dd.min() * 100 if len(dd) > 0 else 0.0
            
            print(f"\n--- {name} ---")
            print(f"  Trades Count:        {nt} ({nt/3.0:.1f} trades/yr | {nt/(3.0*52):.1f} calls/wk)")
            print(f"  Win Rate:            {wr*100:.2f}% (95% Wilson CI: [{ci_l*100:.1f}%, {ci_h*100:.1f}%])")
            print(f"  Profit Factor (PF):  {pf:.2f}")
            print(f"  Expectancy E(R):     +{exp_r:.3f}R (+{exp_pct:.2f}% net per trade)")
            print(f"  Average Win:         +{avg_w:.2f}%")
            print(f"  Average Loss:        {avg_l:.2f}%")
            print(f"  Payoff Ratio:        {payoff:.2f} : 1")
            print(f"  Max Drawdown:        {max_dd:.2f}%")
            print(f"  Exit Breakdown:")
            for r, c in sub['reason'].value_counts().items():
                print(f"    - {r:26}: {c} ({c/nt*100:.1f}%)")

if __name__ == '__main__':
    run_rigorous_10_point_backtest()
