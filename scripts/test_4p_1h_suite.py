import json, glob, os
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor, as_completed

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def process_file_4p(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    trades = []
    try:
        with open(f_path, 'r') as fp:
            d = json.load(fp)
        candles = d.get('candles', [])
        if len(candles) < 5000:
            return trades
        
        df = pd.DataFrame(candles, columns=['dt', 'o', 'h', 'l', 'c', 'v'])
        df['dt'] = pd.to_datetime(df['dt'])
        df = df.set_index('dt')
        
        # 1-Hour OHLCV
        df_1h = df.resample('1h').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()
        if len(df_1h) < 200:
            return trades
            
        # 15-Minute OHLCV
        df_15m = df.resample('15min').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()
        df_15m['vol_sma20'] = df_15m['v'].rolling(20).mean()
        
        # Daily HTF
        df_daily = df.resample('1D').agg({'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'}).dropna()
        df_daily['ema50'] = df_daily['c'].ewm(span=50).mean()
        df_daily['ema20'] = df_daily['c'].ewm(span=20).mean()
        
        h1_dates = df_1h.index
        h1_highs = df_1h['h'].values
        h1_lows = df_1h['l'].values
        h1_closes = df_1h['c'].values
        h1_vols = df_1h['v'].values
        n = len(df_1h)
        
        rsi14 = calculate_rsi(h1_closes, 14)
        vol_sma20 = pd.Series(h1_vols).rolling(20).mean().values
        
        last_signal_idx = -999
        
        for i in range(70, n - 20):
            if i - last_signal_idx < 25: # ~4 days cooldown
                continue
                
            cur_c = h1_closes[i]
            if cur_c < np.max(h1_highs[i-12:i]):
                continue
                
            cur_dt = h1_dates[i]
            if cur_dt.hour == 9: # Skip opening gap bar trap
                continue
                
            # Daily HTF check
            day_str = cur_dt.strftime('%Y-%m-%d')
            if day_str in df_daily.index:
                d_row = df_daily.loc[day_str]
                if isinstance(d_row, pd.DataFrame): d_row = d_row.iloc[-1]
                if d_row['c'] < d_row['ema50'] or d_row['ema20'] < d_row['ema50']:
                    continue
            
            cur_rsi = rsi14[i]
            cur_vol = h1_vols[i]
            avg_v = vol_sma20[i - 1]
            
            if np.isnan(cur_rsi) or cur_rsi < 50 or cur_rsi > 75: continue
            if np.isnan(avg_v) or avg_v <= 0 or cur_vol < avg_v * 1.30: continue
            
            detected = None
            
            # --- Pattern 1: Classic Cup & Handle ---
            for handle_len in [5, 8, 12]:
                for cup_len in [30, 45, 60]:
                    total_len = cup_len + handle_len
                    if i < total_len + 30: continue
                    start_cup = i - total_len
                    mid_cup = i - handle_len
                    
                    left_rim = np.max(h1_highs[start_cup : start_cup + 10])
                    left_rim_idx = start_cup + np.argmax(h1_highs[start_cup : start_cup + 10])
                    right_rim = np.max(h1_highs[mid_cup - 6 : mid_cup + 2])
                    
                    if abs(right_rim - left_rim) / max(left_rim, right_rim) > 0.030: continue
                    rim = max(left_rim, right_rim)
                    if np.max(h1_highs[start_cup : i]) > rim * 1.015: continue
                    
                    cup_bottom = np.min(h1_lows[left_rim_idx : mid_cup])
                    bottom_idx = left_rim_idx + np.argmin(h1_lows[left_rim_idx : mid_cup])
                    depth = (rim - cup_bottom) / rim
                    if depth < 0.10 or depth > 0.28: continue
                    
                    cup_span = mid_cup - left_rim_idx
                    if cup_span < 12: continue
                    bottom_pos = (bottom_idx - left_rim_idx) / cup_span
                    if bottom_pos < 0.28 or bottom_pos > 0.72: continue
                    
                    bottom_q = cup_bottom + 0.25 * (rim - cup_bottom)
                    if np.sum(h1_lows[left_rim_idx : mid_cup] <= bottom_q) < 3: continue
                    
                    handle_low = np.min(h1_lows[mid_cup : i])
                    handle_depth = (rim - handle_low) / rim
                    handle_ratio = handle_depth / depth
                    if handle_depth < 0.015 or handle_ratio < 0.15 or handle_ratio > 0.45: continue
                    
                    prev_c = h1_closes[i - 1]
                    if cur_c > rim * 0.998 and prev_c <= rim * 1.010 and cur_c <= rim * 1.030:
                        detected = {'pattern': 'CUP_AND_HANDLE', 'rim': rim, 'sl': handle_low}
                        break
                if detected: break
                
            # --- Pattern 2: Rectangle Base (30 bars, width <= 12%, drift <= 5%) ---
            if not detected and i >= 32:
                box_highs = h1_highs[i-30 : i]
                box_lows = h1_lows[i-30 : i]
                box_h = np.max(box_highs)
                box_l = np.min(box_lows)
                range_pct = (box_h - box_l) / box_l * 100
                drift_pct = abs(h1_closes[i-1] - h1_closes[i-30]) / h1_closes[i-30]
                if range_pct <= 12.0 and drift_pct <= 0.05:
                    if cur_c > box_h and h1_closes[i-1] <= box_h * 1.005 and cur_c <= box_h * 1.030:
                        detected = {'pattern': 'RECTANGLE', 'rim': box_h, 'sl': box_l}
                        
            # --- Pattern 3: Ascending Triangle (Flat ceiling + rising lows) ---
            if not detected and i >= 40:
                tri_highs = h1_highs[i-35 : i]
                tri_lows = h1_lows[i-35 : i]
                tri_res = np.max(tri_highs)
                l1 = np.min(tri_lows[:18])
                l2 = np.min(tri_lows[18:])
                if l2 > l1 * 1.015 and cur_c > tri_res and h1_closes[i-1] <= tri_res * 1.005 and cur_c <= tri_res * 1.030:
                    detected = {'pattern': 'ASC_TRIANGLE', 'rim': tri_res, 'sl': l2}
                    
            if detected:
                # 15-Minute Confirmation
                rim = detected['rim']
                h1_start_time = cur_dt
                h1_end_time = cur_dt + pd.Timedelta(hours=1)
                m15_slice = df_15m.loc[h1_start_time:h1_end_time]
                m15_ok = True
                if len(m15_slice) > 0:
                    m15_breakout = m15_slice['c'] >= rim * 0.998
                    m15_vol = m15_slice['v'] >= m15_slice['vol_sma20'] * 1.20
                    m15_ok = (m15_breakout & m15_vol).any() or (m15_breakout).any()
                    
                if not m15_ok: continue
                
                last_signal_idx = i
                entry_p = cur_c
                sl_p = min(entry_p * 0.965, detected['sl'] * 0.992)
                risk_pct = (entry_p - sl_p) / entry_p
                if risk_pct > 0.070: sl_p = entry_p * 0.930
                
                t1_p = entry_p * 1.08 # +8% Target
                
                exit_p = entry_p
                exit_reason = 'TIME_EXIT'
                t1_hit = False
                bars_held = 0
                
                for bi in range(i + 1, min(n, i + 50)):
                    b_h = h1_highs[bi]
                    b_l = h1_lows[bi]
                    b_c = h1_closes[bi]
                    bars_held += 1
                    
                    if b_l <= sl_p:
                        exit_p = sl_p
                        exit_reason = 'STOP_LOSS'
                        break
                    if not t1_hit and b_h >= t1_p:
                        t1_hit = True
                        sl_p = entry_p * 1.002
                    if t1_hit and bars_held >= 15:
                        if b_c < np.mean(h1_closes[bi-20:bi]):
                            exit_p = b_c
                            exit_reason = 'TRAIL_EXIT'
                            break
                    if bi == min(n, i + 50) - 1:
                        exit_p = b_c
                        
                net_pct = ((exit_p - entry_p) / entry_p - 0.0028) * 100
                trades.append({
                    'symbol': sym, 'date': cur_dt.strftime('%Y-%m-%d %H:%M'),
                    'pattern': detected['pattern'],
                    'entry_p': entry_p, 'exit_p': exit_p,
                    'sl_p': sl_p, 'rim': detected['rim'],
                    'net_pct': net_pct, 'exit_reason': exit_reason,
                    'bars_held': bars_held
                })
    except Exception as e:
        pass
    return trades

if __name__ == '__main__':
    all_files = glob.glob('data/ohlcv_1m_full/*.json')
    files = all_files[:300]
    print(f"Launching 4-Pattern 1H+15M Backtest across {len(files)} stocks with 12 cores...", flush=True)
    
    all_trades = []
    with ProcessPoolExecutor(max_workers=os.cpu_count()) as executor:
        futures = {executor.submit(process_file_4p, f): f for f in files}
        done_count = 0
        for f in as_completed(futures):
            res = f.result()
            if res:
                all_trades.extend(res)
            done_count += 1
            if done_count % 50 == 0 or done_count == len(files):
                print(f"Progress: {done_count}/{len(files)} stocks ({len(all_trades)} trades found)...", flush=True)
                
    wins = [t for t in all_trades if t['net_pct'] > 0]
    losses = [t for t in all_trades if t['net_pct'] <= 0]
    wr = len(wins) / (len(all_trades) + 1e-9) * 100
    gross_win = sum(t['net_pct'] for t in wins)
    gross_loss = abs(sum(t['net_pct'] for t in losses))
    pf = gross_win / (gross_loss + 1e-9)
    total_net = sum(t['net_pct'] for t in all_trades)
    
    weeks = 73.6
    calls_per_wk_300 = len(all_trades) / weeks
    calls_per_wk_universe = calls_per_wk_300 * (1006.0 / len(files))
    
    print("\n" + "="*70, flush=True)
    print("4-PATTERN BREAKOUT ENGINE (1-HOUR BASE + 15-MIN CONFIRMATION)", flush=True)
    print("="*70, flush=True)
    print(f"Sampled Stocks: {len(files)} / 1,006")
    print(f"Total Completed Trades: {len(all_trades)}")
    print(f"Win Rate: {wr:.1f}% ({len(wins)} Wins / {len(losses)} Losses)")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Total Net Return: {total_net:+.1f}% (after 0.28% Zerodha friction)")
    print(f"Calls / Week (300 stocks): {calls_per_wk_300:.2f} calls/week")
    print(f"CALIBRATED UNIVERSE RUN-RATE (1,006 stocks): {calls_per_wk_universe:.2f} calls/week (TARGET: strictly 4 to 5 calls/week)")
    print("="*70, flush=True)
    
    # Breakdown by pattern
    for pat in ['CUP_AND_HANDLE', 'RECTANGLE', 'ASC_TRIANGLE']:
        pat_trades = [t for t in all_trades if t['pattern'] == pat]
        p_wins = [t for t in pat_trades if t['net_pct'] > 0]
        p_wr = len(p_wins) / (len(pat_trades) + 1e-9) * 100
        p_gw = sum(t['net_pct'] for t in p_wins)
        p_gl = abs(sum(t['net_pct'] for t in pat_trades if t['net_pct'] <= 0))
        p_pf = p_gw / (p_gl + 1e-9)
        print(f"Pattern {pat:15s}: {len(pat_trades):3d} trades | Win Rate: {p_wr:.1f}% | PF: {p_pf:.2f} | Net: {sum(t['net_pct'] for t in pat_trades):+.1f}%")
        
    with open('data/4p_1h_suite_trades.json', 'w') as out_fp:
        json.dump(all_trades, out_fp, indent=2)
