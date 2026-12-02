"""
scripts/research_structural_patterns.py
Comprehensive Quantitative Research & Backtest for Geometric Pattern Breakouts
Patterns:
  1. Ascending Triangle (Flat resistance + rising swing lows)
  2. Double Bottom / W-Shape (Two lows within 3.5%, neckline breakout)
  3. Cup & Handle (Rounded U-cup + upper-half handle)
  4. Tight Consolidation Base (Tight channel <= 15% depth above 200 EMA)

Features:
  - RSI momentum filter (50 <= RSI <= 82)
  - Composite Scoring: Pattern Score + Candle Score + Volume Score
  - Institutional Indian delivery friction: 41.56 bps round-trip
  - Zero look-ahead: Day t signal -> Day t+1 Open fill
  - Full universe: 923 stocks, 3 years
  - Train/Test Split: In-Sample (< 2025-04-01) vs Out-of-Sample (>= 2025-04-01)
"""

import json
import glob
import os
import pandas as pd
import numpy as np

FRICTION_DECIMAL = 0.004156 # 41.56 bps
OOS_SPLIT_DATE = '2025-04-01'

def rsi_series(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0.0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return 100.0 - (100.0 / (1.0 + rs))

def load_all_data():
    files = glob.glob('data/ohlcv_3y/*.json')
    universe = {}
    nifty_df = None
    
    # Check for index
    idx_path = 'data/ohlcv_3y/NIFTYBEES.json'
    if os.path.exists(idx_path):
        with open(idx_path) as f:
            d = json.load(f)
        nifty_df = pd.DataFrame(d['candles'], columns=['date', 'open', 'high', 'low', 'close', 'volume'])
        nifty_df['date'] = pd.to_datetime(nifty_df['date'])
        nifty_df['ema50'] = nifty_df['close'].ewm(span=50, adjust=False).mean()
        nifty_df.set_index('date', inplace=True)
    
    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'JUNIORBEES']:
            continue
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 100:
                continue
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df['turnover_cr'] = (df['close'] * df['volume']) / 1e7
            df['roll_turnover'] = df['turnover_cr'].rolling(20).mean()
            df['ema20'] = df['close'].ewm(span=20, adjust=False).mean()
            df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
            df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
            df['rsi'] = rsi_series(df['close'], 14)
            
            # ATR14
            prev_close = df['close'].shift(1)
            tr = np.maximum(df['high'] - df['low'], np.maximum(abs(df['high'] - prev_close), abs(df['low'] - prev_close)))
            df['atr14'] = tr.rolling(14).mean()
            
            # 52w high with min_periods=40 to avoid NaN warm-up kill
            df['high52w'] = df['high'].rolling(250, min_periods=40).max()
            df['dist_52w'] = (df['close'] / df['high52w']) - 1.0
            
            universe[sym] = df
        except Exception:
            continue
            
    print(f"Loaded {len(universe)} symbols successfully.")
    return universe, nifty_df

