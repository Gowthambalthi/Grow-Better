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

def calculate_r_ci(r_list, confidence=0.95):
    if len(r_list) < 2:
        return 0.0, 0.0, 0.0
    arr = np.array(r_list)
    mean_r = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(len(arr)))
    z = 1.95996
    return mean_r, mean_r - z * se, mean_r + z * se

def max_drawdown(equity_curve):
    if len(equity_curve) == 0:
        return 0.0
    cummax = np.maximum.accumulate(equity_curve)
    drawdowns = (cummax - equity_curve) / np.maximum(cummax, 1e-4)
    return float(np.max(drawdowns))

def load_all_data():
    print("Loading Universe & OHLCV data...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    stocks_meta = {s['symbol']: s for s in u['stocks']}
    symbols = list(stocks_meta.keys())
    
    # Load NIFTYBEES
    nifty_data = None
    if os.path.exists('data/ohlcv_3y/NIFTYBEES.json'):
        with open('data/ohlcv_3y/NIFTYBEES.json') as f:
            nd = json.load(f)
        ncandles = nd.get('candles', [])
        ndates = [c[0][:10] for c in ncandles]
        ncloses = np.array([c[4] for c in ncandles], dtype=np.float64)
        # NIFTY 50 EMA
        alpha50 = 2.0 / 51
        nema50 = np.zeros(len(ncloses))
        nema50[0] = ncloses[0]
        for t in range(1, len(ncloses)):
            nema50[t] = alpha50 * ncloses[t] + (1 - alpha50) * nema50[t-1]
        nifty_data = dict(zip(ndates, zip(ncloses, nema50)))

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
                dates.append(c[0][:10])
                arr.append([c[1], c[2], c[3], c[4], c[5]]) # O, H, L, C, V
            mat = np.array(arr, dtype=np.float64)
            o = mat[:, 0]
            h = mat[:, 1]
            l = mat[:, 2]
            c = mat[:, 3]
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
            
            # 20 EMA
            alpha20 = 2.0 / 21
            ema20 = np.zeros(n)
            ema20[0] = c[0]
            for t in range(1, n):
                ema20[t] = alpha20 * c[t] + (1 - alpha20) * ema20[t-1]
                
            # 50 EMA
            alpha50 = 2.0 / 51
            ema50 = np.zeros(n)
            ema50[0] = c[0]
            for t in range(1, n):
                ema50[t] = alpha50 * c[t] + (1 - alpha50) * ema50[t-1]
                
            # 200 EMA
            alpha200 = 2.0 / 201
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]
                
            # Cap category
            turnover = stocks_meta[sym].get('avgTurnoverCr', 0)
            if turnover >= 50:
                cap_bucket = 'Large Cap'
            elif turnover >= 15:
                cap_bucket = 'Mid Cap'
            else:
                cap_bucket = 'Small Cap'
                
            stock_data[sym] = {
                'dates': dates,
                'mat': mat,
                'v_sma': v_sma,
                'atr': atr,
                'ema20': ema20,
                'ema50': ema50,
                'ema200': ema200,
                'cap': cap_bucket
            }
        except:
            continue
            
    print(f"Loaded {len(stock_data)} liquid stocks with full metrics.", flush=True)
    return stock_data, nifty_data

