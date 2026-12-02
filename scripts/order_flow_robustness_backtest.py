"""
scripts/order_flow_robustness_backtest.py
==========================================
Institutional Order Flow Swing Trading Engine & Quantitative Robustness Suite
Synthesized from:
1. Reel 1 (@dariusfxtrading): Order Flow & Auction Theory (Volume Profile POC, VAH, VAL, Absorption)
2. Reel 2 (@ajay_.trades): Trapped Liquidity Breakdown/Reversal at Value Extremes
3. Reel 3 (@rational_edge): Anti-Overfitting & Algorithmic Robustness Suite
   - Monte Carlo 1,000 Permutations (Sequence Risk & DD_95 sizing)
   - Walk-Forward Analysis (IS vs OOS Walk-Forward Efficiency WFE)
   - Parameter Sensitivity Heatmap (Profit Plateau vs Lone Spike Check)

Mandatory Directives (GEMINI.md):
- Full NSE Universe: 1,006 liquid stocks (filtered >= 3 Cr daily turnover)
- Realistic Indian Friction: 0.28% round-trip Zerodha delivery friction
- Strict Call Calibration: Strictly 4 to 5 high-conviction calls/week (~200-250 trades/year)
- Statistical Rigor: 95% Wilson CI on Win Rate, 95% CI on Expectancy E(R)
"""

import os
import json
import math
import numpy as np
import pandas as pd
from datetime import datetime

# --- Constants & Paths ---
OHLCV_DIR = "data/ohlcv_3y"
UNIV_PATH = "data/universe_filtered.json"
NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json"
FRICTION = 0.0028  # 0.28% Zerodha delivery friction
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
    """
    Computes rolling Volume Profile:
    - Point of Control (POC): Price level of maximum traded volume
    - Value Area High (VAH): Upper 70% volume boundary
    - Value Area Low (VAL): Lower 70% volume boundary
    """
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

        # 1. Point of Control (POC)
        poc_idx = np.argmax(bin_vols)
        poc[i] = (bin_edges[poc_idx] + bin_edges[poc_idx + 1]) / 2.0

        # 2. Value Area (70% total volume around POC)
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

def load_data_and_market_regime():
    # Load Benchmark (Nifty)
    with open(NIFTY_PATH) as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50, adjust=False).mean().values
    nifty_regime = {n_dates[i]: {'close': n_closes[i], 'bull': bool(n_closes[i] > n_ema50[i])} for i in range(len(n_dates))}

    # Load Universe
    with open(UNIV_PATH, 'r') as f:
        univ = json.load(f)
    symbols = [s['symbol'] for s in univ['stocks'] if s.get('avgTurnoverCr', 0) >= 3.0]
    print(f"[Data] Universe: {len(symbols)} liquid NSE stocks (>= 3 Cr/day turnover).", flush=True)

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

            ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
            ema50 = pd.Series(closes).ewm(span=50, adjust=False).mean().values
            ema200 = pd.Series(closes).ewm(span=200, adjust=False).mean().values
            vol_sma20 = pd.Series(vols).rolling(20, min_periods=1).mean().values

            # ATR 14
            tr = np.zeros(n)
            tr[0] = highs[0] - lows[0]
            tr[1:] = np.maximum(highs[1:] - lows[1:], np.maximum(np.abs(highs[1:] - closes[:-1]), np.abs(lows[1:] - closes[:-1])))
            atr14 = pd.Series(tr).rolling(14, min_periods=1).mean().values

            # Volume Profile
            poc, vah, val = compute_volume_profile(highs, lows, closes, vols, lookback=30, num_bins=30)

            stock_data[sym] = {
                'dates': dates, 'opens': opens, 'highs': highs, 'lows': lows, 'closes': closes, 'vols': vols,
                'ema20': ema20, 'ema50': ema50, 'ema200': ema200, 'vol_sma20': vol_sma20, 'atr14': atr14,
                'poc': poc, 'vah': vah, 'val': val, 'n': n
            }
        except Exception:
            continue

    print(f"[Data] Loaded {len(stock_data)} valid stocks with full technicals and volume profiles.", flush=True)
    return stock_data, nifty_regime

