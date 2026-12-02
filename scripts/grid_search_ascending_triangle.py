import os, json, glob, math
import numpy as np
import pandas as pd
from concurrent.futures import ProcessPoolExecutor

FRICTION = 0.0028 # 0.28% roundtrip Zerodha delivery friction
OHLCV_DIR = 'data/ohlcv_3y'
NIFTY_PATH = 'data/ohlcv_3y/NIFTYBEES.json'

# Load NIFTY 50 EMA Regime Filter
n_candles = json.load(open(NIFTY_PATH))['candles']
n_dates = [c[0] for c in n_candles]
n_closes = [float(c[4]) for c in n_candles]
n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
n_map = {dt: {'close': cl, 'bull': cl >= em} for dt, cl, em in zip(n_dates, n_closes, n_ema50)}

def extract_candidates_from_stock(fpath):
    """
    Extracts all potential geometric Ascending Triangle candidate patterns with their raw features:
    - length (bars)
    - angle/slope (% rise per bar between L1 and L2)
    - normalized angle (degrees based on ATR-normalized price changes)
    - compression ratio (depth2 / depth1)
    - ceiling touch count
    - apex volume ratio (apex_vol / base_vol)
    - breakout volume ratio (v_now / avg_v)
    - distance from 52-week high
    - trade outcome (PnL, win, bars_held, exit_reason)
    """
    sym = os.path.basename(fpath).replace('.json', '')
    try:
        data = json.load(open(fpath))
        candles = data['candles']
        if len(candles) < 200: return []
        
        dates = [x[0] for x in candles]
        opens = np.array([float(x[1]) for x in candles])
        highs = np.array([float(x[2]) for x in candles])
        lows = np.array([float(x[3]) for x in candles])
        closes = np.array([float(x[4]) for x in candles])
        vols = np.array([float(x[5]) for x in candles])
        n = len(dates)

        ema20 = pd.Series(closes).ewm(span=20).mean().values
        ema50 = pd.Series(closes).ewm(span=50).mean().values
        ema200 = pd.Series(closes).ewm(span=200).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values

        # ATR 14
        tr = np.zeros(n)
        tr[0] = highs[0] - lows[0]
        for k in range(1, n):
            tr[k] = max(highs[k] - lows[k], abs(highs[k] - closes[k-1]), abs(lows[k] - closes[k-1]))
        atr14 = pd.Series(tr).rolling(14).mean().values

        candidates = []

        for i in range(85, n - 26):
            dt = dates[i]
            if dt not in n_map or not n_map[dt]['bull']: continue

            c_now = closes[i]
            v_now = vols[i]
            avg_v = vol_sma20[i - 1]
            if np.isnan(avg_v) or avg_v <= 0 or v_now < avg_v * 1.30: continue

            # Base Stage 2 Trend Check
            if c_now < ema50[i] or ema20[i] < ema50[i] or c_now > ema200[i] * 1.45: continue

            rng = highs[i] - lows[i]
            if rng <= 0 or (highs[i] - c_now) / rng > 0.35: continue

            # Prior advance
            if i >= 100:
                min_prior = np.min(lows[max(0, i - 100) : max(1, i - 25)])
                if (closes[i] - min_prior) / min_prior < 0.20: continue
            else: continue

            high_52w = np.max(highs[max(0, i - 250) : i + 1])
            dist_52w = (high_52w - c_now) / high_52w
            upper_wick = (highs[i] - c_now) / rng
            vol_ratio = v_now / avg_v

            # Scan multiple candidate lengths
            for win_len in [18, 25, 35, 45, 60, 75, 90]:
                start_idx = i - win_len
                if start_idx < 10: continue

                # Identify swing peaks (2-bar local extrema)
                peaks = []
                for p in range(start_idx + 2, i - 2):
                    if highs[p] >= highs[p - 1] and highs[p] >= highs[p - 2] and \
                       highs[p] >= highs[p + 1] and highs[p] >= highs[p + 2]:
                        peaks.append((p, highs[p]))

                if len(peaks) < 2: continue
                res_ceiling = max(p[1] for p in peaks)
                touching_peaks = [p for p in peaks if p[1] >= res_ceiling * 0.988]
                if len(touching_peaks) < 2: continue
                if touching_peaks[-1][0] - touching_peaks[0][0] < 6: continue

                # Identify swing troughs
                troughs = []
                for t in range(start_idx + 2, i - 1):
                    if lows[t] <= lows[t - 1] and lows[t] <= lows[t - 2] and \
                       lows[t] <= lows[t + 1] and lows[t] <= lows[min(t + 2, i - 1)]:
                        troughs.append((t, lows[t]))

                if len(troughs) < 2: continue
                l1 = troughs[0]
                valid_l2 = None
                for t in range(1, len(troughs)):
                    # Must be separated and ascending
                    if troughs[t][0] - l1[0] >= 5 and troughs[t][1] > l1[1] * 1.010:
                        valid_l2 = troughs[t]
                        break

                if not valid_l2: continue

                depth1 = (res_ceiling - l1[1]) / res_ceiling
                depth2 = (res_ceiling - valid_l2[1]) / res_ceiling
                if depth1 < 0.05 or depth1 > 0.35: continue

                # Calculate Angle / Slope Metrics
                delta_bars = valid_l2[0] - l1[0]
                pct_price_rise = (valid_l2[1] - l1[1]) / l1[1]
                slope_pct_per_bar = pct_price_rise / delta_bars * 100.0 # e.g. 0.5% per bar

                # ATR-normalized angle in degrees
                avg_atr = atr14[i] if not np.isnan(atr14[i]) and atr14[i] > 0 else (c_now * 0.02)
                atr_rise = (valid_l2[1] - l1[1]) / avg_atr
                # Normalized angle: delta_atr vs delta_bars
                angle_deg = math.degrees(math.atan2(atr_rise, delta_bars))

                # VDU into apex
                mid_idx = (start_idx + i) // 2
                base_vol = np.mean(vols[start_idx : mid_idx])
                apex_vol = np.mean(vols[mid_idx : i])
                vdu_ratio = apex_vol / base_vol if base_vol > 0 else 1.0

                if c_now > res_ceiling and closes[i - 1] <= res_ceiling * 1.010:
                    # Evaluate Trade Outcome
                    next_o = opens[i + 1]
                    entry_p = res_ceiling * 1.018 if next_o > res_ceiling * 1.030 else next_o
                    entry_p_fric = entry_p * (1.0 + FRICTION / 2.0)
                    cur_stop = max(valid_l2[1] * 0.995, entry_p_fric * 0.955)

                    t1 = entry_p_fric * 1.065
                    t2 = entry_p_fric * 1.160
                    t1_hit = False
                    trade_pnl = None

                    for k in range(i + 1, min(i + 26, n)):
                        o_k, h_k, l_k, c_k = opens[k], highs[k], lows[k], closes[k]

                        if k == i + 1 and l_k <= cur_stop:
                            exit_p = min(cur_stop, c_k)
                            trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                            break
                        if o_k < cur_stop or l_k <= cur_stop:
                            exit_p = o_k if o_k < cur_stop else cur_stop
                            trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                            break
                        if not t1_hit and h_k >= t1:
                            t1_hit = True
                            cur_stop = max(cur_stop, entry_p_fric * 1.005)
                        if t1_hit and h_k >= t2:
                            exit_p = t2
                            trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                            break
                        if k == min(i + 25, n - 1):
                            exit_p = c_k
                            trade_pnl = (exit_p * (1.0 - FRICTION / 2.0) - entry_p_fric) / entry_p_fric
                            break

                    if trade_pnl is not None:
                        candidates.append({
                            'symbol': sym,
                            'date_idx': i,
                            'signal_date': dates[i],
                            'win_len': win_len,
                            'angle_deg': round(angle_deg, 1),
                            'slope_pct_per_bar': round(slope_pct_per_bar, 2),
                            'compression_ratio': round(depth2 / depth1, 2),
                            'touch_count': len(touching_peaks),
                            'vdu_ratio': round(vdu_ratio, 2),
                            'vol_ratio': round(vol_ratio, 2),
                            'dist_52w': round(dist_52w, 3),
                            'upper_wick': round(upper_wick, 2),
                            'pnl': trade_pnl,
                            'win': trade_pnl > 0
                        })
                        break # Take best window match for this trigger bar

        return candidates
    except Exception as e:
        return []

