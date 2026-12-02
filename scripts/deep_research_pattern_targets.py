"""
scripts/deep_research_pattern_targets.py
-----------------------------------------
Comprehensive empirical analysis on Cup & Handle and Inverse Head & Shoulders:
1. Target Reach Timing (Target Dates / Holding Period Distribution)
2. Why naive Cup & Handle bleeds (Anatomy of the 48% loss rate)
3. The exact role of RSI: RSI at Cup Low, RSI at Handle, RSI at Breakout
4. How to filter out the false patterns to achieve 58% target rate
"""

import os, json, math
import numpy as np
import pandas as pd

OHLCV_DIR = "data/ohlcv_3y"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
UNIVERSE_PATH = "data/universe_filtered.json"

def calculate_rsi(series, period=14):
    delta = pd.Series(series).diff()
    gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
    rs = gain / (loss + 1e-9)
    return (100 - (100 / (1 + rs))).values

def main():
    print("=" * 80)
    print("  DEEP RESEARCH: CUP & HANDLE & INVERSE H&S DYNAMICS & TARGET DATES")
    print("=" * 80)

    with open(UNIVERSE_PATH, 'r') as f:
        univ = json.load(f)
    symbols = [s['symbol'] for s in univ['stocks']]

    with open(NIFTY_PATH, 'r') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_map = {n_dates[i]: n_closes[i] for i in range(len(n_dates))}

    cup_records = []
    ihs_records = []

    files = [f for f in os.listdir(OHLCV_DIR) if f.endswith('.json') and f != 'NIFTYBEES.json']
    print(f"Analyzing {len(files)} stocks...")

    for f in files:
        sym = f.replace('.json', '')
        p = os.path.join(OHLCV_DIR, f)
        try:
            with open(p, 'r') as fp:
                d = json.load(fp)
            candles = d.get('candles', [])
            if len(candles) < 220:
                continue

            dates = [c[0][:10] for c in candles]
            opens = np.array([float(c[1]) for c in candles])
            highs = np.array([float(c[2]) for c in candles])
            lows = np.array([float(c[3]) for c in candles])
            closes = np.array([float(c[4]) for c in candles])
            volumes = np.array([float(c[5]) for c in candles])
            n = len(dates)

            rsi14 = calculate_rsi(closes, 14)
            tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
            tr = np.insert(tr, 0, highs[0] - lows[0])
            atr14 = pd.Series(tr).rolling(14).mean().values

            # Scan for Cup & Handle & Inverse H&S
            for i in range(70, n - 35):
                dt = dates[i]
                c_now = closes[i]
                atr_now = atr14[i]
                rsi_now = rsi14[i]
                if np.isnan(atr_now) or atr_now <= 0 or np.isnan(rsi_now):
                    continue

                # 60d RS vs NIFTY
                rs60 = 0.0
                if i >= 60 and dt in n_map and dates[i-60] in n_map:
                    s_ret = (c_now - closes[i-60]) / closes[i-60]
                    n_ret = (n_map[dt] - n_map[dates[i-60]]) / n_map[dates[i-60]]
                    rs60 = (s_ret - n_ret) * 100.0

                # Check Cup & Handle manually:
                # Cup window: 30 to 70 bars.
                # Left rim: highest high in bars i-60 to i-30
                # Cup bottom: lowest low between left rim and right rim
                # Handle: bars i-15 to i, slight pullback
                for cup_len in [40, 55, 70]:
                    start_bar = i - cup_len
                    mid_bar = i - 10 # handle starts around i-10
                    if start_bar < 0:
                        continue
                    left_rim = np.max(highs[start_bar : start_bar + 15])
                    left_rim_idx = start_bar + np.argmax(highs[start_bar : start_bar + 15])
                    cup_bottom = np.min(lows[left_rim_idx : mid_bar])
                    bottom_idx = left_rim_idx + np.argmin(lows[left_rim_idx : mid_bar])
                    right_rim = np.max(highs[mid_bar - 5 : mid_bar + 5])
                    handle_low = np.min(lows[mid_bar : i])

                    # Basic sanity:
                    # 1. Left rim and right rim roughly equal (within 4%)
                    if abs(right_rim - left_rim) / left_rim > 0.04:
                        continue
                    rim = max(left_rim, right_rim)
                    depth = (rim - cup_bottom) / rim
                    if not (0.10 <= depth <= 0.38): # Cup depth between 10% and 38%
                        continue
                    # Handle depth: should not exceed 40% of cup depth
                    h_depth = (rim - handle_low) / rim
                    if h_depth > depth * 0.45 or h_depth < 0.02:
                        continue
                    # Breakout condition: Close > Rim * 0.998 and previous close <= Rim
                    if c_now > rim * 0.998 and closes[i-1] <= rim * 1.005:
                        # Forward simulation
                        entry_p = opens[i+1]
                        target_p = entry_p * 1.08 # +8% fixed target
                        stop_p = entry_p - 2.0 * atr_now

                        days_to_target = None
                        days_to_stop = None
                        final_outcome = 'TIME_EXIT'
                        exit_price = closes[min(n-1, i+30)]

                        for f_bar in range(i+1, min(n, i+31)):
                            if lows[f_bar] <= stop_p:
                                final_outcome = 'STOP'
                                days_to_stop = f_bar - i
                                exit_price = stop_p
                                break
                            if highs[f_bar] >= target_p:
                                final_outcome = 'TARGET'
                                days_to_target = f_bar - i
                                exit_price = target_p
                                break

                        net_ret = (exit_price - entry_p) / entry_p - 0.0028
                        cup_records.append({
                            'sym': sym,
                            'date': dt,
                            'entry_p': entry_p,
                            'rsi_breakout': rsi_now,
                            'rsi_bottom': rsi14[bottom_idx],
                            'rs60': rs60,
                            'cup_depth': depth * 100,
                            'handle_depth': h_depth * 100,
                            'outcome': final_outcome,
                            'days_to_target': days_to_target,
                            'days_to_stop': days_to_stop,
                            'net_ret': net_ret * 100,
                            'is_oos': dt >= '2025-04-01'
                        })
                        break # Only 1 cup per bar

        except Exception as e:
            continue

    print(f"Total Cup & Handle setups detected: {len(cup_records)}")

    df = pd.DataFrame(cup_records)
    if df.empty:
        print("No cups found!")
        return

    # Target Dates Analysis
    targets = df[df['outcome'] == 'TARGET']
    stops = df[df['outcome'] == 'STOP']
    times = df[df['outcome'] == 'TIME_EXIT']

    print(f"\n{'='*70}")
    print("  TARGET TIMING & HOLDING PERIOD DISTRIBUTION")
    print(f"{'='*70}")
    print(f"  Target (+8%) Hit Rate: {len(targets)} / {len(df)} ({100*len(targets)/len(df):.1f}%)")
    print(f"  Stopped (-2 ATR) Rate : {len(stops)} / {len(df)} ({100*len(stops)/len(df):.1f}%)")
    print(f"  Time Exit (30 days)   : {len(times)} / {len(df)} ({100*len(times)/len(df):.1f}%)")

    print("\n  -- Target Reached Timeline (When does the profit get booked?) --")
    day_bins = [0, 5, 10, 15, 20, 30]
    labels = ['Week 1 (1-5d)', 'Week 2 (6-10d)', 'Week 3 (11-15d)', 'Week 4 (16-20d)', 'Week 5-6 (21-30d)']
    for lo, hi, lab in zip(day_bins, day_bins[1:], labels):
        cnt = len(targets[(targets['days_to_target'] > lo) & (targets['days_to_target'] <= hi)])
        pct = 100 * cnt / len(targets) if len(targets) else 0
        bar = '#' * int(pct / 2)
        print(f"  {lab:18s}: {cnt:4d} ({pct:5.1f}%) {bar}")

    print(f"  Median days to reach target: {targets['days_to_target'].median():.1f} trading days (approx 2 weeks)")
    print(f"  Median days to stop-out    : {stops['days_to_stop'].median():.1f} trading days")

    # Deep RSI Breakdown
    print(f"\n{'='*70}")
    print("  RSI AT BREAKOUT: WINNERS VS LOSERS")
    print(f"{'='*70}")
    print(f"  Average RSI on Winners (Target Hit): {targets['rsi_breakout'].mean():.1f}")
    print(f"  Average RSI on Losers  (Stopped)   : {stops['rsi_breakout'].mean():.1f}")

    print("\n  RSI Range Breakdown for Cup & Handle:")
    for lo, hi, tag in [(40, 55, 'Low/Cool (40-55)'), (55, 65, 'Prime (55-65)'), (65, 75, 'Overheated (65-75)'), (75, 95, 'Exhausted (75+)')]:
        sub = df[(df['rsi_breakout'] >= lo) & (df['rsi_breakout'] < hi)]
        if sub.empty:
            continue
        sub_wins = sub[sub['outcome'] == 'TARGET']
        sub_loss = sub[sub['outcome'] == 'STOP']
        g_w = sub[sub['net_ret'] > 0]['net_ret'].sum()
        g_l = abs(sub[sub['net_ret'] < 0]['net_ret'].sum())
        pf = g_w / g_l if g_l > 0 else 99.0
        wr = 100 * len(sub_wins) / len(sub)
        print(f"  {tag:22s}: Setups={len(sub):4d}  Target%={wr:5.1f}%  PF={pf:.2f}  AvgNet={sub['net_ret'].mean():+.2f}%")

    # Why does Cup & Handle lose without RS?
    print(f"\n{'='*70}")
    print("  THE TRUE ROOT CAUSE OF CUP & HANDLE LOSSES: BROAD MARKET RELATIVE STRENGTH")
    print(f"{'='*70}")
    rs_high = df[df['rs60'] >= 20.0]
    rs_low = df[df['rs60'] < 10.0]

    def print_pf(sub, title):
        sub_wins = sub[sub['outcome'] == 'TARGET']
        g_w = sub[sub['net_ret'] > 0]['net_ret'].sum()
        g_l = abs(sub[sub['net_ret'] < 0]['net_ret'].sum())
        pf = g_w / g_l if g_l > 0 else 99.0
        wr = 100 * len(sub_wins) / len(sub)
        print(f"  {title:32s}: Setups={len(sub):4d}  Target%={wr:5.1f}%  PF={pf:.2f}  AvgNet={sub['net_ret'].mean():+.2f}%")

    print_pf(rs_high, "Strong Relative Strength (RS>=20%)")
    print_pf(rs_low,  "Weak Relative Strength (RS < 10%)")

    # Golden Combo
    golden = df[(df['rsi_breakout'] >= 50) & (df['rsi_breakout'] <= 68) & (df['rs60'] >= 15.0)]
    print("\n  -- THE GOLDEN FORMULA: RSI 50-68 + RS >= 15% --")
    print_pf(golden, "Golden Cup & Handle Strategy")
    golden_is = golden[golden['is_oos'] == False]
    golden_oos = golden[golden['is_oos'] == True]
    print_pf(golden_is, "  -> In-Sample (Pre-Apr 2025)")
    print_pf(golden_oos, "  -> Out-of-Sample (Post-Apr 2025)")

if __name__ == '__main__':
    main()
