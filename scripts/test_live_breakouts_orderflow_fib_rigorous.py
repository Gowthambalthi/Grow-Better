"""
scripts/test_live_breakouts_orderflow_fib_rigorous.py

Rigorous evaluation of Pure Breakouts (Cup & Handle + Ascending Triangle)
using real 1-minute intraday order flow (POC, Value Area, Net Delta)
and Fibonacci retracement / extension targets across 955 NSE stocks.

Period: 2025-07-15 to 2026-09-30 (Window with continuous 1-minute tape data)
Friction: 0.28% round-trip Zerodha/NSE delivery friction
"""

import os
import sys
sys.path.append(os.getcwd())
import glob
import json
import math
import numpy as np
import pandas as pd
from datetime import datetime
from concurrent.futures import ProcessPoolExecutor
from strategies.mine.backtest import scan_symbol_version_c, FRICTION

OHLCV_3Y_DIR = "data/ohlcv_3y"
OHLCV_1M_DIR = "data/ohlcv_1m_full"

def compute_poc_and_delta(intraday_bars, target_bins=40):
    """
    Computes Point of Control (POC), 70% Value Area (VAL, VAH),
    and Net Delta / FlowBias directly from 1-minute intraday bars.
    """
    valid_bars = []
    for b in intraday_bars:
        try:
            o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5])
            if v > 0 and h >= l and c > 0:
                valid_bars.append((o, h, l, c, v))
        except:
            continue

    if not valid_bars:
        return None

    lo = min(b[2] for b in valid_bars)
    hi = max(b[1] for b in valid_bars)
    rng = hi - lo
    if rng <= 0:
        ltp = valid_bars[-1][3]
        total_v = sum(b[4] for b in valid_bars)
        return {'poc': ltp, 'val': ltp, 'vah': ltp, 'flow_bias': 0.0, 'net_delta': 0.0, 'total_vol': total_v, 'bars_count': len(valid_bars)}

    bin_size = max(0.05, rng / max(10, min(60, target_bins)))
    n_bins = max(1, int(round(rng / bin_size)) + 1)
    vols = np.zeros(n_bins)
    total_vol = 0.0
    net_delta = 0.0

    for o, h, l, c, v in valid_bars:
        i0 = min(n_bins - 1, max(0, int(round((l - lo) / bin_size))))
        i1 = min(n_bins - 1, max(0, int(round((h - lo) / bin_size))))
        span = i1 - i0 + 1
        per = v / span
        cp = (c - l) / (h - l) if h > l else 0.5
        d = per * (2.0 * cp - 1.0)
        vols[i0 : i1 + 1] += per
        net_delta += d * span
        total_vol += v

    pi = int(np.argmax(vols))
    poc = round(lo + pi * bin_size, 2)

    # 70% Value Area
    li, hii = pi, pi
    acc = vols[pi]
    while acc < 0.70 * total_vol and (li > 0 or hii < n_bins - 1):
        below = vols[li - 1] if li > 0 else -1.0
        above = vols[hii + 1] if hii < n_bins - 1 else -1.0
        if above >= below:
            hii += 1
            acc += above
        else:
            li -= 1
            acc += below

    val = round(lo + li * bin_size, 2)
    vah = round(lo + hii * bin_size, 2)
    flow_bias = round(net_delta / total_vol, 3) if total_vol > 0 else 0.0

    return {
        'poc': poc,
        'val': val,
        'vah': vah,
        'net_delta': round(net_delta, 1),
        'total_vol': round(total_vol, 1),
        'flow_bias': flow_bias,
        'bars_count': len(valid_bars)
    }

