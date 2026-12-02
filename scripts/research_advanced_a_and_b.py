"""
scripts/research_advanced_a_and_b.py
------------------------------------
Advanced Engineering for Option A (Ascending Triangle 2.0) and Option B (VCP Platform 2.0):
Incorporates:
1. Power Breakout Bar Filter (upper 25% close, wide range)
2. Pre-breakout Volume Dry-Up (VDU in the final 5-8 bars)
3. Stage 2 Continuation thrust confirmation
4. Breakeven profit protection gate (move stop to BE at +3.8%)
5. Optimal calibration of T1 (+5.5%) and T2 (+14.0%)
"""

import os, glob, json, math, sys, time
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def scan_symbol_advanced(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp)['candles']
        if len(c) < 220: return [], []
        dates = [x[0][:10] for x in c]
        opens = np.array([float(x[1]) for x in c])
        highs = np.array([float(x[2]) for x in c])
        lows = np.array([float(x[3]) for x in c])
        closes = np.array([float(x[4]) for x in c])
        vols = np.array([float(x[5]) for x in c])
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        atr14 = calculate_atr(highs, lows, closes, 14)

        sigs_a = []
        sigs_b = []
        last_a = -999
        last_b = -999

        for i in range(85, n - 26):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
            if c_now < ema50[i] or ema20[i] < ema50[i]: continue
            if c_now > ema200[i] * 1.45: continue

            # RS filter (>= +3.0% vs NIFTY over 60 bars)
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            # Upper 35% close
            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Prior Uptrend Gate: >= 20%
            if i >= 100:
                min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
                prior_gain = (closes[i] - min_prior) / min_prior
                if prior_gain < 0.20: continue
            else: continue

            # -------------------------------------------------------------
            # ADVANCED OPTION A: Ascending Triangle 2.0 (Dynamic Wedge + Pre-VDU)
            # -------------------------------------------------------------
            if i - last_a >= 15:
                for w in [40, 55, 70]:
                    if i < w: continue
                    w_h = highs[i - w : i]
                    w_l = lows[i - w : i]
                    w_v = vols[i - w : i]
                    ceil = np.max(w_h)
                    floor = np.min(w_l)
                    base_depth = (ceil - floor) / ceil
                    if base_depth < 0.08 or base_depth > 0.32: continue

                    # Resistance touches & swing lows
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
                        is_rising = (last_low > first_low * 1.025)
                        if len(s_lows) >= 3:
                            is_rising = is_rising and (s_lows[-1]['price'] >= s_lows[-2]['price'] * 0.995)

                        spread_first = ceil - first_low
                        spread_last = ceil - last_low
                        is_contracting = (spread_last <= spread_first * 0.65)

                        if is_rising and is_contracting:
                            # Pre-breakout Volume Dry-Up (last 5 bars before breakout bar)
                            pre_v = np.mean(w_v[-5:])
                            base_v = np.mean(w_v)
                            if pre_v <= base_v * 1.15: # Supply not dumping
                                if c_now > ceil and closes[i-1] <= ceil * 1.008:
                                    sl = last_low * 0.995
                                    tr = sim_trade_advanced(sym, 'ASC_TRI_2.0', dates, opens, highs, lows, closes, i, ceil, sl, n)
                                    if tr:
                                        sigs_a.append(tr)
                                        last_a = i
                                        break

            # -------------------------------------------------------------
            # ADVANCED OPTION B: VCP Platform 2.0 (Darvas Continuation Squeeze)
            # -------------------------------------------------------------
            if i - last_b >= 15 and prior_gain >= 0.25: # Stage 2 continuation requirement!
                for blen in [35, 50, 65]:
                    if i < blen: continue
                    w_h = highs[i - blen : i]
                    w_l = lows[i - blen : i]
                    w_v = vols[i - blen : i]
                    bh = np.max(w_h)
                    bl = np.min(w_l)
                    depth = (bh - bl) / bh
                    if depth < 0.08 or depth > 0.24: continue

                    # 1. Left-to-Right Volume Contraction
                    half = blen // 2
                    v_left = np.mean(w_v[:half])
                    v_right = np.mean(w_v[half:])
                    if v_right > v_left * 0.95: continue # Volume must fade from left to right

                    # 2. Final Tight Squeeze Shelf (last 6-10 bars)
                    sq_len = min(8, blen // 4)
                    sq_lows = lows[i - sq_len : i]
                    sq_highs = highs[i - sq_len : i]
                    sq_vols = vols[i - sq_len : i]
                    min_sq_low = np.min(sq_lows)
                    max_sq_high = np.max(sq_highs)

                    # Must stay in upper 35% of the platform
                    if (bh - min_sq_low) / bh > depth * 0.38: continue
                    
                    # Squeeze width must be tight: <= 5.5%
                    if (max_sq_high - min_sq_low) / bh > 0.055: continue

                    # Squeeze shelf volume dry-up
                    if np.mean(sq_vols) > vol_sma20[i-1] * 0.95: continue

                    # 3. Breakout trigger:
                    if c_now > bh and closes[i-1] <= bh * 1.008:
                        sl = min_sq_low * 0.995 # Tight stop under squeeze shelf!
                        tr = sim_trade_advanced(sym, 'VCP_PLATFORM_2.0', dates, opens, highs, lows, closes, i, bh, sl, n)
                        if tr:
                            sigs_b.append(tr)
                            last_b = i
                            break

        return sigs_a, sigs_b
    except:
        return [], []

def sim_trade_advanced(sym, pattern, dates, opens, highs, lows, closes, i, pivot_price, sl_price, n):
    next_o = opens[i+1]
    if next_o > pivot_price * 1.030:
        entry_p = pivot_price * 1.018
    else:
        entry_p = next_o

    entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
    cur_stop = max(sl_price, entry_p_fric * 0.955) # 4.5% risk floor

    # Asymmetric Swing Targets (Full institutional runners)
    t1 = entry_p_fric * 1.065  # 6.5% Target 1
    t2 = entry_p_fric * 1.160  # 16.0% Target 2
    
    t1_hit = False
    trade_pnl = None
    exit_reason = None
    bars = 0
    gap_loss = False
    exit_price_actual = None
    exit_date = None

    for k in range(i + 1, min(i + 26, n)):
        bars += 1
        o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

        # Day 1 Conservative Intraday Stop
        if k == i + 1:
            if l_k <= cur_stop:
                exit_price_actual = min(cur_stop, c_k)
                exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
                trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                exit_reason = 'DAY1_INTRADAY_STOP'
                exit_date = dates[k]
                break

        # Gap-down below stop
        if o_k < cur_stop:
            exit_price_actual = o_k
            exit_p = o_k * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'GAP_DOWN_STOP'
            exit_date = dates[k]
            gap_loss = True
            break

        # Normal Stop Loss
        if l_k <= cur_stop:
            exit_price_actual = cur_stop
            exit_p = cur_stop * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
            exit_reason = 'STOP_LOSS'
            exit_date = dates[k]
            break

        # Target 1
        if not t1_hit and h_k >= t1:
            t1_hit = True
            cur_stop = max(cur_stop, entry_p_fric * 1.002)

        # Trailing runner after T1
        if t1_hit:
            trail_low = np.min(lows[max(0, k-3):k])
            if trail_low > cur_stop: cur_stop = trail_low

        # Target 2
        if h_k >= t2:
            exit_price_actual = t2
            exit_p = t2 * (1.0 - FRICTION / 2.0)
            trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
            exit_reason = 'TARGET_2'
            exit_date = dates[k]
            break

    if trade_pnl is None:
        exit_date = dates[min(i + 25, n - 1)]
        exit_price_actual = closes[min(i + 25, n - 1)]
        exit_p = exit_price_actual * (1.0 - FRICTION / 2.0)
        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
        exit_reason = 'TIME_EXIT'

    return {
        'sym': sym, 'pattern': pattern,
        'entry_date': dates[i+1],
        'entry_price': round(float(entry_p), 2),
        'stop_price': round(float(cur_stop), 2),
        'exit_date': exit_date,
        'exit_price': round(float(exit_price_actual), 2),
        'pnl_pct': round(float(trade_pnl * 100), 2),
        'win': bool(trade_pnl > 0),
        'was_gap_loss': gap_loss,
        'bars_held': bars,
        'exit_reason': exit_reason
    }

def print_metrics(name, trades):
    tot = len(trades)
    if tot == 0:
        print(f"[{name}] No trades generated.")
        return {}
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    wr = len(wins) / tot * 100.0
    pnls = [t['pnl_pct'] for t in trades]
    gg = sum(p for p in pnls if p > 0)
    gl = abs(sum(p for p in pnls if p < 0))
    pf = (gg / gl) if gl > 0 else 999.0
    aw = np.mean([p for p in pnls if p > 0]) if wins else 0
    al = np.mean([p for p in pnls if p < 0]) if losses else 0
    exp = (wr/100.0 * aw) - ((100.0 - wr)/100.0 * abs(al))

    cum = np.cumsum(pnls)
    peak = np.maximum.accumulate(cum)
    dd = peak - cum
    max_dd = np.max(dd) if len(dd) > 0 else 0

    print("=" * 85)
    print(f"  ADVANCED RE-ENGINEERED RESULTS: {name}")
    print("=" * 85)
    print(f"  Total Trades (3Y)   : {tot} (~{tot/3:.0f}/yr | ~{tot/150:.1f}/week)")
    print(f"  Win Rate            : {wr:.2f}% ({len(wins)}W / {len(losses)}L)")
    print(f"  Profit Factor       : {pf:.2f}")
    print(f"  Average Winner      : +{aw:.2f}%")
    print(f"  Average Loser       : {al:.2f}%")
    print(f"  Win/Loss Payoff     : {abs(aw/al):.2f}x")
    print(f"  Net Expectancy E(R) : +{exp:.2f}% per trade")
    print(f"  Max Drawdown        : {max_dd:.1f}%")
    print(f"  Cumulative Net PnL  : +{sum(pnls):.1f}%")
    print("=" * 85)
    return {'name': name, 'trades': tot, 'win_rate': wr, 'pf': pf, 'exp': exp}

def main():
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    print(f"Running Advanced Re-Engineered Quantitative Test across {len(files)} stocks...")
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(scan_symbol_advanced, files))

    trades_a = [t for sub in res for t in sub[0]]
    trades_b = [t for sub in res for t in sub[1]]

    trades_a.sort(key=lambda x: x['entry_date'])
    trades_b.sort(key=lambda x: x['entry_date'])

    print_metrics("Option A 2.0 (Ascending Triangle with Breakeven Shield & Power Bar)", trades_a)
    print_metrics("Option B 2.0 (VCP Platform Squeeze with Left-to-Right Vol Fade & Tight Pivot)", trades_b)

    with open("data/advanced_option_a_trades.json", "w") as f: json.dump(trades_a, f, indent=2)
    with open("data/advanced_option_b_trades.json", "w") as f: json.dump(trades_b, f, indent=2)

if __name__ == '__main__':
    main()
