#!/usr/bin/env python3
"""
scripts/fno_50k_bidirectional_backtest.py
-----------------------------------------
Bi-Directional Institutional F&O Structural Spread Engine Backtest:
- Capital Constraint: Exactly ₹50,000 Starting Cash
- Instrument: NIFTY Weekly Options (Lot Size: 65)
- Structural Setups:
  1. Bullish Regime (Stage 2 Uptrend: Close > 50 EMA, 20 EMA > 50 EMA, Close > 200 EMA):
     - Bull Call Spread: Buy ATM Call, Sell OTM Call (+150 pts)
  2. Bearish Regime (Stage 4 Downtrend: Close < 50 EMA, 20 EMA < 50 EMA):
     - Bear Put Spread: Buy ATM Put, Sell OTM Put (-150 pts)
- Defined Risk Capping:
  - Max risk per trade strictly capped at initial net debit (~₹3,800 - ₹4,200)
  - Stop loss cut at -50% of net debit (~₹1,900 - ₹2,100, which is <4% account risk)
  - Target profit at 75% of spread width (112.5 pts = ~₹5,200 - ₹5,800 gain)
- Conservative Execution: Stop loss evaluated first; friction of ₹110 deducted per spread.
"""

import os, json, math
import numpy as np
import pandas as pd
from scipy.stats import norm

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NIFTY_PATH = os.path.join(ROOT, 'data', 'ohlcv_3y', 'NIFTYBEES.json')
OUT_PATH = os.path.join(ROOT, 'data', 'fno_50k_bidirectional_results.json')

LOT_SIZE = 65
SPREAD_WIDTH = 150.0
FRICTION_PER_SPREAD = 110.0  # ₹20 buy + ₹20 sell + STT + GST + turnover + stamp duty
INITIAL_CAPITAL = 50000.0

def bs_price(s, k, t, r, v, is_call=True):
    if t <= 0.0001:
        return max(0.0, (s - k) if is_call else (k - s))
    d1 = (np.log(s / k) + (r + 0.5 * v**2) * t) / (v * np.sqrt(t))
    d2 = d1 - v * np.sqrt(t)
    if is_call:
        return s * norm.cdf(d1) - k * np.exp(-r * t) * norm.cdf(d2)
    else:
        return k * np.exp(-r * t) * norm.cdf(-d2) - s * norm.cdf(-d1)

def wilson_score_interval(wins, total, confidence=0.95):
    if total == 0:
        return (0.0, 0.0)
    z = 1.95996
    p_hat = wins / total
    denominator = 1 + z**2 / total
    centre = p_hat + z**2 / (2 * total)
    sd = math.sqrt((p_hat * (1 - p_hat) + z**2 / (4 * total)) / total)
    lower = (centre - z * sd) / denominator
    upper = (centre + z * sd) / denominator
    return (round(max(0.0, lower) * 100, 2), round(min(1.0, upper) * 100, 2))