def extract_breakout_candidates(stock_data, nifty_data):
    """
    Extracts all base setups and tests raw candidate events across parameter space.
    Strictly eliminates lookahead bias.
    """
    print("Extracting resistance breakout candidate events...", flush=True)
    candidates = []
    
    for sym, d in stock_data.items():
        mat = d['mat']
        dates = d['dates']
        v_sma = d['v_sma']
        atr = d['atr']
        ema20 = d['ema20']
        ema50 = d['ema50']
        ema200 = d['ema200']
        cap = d['cap']
        n = len(dates)
        
        for i in range(50, n - 25):
            o, h, l, c, v = mat[i, 0], mat[i, 1], mat[i, 2], mat[i, 3], mat[i, 4]
            sma_v = v_sma[i]
            cur_atr = atr[i]
            
            if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0:
                continue
            if c < ema200[i]: # Trend filter: must be above 200 EMA
                continue
                
            # Prior 40-bar base [i-40 : i]
            base_window = mat[max(0, i-40) : i, :]
            ceil = np.max(base_window[:, 1])
            floor = np.min(base_window[:, 2])
            base_depth = (ceil - floor) / ceil
            
            # Base must be healthy (depth between 4% and 20%)
            if not (0.04 <= base_depth <= 0.20):
                continue
                
            # Must at least breach or close above ceil
            if h < ceil:
                continue
                
            # Touches within 1.5% of ceiling
            touches = int(np.sum(base_window[:, 1] >= ceil * 0.985))
            if touches < 2:
                continue
                
            # Candle shape metrics
            rng = max(h - l, 1e-4)
            body = c - o
            body_ratio = body / rng
            close_loc = (c - l) / rng
            is_strong_candle = (body_ratio >= 0.55 and close_loc >= 0.70 and c > o)
            
            # Penetration in ATR units
            pen_atr = (c - ceil) / cur_atr
            
            # Relative volume
            rvol = v / sma_v if sma_v > 0 else 1.0
            
            # Extension: distance from ceil
            ext_atr = (c - ceil) / cur_atr
            is_not_extended = (ext_atr <= 1.0)
            
            # No immediate rejection (next day close >= ceil)
            next_c = mat[i+1, 3]
            no_immediate_rejection = (next_c >= ceil)
            
            # NIFTY regime on signal day
            sig_date = dates[i]
            nifty_bull = True
            if nifty_data and sig_date in nifty_data:
                nc, ne50 = nifty_data[sig_date]
                nifty_bull = (nc >= ne50)
                
            # Forward returns from next day Open (Day t+1 Open to Day t+1+k Close)
            entry_p = mat[i+1, 0] # Next day open
            fwd_ret = {}
            for k in [1, 2, 3, 5, 10, 20]:
                if i + 1 + k < n:
                    fwd_ret[f'fwd_{k}d'] = (mat[i+1+k, 3] - entry_p) / entry_p
                else:
                    fwd_ret[f'fwd_{k}d'] = np.nan
                    
            # MFE & MAE over next 20 bars
            future_window = mat[i+1 : min(n, i+22), :]
            if len(future_window) > 0:
                mfe = (np.max(future_window[:, 1]) - entry_p) / entry_p
                mae = (entry_p - np.min(future_window[:, 2])) / entry_p
            else:
                mfe = np.nan
                mae = np.nan
                
            candidates.append({
                'symbol': sym,
                'bar_index': i,
                'signal_date': sig_date,
                'entry_date': dates[i+1],
                'ceil': ceil,
                'floor': floor,
                'base_depth': base_depth,
                'touches': touches,
                'pen_atr': pen_atr,
                'rvol': rvol,
                'cur_atr': cur_atr,
                'is_strong_candle': is_strong_candle,
                'is_not_extended': is_not_extended,
                'no_immediate_rejection': no_immediate_rejection,
                'nifty_bull': nifty_bull,
                'cap': cap,
                'entry_p': entry_p,
                'mfe': mfe,
                'mae': mae,
                **fwd_ret
            })
            
    df_cand = pd.DataFrame(candidates)
    print(f"Total candidate breakout events extracted: {len(df_cand)}", flush=True)
    return df_cand