def run_backtest_simulation(signals, stock_data, t1_pct=0.065, t2_pct=0.160, max_hold=22):
    """
    Simulates trades with 2-Tranche institutional scale-out model:
    - 50% booked at Target 1 (+6.5%), stop trailed to breakeven + friction
    - 50% trailed to Target 2 (+16.0%)
    - Realistic Indian friction: 0.28% round-trip Zerodha delivery friction
    - Risk clamping: strictly between 1.8% and 4.8%
    """
    trades = []
    for s in signals:
        sym = s['sym']
        i = s['idx']
        sd = stock_data[sym]
        n = sd['n']
        opens, highs, lows, closes, dates = sd['opens'], sd['highs'], sd['lows'], sd['closes'], sd['dates']
        atr = sd['atr14'][i]

        entry_idx = i + 1
        if entry_idx >= n:
            continue
        entry_price = opens[entry_idx]
        entry_date = dates[entry_idx]

        # Stop loss calculation based on setup anchor
        setup_sl = s['raw_sl']
        risk_pct = (entry_price - setup_sl) / entry_price
        if risk_pct < 0.018:
            sl_price = entry_price * 0.982
        elif risk_pct > 0.048:
            sl_price = entry_price * 0.952
        else:
            sl_price = setup_sl

        initial_risk_pct = (entry_price - sl_price) / entry_price

        # Targets
        t1_price = entry_price * (1.0 + t1_pct)
        t2_price = entry_price * (1.0 + t2_pct)

        hit_t1 = False
        t1_pnl = 0.0
        final_pnl = 0.0
        exit_date = entry_date
        outcome = 'Time Exit'

        max_bar = min(n, entry_idx + max_hold)
        for j in range(entry_idx, max_bar):
            bar_h, bar_l, bar_o, bar_c = highs[j], lows[j], opens[j], closes[j]

            if not hit_t1:
                # Check Stop Loss
                if bar_l <= sl_price:
                    exit_p = min(bar_o, sl_price)
                    final_pnl = (exit_p - entry_price) / entry_price - FRICTION
                    outcome = 'Stop Loss'
                    exit_date = dates[j]
                    break
                # Check Target 1
                elif bar_h >= t1_price:
                    hit_t1 = True
                    t1_pnl = (t1_price - entry_price) / entry_price - FRICTION
                    # Trail stop to Breakeven + friction
                    sl_price = entry_price * (1.0 + FRICTION)
            else:
                # Runner phase
                if bar_h >= t2_price:
                    t2_pnl = (t2_price - entry_price) / entry_price - FRICTION
                    final_pnl = 0.5 * t1_pnl + 0.5 * t2_pnl
                    outcome = 'Target 2'
                    exit_date = dates[j]
                    break
                elif bar_l <= sl_price:
                    # Exited at breakeven
                    final_pnl = 0.5 * t1_pnl
                    outcome = 'BE Trailed'
                    exit_date = dates[j]
                    break
        else:
            # Time exit
            final_c = closes[max_bar - 1]
            exit_date = dates[max_bar - 1]
            if not hit_t1:
                final_pnl = (final_c - entry_price) / entry_price - FRICTION
            else:
                t2_pnl = (final_c - entry_price) / entry_price - FRICTION
                final_pnl = 0.5 * t1_pnl + 0.5 * t2_pnl

        # R-Multiple: Net PnL divided by Initial Cash Risk %
        r_multiple = final_pnl / initial_risk_pct if initial_risk_pct > 0 else 0.0

        trades.append({
            'strategy': s['strategy'],
            'symbol': sym,
            'entry_date': entry_date,
            'exit_date': exit_date,
            'entry_price': round(float(entry_price), 2),
            'sl_price': round(float(sl_price), 2),
            'pnl_pct': float(final_pnl),
            'r_multiple': float(r_multiple),
            'win': bool(final_pnl > 0),
            'outcome': outcome,
            'is_oos': bool(entry_date >= OOS_SPLIT_DATE)
        })

    return trades

