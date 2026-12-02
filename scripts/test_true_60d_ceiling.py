import json
import numpy as np
from v2_rigorous_breakout_research import load_all_data

stock_data, nifty_data = load_all_data()
split_date = '2025-09-16'
friction = 0.0028

trades = []

for sym, d in stock_data.items():
    if d['cap'] != 'Large Cap': continue
    mat, dates, v_sma, atr, ema20, ema200 = d['mat'], d['dates'], d['v_sma'], d['atr'], d['ema20'], d['ema200']
    n = len(dates)
    c, o, h, l, v = mat[:, 3], mat[:, 0], mat[:, 1], mat[:, 2], mat[:, 4]
    
    for i in range(60, n - 25):
        sig_date = dates[i]
        if nifty_data and sig_date in nifty_data:
            if nifty_data[sig_date][0] < nifty_data[sig_date][1]: continue
            
        cur_c, cur_o, cur_h, cur_l, cur_v = c[i], o[i], h[i], l[i], v[i]
        sma_v, cur_atr = v_sma[i], atr[i]
        if np.isnan(sma_v) or sma_v < 15000 or np.isnan(cur_atr) or cur_atr <= 0: continue
        if cur_c < ema200[i]: continue
        
        # TRUE RESISTANCE: The absolute highest high of the preceding 60 bars!
        true_ceil = np.max(h[i-60:i])
        floor = np.min(l[i-40:i])
        base_depth = (true_ceil - floor) / true_ceil
        if not (0.04 <= base_depth <= 0.20): continue
        
        # Did the current candle ACTUALLY close above the TRUE 60-day ceiling?
        if cur_c < true_ceil + 0.10 * cur_atr: continue
        
        # Base Symmetry: Price must spend >= 40% in upper half
        mid_base = floor + 0.5 * (true_ceil - floor)
        upper_half_pct = np.sum(c[i-40:i] >= mid_base) / 40.0
        if upper_half_pct < 0.40: continue
        
        # Ceiling age: The true ceiling must NOT have been formed yesterday
        ceil_bar_idx = np.argmax(h[i-60:i])
        ceil_age = 60 - ceil_bar_idx
        if ceil_age < 8: continue
        
        # Anti-Runaway: Prior 20-day run <= 10%
        prior_20d = (cur_c - c[i-20]) / c[i-20]
        if prior_20d > 0.10: continue
        
        # Touches >= 2 near the TRUE ceiling
        touches = int(np.sum(h[i-60:i] >= true_ceil * 0.985))
        if touches < 2: continue
        
        # Candle shape
        rng = max(cur_h - cur_l, 1e-4)
        body = cur_c - cur_o
        body_ratio = body / rng
        close_loc = (cur_c - cur_l) / rng
        upper_wick = (cur_h - max(cur_o, cur_c)) / rng
        
        if cur_c <= cur_o or body_ratio < 0.45 or close_loc < 0.60 or upper_wick > 0.32: continue
        
        # RVOL
        rvol = cur_v / sma_v if sma_v > 0 else 1.0
        if rvol < 1.5 or rvol > 5.5: continue
        
        # Next day open execution
        entry_p = mat[i+1, 0]
        entry_date = dates[i+1]
        if (entry_p - true_ceil) / true_ceil > 0.025: continue
        
        initial_stop = max(cur_l, entry_p - 1.0 * cur_atr)
        risk = entry_p - initial_stop
        if risk / entry_p > 0.045 or risk / entry_p < 0.012: continue
        
        t1_p = entry_p + 1.5 * risk
        
        # Simulate trade execution with Breakeven ratchet at +1.0R
        hit_t1 = False
        cur_stop = initial_stop
        exit_p = 0.0
        exit_date = ''
        exit_reason = ''
        trade_highs = []
        trade_lows = []
        
        for j in range(i+1, min(n, i+45)):
            bj_o, bj_h, bj_l, bj_c = mat[j, 0], mat[j, 1], mat[j, 2], mat[j, 3]
            trade_highs.append(bj_h)
            trade_lows.append(bj_l)
            
            # If price reaches +1.0R MFE, ratchet stop to breakeven!
            if not hit_t1:
                if bj_h >= entry_p + 1.0 * risk:
                    cur_stop = max(cur_stop, entry_p)
                if bj_l <= cur_stop:
                    exit_p = min(bj_o, cur_stop)
                    exit_date = dates[j]
                    exit_reason = 'Stop Loss Hit' if cur_stop == initial_stop else 'Breakeven Ratchet'
                    break
                elif bj_h >= t1_p:
                    hit_t1 = True
                    cur_stop = max(cur_stop, entry_p + 0.5 * cur_atr)
            else:
                cur_stop = max(cur_stop, ema20[j])
                if bj_l <= cur_stop:
                    exit_p = min(bj_o, cur_stop)
                    exit_date = dates[j]
                    exit_reason = '20 EMA Trailing Exit'
                    break
        
        if exit_p == 0.0 and len(trade_highs) > 0:
            last_j = min(n-1, i+44)
            exit_p = c[last_j]
            exit_date = dates[last_j]
            exit_reason = 'Time Expired (45d)'
            
        mfe_p = max(trade_highs)
        mae_p = min(trade_lows)
        mfe_pct = (mfe_p - entry_p) / entry_p * 100
        mae_pct = (mae_p - entry_p) / entry_p * 100
        mfe_r = (mfe_p - entry_p) / risk
        mae_r = (mae_p - entry_p) / risk
        
        net_pnl = (exit_p - entry_p) / entry_p - friction
        r_mult = (exit_p - entry_p) / risk
        
        trades.append({
            'symbol': sym,
            'sig_date': sig_date,
            'entry_date': entry_date,
            'entry_p': entry_p,
            'true_ceil': true_ceil,
            'stop_loss': initial_stop,
            'exit_date': exit_date,
            'exit_p': exit_p,
            'net_pnl': net_pnl,
            'r_mult': r_mult,
            'win': net_pnl > 0,
            'is_oos': entry_date >= split_date,
            'mfe_pct': mfe_pct,
            'mfe_r': mfe_r,
            'mae_pct': mae_pct,
            'mae_r': mae_r,
            'exit_reason': exit_reason
        })

print("Total Analyzed Trades:", len(trades))
oos = [t for t in trades if t['is_oos']]
print("OOS Trades (2025-2026):", len(oos))
oos_wins = [t for t in oos if t['win']]
print(f"OOS Win Rate: {len(oos_wins)/len(oos)*100:.1f}%")
oos_r = [t['r_mult'] for t in oos]
print(f"OOS Mean R: {sum(oos_r)/len(oos_r):.2f}R")
pos_pnls = [t['net_pnl'] for t in oos if t['net_pnl'] > 0]
neg_pnls = [abs(t['net_pnl']) for t in oos if t['net_pnl'] <= 0]
pf = sum(pos_pnls) / sum(neg_pnls) if sum(neg_pnls) > 0 else 999
print(f"OOS Profit Factor: {pf:.2f}")

print("\n2026 OOS Calls:")
calls_2026 = [t for t in oos if t['entry_date'] >= '2026-01-01']
for t in sorted(calls_2026, key=lambda x: x['entry_date']):
    print(f"{t['symbol']:<11} | Entry: {t['entry_date']} @ {t['entry_p']:>8.2f} | Ceil: {t['true_ceil']:>8.2f} | MFE: {t['mfe_pct']:>+5.2f}% ({t['mfe_r']:>+4.1f}R) | PnL: {t['net_pnl']*100:>+5.2f}% ({t['r_mult']:>+4.2f}R) | {t['exit_reason']}")
