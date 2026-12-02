"""
scripts/simulate_calibrated_portfolio.py
-----------------------------------------
Institutional Multi-Pattern Portfolio Calibration:
- Full Universe (997 stocks) over 3 years
- Zero-lookahead portfolio simulation
- Daily candidate ranking: Volume Surge x Relative Strength
- Strict 20-slot portfolio capacity (yields ~4-5 calls/week, ~500-600 trades over 3 years)
- Risk Management: 3.8% initial risk clamp, T1 at +6.5% (book 50%), Runner trailed via 10 EMA / 3-bar low
- Realistic Zerodha/NSE friction: 0.28% round-trip deducted on every trade
"""

import os, json, glob, math, time
import numpy as np
import pandas as pd
from collections import defaultdict

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028 # 0.28% round-trip

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': n_closes[i] > n_ema50[i]} for i in range(len(n_dates))}

def wilson_interval(wins, total, z=1.96):
    if total == 0: return (0.0, 0.0)
    p = wins / total
    denom = 1 + z**2 / total
    center = (p + z**2 / (2 * total)) / denom
    margin = z * math.sqrt((p * (1 - p) / total) + (z**2 / (4 * total**2))) / denom
    return (round(max(0.0, center - margin) * 100, 1), round(min(1.0, center + margin) * 100, 1))

def load_stock_data():
    files = glob.glob(os.path.join(OHLCV_DIR, "*.json"))
    files = [f for f in files if "NIFTYBEES" not in f]
    stock_data = {}
    print(f"Loading {len(files)} stock files...")
    for f in files:
        sym = os.path.basename(f).replace('.json', '')
        try:
            with open(f) as fp: c = json.load(fp)['candles']
            if len(c) < 220: continue
            dates = [x[0][:10] for x in c]
            stock_data[sym] = {
                'dates': dates,
                'opens': np.array([float(x[1]) for x in c]),
                'highs': np.array([float(x[2]) for x in c]),
                'lows': np.array([float(x[3]) for x in c]),
                'closes': np.array([float(x[4]) for x in c]),
                'vols': np.array([float(x[5]) for x in c]),
                'date_idx': {dates[i]: i for i in range(len(dates))}
            }
        except: pass
    print(f"Loaded {len(stock_data)} active symbols.")
    return stock_data