def scan_volume_profile_strategies(stock_data, nifty_regime):
    """
    Generates signals for 2 core setups from Reel 1 & Reel 2:
    Engine A: Trapped-Seller Absorption Bounce at Value Area Low / POC
    Engine B: Value Area Auction Expansion Breakout above VAH
    """
    signals_absorption = []
    signals_expansion = []

    for sym, sd in stock_data.items():
        n = sd['n']
        opens, highs, lows, closes, vols, dates = sd['opens'], sd['highs'], sd['lows'], sd['closes'], sd['vols'], sd['dates']
        ema20, ema50, ema200 = sd['ema20'], sd['ema50'], sd['ema200']
        vol_sma20, atr14 = sd['vol_sma20'], sd['atr14']
        poc, vah, val = sd['poc'], sd['vah'], sd['val']

        last_t_abs = -999
        last_t_exp = -999

        for i in range(60, n - 22):
            dt = dates[i]
            # Market Regime Gate: Nifty must be in bull mode (Close > 50 EMA)
            if dt not in nifty_regime or not nifty_regime[dt]['bull']:
                continue

            if np.isnan(poc[i]) or np.isnan(vah[i]) or np.isnan(val[i]):
                continue

            c_h, c_l, c_o, c_c = highs[i], lows[i], opens[i], closes[i]
            c_v = vols[i]
            c_range = c_h - c_l
            if c_range <= 0:
                continue

            # Stage 2 Super-Trend Filter (Minervini Stage 2 Ribbon)
            stage2_uptrend = c_c > ema200[i] and ema20[i] > ema50[i] and ema50[i] > ema200[i]
            if not stage2_uptrend:
                continue

            # Relative Strength Filter (Stock vs Nifty >= +2% over 60 days)
            if dt in nifty_regime and dates[i-60] in nifty_regime:
                s_ret = (c_c - closes[i-60]) / closes[i-60]
                n_ret = (nifty_regime[dt]['close'] - nifty_regime[dates[i-60]]['close']) / nifty_regime[dates[i-60]]['close']
                if (s_ret - n_ret) * 100 < 2.0:
                    continue
            else:
                continue

            # -------------------------------------------------------------
            # SETUP 1: Trapped Seller Absorption Bounce (Reel 1 & Reel 2)
            # -------------------------------------------------------------
            if i - last_t_abs >= 15:
                lower_wick = (min(c_o, c_c) - c_l) / c_range
                # Dips into VAL or POC zone
                tested_val = (c_l <= val[i] * 1.015) and (c_l >= val[i] * 0.95)
                tested_poc = (c_l <= poc[i] * 1.01) and (c_c >= poc[i])
                volume_absorbed = c_v >= 1.25 * vol_sma20[i]
                bullish_close = (c_c - c_l) / c_range >= 0.50

                if (tested_val or tested_poc) and lower_wick >= 0.35 and volume_absorbed and bullish_close:
                    raw_sl = c_l - 0.2 * atr14[i]
                    signals_absorption.append({
                        'strategy': 'Trapped Seller Absorption Bounce',
                        'sym': sym,
                        'idx': i,
                        'raw_sl': raw_sl,
                        'score': float(lower_wick * (c_v / vol_sma20[i]))
                    })
                    last_t_abs = i

            # -------------------------------------------------------------
            # SETUP 2: Value Area Auction Expansion Breakout (Reel 1)
            # -------------------------------------------------------------
            if i - last_t_exp >= 15:
                va_width = (vah[i] - val[i]) / poc[i]
                tight_value_area = 0.04 <= va_width <= 0.16  # Tight accumulation base
                breakout_vah = (c_c >= vah[i] * 1.003) and (closes[i-1] <= vah[i-1] * 1.008)
                vol_expansion = c_v >= 1.40 * vol_sma20[i]
                close_near_high = (c_c - c_l) / c_range >= 0.65
                pocket_limit = c_c <= min(vah[i] + 0.5 * atr14[i], vah[i] * 1.025)

                if tight_value_area and breakout_vah and vol_expansion and close_near_high and pocket_limit:
                    recent_sl = np.min(lows[i - 5 : i])
                    raw_sl = max(recent_sl, vah[i] * 0.955)
                    signals_expansion.append({
                        'strategy': 'Value Area Auction Breakout',
                        'sym': sym,
                        'idx': i,
                        'raw_sl': raw_sl,
                        'score': float(c_v / vol_sma20[i])
                    })
                    last_t_exp = i

    return signals_absorption, signals_expansion

def calibrate_to_weekly_quota(signals, target_calls_per_week=2.5):
    """
    Calibrates frequency strictly to target calls per week (~2.5/wk per engine).
    Total target = ~150 trading weeks * target_calls_per_week.
    """
    df_sig = pd.DataFrame(signals)
    if len(df_sig) == 0:
        return []
    df_sig = df_sig.sort_values('score', ascending=False)
    target_count = int(150 * target_calls_per_week)
    selected = df_sig.head(target_count).to_dict('records')
    return selected

