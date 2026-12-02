import json
import glob
import os
import numpy as np
import math

def calculate_wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0, 0.0
    z = 1.959964
    p = wins / total
    denom = 1 + z**2 / total
    centre = p + z**2 / (2 * total)
    adj_sd = math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total)
    return round(p * 100, 2), round((centre - z * adj_sd) / denom * 100, 2), round((centre + z * adj_sd) / denom * 100, 2)

def test_measured_move_exit():
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    FRICTION_PCT = 0.0028
    
    trades = []
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 300: continue
            
            dates = [c[0] for c in candles]
            opens = np.array([c[1] for c in candles], dtype=float)
            highs = np.array([c[2] for c in candles], dtype=float)
            lows = np.array([c[3] for c in candles], dtype=float)
            closes = np.array([c[4] for c in candles], dtype=float)
            vols = np.array([c[5] for c in candles], dtype=float)
            n = len(candles)
            
            # 20 EMA, 50 EMA, 200 EMA
            def calc_ema(arr, span):
                alpha = 2.0 / (span + 1)
                ema = np.zeros(len(arr))
                ema[0] = arr[0]
                for t in range(1, len(arr)):
                    ema[t] = alpha * arr[t] + (1 - alpha) * ema[t-1]
                return ema
                
            ema20 = calc_ema(closes, 20)
            ema50 = calc_ema(closes, 50)
            ema200 = calc_ema(closes, 200)
            avg_vol_20 = np.zeros(n)
            for t in range(19, n):
                avg_vol_20[t] = np.mean(vols[t-19:t+1])
                
            last_exit_idx = -1
            
            for i in range(250, n - 2):
                if i <= last_exit_idx: continue
                
                # Stage 2 check
                if closes[i] <= ema200[i] or ema20[i] <= ema50[i]:
                    continue
                    
                prior_250_highs = highs[i-250:i]
                
                valid = False
                for b_len in [25, 35, 45]:
                    base_highs = highs[i-b_len:i]
                    base_lows = lows[i-b_len:i]
                    ceil = float(np.max(base_highs))
                    if np.max(prior_250_highs) > ceil * 1.005: continue
                    flr = float(np.min(base_lows))
                    depth = (ceil - flr) / ceil
                    if not (0.05 <= depth <= 0.18): continue
                    
                    touches = 0
                    last_t = -10
                    for t_idx in range(i-b_len, i):
                        if highs[t_idx] >= ceil * 0.988:
                            if t_idx - last_t >= 3:
                                touches += 1
                                last_t = t_idx
                    if touches >= 3:
                        valid = True
                        best = (ceil, flr, depth, b_len)
                        break
                        
                if not valid: continue
                ceil, flr, depth, b_len = best
                
                # Volume surge >= 2.0x
                if avg_vol_20[i-1] < 100000 or vols[i] < 2.0 * avg_vol_20[i-1]:
                    continue
                if closes[i] <= ceil or closes[i] <= opens[i]:
                    continue
                    
                entry_idx = i + 1
                if entry_idx >= n: continue
                entry = opens[entry_idx]
                
                # BULKOWSKI / CONRAD LIM MEASURED MOVE:
                # Target = Ceiling + 80% to 100% of Base Height
                base_height = ceil - flr
                target = ceil + 0.85 * base_height # Conservative 85% measured move
                
                # Stop loss: Base floor or 1.0*ATR below ceiling
                sl = flr
                risk = entry - sl
                if risk < entry * 0.03: sl = entry * 0.96; risk = entry - sl
                
                # Simulate swing exit (Strict swing rule: SELL AT TARGET, DON'T OVERSTAY)
                exit_price = None
                exit_reason = None
                
                # Max holding for swing trade: 20 trading days (1 month)
                for f_idx in range(entry_idx + 1, min(n, entry_idx + 22)):
                    cur_o, cur_h, cur_l, cur_c = opens[f_idx], highs[f_idx], lows[f_idx], closes[f_idx]
                    
                    # 1. Target hit! Take profit immediately!
                    if cur_h >= target:
                        exit_price = max(cur_o, target) if cur_o > target else target
                        exit_reason = 'TARGET'
                        last_exit_idx = f_idx
                        break
                        
                    # 2. Stop loss hit
                    if cur_l <= sl:
                        exit_price = min(cur_o, sl) if cur_o < sl else sl
                        exit_reason = 'STOP'
                        last_exit_idx = f_idx
                        break
                        
                    # 3. Breakeven rule: if reached halfway to target, protect entry
                    if cur_h >= entry + 0.5 * (target - entry):
                        sl = max(sl, entry * 1.003)
                        
                if exit_price is None:
                    last_b = min(n - 1, entry_idx + 21)
                    exit_price = closes[last_b]
                    exit_reason = 'TIME_20D'
                    last_exit_idx = last_b
                    
                net_pnl_pct = (exit_price - entry) / entry - FRICTION_PCT
                r = (entry * net_pnl_pct) / risk
                
                trades.append({
                    'sym': sym,
                    'entry_date': dates[entry_idx],
                    'entry': round(entry, 2),
                    'target': round(target, 2),
                    'sl': round(sl, 2),
                    'exit_p': round(exit_price, 2),
                    'exit_date': dates[last_exit_idx],
                    'reason': exit_reason,
                    'net_pct': round(net_pnl_pct * 100, 2),
                    'r': round(r, 3),
                    'win': r > 0,
                    'is_oos': (dates[entry_idx] >= '2026-01-01')
                })
        except Exception:
            pass
            
    print(f'Total Strict Swing Trades: {len(trades)}')
    
    def report(trade_list, label):
        if not trade_list: return
        n_t = len(trade_list)
        wins = [t for t in trade_list if t['win']]
        r_all = [t['r'] for t in trade_list]
        wr, wr_l, wr_h = calculate_wilson_ci(len(wins), n_t)
        mean_r = round(float(np.mean(r_all)), 3)
        total_r = round(float(np.sum(r_all)), 1)
        gross_w = sum(t['r'] for t in wins)
        gross_l = abs(sum(t['r'] for t in trade_list if not t['win'])) if len(wins) < n_t else 0.001
        pf = round(gross_w / gross_l, 2)
        avg_w = round(float(np.mean([t['r'] for t in wins])), 2) if wins else 0
        avg_l = round(abs(float(np.mean([t['r'] for t in trade_list if not t['win']]))), 2) if len(wins) < n_t else 0
        
        targets = sum(1 for t in trade_list if t['reason'] == 'TARGET')
        stops = sum(1 for t in trade_list if t['reason'] == 'STOP')
        time_ex = sum(1 for t in trade_list if t['reason'] == 'TIME_20D')
        
        print(f'\n=== {label} ===')
        print(f'Trades: {n_t}')
        print(f'Win Rate: {wr}% (95% Wilson CI: [{wr_l}%, {wr_h}%])')
        print(f'Expectancy E(R): {mean_r:+.3f}R | Profit Factor: {pf}')
        print(f'Avg Win: +{avg_w}R | Avg Loss: -{avg_l}R (Payoff: {avg_w/(avg_l if avg_l>0 else 1):.2f}:1)')
        print(f'Total Net R: {total_r:+.1f}R')
        print(f'Exits: Target Hit={targets} ({targets/n_t*100:.1f}%), Stop={stops} ({stops/n_t*100:.1f}%), Time={time_ex}')
        
    report(trades, 'OVERALL FULL UNIVERSE')
    report([t for t in trades if not t['is_oos']], 'IN-SAMPLE (2024 - 2025)')
    report([t for t in trades if t['is_oos']], 'OUT-OF-SAMPLE (2026)')

if __name__ == '__main__':
    test_measured_move_exit()
