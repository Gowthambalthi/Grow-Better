import os
import json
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

def run_proper_system():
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
            df['ema10'] = df['close'].ewm(span=10, adjust=False).mean()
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

    setups = []
    for day_idx in range(250, len(all_dates) - 35):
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
            if i < 250:
                continue
            row = df.iloc[i]
            prev_rows = df.iloc[i - lookback_base : i]
            prior_close = df.iloc[i - 1]['close']
            
            c = row['close']
            o = row['open']
            l = row['low']
            vol = row['volume']
            vol_sma = row['vol_sma20']
            atr = row['atr14']
            ema50 = row['ema50']
            ema200 = row['ema200']
            
            if pd.isna(vol_sma) or vol_sma <= 0 or pd.isna(atr) or atr <= 0:
                continue
            if c <= o:
                continue # Green breakout bar only
            gap_pct = (o - prior_close) / prior_close * 100
            if gap_pct >= 2.0:
                continue # No news gap-ups
                
            ceil = prev_rows['high'].max()
            floor = prev_rows['low'].min()
            base_depth = (ceil - floor) / ceil
            
            # 52-week high check (within 3% of 250-day high)
            high_250 = df.iloc[i - 250 : i]['high'].max()
            is_at_52w = (ceil >= high_250 * 0.97)
            
            if is_at_52w and (0.04 <= base_depth <= 0.18):
                touch_mask = (prev_rows['high'] >= ceil * 0.988)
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
                            'touches': distinct_touches, 'close': c, 'open': o,
                            'low': l, 'atr': atr, 'vol_surge': vol_surge, 'score': score
                        })
        if daily_triggers:
            daily_triggers.sort(key=lambda x: x['score'], reverse=True)
            setups.extend(daily_triggers[:1])

    print(f"Total 52W High verified setups: {len(setups)}")

    # Test 2 Real Swing Trader Exit Strategies:
    # Model 1: PROPER TIGHT STOP (Just below ceiling / breakout candle low)
    # Stop = max(Ceiling * 0.98, Breakout Low * 0.99) -> Risk is only 2.5% to 3.0%!
    # Once up +3.5% -> Stop moved to Breakeven!
    # Let runners run to Measured Target (+10-15%) or 10 EMA close
    
    trades = []
    for s in setups:
        sym = s['sym']
        df = stock_dfs[sym]
        i = s['bar_idx']
        ceil = s['ceil']
        floor = s['floor']
        entry = s['close']
        
        # PROPER TIGHT SWING STOP:
        # Just below the ceiling retest zone (max 3% risk, NOT 8-10% down at base floor!)
        initial_stop = max(ceil * 0.975, s['low'] * 0.99)
        risk = entry - initial_stop
        if risk <= 0 or (risk / entry) > 0.05:
            # Skip if risk is greater than 5%
            initial_stop = entry * 0.965 # Cap risk at 3.5%
            risk = entry - initial_stop
            
        target = ceil + (ceil - floor) # Measured Move target (+10% to +18%)
        
        curr_stop = initial_stop
        exit_p = None
        exit_reason = None
        be_active = False
        
        for fwd_idx in range(i + 1, min(i + 35, len(df))):
            fwd_row = df.iloc[fwd_idx]
            fh, fl, fc, fo = fwd_row['high'], fwd_row['low'], fwd_row['close'], fwd_row['open']
            
            # Check Stop Loss
            if fl <= curr_stop:
                exit_p = curr_stop
                exit_reason = 'BREAKEVEN' if be_active else 'STOP_LOSS'
                break
                
            gain_pct = (fh - entry) / entry * 100
            
            # 1. Breakeven Rule: Once stock gains +3.5%, move stop to BREAKEVEN (entry + friction)!
            if not be_active and gain_pct >= 3.5:
                be_active = True
                curr_stop = entry * (1.0 + FRICTION) # Zero-risk trade now!
                
            # 2. Check Full Target
            if fh >= target:
                exit_p = target
                exit_reason = 'TARGET'
                break
                
            # 3. Trailing Stop: Once past +5% gain, trail along 10 EMA to capture runners (+10% to +25%)!
            if gain_pct >= 5.0:
                if fc < fwd_row['ema10']:
                    exit_p = fc
                    exit_reason = 'TRAIL_EMA10'
                    break
                    
        if exit_p is None:
            last_row = df.iloc[min(i + 35, len(df) - 1)]
            exit_p = last_row['close']
            exit_reason = 'TIME_STOP'
            
        net_ret = ((exit_p - entry) / entry) - FRICTION
        r = (entry * net_ret) / risk
        trades.append({
            'sym': sym,
            'entry_date': s['date'].strftime('%Y-%m-%d'),
            'entry_price': entry,
            'exit_price': exit_p,
            'exit_reason': exit_reason,
            'net_return': net_ret,
            'r': r,
            'win': bool(net_ret > 0),
            'is_oos': s['date'] >= split_date
        })

    df_tr = pd.DataFrame(trades)
    print("\n=======================================================")
    print("PROPER INSTITUTIONAL SWING SYSTEM (PROPER STOP & RUNNERS)")
    print("=======================================================")
    print(f"Total Completed Trades: {len(df_tr)}")
    print(f"Exit Breakdown:\n{df_tr['exit_reason'].value_counts()}")
    
    wins = df_tr['win'].sum()
    wr, wr_l, wr_h = calculate_wilson_ci(wins, len(df_tr))
    r_list = df_tr['r'].tolist()
    exp_r = np.mean(r_list)
    win_r = [x for x in r_list if x > 0]
    loss_r = [abs(x) for x in r_list if x <= 0]
    pf = (sum(win_r) / sum(loss_r)) if sum(loss_r) > 0 else 99.0
    payoff = (np.mean(win_r) / np.mean(loss_r)) if len(win_r) > 0 and len(loss_r) > 0 else 0.0
    
    # Calculate average win % and average loss %
    win_rets = [t['net_return'] * 100 for t in trades if t['net_return'] > 0]
    loss_rets = [t['net_return'] * 100 for t in trades if t['net_return'] <= 0]
    avg_win_pct = np.mean(win_rets) if win_rets else 0.0
    avg_loss_pct = np.mean(loss_rets) if loss_rets else 0.0
    
    print(f"\nWin Rate: {wr*100:.2f}%  [95% Wilson CI: {wr_l*100:.2f}% - {wr_h*100:.2f}%]")
    print(f"Average Win Size: +{avg_win_pct:.2f}%")
    print(f"Average Loss Size: {avg_loss_pct:.2f}%")
    print(f"Payoff Ratio: {payoff:.2f} : 1")
    print(f"Expectancy E(R): +{exp_r:.3f}R")
    print(f"PROFIT FACTOR: {pf:.2f}")
    print(f"Net Cumulative R: +{sum(r_list):.2f}R")

if __name__ == '__main__':
    run_proper_system()
