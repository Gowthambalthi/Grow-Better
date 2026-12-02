"""
scripts/research_remaining_gtf_patterns.py
-----------------------------------------
Evaluates the remaining GTF Breakout Patterns & Technical Confirmations:
1. Inverse Head & Shoulders Breakout (Neckline break + Right Shoulder SL)
2. Symmetrical Triangle Breakout (Converging lines)
3. High Tight Flag (Power continuation: 25%+ surge + tight flag)
4. Rectangle / Range Breakout (Supply-Demand box)
5. Impact of GTF Demand-Supply Filter (No overhead supply trap within 8%)
6. Impact of RSI > 60 Confirmation

Tested across 997 liquid NSE stocks over 3 years with Zerodha 0.28% friction.
EMA 20 is completely omitted (uses 50 EMA > 200 EMA Stage 2 alignment).
"""

import os, glob, json, math, sys, time
sys.path.append(os.getcwd())
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028
SPLIT_DATE = "2025-09-16"

with open(NIFTY_PATH) as f: n_candles = json.load(f)['candles']
n_dates = [c[0][:10] for c in n_candles]
n_closes = np.array([float(c[4]) for c in n_candles])
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def calculate_rsi(closes, period=14):
    deltas = np.diff(closes)
    seed = deltas[:period+1]
    up = seed[seed >= 0].sum()/period
    down = -seed[seed < 0].sum()/period
    rs = up/down if down != 0 else 0
    rsi = np.zeros_like(closes)
    rsi[:period] = 100. - 100./(1. + rs)

    upval = seed[seed >= 0].sum()/period
    downval = -seed[seed < 0].sum()/period
    for i in range(period, len(closes)):
        delta = deltas[i-1]
        if delta > 0:
            upval = (upval*(period-1) + delta)/period
            downval = (downval*(period-1))/period
        else:
            upval = (upval*(period-1))/period
            downval = (downval*(period-1) - delta)/period
        rs = upval/downval if downval != 0 else 0
        rsi[i] = 100. - 100./(1. + rs)
    return rsi

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0: return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def evaluate_symbol_remaining(f_path):
    sym = os.path.basename(f_path).replace('.json', '')
    try:
        with open(f_path) as fp: c = json.load(fp)['candles']
        if len(c) < 220: return []
        dates = [x[0][:10] for x in c]
        opens = np.array([float(x[1]) for x in c])
        highs = np.array([float(x[2]) for x in c])
        lows = np.array([float(x[3]) for x in c])
        closes = np.array([float(x[4]) for x in c])
        vols = np.array([float(x[5]) for x in c])
        n = len(dates)

        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        atr14 = calculate_atr(highs, lows, closes, 14)
        rsi14 = calculate_rsi(closes, 14)

        signals = []
        last_trade_idx = -999

        for i in range(80, n - 26):
            if i - last_trade_idx < 15: continue
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.50: continue
            # Stage 2 check without EMA 20
            if c_now < ema50[i] or ema50[i] < ema200[i] or c_now > ema200[i] * 1.50: continue

            # RS Gate: 60-day relative return vs Nifty >= 3.0%
            if i >= 60 and dt in n_map and dates[i-60] in n_map:
                s_ret = (c_now - closes[i-60]) / closes[i-60]
                n_ret = (n_map[dt]['close'] - n_map[dates[i-60]]['close']) / n_map[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 3.0: continue
            else: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Check GTF Overhead Supply Zone: Prior major peak in past 120 bars that is 2% to 8% above c_now
            # If a major resistance peak is sitting right above, it acts as a supply barrier
            prior_120_h = highs[max(0, i-120):i]
            has_overhead_supply = False
            for pk in prior_120_h:
                if pk > c_now * 1.015 and pk < c_now * 1.075:
                    has_overhead_supply = True
                    break

            is_rsi_confirmed = (rsi14[i] >= 58.0 and rsi14[i] <= 78.0)

            detected = []

            # -------------------------------------------------------------
            # A. INVERSE HEAD AND SHOULDERS (Bullish Reversal / Base)
            # -------------------------------------------------------------
            # 45 to 85 bars: Left Shoulder, Head (deepest), Right Shoulder (higher than head, ~level with LS)
            for w in [50, 70]:
                if i < w: continue
                seg_w = w // 3
                ls_low = np.min(lows[i - w : i - 2 * seg_w])
                head_low = np.min(lows[i - 2 * seg_w : i - seg_w])
                rs_low = np.min(lows[i - seg_w : i])

                if head_low < ls_low * 0.96 and head_low < rs_low * 0.96:
                    if abs(rs_low - ls_low) / ls_low <= 0.055: # Shoulders level within 5.5%
                        # Neckline: intermediate peaks
                        neck_l = np.max(highs[i - w : i - seg_w])
                        neck_r = np.max(highs[i - seg_w : i])
                        neckline = max(neck_l, neck_r)
                        if c_now > neckline and closes[i-1] <= neckline * 1.01:
                            detected.append(('INVERSE_HEAD_SHOULDERS', neckline, rs_low * 0.995))
                            break

            # -------------------------------------------------------------
            # B. SYMMETRICAL TRIANGLE (Converging Higher Lows & Lower Highs)
            # -------------------------------------------------------------
            for w in [30, 45]:
                if i < w: continue
                sub_h = highs[i - w : i]
                sub_l = lows[i - w : i]
                h_peaks = []
                l_troughs = []
                for p in range(2, w - 2):
                    if sub_h[p] >= sub_h[p-1] and sub_h[p] >= sub_h[p+1]:
                        if len(h_peaks) == 0 or p - h_peaks[-1]['p'] >= 5: h_peaks.append({'p': p, 'price': sub_h[p]})
                    if sub_l[p] <= sub_l[p-1] and sub_l[p] <= sub_l[p+1]:
                        if len(l_troughs) == 0 or p - l_troughs[-1]['p'] >= 5: l_troughs.append({'p': p, 'price': sub_l[p]})
                if len(h_peaks) >= 2 and len(l_troughs) >= 2:
                    highs_falling = h_peaks[-1]['price'] < h_peaks[0]['price'] * 0.985
                    lows_rising = l_troughs[-1]['price'] > l_troughs[0]['price'] * 1.025
                    spread_start = h_peaks[0]['price'] - l_troughs[0]['price']
                    spread_end = h_peaks[-1]['price'] - l_troughs[-1]['price']
                    is_contracting = (spread_end <= spread_start * 0.60) and (spread_end > 0)
                    if highs_falling and lows_rising and is_contracting:
                        last_peak_p = h_peaks[-1]['price']
                        if c_now > last_peak_p and closes[i-1] <= last_peak_p * 1.01:
                            detected.append(('SYMMETRICAL_TRIANGLE', last_peak_p, l_troughs[-1]['price'] * 0.995))
                            break

            # -------------------------------------------------------------
            # C. HIGH TIGHT FLAG (HTF - Power Momentum Continuation)
            # -------------------------------------------------------------
            # Pole: 10 to 18 bars with massive gain >= 22%
            # Flag: 6 to 12 bars with tight depth <= 12%
            for pole_len in [12, 16]:
                for flag_len in [7, 10]:
                    tot_len = pole_len + flag_len
                    if i < tot_len: continue
                    p_start = i - tot_len
                    p_end = i - flag_len
                    p_low = np.min(lows[p_start : p_start + 4])
                    p_high = np.max(highs[p_end - 4 : p_end])
                    p_gain = (p_high - p_low) / p_low
                    if p_gain < 0.22 or p_gain > 0.60: continue

                    flag_h = highs[p_end : i]
                    flag_l = lows[p_end : i]
                    f_top = np.max(flag_h)
                    f_bot = np.min(flag_l)
                    f_depth = (f_top - f_bot) / f_top
                    if f_depth > 0.12 or f_depth < 0.02: continue

                    if c_now > f_top and closes[i-1] <= f_top * 1.01:
                        detected.append(('HIGH_TIGHT_FLAG', f_top, f_bot * 0.995))
                        break
                if any(x[0] == 'HIGH_TIGHT_FLAG' for x in detected): break

            # -------------------------------------------------------------
            # D. RECTANGLE / RANGE BREAKOUT (Darvas Supply-Demand Box)
            # -------------------------------------------------------------
            for w in [25, 40]:
                if i < w: continue
                sub_h = highs[i - w : i]
                sub_l = lows[i - w : i]
                ceil = np.max(sub_h)
                floor = np.min(sub_l)
                box_height = (ceil - floor) / ceil
                if box_height < 0.07 or box_height > 0.16: continue
                c_touches = np.sum(sub_h >= ceil * 0.985)
                f_touches = np.sum(sub_l <= floor * 1.018)
                if c_touches >= 2 and f_touches >= 2:
                    if c_now > ceil and closes[i-1] <= ceil * 1.008:
                        mid_box = (ceil + floor) / 2.0
                        sl = max(floor * 0.995, mid_box)
                        detected.append(('RECTANGLE_BOX', ceil, sl))
                        break

            if not detected: continue

            for pat_name, pivot_price, sl_price in detected:
                next_o = opens[i+1]
                entry_p = pivot_price * 1.018 if next_o > pivot_price * 1.030 else next_o
                entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
                cur_stop = max(sl_price, entry_p_fric * 0.955)

                t1 = entry_p_fric * 1.065
                t2 = entry_p_fric * 1.160
                t1_hit = False
                trade_pnl = None
                exit_reason = None
                bars = 0
                exit_p_actual = None
                exit_date = None

                for k in range(i + 1, min(i + 26, n)):
                    bars += 1
                    o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                    if k == i + 1 and l_k <= cur_stop:
                        exit_p_actual = min(cur_stop, c_k)
                        exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                        trade_pnl = (exit_p - entry_p_fric) / entry_p_fric
                        exit_reason = 'DAY1_STOP'
                        exit_date = dates[k]
                        break

                    if o_k < cur_stop or l_k <= cur_stop:
                        exit_p_actual = cur_stop if o_k >= cur_stop else o_k
                        exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                        exit_reason = 'STOP_LOSS'
                        exit_date = dates[k]
                        break

                    if not t1_hit and h_k >= t1:
                        t1_hit = True
                        cur_stop = max(cur_stop, entry_p_fric * 1.002)

                    if t1_hit:
                        trail_low = np.min(lows[max(0, k-3):k])
                        if trail_low > cur_stop: cur_stop = trail_low

                    if h_k >= t2:
                        exit_p_actual = t2
                        exit_p = t2 * (1.0 - FRICTION / 2.0)
                        trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric)
                        exit_reason = 'TARGET_2'
                        exit_date = dates[k]
                        break

                if trade_pnl is None:
                    exit_date = dates[min(i + 25, n - 1)]
                    exit_p_actual = closes[min(i + 25, n - 1)]
                    exit_p = exit_p_actual * (1.0 - FRICTION / 2.0)
                    trade_pnl = 0.5 * ((t1 - entry_p_fric)/entry_p_fric) + 0.5 * ((exit_p - entry_p_fric)/entry_p_fric) if t1_hit else (exit_p - entry_p_fric)/entry_p_fric
                    exit_reason = 'TIME_EXIT'

                signals.append({
                    'sym': sym,
                    'pattern': pat_name,
                    'entry_date': dates[i+1],
                    'pnl_pct': round(float(trade_pnl * 100), 2),
                    'win': bool(trade_pnl > 0),
                    'has_overhead_supply': has_overhead_supply,
                    'is_rsi_confirmed': is_rsi_confirmed,
                    'is_oos': bool(dates[i+1] >= SPLIT_DATE)
                })

            last_trade_idx = i

        return signals
    except Exception as e:
        return []

