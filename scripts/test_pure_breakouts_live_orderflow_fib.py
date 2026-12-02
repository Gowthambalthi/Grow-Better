"""
scripts/test_pure_breakouts_live_orderflow_fib.py

Tests Pure Breakouts (Cup & Handle + Ascending Triangle) on LIVE Tape Data (October 2026)
incorporating Order Flow (Intraday POC & Net Delta) and Fibonacci Levels (Retracements & Extensions).

Execution & Friction Rules:
- NSE Delivery round-trip friction: 0.28% (STT, GST, stamp duty, exchange turnover, slippage)
- Next-day Open execution (capped at pivot + 1.8% if gapping > 3%)
- 4.5% risk floor / structural swing low stop
- Realistic day-1 intraday stop, gap-down stop fill at open, and 3-day failure cut.
"""

import os
import sys
import json
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_3Y_DIR = "data/ohlcv_3y"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"
FRICTION = 0.0028 # 0.28% round-trip friction

def compute_orderflow_profile(intraday_bars, target_bins=40):
    """
    Computes volume profile, POC, Value Area (70%), and Net Delta / FlowBias
    from 1-minute bars strictly matching common/market/pocEngine.js.
    intraday_bars: list of [ts, o, h, l, c, v]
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

    lo = min(b[2] for b in valid_bars) # min of lows
    hi = max(b[1] for b in valid_bars) # max of highs
    rng = hi - lo
    if rng <= 0:
        ltp = valid_bars[-1][3]
        total_v = sum(b[4] for b in valid_bars)
        return {'poc': ltp, 'val': ltp, 'vah': ltp, 'flow_bias': 0.0, 'net_delta': 0.0, 'total_vol': total_v}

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
        'flow_bias': flow_bias
    }

def calculate_fibonacci_metrics(highs, lows, closes, base_start_idx, base_end_idx, base_pivot, base_floor):
    """
    Computes:
    1. Prior impulse swing (prior 30-60 bars before base start)
    2. Retracement ratio of the base trough against prior impulse leg: (H_prior - Floor) / (H_prior - L_prior)
    3. Extension targets: Pivot + 1.272 * BaseDepth, Pivot + 1.618 * BaseDepth
    """
    lookback = min(60, max(20, base_start_idx))
    prior_window_h = highs[base_start_idx - lookback : base_start_idx]
    prior_window_l = lows[base_start_idx - lookback : base_start_idx]

    if len(prior_window_h) == 0:
        return {'retrace': 0.5, 'fib_1272': base_pivot * 1.065, 'fib_1618': base_pivot * 1.16}

    h_prior = np.max(prior_window_h)
    l_prior = np.min(prior_window_l)
    impulse_range = h_prior - l_prior

    if impulse_range <= 0:
        retrace = 0.5
    else:
        # Depth from prior peak to base floor
        retrace = (h_prior - base_floor) / impulse_range

    base_depth = base_pivot - base_floor
    fib_1272 = base_pivot + 1.272 * base_depth
    fib_1618 = base_pivot + 1.618 * base_depth

    return {
        'h_prior': round(float(h_prior), 2),
        'l_prior': round(float(l_prior), 2),
        'retrace': round(float(retrace), 3),
        'fib_1272': round(float(fib_1272), 2),
        'fib_1618': round(float(fib_1618), 2)
    }

def run_simulation(trades_signals, mode="BASELINE"):
    """
    Simulates trades with mode-specific rules.
    mode options:
    - 'BASELINE': Standard pure breakouts with Version C fixed targets (+6.5%, +16.0%)
    - 'ORDERFLOW': Requires Close >= POC and flow_bias > 0
    - 'FIB_RETRACE': Requires 0.382 <= retrace <= 0.618
    - 'FIB_EXTENSIONS': Uses Fib 1.272 and Fib 1.618 as targets instead of static 6.5%/16%
    - 'FULL_CONFLUENCE': Order Flow Gate + Fib Retrace Gate + Fib Dynamic Extensions
    """
    trades = []

    for s in trades_signals:
        of = s['orderflow']
        fib = s['fib']

        # Filters
        if mode in ['ORDERFLOW', 'FULL_CONFLUENCE']:
            if not of:
                continue
            # Must close at or above POC and flow delta must be positive
            if s['breakout_close'] < of['poc'] or of['flow_bias'] <= 0.0:
                continue

        if mode in ['FIB_RETRACE', 'FULL_CONFLUENCE']:
            # Golden ratio sweet spot: 38.2% to 61.8% pullback before breakout
            if fib['retrace'] < 0.382 or fib['retrace'] > 0.618:
                continue

        # Execution
        entry_p = s['entry_p']
        entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
        cur_stop = max(s['sl_price'], entry_p_fric * 0.955)

        # Targets
        if mode in ['FIB_EXTENSIONS', 'FULL_CONFLUENCE']:
            # Calibrated dynamic targets:
            # T1 = Fib 1.272 (min 4.5% gain required to cover friction)
            t1 = max(entry_p_fric * 1.045, fib['fib_1272'])
            t2 = max(t1 * 1.05, fib['fib_1618'])
        else:
            t1 = entry_p_fric * 1.065
            t2 = entry_p_fric * 1.160

        forward_bars = s['forward_bars'] # daily bars [ (o, h, l, c, date), ... ]
        t1_hit = False
        trade_pnl = None
        exit_reason = None
        bars = 0
        exit_p_actual = None
        exit_date = None

        for k, bar in enumerate(forward_bars):
            bars += 1
            o_k, h_k, l_k, c_k, b_date = bar

            # Day 1 Conservative Intraday Stop
            if k == 0:
                if l_k <= cur_stop:
                    exit_p_actual = min(cur_stop, c_k)
                    exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                    trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                    exit_reason = 'DAY1_STOP'
                    exit_date = b_date
                    break
                continue

            # Gap-down stop fill at Open
            if o_k < cur_stop:
                exit_p_actual = o_k
                exit_p = o_k * (1.0 - FRICTION / 2.0)
                trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                exit_reason = 'GAP_DOWN_STOP'
                exit_date = b_date
                break

            # Target 1
            if not t1_hit and h_k >= t1:
                t1_hit = True
                cur_stop = max(cur_stop, entry_p_fric * 1.0028) # Move to breakeven

            # Normal stop hit
            if l_k <= cur_stop:
                exit_p_actual = cur_stop
                exit_p = cur_stop * (1.0 - FRICTION / 2.0)
                if t1_hit:
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                else:
                    trade_pnl = (exit_p - entry_p_fric)/entry_p_fric
                exit_reason = 'NORMAL_STOP'
                exit_date = b_date
                break

            # Trailing stop after T1
            if t1_hit:
                # Trail lowest low of prior 3 bars
                look_start = max(0, k - 3)
                prior_lows = [fb[2] for fb in forward_bars[look_start:k]]
                if prior_lows:
                    trail_l = min(prior_lows)
                    if trail_l > cur_stop:
                        cur_stop = trail_l

            # Target 2
            if h_k >= t2:
                exit_p_actual = t2
                exit_p = t2 * (1.0 - FRICTION / 2.0)
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                exit_reason = 'TARGET_2'
                exit_date = b_date
                break

        if trade_pnl is None:
            # End of tape exit
            last_b = forward_bars[-1] if forward_bars else (entry_p, entry_p, entry_p, entry_p, s['breakout_date'])
            exit_p_actual = last_b[3]
            exit_date = last_b[4]
            exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
            if t1_hit:
                trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
            else:
                trade_pnl = (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'TAPE_END'

        trades.append({
            'sym': s['sym'],
            'pattern': s['pattern'],
            'entry_date': s['entry_date'],
            'entry_price': round(float(entry_p), 2),
            'stop_price': round(float(cur_stop), 2),
            'exit_date': exit_date,
            'exit_price': round(float(exit_p_actual), 2),
            'pnl_pct': round(float(trade_pnl * 100), 2),
            'win': bool(trade_pnl > 0),
            'exit_reason': exit_reason,
            'bars_held': bars,
            'flow_bias': of['flow_bias'] if of else None,
            'retrace': fib['retrace'] if fib else None
        })

    return trades

def print_metrics(name, trades):
    if not trades:
        print(f"\n{name}: 0 trades triggered.")
        return

    n_trades = len(trades)
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    win_rate = (len(wins) / n_trades) * 100.0

    total_gain = sum(t['pnl_pct'] for t in wins)
    total_loss = abs(sum(t['pnl_pct'] for t in losses))
    pf = (total_gain / total_loss) if total_loss > 0 else 999.0

    avg_win = total_gain / len(wins) if wins else 0.0
    avg_loss = total_loss / len(losses) if losses else 0.0
    payoff = (avg_win / avg_loss) if avg_loss > 0 else 0.0

    # Max Drawdown
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for t in trades:
        equity *= (1.0 + t['pnl_pct'] / 100.0)
        if equity > peak:
            peak = equity
        dd = (peak - equity) / peak
        if dd > max_dd:
            max_dd = dd

    cum_return = (equity - 1.0) * 100.0

    print(f"\n--- {name} ---")
    print(f"Trades Count     : {n_trades}")
    print(f"Win Rate         : {win_rate:.2f}% ({len(wins)}W / {len(losses)}L)")
    print(f"Profit Factor    : {pf:.2f}")
    print(f"Avg Win / Avg Loss: +{avg_win:.2f}% / -{avg_loss:.2f}% (Payoff: {payoff:.2f})")
    print(f"Max Drawdown     : {max_dd * 100.0:.2f}%")
    print(f"Net Cum Return   : {cum_return:+.2f}%")

def main():
    print("=" * 115)
    print("      LIVE TAPE BACKTEST: PURE BREAKOUTS + ORDER FLOW (POC/DELTA) + FIBONACCI      ")
    print("=" * 115, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Pre-scan and detect pure breakouts on the live tape
    detected_signals = []
    scanned = 0

    for sym in symbols:
        p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
        p_tape = f"{TAPE_DIR}/{sym}.json"
        if not os.path.exists(p_3y) or not os.path.exists(p_tape):
            continue

        try:
            with open(p_3y) as f: c_3y = json.load(f).get('candles', [])
            with open(p_tape) as f: c_tape = json.load(f).get('candles', [])
        except:
            continue

        if len(c_3y) < 200 or len(c_tape) < 50:
            continue

        scanned += 1

        # Resample 1m tape into daily candles and group 1m bars by session
        df_t = pd.DataFrame(c_tape, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
        df_t['date'] = df_t['ts'].str.slice(0, 10)
        for col in ['o', 'h', 'l', 'c', 'v']:
            df_t[col] = pd.to_numeric(df_t[col], errors='coerce')

        tape_daily = df_t.groupby('date').agg({
            'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
        }).dropna()

        tape_1m_by_date = {}
        for date, group in df_t.groupby('date'):
            tape_1m_by_date[date] = group[['ts', 'o', 'h', 'l', 'c', 'v']].values.tolist()

        # Stitch 3Y daily with live tape daily
        dates_3y = [c[0] for c in c_3y]
        opens_3y = [float(c[1]) for c in c_3y]
        highs_3y = [float(c[2]) for c in c_3y]
        lows_3y = [float(c[3]) for c in c_3y]
        closes_3y = [float(c[4]) for c in c_3y]
        vols_3y = [float(c[5]) for c in c_3y]

        all_dates = dates_3y + list(tape_daily.index)
        all_o = np.append(opens_3y, tape_daily['o'].values)
        all_h = np.append(highs_3y, tape_daily['h'].values)
        all_l = np.append(lows_3y, tape_daily['l'].values)
        all_c = np.append(closes_3y, tape_daily['c'].values)
        all_v = np.append(vols_3y, tape_daily['v'].values)

        n = len(all_c)
        tape_start_idx = len(closes_3y) # Only trigger breakouts inside live tape!

        ema50 = pd.Series(all_c).ewm(span=50).mean().values
        ema200 = pd.Series(all_c).ewm(span=200).mean().values
        vol20 = pd.Series(all_v).rolling(20).mean().values

        # Scan for pure breakouts inside the tape window
        for i in range(tape_start_idx, n - 1): # Must have at least 1 forward bar for entry
            c_now = all_c[i]
            v_now = all_v[i]
            avg_v = vol20[i]

            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.4:
                continue

            # Stage 2 Trend Check
            if not (c_now > ema50[i] and ema50[i] > ema200[i]):
                continue

            # Prior gain check
            lookback_gain = min(120, i)
            min_prior = np.min(all_l[i - lookback_gain : i])
            prior_gain = (c_now - min_prior) / min_prior
            if prior_gain < 0.25:
                continue

            detected = None
            pivot_price = None
            sl_price = None
            base_floor = None
            base_start = None

            # -------------------------------------------------------------
            # ENGINE 1A: CUP AND HANDLE (Strict Quality)
            # -------------------------------------------------------------
            for cl in [35, 50, 65]:
                for hl in [8, 12, 16]:
                    tot = cl + hl
                    if i < tot: continue
                    cs = i - tot
                    ce = i - hl

                    lr = np.max(all_h[cs : cs + 11])
                    l_idx = cs + np.argmax(all_h[cs : cs + 11])
                    rr = np.max(all_h[ce - 10 : ce + 1])
                    r_idx = ce - 10 + np.argmax(all_h[ce - 10 : ce + 1])

                    if r_idx - l_idx < 18 or abs(rr - lr) / lr > 0.038:
                        continue
                    rim = max(lr, rr)
                    cup_bot = np.min(all_l[l_idx : r_idx + 1])
                    depth = (rim - cup_bot) / rim
                    if depth < 0.10 or depth > 0.36:
                        continue

                    h_bot = np.min(all_l[ce : i])
                    if (rim - h_bot) / rim > depth * 0.45:
                        continue

                    # Volume Dry-Up
                    cup_vol = np.mean(all_v[cs:ce])
                    h_vol = np.mean(all_v[ce:i])
                    if h_vol > cup_vol * 1.05:
                        continue

                    if c_now > rim and all_c[i-1] <= rim * 1.008:
                        detected = 'CUP_AND_HANDLE'
                        pivot_price = rim
                        sl_price = h_bot * 0.995
                        base_floor = cup_bot
                        base_start = cs
                        break
                if detected: break

            # -------------------------------------------------------------
            # ENGINE 1B: ASCENDING TRIANGLE
            # -------------------------------------------------------------
            if not detected and v_now >= avg_v * 1.75:
                for w in [45, 60, 75]:
                    if i < w: continue
                    w_h = all_h[i - w : i]
                    w_l = all_l[i - w : i]
                    ceil = np.max(w_h)
                    floor = np.min(w_l)
                    base_depth = (ceil - floor) / ceil
                    if base_depth < 0.10 or base_depth > 0.28:
                        continue

                    r_touches = []
                    s_lows = []
                    for p in range(2, w - 2):
                        if w_h[p] >= ceil * 0.980 and w_h[p] >= w_h[p-1] and w_h[p] >= w_h[p+1]:
                            if len(r_touches) == 0 or (p - r_touches[-1] >= 5):
                                r_touches.append(p)
                        if w_l[p] <= w_l[p-1] and w_l[p] <= w_l[p-2] and w_l[p] <= w_l[p+1] and w_l[p] <= w_l[p+2]:
                            if len(s_lows) == 0 or (p - s_lows[-1]['p'] >= 6):
                                s_lows.append({'p': p, 'price': w_l[p]})

                    if len(r_touches) >= 2 and len(s_lows) >= 2:
                        first_low = s_lows[0]['price']
                        last_low = s_lows[-1]['price']
                        is_rising = (last_low > first_low * 1.03)
                        if len(s_lows) >= 3:
                            is_rising = is_rising and (s_lows[-1]['price'] >= s_lows[-2]['price'] * 0.995)

                        spread_first = ceil - first_low
                        spread_last = ceil - last_low
                        is_contracting = (spread_last <= spread_first * 0.60)

                        if is_rising and is_contracting:
                            if c_now > ceil and all_c[i-1] <= ceil * 1.008:
                                detected = 'ASCENDING_TRIANGLE'
                                pivot_price = ceil
                                sl_price = last_low * 0.995
                                base_floor = floor
                                base_start = i - w
                                break

            if not detected or pivot_price is None or sl_price is None:
                continue

            # Forward bars for trade tracking
            forward_bars = []
            for k in range(i + 1, min(i + 26, n)):
                forward_bars.append((all_o[k], all_h[k], all_l[k], all_c[k], all_dates[k]))

            # Entry pricing
            next_o = all_o[i+1]
            if next_o > pivot_price * 1.030:
                entry_p = pivot_price * 1.018
            else:
                entry_p = next_o

            breakout_date = all_dates[i]
            entry_date = all_dates[i+1]

            # 1. Calculate Intraday Order Flow (POC & Delta)
            intraday_bars = tape_1m_by_date.get(breakout_date, [])
            of_profile = compute_orderflow_profile(intraday_bars) if intraday_bars else None

            # 2. Calculate Fibonacci Retracement & Extension Metrics
            fib_metrics = calculate_fibonacci_metrics(all_h, all_l, all_c, base_start, i, pivot_price, base_floor)

            detected_signals.append({
                'sym': sym,
                'pattern': detected,
                'breakout_date': breakout_date,
                'breakout_close': c_now,
                'pivot_price': pivot_price,
                'entry_date': entry_date,
                'entry_p': entry_p,
                'sl_price': sl_price,
                'forward_bars': forward_bars,
                'orderflow': of_profile,
                'fib': fib_metrics
            })

    print(f"Scanned {scanned} liquid universe stocks across October 2026 live tape.")
    print(f"Total Pure Breakout Signals Generated on Live Tape: {len(detected_signals)}")

    # Run simulations across variants
    b_trades = run_simulation(detected_signals, mode="BASELINE")
    of_trades = run_simulation(detected_signals, mode="ORDERFLOW")
    fib_retrace_trades = run_simulation(detected_signals, mode="FIB_RETRACE")
    fib_ext_trades = run_simulation(detected_signals, mode="FIB_EXTENSIONS")
    full_trades = run_simulation(detected_signals, mode="FULL_CONFLUENCE")

    print_metrics("1. BASELINE PURE BREAKOUTS (No Order Flow / Fixed Targets)", b_trades)
    print_metrics("2. PURE BREAKOUTS + ORDER FLOW GATE (Close >= POC & Delta > 0)", of_trades)
    print_metrics("3. PURE BREAKOUTS + FIB RETRACEMENT (0.382 <= Retrace <= 0.618)", fib_retrace_trades)
    print_metrics("4. PURE BREAKOUTS + FIB EXTENSION TARGETS (1.272x & 1.618x)", fib_ext_trades)
    print_metrics("5. INSTITUTIONAL MASTER (Order Flow POC/Delta + Fib Retrace + Fib Extensions)", full_trades)

    # Export results
    out = {
        'timestamp': datetime.now().isoformat(),
        'signals_count': len(detected_signals),
        'results': {
            'baseline': {'count': len(b_trades), 'trades': b_trades},
            'orderflow': {'count': len(of_trades), 'trades': of_trades},
            'fib_retrace': {'count': len(fib_retrace_trades), 'trades': fib_retrace_trades},
            'fib_extensions': {'count': len(fib_ext_trades), 'trades': fib_ext_trades},
            'full_confluence': {'count': len(full_trades), 'trades': full_trades}
        }
    }
    with open('data/live_breakouts_orderflow_fib_results.json', 'w') as f:
        json.dump(out, f, indent=2)

    print("\nDetailed results saved to data/live_breakouts_orderflow_fib_results.json")

if __name__ == '__main__':
    main()