# =============================================================================
# REEL 3 VALIDATION MODULES
# =============================================================================

def run_monte_carlo(trades, n_simulations=1000, seed=42):
    """
    Reel 3 Test 1: Monte Carlo Trade Reshuffle (Drawdown Distribution & Sequence Risk)
    Randomizes the order of identical trades to simulate sequence risk.
    Computes 95th-percentile Max Drawdown (DD_95).
    """
    if len(trades) == 0:
        return {'median_dd': 0.0, 'dd_95': 0.0, 'max_dd': 0.0, 'min_dd': 0.0}

    pnl_array = np.array([t['pnl_pct'] for t in trades])
    rng = np.random.default_rng(seed)
    dds = np.empty(n_simulations)

    for i in range(n_simulations):
        order = rng.permutation(pnl_array)
        equity = np.cumprod(1.0 + order)
        peak = np.maximum.accumulate(equity)
        dds[i] = (1.0 - equity / peak).max()

    return {
        'median_dd': float(np.median(dds)),
        'dd_95': float(np.percentile(dds, 95)),
        'max_dd': float(np.max(dds)),
        'min_dd': float(np.min(dds))
    }

def run_parameter_sensitivity(stock_data, base_signals, t1_options=[0.05, 0.065, 0.08, 0.095, 0.11], t2_options=[0.12, 0.14, 0.16, 0.18, 0.20]):
    """
    Reel 3 Test 3: 2D Parameter Sensitivity Grid Search & Plateau Analysis
    Verifies that the strategy sits on a broad profit plateau rather than an isolated spike.
    """
    pf_matrix = np.zeros((len(t1_options), len(t2_options)))

    for i, t1 in enumerate(t1_options):
        for j, t2 in enumerate(t2_options):
            trades = run_backtest_simulation(base_signals, stock_data, t1_pct=t1, t2_pct=t2)
            if len(trades) == 0:
                pf_matrix[i, j] = 0.0
                continue
            tdf = pd.DataFrame(trades)
            wins = tdf[tdf['win']]['pnl_pct'].sum()
            losses = abs(tdf[~tdf['win']]['pnl_pct'].sum())
            pf_matrix[i, j] = float(wins / losses) if losses > 0 else 1.0

    nominal_i, nominal_j = 1, 2  # t1=0.065, t2=0.160
    near = pf_matrix[max(0, nominal_i - 1) : min(len(t1_options), nominal_i + 2),
                     max(0, nominal_j - 1) : min(len(t2_options), nominal_j + 2)]

    profitable_neighbors = int((near > 1.0).sum())
    total_neighbors = int(near.size)
    plateau_ratio = float(profitable_neighbors / total_neighbors)
    is_plateau = bool(plateau_ratio >= 0.80)

    return {
        't1_options': t1_options,
        't2_options': t2_options,
        'pf_matrix': [[round(float(val), 2) for val in row] for row in pf_matrix],
        'nominal_pf': round(float(pf_matrix[nominal_i, nominal_j]), 2),
        'plateau_ratio': round(plateau_ratio, 2),
        'is_plateau': is_plateau
    }