def get_fibonacci_info(daily_candles, entry_date):
    """
    Finds the base swing high, swing low, and calculates retracement & extension targets.
    """
    dates = [c[0] for c in daily_candles]
    try:
        e_idx = dates.index(entry_date)
    except:
        return None
    b_idx = e_idx - 1 # breakout day

    highs = np.array([float(c[2]) for c in daily_candles])
    lows = np.array([float(c[3]) for c in daily_candles])
    closes = np.array([float(c[4]) for c in daily_candles])

    # Base lookback (40 to 60 bars)
    base_lookback = min(60, b_idx)
    base_h = np.max(highs[b_idx - base_lookback : b_idx])
    base_l = np.min(lows[b_idx - base_lookback : b_idx])
    base_depth = base_h - base_l

    # Prior impulse leg (prior 60 bars before the base)
    impulse_start = max(0, b_idx - base_lookback - 60)
    impulse_h = np.max(highs[impulse_start : b_idx - base_lookback + 1]) if b_idx - base_lookback > impulse_start else base_h
    impulse_l = np.min(lows[impulse_start : b_idx - base_lookback + 1]) if b_idx - base_lookback > impulse_start else base_l
    impulse_range = impulse_h - impulse_l

    retrace = (impulse_h - base_l) / impulse_range if impulse_range > 0 else 0.5

    # Fib Extension Targets
    fib_1272 = base_h + 1.272 * base_depth
    fib_1618 = base_h + 1.618 * base_depth

    return {
        'breakout_date': dates[b_idx],
        'breakout_close': closes[b_idx],
        'base_h': base_h,
        'base_l': base_l,
        'retrace': round(float(retrace), 3),
        'fib_1272': round(float(fib_1272), 2),
        'fib_1618': round(float(fib_1618), 2)
    }

def process_symbol_live(sym):
    p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
    p_1m = f"{OHLCV_1M_DIR}/{sym}.json"
    if not (os.path.exists(p_3y) and os.path.exists(p_1m)):
        return []

    try:
        with open(p_3y) as f: c_3y = json.load(f)['candles']
    except:
        return []

    signals = scan_symbol_version_c(p_3y)
    # Filter for signals within the live intraday tape window
    live_sigs = [s for s in signals if s['entry_date'] >= '2025-07-15']
    if not live_sigs:
        return []

    # Load 1m intraday data
    try:
        with open(p_1m) as f: c_1m = json.load(f)['candles']
    except:
        return []

    # Index 1m data by date string
    bars_by_date = {}
    for b in c_1m:
        d_str = b[0][:10]
        if d_str not in bars_by_date:
            bars_by_date[d_str] = []
        bars_by_date[d_str].append(b)

    enriched_trades = []
    for s in live_sigs:
        entry_date = s['entry_date']
        fib = get_fibonacci_info(c_3y, entry_date)
        if not fib:
            continue

        b_date = fib['breakout_date']
        day_1m = bars_by_date.get(b_date, [])
        of = compute_poc_and_delta(day_1m) if len(day_1m) >= 50 else None

        enriched_trades.append({
            'sym': sym,
            'pattern': s['pattern'],
            'entry_date': s['entry_date'],
            'entry_price': s['entry_price'],
            'stop_price': s['stop_price'],
            'exit_date': s['exit_date'],
            'exit_price': s['exit_price'],
            'pnl_pct': s['pnl_pct'],
            'win': s['win'],
            'exit_reason': s['exit_reason'],
            'bars_held': s['bars_held'],
            'breakout_date': b_date,
            'breakout_close': fib['breakout_close'],
            'fib': fib,
            'orderflow': of
        })

    return enriched_trades

