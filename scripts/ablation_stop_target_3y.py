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

def run_stop_ablation():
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

    # Detect all valid breakout setups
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

    print(f"Total raw setup days: {len(setups)}")

    # Test 3 Stop Configurations
    configs = [
        {'name': 'Tight Ceiling Stop (Ceil - 1.0 ATR)', 'stop_type': 'tight'},
        {'name': 'Mid-Base Stop (50% Base Depth)', 'stop_type': 'mid'},
        {'name': 'Structural Floor Stop (Floor * 0.985)', 'stop_type': 'floor'}
    ]

    results = []
    for cfg in configs:
        st_type = cfg['stop_type']
        trades = []
        for s in setups:
            sym = s['sym']
            df = stock_dfs[sym]
            i = s['bar_idx']
            ceil = s['ceil']
            floor = s['floor']
            atr = s['atr']
            entry = s['close']
            
            if st_type == 'tight':
                stop = ceil - 1.0 * atr
            elif st_type == 'mid':
                stop = ceil - 0.5 * (ceil - floor)
            elif st_type == 'floor':
                stop = floor * 0.985
                
            risk = entry - stop
            if risk <= 0:
                continue
            target = ceil + (ceil - floor) # Measured Move
            
            exit_p = None
            exit_reason = None
            for fwd_idx in range(i + 1, min(i + 35, len(df))):
                fwd_row = df.iloc[fwd_idx]
                fh, fl, fc = fwd_row['high'], fwd_row['low'], fwd_row['close']
                if fl <= stop:
                    exit_p = stop
                    exit_reason = 'STOP'
                    break
                if fh >= target:
                    exit_p = target
                    exit_reason = 'TARGET'
                    break
                if (fc - entry) >= 1.5 * risk and fc < fwd_row['ema20']:
                    exit_p = fc
                    exit_reason = 'TRAIL_EMA20'
                    break
            if exit_p is None:
                last_row = df.iloc[min(i + 35, len(df) - 1)]
                exit_p = last_row['close']
                exit_reason = 'TIME_STOP'
                
            net_ret = ((exit_p - entry) / entry) - FRICTION
            pnl = entry * net_ret
            r_mult = pnl / risk
            trades.append({
                'win': r_mult > 0,
                'r': r_mult,
                'reason': exit_reason,
                'is_oos': s['date'] >= split_date
            })
            
        df_tr = pd.DataFrame(trades)
        for split in ['ALL', 'IS', 'OOS']:
            sub = df_tr if split == 'ALL' else df_tr[df_tr['is_oos'] == (split == 'OOS')]
            n = len(sub)
            wins = sub['win'].sum()
            wr, wr_l, wr_h = calculate_wilson_ci(wins, n)
            r_list = sub['r'].tolist()
            exp_r = np.mean(r_list)
            net_r = sum(r_list)
            win_r = [x for x in r_list if x > 0]
            loss_r = [abs(x) for x in r_list if x <= 0]
            pf = (sum(win_r) / sum(loss_r)) if sum(loss_r) > 0 else 99.0
            payoff = (np.mean(win_r) / np.mean(loss_r)) if len(win_r) > 0 and len(loss_r) > 0 else 0.0
            target_hits = (sub['reason'] == 'TARGET').sum() / n * 100
            stop_hits = (sub['reason'] == 'STOP').sum() / n * 100
            results.append({
                'config': cfg['name'],
                'split': split,
                'trades': n,
                'win_rate': wr * 100,
                'wr_ci': [wr_l * 100, wr_h * 100],
                'exp_r': exp_r,
                'pf': pf,
                'payoff': payoff,
                'net_r': net_r,
                'target_pct': target_hits,
                'stop_pct': stop_hits
            })

    print(json.dumps(results, indent=2))
    with open('data/stop_ablation_3y.json', 'w') as f:
        json.dump(results, f, indent=2)

if __name__ == '__main__':
    run_stop_ablation()