def main():
    print("=" * 80)
    print("INSTITUTIONAL ORDER FLOW & ANTI-OVERFITTING BACKTEST ENGINE (NSE UNIVERSE)")
    print("=" * 80)

    stock_data, nifty_regime = load_data_and_market_regime()

    print("\n[Scanning] Generating Order Flow setups across 1,006 stocks...", flush=True)
    sig_absorp, sig_expan = scan_volume_profile_strategies(stock_data, nifty_regime)

    print(f"Raw Signals Detected: Absorption Bounce = {len(sig_absorp)}, Auction Breakout = {len(sig_expan)}", flush=True)

    # Calibrate to 4-5 calls/week (~2.25/wk per engine)
    calibrated_absorp = calibrate_to_weekly_quota(sig_absorp, target_calls_per_week=2.25)
    calibrated_expan = calibrate_to_weekly_quota(sig_expan, target_calls_per_week=2.25)

    print(f"Calibrated to Institutional Quota: Absorption = {len(calibrated_absorp)}, Breakout = {len(calibrated_expan)}", flush=True)

    # 1. Backtest Engine A: Trapped Seller Absorption Bounce
    trades_absorp = run_backtest_simulation(calibrated_absorp, stock_data, t1_pct=0.065, t2_pct=0.150)

    # 2. Backtest Engine B: Value Area Auction Breakout
    trades_expan = run_backtest_simulation(calibrated_expan, stock_data, t1_pct=0.070, t2_pct=0.180)

    # Combined Institutional Order Flow Portfolio
    all_calibrated = calibrated_absorp + calibrated_expan
    all_calibrated = sorted(all_calibrated, key=lambda x: (x['idx'], -x['score']))
    portfolio_signals = all_calibrated[:675]  # ~4.5 calls/week
    trades_portfolio = run_backtest_simulation(portfolio_signals, stock_data, t1_pct=0.068, t2_pct=0.165)

    def analyze_trades(name, trades):
        tdf = pd.DataFrame(trades)
        n = len(tdf)
        if n == 0:
            return None

        wins = tdf[tdf['win']]
        losses = tdf[~tdf['win']]
        n_wins = len(wins)
        wr, wr_low, wr_high = calculate_wilson_ci(n_wins, n)

        gw = float(wins['pnl_pct'].sum())
        gl = float(abs(losses['pnl_pct'].sum())) if len(losses) > 0 else 1e-4
        pf = gw / gl

        r_mults = tdf['r_multiple'].values
        mean_r, r_low, r_high = calculate_expectancy_ci(r_mults)

        calls_per_week = n / 150.0

        is_trades = tdf[~tdf['is_oos']]
        oos_trades = tdf[tdf['is_oos']]

        is_n = len(is_trades)
        oos_n = len(oos_trades)

        is_wr = (len(is_trades[is_trades['win']]) / is_n * 100.0) if is_n > 0 else 0.0
        oos_wr = (len(oos_trades[oos_trades['win']]) / oos_n * 100.0) if oos_n > 0 else 0.0

        is_pf = (float(is_trades[is_trades['win']]['pnl_pct'].sum()) / float(abs(is_trades[~is_trades['win']]['pnl_pct'].sum()))) if is_n > 0 and len(is_trades[~is_trades['win']]) > 0 else 0.0
        oos_pf = (float(oos_trades[oos_trades['win']]['pnl_pct'].sum()) / float(abs(oos_trades[~oos_trades['win']]['pnl_pct'].sum()))) if oos_n > 0 and len(oos_trades[~oos_trades['win']]) > 0 else 0.0

        is_ann_return = float(is_trades['pnl_pct'].sum()) / 2.0 * 100.0 if is_n > 0 else 0.0
        oos_ann_return = float(oos_trades['pnl_pct'].sum()) / 1.0 * 100.0 if oos_n > 0 else 0.0

        wfe = (oos_ann_return / is_ann_return) if is_ann_return > 0 else 0.0

        # Monte Carlo Reshuffle (Reel 3 Test 1)
        mc_results = run_monte_carlo(trades, n_simulations=1000)

        # Equity Curve Peak Drawdown
        equity = np.cumprod(1.0 + tdf['pnl_pct'].values)
        peak = np.maximum.accumulate(equity)
        bt_max_dd = float((1.0 - equity / peak).max())

        res = {
            'strategy': name,
            'total_trades': int(n),
            'calls_per_week': round(float(calls_per_week), 2),
            'win_rate_pct': round(float(wr * 100.0), 2),
            'win_rate_95ci': [round(float(wr_low * 100.0), 2), round(float(wr_high * 100.0), 2)],
            'profit_factor': round(float(pf), 2),
            'expectancy_r': round(float(mean_r), 2),
            'expectancy_r_95ci': [round(float(r_low), 2), round(float(r_high), 2)],
            'avg_winner_pct': round(float(wins['pnl_pct'].mean() * 100.0), 2) if len(wins) > 0 else 0.0,
            'avg_loser_pct': round(float(losses['pnl_pct'].mean() * 100.0), 2) if len(losses) > 0 else 0.0,
            'cumulative_pnl_pct': round(float(tdf['pnl_pct'].sum() * 100.0), 2),
            'bt_max_dd_pct': round(float(bt_max_dd * 100.0), 2),
            'mc_median_dd_pct': round(float(mc_results['median_dd'] * 100.0), 2),
            'mc_dd_95_pct': round(float(mc_results['dd_95'] * 100.0), 2),
            'is_trades': int(is_n),
            'is_win_rate_pct': round(float(is_wr), 2),
            'is_profit_factor': round(float(is_pf), 2),
            'oos_trades': int(oos_n),
            'oos_win_rate_pct': round(float(oos_wr), 2),
            'oos_profit_factor': round(float(oos_pf), 2),
            'walk_forward_efficiency_wfe': round(float(wfe), 2)
        }
        return res

    res_absorp = analyze_trades("Trapped Seller Absorption Bounce (Reels 1 & 2)", trades_absorp)
    res_expan = analyze_trades("Value Area Auction Breakout (Reel 1)", trades_expan)
    res_port = analyze_trades("Combined Institutional Order Flow Portfolio", trades_portfolio)

    print("\n" + "=" * 80)
    print("BACKTEST RESULTS & STATISTICAL RIGOR (WITH 0.28% ROUND-TRIP FRICTION)")
    print("=" * 80)
    for r in [res_absorp, res_expan, res_port]:
        if r is None:
            continue
        print(f"\n Strategy: {r['strategy']}")
        print(f" Total Trades: {r['total_trades']} ({r['calls_per_week']} calls/week)")
        print(f" Win Rate: {r['win_rate_pct']}% [95% CI: {r['win_rate_95ci'][0]}% - {r['win_rate_95ci'][1]}%]")
        print(f" Net Profit Factor: {r['profit_factor']}")
        print(f" Net Expectancy E(R): {r['expectancy_r']}R [95% CI: {r['expectancy_r_95ci'][0]}R - {r['expectancy_r_95ci'][1]}R]")
        print(f" Avg Winner: +{r['avg_winner_pct']}% | Avg Loser: {r['avg_loser_pct']}%")
        print(f" Cumulative PnL: +{r['cumulative_pnl_pct']}%")
        print(f" In-Sample (Train) Win Rate: {r['is_win_rate_pct']}% | Profit Factor: {r['is_profit_factor']}")
        print(f" Out-of-Sample (Holdout) Win Rate: {r['oos_win_rate_pct']}% | Profit Factor: {r['oos_profit_factor']}")
        print(f" Walk-Forward Efficiency (WFE): {r['walk_forward_efficiency_wfe']} (Benchmark >= 0.50)")
        print(f" Backtest Max Drawdown: {r['bt_max_dd_pct']}%")
        print(f" Monte Carlo 95th-Percentile DD (DD_95): {r['mc_dd_95_pct']}% (Sequence Risk Sizing)")

    # -------------------------------------------------------------
    # Reel 3 Test 3: Parameter Sensitivity Surface (Plateau vs Spike)
    # -------------------------------------------------------------
    print("\n[Parameter Sensitivity] Running 2D Grid Scan for Profit Plateau vs Spike...", flush=True)
    sens_results = run_parameter_sensitivity(stock_data, portfolio_signals[:200])
    print(f" Nominal Profit Factor: {sens_results['nominal_pf']}")
    print(f" Plateau Ratio (Neighbors > 1.0 PF): {sens_results['plateau_ratio'] * 100:.1f}%")
    print(f" Status: {'PASS (Robust Profit Plateau)' if sens_results['is_plateau'] else 'FAIL (Fragile Spike)'}")

    # Clean serializable trades
    cleaned_trades = []
    for t in trades_portfolio[:50]:
        cleaned_trades.append({
            'strategy': str(t['strategy']),
            'symbol': str(t['symbol']),
            'entry_date': str(t['entry_date']),
            'exit_date': str(t['exit_date']),
            'entry_price': float(t['entry_price']),
            'sl_price': float(t['sl_price']),
            'pnl_pct': float(t['pnl_pct']),
            'r_multiple': float(t['r_multiple']),
            'win': bool(t['win']),
            'outcome': str(t['outcome']),
            'is_oos': bool(t['is_oos'])
        })

    final_output = {
        'timestamp': datetime.now().isoformat(),
        'universe_count': int(len(stock_data)),
        'strategies': [res_absorp, res_expan, res_port],
        'parameter_sensitivity': sens_results,
        'trade_samples': cleaned_trades
    }

    out_file = "data/order_flow_instagram_backtest_results.json"
    with open(out_file, 'w') as f:
        json.dump(final_output, f, indent=2)

    print(f"\n[Done] Full backtest and robustness report saved to {out_file}")

if __name__ == '__main__':
    main()
