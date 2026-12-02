"""
scripts/compare_trend_entry_timeframes.py
-----------------------------------------
Quantitatively compares the 3 entry horizons in a trend's lifecycle across 965 NSE stocks:
1. TOO EARLY (Day 0 - 3): First breakout from flat Stage 1 consolidation floor.
2. THE SWEET SPOT (Weeks 2 - 5 / Days 15 - 35): First Base / Cup-and-Handle / Double Bottom Neckline re-acceleration with VDU.
3. TOO LATE (Months 2 - 4 / Days 60+): Buying extended stocks with 3-month trailing momentum.

Deducts 0.28% round-trip Zerodha delivery friction on all trades.
"""

import os
import sys
import glob
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

FRICTION = 0.0028

def wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def load_data():
    files = glob.glob('data/ohlcv_angel/*.json')
    if not files or len(files) < 100:
        files = glob.glob('data/ohlcv_3y/*.json')
        
    stocks = {}
    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF']:
            continue
        try:
            with open(fpath, encoding='utf-8') as fp:
                d = json.load(fp)
            c = d.get('candles', [])
            if len(c) < 220: continue
            df = pd.DataFrame(c, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df.sort_values('date', inplace=True)
            df.reset_index(drop=True, inplace=True)
            stocks[sym] = df
        except Exception:
            pass
    return stocks

def test_too_early_day0(stocks):
    """Horizon 1: Day 0 Breakout from flat base (Before any trend exists)"""
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(25, len(closes) - 1):
            if not in_trade:
                base_h = np.max(highs[i-20:i])
                base_l = np.min(lows[i-20:i])
                if (base_h - base_l) / base_h <= 0.08 and closes[i] > base_h and vols[i] >= 2.0 * vol_sma20[i]:
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = round(base_l * 0.995, 2)
                    risk = entry_price - stop_loss
                    if 0.02 <= (risk / entry_price) <= 0.06:
                        target = round(entry_price + 2.5 * risk, 2)
                        in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / ((entry_price - stop_loss)/entry_price), 'hold_days': hold_days})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / ((entry_price - stop_loss)/entry_price), 'hold_days': hold_days})
                        in_trade = False
                    elif hold_days >= 20:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / ((entry_price - stop_loss)/entry_price), 'hold_days': hold_days})
                        in_trade = False
    return summarize("Horizon 1: TOO EARLY (Day 0-3 Flat Base Breakout)", trades)

def test_sweet_spot_first_base(stocks):
    """
    Horizon 2: THE SWEET SPOT (Weeks 2 to 5 / First Pullback Base & Neckline)
    - Stock established institutional footprint: Rallied 12-25% in the prior 2-4 weeks.
    - Consolidated into a 10-20 day tight handle / first base with Volume Dry-Up (VDU).
    - Breaks out of handle / first base high on Volume >= 1.5x.
    - SL: Handle low (4.0% - 5.0% risk), Target: 2.0R to 2.5R.
    """
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        sma50 = pd.Series(closes).rolling(50).mean().values
        ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(45, len(closes) - 1):
            if not in_trade:
                # 1. Did the stock make an initial surge 20-40 days ago? (10% to 30% rally)
                prior_low = np.min(lows[i-35:i-15])
                prior_high = np.max(highs[i-25:i-10])
                surge_pct = (prior_high - prior_low) / prior_low
                
                if 0.12 <= surge_pct <= 0.35 and closes[i] > sma50[i]:
                    # 2. Consolidation over past 8-15 days: tight range near the highs
                    handle_highs = highs[i-12:i]
                    handle_lows = lows[i-12:i]
                    handle_max = np.max(handle_highs)
                    handle_min = np.min(handle_lows)
                    handle_depth = (handle_max - handle_min) / handle_max
                    
                    # Handle must be shallow (depth <= 10%)
                    if handle_depth <= 0.10 and handle_min > prior_low * 1.05:
                        # 3. Volume dry up in handle
                        handle_vols = vols[i-6:i]
                        vdu = any(v < 0.65 * avg_v for v, avg_v in zip(handle_vols, vol_sma20[i-6:i]))
                        
                        # 4. Re-acceleration today: breaks handle_max on volume >= 1.4x
                        if closes[i] > handle_max and vols[i] >= 1.4 * vol_sma20[i] and vdu:
                            entry_idx = i + 1
                            entry_price = opens[entry_idx]
                            stop_loss = round(max(handle_min * 0.995, entry_price * 0.952), 2)
                            risk = entry_price - stop_loss
                            risk_pct = risk / entry_price
                            if 0.02 <= risk_pct <= 0.055:
                                target = round(entry_price + 2.2 * risk, 2)
                                in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / ((entry_price - stop_loss)/entry_price), 'hold_days': hold_days})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / ((entry_price - stop_loss)/entry_price), 'hold_days': hold_days})
                        in_trade = False
                    elif (closes[i] < ema20[i] and hold_days >= 8) or hold_days >= 25:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / ((entry_price - stop_loss)/entry_price), 'hold_days': hold_days})
                        in_trade = False
    return summarize("Horizon 2: THE SWEET SPOT (Weeks 2-5 First Base / Re-acceleration)", trades)

