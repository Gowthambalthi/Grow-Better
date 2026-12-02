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

def run_calibrated_3y_backtest():
    print("Loading 3-year OHLCV data for liquid NSE universe...")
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
    FRICTION = 0.0028 # 0.28% round-trip Zerodha delivery friction
    lookback_base = 45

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
            prior_close = df.iloc[i - 1]['close']
            
            c = row['close']
            o = row['open']
            vol = row['volume']
            vol_sma = row['vol_sma20']
            atr = row['atr14']
            ema50 = row['ema50']
            ema200 = row['ema200']
            
            if pd.isna(vol_sma) or vol_sma <= 0 or pd.isna(atr) or atr <= 0:
                continue
                
            # -----------------------------------------------------------------
            # 1. USER RULE: REJECT RED BREAKOUT BARS (The RKFORGE Filter)
            # Breakout day MUST close green!
            # -----------------------------------------------------------------
            if c <= o:
                continue

            # -----------------------------------------------------------------
            # 2. USER RULE: REJECT NEWS GAP-UPS (The COLPAL Gap-Fill Filter)
            # Gap up > 2.0% leaves a large vacuum gap that sucks price down
            # -----------------------------------------------------------------
            gap_pct = (o - prior_close) / prior_close * 100
            if gap_pct >= 2.0:
                continue

            # -----------------------------------------------------------------
            # 3. BASE QUALITY: Clean Horizontal Ceiling & Floor
            # -----------------------------------------------------------------
            ceil = prev_rows['high'].max()
            floor = prev_rows['low'].min()
            base_depth = (ceil - floor) / ceil
            
            # Base must be tight: between 4% and 18% depth
            if 0.04 <= base_depth <= 0.18:
                # Distinct touches within 1.2% of ceiling
                touch_mask = (prev_rows['high'] >= ceil * 0.988)
                touch_indices = np.where(touch_mask)[0]
                distinct_touches = 0
                last_idx = -99
                for t_idx in touch_indices:
                    if t_idx - last_idx >= 4:
                        distinct_touches += 1
                        last_idx = t_idx
                        
                if distinct_touches >= 3 and (ema50 > ema200 or c > ema200):
                    # Confirmed break above ceiling on 1.8x volume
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

    print(f"Total calibrated setups across 905 stocks (fakes removed): {len(setups)}")

    # Forward trade simulation with User's Doji/Reversal Profit-Taking Rule
    trades = []
    for s in setups:
        sym = s['sym']
        df = stock_dfs[sym]
        i = s['bar_idx']
        ceil = s['ceil']
        floor = s['floor']
        entry = s['close']
        stop = floor * 0.985 # Structural floor stop
        risk = entry - stop
        if risk <= 0: continue
        target = ceil + (ceil - floor) # Measured Move
        
        exit_p = None
        exit_reason = None
        exit_date = None
        
        for fwd_idx in range(i + 1, min(i + 35, len(df))):
            fwd_row = df.iloc[fwd_idx]
            fh = fwd_row['high']
            fl = fwd_row['low']
            fc = fwd_row['close']
            fo = fwd_row['open']
            fd = fwd_row['date']
            
            # Check Stop Loss
            if fl <= stop:
                exit_p = stop
                exit_reason = 'STOP_LOSS'
                exit_date = fd
                break
                
            # USER RULE: If stock moved >= +3.0%, check daily for Doji, Shooting Star, or breakdown
            gain_pct = (fc - entry) / entry * 100
            if gain_pct >= 3.0:
                body_pct = abs(fc - fo) / fo * 100
                candle_range = fh - fl
                upper_wick = fh - max(fo, fc)
                
                # Check A: Doji (body <= 0.35%)
                is_doji = (body_pct <= 0.35)
                # Check B: Shooting star / upper rejection (upper wick >= 50% of candle range)
                is_shooting_star = (candle_range > 0 and (upper_wick / candle_range) >= 0.50)
                # Check C: Breakdown below previous day's low
                prev_low = df.iloc[fwd_idx - 1]['low']
                is_breakdown = (fc < prev_low)
                
                if is_doji or is_shooting_star or is_breakdown:
                    exit_p = fc
                    exit_reason = 'DOJI_REVERSAL_EXIT'
                    exit_date = fd
                    break
                    
            # Check Full Target
            if fh >= target:
                exit_p = target
                exit_reason = 'TARGET'
                exit_date = fd
                break
                
        if exit_p is None:
            last_row = df.iloc[min(i + 35, len(df) - 1)]
            exit_p = last_row['close']
            exit_date = last_row['date']
            exit_reason = 'TIME_STOP'
            
        net_ret = ((exit_p - entry) / entry) - FRICTION
        r = (entry * net_ret) / risk
        trades.append({
            'sym': sym,
            'entry_date': s['date'].strftime('%Y-%m-%d'),
            'entry_price': entry,
            'exit_date': exit_date.strftime('%Y-%m-%d'),
            'exit_price': exit_p,
            'exit_reason': exit_reason,
            'net_return': net_ret,
            'r_multiple': r,
            'win': bool(r > 0),
            'split': 'IS' if s['date'] < split_date else 'OOS'
        })

    with open('data/backtest_3y_calibrated_trades.json', 'w') as f:
        json.dump(trades, f, indent=2)

    df_tr = pd.DataFrame(trades)
    print("\n=======================================================")
    print("CALIBRATED 3-YEAR FULL UNIVERSE RESULTS (FAKES REMOVED)")
    print("=======================================================")
    print(f"Total Completed Trades: {len(df_tr)}")
    print(f"Exits Breakdown:\n{df_tr['exit_reason'].value_counts()}")
    
    for split in ['FULL', 'IS', 'OOS']:
        sub = df_tr if split == 'FULL' else df_tr[df_tr['split'] == split]
        n = len(sub)
        wins = sub['win'].sum()
        wr, wr_l, wr_h = calculate_wilson_ci(wins, n)
        r_list = sub['r_multiple'].tolist()
        exp_r = np.mean(r_list)
        win_r = [x for x in r_list if x > 0]
        loss_r = [abs(x) for x in r_list if x <= 0]
        pf = (sum(win_r) / sum(loss_r)) if sum(loss_r) > 0 else 99.0
        payoff = (np.mean(win_r) / np.mean(loss_r)) if len(win_r) > 0 and len(loss_r) > 0 else 0.0
        net_r = sum(r_list)
        print(f"\n--- {split} ---")
        print(f"  Trades: {n}")
        print(f"  Win Rate: {wr*100:.2f}%  [95% Wilson CI: {wr_l*100:.2f}% - {wr_h*100:.2f}%]")
        print(f"  Expectancy E(R): +{exp_r:.3f}R")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Payoff: {payoff:.2f}:1")
        print(f"  Net R: +{net_r:.2f}R")

    # Now extract the remaining FAILED TRADES
    failed_trades = df_tr[df_tr['exit_reason'] == 'STOP_LOSS'].copy()
    print(f"\n=======================================================")
    print(f"REMAINING FAILED TRADES AUDIT (Total: {len(failed_trades)})")
    print(f"=======================================================")
    
    failed_details = []
    for idx, r in failed_trades.iterrows():
        sym = r['sym']
        df_s = stock_dfs.get(sym)
        e_date = pd.to_datetime(r['entry_date'])
        x_date = pd.to_datetime(r['exit_date'])
        sub_df = df_s[(df_s['date'] >= e_date) & (df_s['date'] <= x_date)]
        max_gain = (sub_df['high'].max() - r['entry_price']) / r['entry_price'] * 100 if len(sub_df) > 0 else 0.0
        failed_details.append({
            'sym': sym,
            'entry_date': r['entry_date'],
            'entry_price': r['entry_price'],
            'exit_date': r['exit_date'],
            'exit_price': r['exit_price'],
            'loss_pct': r['net_return'] * 100,
            'max_gain_pct': max_gain,
            'r_multiple': r['r_multiple']
        })
        
    with open('data/calibrated_remaining_failures.json', 'w') as f:
        json.dump(failed_details, f, indent=2)

if __name__ == '__main__':
    run_calibrated_3y_backtest()