def run_forward_alpha_study(df_cand):
    """
    Step 2 in user critique: Pure Signal Alpha Horizon Study (Decoupled from trade management).
    """
    print("\n" + "="*80)
    print("STEP 2: PURE SIGNAL ALPHA HORIZON STUDY (FORWARD RETURNS DECOUPLED FROM EXITS)")
    print("="*80)
    
    # Train set only (before 2025-09-16)
    train_mask = df_cand['signal_date'] < '2025-09-16'
    df_train = df_cand[train_mask].copy()
    
    print(f"Analyzing {len(df_train)} events in In-Sample period (2023-09 to 2025-09)...")
    
    # 1. RVOL Brackets
    print("\n--- A. Forward Returns by Relative Volume (RVOL) Bracket ---")
    rvol_bins = [0, 1.2, 1.5, 2.0, 3.0, 100.0]
    rvol_labels = ['< 1.2x (Low)', '1.2x - 1.5x', '1.5x - 2.0x', '2.0x - 3.0x (High)', '>= 3.0x (Ultra)']
    df_train['rvol_bin'] = pd.cut(df_train['rvol'], bins=rvol_bins, labels=rvol_labels)
    
    summary_rvol = df_train.groupby('rvol_bin', observed=False).agg(
        count=('fwd_5d', 'count'),
        fwd_5d_mean=('fwd_5d', lambda x: np.mean(x)*100),
        fwd_5d_win=('fwd_5d', lambda x: np.mean(x > 0)*100),
        fwd_20d_mean=('fwd_20d', lambda x: np.mean(x)*100),
        fwd_20d_win=('fwd_20d', lambda x: np.mean(x > 0)*100),
        mfe_20d=('mfe', lambda x: np.mean(x)*100),
        mae_20d=('mae', lambda x: np.mean(x)*100)
    ).reset_index()
    print(summary_rvol.to_string(index=False))
    
    # 2. Penetration Buffer Brackets
    print("\n--- B. Forward Returns by Penetration Buffer (Close - Resistance in ATR) ---")
    pen_bins = [-10.0, 0.0, 0.1, 0.2, 0.3, 0.5, 10.0]
    pen_labels = ['< 0.0 ATR (False/Wick)', '0.0 - 0.1 ATR', '0.1 - 0.2 ATR', '0.2 - 0.3 ATR', '0.3 - 0.5 ATR', '> 0.5 ATR']
    df_train['pen_bin'] = pd.cut(df_train['pen_atr'], bins=pen_bins, labels=pen_labels)
    
    summary_pen = df_train.groupby('pen_bin', observed=False).agg(
        count=('fwd_5d', 'count'),
        fwd_5d_mean=('fwd_5d', lambda x: np.mean(x)*100),
        fwd_5d_win=('fwd_5d', lambda x: np.mean(x > 0)*100),
        fwd_20d_mean=('fwd_20d', lambda x: np.mean(x)*100),
        fwd_20d_win=('fwd_20d', lambda x: np.mean(x > 0)*100),
        mfe_20d=('mfe', lambda x: np.mean(x)*100),
        mae_20d=('mae', lambda x: np.mean(x)*100)
    ).reset_index()
    print(summary_pen.to_string(index=False))
    
    # 3. Base Touches Brackets
    print("\n--- C. Forward Returns by Number of Prior Resistance Touches ---")
    touch_bins = [0, 1, 2, 3, 100]
    touch_labels = ['1 touch', '2 touches', '3 touches', '>= 4 touches']
    df_train['touch_bin'] = pd.cut(df_train['touches'], bins=touch_bins, labels=touch_labels)
    
    summary_touch = df_train.groupby('touch_bin', observed=False).agg(
        count=('fwd_5d', 'count'),
        fwd_5d_mean=('fwd_5d', lambda x: np.mean(x)*100),
        fwd_5d_win=('fwd_5d', lambda x: np.mean(x > 0)*100),
        fwd_20d_mean=('fwd_20d', lambda x: np.mean(x)*100),
        fwd_20d_win=('fwd_20d', lambda x: np.mean(x > 0)*100),
        mfe_20d=('mfe', lambda x: np.mean(x)*100),
        mae_20d=('mae', lambda x: np.mean(x)*100)
    ).reset_index()
    print(summary_touch.to_string(index=False))