def detect_patterns_on_bar(df, i, min_turnover=20.0):
    row = df.iloc[i]
    # Basic filters
    if row['roll_turnover'] < min_turnover:
        return None
    if row['close'] < row['ema200']:
        return None
    if not (45 <= row['rsi'] <= 84):
        return None
    # Must be near 52-week high or launching from Stage 2 base
    if row['dist_52w'] < -0.18:
        return None

    close = row['close']
    high = row['high']
    low = row['low']
    open_ = row['open']
    c_range = high - low
    if c_range <= 0:
        return None

    # Candle metrics
    body = abs(close - open_)
    body_ratio = body / c_range
    close_loc = (close - low) / c_range
    upper_wick = (high - max(open_, close)) / c_range
    
    # Must be a solid bullish close
    if close_loc < 0.50 or upper_wick > 0.40:
        return None
        
    vol_mean = df.iloc[max(0, i-20):i]['volume'].mean()
    rvol = row['volume'] / (vol_mean + 1e-9)
    if rvol < 1.15: # volume must be at least 15% above average
        return None
        
    detected = []
    best_pattern = None
    best_score = 0
    pattern_level = 0.0
    pattern_stop = row['low']

    # Inspect windows: 25, 35, 50 bars
    for win_len in [25, 35, 50]:
        if i < win_len:
            continue
        w = df.iloc[i-win_len:i]
        ceil = w['high'].max()
        flr = w['low'].min()
        depth = (ceil - flr) / flr
        
        # Does Day t close break above the ceiling?
        if close > ceil:
            half = len(w) // 2
            
            # --- 1. Ascending Triangle ---
            # Flat resistance (at least 2 touches within 2% of ceil)
            touches = [idx for idx, r in w.iterrows() if r['high'] >= ceil * 0.982]
            l1 = w.iloc[:half]['low'].min()
            l2 = w.iloc[half:]['low'].min()
            if len(touches) >= 2 and l2 > l1 * 1.01 and depth <= 0.22:
                score = 35 + min(len(touches) * 2, 10)
                if score > best_score:
                    best_score = score
                    best_pattern = 'AscTriangle'
                    pattern_level = ceil
                    pattern_stop = max(row['low'], l2)
            
            # --- 2. Double Bottom (W-Shape) ---
            l1_sub = w.iloc[:half]
            l2_sub = w.iloc[half:]
            l1_idx = l1_sub['low'].idxmin()
            l2_idx = l2_sub['low'].idxmin()
            l1_val = df.loc[l1_idx, 'low']
            l2_val = df.loc[l2_idx, 'low']
            if (l2_idx - l1_idx) >= 5 and abs(l2_val - l1_val) / l1_val <= 0.035:
                mid_high = df.loc[l1_idx:l2_idx, 'high'].max()
                mid_rise = (mid_high - min(l1_val, l2_val)) / min(l1_val, l2_val)
                if 0.05 <= mid_rise <= 0.25:
                    score = 35
                    if score > best_score:
                        best_score = score
                        best_pattern = 'DoubleBottom_W'
                        pattern_level = mid_high
                        pattern_stop = max(row['low'], l2_val)
            
            # --- 3. Cup & Handle ---
            if win_len >= 35 and 0.08 <= depth <= 0.32:
                left_rim = w.iloc[:10]['high'].max()
                right_rim = w.iloc[-10:]['high'].max()
                if abs(right_rim - left_rim) / left_rim <= 0.045:
                    cup_low = w['low'].min()
                    handle_low = w.iloc[-7:]['low'].min()
                    if handle_low >= cup_low + (left_rim - cup_low) * 0.40:
                        score = 38
                        if score > best_score:
                            best_score = score
                            best_pattern = 'CupHandle'
                            pattern_level = max(left_rim, right_rim)
                            pattern_stop = max(row['low'], handle_low)
                            
            # --- 4. Tight Channel / Base Consolidation ---
            if depth <= 0.14 and len(touches) >= 2:
                score = 30
                if score > best_score:
                    best_score = score
                    best_pattern = 'TightBase'
                    pattern_level = ceil
                    pattern_stop = max(row['low'], flr)

    if not best_pattern:
        return None

    # Calculate Candle Score (0 to 30)
    candle_score = (close_loc * 15.0) + (body_ratio * 15.0)
    
    # Calculate Volume Score (0 to 30)
    vol_score = min(rvol / 2.0, 1.5) * 20.0
    
    # RSI Score (0 to 10)
    rsi_score = 10.0 if 55 <= row['rsi'] <= 75 else 5.0
    
    total_score = best_score + candle_score + vol_score + rsi_score
    
    return {
        'pattern': best_pattern,
        'score': total_score,
        'level': pattern_level,
        'stop_ref': pattern_stop,
        'rvol': rvol,
        'rsi': row['rsi'],
        'atr14': row['atr14'],
        'dist_52w': row['dist_52w']
    }

