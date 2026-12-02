import json
import glob
import os
import numpy as np
import math

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.959964 # 95% confidence
    p = wins / total
    denominator = 1 + z**2 / total
    centre_adjusted_probability = p + z**2 / (2 * total)
    adjusted_standard_deviation = math.sqrt((p * (1 - p) + z**2 / (4 * total)) / total)
    lower = (centre_adjusted_probability - z * adjusted_standard_deviation) / denominator
    upper = (centre_adjusted_probability + z * adjusted_standard_deviation) / denominator
    return round(p * 100, 2), round(lower * 100, 2), round(upper * 100, 2)

def calculate_mean_and_ci(r_multiples, confidence=0.95):
    if not r_multiples:
        return 0.0, 0.0, 0.0
    arr = np.array(r_multiples)
    mean = np.mean(arr)
    std_err = np.std(arr, ddof=1) / math.sqrt(len(arr)) if len(arr) > 1 else 0
    z = 1.959964
    lower = mean - z * std_err
    upper = mean + z * std_err
    return round(float(mean), 3), round(float(lower), 3), round(float(upper), 3)

def run_52w_backtest():
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    print(f'Starting rigorous backtest across {len(stock_files)} stocks...')
    
    trades = []
    
    # Friction: 0.28% round-trip (Zerodha + STT + GST + stamp duty + slippage)
    FRICTION_PCT = 0.0028
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 300:
                continue
                
            dates = [c[0] for c in candles]
            opens = np.array([c[1] for c in candles], dtype=float)
            highs = np.array([c[2] for c in candles], dtype=float)
            lows = np.array([c[3] for c in candles], dtype=float)
            closes = np.array([c[4] for c in candles], dtype=float)
            vols = np.array([c[5] for c in candles], dtype=float)
            n = len(candles)
            
            # Calculate 14-day ATR
            tr = np.zeros(n)
            tr[0] = highs[0] - lows[0]
            for t in range(1, n):
                hl = highs[t] - lows[t]
                hc = abs(highs[t] - closes[t-1])
                lc = abs(lows[t] - closes[t-1])
                tr[t] = max(hl, hc, lc)
            
            atr = np.zeros(n)
            atr[13] = np.mean(tr[:14])
            for t in range(14, n):
                atr[t] = (atr[t-1] * 13 + tr[t]) / 14.0
                
            # Rolling 20-day average volume
            avg_vol_20 = np.zeros(n)
            for t in range(19, n):
                avg_vol_20[t] = np.mean(vols[t-19:t+1])
                
            # Scan for breakouts starting after 250 bars (52-week lookback)
            # Avoid overlapping trades on the same symbol: track exit_bar
            last_exit_idx = -1
            
            for i in range(250, n - 2):
                if i <= last_exit_idx:
                    continue
                    
                b_date = dates[i]
                
                # Check prior 250 bars for 52W high
                prior_250_highs = highs[i-250:i]
                
                # We test bases of 20 to 50 bars
                valid_base = False
                best_base = None
                
                for b_len in [25, 35, 45]:
                    base_highs = highs[i-b_len:i]
                    base_lows = lows[i-b_len:i]
                    ceil = float(np.max(base_highs))
                    
                    # 52W High check: ceiling is the highest of prior 250 bars (within 0.5%)
                    if np.max(prior_250_highs) > ceil * 1.005:
                        continue
                        
                    # Base depth check: 5% to 18%
                    flr = float(np.min(base_lows))
                    depth = (ceil - flr) / ceil
                    if not (0.05 <= depth <= 0.18):
                        continue
                        
                    # Ceiling touches: at least 3 distinct touches within 1.2%
                    touches = 0
                    last_t_idx = -10
                    for t_idx in range(i-b_len, i):
                        if highs[t_idx] >= ceil * 0.988:
                            if t_idx - last_t_idx >= 3:
                                touches += 1
                                last_t_idx = t_idx
                                
                    if touches >= 3:
                        valid_base = True
                        best_base = (ceil, flr, depth, b_len)
                        break
                        
                if not valid_base:
                    continue
                    
                ceil, flr, depth, b_len = best_base
                
                # Breakout Bar Conditions:
                # 1. Close > Ceiling
                # 2. Bullish candle: Close > Open
                # 3. Buy pocket check: Close <= Ceiling + 0.6 * ATR
                # 4. Volume surge >= 1.8x
                if closes[i] <= ceil or closes[i] <= opens[i]:
                    continue
                if closes[i] > ceil + 0.6 * atr[i]:
                    continue # Chasing too extended!
                if avg_vol_20[i-1] < 100000 or vols[i] < 1.8 * avg_vol_20[i-1]:
                    continue
                    
                # ENTRY ON NEXT DAY OPEN (realistic execution)
                entry_idx = i + 1
                if entry_idx >= n:
                    continue
                    
                entry_price = opens[entry_idx]
                entry_date = dates[entry_idx]
                
                # Stop Loss: lowest low of breakout bar and prior bar, or base shelf
                # Typical risk is ~4% to 6%
                sl_price = min(lows[i], lows[i-1])
                # Ensure minimum 2% risk and maximum 8% risk
                risk_pct = (entry_price - sl_price) / entry_price
                if risk_pct < 0.02:
                    sl_price = entry_price * 0.97
                    risk_pct = 0.03
                elif risk_pct > 0.08:
                    sl_price = entry_price * 0.93
                    risk_pct = 0.07
                    
                cash_risk = entry_price - sl_price
                
                # Measured Move Target: Ceiling + Base Height
                target_price = ceil + (ceil - flr)
                # Ensure target is at least 1.8R
                if (target_price - entry_price) < 1.8 * cash_risk:
                    target_price = entry_price + 2.0 * cash_risk
                    
                # SIMULATE FORWARD TRADE (Max holding: 40 trading days)
                exit_price = None
                exit_date = None
                exit_reason = None
                
                current_sl = sl_price
                
                for f_idx in range(entry_idx + 1, min(n, entry_idx + 45)):
                    cur_o = opens[f_idx]
                    cur_h = highs[f_idx]
                    cur_l = lows[f_idx]
                    cur_c = closes[f_idx]
                    
                    # 1. Check Stop Loss
                    if cur_l <= current_sl:
                        # Slippage check: exit at open if gapped below SL, else SL
                        exit_price = min(cur_o, current_sl) if cur_o < current_sl else current_sl
                        exit_date = dates[f_idx]
                        exit_reason = 'STOP_LOSS'
                        last_exit_idx = f_idx
                        break
                        
                    # 2. Check Target Hit
                    if cur_h >= target_price:
                        exit_price = max(cur_o, target_price) if cur_o > target_price else target_price
                        exit_date = dates[f_idx]
                        exit_reason = 'TARGET'
                        last_exit_idx = f_idx
                        break
                        
                    # 3. Trailing Stop: If profit > 1.2R, move SL to Break-Even (entry_price)
                    if cur_c >= entry_price + 1.2 * cash_risk:
                        current_sl = max(current_sl, entry_price * 1.003) # BE + small friction buffer
                        
                    # 4. Trailing Stop: If profit > 2.0R, trail at 1.0R
                    if cur_c >= entry_price + 2.0 * cash_risk:
                        current_sl = max(current_sl, entry_price + 1.0 * cash_risk)
                        
                # Time Stop if not exited in 40 days
                if exit_price is None:
                    last_bar = min(n - 1, entry_idx + 44)
                    exit_price = closes[last_bar]
                    exit_date = dates[last_bar]
                    exit_reason = 'TIME_EXIT'
                    last_exit_idx = last_bar
                    
                # Calculate Net PnL with Zerodha 0.28% friction
                gross_pnl_pct = (exit_price - entry_price) / entry_price
                net_pnl_pct = gross_pnl_pct - FRICTION_PCT
                net_dollar_gain = entry_price * net_pnl_pct
                r_multiple = net_dollar_gain / cash_risk
                
                is_win = bool(r_multiple > 0)
                is_out_of_sample = bool(entry_date >= '2026-01-01')
                
                trades.append({
                    'sym': sym,
                    'break_date': b_date,
                    'entry_date': entry_date,
                    'entry_price': round(entry_price, 2),
                    'sl_price': round(sl_price, 2),
                    'target_price': round(target_price, 2),
                    'exit_date': exit_date,
                    'exit_price': round(exit_price, 2),
                    'exit_reason': exit_reason,
                    'holding_days': (last_exit_idx - entry_idx),
                    'gross_pct': round(gross_pnl_pct * 100, 2),
                    'net_pct': round(net_pnl_pct * 100, 2),
                    'r_multiple': round(r_multiple, 3),
                    'is_win': is_win,
                    'is_oos': is_out_of_sample
                })
        except Exception as e:
            pass
            
    print(f'Total trades generated: {len(trades)}')
    
    # Save all trades
    with open('data/backtest_52w_high_breakout_trades.json', 'w') as f:
        json.dump(trades, f, indent=2)
        
    # Analyze In-Sample vs Out-of-Sample
    in_sample = [t for t in trades if not t['is_oos']]
    out_sample = [t for t in trades if t['is_oos']]
    
    def summarize(trade_list, label):
        if not trade_list:
            print(f'No trades for {label}')
            return {}
        n_t = len(trade_list)
        wins = [t for t in trade_list if t['is_win']]
        losses = [t for t in trade_list if not t['is_win']]
        
        wr, wr_low, wr_high = calculate_wilson_ci(len(wins), n_t)
        
        r_all = [t['r_multiple'] for t in trade_list]
        mean_r, r_low, r_high = calculate_mean_and_ci(r_all)
        
        gross_wins = sum(t['r_multiple'] for t in wins)
        gross_loss = abs(sum(t['r_multiple'] for t in losses)) if losses else 0.001
        profit_factor = round(gross_wins / gross_loss, 2)
        
        # Win/Loss payoff ratio
        avg_win_r = round(np.mean([t['r_multiple'] for t in wins]), 2) if wins else 0
        avg_loss_r = round(abs(np.mean([t['r_multiple'] for t in losses])), 2) if losses else 0
        payoff = round(avg_win_r / avg_loss_r, 2) if avg_loss_r > 0 else 0
        
        # Trade frequency (years of data)
        start_d = min(t['entry_date'] for t in trade_list)
        end_d = max(t['entry_date'] for t in trade_list)
        total_days = (np.datetime64(end_d) - np.datetime64(start_d)).astype(int)
        weeks = max(1, total_days / 7.0)
        calls_per_week = round(n_t / weeks, 2)
        
        targets_hit = sum(1 for t in trade_list if t['exit_reason'] == 'TARGET')
        stops_hit = sum(1 for t in trade_list if t['exit_reason'] == 'STOP_LOSS')
        trailing_hit = sum(1 for t in trade_list if t['exit_reason'] == 'TIME_EXIT')
        
        res = {
            'label': label,
            'total_trades': n_t,
            'calls_per_week': calls_per_week,
            'win_rate': wr,
            'win_rate_ci': (wr_low, wr_high),
            'expectancy_r': mean_r,
            'expectancy_ci': (r_low, r_high),
            'profit_factor': profit_factor,
            'avg_win_r': avg_win_r,
            'avg_loss_r': avg_loss_r,
            'payoff_ratio': payoff,
            'total_r': round(sum(r_all), 1),
            'target_rate': round(targets_hit / n_t * 100, 1),
            'stop_rate': round(stops_hit / n_t * 100, 1)
        }
        
        print(f'\n=== {label} PERFORMANCE ===')
        print(f'Total Trades: {n_t} ({calls_per_week} calls/week)')
        print(f'Win Rate: {wr}% (95% Wilson CI: [{wr_low}%, {wr_high}%])')
        print(f'Expectancy E(R): +{mean_r}R (95% CI: [{r_low}R, {r_high}R])')
        print(f'Profit Factor: {profit_factor}')
        print(f'Avg Win: +{avg_win_r}R | Avg Loss: -{avg_loss_r}R (Payoff: {payoff}:1)')
        print(f'Total Net Realized R: +{round(sum(r_all), 1)}R')
        target_pct_str = res['target_rate']
        stop_pct_str = res['stop_rate']
        print(f"Exits: Target={targets_hit} ({target_pct_str}%), Stop={stops_hit} ({stop_pct_str}%), Time/Trail={trailing_hit}")
        return res


    summary_all = summarize(trades, 'OVERALL FULL UNIVERSE')
    summary_is = summarize(in_sample, 'IN-SAMPLE (Sep 2024 - Dec 2025)')
    summary_oos = summarize(out_sample, 'OUT-OF-SAMPLE (Jan 2026 - Sep 2026)')
    
    with open('data/backtest_52w_high_summary.json', 'w') as f:
        json.dump({'all': summary_all, 'is': summary_is, 'oos': summary_oos}, f, indent=2)

if __name__ == '__main__':
    run_52w_backtest()