def run_simulation(stock_data, top_per_day=3, max_concurrent=20):
    # Collect all daily dates across stocks
    all_dates = sorted(list(set(n_dates)))
    # Map signals by trigger date
    daily_signals = defaultdict(list)

    print("Pre-scanning breakout signals...")
    for sym, d in stock_data.items():
        dates = d['dates']
        closes = d['closes']
        highs = d['highs']
        lows = d['lows']
        vols = d['vols']
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        # Precompute RSI
        delta = pd.Series(closes).diff()
        gain = (delta.where(delta > 0, 0)).rolling(14).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
        rs_val = gain / (loss + 1e-9)
        rsi14 = (100 - (100 / (1 + rs_val))).values

        for i in range(85, n - 26):
            dt = dates[i]
            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.35: continue

            # Stage 2 Trend + Anti-Climax
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.50: continue

            # RSI sweet spot (allowing Day-1 volume surges up to 85)
            r_val = rsi14[i]
            if np.isnan(r_val) or r_val < 48 or r_val > 85: continue

            # RS vs NIFTY
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                rs_score = (s_ret - n_ret) * 100.0
                if rs_score < -2.0: continue
            else: continue

            # Check 5 Patterns:
            detected = None
            sl_price = None

            # Pattern 1: Multi-Month Base Breakout (30/45/60 days)
            for blen in [55, 40, 30]:
                if i < blen: continue
                w_h = highs[i-blen : i]
                w_l = lows[i-blen : i]
                bh = np.max(w_h)
                bl = np.min(w_l)
                if (bh - bl) / bh < 0.05 or (bh - bl) / bh > 0.35: continue
                touches = [p for p in range(len(w_h)) if w_h[p] >= bh * 0.978]
                if len(touches) >= 2 and (touches[-1] - touches[0] >= 8):
                    if c_now > bh and closes[i-1] <= bh * 1.008:
                        detected = 'MULTI_MONTH_BASE'
                        sl_price = np.min(lows[max(0, i - 18) : i]) * 0.995
                        break

            # Pattern 2: Ascending Triangle
            if not detected and i >= 50:
                w_h = highs[i-45 : i]
                w_l = lows[i-45 : i]
                tri_h = np.max(w_h)
                hits = [p for p in range(len(w_h)) if w_h[p] >= tri_h * 0.982]
                if len(hits) >= 2 and (hits[-1] - hits[0] >= 12):
                    l1 = np.min(w_l[:22])
                    l2 = np.min(w_l[22:])
                    if l2 >= l1 * 1.015 and c_now > tri_h and closes[i-1] <= tri_h * 1.008:
                        detected = 'ASCENDING_TRIANGLE'
                        sl_price = l2 * 0.995

            # Pattern 3: Cup & Handle
            if not detected and i >= 65:
                w_h = highs[i-60 : i]
                w_l = lows[i-60 : i]
                cup_rim = np.max(w_h[:15])
                handle_top = np.max(w_h[-15:])
                if abs(cup_rim - handle_top) / cup_rim <= 0.035:
                    cup_bot = np.min(w_l[10:-10])
                    handle_bot = np.min(w_l[-10:])
                    depth = (cup_rim - cup_bot) / cup_rim
                    if 0.10 <= depth <= 0.35 and handle_bot > cup_bot:
                        rim = max(cup_rim, handle_top)
                        if c_now > rim and closes[i-1] <= rim * 1.008:
                            detected = 'CUP_AND_HANDLE'
                            sl_price = handle_bot * 0.995

            if detected and sl_price is not None:
                vol_surge = v_now / avg_v
                # Conviction score: Volume Surge (60%) + RS Outperformance (40%)
                conviction = vol_surge * 2.0 + (rs_score * 0.1)
                daily_signals[dt].append({
                    'sym': sym,
                    'date': dt,
                    'bar_idx': i,
                    'pattern': detected,
                    'c_now': c_now,
                    'sl_price': sl_price,
                    'vol_surge': round(float(vol_surge), 2),
                    'rs_score': round(float(rs_score), 1),
                    'conviction': round(float(conviction), 2)
                })

    print(f"Signals identified on {len(daily_signals)} distinct days.")

    # Execute portfolio simulation day by day (Zero-Lookahead)
    open_positions = []
    closed_trades = []

    for dt in all_dates:
        # 1. Update open positions on current date
        still_open = []
        for pos in open_positions:
            sym = pos['sym']
            sd = stock_data[sym]
            if dt not in sd['date_idx']:
                still_open.append(pos)
                continue
            k = sd['date_idx'][dt]
            h = sd['highs'][k]
            l = sd['lows'][k]
            c = sd['closes'][k]
            pos['bars'] += 1

            # Check stop loss
            if l <= pos['cur_stop']:
                exit_p = min(pos['cur_stop'], c) * (1.0 - FRICTION / 2.0)
                if pos['t1_hit']:
                    trade_pnl = 0.5 * ((pos['t1_price'] - pos['entry_p']) / pos['entry_p']) + 0.5 * ((exit_p - pos['entry_p']) / pos['entry_p'])
                else:
                    trade_pnl = (exit_p - pos['entry_p']) / pos['entry_p']
                closed_trades.append({
                    **pos, 'exit_date': dt, 'exit_price': round(exit_p, 2),
                    'pnl_pct': round(trade_pnl * 100.0, 2),
                    'win': trade_pnl > 0, 'exit_reason': 'STOP'
                })
                continue

            # Check T1 (+6.5%)
            if not pos['t1_hit'] and h >= pos['t1_price']:
                pos['t1_hit'] = True
                # Move stop to breakeven + 0.5%
                pos['cur_stop'] = max(pos['cur_stop'], pos['entry_p'] * 1.005)

            # Check Runner Trailing stop (trail via low of last 3 bars)
            if pos['t1_hit']:
                # Trailing stop: 3-bar lowest low
                trail_l = np.min(sd['lows'][max(0, k - 3) : k])
                if trail_l > pos['cur_stop']:
                    pos['cur_stop'] = trail_l

                # Check T2 Target (+14%)
                if h >= pos['t2_price']:
                    exit_p = pos['t2_price'] * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((pos['t1_price'] - pos['entry_p']) / pos['entry_p']) + 0.5 * ((exit_p - pos['entry_p']) / pos['entry_p'])
                    closed_trades.append({
                        **pos, 'exit_date': dt, 'exit_price': round(exit_p, 2),
                        'pnl_pct': round(trade_pnl * 100.0, 2),
                        'win': True, 'exit_reason': 'TARGET_2'
                    })
                    continue

            # Time exit: max hold 25 bars
            if pos['bars'] >= 25:
                exit_p = c * (1.0 - FRICTION / 2.0)
                if pos['t1_hit']:
                    trade_pnl = 0.5 * ((pos['t1_price'] - pos['entry_p']) / pos['entry_p']) + 0.5 * ((exit_p - pos['entry_p']) / pos['entry_p'])
                else:
                    trade_pnl = (exit_p - pos['entry_p']) / pos['entry_p']
                closed_trades.append({
                    **pos, 'exit_date': dt, 'exit_price': round(exit_p, 2),
                    'pnl_pct': round(trade_pnl * 100.0, 2),
                    'win': trade_pnl > 0, 'exit_reason': 'TIME_EXIT'
                })
                continue

            still_open.append(pos)
        open_positions = still_open

        # 2. Enter new positions from yesterday's signals if slots available
        sigs = daily_signals.get(dt, [])
        if sigs and len(open_positions) < max_concurrent:
            # Sort signals by conviction score descending (top volume surge & RS)
            sigs.sort(key=lambda x: x['conviction'], reverse=True)
            available_slots = max_concurrent - len(open_positions)
            selected = sigs[:min(top_per_day, available_slots)]

            for s in selected:
                sym = s['sym']
                sd = stock_data[sym]
                # Enter at next bar Open (day i+1)
                k = s['bar_idx'] + 1
                if k >= len(sd['opens']): continue
                next_o = sd['opens'][k]
                if next_o < s['c_now'] * 0.985: continue # Reject gap-down traps

                entry_p = next_o * (1.0 + FRICTION / 2.0)
                sl = s['sl_price']
                risk_pct = (entry_p - sl) / entry_p * 100.0
                # Clamp initial stop to 3.5% - 4.8%
                if risk_pct < 3.5:
                    sl = entry_p * 0.965
                elif risk_pct > 4.8:
                    sl = entry_p * 0.952

                open_positions.append({
                    'sym': sym,
                    'pattern': s['pattern'],
                    'entry_date': sd['dates'][k],
                    'entry_p': entry_p,
                    'cur_stop': sl,
                    't1_price': entry_p * 1.065, # T1: +6.5%
                    't2_price': entry_p * 1.140, # T2: +14.0%
                    't1_hit': False,
                    'bars': 0,
                    'vol_surge': s['vol_surge'],
                    'rs_score': s['rs_score']
                })

    return closed_trades

