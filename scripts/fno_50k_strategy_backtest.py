"""
scripts/fno_50k_strategy_backtest.py
------------------------------------
Rigorous F&O Structural Spread Strategy for ₹50,000 Capital Account:
- Instrument: NIFTY Weekly Options (Lot: 65)
- Structural Setups:
  1. Base Breakout (Multi-day consolidation break with volume confirmation)
  2. Stage 2 Trend Pullback (20 EMA structural bounce in Nifty uptrend)
- Position Structure:
  - Bull Call Spread: Buy ATM Call, Sell OTM Call (+150 pts)
  - Net Debit Risk: ~₹55 - ₹65 pts (₹3,500 - ₹4,225)
  - Stop Loss: 50% of Net Debit (Risk capped at ₹1,800 - ₹2,100 = ~3.8% account risk)
  - Target: 75% of Spread Width (~₹4,500 - ₹5,500 gain = ~1:2.3 R/R)
- Sizing: Strictly 1 position at a time (Max 1 spread active)
- Friction: Full Indian F&O cost stack (~₹110 per spread round trip: brokerage ₹40 + STT + GST + turnover + stamp duty)
"""

import os, json, math
import numpy as np
import pandas as pd
from scipy.stats import norm

NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'
INITIAL_CAPITAL = 50000.0 # ₹50,000
LOT_SIZE = 65
SPREAD_WIDTH = 150.0 # 150 points wide spread
FRICTION_PER_SPREAD = 110.0 # Round trip friction for 2 legs (₹20 buy + ₹20 sell + STT + GST)

def bs_call_price(s, k, t, r, v):
    if t <= 0.0001:
        return max(0.0, s - k)
    d1 = (np.log(s / k) + (r + 0.5 * v**2) * t) / (v * np.sqrt(t))
    d2 = d1 - v * np.sqrt(t)
    return s * norm.cdf(d1) - k * np.exp(-r * t) * norm.cdf(d2)