def main():
    t0 = time.time()
    files = [f for f in glob.glob(os.path.join(OHLCV_DIR, "*.json")) if "NIFTYBEES" not in f]
    print(f"Auditing Remaining GTF Breakout Patterns across {len(files)} NSE stocks...", flush=True)
    with ProcessPoolExecutor(max_workers=12) as ex:
        res = list(ex.map(evaluate_symbol_remaining, files))

    trades = [t for sub in res for t in sub]
    print(f"Finished scan in {time.time()-t0:.2f}s | Total trades: {len(trades)}", flush=True)

    patterns = ['INVERSE_HEAD_SHOULDERS', 'SYMMETRICAL_TRIANGLE', 'HIGH_TIGHT_FLAG', 'RECTANGLE_BOX']

    print("\n" + "=" * 115, flush=True)
    print("           REMAINING GTF BREAKOUT PATTERNS PERFORMANCE SUMMARY (3-YEAR NSE DATA)           ", flush=True)
    print("=" * 115, flush=True)
    print(f"{'Pattern Name':<28} {'Trades':<8} {'Calls/Wk':<10} {'Win Rate':<10} {'Wilson 95% CI':<16} {'Profit Factor':<15} {'Expectancy'}", flush=True)
    print("-" * 115, flush=True)

    for p in patterns:
        p_tr = [t for t in trades if t['pattern'] == p]
        tot = len(p_tr)
        if tot == 0: continue
        wins = [t for t in p_tr if t['win']]
        wr, ci_l, ci_h = calculate_wilson_ci(len(wins), tot)
        pnls = [t['pnl_pct'] for t in p_tr]
        gg = sum(x for x in pnls if x > 0)
        gl = abs(sum(x for x in pnls if x < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        aw = np.mean([x for x in pnls if x > 0]) if wins else 0
        al = np.mean([x for x in pnls if x < 0]) if len(wins) < tot else 0
        exp = (wr * aw) - ((1.0 - wr) * abs(al))
        cpw = tot / 150.0
        ci_str = f"[{ci_l*100:.1f}%, {ci_h*100:.1f}%]"
        print(f"{p:<28} {tot:<8} {cpw:<9.1f}  {wr*100:<9.2f}% {ci_str:<16} {pf:<14.2f} {exp:+9.2f}%", flush=True)

    print("=" * 115, flush=True)

    # Now evaluate GTF Demand/Supply Zone filter impact
    print("\n" + "=" * 90, flush=True)
    print("  GTF DEMAND & SUPPLY ZONE IMPACT (CLEAR SKY VS OVERHEAD SUPPLY TRAP)")
    print("=" * 90, flush=True)
    clear_sky = [t for t in trades if not t['has_overhead_supply']]
    supply_trap = [t for t in trades if t['has_overhead_supply']]

    for label, sub in [("Clear Sky (No Overhead Supply Trap within 7.5%)", clear_sky), ("Overhead Supply Trap (Prior Peak 2-7.5% Above)", supply_trap)]:
        tot = len(sub)
        wins = [t for t in sub if t['win']]
        wr, _, _ = calculate_wilson_ci(len(wins), tot)
        pnls = [t['pnl_pct'] for t in sub]
        gg = sum(x for x in pnls if x > 0)
        gl = abs(sum(x for x in pnls if x < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        exp = np.mean(pnls) if tot > 0 else 0
        print(f"{label:<52} Trades: {tot:<5} | Win Rate: {wr*100:.2f}% | PF: {pf:.2f} | Exp: {exp:+.2f}%", flush=True)

    print("=" * 90, flush=True)

    # Now evaluate RSI > 60 Confirmation filter impact
    print("\n" + "=" * 90, flush=True)
    print("  GTF RSI CONFIRMATION IMPACT (RSI 58-78 VS OUTSIDE)")
    print("=" * 90, flush=True)
    rsi_pass = [t for t in trades if t['is_rsi_confirmed']]
    rsi_fail = [t for t in trades if not t['is_rsi_confirmed']]

    for label, sub in [("RSI Confirmed (RSI 58 - 78 on Breakout)", rsi_pass), ("RSI Weak or Overbought (<58 or >78)", rsi_fail)]:
        tot = len(sub)
        wins = [t for t in sub if t['win']]
        wr, _, _ = calculate_wilson_ci(len(wins), tot)
        pnls = [t['pnl_pct'] for t in sub]
        gg = sum(x for x in pnls if x > 0)
        gl = abs(sum(x for x in pnls if x < 0))
        pf = (gg / gl) if gl > 0 else 999.0
        exp = np.mean(pnls) if tot > 0 else 0
        print(f"{label:<52} Trades: {tot:<5} | Win Rate: {wr*100:.2f}% | PF: {pf:.2f} | Exp: {exp:+.2f}%", flush=True)

    print("=" * 90, flush=True)

if __name__ == '__main__':
    main()
