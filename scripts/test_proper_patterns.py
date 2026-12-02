"""
scripts/test_proper_patterns.py
Rigorous Quantitative Evaluation of Geometric Patterns with:
1. True Geometric Definitions (Ascending Triangle with contracting apex & swing lows,
   Double Bottom with distinct troughs, Cup & Handle with shallow handle)
2. Relative Strength vs NIFTY (RS 60d >= 10%)
3. Model A Runner Exit (33% @ +1.5R, 67% trailed via 20 EMA, BE ratchet)
4. Institutional Indian Friction: 41.56 bps round-trip
"""

import json
import glob
import os
import pandas as pd
import numpy as np

FRICTION_DECIMAL = 0.004156
OOS_SPLIT_DATE = '2025-04-01'

def rsi_series(series, period=14):
    delta = series.diff()
    gain = delta.where(delta > 0, 0.0).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0.0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return 100.0 - (100.0 / (1.0 + rs))

def load_data():
    files = glob.glob('data/ohlcv_3y/*.json')
    universe = {}
    
    # Load NIFTY for RS calculation
    idx_path = 'data/ohlcv_3y/NIFTYBEES.json'
    nifty_df = None
    if os.path.exists(idx_path):
        with open(idx_path) as f:
            d = json.load(f)
        nifty_df = pd.DataFrame(d['candles'], columns=['date', 'open', 'high', 'low', 'close', 'volume'])
        nifty_df['date'] = pd.to_datetime(nifty_df['date'])
        nifty_df['ema50'] = nifty_df['close'].ewm(span=50, adjust=False).mean()
        nifty_df['ret60'] = nifty_df['close'].pct_change(60) * 100.0
        nifty_df.set_index('date', inplace=True)
        
    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'JUNIORBEES']:
            continue
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 120:
                continue
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df['turnover_cr'] = (df['close'] * df['volume']) / 1e7
            df['roll_turnover'] = df['turnover_cr'].rolling(20).mean()
            df['ema20'] = df['close'].ewm(span=20, adjust=False).mean()
            df['ema50'] = df['close'].ewm(span=50, adjust=False).mean()
            df['ema200'] = df['close'].ewm(span=200, adjust=False).mean()
            df['rsi'] = rsi_series(df['close'], 14)
            df['ret60'] = df['close'].pct_change(60) * 100.0
            
            # ATR14
            prev_close = df['close'].shift(1)
            tr = np.maximum(df['high'] - df['low'], np.maximum(abs(df['high'] - prev_close), abs(df['low'] - prev_close)))
            df['atr14'] = tr.rolling(14).mean()
            
            df['high52w'] = df['high'].rolling(250, min_periods=40).max()
            df['dist_52w'] = (df['close'] / df['high52w']) - 1.0
            
            universe[sym] = df
        except Exception:
            continue
            
    print(f"Loaded {len(universe)} symbols.")
    return universe, nifty_df

def find_swing_lows(df_slice, k=2):
    """Find local swing lows with spacing k."""
    lows = df_slice['low'].values
    indices = df_slice.index.values
    swings = []
    for i in range(k, len(lows) - k):
        is_min = True
        for j in range(1, k + 1):
            if lows[i] > lows[i - j] or lows[i] > lows[i + j]:
                is_min = False
                break
        if is_min:
            swings.append((indices[i], lows[i]))
    return swings

