import json
import os
import math
import numpy as np
import pandas as pd

def calculate_wilson_ci(wins, total):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def run_realistic_backtest():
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
            if len(candles) < 250:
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

    sample_df = next(iter(stock_dfs.values()))
    all_dates = sorted(list(set(sample_df['date'])))
    split_date = pd.to_datetime('2025-09-16')
    FRICTION = 0.0028
    lookback_base = 45

    # Detect breakout setups
    setups = []
    for day_idx in range(200, len(all_dates) - 35):
        curr_date = all_dates[day_idx]
        daily_triggers = []
        for sym, df in stock_dfs.items():
            if day_idx >= len(df) or df.loc[day_idx, 'date'] != curr_date:
                match = df.index[df['date'] == curr_date]
                if len(match) == 0:
                    continue
                i = match[0]
            else:
                i = day_idx
            if i < lookback_base + 1:
                continue
            row = df.iloc[i]
            prev_rows = df.iloc[i - lookback_base : i]
            c = row['close']
            vol = row['volume']
            vol_sma = row['vol_sma20']
            atr = row['atr14']
            ema50 = row['ema50']
            ema200 = row['ema200']
            if pd.isna(vol_sma) or vol_sma <= 0 or pd.isna(atr) or atr <= 0:
                continue
            ceil = prev_rows['high'].max()
            floor = prev_rows['low'].min()
            base_depth = (ceil - floor) / ceil
            if 0.04 <= base_depth <= 0.18:
                touch_mask = (prev_rows['high'] >= ceil * 0.985)
                touch_indices = np.where(touch_mask)[0]
                distinct_touches = 0
                last_idx = -99
                for t_idx in touch_indices:
                    if t_idx - last_idx >= 4:
                        distinct_touches += 1
                        last_idx = t_idx
                if distinct_touches >= 3 and (ema50 > ema200 or c > ema200):
                    if c > ceil * 1.002 and vol >= 1.8 * vol_sma:
                        vol_surge = vol / vol_sma
                        score = vol_surge * (1.0 / base_depth) * distinct_touches
                        daily_triggers.append({
                            'sym': sym, 'date': curr_date, 'bar_idx': i,
                            'ceil': ceil, 'floor': floor, 'base_depth': base_depth,
                            'touches': distinct_touches, 'close': c, 'atr': atr,
                            'vol_surge': vol_surge, 'score': score
                        })
        if daily_triggers:
            daily_triggers.sort(key=lambda x: x['score'], reverse=True)
            setups.extend(daily_triggers[:1])

    print(f"Total setups: {len(setups)}")

    # Test 3 Trade Management Strategies:
    # Model 1: Rigid High Target (+10% / Measured Move), Tight Stop (-3.5%), No Trailing Breakeven
    # Model 2: Structural Floor Stop, Breakeven at +1.5R, Exit at +2.0R or Trail 20 EMA
    # Model 3: Two-Tier Target: 50% at +5% (1.5R) -> Move Stop to Breakeven -> 50% at Measured Move (+10% to +14%)
    
    models = ['Rigid_TightStop', 'Structural_Breakeven', 'TwoTier_Swing']
    
    for m in models:
        trades = []
        for s in setups:
            sym = s['sym']
            df = stock_dfs[sym]
            i = s['bar_idx']
            ceil = s['ceil']
            floor = s['floor']
            atr = s['atr']
            entry = s['close']
            
            if m == 'Rigid_TightStop':
                stop = ceil - 1.2 * atr
                target = ceil + (ceil - floor)
                risk = entry - stop
                if risk <= 0: continue
                exit_p = None
                for fwd_idx in range(i + 1, min(i + 35, len(df))):
                    fwd_row = df.iloc[fwd_idx]
                    if fwd_row['low'] <= stop:
                        exit_p = stop; break
                    if fwd_row['high'] >= target:
                        exit_p = target; break
                if exit_p is None:
                    exit_p = df.iloc[min(i + 35, len(df) - 1)]['close']
                net_ret = ((exit_p - entry) / entry) - FRICTION
                r = (entry * net_ret) / risk
                trades.append({'win': r > 0, 'r': r, 'is_oos': s['date'] >= split_date})

            elif m == 'Structural_Breakeven':
                # Structural floor stop
                stop = floor * 0.985
                target = ceil + (ceil - floor)
                risk = entry - stop
                if risk <= 0: continue
                exit_p = None
                be_active = False
                curr_stop = stop
                for fwd_idx in range(i + 1, min(i + 35, len(df))):
                    fwd_row = df.iloc[fwd_idx]
                    # Check if reached +1.2R -> move stop to Breakeven (entry + friction)
                    if not be_active and (fwd_row['high'] - entry) >= 1.2 * risk:
                        be_active = True
                        curr_stop = entry * (1.0 + FRICTION) # Breakeven
                    if fwd_row['low'] <= curr_stop:
                        exit_p = curr_stop; break
                    if fwd_row['high'] >= target:
                        exit_p = target; break
                    if be_active and fwd_row['close'] < fwd_row['ema20']:
                        exit_p = fwd_row['close']; break
                if exit_p is None:
                    exit_p = df.iloc[min(i + 35, len(df) - 1)]['close']
                net_ret = ((exit_p - entry) / entry) - FRICTION
                r = (entry * net_ret) / risk
                trades.append({'win': r > 0, 'r': r, 'is_oos': s['date'] >= split_date})

            elif m == 'TwoTier_Swing':
                # Realistic Swing Trader:
                # Floor stop
                stop = floor * 0.985
                t1 = entry + 1.2 * (entry - stop) # T1 = 1.2R (approx +5-6%)
                t2 = ceil + (ceil - floor)         # T2 = Measured Move (+10-14%)
                risk = entry - stop
                if risk <= 0: continue
                
                t1_hit = False
                exit_p1 = None
                exit_p2 = None
                curr_stop = stop
                
                for fwd_idx in range(i + 1, min(i + 35, len(df))):
                    fwd_row = df.iloc[fwd_idx]
                    # Check T1
                    if not t1_hit and fwd_row['high'] >= t1:
                        t1_hit = True
                        exit_p1 = t1
                        curr_stop = entry * (1.0 + FRICTION) # Stop on 2nd half moved to BE!
                    if fwd_row['low'] <= curr_stop:
                        if not t1_hit:
                            exit_p1 = curr_stop
                        exit_p2 = curr_stop
                        break
                    if t1_hit and fwd_row['high'] >= t2:
                        exit_p2 = t2
                        break
                    if t1_hit and fwd_row['close'] < fwd_row['ema20']:
                        exit_p2 = fwd_row['close']
                        break
                if exit_p1 is None:
                    exit_p1 = df.iloc[min(i + 35, len(df) - 1)]['close']
                if exit_p2 is None:
                    exit_p2 = df.iloc[min(i + 35, len(df) - 1)]['close']
                    
                net_ret = (0.5 * (exit_p1 - entry) / entry + 0.5 * (exit_p2 - entry) / entry) - FRICTION
                r = (entry * net_ret) / risk
                trades.append({'win': r > 0, 'r': r, 'is_oos': s['date'] >= split_date})

        df_tr = pd.DataFrame(trades)
        wins = df_tr['win'].sum()
        wr, wr_l, wr_h = calculate_wilson_ci(wins, len(df_tr))
        exp_r = df_tr['r'].mean()
        win_r = [x for x in df_tr['r'] if x > 0]
        loss_r = [abs(x) for x in df_tr['r'] if x <= 0]
        pf = (sum(win_r) / sum(loss_r)) if sum(loss_r) > 0 else 99.0
        payoff = (np.mean(win_r) / np.mean(loss_r)) if len(win_r) > 0 and len(loss_r) > 0 else 0.0
        
        print(f"\n=======================================================")
        print(f"MODEL: {m}")
        print(f"Total Trades: {len(df_tr)}")
        print(f"Win Rate: {wr*100:.2f}%  [95% Wilson CI: {wr_l*100:.2f}% - {wr_h*100:.2f}%]")
        print(f"Expectancy E(R): +{exp_r:.3f}R")
        print(f"Profit Factor: {pf:.2f}")
        print(f"Payoff Ratio: {payoff:.2f}:1")
        print(f"Net Cumulative R: +{df_tr['r'].sum():.2f}R")

if __name__ == '__main__':
    run_realistic_backtest()