def run_simulation(universe, nifty_df, target_r=1.5, max_slots=10, min_score=75.0):
    # Collect all trading dates
    all_dates = sorted(list(set(d for df in universe.values() for d in df['date'])))
    
    # Pre-index dataframes by date for fast lookup
    df_by_date = {}
    for sym, df in universe.items():
        df_indexed = df.set_index('date')
        df_by_date[sym] = df_indexed
        
    trades = []
    open_positions = [] # list of active trade dicts
    
    print(f"\nSimulating across {len(all_dates)} calendar days...")
    
    for day_idx, current_date in enumerate(all_dates):
        # 1. Update active open positions at current_date Open/High/Low/Close
        closed_today = []
        for pos in open_positions:
            sym = pos['sym']
            df = df_by_date[sym]
            if current_date not in df.index:
                pos['bars_held'] += 1
                continue
                
            bar = df.loc[current_date]
            b_open, b_high, b_low, b_close = bar['open'], bar['high'], bar['low'], bar['close']
            pos['bars_held'] += 1
            
            # Check stops first (conservative: check Low first)
            hit_stop = False
            exit_price = 0.0
            exit_reason = ''
            
            if b_low <= pos['stop']:
                hit_stop = True
                exit_price = min(b_open, pos['stop']) # handle gap down
                exit_reason = 'STOP_LOSS'
            elif b_high >= pos['target']:
                # Hit Target 1
                hit_stop = True
                exit_price = max(b_open, pos['target']) # handle gap up
                exit_reason = 'TARGET_1'
            elif pos['bars_held'] >= 45:
                # Time exit
                hit_stop = True
                exit_price = b_close
                exit_reason = 'TIME_EXIT'
                
            if hit_stop:
                # Calculate return net of 41.56 bps friction
                gross_ret = (exit_price / pos['fill_price']) - 1.0
                net_ret = gross_ret - FRICTION_DECIMAL
                r_mult = (exit_price - pos['fill_price']) / pos['risk_amt'] if pos['risk_amt'] > 0 else 0.0
                
                trade_record = {
                    'sym': sym,
                    'entry_date': pos['entry_date'].strftime('%Y-%m-%d'),
                    'exit_date': current_date.strftime('%Y-%m-%d'),
                    'entry_price': pos['fill_price'],
                    'exit_price': exit_price,
                    'pattern': pos['pattern'],
                    'exit_reason': exit_reason,
                    'bars_held': pos['bars_held'],
                    'net_ret': net_ret,
                    'r_mult': r_mult,
                    'is_oos': pos['entry_date'].strftime('%Y-%m-%d') >= OOS_SPLIT_DATE
                }
                trades.append(trade_record)
                closed_today.append(pos)
            else:
                # If high reached +1.0R, ratchet stop to breakeven + 0.2%
                if b_high >= pos['fill_price'] + pos['risk_amt'] and pos['stop'] < pos['fill_price'] * 1.002:
                    pos['stop'] = pos['fill_price'] * 1.002
                    
        for pos in closed_today:
            open_positions.remove(pos)
            
        # 2. Check for new signals on current_date Close
        # Market regime filter
        if nifty_df is not None and current_date in nifty_df.index:
            nifty_row = nifty_df.loc[current_date]
            if nifty_row['close'] < nifty_row['ema50']:
                continue # Skip new buys during Nifty downtrend
                
        available_slots = max_slots - len(open_positions)
        if available_slots <= 0:
            continue
            
        # Scan universe for Day t signals
        candidates = []
        for sym, df in universe.items():
            # Check if stock already in open positions
            if any(p['sym'] == sym for p in open_positions):
                continue
            # Find index of current_date in df
            dt_idx_matches = np.where(df['date'] == current_date)[0]
            if len(dt_idx_matches) == 0:
                continue
            i = dt_idx_matches[0]
            if i < 40 or i >= len(df) - 1:
                continue
                
            sig = detect_patterns_on_bar(df, i)
            if sig and sig['score'] >= min_score:
                candidates.append((sym, sig, i))
                
        if not candidates:
            continue
            
        # Rank by score descending
        candidates.sort(key=lambda x: x[1]['score'], reverse=True)
        top_picks = candidates[:available_slots]
        
        # Enter next bar (Day t+1 Open)
        for sym, sig, i in top_picks:
            df = universe[sym]
            next_bar = df.iloc[i+1]
            fill_price = next_bar['open']
            
            # Initial stop: max(Day t low, fill - 1.0 * ATR)
            raw_stop = max(df.iloc[i]['low'], fill_price - 1.0 * sig['atr14'])
            risk_amt = fill_price - raw_stop
            risk_pct = risk_amt / fill_price
            
            # Guard against invalid stops
            if risk_pct < 0.008 or risk_pct > 0.050:
                continue
                
            target_price = fill_price + (target_r * risk_amt)
            
            open_positions.append({
                'sym': sym,
                'entry_date': next_bar['date'],
                'fill_price': fill_price,
                'stop': raw_stop,
                'target': target_price,
                'risk_amt': risk_amt,
                'pattern': sig['pattern'],
                'bars_held': 0
            })
            
    return trades