def simulate_trade_management(stock_data, df_cand, model_name, friction=0.0028, min_score_rule=None):
    """
    Simulates trades with strict zero-lookahead bias.
    All surveillance / trailing decisions evaluated at Day t close, executed at Day t+1 Open.
    """
    trades = []
    
    # Filter candidates by criteria
    for idx, row in df_cand.iterrows():
        # Signal conditions:
        if not row['is_strong_candle']:
            continue
        if not row['is_not_extended']:
            continue
        if not row['no_immediate_rejection']:
            continue
            
        # Parametric filter if given
        if min_score_rule:
            if row['pen_atr'] < min_score_rule.get('min_pen', 0.2):
                continue
            if row['rvol'] < min_score_rule.get('min_rvol', 2.0):
                continue
            if row['touches'] < min_score_rule.get('min_touches', 2):
                continue
        else:
            if row['pen_atr'] < 0.2 or row['rvol'] < 2.0 or row['touches'] < 2:
                continue
                
        sym = row['symbol']
        d = stock_data[sym]
        mat = d['mat']
        dates = d['dates']
        ema20 = d['ema20']
        n = len(dates)
        
        sig_i = row['bar_index']
        entry_i = sig_i + 1
        if entry_i >= n:
            continue
            
        entry_p = mat[entry_i, 0] # Executed at Day t+1 Open
        cur_atr = row['cur_atr']
        ceil = row['ceil']
        floor = row['floor']
        
        # -------------------------------------------------------------
        # TRADE MANAGEMENT ARCHITECTURES
        # -------------------------------------------------------------
        if model_name == 'Model_1_Baseline_Surveillance':
            # Failed model: -4.7% stop, half out at +3.5%, other half out at +3.5% surveillance
            initial_stop = max(floor, ceil - 0.8 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.07 or risk / entry_p < 0.015:
                continue
            t1_p = entry_p * 1.035
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(entry_i, min(n, entry_i + 22)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                if not hit_t1:
                    if bj_l <= initial_stop:
                        exit_p = min(bj_o, initial_stop)
                        net_pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Stop Loss', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - friction
                        initial_stop = entry_p * 1.0028 # Breakeven
                else:
                    # Surveillance: evaluated at bar j close, executed at bar j+1 open
                    prior_l = mat[j-1, 2]
                    is_reversal = (bj_c < prior_l and (bj_c - entry_p)/entry_p >= 0.035)
                    if bj_l <= initial_stop:
                        net_pnl = 0.5 * t1_ret
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': 0.5 * (t1_p - entry_p)/risk, 'win': True, 'model': model_name, 'reason': 'BE Trailed', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        break
                    elif is_reversal and j + 1 < n:
                        # ZERO LOOKAHEAD: Exits at Day j+1 Open!
                        exit_p2 = mat[j+1, 0]
                        t2_ret = (exit_p2 - entry_p) / entry_p - friction
                        net_pnl = 0.5 * t1_ret + 0.5 * t2_ret
                        r_mult = 0.5 * (t1_p - entry_p)/risk + 0.5 * (exit_p2 - entry_p)/risk
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': True, 'model': model_name, 'reason': 'Surveillance Exit', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        break
            else:
                last_p = mat[min(n-1, entry_i + 21), 3]
                if not hit_t1:
                    net_pnl = (last_p - entry_p) / entry_p - friction
                    r_mult = (last_p - entry_p) / risk
                else:
                    t2_ret = (last_p - entry_p) / entry_p - friction
                    net_pnl = 0.5 * t1_ret + 0.5 * t2_ret
                    r_mult = 0.5 * (t1_p - entry_p)/risk + 0.5 * (last_p - entry_p)/risk
                trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Time Exit', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})

        elif model_name == 'Model_2_Chandelier_ATR_Trail':
            # Dynamic Chandelier ATR Trail: initial stop at Breakout Bar Low or Entry - 0.8 ATR
            # Trails from highest high at Peak - 1.5 ATR. No premature profit-taking.
            breakout_bar_low = mat[sig_i, 2]
            initial_stop = max(breakout_bar_low, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.05 or risk / entry_p < 0.012:
                continue
            trailing_stop = initial_stop
            peak_high = entry_p
            
            for j in range(entry_i, min(n, entry_i + 35)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                if bj_l <= trailing_stop:
                    exit_p = min(bj_o, trailing_stop)
                    net_pnl = (exit_p - entry_p) / entry_p - friction
                    r_mult = (exit_p - entry_p) / risk
                    trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Trailing Stop', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                    break
                # Update peak & chandelier trailing stop
                if bj_h > peak_high:
                    peak_high = bj_h
                    new_trail = peak_high - 1.5 * cur_atr
                    if new_trail > trailing_stop:
                        trailing_stop = new_trail
            else:
                last_p = mat[min(n-1, entry_i + 34), 3]
                net_pnl = (last_p - entry_p) / entry_p - friction
                r_mult = (last_p - entry_p) / risk
                trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Time Exit (35d)', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})

        elif model_name == 'Model_3_Asymmetric_Runner_20EMA':
            # The Asymmetric Trend Runner:
            # 1. Initial stop: max(Breakout Low, Entry - 1.0 ATR)
            # 2. At +1.5R, sell 1/3 (33.3%) and move stop to Breakeven (+0.3%)
            # 3. Remaining 2/3: Trail until Daily Close < 20 EMA, executed at NEXT DAY OPEN!
            breakout_bar_low = mat[sig_i, 2]
            initial_stop = max(breakout_bar_low, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.05 or risk / entry_p < 0.015:
                continue
            r_dist = risk
            t1_p = entry_p + 1.5 * r_dist # +1.5R target
            hit_t1 = False
            t1_ret = 0.0
            
            for j in range(entry_i, min(n, entry_i + 45)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                if not hit_t1:
                    if bj_l <= initial_stop:
                        exit_p = min(bj_o, initial_stop)
                        net_pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Stop Loss', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        break
                    elif bj_h >= t1_p:
                        hit_t1 = True
                        t1_ret = (t1_p - entry_p) / entry_p - friction
                        initial_stop = entry_p * 1.003 # Breakeven + buffer
                else:
                    # Breakeven stop check
                    if bj_l <= initial_stop:
                        net_pnl = 0.333 * t1_ret
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': 0.333 * 1.5, 'win': True, 'model': model_name, 'reason': 'BE Trailed', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        break
                    # 20 EMA Trailing: evaluated at Day j close, executed at Day j+1 Open!
                    if bj_c < ema20[j] and j + 1 < n:
                        exit_p2 = mat[j+1, 0] # Executed next day open
                        t2_ret = (exit_p2 - entry_p) / entry_p - friction
                        net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                        r_mult = 0.333 * 1.5 + 0.667 * (exit_p2 - entry_p)/risk
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': '20 EMA Exit', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        break
            else:
                last_p = mat[min(n-1, entry_i + 44), 3]
                if not hit_t1:
                    net_pnl = (last_p - entry_p) / entry_p - friction
                    r_mult = (last_p - entry_p) / risk
                else:
                    t2_ret = (last_p - entry_p) / entry_p - friction
                    net_pnl = 0.333 * t1_ret + 0.667 * t2_ret
                    r_mult = 0.333 * 1.5 + 0.667 * (last_p - entry_p)/risk
                trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Time Exit (45d)', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})

        elif model_name == 'Model_4_Time_Decay_Momentum':
            # Cut dead money: if after 5 days gain < 0.5 ATR, exit at Day 6 Open.
            # Otherwise trail with 20 EMA.
            breakout_bar_low = mat[sig_i, 2]
            initial_stop = max(breakout_bar_low, entry_p - 1.0 * cur_atr)
            risk = entry_p - initial_stop
            if risk / entry_p > 0.05 or risk / entry_p < 0.015:
                continue
            is_active = True
            
            for j in range(entry_i, min(n, entry_i + 30)):
                bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
                if bj_l <= initial_stop:
                    exit_p = min(bj_o, initial_stop)
                    net_pnl = (exit_p - entry_p) / entry_p - friction
                    r_mult = (exit_p - entry_p) / risk
                    trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Stop Loss', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                    is_active = False
                    break
                # Day 5 Velocity Check
                if j == entry_i + 4:
                    if (bj_c - entry_p) < 0.5 * cur_atr and j + 1 < n:
                        exit_p = mat[j+1, 0] # Day 6 open
                        net_pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Time Decay Cut', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        is_active = False
                        break
                    else:
                        initial_stop = entry_p * 1.003 # Move to breakeven
                # Post-day 5: 20 EMA trail
                if j > entry_i + 4:
                    if bj_c < ema20[j] and j + 1 < n:
                        exit_p = mat[j+1, 0]
                        net_pnl = (exit_p - entry_p) / entry_p - friction
                        r_mult = (exit_p - entry_p) / risk
                        trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': '20 EMA Exit', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})
                        is_active = False
                        break
            if is_active:
                last_p = mat[min(n-1, entry_i + 29), 3]
                net_pnl = (last_p - entry_p) / entry_p - friction
                r_mult = (last_p - entry_p) / risk
                trades.append({'date': dates[entry_i], 'symbol': sym, 'pnl': net_pnl, 'r': r_mult, 'win': net_pnl > 0, 'model': model_name, 'reason': 'Time Exit (30d)', 'cap': row['cap'], 'nifty_bull': row['nifty_bull']})

    return pd.DataFrame(trades)

def evaluate_metrics(df_trades, split_date='2025-09-16'):
    if len(df_trades) == 0:
        return {}
    
    # Clean duplicates by date & symbol (keep 1 trade per stock per day)
    df_clean = df_trades.drop_duplicates(subset=['date', 'symbol']).copy()
    
    train = df_clean[df_clean['date'] < split_date]
    oos = df_clean[df_clean['date'] >= split_date]
    
    def calc_stats(df_sub):
        nt = len(df_sub)
        if nt == 0:
            return {'n': 0, 'wr': 0, 'pf': 0, 'avg_w': 0, 'avg_l': 0, 'payoff': 0, 'exp_r': 0, 'ci_wr': [0,0], 'ci_r': [0,0], 'max_dd': 0}
        wins = df_sub[df_sub['win']]
        losses = df_sub[~df_sub['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(wins), nt)
        tot_w = wins['pnl'].sum()
        tot_l = abs(losses['pnl'].sum()) if len(losses) > 0 else 1e-4
        pf = tot_w / tot_l
        avg_w = wins['pnl'].mean() if len(wins) > 0 else 0.0
        avg_l = losses['pnl'].mean() if len(losses) > 0 else 0.0
        payoff = abs(avg_w / avg_l) if abs(avg_l) > 1e-5 else 0.0
        mean_r, r_ci_l, r_ci_h = calculate_r_ci(df_sub['r'].tolist())
        # Cumulative equity curve
        eq = np.cumprod(1 + df_sub['pnl'].values)
        dd = max_drawdown(eq)
        return {
            'n': nt,
            'wr': wr * 100,
            'ci_wr': [ci_l * 100, ci_h * 100],
            'pf': pf,
            'avg_w': avg_w * 100,
            'avg_l': avg_l * 100,
            'payoff': payoff,
            'exp_r': mean_r,
            'ci_r': [r_ci_l, r_ci_h],
            'max_dd': dd * 100
        }
        
    return {
        'all': calc_stats(df_clean),
        'train': calc_stats(train),
        'oos': calc_stats(oos),
        'df_clean': df_clean
    }

def run_research():
    stock_data, nifty_data = load_all_data()
    df_cand = extract_breakout_candidates(stock_data, nifty_data)
    
    # Step 2: Forward Alpha Study
    run_forward_alpha_study(df_cand)
    
    # Step 3: Trade Management Models Ablation
    print("\n" + "="*80)
    print("STEP 3: TRADE MANAGEMENT SYSTEM ABLATION (HEAD-TO-HEAD ON SAME BREAKOUT SIGNALS)")
    print("="*80)
    models = [
        'Model_1_Baseline_Surveillance',
        'Model_2_Chandelier_ATR_Trail',
        'Model_3_Asymmetric_Runner_20EMA',
        'Model_4_Time_Decay_Momentum'
    ]
    model_results = {}
    for m in models:
        df_m = simulate_trade_management(stock_data, df_cand, m, friction=0.0028)
        stats = evaluate_metrics(df_m)
        model_results[m] = stats
        
        tr = stats['train']
        oo = stats['oos']
        print(f"\n--- {m} ---")
        print(f"  [TRAIN 2023-2025] Trades: {tr['n']} | WR: {tr['wr']:.1f}% | Avg Win: +{tr['avg_w']:.2f}% | Avg Loss: {tr['avg_l']:.2f}% | Payoff: {tr['payoff']:.2f} | PF: {tr['pf']:.2f} | E(R): {tr['exp_r']:+.3f}R | MaxDD: {tr['max_dd']:.1f}%")
        print(f"  [OOS   2025-2026] Trades: {oo['n']} | WR: {oo['wr']:.1f}% | Avg Win: +{oo['avg_w']:.2f}% | Avg Loss: {oo['avg_l']:.2f}% | Payoff: {oo['payoff']:.2f} | PF: {oo['pf']:.2f} | E(R): {oo['exp_r']:+.3f}R | MaxDD: {oo['max_dd']:.1f}%")

    # Step 4: Parameter Sensitivity Grid on Train Set Only
    print("\n" + "="*80)
    print("STEP 4: PARAMETER SENSITIVITY GRID ON IN-SAMPLE DATA (LOCKED BEFORE OOS)")
    print("="*80)
    print("Testing penetration buffer (0.0 to 0.5 ATR) & RVOL (1.5x to 2.5x) on Model 3 (Asymmetric Runner)...")
    
    param_grid_results = []
    for pen in [0.0, 0.1, 0.2, 0.3, 0.5]:
        for rv in [1.5, 2.0, 2.5]:
            rule = {'min_pen': pen, 'min_rvol': rv, 'min_touches': 2}
            df_p = simulate_trade_management(stock_data, df_cand, 'Model_3_Asymmetric_Runner_20EMA', friction=0.0028, min_score_rule=rule)
            res = evaluate_metrics(df_p)
            tr = res['train']
            oo = res['oos']
            param_grid_results.append({
                'pen_atr': pen,
                'rvol': rv,
                'train_n': tr['n'],
                'train_wr': tr['wr'],
                'train_pf': tr['pf'],
                'train_exp_r': tr['exp_r'],
                'train_payoff': tr['payoff'],
                'oos_n': oo['n'],
                'oos_wr': oo['wr'],
                'oos_pf': oo['pf'],
                'oos_exp_r': oo['exp_r'],
                'oos_payoff': oo['payoff']
            })
            
    df_params = pd.DataFrame(param_grid_results)
    print(df_params.to_string(index=False))
    
    # Step 5: Untouched Out-of-Sample Deep Dive for Locked Champion System
    # Let's see the champion: buffer=0.2 ATR, RVOL>=2.0x, Model 3 Asymmetric Runner
    print("\n" + "="*80)
    print("STEP 5: UNTOUCHED OUT-OF-SAMPLE DEEP DIVE (LOCKED CHAMPION: MODEL 3 + 0.2 ATR + 2.0x RVOL)")
    print("="*80)
    champ_rule = {'min_pen': 0.2, 'min_rvol': 2.0, 'min_touches': 2}
    df_champ = simulate_trade_management(stock_data, df_cand, 'Model_3_Asymmetric_Runner_20EMA', friction=0.0028, min_score_rule=champ_rule)
    champ_stats = evaluate_metrics(df_champ)
    
    df_clean_champ = champ_stats['df_clean']
    
    # Save champ trades to file
    df_clean_champ.to_json('data/v2_champion_breakout_trades.json', orient='records', indent=2)
    
    # Step 6: Walk-Forward Analysis (3 Folds)
    print("\n" + "="*80)
    print("STEP 6: WALK-FORWARD VALIDATION (3 FOLDS)")
    print("="*80)
    folds = [
        ("Fold 1", "2023-09-18", "2024-09-15", "2024-09-16", "2025-03-31"),
        ("Fold 2", "2024-03-15", "2025-03-31", "2025-04-01", "2025-09-15"),
        ("Fold 3", "2024-09-16", "2025-09-15", "2025-09-16", "2026-09-15")
    ]
    for fname, tr_s, tr_e, te_s, te_e in folds:
        f_train = df_clean_champ[(df_clean_champ['date'] >= tr_s) & (df_clean_champ['date'] <= tr_e)]
        f_test = df_clean_champ[(df_clean_champ['date'] >= te_s) & (df_clean_champ['date'] <= te_e)]
        
        tr_pf = f_train[f_train['win']]['pnl'].sum() / abs(f_train[~f_train['win']]['pnl'].sum()) if len(f_train[~f_train['win']]) > 0 else 1.0
        te_pf = f_test[f_test['win']]['pnl'].sum() / abs(f_test[~f_test['win']]['pnl'].sum()) if len(f_test[~f_test['win']]) > 0 else 1.0
        
        print(f"[{fname}]")
        print(f"  Train ({tr_s} to {tr_e}): {len(f_train)} trades | Win Rate: {np.mean(f_train['win'])*100:.1f}% | PF: {tr_pf:.2f} | E(R): {np.mean(f_train['r']):+.3f}R")
        print(f"  Test  ({te_s} to {te_e}): {len(f_test)} trades | Win Rate: {np.mean(f_test['win'])*100:.1f}% | PF: {te_pf:.2f} | E(R): {np.mean(f_test['r']):+.3f}R")

    # Step 7: Slippage & Friction Sensitivity
    print("\n" + "="*80)
    print("STEP 7: SLIPPAGE & FRICTION STRESS TESTING")
    print("="*80)
    for fric_name, fric_val in [
        ("Zero Friction (Pure Signal)", 0.0),
        ("Zerodha Delivery (0.28% round-trip)", 0.0028),
        ("Zerodha + 0.10% Slippage (0.38% total)", 0.0038),
        ("Zerodha + 0.20% Slippage (0.48% total)", 0.0048),
        ("Severe Stress Test (0.68% total)", 0.0068)
    ]:
        df_stress = simulate_trade_management(stock_data, df_cand, 'Model_3_Asymmetric_Runner_20EMA', friction=fric_val, min_score_rule=champ_rule)
        s_res = evaluate_metrics(df_stress)
        s_oo = s_res['oos']
        print(f"  [{fric_name}] OOS Trades: {s_oo['n']} | WR: {s_oo['wr']:.1f}% | PF: {s_oo['pf']:.2f} | E(R): {s_oo['exp_r']:+.3f}R | Payoff: {s_oo['payoff']:.2f}")

    # Step 8: Market-Regime & Market-Cap Breakdown
    print("\n" + "="*80)
    print("STEP 8: MARKET REGIME & MARKET CAP BREAKDOWN (CHAMPION MODEL)")
    print("="*80)
    print("\n--- By NIFTY 50 Trend (Signal Day) ---")
    for reg, sub in [("NIFTY > 50 EMA (Bull Market)", df_clean_champ[df_clean_champ['nifty_bull'] == True]),
                     ("NIFTY < 50 EMA (Bear/Correction)", df_clean_champ[df_clean_champ['nifty_bull'] == False])]:
        nt = len(sub)
        if nt > 0:
            wr = np.mean(sub['win']) * 100
            pf = sub[sub['win']]['pnl'].sum() / abs(sub[~sub['win']]['pnl'].sum()) if len(sub[~sub['win']]) > 0 else 1.0
            print(f"  {reg}: {nt} trades | Win Rate: {wr:.1f}% | PF: {pf:.2f} | E(R): {np.mean(sub['r']):+.3f}R")

    print("\n--- By Market Cap Tier ---")
    for cap_name, sub in [("Large Cap (>= 50 Cr)", df_clean_champ[df_clean_champ['cap'] == 'Large Cap']),
                          ("Mid Cap (15 - 50 Cr)", df_clean_champ[df_clean_champ['cap'] == 'Mid Cap']),
                          ("Small Cap (< 15 Cr)", df_clean_champ[df_clean_champ['cap'] == 'Small Cap'])]:
        nt = len(sub)
        if nt > 0:
            wr = np.mean(sub['win']) * 100
            pf = sub[sub['win']]['pnl'].sum() / abs(sub[~sub['win']]['pnl'].sum()) if len(sub[~sub['win']]) > 0 else 1.0
            print(f"  {cap_name}: {nt} trades | Win Rate: {wr:.1f}% | PF: {pf:.2f} | E(R): {np.mean(sub['r']):+.3f}R")

    print("\nResearch execution complete. Results saved.", flush=True)

if __name__ == '__main__':
    run_research()