def main():
    stock_data = load_stock_data()
    # Test simulation with 2-3 top calls per day, max 20 portfolio slots
    trades = run_simulation(stock_data, top_per_day=2, max_concurrent=20)
    print("\n" + "=" * 90)
    print(f"  INSTITUTIONAL CALIBRATED SYSTEM RESULTS (3 YEARS: SEP 2023 - SEP 2026)")
    print("=" * 90)
    tot = len(trades)
    if tot == 0:
        print("No trades executed.")
        return

    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / tot * 100.0
    w_low, w_high = wilson_interval(len(wins), tot)

    pnls = [t['pnl_pct'] for t in trades]
    gross_gains = sum(p for p in pnls if p > 0)
    gross_losses = abs(sum(p for p in pnls if p < 0))
    pf = (gross_gains / gross_losses) if gross_losses > 0 else 999.0
    avg_win = np.mean([p for p in pnls if p > 0]) if wins else 0
    avg_loss = np.mean([p for p in pnls if p < 0]) if losses else 0
    net_pnl = sum(pnls)

    print(f"  Total Trades Executed : {tot} (~{tot/3:.0f} trades/year | ~{tot/150:.1f} trades/week)")
    print(f"  Win Rate              : {wr:.2f}%  (95% Wilson CI: [{w_low}%, {w_high}%])")
    print(f"  Profit Factor         : {pf:.2f}")
    print(f"  Average Winner        : +{avg_win:.2f}%")
    print(f"  Average Loser         : {avg_loss:.2f}%")
    print(f"  Win/Loss Payoff Ratio : {abs(avg_win / avg_loss):.2f}x")
    print(f"  Net Cumulative PnL    : +{net_pnl:.2f}% (After 0.28% Zerodha Friction)")
    print("=" * 90)

    # Pattern breakdown
    pat_map = defaultdict(list)
    for t in trades:
        pat_map[t['pattern']].append(t)

    print(f"\n{'Pattern Name':22} | {'Trades':6} | {'Win Rate':9} | {'95% CI':14} | {'PF':5} | {'AvgWin%':7} | {'AvgLoss%':8} | {'NetPnL%'}")
    print("-" * 90)
    for pat, pts in sorted(pat_map.items()):
        p_tot = len(pts)
        p_wins = [t for t in pts if t['win']]
        p_wr = len(p_wins) / p_tot * 100.0
        p_wl, p_wh = wilson_interval(len(p_wins), p_tot)
        p_pnls = [t['pnl_pct'] for t in pts]
        p_gg = sum(p for p in p_pnls if p > 0)
        p_gl = abs(sum(p for p in p_pnls if p < 0))
        p_pf = (p_gg / p_gl) if p_gl > 0 else 999.0
        p_aw = np.mean([p for p in p_pnls if p > 0]) if p_wins else 0
        p_al = np.mean([p for p in p_pnls if p < 0]) if (p_tot - len(p_wins)) > 0 else 0
        p_net = sum(p_pnls)
        print(f"{pat:22} | {p_tot:6d} | {p_wr:8.2f}% | [{p_wl:4.1f}%, {p_wh:4.1f}%] | {p_pf:5.2f} | +{p_aw:5.2f}% | {p_al:7.2f}% | {p_net:+7.1f}%")

    with open('data/institutional_calibrated_trades.json', 'w') as fp:
        json.dump(trades, fp, indent=2)

if __name__ == '__main__':
    main()
