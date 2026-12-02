"""
scripts/scan_today_live_breakouts_and_support.py

Scans all 984 stocks fetched from Angel One SmartAPI on today's live session (05-11-2026)
for:
1. Pure Breakouts: Cup and Handle (Engine 1A)
2. Pure Breakouts: Ascending Triangle (Engine 1B)
3. Structural Support Bounces / Retests (Engine 4)

Stitches full multi-year daily history + October tape + Today's live bar (2026-11-05).
"""

import os
import sys
import json
import glob
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_3Y_DIR = "data/ohlcv_3y"
OHLCV_BRIDGE_DIR = "data/ohlcv"
TAPE_DIR = "data/ohlcv_1m_tape14"
TODAY_FILE = "data/today_angel_quotes_2026-11-05.json"

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period).mean().values

def build_full_series(sym, today_quote):
    p_3y = f"{OHLCV_3Y_DIR}/{sym}.json"
    p_b = f"{OHLCV_BRIDGE_DIR}/{sym}.json"
    p_t = f"{TAPE_DIR}/{sym}.json"

    if not os.path.exists(p_3y):
        return None

    try:
        with open(p_3y) as f: c3 = json.load(f)['candles']
    except:
        return None

    if len(c3) < 150:
        return None

    candles = list(c3)
    seen_dates = {c[0] for c in c3}

    # Bridge missing dates in late September
    if os.path.exists(p_b):
        try:
            with open(p_b) as f: cb = json.load(f)['candles']
            for c in cb:
                if c[0] not in seen_dates and c[0] > candles[-1][0]:
                    candles.append(c)
                    seen_dates.add(c[0])
        except:
            pass

    # Add October 2026 tape sessions
    if os.path.exists(p_t):
        try:
            with open(p_t) as f: ct = json.load(f)['candles']
            df_t = pd.DataFrame(ct, columns=['ts', 'o', 'h', 'l', 'c', 'v'])
            df_t['date'] = df_t['ts'].str.slice(0, 10)
            for col in ['o', 'h', 'l', 'c', 'v']:
                df_t[col] = pd.to_numeric(df_t[col], errors='coerce')
            td = df_t.groupby('date').agg({
                'o': 'first', 'h': 'max', 'l': 'min', 'c': 'last', 'v': 'sum'
            }).dropna()

            for d, row in td.iterrows():
                if d not in seen_dates and d > candles[-1][0]:
                    candles.append([d, row['o'], row['h'], row['l'], row['c'], row['v']])
                    seen_dates.add(d)
        except:
            pass

    # Append Today's Live Bar from Angel One
    # today_quote: {open, high, low, close (prev), ltp (today close), volume}
    t_date = "2026-11-05"
    if t_date not in seen_dates:
        t_o = float(today_quote['open'])
        t_h = float(today_quote['high'])
        t_l = float(today_quote['low'])
        t_c = float(today_quote['ltp'])
        t_v = float(today_quote['volume'])
        if t_h >= t_l and t_c > 0 and t_v > 0:
            candles.append([t_date, t_o, t_h, t_l, t_c, t_v])
            seen_dates.add(t_date)

    return candles