if __name__ == '__main__':
    files = glob.glob(os.path.join(OHLCV_DIR, '*.json'))
    print(f"Extracting candidate Ascending Triangles across {len(files)} stocks...")
    with ProcessPoolExecutor() as executor:
        results = list(executor.map(extract_candidates_from_stock, files))

    raw_candidates = [c for sub in results for c in sub]
    print(f"Total raw candidate events extracted: {len(raw_candidates)}\n")

    # Enforce 35-bar spacing per symbol so we test a realistic portfolio
    df = pd.DataFrame(raw_candidates)
    df = df.sort_values(by=['symbol', 'date_idx'])
    filtered_rows = []
    for sym, group in df.groupby('symbol'):
        last_idx = -999
        for _, row in group.iterrows():
            if row['date_idx'] - last_idx >= 35:
                filtered_rows.append(row)
                last_idx = row['date_idx']
    df = pd.DataFrame(filtered_rows)
    print(f"Independent non-overlapping setup count: {len(df)}")

    # =========================================================================
    # GRID SEARCH 1: FORMATION LENGTH (win_len)
    # =========================================================================
    print("\n" + "="*80)
    print(" 1. GRID SEARCH: FORMATION LENGTH (win_len in trading days)")
    print("="*80)
    for length_bucket in [(15, 25, 'Short (18-25 days)'), (26, 45, 'Medium (30-45 days)'), (46, 70, 'Intermediate (50-65 days)'), (71, 100, 'Long Base (75-90 days)')]:
        sub = df[(df['win_len'] >= length_bucket[0]) & (df['win_len'] <= length_bucket[1])]
        if len(sub) == 0: continue
        wins = sub[sub['win']]
        losses = sub[~sub['win']]
        wr = len(wins) / len(sub) * 100
        gp = wins['pnl'].sum()
        gl = abs(losses['pnl'].sum())
        pf = gp / gl if gl > 0 else 0
        cum = sub['pnl'].sum() * 100
        print(f"  {length_bucket[2].ljust(28)}: Trades={len(sub):4d} | WR={wr:.1f}% | PF={pf:.2f} | Cum PnL={cum:+.1f}%")

    # =========================================================================
    # GRID SEARCH 2: SUPPORT LINE ANGLE / SLOPE (Normalized Degrees)
    # =========================================================================
    print("\n" + "="*80)
    print(" 2. GRID SEARCH: SUPPORT TRENDLINE ANGLE (ATR-Normalized Degrees)")
    print("="*80)
    angle_buckets = [
        (0, 15, 'Very Shallow (0 - 15 deg)'),
        (15, 30, 'Optimal Shallow-Medium (15 - 30 deg)'),
        (30, 45, 'Standard Institutional (30 - 45 deg)'),
        (45, 60, 'Aggressive Steep (45 - 60 deg)'),
        (60, 90, 'Hyper-Parabolic (> 60 deg)')
    ]
    for ab in angle_buckets:
        sub = df[(df['angle_deg'] >= ab[0]) & (df['angle_deg'] < ab[1])]
        if len(sub) == 0: continue
        wins = sub[sub['win']]
        losses = sub[~sub['win']]
        wr = len(wins) / len(sub) * 100
        gp = wins['pnl'].sum()
        gl = abs(losses['pnl'].sum())
        pf = gp / gl if gl > 0 else 0
        cum = sub['pnl'].sum() * 100
        print(f"  {ab[2].ljust(38)}: Trades={len(sub):4d} | WR={wr:.1f}% | PF={pf:.2f} | Cum PnL={cum:+.1f}%")

    # =========================================================================
    # GRID SEARCH 3: COMPRESSION RATIO (Apex Coiling)
    # =========================================================================
    print("\n" + "="*80)
    print(" 3. GRID SEARCH: APEX COMPRESSION RATIO (Depth2 / Depth1)")
    print("="*80)
    comp_buckets = [
        (0.10, 0.45, 'Tight Coiling (Depth2 <= 0.45 * Depth1)'),
        (0.45, 0.65, 'Optimal Coiling (Depth2 0.45 - 0.65 * Depth1)'),
        (0.65, 0.80, 'Loose Coiling (Depth2 0.65 - 0.80 * Depth1)'),
        (0.80, 1.00, 'Flat/No Coiling (Depth2 > 0.80 * Depth1)')
    ]
    for cb in comp_buckets:
        sub = df[(df['compression_ratio'] >= cb[0]) & (df['compression_ratio'] < cb[1])]
        if len(sub) == 0: continue
        wins = sub[sub['win']]
        losses = sub[~sub['win']]
        wr = len(wins) / len(sub) * 100
        gp = wins['pnl'].sum()
        gl = abs(losses['pnl'].sum())
        pf = gp / gl if gl > 0 else 0
        cum = sub['pnl'].sum() * 100
        print(f"  {cb[2].ljust(48)}: Trades={len(sub):4d} | WR={wr:.1f}% | PF={pf:.2f} | Cum PnL={cum:+.1f}%")

    # =========================================================================
    # GRID SEARCH 4: MULTI-FACTOR OPTIMAL COMBINATION
    # =========================================================================
    print("\n" + "="*80)
    print(" 4. MULTI-FACTOR OPTIMAL COMBINATIONS (Angle + Length + Volume + 52W)")
    print("="*80)
    
    combos = [
        ("Institutional Grade A: Len 25-60, Angle 15-45 deg, Vol >= 1.7x, 52W <= 10%", 
         (df['win_len'] >= 25) & (df['win_len'] <= 60) & (df['angle_deg'] >= 15) & (df['angle_deg'] <= 45) & (df['vol_ratio'] >= 1.7) & (df['dist_52w'] <= 0.10) & (df['compression_ratio'] <= 0.70)),
        
        ("Institutional Grade B: Len 20-45, Angle 20-50 deg, Vol >= 1.5x, 52W <= 15%", 
         (df['win_len'] >= 20) & (df['win_len'] <= 45) & (df['angle_deg'] >= 20) & (df['angle_deg'] <= 50) & (df['vol_ratio'] >= 1.5) & (df['dist_52w'] <= 0.15) & (df['compression_ratio'] <= 0.75)),

        ("Institutional Grade C (Ultra-Tight Apex): Len 25-60, Angle 15-40 deg, Comp <= 0.55, Vol >= 1.8x, 52W <= 10%", 
         (df['win_len'] >= 25) & (df['win_len'] <= 60) & (df['angle_deg'] >= 15) & (df['angle_deg'] <= 40) & (df['compression_ratio'] <= 0.55) & (df['vol_ratio'] >= 1.8) & (df['dist_52w'] <= 0.10)),

        ("Loose/Standard Screener: All Lengths, Any Angle, Vol >= 1.3x, No 52W Check",
         (df['vol_ratio'] >= 1.3)),

        ("Institutional Sweet Spot: Multi-Month Base (45-90d), Gentle Slope (2-16 deg), Vol >= 1.5x, 52W <= 12%",
         (df['win_len'] >= 45) & (df['win_len'] <= 90) & (df['angle_deg'] >= 2.0) & (df['angle_deg'] <= 16.0) & (df['vol_ratio'] >= 1.5) & (df['dist_52w'] <= 0.12))
    ]

    for name, cond in combos:
        sub = df[cond]
        if len(sub) == 0: continue
        wins = sub[sub['win']]
        losses = sub[~sub['win']]
        wr = len(wins) / len(sub) * 100
        gp = wins['pnl'].sum()
        gl = abs(losses['pnl'].sum())
        pf = gp / gl if gl > 0 else 0
        cum = sub['pnl'].sum() * 100
        print(f"\n{name}")
        print(f"  -> Trades: {len(sub):4d} (~{len(sub)/(3*52):.1f}/week) | WR: {wr:.2f}% | Profit Factor: {pf:.2f} | Net Return: {cum:+.1f}%")