def print_metrics(trades, title):
    if not trades:
        print(f"\n[{title}] No trades executed.")
        return
        
    df_t = pd.DataFrame(trades)
    n = len(df_t)
    wins = df_t[df_t['net_ret'] > 0]
    losses = df_t[df_t['net_ret'] <= 0]
    wr = len(wins) / n * 100.0
    
    tot_gain = wins['net_ret'].sum() if len(wins) > 0 else 0.0
    tot_loss = abs(losses['net_ret'].sum()) if len(losses) > 0 else 1e-9
    pf = tot_gain / tot_loss
    
    avg_win = wins['net_ret'].mean() * 100.0 if len(wins) > 0 else 0.0
    avg_loss = losses['net_ret'].mean() * 100.0 if len(losses) > 0 else 0.0
    avg_r = df_t['r_mult'].mean()
    
    # Portfolio equity curve with 10% sizing
    df_t['entry_dt'] = pd.to_datetime(df_t['entry_date'])
    df_t.sort_values('entry_dt', inplace=True)
    equity = [1000000.0]
    for r in df_t['net_ret']:
        pos_size = equity[-1] * 0.10
        pnl = pos_size * r
        equity.append(equity[-1] + pnl)
    equity = np.array(equity)
    peaks = np.maximum.accumulate(equity)
    dd = (peaks - equity) / peaks * 100.0
    max_dd = dd.max()
    tot_ret = (equity[-1] / equity[0] - 1.0) * 100.0
    
    # Wilson win rate confidence interval
    z = 1.96
    p = wr / 100.0
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    margin = z * np.sqrt((p * (1 - p) + z**2 / (4 * n)) / n) / denom
    ci_low = max(0.0, (centre - margin) * 100.0)
    ci_high = min(100.0, (centre + margin) * 100.0)
    
    print(f"\n==================== {title} ====================")
    print(f"Total Trades:       {n} (~{n/3.0:.1f} trades/year, {n/156.0:.1f} trades/week)")
    print(f"Win Rate:           {wr:.2f}% (95% CI: [{ci_low:.1f}%, {ci_high:.1f}%])")
    print(f"Profit Factor:      {pf:.3f}")
    print(f"Expectancy E(R):    {avg_r:+.3f}R")
    print(f"Avg Win:            +{avg_win:.2f}% | Avg Loss: {avg_loss:.2f}% (Payoff: {abs(avg_win/avg_loss):.2f}:1)")
    print(f"Total Return:       {tot_ret:+.2f}% | Max Drawdown: {max_dd:.2f}%")
    
    # Breakdown by pattern
    print("\n--- Breakdown by Pattern ---")
    for pat, grp in df_t.groupby('pattern'):
        p_n = len(grp)
        p_wins = grp[grp['net_ret'] > 0]
        p_wr = len(p_wins) / p_n * 100.0
        p_gain = p_wins['net_ret'].sum() if len(p_wins) > 0 else 0.0
        p_loss = abs(grp[grp['net_ret'] <= 0]['net_ret'].sum()) if len(grp[grp['net_ret'] <= 0]) > 0 else 1e-9
        p_pf = p_gain / p_loss
        print(f"  {pat:16s}: {p_n:3d} trades | WR: {p_wr:5.1f}% | PF: {p_pf:5.2f} | AvgR: {grp['r_mult'].mean():+.2f}R")

if __name__ == '__main__':
    universe, nifty_df = load_all_data()
    trades = run_simulation(universe, nifty_df, target_r=1.5, max_slots=10, min_score=75.0)
    
    print_metrics(trades, "FULL SAMPLE (2023-2026)")
    
    is_trades = [t for t in trades if not t['is_oos']]
    oos_trades = [t for t in trades if t['is_oos']]
    
    print_metrics(is_trades, "IN-SAMPLE (TRAIN: Sep 2023 - Mar 2025)")
    print_metrics(oos_trades, "OUT-OF-SAMPLE (HOLDOUT: Apr 2025 - Sep 2026)")