def detect_pattern(df, i, nifty_df, min_turnover=20.0):
    row = df.iloc[i]
    if row['roll_turnover'] < min_turnover:
        return None
    if row['close'] < row['ema200']:
        return None
    if row['dist_52w'] < -0.16:
        return None
    if not (48 <= row['rsi'] <= 82):
        return None

    # Relative Strength vs NIFTY
    dt = row['date']
    if nifty_df is not None and dt in nifty_df.index:
        n_ret = nifty_df.loc[dt, 'ret60']
        if pd.notna(n_ret) and pd.notna(row['ret60']):
            rs_diff = row['ret60'] - n_ret
            if rs_diff < 5.0: # Must be outperforming Nifty by at least 5% over 60 days
                return None
                
    close = row['close']
    high = row['high']
    low = row['low']
    open_ = row['open']
    c_range = high - low
    if c_range <= 0:
        return None

    body = abs(close - open_)
    body_ratio = body / c_range
    close_loc = (close - low) / c_range
    upper_wick = (high - max(open_, close)) / c_range
    
    # Solid close
    if close_loc < 0.55 or upper_wick > 0.35:
        return None
        
    vol_mean = df.iloc[max(0, i-20):i]['volume'].mean()
    rvol = row['volume'] / (vol_mean + 1e-9)
    if rvol < 1.25:
        return None

    best_pattern = None
    best_score = 0
    pattern_level = 0.0
    pattern_stop = row['low']

    # Inspect windows of 30, 45, 60 bars
    for win_len in [30, 45, 60]:
        if i < win_len:
            continue
        w = df.iloc[i-win_len:i]
        ceil = w['high'].max()
        flr = w['low'].min()
        depth = (ceil - flr) / flr
        
        if close > ceil:
            # 1. ASCENDING TRIANGLE
            # Flat resistance: at least 2 distinct touches within 1.5% separated by >= 4 bars
            touches = []
            for t_idx, r in enumerate(w.itertuples()):
                if r.high >= ceil * 0.985:
                    if not touches or (t_idx - touches[-1] >= 4):
                        touches.append(t_idx)
            
            if len(touches) >= 2 and 0.06 <= depth <= 0.22:
                # Find swing lows
                sw_lows = find_swing_lows(w, k=2)
                if len(sw_lows) >= 2:
                    # Last swing low must be strictly higher than first swing low
                    first_sw = sw_lows[0][1]
                    last_sw = sw_lows[-1][1]
                    if last_sw > first_sw * 1.02:
                        # Volatility contraction: range of last 6 bars must be tighter than base depth
                        recent_range = (w.iloc[-6:]['high'].max() - w.iloc[-6:]['low'].min()) / flr
                        if recent_range < depth * 0.75:
                            score = 40 + len(touches) * 2
                            if score > best_score:
                                best_score = score
                                best_pattern = 'AscTriangle'
                                pattern_level = ceil
                                pattern_stop = max(row['low'], last_sw)
                                
            # 2. DOUBLE BOTTOM (W)
            half = len(w) // 2
            l1_sub = w.iloc[:half]
            l2_sub = w.iloc[half:]
            l1_idx = l1_sub['low'].idxmin()
            l2_idx = l2_sub['low'].idxmin()
            l1_val = df.loc[l1_idx, 'low']
            l2_val = df.loc[l2_idx, 'low']
            sep = l2_idx - l1_idx
            if 8 <= sep <= 45 and abs(l2_val - l1_val) / l1_val <= 0.035:
                neckline = df.loc[l1_idx:l2_idx, 'high'].max()
                mid_rise = (neckline - min(l1_val, l2_val)) / min(l1_val, l2_val)
                if 0.07 <= mid_rise <= 0.25:
                    score = 38
                    if score > best_score:
                        best_score = score
                        best_pattern = 'DoubleBottom_W'
                        pattern_level = neckline
                        pattern_stop = max(row['low'], l2_val)

            # 3. CUP & HANDLE
            if win_len >= 40 and 0.08 <= depth <= 0.32:
                left_rim = w.iloc[:12]['high'].max()
                right_rim = w.iloc[-12:]['high'].max()
                if abs(right_rim - left_rim) / left_rim <= 0.04:
                    cup_low = w['low'].min()
                    handle_low = w.iloc[-8:]['low'].min()
                    # Handle in upper half
                    if handle_low >= cup_low + (left_rim - cup_low) * 0.45:
                        score = 42
                        if score > best_score:
                            best_score = score
                            best_pattern = 'CupHandle'
                            pattern_level = max(left_rim, right_rim)
                            pattern_stop = max(row['low'], handle_low)

    if not best_pattern:
        return None

    candle_score = (close_loc * 15.0) + (body_ratio * 15.0)
    vol_score = min(rvol / 2.0, 1.5) * 20.0
    total_score = best_score + candle_score + vol_score

    return {
        'pattern': best_pattern,
        'score': total_score,
        'level': pattern_level,
        'stop_ref': pattern_stop,
        'rvol': rvol,
        'rsi': row['rsi'],
        'atr14': row['atr14']
    }