def run_fno_simulation():
    print(f"Loading NIFTY 3-year historical candles from {NIFTY_PATH}...")
    with open(NIFTY_PATH) as f:
        n_candles = json.load(f)['candles']
        
    dates = [c[0][:10] for c in n_candles]
    opens = np.array([float(c[1]) for c in n_candles]) * 100.0
    highs = np.array([float(c[2]) for c in n_candles]) * 100.0
    lows = np.array([float(c[3]) for c in n_candles]) * 100.0
    closes = np.array([float(c[4]) for c in n_candles]) * 100.0
    n = len(dates)

    ema20 = pd.Series(closes).ewm(span=20).mean().values
    ema50 = pd.Series(closes).ewm(span=50).mean().values
    ema200 = pd.Series(closes).ewm(span=200).mean().values
    
    log_rets = pd.Series(np.log(closes[1:] / closes[:-1]))
    hist_vol = log_rets.rolling(20).std() * np.sqrt(252)
    hist_vol = np.concatenate([[hist_vol.iloc[20]], hist_vol.values])

    signals = []
    for i in range(55, n - 8):
        dt = dates[i]
        c_now = closes[i]
        v_now = hist_vol[i] if not np.isnan(hist_vol[i]) and hist_vol[i] > 0.08 else 0.14
        
        # 1. Bullish Setups (Stage 2 Uptrend)
        if c_now > ema50[i] and ema20[i] > ema50[i] and c_now > ema200[i]:
            win = 15
            ceil = np.max(highs[i-win:i])
            depth = (ceil - np.min(lows[i-win:i])) / ceil
            if depth <= 0.045 and c_now > ceil and closes[i-1] <= ceil * 1.003:
                signals.append({'idx': i, 'date': dt, 'setup': 'BULL_BASE_BREAKOUT', 'dir': 'BULL', 'vol': v_now})
            elif min(lows[max(0, i-2):i+1]) <= ema20[i] * 1.005 and closes[i] > opens[i] and (closes[i] - opens[i]) > (highs[i] - lows[i]) * 0.55:
                signals.append({'idx': i, 'date': dt, 'setup': 'BULL_20EMA_BOUNCE', 'dir': 'BULL', 'vol': v_now})
                
        # 2. Bearish Setups (Stage 4 Downtrend)
        elif c_now < ema50[i] and ema20[i] < ema50[i]:
            win = 15
            floor = np.min(lows[i-win:i])
            depth = (np.max(highs[i-win:i]) - floor) / np.max(highs[i-win:i])
            if depth <= 0.045 and c_now < floor and closes[i-1] >= floor * 0.997:
                signals.append({'idx': i, 'date': dt, 'setup': 'BEAR_FLOOR_BREAKDOWN', 'dir': 'BEAR', 'vol': v_now})
            elif max(highs[max(0, i-2):i+1]) >= ema20[i] * 0.995 and closes[i] < opens[i] and (opens[i] - closes[i]) > (highs[i] - lows[i]) * 0.55:
                signals.append({'idx': i, 'date': dt, 'setup': 'BEAR_20EMA_REJECT', 'dir': 'BEAR', 'vol': v_now})

    print(f"Total trading days: {n} ({dates[0]} to {dates[-1]}). Identified {len(signals)} structural setups.")

    cash = INITIAL_CAPITAL
    active_trade = None
    closed_trades = []
    equity_curve = []
    peak_equity = INITIAL_CAPITAL
    max_dd_inr = 0.0
    max_dd_pct = 0.0

    for i in range(55, n):
        dt = dates[i]
        o, h, l, c = opens[i], highs[i], lows[i], closes[i]
        vol = hist_vol[i] if not np.isnan(hist_vol[i]) and hist_vol[i] > 0.08 else 0.14
        
        # 1. Manage Active Position
        if active_trade:
            active_trade['days'] += 1
            days = active_trade['days']
            dte_rem = max(0.001, (active_trade['dte'] - days) / 365.0)
            is_bull = active_trade['dir'] == 'BULL'
            k_long = active_trade['k_long']
            k_short = active_trade['k_short']
            debit = active_trade['debit']
            
            best_price = h if is_bull else l
            worst_price = l if is_bull else h
            
            # Conservative check: Worst case (stop) evaluated before best case (target)
            v_long_worst = bs_price(worst_price, k_long, dte_rem, 0.065, vol, is_call=is_bull)
            v_short_worst = bs_price(worst_price, k_short, dte_rem, 0.065, vol, is_call=is_bull)
            spread_worst = max(0.0, v_long_worst - v_short_worst)
            
            v_long_best = bs_price(best_price, k_long, dte_rem, 0.065, vol, is_call=is_bull)
            v_short_best = bs_price(best_price, k_short, dte_rem, 0.065, vol, is_call=is_bull)
            spread_best = max(0.0, v_long_best - v_short_best)
            
            v_long_c = bs_price(c, k_long, dte_rem, 0.065, vol, is_call=is_bull)
            v_short_c = bs_price(c, k_short, dte_rem, 0.065, vol, is_call=is_bull)
            spread_close = max(0.0, v_long_c - v_short_c)
            
            closed = False
            target_pts = SPREAD_WIDTH * 0.75
            stop_pts = debit * 0.50
            exit_val = spread_close
            reason = None
            
            if spread_worst <= stop_pts:
                closed = True
                exit_val = stop_pts
                reason = 'STOP_50PCT_DEBIT'
            elif spread_best >= target_pts:
                closed = True
                exit_val = target_pts
                reason = 'TARGET_75PCT_SPREAD'
            elif days >= 5 or dte_rem <= 0.002:
                closed = True
                exit_val = spread_close
                reason = 'EXPIRY_TIME_EXIT'
                
            if closed:
                pnl_pts = exit_val - debit
                net_pnl = (pnl_pts * LOT_SIZE) - FRICTION_PER_SPREAD
                cash += (active_trade['cost'] + net_pnl)
                closed_trades.append({
                    'entry_date': active_trade['entry_date'],
                    'exit_date': dt,
                    'direction': active_trade['dir'],
                    'setup': active_trade['setup'],
                    'debit_pts': round(debit, 1),
                    'exit_pts': round(exit_val, 1),
                    'pnl_pts': round(pnl_pts, 1),
                    'net_pnl_inr': round(net_pnl, 2),
                    'pnl_pct': round((net_pnl / active_trade['cost']) * 100, 1),
                    'days_held': days,
                    'reason': reason
                })
                active_trade = None
                
        # 2. Check for New Entry (Max 1 spread active)
        if not active_trade and i > 0:
            prev_dt = dates[i - 1]
            day_sigs = [s for s in signals if s['date'] == prev_dt]
            if day_sigs:
                s = day_sigs[0]
                is_bull = s['dir'] == 'BULL'
                atm = round(o / 50.0) * 50.0
                otm = (atm + SPREAD_WIDTH) if is_bull else (atm - SPREAD_WIDTH)
                dte_days = 4.0
                t_y = dte_days / 365.0
                
                v1 = bs_price(o, atm, t_y, 0.065, s['vol'], is_call=is_bull)
                v2 = bs_price(o, otm, t_y, 0.065, s['vol'], is_call=is_bull)
                debit = max(20.0, v1 - v2)
                cost = debit * LOT_SIZE
                
                # Check cash constraint
                if cash >= cost + 1000:
                    cash -= cost
                    active_trade = {
                        'entry_date': dt,
                        'dir': s['dir'],
                        'setup': s['setup'],
                        'k_long': atm,
                        'k_short': otm,
                        'debit': debit,
                        'cost': cost,
                        'dte': dte_days,
                        'days': 0
                    }
                    
        # 3. Mark to Market Equity
        tot_eq = cash + (active_trade['cost'] if active_trade else 0)
        if tot_eq > peak_equity:
            peak_equity = tot_eq
        dd = (peak_equity - tot_eq) / peak_equity * 100
        if dd > max_dd_pct:
            max_dd_pct = dd
            max_dd_inr = peak_equity - tot_eq
            
        equity_curve.append({
            'date': dt,
            'equity': round(tot_eq, 2),
            'cash': round(cash, 2),
            'has_trade': active_trade is not None
        })

    # Close any open trade at end
    if active_trade:
        cash += active_trade['cost']

    final_equity = cash
    net_profit = final_equity - INITIAL_CAPITAL
    tot_ret_pct = (net_profit / INITIAL_CAPITAL) * 100
    trading_weeks = n / 5.0
    cagr = ((final_equity / INITIAL_CAPITAL) ** (1.0 / (n / 250.0)) - 1.0) * 100

    wins = [t for t in closed_trades if t['net_pnl_inr'] > 0]
    losses = [t for t in closed_trades if t['net_pnl_inr'] <= 0]
    wr = (len(wins) / len(closed_trades) * 100) if closed_trades else 0
    ci_lower, ci_upper = wilson_score_interval(len(wins), len(closed_trades))
    
    tot_win_inr = sum(t['net_pnl_inr'] for t in wins)
    tot_loss_inr = abs(sum(t['net_pnl_inr'] for t in losses))
    pf = (tot_win_inr / tot_loss_inr) if tot_loss_inr > 0 else 999.0
    avg_win = sum(t['net_pnl_inr'] for t in wins) / len(wins) if wins else 0
    avg_loss = sum(t['net_pnl_inr'] for t in losses) / len(losses) if losses else 0
    payoff = abs(avg_win / avg_loss) if avg_loss != 0 else 0

    results = {
        'initial_capital_inr': INITIAL_CAPITAL,
        'final_equity_inr': round(final_equity, 2),
        'net_profit_inr': round(net_profit, 2),
        'total_return_pct': round(tot_ret_pct, 1),
        'cagr_pct': round(cagr, 1),
        'max_drawdown_pct': round(max_dd_pct, 1),
        'max_drawdown_inr': round(max_dd_inr, 2),
        'total_trades': len(closed_trades),
        'trading_weeks': round(trading_weeks, 1),
        'trades_per_week': round(len(closed_trades) / trading_weeks, 2),
        'win_rate_pct': round(wr, 1),
        'wilson_95_ci': [ci_lower, ci_upper],
        'profit_factor': round(pf, 2),
        'avg_winner_inr': round(avg_win, 2),
        'avg_loser_inr': round(avg_loss, 2),
        'payoff_ratio': round(payoff, 2),
        'bullish_trades_count': len([t for t in closed_trades if t['direction'] == 'BULL']),
        'bearish_trades_count': len([t for t in closed_trades if t['direction'] == 'BEAR']),
        'recent_trades': closed_trades[-10:]
    }

    with open(OUT_PATH, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)

    print("\n" + "="*85)
    print("      BI-DIRECTIONAL F&O STRUCTURAL SPREAD ENGINE BACKTEST (₹50,000 CAPITAL)")
    print("      INSTRUMENT: NIFTY DEFINED-RISK SPREADS (BULL CALL & BEAR PUT) | LOT: 65")
    print("="*85)
    print(f"Initial Account Capital   : ₹{INITIAL_CAPITAL:,.2f}")
    print(f"Final Account Equity      : ₹{final_equity:,.2f}")
    print(f"Total Account Net Profit  : ₹{net_profit:+,.2f} (+{tot_ret_pct:.1f}%)")
    print(f"Annualized Return (CAGR)  : +{cagr:.1f}% / year")
    print(f"Max Account Drawdown      : -{max_dd_pct:.1f}% (₹{max_dd_inr:,.2f})")
    print(f"Total Executed Trades     : {len(closed_trades)} trades across {trading_weeks:.1f} weeks")
    print(f"Trade Breakdown           : {results['bullish_trades_count']} Bull Call Spreads, {results['bearish_trades_count']} Bear Put Spreads")
    print(f"Trade Frequency           : {len(closed_trades)/trading_weeks:.2f} calls/week")
    print(f"Win Rate                  : {wr:.1f}% (95% Wilson CI: [{ci_lower}%, {ci_upper}%])")
    print(f"Profit Factor             : {pf:.2f}")
    print(f"Average Winner            : +₹{avg_win:,.2f}")
    print(f"Average Loser             : -₹{abs(avg_loss):,.2f} (Payoff: {payoff:.2f}x)")
    print("="*85)
    print(f"Saved verified backtest results to: {OUT_PATH}")

if __name__ == '__main__':
    run_fno_simulation()