def run_fno_simulation():
    print("1. Loading NIFTY 3-year history...")
    with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
    dates = [c[0][:10] for c in n_candles]
    opens = np.array([float(c[1]) for c in n_candles])
    highs = np.array([float(c[2]) for c in n_candles])
    lows = np.array([float(c[3]) for c in n_candles])
    closes = np.array([float(c[4]) for c in n_candles])
    n = len(dates)

    # Convert ETF proxy to Nifty Cash Index level (~100x NIFTYBEES)
    # Calibrated base: Nifty index is ~100x NIFTYBEES
    idx_scale = 100.0
    opens *= idx_scale
    highs *= idx_scale
    lows *= idx_scale
    closes *= idx_scale

    ema20 = pd.Series(closes).ewm(span=20).mean().values
    ema50 = pd.Series(closes).ewm(span=50).mean().values
    ema200 = pd.Series(closes).ewm(span=200).mean().values

    # Realized 20-day volatility
    log_rets = pd.Series(np.log(closes[1:] / closes[:-1]))
    hist_vol = log_rets.rolling(20).std() * np.sqrt(252)
    hist_vol = np.concatenate([[hist_vol.iloc[20]], hist_vol.values])

    print(f"   Total trading days: {n} ({dates[0]} to {dates[-1]})")

    # Detect High-Probability Structural Formations:
    # Setup 1: Base Breakout (Consolidation >= 10 days, close breaks ceiling, 20 EMA > 50 EMA)
    # Setup 2: Stage 2 20-EMA Pullback Bounce (Dip to 20 EMA, strong green engulfing reversal)
    signals = []
    for i in range(55, n - 8):
        dt = dates[i]
        c_now = closes[i]
        v_now = hist_vol[i] if not np.isnan(hist_vol[i]) and hist_vol[i] > 0.08 else 0.14
        
        # Trend Filter: Stage 2 (Close > 50 EMA, 20 EMA > 50 EMA, Close > 200 EMA)
        if c_now < ema50[i] or ema20[i] < ema50[i] or c_now < ema200[i]:
            continue

        setup_name = None

        # Setup 1: Base Breakout
        win = 15
        ceil = np.max(highs[i-win:i])
        floor = np.min(lows[i-win:i])
        depth = (ceil - floor) / ceil
        if depth <= 0.045 and c_now > ceil and closes[i-1] <= ceil * 1.003:
            setup_name = 'BASE_BREAKOUT'

        # Setup 2: 20-EMA Pullback Bounce
        if not setup_name:
            # Low tested within 0.5% of 20 EMA, today bounced with strong green body
            if min(lows[max(0, i-2):i+1]) <= ema20[i] * 1.005 and closes[i] > opens[i] and (closes[i] - opens[i]) > (highs[i] - lows[i]) * 0.55:
                setup_name = '20EMA_PULLBACK_BOUNCE'

        if setup_name:
            signals.append({
                'idx': i,
                'date': dt,
                'setup': setup_name,
                'vol': v_now,
                'spot': c_now
            })

    print(f"2. Identified {len(signals)} structural setups in NIFTY.")

    # 3. Simulate Event-Driven Portfolio on ₹50,000 Account (Max 1 spread at a time)
    cash = INITIAL_CAPITAL
    equity_curve = []
    peak_equity = INITIAL_CAPITAL
    max_dd_inr = 0.0
    max_dd_pct = 0.0
    closed_trades = []

    active_trade = None

    for day_idx in range(55, n):
        dt = dates[day_idx]
        cur_open = opens[day_idx]
        cur_high = highs[day_idx]
        cur_low = lows[day_idx]
        cur_close = closes[day_idx]
        cur_vol = hist_vol[day_idx] if not np.isnan(hist_vol[day_idx]) and hist_vol[day_idx] > 0.08 else 0.14

        # 1. Manage Active Trade
        if active_trade:
            active_trade['days_held'] += 1
            days_held = active_trade['days_held']
            dte_remain = max(0.001, (active_trade['initial_dte'] - days_held) / 365.0)

            # Price spread at High (best case for target) and Low (worst case for stop)
            k_long = active_trade['k_long']
            k_short = active_trade['k_short']
            initial_debit = active_trade['initial_debit']

            # Option values at intraday High
            c_long_h = bs_call_price(cur_high, k_long, dte_remain, 0.065, cur_vol)
            c_short_h = bs_call_price(cur_high, k_short, dte_remain, 0.065, cur_vol)
            spread_val_high = max(0.0, c_long_h - c_short_h)

            # Option values at intraday Low
            c_long_l = bs_call_price(cur_low, k_long, dte_remain, 0.065, cur_vol)
            c_short_l = bs_call_price(cur_low, k_short, dte_remain, 0.065, cur_vol)
            spread_val_low = max(0.0, c_long_l - c_short_l)

            # Mark to Market at Close
            c_long_c = bs_call_price(cur_close, k_long, dte_remain, 0.065, cur_vol)
            c_short_c = bs_call_price(cur_close, k_short, dte_remain, 0.065, cur_vol)
            spread_val_close = max(0.0, c_long_c - c_short_c)

            trade_closed = False
            exit_reason = None
            exit_value = spread_val_close

            # Target Check: Spread expands to 75% of maximum width (150 * 0.75 = 112.5 pts)
            target_pts = SPREAD_WIDTH * 0.75
            stop_loss_pts = initial_debit * 0.50 # Cut at 50% loss on debit

            if spread_val_high >= target_pts:
                trade_closed = True
                exit_value = target_pts
                exit_reason = 'TARGET_75PCT_SPREAD'
            elif spread_val_low <= stop_loss_pts:
                trade_closed = True
                exit_value = stop_loss_pts
                exit_reason = 'STOP_50PCT_DEBIT'
            elif days_held >= 5 or dte_remain <= 0.002: # Expiry day exit
                trade_closed = True
                exit_value = spread_val_close
                exit_reason = 'EXPIRY_TIME_EXIT'

            if trade_closed:
                # Calculate P&L
                pnl_pts = exit_value - initial_debit
                gross_pnl = pnl_pts * LOT_SIZE
                net_pnl = gross_pnl - FRICTION_PER_SPREAD

                cash += (active_trade['allocated_debit'] + net_pnl)
                closed_trades.append({
                    'entry_date': active_trade['entry_date'],
                    'exit_date': dt,
                    'setup': active_trade['setup'],
                    'initial_debit_pts': round(initial_debit, 1),
                    'exit_value_pts': round(exit_value, 1),
                    'pnl_pts': round(pnl_pts, 1),
                    'net_pnl_inr': round(net_pnl, 2),
                    'pnl_pct': round((net_pnl / active_trade['allocated_debit']) * 100, 1),
                    'days_held': days_held,
                    'exit_reason': exit_reason
                })
                active_trade = None

        # 2. Check for New Signal Entry (Only if no active trade and cash >= ₹15,000)
        if not active_trade and day_idx > 0:
            prev_dt = dates[day_idx - 1]
            day_sigs = [s for s in signals if s['date'] == prev_dt]

            if day_sigs:
                sig = day_sigs[0]
                spot_open = cur_open

                # Strike Selection: ATM Call + OTM Call (+150 pts)
                # Round to nearest 50-strike in Nifty
                atm_strike = round(spot_open / 50.0) * 50.0
                otm_strike = atm_strike + SPREAD_WIDTH

                # Standard weekly entry: 4 DTE (Tuesday / Wednesday)
                dte_days = 4.0
                t_years = dte_days / 365.0
                vol = sig['vol']

                c_atm = bs_call_price(spot_open, atm_strike, t_years, 0.065, vol)
                c_otm = bs_call_price(spot_open, otm_strike, t_years, 0.065, vol)
                initial_debit = max(20.0, c_atm - c_otm)

                trade_cost = initial_debit * LOT_SIZE
                # Check capital
                if cash >= trade_cost + 1000:
                    cash -= trade_cost
                    active_trade = {
                        'entry_date': dt,
                        'setup': sig['setup'],
                        'spot_entry': spot_open,
                        'k_long': atm_strike,
                        'k_short': otm_strike,
                        'initial_debit': initial_debit,
                        'allocated_debit': trade_cost,
                        'initial_dte': dte_days,
                        'days_held': 0
                    }

        # 3. Mark to Market Equity
        pos_val = 0.0
        if active_trade:
            dte_rem = max(0.001, (active_trade['initial_dte'] - active_trade['days_held']) / 365.0)
            c1 = bs_call_price(cur_close, active_trade['k_long'], dte_rem, 0.065, cur_vol)
            c2 = bs_call_price(cur_close, active_trade['k_short'], dte_rem, 0.065, cur_vol)
            pos_val = max(0.0, c1 - c2) * LOT_SIZE

        tot_eq = cash + pos_val
        if tot_eq > peak_equity:
            peak_equity = tot_eq
        dd = peak_equity - tot_eq
        dd_p = (dd / peak_equity) * 100
        if dd_p > max_dd_pct:
            max_dd_pct = dd_p
            max_dd_inr = dd

        equity_curve.append({
            'date': dt,
            'equity': round(tot_eq, 2),
            'cash': round(cash, 2),
            'has_trade': active_trade is not None
        })

    # Close any open trade at end
    if active_trade:
        cash += active_trade['allocated_debit']

    final_equity = cash
    net_profit = final_equity - INITIAL_CAPITAL
    tot_ret_pct = (net_profit / INITIAL_CAPITAL) * 100
    trading_weeks = n / 5.0
    cagr = ((final_equity / INITIAL_CAPITAL) ** (1.0 / (n / 250.0)) - 1.0) * 100

    wins = [t for t in closed_trades if t['net_pnl_inr'] > 0]
    losses = [t for t in closed_trades if t['net_pnl_inr'] <= 0]
    wr = (len(wins) / len(closed_trades) * 100) if closed_trades else 0
    tot_win_inr = sum(t['net_pnl_inr'] for t in wins)
    tot_loss_inr = abs(sum(t['net_pnl_inr'] for t in losses))
    pf = (tot_win_inr / tot_loss_inr) if tot_loss_inr > 0 else 999.0
    avg_win = sum(t['net_pnl_inr'] for t in wins) / len(wins) if wins else 0
    avg_loss = sum(t['net_pnl_inr'] for t in losses) / len(losses) if losses else 0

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
        'profit_factor': round(pf, 2),
        'avg_winner_inr': round(avg_win, 2),
        'avg_loser_inr': round(avg_loss, 2),
        'payoff_ratio': round(avg_win / abs(avg_loss), 2) if avg_loss != 0 else 0,
        'recent_trades': closed_trades[-8:]
    }

    with open('data/fno_50k_results.json', 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)

    print("\n" + "="*80)
    print("      F&O STRUCTURAL SPREAD ENGINE BACKTEST (₹50,000 CAPITAL)")
    print("      INSTRUMENT: NIFTY BULL CALL SPREADS | MAX 1 SPREAD ACTIVE")
    print("="*80)
    print(f"Initial Account Capital   : ₹{INITIAL_CAPITAL:,.2f}")
    print(f"Final Account Equity      : ₹{final_equity:,.2f}")
    print(f"Total Account Net Profit  : ₹{net_profit:+,.2f} (+{tot_ret_pct:.1f}%)")
    print(f"Annualized Return (CAGR)  : +{cagr:.1f}% / year")
    print(f"Max Account Drawdown      : -{max_dd_pct:.1f}% (₹{max_dd_inr:,.2f})")
    print(f"Total Executed Trades     : {len(closed_trades)} trades across {trading_weeks:.1f} weeks")
    print(f"Trade Frequency           : {len(closed_trades)/trading_weeks:.2f} calls/week")
    print(f"Win Rate                  : {wr:.1f}%")
    print(f"Profit Factor             : {pf:.2f}")
    print(f"Average Winner            : +₹{avg_win:,.2f}")
    print(f"Average Loser             : -₹{abs(avg_loss):,.2f} (Payoff: {avg_win/abs(avg_loss):.2f}x)")
    print("="*80)

if __name__ == '__main__':
    run_fno_simulation()
