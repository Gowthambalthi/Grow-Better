import os, glob, json, math, time, sys
sys.path.insert(0, os.path.abspath('.'))
import numpy as np
import pandas as pd
from strategies.mine.config import CONFIG

OHLCV_DIR = CONFIG["OHLCV_DIR"]
NIFTY_PATH = CONFIG["NIFTY_PATH"]

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

from strategies.mine.patterns import detect_cup_and_handle, detect_ascending_triangle, detect_multi_month_base
from scripts.optimize_profitability import load_all_candles, precompute_signals

data = load_all_candles()
signals = precompute_signals(data)

def simulate_with_options(d, sig, lock_gain_pct, t1_pct, t2_pct, max_hold, trail_mode):
    dates, opens, highs, lows, closes = d['dates'], d['opens'], d['highs'], d['lows'], d['closes']
    i = sig['idx']
    n = len(dates)
    if i + 1 >= n: return None

    cur_c = sig['close']
    stop_price = sig['tight_stop']
    risk_pct = (cur_c - stop_price) / cur_c * 100.0
    if risk_pct < 1.8 or risk_pct > 5.5: return None

    next_o = opens[i + 1]
    if next_o > sig['pivot'] * 1.03: return None
    entry_p = next_o
    fric_half = 0.0028 / 2.0
    entry_fric = entry_p * (1.0 + fric_half)

    t1_p = entry_fric * (1.0 + t1_pct / 100.0)
    t2_p = entry_fric * (1.0 + t2_pct / 100.0)
    t1_hit = False
    cur_s = stop_price

    pnl = None
    exit_d = None

    for k in range(i + 1, min(i + 1 + max_hold, n)):
        o, h, l, c = opens[k], highs[k], lows[k], closes[k]

        if k == i + 1:
            if l <= cur_s:
                exit_p = min(cur_s, c)
                pnl = (exit_p * (1.0 - fric_half) - entry_fric) / entry_fric
                exit_d = dates[k]
                break
            continue

        if o < cur_s:
            exit_p = o
            pnl = (exit_p * (1.0 - fric_half) - entry_fric) / entry_fric
            exit_d = dates[k]
            break

        if not t1_hit and h >= t1_p:
            t1_hit = True
            # When T1 is hit, lock in lock_gain_pct
            cur_s = max(cur_s, entry_fric * (1.0 + lock_gain_pct / 100.0))

        if l <= cur_s:
            exit_p = cur_s
            exit_net = exit_p * (1.0 - fric_half)
            if t1_hit:
                pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                      0.5 * ((exit_net - entry_fric) / entry_fric)
            else:
                pnl = (exit_net - entry_fric) / entry_fric
            exit_d = dates[k]
            break

        if t1_hit and k >= i + 4:
            if trail_mode == '3day_low':
                trail = min(lows[k-3:k])
            elif trail_mode == '5day_low':
                trail = min(lows[k-5:k])
            if trail > cur_s: cur_s = trail
            if h >= t2_p:
                pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                      0.5 * ((t2_p * (1.0 - fric_half) - entry_fric) / entry_fric)
                exit_d = dates[k]
                break

    if pnl is None:
        last_k = min(i + max_hold, n - 1)
        exit_p = closes[last_k]
        exit_net = exit_p * (1.0 - fric_half)
        if t1_hit:
            pnl = 0.5 * ((t1_p * (1.0 - fric_half) - entry_fric) / entry_fric) + \
                  0.5 * ((exit_net - entry_fric) / entry_fric)
        else:
            pnl = (exit_net - entry_fric) / entry_fric
        exit_d = dates[last_k]

    return {
        'sym': sig['sym'], 'entry_date': dates[i + 1], 'exit_date': exit_d,
        'pnl_pct': pnl * 100.0, 'win': pnl > 0
    }

print("\n" + "=" * 115)
print("TESTING TRAILING LOCK-IN PROFITABILITY:")
print("=" * 115)
for lock in [0.28, 2.5, 4.0, 5.0]:
    for trail in ['3day_low', '5day_low']:
        trades = []
        for s in signals:
            tr = simulate_with_options(data[s['sym']], s, lock, 11.0, 22.0, 30, trail)
            if tr: trades.append(tr)
        trades.sort(key=lambda x: x['entry_date'])

        active = []
        portfolio = []
        for t in trades:
            active = [p for p in active if p['exit_date'] > t['entry_date']]
            if len(active) < 20:
                active.append(t)
                portfolio.append(t)

        tot = len(portfolio)
        wins = [t for t in portfolio if t['win']]
        losses = [t for t in portfolio if not t['win']]
        wr = len(wins) / tot * 100.0 if tot else 0
        pnls = [t['pnl_pct'] for t in portfolio]
        gg = sum(p for p in pnls if p > 0)
        gl = abs(sum(p for p in pnls if p < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        aw = np.mean([p for p in pnls if p > 0]) if wins else 0
        al = np.mean([p for p in pnls if p < 0]) if losses else 0
        exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))
        print(f"Lock: +{lock:4.2f}% | Trail: {trail:<8} | Trades: {tot:3d} | WR: {wr:5.1f}% | PF: {pf:4.2f} | AvgWin: +{aw:5.2f}% | AvgLoss: {al:5.2f}% | Payoff: {abs(aw/al):4.2f}x | NetPnL: {sum(pnls):+6.1f}%")
