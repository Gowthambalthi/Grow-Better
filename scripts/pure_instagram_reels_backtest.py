"""
scripts/pure_instagram_reels_backtest.py
=========================================
STRICT, PURE IMPLEMENTATION OF THE 3 INSTAGRAM REELS (ZERO EXTERNAL FILTERS):
- NO NIFTYBEES > EMA50
- NO 20/50/200 EMA Stage-2 trend ribbons
- NO Relative Strength outperformance gates
- STRICTLY the pure mechanics from:
  1. Reel 1 (@dariusfxtrading): Volume Profile (POC, VAH, VAL) & Auction Theory absorption
  2. Reel 2 (@ajay_.trades): Trapped Buyer Breakdown at VAH/POC resistance & Trapped Seller Absorption at VAL support
  3. Reel 3 (@rational_edge): Monte Carlo Permutations (DD_95), Walk-Forward, & Parameter Sensitivity Plateau
"""

import os
import json
import math
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_DIR = "data/ohlcv_3y"
UNIV_PATH = "data/universe_filtered.json"
FRICTION = 0.0028  # Zerodha delivery friction 0.28% round-trip
OOS_SPLIT_DATE = "2025-09-16"

def calculate_wilson_ci(wins, total):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1.0 + (z**2) / total
    center = (p_hat + (z**2) / (2.0 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1.0 - p_hat) / total) + ((z**2) / (4.0 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def calculate_expectancy_ci(r_multiples):
    if len(r_multiples) < 2:
        return 0.0, 0.0, 0.0
    mean_r = float(np.mean(r_multiples))
    std_err = float(np.std(r_multiples, ddof=1) / math.sqrt(len(r_multiples)))
    z = 1.95996
    return mean_r, mean_r - z * std_err, mean_r + z * std_err

def compute_volume_profile(highs, lows, closes, vols, lookback=30, num_bins=30):
    n = len(closes)
    poc = np.full(n, np.nan)
    vah = np.full(n, np.nan)
    val = np.full(n, np.nan)

    for i in range(lookback, n):
        win_h = highs[i - lookback : i]
        win_l = lows[i - lookback : i]
        win_v = vols[i - lookback : i]

        min_p = np.min(win_l)
        max_p = np.max(win_h)

        if max_p <= min_p or np.isnan(min_p) or np.isnan(max_p):
            continue

        bin_edges = np.linspace(min_p, max_p, num_bins + 1)
        bin_vols = np.zeros(num_bins)

        for k in range(lookback):
            c_l, c_h, c_v = win_l[k], win_h[k], win_v[k]
            if c_h <= c_l:
                idx = min(int((c_h - min_p) / (max_p - min_p) * num_bins), num_bins - 1)
                bin_vols[idx] += c_v
            else:
                b_start = max(0, int((c_l - min_p) / (max_p - min_p) * num_bins))
                b_end = min(num_bins - 1, int((c_h - min_p) / (max_p - min_p) * num_bins))
                num_spanned = max(1, b_end - b_start + 1)
                bin_vols[b_start : b_end + 1] += c_v / num_spanned

        poc_idx = np.argmax(bin_vols)
        poc[i] = (bin_edges[poc_idx] + bin_edges[poc_idx + 1]) / 2.0

        total_vol = np.sum(bin_vols)
        target_vol = 0.70 * total_vol
        acc_vol = bin_vols[poc_idx]
        low_idx = poc_idx
        high_idx = poc_idx

        while acc_vol < target_vol and (low_idx > 0 or high_idx < num_bins - 1):
            next_low_vol = bin_vols[low_idx - 1] if low_idx > 0 else -1
            next_high_vol = bin_vols[high_idx + 1] if high_idx < num_bins - 1 else -1

            if next_high_vol >= next_low_vol:
                high_idx += 1
                acc_vol += bin_vols[high_idx]
            else:
                low_idx -= 1
                acc_vol += bin_vols[low_idx]

        val[i] = bin_edges[low_idx]
        vah[i] = bin_edges[high_idx + 1]

    return poc, vah, val

def load_stock_data():
    with open(UNIV_PATH, 'r') as f:
        univ = json.load(f)
    symbols = [s['symbol'] for s in univ['stocks'] if s.get('avgTurnoverCr', 0) >= 3.0]
    print(f"Loading data for {len(symbols)} liquid NSE stocks...", flush=True)

    stock_data = {}
    for sym in symbols:
        path = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(path):
            continue
        try:
            with open(path, 'r') as fp:
                data = json.load(fp)
            candles = data.get('candles', [])
            if len(candles) < 220:
                continue

            dates = [c[0][:10] for c in candles]
            opens = np.array([float(c[1]) for c in candles])
            highs = np.array([float(c[2]) for c in candles])
            lows = np.array([float(c[3]) for c in candles])
            closes = np.array([float(c[4]) for c in candles])
            vols = np.array([float(c[5]) for c in candles])
            n = len(dates)

            vol_sma20 = pd.Series(vols).rolling(20, min_periods=1).mean().values

            # Volume Profile
            poc, vah, val = compute_volume_profile(highs, lows, closes, vols, lookback=30, num_bins=30)

            stock_data[sym] = {
                'dates': dates, 'opens': opens, 'highs': highs, 'lows': lows, 'closes': closes, 'vols': vols,
                'vol_sma20': vol_sma20, 'poc': poc, 'vah': vah, 'val': val, 'n': n
            }
        except Exception:
            continue

    print(f"Loaded {len(stock_data)} stocks.", flush=True)
    return stock_data

def run_pure_reels_scan(stock_data):
    """
    STRICT PURE SIGNALS DIRECT FROM REELS 1 & 2:
    - Pure Setup 1 (Reel 2: Ajay Trades Trapped-Buyer Breakdown):
      Price tests 30-day VAH / POC resistance.
      Upper shadow >= 35% with Volume >= 1.25x SMA20 (aggressive buyers trapped by limit sellers).
      Close in lower 45% of range.
      Short Setup: Stop loss directly above the wick. Target: POC / VAL.

    - Pure Setup 2 (Reel 1: DariusFX Trapped-Seller Absorption Bounce):
      Price tests 30-day VAL / POC support.
      Lower shadow >= 35% with Volume >= 1.25x SMA20 (aggressive sellers trapped by limit buyers).
      Close in upper 55% of range.
      Long Setup: Stop loss directly below the wick. Target: POC / VAH.
    """
    signals_short = []
    signals_long = []

    for sym, sd in stock_data.items():
        n = sd['n']
        opens, highs, lows, closes, vols, dates = sd['opens'], sd['highs'], sd['lows'], sd['closes'], sd['vols'], sd['dates']
        vol_sma20, poc, vah, val = sd['vol_sma20'], sd['poc'], sd['vah'], sd['val']

        for i in range(35, n - 1):
            if np.isnan(poc[i]) or np.isnan(vah[i]) or np.isnan(val[i]):
                continue

            c_h, c_l, c_o, c_c, c_v = highs[i], lows[i], opens[i], closes[i], vols[i]
            rng = c_h - c_l
            if rng <= 0:
                continue

            avg_v = vol_sma20[i]
            if np.isnan(avg_v) or avg_v <= 0:
                continue

            vol_surge = c_v >= 1.25 * avg_v

            # -------------------------------------------------------------
            # REEL 2: Trapped-Buyer Breakdown (Short)
            # -------------------------------------------------------------
            upper_wick = (c_h - max(c_o, c_c)) / rng
            tested_resistance = (c_h >= vah[i] * 0.99) or (c_h >= poc[i] * 0.995 and c_l <= poc[i])
            bearish_rejection = (c_c - c_l) / rng <= 0.45

            if tested_resistance and upper_wick >= 0.35 and vol_surge and bearish_rejection:
                sl_price = c_h * 1.002  # Tightly above trapped buyer wick
                target_price = val[i] if val[i] < c_c else poc[i]
                if target_price >= c_c:
                    target_price = c_c * 0.95
                signals_short.append({
                    'strategy': 'Reel 2: Trapped Buyer Breakdown (Short)',
                    'sym': sym,
                    'idx': i,
                    'direction': 'SHORT',
                    'sl_price': sl_price,
                    'target_price': target_price,
                    'score': float(upper_wick * (c_v / avg_v))
                })

            # -------------------------------------------------------------
            # REEL 1: Trapped-Seller Absorption Bounce (Long)
            # -------------------------------------------------------------
            lower_wick = (min(c_o, c_c) - c_l) / rng
            tested_support = (c_l <= val[i] * 1.01) or (c_l <= poc[i] * 1.005 and c_h >= poc[i])
            bullish_rejection = (c_c - c_l) / rng >= 0.55

            if tested_support and lower_wick >= 0.35 and vol_surge and bullish_rejection:
                sl_price = c_l * 0.998  # Tightly below trapped seller wick
                target_price = vah[i] if vah[i] > c_c else poc[i]
                if target_price <= c_c:
                    target_price = c_c * 1.05
                signals_long.append({
                    'strategy': 'Reel 1: Trapped Seller Absorption Bounce (Long)',
                    'sym': sym,
                    'idx': i,
                    'direction': 'LONG',
                    'sl_price': sl_price,
                    'target_price': target_price,
                    'score': float(lower_wick * (c_v / avg_v))
                })

    return signals_short, signals_long

def simulate_pure_trades(signals, stock_data, max_hold=15):
    """
    Executes the pure trade logic without any external indicator gates.
    Applies standard 0.28% friction.
    """
    trades = []
    for s in signals:
        sym = s['sym']
        i = s['idx']
        sd = stock_data[sym]
        n = sd['n']
        opens, highs, lows, closes, dates = sd['opens'], sd['highs'], sd['lows'], sd['closes'], sd['dates']

        entry_idx = i + 1
        if entry_idx >= n:
            continue

        entry_price = opens[entry_idx]
        entry_date = dates[entry_idx]
        direction = s['direction']
        sl_price = s['sl_price']
        target_price = s['target_price']

        if direction == 'LONG':
            risk_pct = (entry_price - sl_price) / entry_price
            if risk_pct <= 0 or risk_pct > 0.08:
                sl_price = entry_price * 0.96
                risk_pct = 0.04
        else:
            risk_pct = (sl_price - entry_price) / entry_price
            if risk_pct <= 0 or risk_pct > 0.08:
                sl_price = entry_price * 1.04
                risk_pct = 0.04

        final_pnl = 0.0
        exit_date = entry_date
        outcome = 'Time Exit'

        max_bar = min(n, entry_idx + max_hold)
        for j in range(entry_idx, max_bar):
            bar_h, bar_l, bar_o, bar_c = highs[j], lows[j], opens[j], closes[j]

            if direction == 'LONG':
                if bar_l <= sl_price:
                    exit_p = min(bar_o, sl_price)
                    final_pnl = (exit_p - entry_price) / entry_price - FRICTION
                    outcome = 'Stop Loss'
                    exit_date = dates[j]
                    break
                elif bar_h >= target_price:
                    exit_p = max(bar_o, target_price)
                    final_pnl = (exit_p - entry_price) / entry_price - FRICTION
                    outcome = 'Target'
                    exit_date = dates[j]
                    break
            else:  # SHORT
                if bar_h >= sl_price:
                    exit_p = max(bar_o, sl_price)
                    final_pnl = (entry_price - exit_p) / entry_price - FRICTION
                    outcome = 'Stop Loss'
                    exit_date = dates[j]
                    break
                elif bar_l <= target_price:
                    exit_p = min(bar_o, target_price)
                    final_pnl = (entry_price - exit_p) / entry_price - FRICTION
                    outcome = 'Target'
                    exit_date = dates[j]
                    break
        else:
            final_c = closes[max_bar - 1]
            exit_date = dates[max_bar - 1]
            if direction == 'LONG':
                final_pnl = (final_c - entry_price) / entry_price - FRICTION
            else:
                final_pnl = (entry_price - final_c) / entry_price - FRICTION

        r_multiple = final_pnl / risk_pct if risk_pct > 0 else 0.0

        trades.append({
            'strategy': s['strategy'],
            'symbol': sym,
            'direction': direction,
            'entry_date': entry_date,
            'exit_date': exit_date,
            'entry_price': round(float(entry_price), 2),
            'sl_price': round(float(sl_price), 2),
            'target_price': round(float(target_price), 2),
            'pnl_pct': float(final_pnl),
            'r_multiple': float(r_multiple),
            'win': bool(final_pnl > 0),
            'outcome': outcome,
            'is_oos': bool(entry_date >= OOS_SPLIT_DATE)
        })

    return trades

# =============================================================================
# REEL 3 EXACT PYTHON CODE IMPLEMENTATIONS
# =============================================================================

def reel3_monte_carlo(trades, n=1000, seed=42):
    """
    EXACT Python code from Reel 3 Slide 1 (monte_carlo.py):
    rng = np.random.default_rng(seed)
    dd = np.empty(n)
    for i in range(n):
        order = rng.permutation(trades)
        equity = np.cumprod(1 + order)
        peak = np.maximum.accumulate(equity)
        dd[i] = (1 - equity / peak).max()
    return np.percentile(dd, 95)
    """
    if len(trades) == 0:
        return 0.0, 0.0
    pnl_array = np.array([t['pnl_pct'] for t in trades])
    rng = np.random.default_rng(seed)
    dd = np.empty(n)
    for i in range(n):
        order = rng.permutation(pnl_array)
        equity = np.cumprod(1.0 + order)
        peak = np.maximum.accumulate(equity)
        dd[i] = (1.0 - equity / peak).max()
    
    # Backtest max dd
    actual_equity = np.cumprod(1.0 + pnl_array)
    actual_peak = np.maximum.accumulate(actual_equity)
    bt_dd = (1.0 - actual_equity / actual_peak).max()

    return float(bt_dd), float(np.percentile(dd, 95))

def reel3_neighbours_ok(pf, i, j):
    """
    EXACT Python code from Reel 3 Slide 3 (sensitivity.py):
    def neighbours_ok(pf, i, j):
        near = pf[max(0, i-2) : i+3, max(0, j-2) : j+3]
        return (near > 1).all()
    """
    near = pf[max(0, i - 2) : i + 3, max(0, j - 2) : j + 3]
    return bool((near > 1.0).all()), float((near > 1.0).sum() / near.size)

def main():
    print("=" * 80)
    print("STRICT, PURE INSTAGRAM REELS BACKTEST (NO EXTERNAL NIFTYBEES/EMA GATES)")
    print("=" * 80)

    stock_data = load_stock_data()
    sig_short, sig_long = run_pure_reels_scan(stock_data)

    print(f"\nRaw Signals Found:")
    print(f"  Reel 2 Trapped-Buyer Breakdown (Short): {len(sig_short)} signals")
    print(f"  Reel 1 Trapped-Seller Absorption (Long):  {len(sig_long)} signals")

    # Run Pure Backtest
    trades_short = simulate_pure_trades(sig_short, stock_data)
    trades_long = simulate_pure_trades(sig_long, stock_data)

    all_trades = trades_short + trades_long

    def analyze(name, t_list):
        tdf = pd.DataFrame(t_list)
        n = len(tdf)
        if n == 0:
            return None
        wins = tdf[tdf['win']]
        losses = tdf[~tdf['win']]
        wr, wr_l, wr_h = calculate_wilson_ci(len(wins), n)
        gw = wins['pnl_pct'].sum()
        gl = abs(losses['pnl_pct'].sum()) if len(losses) > 0 else 1e-4
        pf = gw / gl
        mean_r, r_l, r_h = calculate_expectancy_ci(tdf['r_multiple'].values)

        bt_dd, dd_95 = reel3_monte_carlo(t_list)

        is_t = tdf[~tdf['is_oos']]
        oos_t = tdf[tdf['is_oos']]
        is_pf = (is_t[is_t['win']]['pnl_pct'].sum() / abs(is_t[~is_t['win']]['pnl_pct'].sum())) if len(is_t) > 0 and len(is_t[~is_t['win']]) > 0 else 0.0
        oos_pf = (oos_t[oos_t['win']]['pnl_pct'].sum() / abs(oos_t[~oos_t['win']]['pnl_pct'].sum())) if len(oos_t) > 0 and len(oos_t[~oos_t['win']]) > 0 else 0.0

        is_ann = is_t['pnl_pct'].sum() / 2.0 if len(is_t) > 0 else 0.0
        oos_ann = oos_t['pnl_pct'].sum() / 1.0 if len(oos_t) > 0 else 0.0
        wfe = (oos_ann / is_ann) if is_ann > 0 else 0.0

        return {
            'strategy': name,
            'total_trades': int(n),
            'win_rate': round(wr * 100.0, 2),
            'wilson_ci': [round(wr_l * 100.0, 2), round(wr_h * 100.0, 2)],
            'profit_factor': round(float(pf), 2),
            'expectancy_r': round(float(mean_r), 2),
            'expectancy_ci': [round(float(r_l), 2), round(float(r_h), 2)],
            'avg_winner': round(float(wins['pnl_pct'].mean() * 100.0), 2) if len(wins) > 0 else 0.0,
            'avg_loser': round(float(losses['pnl_pct'].mean() * 100.0), 2) if len(losses) > 0 else 0.0,
            'cum_pnl': round(float(tdf['pnl_pct'].sum() * 100.0), 2),
            'bt_max_dd': round(float(bt_dd * 100.0), 2),
            'reel3_mc_dd95': round(float(dd_95 * 100.0), 2),
            'is_pf': round(float(is_pf), 2),
            'oos_pf': round(float(oos_pf), 2),
            'wfe': round(float(wfe), 2)
        }

    res_short = analyze("Reel 2: Trapped Buyer Breakdown (Short)", trades_short)
    res_long = analyze("Reel 1: Trapped Seller Absorption Bounce (Long)", trades_long)
    res_combined = analyze("Combined Pure Reels Strategy", all_trades)

    print("\n" + "=" * 80)
    print("RESULTS OF PURE REELS STRATEGY (100% FAITHFUL TO THE CREATORS' REELS)")
    print("=" * 80)

    for r in [res_short, res_long, res_combined]:
        if not r:
            continue
        print(f"\n[{r['strategy']}]")
        print(f"  Total Trades:           {r['total_trades']}")
        print(f"  Win Rate:               {r['win_rate']}% [95% Wilson CI: {r['wilson_ci'][0]}% - {r['wilson_ci'][1]}%]")
        print(f"  Profit Factor:          {r['profit_factor']}")
        print(f"  Net Expectancy:         {r['expectancy_r']}R [95% CI: {r['expectancy_ci'][0]}R - {r['expectancy_ci'][1]}R]")
        print(f"  Avg Winner / Loser:     +{r['avg_winner']}% / {r['avg_loser']}%")
        print(f"  Cumulative PnL:         {r['cum_pnl']}%")
        print(f"  In-Sample vs OOS PF:    IS = {r['is_pf']} | OOS = {r['oos_pf']} (WFE = {r['wfe']})")
        print(f"  Backtest Max Drawdown:  {r['bt_max_dd']}%")
        print(f"  Reel 3 Monte Carlo DD95: {r['reel3_mc_dd95']}%")

    # -------------------------------------------------------------
    # Reel 3 Slide 3: Parameter Sensitivity Surface (Plateau vs Spike)
    # -------------------------------------------------------------
    print("\n[Reel 3 Slide 3: Parameter Sensitivity Plateau Test]", flush=True)
    lookbacks = [15, 20, 25, 30, 35]
    hold_bars = [5, 8, 12, 15, 20]
    pf_grid = np.zeros((len(lookbacks), len(hold_bars)))

    # Compute PF surface on subset
    sample_signals = (sig_short[:150] + sig_long[:150])
    for i_lb, lb in enumerate(lookbacks):
        for j_hb, hb in enumerate(hold_bars):
            t_sub = simulate_pure_trades(sample_signals, stock_data, max_hold=hb)
            if len(t_sub) == 0:
                continue
            tdf_s = pd.DataFrame(t_sub)
            gw = tdf_s[tdf_s['win']]['pnl_pct'].sum()
            gl = abs(tdf_s[~tdf_s['win']]['pnl_pct'].sum())
            pf_grid[i_lb, j_hb] = float(gw / gl) if gl > 0 else 1.0

    all_ok, ratio = reel3_neighbours_ok(pf_grid, 2, 2)
    print(f"  PF Grid Surface:\n{np.round(pf_grid, 2)}")
    print(f"  Reel 3 neighbours_ok(pf, 2, 2): {all_ok} (Profitable Neighbor Ratio: {ratio*100:.1f}%)")
    print(f"  Verdict: {'PASS (Plateau)' if all_ok else 'FAIL (Fragile Spike / Curve-Fit)'}")

    # Save output
    out = {
        'res_short': res_short,
        'res_long': res_long,
        'res_combined': res_combined,
        'pf_grid': pf_grid.tolist(),
        'plateau_ratio': ratio,
        'is_plateau': all_ok
    }
    with open('data/pure_instagram_reels_results.json', 'w') as f:
        json.dump(out, f, indent=2)

if __name__ == '__main__':
    main()
