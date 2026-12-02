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

def run_resistance_breakout_master():
    print("Loading 3-year OHLCV data for 1,006 NSE liquid stocks...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    stock_dfs = {}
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
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df = df.sort_values('date').reset_index(drop=True)
            df['vol_sma20'] = df['volume'].rolling(20).mean()
            df['ema20'] = df['close'].ewm(span=20, adjust=False).mean()
            df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
            df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
            tr = np.maximum(df['high'] - df['low'], np.maximum(np.abs(df['high'] - df['close'].shift(1)), np.abs(df['low'] - df['close'].shift(1))))
            df['atr14'] = tr.rolling(14).mean()
            stock_dfs[sym] = df
        except:
            continue

    print(f"Loaded {len(stock_dfs)} liquid NSE stocks.", flush=True)
    
    # -------------------------------------------------------------
    # PART 1: 3-YEAR HISTORICAL BACKTEST WITH USER RULES
    # -------------------------------------------------------------
    split_date = pd.to_datetime('2025-09-16')
    lookback_base = 45
    trades = []
    
    for sym, df in stock_dfs.items():
        n = len(df)
        last_trade_bar = -99
        for i in range(80, n - 22):
            if i <= last_trade_bar + 10:
                continue
            row = df.iloc[i]
            prev_rows = df.iloc[max(0, i - lookback_base) : i]
            
            c = row['close']
            o = row['open']
            h = row['high']
            l = row['low']
            vol = row['volume']
            vol_sma = row['vol_sma20']
            atr = row['atr14']
            ema50 = row['ema50']
            ema200 = row['ema200']
            
            if pd.isna(vol_sma) or vol_sma < 15000 or pd.isna(atr) or atr <= 0:
                continue
            if c <= o: # User Rule 1: Breakout candle MUST be green
                continue
            if c < ema200: # Stage 2 trend health
                continue
                
            ceil = prev_rows['high'].max()
            floor = prev_rows['low'].min()
            base_depth = (ceil - floor) / ceil
            
            # Base constraints
            if base_depth > 0.18 or base_depth < 0.04:
                continue
                
            # 52W High constraint (within 3.5%)
            w52_high = df.iloc[max(0, i-250) : i]['high'].max()
            if ceil < w52_high * 0.965:
                continue
                
            # Distinct ceiling touches >= 2
            touch_mask = (prev_rows['high'] >= ceil * 0.985)
            touch_indices = np.where(touch_mask)[0]
            distinct_touches = 0
            last_touch_idx = -99
            for t_idx in touch_indices:
                if t_idx - last_touch_idx >= 4:
                    distinct_touches += 1
                    last_touch_idx = t_idx
            if distinct_touches < 2:
                continue
                
            # Breakout trigger
            if c <= ceil * 1.002:
                continue
            if c > ceil + 0.6 * atr: # Buy pocket limit
                continue
                
            rng = max(h - l, 1e-4)
            upper_wick = (h - max(o, c)) / rng
            if upper_wick > 0.28: # Avoid upper wick rejection
                continue
                
            vol_surge = vol / vol_sma
            if vol_surge < 1.4: # Volume expansion
                continue
                
            # Gap filter (COLPAL rule)
            prev_c = df.iloc[i-1]['close']
            if (o - prev_c) / prev_c >= 0.02:
                continue
                
            # Execute next day
            entry_row = df.iloc[i+1]
            entry_date = entry_row['date']
            entry_p = entry_row['open']
            
            # Structural floor stop
            stop_p = max(floor, ceil - 0.9 * atr)
            risk_pct = (entry_p - stop_p) / entry_p
            if risk_pct > 0.055 or risk_pct < 0.015:
                continue
                
            t1_p = entry_p * 1.035
            runner_target = max(entry_p * 1.12, entry_p + (ceil - floor))
            
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(i+1, min(n, i+22)):
                bj = df.iloc[j]
                bj_h, bj_l, bj_o, bj_c = bj['high'], bj['low'], bj['open'], bj['close']
                
                if not hit_t1:
                    if bj_l <= stop_p:
                        pnl = (min(bj_o, stop_p) - entry_p) / entry_p - 0.0028
                        trades.append({'date': entry_date, 'symbol': sym, 'pnl': pnl, 'win': pnl > 0, 'reason': 'Stop Loss', 'is_oos': entry_date >= split_date})
                        last_trade_bar = j
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - 0.0028
                        stop_p = entry_p * 1.0028 # Breakeven trailing
                else:
                    # User's +3% Active Surveillance Rule:
                    # If candle closes below prior candle's low, lock in runner profit!
                    prior_bar_l = df.iloc[j-1]['low']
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
                last_c = df.iloc[min(n-1, i+21)]['close']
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
    print(f"Total Trades Identified: {len(tdf)}")
    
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
    # PART 2: SCAN RECENT / ACTIVE MARKET FOR BREAKOUT CALLS
    # -------------------------------------------------------------
    print("\nScanning recent market window (latest 10 sessions) for all active Resistance Breakout calls...", flush=True)
    all_calls = []
    
    for sym, df in stock_dfs.items():
        n = len(df)
        if n < 80:
            continue
            
        # Scan last 10 days
        for lookback_offset in range(0, 10):
            idx = n - 1 - lookback_offset
            row = df.iloc[idx]
            prev_rows = df.iloc[max(0, idx - 45) : idx]
            
            c = row['close']
            o = row['open']
            h = row['high']
            l = row['low']
            vol = row['volume']
            vol_sma = row['vol_sma20']
            atr = row['atr14']
            ema200 = row['ema200']
            date_str = row['date'].strftime('%Y-%m-%d')
            
            if pd.isna(vol_sma) or vol_sma < 15000 or pd.isna(atr):
                continue
                
            ceil = prev_rows['high'].max()
            floor = prev_rows['low'].min()
            base_depth = (ceil - floor) / ceil
            
            if base_depth > 0.18 or base_depth < 0.04:
                continue
                
            w52_high = df.iloc[max(0, idx-250) : idx]['high'].max()
            if ceil < w52_high * 0.95:
                continue
                
            rng = max(h - l, 1e-4)
            upper_wick = (h - max(o, c)) / rng
            vol_surge = vol / vol_sma if vol_sma > 0 else 1.0
            
            # Classification
            if c >= ceil * 1.002 and c > o and upper_wick <= 0.28 and vol_surge >= 1.3:
                # Confirmed Real Breakout
                latest_price = df.iloc[-1]['close']
                t1 = round(c * 1.035, 2)
                t2 = round(c + (ceil - floor), 2)
                stop_loss = round(max(floor, ceil - 0.9 * atr), 2)
                risk_pct = round((c - stop_loss) / c * 100, 2)
                reward_pct = round((t2 - c) / c * 100, 2)
                
                # Check if throwback retest is active today
                is_retesting = False
                if lookback_offset > 0:
                    current_bar = df.iloc[-1]
                    if abs(current_bar['low'] - ceil) / ceil <= 0.015 and current_bar['close'] >= ceil * 0.995:
                        is_retesting = True
                        
                all_calls.append({
                    'symbol': sym,
                    'status': 'REAL_BREAKOUT_RETEST' if is_retesting else 'REAL_BREAKOUT',
                    'badge': '[REAL BREAKOUT - THROWBACK RETEST]' if is_retesting else '[CONFIRMED REAL BREAKOUT]',
                    'breakout_date': date_str,
                    'days_ago': lookback_offset,
                    'breakout_price': round(c, 2),
                    'current_price': round(latest_price, 2),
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
                break # Avoid duplicate calls for same stock
                
            elif h >= ceil * 0.99 and c >= ceil * 0.975 and lookback_offset == 0:
                # Currently testing ceiling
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

    # Save to JSON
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
    run_resistance_breakout_master()
