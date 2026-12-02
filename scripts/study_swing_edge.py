"""
scripts/study_swing_edge.py
Rigorous investigation: Does Swing Trading (Support Bounce vs Resistance Breakout)
with a 7-day+ holding horizon actually give an edge or not?

Testing:
1. NAIVE (No trend / RS filter) vs FILTERED (Weekly / 200 EMA Uptrend + RS vs Nifty)
2. EXIT MODELS:
   - Config A: Fixed 2R Target / 1R Stop (unconstrained exit)
   - Config B: Breakeven at +1R + Target 2R
   - Config C: Breakeven at +1R + Trailing ATR Stop (no ceiling)
   - Config D: Fixed Time Hold (Hold exactly 7 days, 14 days, 21 days)
3. BREAKOUT vs BOUNCE head-to-head.
"""

import os
import sys
import json
import glob
import numpy as np
import pandas as pd

OHLCV_DIR = "data/ohlcv"
FILTERED_FILE = "data/universe_filtered.json"

def load_data():
    with open(FILTERED_FILE, 'r') as f:
        u = json.load(f)
        symbols = [s['symbol'] for s in u.get('stocks', [])]

    # Benchmark: NIFTYBEES or similar ETF proxy
    nifty_candles = None
    for cand in ['NIFTYBEES', 'SETFNIF50', 'NIFTYIETF', 'RELIANCE']:
        p = os.path.join(OHLCV_DIR, f"{cand}.json")
        if os.path.exists(p):
            try:
                with open(p, 'r') as f:
                    nifty_candles = json.load(f).get('candles', [])
                if len(nifty_candles) > 100:
                    bench_sym = cand
                    break
            except:
                pass

    bench_dates = [c[0] for c in nifty_candles] if nifty_candles else []
    bench_closes = np.array([float(c[4]) for c in nifty_candles]) if nifty_candles else np.array([])

    return symbols, bench_dates, bench_closes

