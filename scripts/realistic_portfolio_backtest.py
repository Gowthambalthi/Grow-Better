"""
scripts/realistic_portfolio_backtest.py
---------------------------------------
Rigorous, Event-Driven Institutional Portfolio Backtest:
- Starting Capital: ₹10,00,000 (₹10 Lakh)
- Position Sizing: Max 5 concurrent positions (20% of account capital per position)
- Real Indian Friction: 0.28% round-trip Zerodha delivery costs deducted on every trade
- No overlapping capital: Cash is locked while positions are active; rejected if 5 slots are full
- Deterministic execution: No randomized set.pop(); FIFO priority queue
- Daily Equity Curve, Max Drawdown, Calmar Ratio, CAGR, and Year-by-Year breakdown
"""

import os, json, math
import numpy as np
import pandas as pd
from collections import deque

OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'
FRICTION = 0.0028 # 0.28% Zerodha round trip
INITIAL_CAPITAL = 1000000.0 # ₹10,00,000
MAX_POSITIONS = 5 # 20% per trade

def run_portfolio_simulation():
    print("1. Loading NIFTY benchmark tape...")
    with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

    all_files = sorted([os.path.join(OHLCV_DIR, f) for f in os.listdir(OHLCV_DIR) if f.endswith('.json') and f != 'NIFTYBEES.json'])
    print(f"2. Scanning {len(all_files)} liquid NSE stocks across {len(n_dates)} trading sessions...")

    # Load all stock daily data into memory for fast daily simulation
    stock_data = {}
    for f_path in all_files:
        sym = os.path.basename(f_path).replace('.json', '')
        try:
            with open(f_path) as fp: c = json.load(fp)['candles']
            if len(c) < 220: continue
            dates = [x[0][:10] for x in c]
            date_to_idx = {dates[i]: i for i in range(len(dates))}
            closes = np.array([float(x[4]) for x in c])
            highs = np.array([float(x[2]) for x in c])
            lows = np.array([float(x[3]) for x in c])
            opens = np.array([float(x[1]) for x in c])
            vols = np.array([float(x[5]) for x in c])

            ema20 = pd.Series(closes).ewm(span=20).mean().values
            ema50 = pd.Series(closes).ewm(span=50).mean().values
            ema200 = pd.Series(closes).ewm(span=200).mean().values
            vol_sma20 = pd.Series(vols).rolling(20).mean().values

            stock_data[sym] = {
                'dates': dates,
                'date_to_idx': date_to_idx,
                'closes': closes,
                'highs': highs,
                'lows': lows,
                'opens': opens,
                'vols': vols,
                'ema20': ema20,
                'ema50': ema50,
                'ema200': ema200,
                'vol_sma20': vol_sma20
            }
        except:
            pass

    print(f"   Successfully indexed {len(stock_data)} stocks.")

    # Gather breakout signals by date
    signals_by_date = {dt: [] for dt in n_dates}

    for sym, sd in stock_data.items():
        dates = sd['dates']
        closes = sd['closes']
        highs = sd['highs']
        lows = sd['lows']
        vols = sd['vols']
        ema20 = sd['ema20']
        ema50 = sd['ema50']
        ema200 = sd['ema200']
        vol_sma20 = sd['vol_sma20']
        n = len(dates)

        for i in range(85, n - 1):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i-1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.65: continue

            # Stage 2 Ribbon
            if c_now < ema50[i] or ema20[i] < ema50[i] or c_now < ema200[i]: continue
            if c_now > ema200[i] * 1.40: continue

            # RS outperformance
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                rs_val = (s_ret - n_ret) * 100
                if rs_val < 5.0: continue
            else: continue

            # Close in upper 35% of range
            rng = highs[i] - lows[i]
            if rng > 0 and (highs[i] - c_now) / rng > 0.35: continue

            # Base consolidation depth (8% - 30%)
            win = 55
            w_h = highs[max(0, i-win):i]
            w_l = lows[max(0, i-win):i]
            if len(w_h) < win: continue
            ceil = np.max(w_h)
            floor = np.min(w_l)
            depth = (ceil - floor) / ceil
            if depth < 0.08 or depth > 0.30: continue

            if c_now > ceil and closes[i-1] <= ceil * 1.01:
                vol_surge = v_now / avg_v
                score = rs_val * 0.5 + vol_surge * 20.0
                signals_by_date[dt].append({
                    'symbol': sym,
                    'signal_idx': i,
                    'score': score,
                    'pivot': ceil,
                    'floor': floor
                })

    # Sort signals each day by score
    for dt in signals_by_date:
        signals_by_date[dt].sort(key=lambda x: x['score'], reverse=True)

    print("3. Running True Event-Driven Day-by-Day Portfolio Simulation...")
    cash = INITIAL_CAPITAL
    open_positions = [] # List of active positions
    closed_trades = []
    daily_equity_curve = []
    peak_equity = INITIAL_CAPITAL
    max_drawdown_pct = 0.0
    max_drawdown_inr = 0.0

    # Simulate calendar day by day
    for day_idx, current_date in enumerate(n_dates):
        # 1. Update and manage open positions
        surviving_positions = []
        for pos in open_positions:
            sym = pos['symbol']
            sd = stock_data[sym]
            if current_date not in sd['date_to_idx']:
                surviving_positions.append(pos)
                continue

            bar_idx = sd['date_to_idx'][current_date]
            o = sd['opens'][bar_idx]
            h = sd['highs'][bar_idx]
            l = sd['lows'][bar_idx]
            c = sd['closes'][bar_idx]

            pos['bars_held'] += 1
            pos['current_price'] = c
            entry_fric = pos['entry_price_fric']
            cur_stop = pos['stop_loss']
            t1 = pos['t1']
            t2 = pos['t2']

            trade_closed = False
            exit_price = None
            exit_reason = None

            # Day 1 close-only check
            if pos['bars_held'] == 1:
                if c <= cur_stop:
                    trade_closed = True
                    exit_price = c * (1.0 - FRICTION / 2.0)
                    exit_reason = 'DAY1_CLOSE_STOP'
            else:
                # Target 1 (+6.5%) check
                if not pos['t1_hit'] and h >= t1:
                    pos['t1_hit'] = True
                    # Lock stop to breakeven + friction
                    pos['stop_loss'] = max(pos['stop_loss'], entry_fric * 1.0028)
                    cur_stop = pos['stop_loss']

                # Stop loss check
                if l <= cur_stop:
                    trade_closed = True
                    exit_price = cur_stop * (1.0 - FRICTION / 2.0)
                    exit_reason = 'STOP_LOSS' if not pos['t1_hit'] else 'RUNNER_BREAKEVEN'
                elif pos['t1_hit'] and h >= t2:
                    trade_closed = True
                    exit_price = t2 * (1.0 - FRICTION / 2.0)
                    exit_reason = 'TARGET_2_HIT'
                elif pos['bars_held'] >= 25:
                    trade_closed = True
                    exit_price = c * (1.0 - FRICTION / 2.0)
                    exit_reason = 'TIME_EXIT_25D'

            if trade_closed:
                # Calculate PnL
                shares = pos['shares']
                if pos['t1_hit'] and exit_reason != 'TARGET_2_HIT':
                    # Half exited at T1, half at exit_price
                    gross_proceeds = (0.5 * shares * t1) + (0.5 * shares * exit_price)
                else:
                    gross_proceeds = shares * exit_price

                pnl_inr = gross_proceeds - pos['allocated_capital']
                pnl_pct = (pnl_inr / pos['allocated_capital']) * 100

                cash += gross_proceeds
                closed_trades.append({
                    'symbol': sym,
                    'entry_date': pos['entry_date'],
                    'exit_date': current_date,
                    'allocated': pos['allocated_capital'],
                    'proceeds': gross_proceeds,
                    'pnl_inr': pnl_inr,
                    'pnl_pct': pnl_pct,
                    'bars_held': pos['bars_held'],
                    'exit_reason': exit_reason
                })
            else:
                surviving_positions.append(pos)

        open_positions = surviving_positions

        # 2. Check for new entries from previous day's signals
        if day_idx > 0:
            prev_date = n_dates[day_idx - 1]
            day_candidates = signals_by_date.get(prev_date, [])

            # Check open slots
            for cand in day_candidates:
                if len(open_positions) >= MAX_POSITIONS:
                    break # Portfolio full! Real constraint

                sym = cand['symbol']
                # Don't double enter same stock
                if any(p['symbol'] == sym for p in open_positions): continue

                sd = stock_data[sym]
                if current_date not in sd['date_to_idx']: continue
                bar_idx = sd['date_to_idx'][current_date]
                next_open = sd['opens'][bar_idx]
                pivot = cand['pivot']

                # Anti-chasing limit rule
                entry_p = min(next_open, pivot * 1.025)
                entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
                sl_price = max(cand['floor'], entry_p_fric * 0.955)

                # Position size: exactly 20% of CURRENT total equity (or available cash)
                current_total_equity = cash + sum(p['shares'] * p['current_price'] for p in open_positions)
                target_alloc = current_total_equity / MAX_POSITIONS # 1/5th allocation
                actual_alloc = min(cash, target_alloc)

                if actual_alloc < 20000: continue # Insufficient cash to open position

                shares = math.floor(actual_alloc / entry_p_fric)
                if shares <= 0: continue

                invested = shares * entry_p_fric
                cash -= invested

                open_positions.append({
                    'symbol': sym,
                    'entry_date': current_date,
                    'entry_price': entry_p,
                    'entry_price_fric': entry_p_fric,
                    'shares': shares,
                    'allocated_capital': invested,
                    'current_price': entry_p,
                    'stop_loss': sl_price,
                    't1': entry_p_fric * 1.065,
                    't2': entry_p_fric * 1.150,
                    't1_hit': False,
                    'bars_held': 0
                })

        # 3. Mark to market daily equity
        pos_value = sum(p['shares'] * p['current_price'] for p in open_positions)
        total_equity = cash + pos_value
        if total_equity > peak_equity:
            peak_equity = total_equity

        dd_inr = peak_equity - total_equity
        dd_pct = (dd_inr / peak_equity) * 100
        if dd_pct > max_drawdown_pct:
            max_drawdown_pct = dd_pct
            max_drawdown_inr = dd_inr

        daily_equity_curve.append({
            'date': current_date,
            'equity': round(total_equity, 2),
            'cash': round(cash, 2),
            'positions': len(open_positions),
            'drawdown_pct': round(dd_pct, 2)
        })

    # Close any remaining open positions at final close
    final_date = n_dates[-1]
    for pos in open_positions:
        sym = pos['symbol']
        sd = stock_data[sym]
        bar_idx = sd['date_to_idx'].get(final_date, len(sd['closes']) - 1)
        final_p = sd['closes'][bar_idx] * (1.0 - FRICTION / 2.0)
        proceeds = pos['shares'] * final_p
        pnl_inr = proceeds - pos['allocated_capital']
        pnl_pct = (pnl_inr / pos['allocated_capital']) * 100
        cash += proceeds
        closed_trades.append({
            'symbol': sym,
            'entry_date': pos['entry_date'],
            'exit_date': final_date,
            'allocated': pos['allocated_capital'],
            'proceeds': proceeds,
            'pnl_inr': pnl_inr,
            'pnl_pct': pnl_pct,
            'bars_held': pos['bars_held'],
            'exit_reason': 'FINAL_STUDY_CLOSE'
        })

    final_equity = cash
    total_net_return_pct = ((final_equity - INITIAL_CAPITAL) / INITIAL_CAPITAL) * 100
    trading_weeks = len(n_dates) / 5.0 # True calendar trading weeks
    cagr = ((final_equity / INITIAL_CAPITAL) ** (1.0 / (len(n_dates) / 250.0)) - 1.0) * 100

    # Trade statistics
    wins = [t for t in closed_trades if t['pnl_inr'] > 0]
    losses = [t for t in closed_trades if t['pnl_inr'] <= 0]
    win_rate = (len(wins) / len(closed_trades) * 100) if closed_trades else 0
    tot_win_inr = sum(t['pnl_inr'] for t in wins)
    tot_loss_inr = abs(sum(t['pnl_inr'] for t in losses))
    pf = (tot_win_inr / tot_loss_inr) if tot_loss_inr > 0 else 999.0
    avg_win_pct = sum(t['pnl_pct'] for t in wins) / len(wins) if wins else 0
    avg_loss_pct = sum(t['pnl_pct'] for t in losses) / len(losses) if losses else 0
    avg_hold_days = sum(t['bars_held'] for t in closed_trades) / len(closed_trades) if closed_trades else 0
    actual_calls_per_week = len(closed_trades) / trading_weeks

    # Year by year breakdown
    trades_by_year = {}
    for t in closed_trades:
        yr = t['entry_date'][:4]
        if yr not in trades_by_year: trades_by_year[yr] = []
        trades_by_year[yr].append(t)

    yearly_summary = {}
    for yr, trs in sorted(trades_by_year.items()):
        y_wins = [x for x in trs if x['pnl_inr'] > 0]
        y_losses = [x for x in trs if x['pnl_inr'] <= 0]
        y_wr = (len(y_wins) / len(trs) * 100) if trs else 0
        y_pnl = sum(x['pnl_inr'] for x in trs)
        yearly_summary[yr] = {
            'trades': len(trs),
            'win_rate': round(y_wr, 1),
            'net_pnl_inr': round(y_pnl, 2),
            'profit_factor': round(sum(x['pnl_inr'] for x in y_wins) / abs(sum(x['pnl_inr'] for x in y_losses)), 2) if y_losses and sum(x['pnl_inr'] for x in y_losses) != 0 else 999.0
        }

    report = {
        'initial_capital_inr': INITIAL_CAPITAL,
        'final_equity_inr': round(final_equity, 2),
        'net_profit_inr': round(final_equity - INITIAL_CAPITAL, 2),
        'total_account_return_pct': round(total_net_return_pct, 2),
        'annualized_cagr_pct': round(cagr, 2),
        'max_drawdown_pct': round(max_drawdown_pct, 2),
        'max_drawdown_inr': round(max_drawdown_inr, 2),
        'calmar_ratio': round(cagr / max_drawdown_pct, 2) if max_drawdown_pct > 0 else 0,
        'total_trades': len(closed_trades),
        'trading_weeks': round(trading_weeks, 1),
        'actual_calls_per_week': round(actual_calls_per_week, 2),
        'win_rate_pct': round(win_rate, 1),
        'profit_factor': round(pf, 2),
        'avg_winner_pct': round(avg_win_pct, 2),
        'avg_loser_pct': round(avg_loss_pct, 2),
        'avg_holding_days': round(avg_hold_days, 1),
        'max_concurrent_positions': MAX_POSITIONS,
        'yearly_breakdown': yearly_summary
    }

    with open('data/realistic_portfolio_results.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2)

    print("\n" + "="*80)
    print("      REALISTIC EVENT-DRIVEN INSTITUTIONAL PORTFOLIO RESULTS")
    print("      CAPITAL: ₹10,00,000 | MAX 5 POSITIONS (20% EACH) | 0.28% FRICTION")
    print("="*80)
    print(f"Initial Capital           : ₹{INITIAL_CAPITAL:,.2f}")
    print(f"Final Account Equity      : ₹{final_equity:,.2f}")
    print(f"Total Account Return      : +{total_net_return_pct:.2f}% over 3 years")
    print(f"Annualized Return (CAGR)  : +{cagr:.2f}% / year")
    print(f"Max Portfolio Drawdown    : -{max_drawdown_pct:.2f}% (₹{max_drawdown_inr:,.2f})")
    print(f"Calmar Ratio (CAGR/MDD)   : {cagr/max_drawdown_pct:.2f}x")
    print(f"Total Closed Trades       : {len(closed_trades)} across {trading_weeks:.1f} weeks")
    print(f"Actual Call Frequency     : {actual_calls_per_week:.2f} calls/week")
    print(f"Win Rate                  : {win_rate:.1f}%")
    print(f"Profit Factor             : {pf:.2f}")
    print(f"Average Winner            : +{avg_win_pct:.2f}%")
    print(f"Average Loser             : {avg_loss_pct:.2f}%")
    print(f"Average Holding Period    : {avg_hold_days:.1f} days")
    print("\nYear-by-Year Breakdown:")
    for yr, data in sorted(yearly_summary.items()):
        print(f"  {yr}: {data['trades']} trades | WR: {data['win_rate']}% | PF: {data['profit_factor']} | Net PnL: ₹{data['net_pnl_inr']:+,.2f}")
    print("="*80)

if __name__ == '__main__':
    run_portfolio_simulation()