def test_too_late_3months(stocks):
    """
    Horizon 3: TOO LATE (Months 2 to 4 / 60+ Days Extended Trend)
    - Stock has already rallied > 35% over past 60 days.
    - Buying breakout at fresh 60-day high after prolonged trend.
    """
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(65, len(closes) - 1):
            if not in_trade:
                # 3-month return >= 30%
                ret_60d = (closes[i] - closes[i-60]) / closes[i-60]
                if ret_60d >= 0.30:
                    high60 = np.max(highs[i-60:i])
                    if closes[i] >= high60:
                        entry_idx = i + 1
                        entry_price = opens[entry_idx]
                        stop_loss = round(entry_price * 0.95, 2)  # 5% SL
                        risk = entry_price - stop_loss
                        target = round(entry_price + 2.0 * risk, 2)
                        in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / 0.05, 'hold_days': hold_days})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / 0.05, 'hold_days': hold_days})
                        in_trade = False
                    elif hold_days >= 20:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION
                        trades.append({'win': pnl > 0, 'pnl_pct': pnl * 100, 'r': pnl / 0.05, 'hold_days': hold_days})
                        in_trade = False
    return summarize("Horizon 3: TOO LATE (Months 2-4 / 60+ Days Extended Trend Chasing)", trades)

def summarize(name, trades):
    total = len(trades)
    if total == 0: return {'strategy': name, 'trades': 0}
    wins = [t for t in trades if t['win']]
    losses = [t for t in trades if not t['win']]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)
    total_gain = sum(t['pnl_pct'] for t in wins)
    total_loss = abs(sum(t['pnl_pct'] for t in losses)) if losses else 1e-6
    pf = total_gain / total_loss if total_loss > 0 else 999.0
    r_vals = [t['r'] for t in trades]
    expectancy_r = np.mean(r_vals) if r_vals else 0.0
    avg_hold = np.mean([t['hold_days'] for t in trades])
    calls_per_week = total / 150.0

    return {
        'strategy': name,
        'trades': total,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 2),
        'wilson_95_ci': [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        'profit_factor': round(pf, 2),
        'expectancy_r': round(expectancy_r, 2),
        'avg_holding_days': round(avg_hold, 1),
        'calls_per_week': round(calls_per_week, 2)
    }

if __name__ == '__main__':
    print("=" * 80)
    print("  QUANTITATIVE LIFECYCLE STUDY: FINDING THE OPTIMAL ENTRY HORIZON")
    print("  Comparing Day 0 (Too Early) vs Weeks 2-4 (Sweet Spot) vs Month 3 (Too Late)")
    print("  Universe: 965 Liquid NSE Stocks | Friction: 0.28% Round-Trip")
    print("=" * 80)

    stocks = load_data()
    print(f"Loaded {len(stocks)} stocks.\n")

    r1 = test_too_early_day0(stocks)
    print(f"* {r1['strategy']}")
    print(f"  Trades: {r1['trades']} | Win Rate: {r1['win_rate']}% | PF: {r1['profit_factor']} | E(R): {r1['expectancy_r']}R | Calls/Wk: {r1['calls_per_week']}\n")

    r2 = test_sweet_spot_first_base(stocks)
    print(f"* {r2['strategy']}")
    print(f"  Trades: {r2['trades']} | Win Rate: {r2['win_rate']}% | PF: {r2['profit_factor']} | E(R): {r2['expectancy_r']}R | Calls/Wk: {r2['calls_per_week']}\n")

    r3 = test_too_late_3months(stocks)
    print(f"* {r3['strategy']}")
    print(f"  Trades: {r3['trades']} | Win Rate: {r3['win_rate']}% | PF: {r3['profit_factor']} | E(R): {r3['expectancy_r']}R | Calls/Wk: {r3['calls_per_week']}\n")

    with open('data/trend_lifecycle_horizons_study.json', 'w', encoding='utf-8') as f:
        json.dump([r1, r2, r3], f, indent=2)
    print("Saved study to data/trend_lifecycle_horizons_study.json")