def run_investigation():
    symbols, bench_dates, bench_closes = load_data()
    print(f"Loaded {len(symbols)} symbols. Benchmark has {len(bench_dates)} bars.", flush=True)

    trades_list = []
    
    for sym_idx, sym in enumerate(symbols):
        fpath = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(fpath):
            continue

        try:
            with open(fpath, 'r') as f:
                data = json.load(f)
        except:
            continue

        candles = data.get('candles', [])
        if not candles or len(candles) < 220:  # Need 200 bars for warm 200 EMA
            continue

        n = len(candles)
        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        vols = np.array([float(c[5]) for c in candles])

        # Indicators
        # 1. ATR(14)
        tr = np.zeros(n)
        tr[0] = highs[0] - lows[0]
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        # 2. EMAs: EMA 20, EMA 50, EMA 200
        def calc_ema(arr, span):
            res = np.zeros(n)
            k = 2.0 / (span + 1)
            res[0] = arr[0]
            for i in range(1, n):
                res[i] = arr[i] * k + res[i - 1] * (1.0 - k)
            return res

        ema20 = calc_ema(closes, 20)
        ema50 = calc_ema(closes, 50)
        ema200 = calc_ema(closes, 200)

        # 3. Volume SMA 20
        csum = np.cumsum(vols)
        vol_sma20 = np.zeros(n)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0

        # Scan for setups from bar 205 onward (ensuring EMA 200 is warm)
        cooldown = 0
        for i in range(205, n - 35):
            if cooldown > 0:
                cooldown -= 1
                continue

            c = closes[i]
            o = opens[i]
            h = highs[i]
            l = lows[i]
            v = vols[i]
            cur_atr = atr[i]
            rng = h - l

            if cur_atr <= 0 or rng <= 0 or c < 20:
                continue

            vol_mult = v / vol_sma20[i] if vol_sma20[i] > 0 else 1.0
            close_pos = (c - l) / rng
            lower_wick = max(0.0, min(o, c) - l) / rng

            # Trend & Quality Filters:
            # Macro Trend: Close > EMA 50 > EMA 200
            uptrend_macro = (c > ema50[i]) and (ema50[i] > ema200[i])
            uptrend_mid = (c > ema20[i]) and (c > ema50[i])

            # RS vs Benchmark over last 20 bars
            stock_ret20 = (c - closes[i - 20]) / closes[i - 20] if closes[i - 20] > 0 else 0
            # benchmark ret
            dt = dates[i]
            bench_ret20 = 0.0
            if len(bench_dates) > 0:
                b_match = [idx for idx, bd in enumerate(bench_dates) if bd <= dt]
                if b_match:
                    b_idx = b_match[-1]
                    if b_idx >= 20:
                        bench_ret20 = (bench_closes[b_idx] - bench_closes[b_idx - 20]) / bench_closes[b_idx - 20]
            rs_positive = (stock_ret20 >= bench_ret20)

            # Check Resistance Breakout
            prior_20h = highs[i - 20 : i]
            res_20 = np.max(prior_20h)
            touches_res = np.sum(prior_20h >= res_20 - 0.4 * cur_atr)
            is_breakout = (
                (c > res_20 + 0.15 * cur_atr) and
                (close_pos >= 0.65) and
                (vol_mult >= 1.4) and
                (touches_res >= 2) and
                (c <= ema20[i] + 3.0 * cur_atr)
            )

            # Check Support Bounce
            prior_40l = lows[max(0, i - 40) : i]
            sup_40 = np.min(prior_40l)
            touches_sup = np.sum(prior_40l <= sup_40 + 0.5 * cur_atr)
            is_bounce = (
                (l <= sup_40 + 0.6 * cur_atr) and
                (c > sup_40 + 0.15 * cur_atr) and
                (close_pos >= 0.50) and
                (lower_wick >= 0.20 or c > o) and
                (touches_sup >= 2) and
                (vol_mult >= 0.8)
            )

            if not is_breakout and not is_bounce:
                continue

            setup_type = "RESISTANCE_BREAKOUT" if is_breakout else "SUPPORT_BOUNCE"
            
            # Setup Geometry
            if is_breakout:
                stop = max(res_20 - 0.4 * cur_atr, l)
            else:
                stop = sup_40 - 0.35 * cur_atr
            
            risk = c - stop
            risk_pct = (risk / c) * 100
            if risk <= 0 or risk_pct > 8.0:
                continue

            entry = c
            max_forward = min(n - 1, i + 35)

            # Record forward trajectory to test ALL exit configurations without bias
            forward_bars = []
            for k in range(i + 1, max_forward + 1):
                forward_bars.append({
                    'bar': k - i,
                    'date': dates[k],
                    'o': opens[k],
                    'h': highs[k],
                    'l': lows[k],
                    'c': closes[k]
                })

            trades_list.append({
                'symbol': sym,
                'date': dt,
                'setup_type': setup_type,
                'entry': entry,
                'stop': stop,
                'risk': risk,
                'risk_pct': risk_pct,
                'atr': cur_atr,
                'uptrend_macro': uptrend_macro,
                'uptrend_mid': uptrend_mid,
                'rs_positive': rs_positive,
                'vol_mult': vol_mult,
                'forward': forward_bars
            })
            cooldown = 5

    print(f"Total detected setups across universe: {len(trades_list)}", flush=True)

    # Now evaluate under different strategies and filters
    def evaluate_model(trades, filter_fn, exit_fn):
        filtered = [t for t in trades if filter_fn(t)]
        if not filtered:
            return {'n': 0}
        
        results = []
        for t in filtered:
            res = exit_fn(t)
            results.append(res)
            
        n = len(results)
        wins = [r for r in results if r['r_net'] > 0]
        losses = [r for r in results if r['r_net'] <= 0]
        win_rate = (len(wins) / n) * 100
        avg_r = np.mean([r['r_net'] for r in results])
        avg_ret = np.mean([r['ret_pct'] for r in results])
        avg_hold = np.mean([r['hold_days'] for r in results])
        g_win = sum(r['r_net'] for r in wins)
        g_loss = abs(sum(r['r_net'] for r in losses))
        pf = g_win / g_loss if g_loss > 0 else np.nan

        return {
            'n': n,
            'win_rate': round(win_rate, 1),
            'profit_factor': round(pf, 2) if not np.isnan(pf) else None,
            'avg_r': round(float(avg_r), 3),
            'avg_ret_pct': round(float(avg_ret), 2),
            'avg_hold_days': round(float(avg_hold), 1),
            'hold_ge_7d_pct': round((len([r for r in results if r['hold_days'] >= 7]) / n) * 100, 1)
        }

    # Exit logic 1: Unconstrained 2R Target / 1R Stop
    def exit_fixed_2r(t):
        entry = t['entry']
        stop = t['stop']
        risk = t['risk']
        target = entry + 2.0 * risk
        cost_r = 0.05 # ~12-15 bps friction in R terms

        for b in t['forward']:
            if b['l'] <= stop:
                return {'r_net': -1.0 - cost_r, 'ret_pct': ((stop - entry) / entry) * 100, 'hold_days': b['bar'], 'reason': 'SL'}
            if b['h'] >= target:
                return {'r_net': 2.0 - cost_r, 'ret_pct': ((target - entry) / entry) * 100, 'hold_days': b['bar'], 'reason': 'TGT'}
        last_c = t['forward'][-1]['c']
        r_gross = (last_c - entry) / risk
        return {'r_net': r_gross - cost_r, 'ret_pct': ((last_c - entry) / entry) * 100, 'hold_days': len(t['forward']), 'reason': 'TIME'}

    # Exit logic 2: BE @ +1R + Target 2R
    def exit_be_2r(t):
        entry = t['entry']
        stop = t['stop']
        risk = t['risk']
        target = entry + 2.0 * risk
        cost_r = 0.05
        be_armed = False

        for b in t['forward']:
            if not be_armed and (b['h'] - entry) >= 1.0 * risk:
                stop = entry
                be_armed = True
            if b['l'] <= stop:
                r_val = 0.0 if be_armed else -1.0
                return {'r_net': r_val - cost_r, 'ret_pct': ((stop - entry) / entry) * 100, 'hold_days': b['bar'], 'reason': 'BE' if be_armed else 'SL'}
            if b['h'] >= target:
                return {'r_net': 2.0 - cost_r, 'ret_pct': ((target - entry) / entry) * 100, 'hold_days': b['bar'], 'reason': 'TGT'}
        last_c = t['forward'][-1]['c']
        r_gross = (last_c - entry) / risk
        return {'r_net': r_gross - cost_r, 'ret_pct': ((last_c - entry) / entry) * 100, 'hold_days': len(t['forward']), 'reason': 'TIME'}

    # Exit logic 3: Trailing Stop after +1R (1x ATR Trail, lets winners run)
    def exit_trail_atr(t):
        entry = t['entry']
        stop = t['stop']
        risk = t['risk']
        atr = t['atr']
        cost_r = 0.05
        be_armed = False
        highest_h = entry

        for b in t['forward']:
            if b['h'] > highest_h:
                highest_h = b['h']
            if not be_armed and (b['h'] - entry) >= 1.0 * risk:
                stop = entry
                be_armed = True
            if be_armed:
                trail_stop = highest_h - 1.2 * atr
                if trail_stop > stop:
                    stop = trail_stop
            if b['l'] <= stop:
                r_val = (stop - entry) / risk
                return {'r_net': r_val - cost_r, 'ret_pct': ((stop - entry) / entry) * 100, 'hold_days': b['bar'], 'reason': 'TRAIL'}
        last_c = t['forward'][-1]['c']
        r_gross = (last_c - entry) / risk
        return {'r_net': r_gross - cost_r, 'ret_pct': ((last_c - entry) / entry) * 100, 'hold_days': len(t['forward']), 'reason': 'TIME'}

    # Exit logic 4: Fixed Time Hold (Hold 10 days, stop only if hit -1R)
    def exit_fixed_10d(t):
        entry = t['entry']
        stop = t['stop']
        risk = t['risk']
        cost_r = 0.05
        bars = min(10, len(t['forward']))
        for i in range(bars):
            b = t['forward'][i]
            if b['l'] <= stop:
                return {'r_net': -1.0 - cost_r, 'ret_pct': ((stop - entry) / entry) * 100, 'hold_days': b['bar'], 'reason': 'SL'}
        exit_c = t['forward'][bars - 1]['c']
        r_gross = (exit_c - entry) / risk
        return {'r_net': r_gross - cost_r, 'ret_pct': ((exit_c - entry) / entry) * 100, 'hold_days': bars, 'reason': 'HOLD_10D'}

    # Test matrix:
    models = {
        'Fixed 2.0R Target': exit_fixed_2r,
        'BE@1R + 2.0R Target': exit_be_2r,
        'BE@1R + 1.2x ATR Trail': exit_trail_atr,
        'Fixed 10-Day Hold': exit_fixed_10d,
    }

    filters = {
        '1. Raw / Unfiltered (Naive)': lambda t: True,
        '2. Macro Uptrend (C > EMA50 > EMA200)': lambda t: t['uptrend_macro'],
        '3. RS vs Nifty (Outperforming)': lambda t: t['rs_positive'],
        '4. HIGH CONVICTION (Macro Uptrend + RS)': lambda t: t['uptrend_macro'] and t['rs_positive'],
        '5. Resistance Breakout ONLY (High Conviction)': lambda t: t['setup_type'] == 'RESISTANCE_BREAKOUT' and t['uptrend_macro'] and t['rs_positive'],
        '6. Support Bounce ONLY (High Conviction)': lambda t: t['setup_type'] == 'SUPPORT_BOUNCE' and t['uptrend_macro'] and t['rs_positive'],
    }

    summary_table = []
    print("\n========================= MATRIX BACKTEST RESULTS =========================", flush=True)
    for f_name, f_fn in filters.items():
        print(f"\n--- FILTER: {f_name} ---", flush=True)
        for m_name, m_fn in models.items():
            res = evaluate_model(trades_list, f_fn, m_fn)
            if res['n'] > 0:
                print(f"  {m_name:<25} | n={res['n']:<4} | Win: {res['win_rate']:>5.1f}% | PF: {str(res['profit_factor']):>4} | Avg Net R: {res['avg_r']:>+6.3f}R | Avg Ret: {res['avg_ret_pct']:>+5.2f}% | Avg Hold: {res['avg_hold_days']:>4.1f}d | Hold>=7d: {res['hold_ge_7d_pct']}%", flush=True)
                summary_table.append({
                    'filter': f_name,
                    'model': m_name,
                    **res
                })

    with open('data/swing_edge_study.json', 'w') as f:
        json.dump(summary_table, f, indent=2)
    print("\nSaved study results to data/swing_edge_study.json", flush=True)

if __name__ == '__main__':
    run_investigation()