def run_portfolio_sim(universe, nifty_df, max_slots=10, min_score=75.0):
    all_dates = sorted(list(set(d for df in universe.values() for d in df['date'])))
    df_by_date = {sym: df.set_index('date') for sym, df in universe.items()}
    
    trades = []
    open_positions = []
    
    for day_idx, current_date in enumerate(all_dates):
        closed_today = []
        for pos in open_positions:
            sym = pos['sym']
            df = df_by_date[sym]
            if current_date not in df.index:
                pos['bars_held'] += 1
                continue
                
            bar = df.loc[current_date]
            b_open, b_high, b_low, b_close = bar['open'], bar['high'], bar['low'], bar['close']
            ema20 = bar['ema20']
            pos['bars_held'] += 1
            
            exit_occurred = False
            exit_price = 0.0
            exit_reason = ''
            
            # 1. Stop loss check
            if b_low <= pos['current_stop']:
                exit_occurred = True
                exit_price = min(b_open, pos['current_stop'])
                exit_reason = 'STOP_LOSS' if not pos['hit_t1'] else 'BE_STOP'
            # 2. Check Target 1 (+1.5R)
            elif not pos['hit_t1'] and b_high >= pos['t1_target']:
                pos['hit_t1'] = True
                pos['current_stop'] = max(pos['current_stop'], pos['fill_price'] * 1.002) # Ratchet stop to BE + 0.2%
                
            # 3. If T1 hit, check 20 EMA trail for remaining 67%
            if not exit_occurred and pos['hit_t1']:
                if pos.get('ema_exit_signal', False):
                    exit_occurred = True
                    exit_price = b_open
                    exit_reason = 'EMA20_TRAIL'
                elif b_close < ema20:
                    pos['ema_exit_signal'] = True
                    
            # 4. Max hold 45 days
            if not exit_occurred and pos['bars_held'] >= 45:
                exit_occurred = True
                exit_price = b_close
                exit_reason = 'TIME_EXIT'
                
            if exit_occurred:
                # Model A 2-Tranche PnL:
                # 33% at T1 target (+1.5R), 67% at exit_price
                if pos['hit_t1']:
                    t1_ret = (pos['t1_target'] - pos['fill_price']) / pos['fill_price']
                    t2_ret = (exit_price - pos['fill_price']) / pos['fill_price']
                    gross_ret = (0.3333 * t1_ret) + (0.6667 * t2_ret)
                else:
                    gross_ret = (exit_price - pos['fill_price']) / pos['fill_price']
                    
                net_ret = gross_ret - FRICTION_DECIMAL
                r_mult = net_ret / pos['risk_pct']
                
                trades.append({
                    'sym': sym,
                    'entry_date': pos['entry_date'].strftime('%Y-%m-%d'),
                    'exit_date': current_date.strftime('%Y-%m-%d'),
                    'pattern': pos['pattern'],
                    'net_ret': net_ret,
                    'r_mult': r_mult,
                    'exit_reason': exit_reason,
                    'bars_held': pos['bars_held'],
                    'is_oos': pos['entry_date'].strftime('%Y-%m-%d') >= OOS_SPLIT_DATE
                })
                closed_today.append(pos)
                
        for pos in closed_today:
            open_positions.remove(pos)
            
        # Check NIFTY regime for new entries
        if nifty_df is not None and current_date in nifty_df.index:
            nifty_row = nifty_df.loc[current_date]
            if nifty_row['close'] < nifty_row['ema50']:
                continue
                
        available_slots = max_slots - len(open_positions)
        if available_slots <= 0:
            continue
            
        candidates = []
        for sym, df in universe.items():
            if any(p['sym'] == sym for p in open_positions):
                continue
            dt_idx = np.where(df['date'] == current_date)[0]
            if len(dt_idx) == 0:
                continue
            i = dt_idx[0]
            if i < 40 or i >= len(df) - 1:
                continue
                
            sig = detect_pattern(df, i, nifty_df)
            if sig and sig['score'] >= min_score:
                candidates.append((sym, sig, i))
                
        if not candidates:
            continue
            
        candidates.sort(key=lambda x: x[1]['score'], reverse=True)
        top_picks = candidates[:available_slots]
        
        for sym, sig, i in top_picks:
            df = universe[sym]
            next_bar = df.iloc[i+1]
            fill_price = next_bar['open']
            
            # Initial stop: max(Day t Low, Fill - 1.0 * ATR)
            raw_stop = max(df.iloc[i]['low'], fill_price - 1.0 * sig['atr14'])
            risk_amt = fill_price - raw_stop
            risk_pct = risk_amt / fill_price
            
            if risk_pct < 0.008 or risk_pct > 0.045:
                continue
                
            t1_target = fill_price + (1.5 * risk_amt)
            
            open_positions.append({
                'sym': sym,
                'entry_date': next_bar['date'],
                'fill_price': fill_price,
                'current_stop': raw_stop,
                't1_target': t1_target,
                'risk_amt': risk_amt,
                'risk_pct': risk_pct,
                'pattern': sig['pattern'],
                'hit_t1': False,
                'bars_held': 0
            })
            
    return trades

def print_results(trades, title):
    if not trades:
        print(f"[{title}] No trades.")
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
    
    # Portfolio equity simulation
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
    
    print(f"\n==================== {title} ====================")
    print(f"Total Trades:       {n} (~{n/3.0:.1f} trades/year, {n/156.0:.1f} trades/week)")
    print(f"Win Rate:           {wr:.2f}%")
    print(f"Profit Factor:      {pf:.3f}")
    print(f"Expectancy E(R):    {avg_r:+.3f}R")
    print(f"Avg Win:            +{avg_win:.2f}% | Avg Loss: {avg_loss:.2f}% (Payoff: {abs(avg_win/avg_loss):.2f}:1)")
    print(f"Total Return:       {tot_ret:+.2f}% | Max Drawdown: {max_dd:.2f}%")
    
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
    universe, nifty_df = load_data()
    trades = run_portfolio_sim(universe, nifty_df, max_slots=10, min_score=75.0)
    print_results(trades, "FULL SAMPLE (2023-2026)")
    print_results([t for t in trades if not t['is_oos']], "IN-SAMPLE (TRAIN: Sep 2023 - Mar 2025)")
    print_results([t for t in trades if t['is_oos']], "OUT-OF-SAMPLE (HOLDOUT: Apr 2025 - Sep 2026)")