def simulate_with_dynamic_fib_targets(trade, daily_candles):
    """
    Simulates what happens if we replace static targets (+6.5%, +16.0%)
    with Fibonacci dynamic extensions: T1 = Fib 1.272, T2 = Fib 1.618.
    """
    dates = [c[0] for c in daily_candles]
    try:
        e_idx = dates.index(trade['entry_date'])
    except:
        return trade['pnl_pct'], trade['win'], trade['exit_reason']

    n = len(daily_candles)
    entry_p = trade['entry_price']
    entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
    cur_stop = trade['stop_price']

    # Fib Targets
    fib = trade['fib']
    # Floor T1 at +4.5% to avoid friction drag on microscopic bases
    t1 = max(entry_p_fric * 1.045, fib['fib_1272'])
    t2 = max(t1 * 1.05, fib['fib_1618'])

    highs = [float(c[2]) for c in daily_candles]
    lows = [float(c[3]) for c in daily_candles]
    closes = [float(c[4]) for c in daily_candles]
    opens = [float(c[1]) for c in daily_candles]

    t1_hit = False
    trade_pnl = None
    exit_reason = None

    for k in range(e_idx, min(e_idx + 25, n)):
        o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

        if k == e_idx:
            if l_k <= cur_stop:
                exit_p_actual = min(cur_stop, c_k)
                exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                exit_reason = 'DAY1_STOP'
                break
            continue

        if o_k < cur_stop:
            exit_p = o_k * (1.0 - FRICTION / 2.0)
            trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
            exit_reason = 'GAP_DOWN_STOP'
            break

        if not t1_hit and h_k >= t1:
            t1_hit = True
            cur_stop = max(cur_stop, entry_p_fric * 1.0028)

        if l_k <= cur_stop:
            exit_p = cur_stop * (1.0 - FRICTION / 2.0)
            if t1_hit:
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
            else:
                trade_pnl = (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'NORMAL_STOP'
            break

        if t1_hit:
            look_start = max(0, k - 3)
            prior_lows = lows[look_start:k]
            if prior_lows:
                trail_l = min(prior_lows)
                if trail_l > cur_stop:
                    cur_stop = trail_l

        if h_k >= t2:
            exit_p = t2 * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
            exit_reason = 'TARGET_2_FIB'
            break

    if trade_pnl is None:
        last_k = min(e_idx + 24, n - 1)
        exit_p = closes[last_k] * (1.0 - FRICTION / 2.0)
        if t1_hit:
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
        else:
            trade_pnl = (exit_p - entry_p_fric)/entry_p_fric
        exit_reason = 'TIME_EXIT'

    pnl_pct = round(trade_pnl * 100.0, 2)
    win = bool(pnl_pct > 0)
    return pnl_pct, win, exit_reason

def print_suite_metrics(title, trades_list):
    if not trades_list:
        print(f"\n{title}: No trades.")
        return

    n = len(trades_list)
    wins = [t for t in trades_list if t['win']]
    losses = [t for t in trades_list if not t['win']]
    wr = len(wins) / n * 100.0

    tot_g = sum(t['pnl_pct'] for t in wins)
    tot_l = abs(sum(t['pnl_pct'] for t in losses))
    pf = tot_g / tot_l if tot_l > 0 else 999.0

    avg_w = tot_g / len(wins) if wins else 0.0
    avg_l = tot_l / len(losses) if losses else 0.0
    payoff = avg_w / avg_l if avg_l > 0 else 0.0

    # Drawdown & Cumulative Return
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for t in trades_list:
        equity *= (1.0 + t['pnl_pct'] / 100.0)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak
        if dd > max_dd:
            max_dd = dd

    cum_ret = (equity - 1.0) * 100.0

    print(f"\n{'='*75}")
    print(f" {title}")
    print(f"{'='*75}")
    print(f"Trades Count       : {n}")
    print(f"Win Rate           : {wr:.2f}% ({len(wins)} Wins / {len(losses)} Losses)")
    print(f"Profit Factor (PF) : {pf:.2f}")
    print(f"Avg Win / Avg Loss : +{avg_w:.2f}% / -{avg_l:.2f}% (Payoff: {payoff:.2f})")
    print(f"Max Drawdown       : {max_dd * 100.0:.2f}%")
    print(f"Cumulative Return  : {cum_ret:+.2f}%")

def main():
    print("=" * 115)
    print("  RIGOROUS LIVE INTRADAY TAPE STUDY: PURE BREAKOUTS + ORDER FLOW (POC/DELTA) + FIBONACCI  ")
    print("=" * 115, flush=True)

    with open('data/universe_filtered.json') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    print(f"Processing universe stocks across live 1-minute intraday tape...")
    all_enriched = []

    # Run in parallel
    for sym in symbols:
        res = process_symbol_live(sym)
        if res:
            all_enriched.extend(res)

    print(f"\nTotal Pure Breakout Signals Generated with Tape Data: {len(all_enriched)}")

    # Load daily candles map for fib target simulation
    daily_map = {}
    for s in all_enriched:
        sym = s['sym']
        if sym not in daily_map:
            with open(f"{OHLCV_3Y_DIR}/{sym}.json") as f:
                daily_map[sym] = json.load(f)['candles']

    # 1. Baseline
    suite_1 = all_enriched

    # 2. Order Flow POC Gate (Close >= POC and flow_bias > 0)
    # When 1m tape exists, we strictly enforce it
    suite_2 = []
    for t in all_enriched:
        of = t['orderflow']
        if of is not None:
            if t['breakout_close'] >= of['poc'] and of['flow_bias'] > 0.0:
                suite_2.append(t)
        else:
            # If intraday tape missing for that day, skip or keep
            pass

    # 3. Fibonacci Retracement Gate (Golden Ratio 0.382 <= retrace <= 0.618)
    suite_3 = [t for t in all_enriched if 0.382 <= t['fib']['retrace'] <= 0.618]

    # 4. Pure Breakouts + Dynamic Fibonacci Targets (Fib 1.272x & Fib 1.618x)
    suite_4 = []
    for t in all_enriched:
        c_daily = daily_map[t['sym']]
        new_pnl, new_win, new_exit = simulate_with_dynamic_fib_targets(t, c_daily)
        t_copy = dict(t)
        t_copy['pnl_pct'] = new_pnl
        t_copy['win'] = new_win
        t_copy['exit_reason'] = new_exit
        suite_4.append(t_copy)

    # 5. Full Institutional Confluence (Order Flow Gate + Fib Retrace + Dynamic Fib Targets)
    suite_5 = []
    for t in suite_2:
        if 0.382 <= t['fib']['retrace'] <= 0.618:
            c_daily = daily_map[t['sym']]
            new_pnl, new_win, new_exit = simulate_with_dynamic_fib_targets(t, c_daily)
            t_copy = dict(t)
            t_copy['pnl_pct'] = new_pnl
            t_copy['win'] = new_win
            t_copy['exit_reason'] = new_exit
            suite_5.append(t_copy)

    print_suite_metrics("1. BASELINE PURE BREAKOUTS (Fixed 6.5% / 16.0% Targets)", suite_1)
    print_suite_metrics("2. PURE BREAKOUTS + ORDER FLOW GATE (Close >= POC & Delta > 0)", suite_2)
    print_suite_metrics("3. PURE BREAKOUTS + FIB RETRACEMENT (0.382 <= Retrace <= 0.618)", suite_3)
    print_suite_metrics("4. PURE BREAKOUTS + DYNAMIC FIB EXTENSION TARGETS (1.272x & 1.618x)", suite_4)
    print_suite_metrics("5. INSTITUTIONAL MASTER (Order Flow POC/Delta + Fib Retrace + Fib Targets)", suite_5)

    # Export to JSON
    out_data = {
        'timestamp': datetime.now().isoformat(),
        'total_tape_signals': len(all_enriched),
        'results_summary': {
            'baseline': {'count': len(suite_1)},
            'orderflow_gate': {'count': len(suite_2)},
            'fib_retrace': {'count': len(suite_3)},
            'dynamic_fib_targets': {'count': len(suite_4)},
            'institutional_master': {'count': len(suite_5)}
        }
    }
    with open('data/live_orderflow_fib_rigorous_results.json', 'w') as f:
        json.dump(out_data, f, indent=2)

if __name__ == '__main__':
    main()