def main():
    print("=" * 105)
    print("  ANGEL ONE LIVE BREAKOUT & SUPPORT SCANNER: TODAY'S SESSION (05-11-2026)")
    print("=" * 105, flush=True)

    with open(TODAY_FILE) as f:
        today_data = json.load(f)
    today_quotes = today_data['quotes']
    print(f"Loaded {len(today_quotes)} live quotes from Angel One for session {today_data['date']}.")

    # Pre-build NIFTY series for RS calculation
    nifty_quote = next((q for q in today_quotes if q['symbol'] == 'NIFTYBEES'), None)
    nifty_candles = build_full_series('NIFTYBEES', nifty_quote) if nifty_quote else None
    n_map = {}
    if nifty_candles:
        for c in nifty_candles:
            n_map[c[0]] = float(c[4])

    breakouts_ch = []
    breakouts_at = []
    support_bounces = []

    scanned = 0

    for q in today_quotes:
        sym = q['symbol']
        candles = build_full_series(sym, q)
        if not candles or len(candles) < 200:
            continue

        scanned += 1
        dates = [c[0] for c in candles]
        if dates[-1] != '2026-11-05':
            continue

        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        vols = np.array([float(c[5]) for c in candles])

        i = len(closes) - 1 # TODAY'S BAR
        c_now = closes[i]
        o_now = opens[i]
        h_now = highs[i]
        l_now = lows[i]
        v_now = vols[i]

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol20 = pd.Series(vols).rolling(20).mean().values
        avg_v = vol20[i-1]
        atr14 = calculate_atr(highs, lows, closes, 14)
        curr_atr = atr14[i]

        if np.isnan(avg_v) or avg_v <= 0 or np.isnan(curr_atr) or curr_atr <= 0:
            continue

        vol_ratio = round(float(v_now / avg_v), 2)
        pct_change = round(float((c_now - closes[i-1]) / closes[i-1] * 100.0), 2)
        rng = h_now - l_now
        close_pos = (c_now - l_now) / rng if rng > 0 else 0.5

        # Trend filter: Stage 2
        stage2 = (c_now > ema50[i]) and (ema50[i] > ema200[i])
        strong_uptrend = stage2 and (ema20[i] >= ema50[i])

        # Prior uptrend check
        min_prior = np.min(lows[max(0, i-100):max(1, i-25)])
        prior_gain = (c_now - min_prior) / min_prior

        ch_detected = False
        at_detected = False

        # =========================================================================
        # 1. ENGINE 1A: CUP AND HANDLE BREAKOUT
        # =========================================================================
        if strong_uptrend and prior_gain >= 0.20 and vol_ratio >= 1.40 and close_pos >= 0.65:
            ch_detected = False
            for clen in [35, 45, 55, 65]:
                for hlen in [8, 10, 15]:
                    tot = clen + hlen
                    if i < tot: continue
                    cs = i - tot
                    ce = i - hlen
                    lr = np.max(highs[cs : cs + 15])
                    l_idx = cs + np.argmax(highs[cs : cs + 15])
                    rr = np.max(highs[ce - 10 : ce + 1])
                    r_idx = ce - 10 + np.argmax(highs[ce - 10 : ce + 1])

                    if r_idx - l_idx < 18 or abs(rr - lr) / lr > 0.040:
                        continue
                    rim = max(lr, rr)
                    cup_bot = np.min(lows[l_idx : r_idx + 1])
                    cup_depth = (rim - cup_bot) / rim
                    if cup_depth < 0.10 or cup_depth > 0.36:
                        continue

                    h_bot = np.min(lows[ce : i])
                    if (rim - h_bot) / rim > cup_depth * 0.48:
                        continue

                    # Volume dry-up in handle
                    cup_vol = np.mean(vols[cs:ce])
                    h_vol = np.mean(vols[ce:i])
                    if h_vol > cup_vol * 1.10:
                        continue

                    # Breakout today
                    if c_now > rim and closes[i-1] <= rim * 1.010:
                        proposed_sl = round(max(h_bot * 0.995, c_now * 0.955), 2)
                        risk_pct = round((c_now - proposed_sl) / c_now * 100.0, 2)
                        t1 = round(c_now * 1.065, 2)
                        t2 = round(c_now * 1.160, 2)
                        breakouts_ch.append({
                            'symbol': sym,
                            'pattern': 'CUP_AND_HANDLE',
                            'ltp': c_now,
                            'pivot': round(float(rim), 2),
                            'support_floor': round(float(h_bot), 2),
                            'sl_price': proposed_sl,
                            'risk_pct': risk_pct,
                            't1': t1,
                            't2': t2,
                            'vol_surge': vol_ratio,
                            'pct_change': pct_change,
                            'cup_depth_pct': round(cup_depth * 100, 1)
                        })
                        ch_detected = True
                        break
                if ch_detected:
                    break

        # =========================================================================
        # 2. ENGINE 1B: ASCENDING TRIANGLE BREAKOUT
        # =========================================================================
        if not ch_detected and strong_uptrend and prior_gain >= 0.25 and vol_ratio >= 1.50 and close_pos >= 0.65:
            at_detected = False
            for w in [40, 50, 60, 75]:
                if i < w: continue
                w_h = highs[i - w : i]
                w_l = lows[i - w : i]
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
                    is_contracting = (spread_last <= spread_first * 0.65)

                    if is_rising and is_contracting:
                        if c_now > ceil and closes[i-1] <= ceil * 1.010:
                            proposed_sl = round(max(last_low * 0.995, c_now * 0.955), 2)
                            risk_pct = round((c_now - proposed_sl) / c_now * 100.0, 2)
                            t1 = round(c_now * 1.065, 2)
                            t2 = round(c_now * 1.160, 2)
                            breakouts_at.append({
                                'symbol': sym,
                                'pattern': 'ASCENDING_TRIANGLE',
                                'ltp': c_now,
                                'pivot': round(float(ceil), 2),
                                'support_floor': round(float(last_low), 2),
                                'sl_price': proposed_sl,
                                'risk_pct': risk_pct,
                                't1': t1,
                                't2': t2,
                                'vol_surge': vol_ratio,
                                'pct_change': pct_change,
                                'touches': len(r_touches),
                                'higher_lows': len(s_lows)
                            })
                            at_detected = True
                            break
            if at_detected:
                continue

        # =========================================================================
        # 3. ENGINE 4: STRUCTURAL SUPPORT BOUNCE / RETEST
        # =========================================================================
        # Criteria:
        # 1. Stage 2 Trend: c_now > ema50 > ema200
        # 2. Support Retest: Low of today touches within 1.2% of Rising 20 EMA, 50 EMA, or 30-day base high pivot
        # 3. Bullish Reversal Candlestick: Hammer or strong bullish rebound (Close > Open and Close in upper 35% of day range)
        # 4. Volume Expansion: vol_ratio >= 1.20
        # 5. Clear structural stop below support floor (risk between 1.5% and 4.5%)
        if stage2 and not ch_detected and not at_detected:
            # Check support levels: 20 EMA, 50 EMA, or prior 30-day resistance high
            e20 = ema20[i]
            e50 = ema50[i]
            prior_base_h = np.max(highs[max(0, i-35):i-5])

            tested_support = None
            support_name = None

            # Test 20 EMA support
            if abs(l_now - e20) / e20 <= 0.015 and c_now >= e20:
                tested_support = e20
                support_name = "Rising 20-EMA"
            # Test 50 EMA support
            elif abs(l_now - e50) / e50 <= 0.015 and c_now >= e50:
                tested_support = e50
                support_name = "Major 50-EMA"
            # Test Breakout Pivot Polarity (Resistance turned Support)
            elif abs(l_now - prior_base_h) / prior_base_h <= 0.015 and c_now >= prior_base_h:
                tested_support = prior_base_h
                support_name = "Prior Breakout Pivot (Polarity Flip)"

            if tested_support is not None:
                # Reversal candle check
                body = abs(c_now - o_now)
                lower_wick = min(o_now, c_now) - l_now
                upper_wick = h_now - max(o_now, c_now)
                is_bullish_close = c_now > o_now and close_pos >= 0.65
                is_hammer = (lower_wick >= 1.4 * body) and (close_pos >= 0.60) and (upper_wick <= 0.25 * rng)

                if (is_bullish_close or is_hammer) and vol_ratio >= 1.20 and pct_change >= 0.5:
                    proposed_sl = round(max(l_now * 0.995, c_now * 0.955), 2)
                    risk_pct = round((c_now - proposed_sl) / c_now * 100.0, 2)
                    t1 = round(c_now * 1.065, 2)
                    t2 = round(c_now * 1.160, 2)

                    if 1.5 <= risk_pct <= 4.5:
                        support_bounces.append({
                            'symbol': sym,
                            'pattern': 'SUPPORT_BOUNCE',
                            'support_type': support_name,
                            'ltp': c_now,
                            'support_level': round(float(tested_support), 2),
                            'sl_price': proposed_sl,
                            'risk_pct': risk_pct,
                            't1': t1,
                            't2': t2,
                            'vol_surge': vol_ratio,
                            'pct_change': pct_change,
                            'candle_type': 'Hammer' if is_hammer else 'Bullish Rebound'
                        })

    print(f"\nScanned {scanned} liquid stocks across all 3 engines for 05-11-2026.")
    print(f"Engine 1A (Cup & Handle Breakouts)   : {len(breakouts_ch)}")
    print(f"Engine 1B (Ascending Triangle Breakouts): {len(breakouts_at)}")
    print(f"Engine 4  (Structural Support Bounces): {len(support_bounces)}")

    # Sort each by volume surge
    breakouts_ch.sort(key=lambda x: x['vol_surge'], reverse=True)
    breakouts_at.sort(key=lambda x: x['vol_surge'], reverse=True)
    support_bounces.sort(key=lambda x: x['vol_surge'], reverse=True)

    # Save today's output FIRST
    out_payload = {
        'session_date': '2026-11-05',
        'scanned_universe_count': scanned,
        'cup_and_handle': breakouts_ch,
        'ascending_triangle': breakouts_at,
        'support_bounce': support_bounces
    }
    with open('data/today_breakouts_and_support_calls_2026-11-05.json', 'w') as f:
        json.dump(out_payload, f, indent=2)

    print("\n" + "=" * 90)
    print(" 1. CUP AND HANDLE BREAKOUT CALLS (05-11-2026)")
    print("=" * 90)
    for b in breakouts_ch:
        print(f"Symbol: {b['symbol']:<12} | LTP: Rs.{b['ltp']:<8} | Pivot: Rs.{b['pivot']:<8} | Floor: Rs.{b['support_floor']:<8} | SL: Rs.{b['sl_price']:<8} (-{b['risk_pct']}%) | T1: Rs.{b['t1']} | T2: Rs.{b['t2']} | Vol: {b['vol_surge']}x | Chg: {b['pct_change']:+}%")

    print("\n" + "=" * 90)
    print(" 2. ASCENDING TRIANGLE BREAKOUT CALLS (05-11-2026)")
    print("=" * 90)
    for b in breakouts_at:
        print(f"Symbol: {b['symbol']:<12} | LTP: Rs.{b['ltp']:<8} | Pivot: Rs.{b['pivot']:<8} | Floor: Rs.{b['support_floor']:<8} | SL: Rs.{b['sl_price']:<8} (-{b['risk_pct']}%) | T1: Rs.{b['t1']} | T2: Rs.{b['t2']} | Vol: {b['vol_surge']}x | Chg: {b['pct_change']:+}%")

    print("\n" + "=" * 90)
    print(" 3. STRUCTURAL SUPPORT BOUNCE CALLS (05-11-2026)")
    print("=" * 90)
    for b in support_bounces:
        print(f"Symbol: {b['symbol']:<12} | LTP: Rs.{b['ltp']:<8} | Support: {b['support_type']:<30} (Rs.{b['support_level']}) | SL: Rs.{b['sl_price']:<8} (-{b['risk_pct']}%) | T1: Rs.{b['t1']} | Vol: {b['vol_surge']}x | Chg: {b['pct_change']:+}%")

    print("\nResults exported to data/today_breakouts_and_support_calls_2026-11-05.json")

if __name__ == '__main__':
    main()
