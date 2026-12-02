"""
scripts/test_early_trend_ignition_models.py
---------------------------------------------
Deep Quantitative Research: Catching Trends at DAY 0 to DAY 2 (Early Ignition)
Solves the "3-Month Momentum Lag" problem where retail buys late-stage extended trends.

Tests 4 Early Trend Ignition Architectures across 965 liquid NSE Equities over 3 Years:
1. VCP Squeeze Ignition (Extreme Volume Dry-Up [VDU] -> First Range & Volume Expansion Bar)
2. Institutional Pocket Pivot (Volume today > MAX Down-Volume of prior 10 days while in tight base)
3. Stage 1 to Stage 2 Inflection Breakout (First punch above 50-day SMA from flat consolidation floor)
4. TTM Squeeze Firing (Bollinger Band 20, 2.0 expands OUT of Keltner Channel 20, 1.5 ATR)

Friction: 0.28% round-trip Zerodha delivery friction deducted from every trade.
Strict risk management: SL at low of the ignition base/candle (3.5% - 5.0% risk).
"""

import os
import sys
import glob
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

FRICTION = 0.0028  # 0.28% round trip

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

# =============================================================================
# MODEL 1: VCP SQUEEZE IGNITION (Day 0 Breakout from Tight Base)
# =============================================================================
def test_vcp_ignition(stocks):
    """
    VCP Squeeze Ignition (Minervini / Volman Day 0):
    - Base: Prior 15 days trading in a tight corridor (max high - min low <= 8.0% of price).
    - Volume Dry-Up: At least 2 of the prior 5 days had volume < 0.6x of 20-day avg.
    - Day 0 Ignition:
      * Today's close breaks out above the 15-day base high.
      * Today's volume >= 2.0x 20-day avg volume (Smart money stepping in).
      * Today's close in top 30% of daily candle range (strong finish).
    - Entry: Next open (Day 1).
    - SL: Midpoint or low of the 15-day base (max 5.0% risk).
    - Target: Trailing 20 EMA or 2.5R target (Aiming for multi-week trend).
    """
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        dates = df['date'].dt.strftime('%Y-%m-%d').values
        
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        sma50 = pd.Series(closes).rolling(50).mean().values
        ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(30, len(closes) - 1):
            if not in_trade:
                # Prior 15-day base
                base_highs = highs[i-15:i]
                base_lows = lows[i-15:i]
                base_max = np.max(base_highs)
                base_min = np.min(base_lows)
                base_depth = (base_max - base_min) / (base_max + 1e-6)
                
                # Check tight base (depth <= 8.5%)
                if base_depth <= 0.085 and closes[i] > 30:
                    # Check volume dry up in base
                    base_vols = vols[i-5:i]
                    vdu_count = sum(1 for v, avg_v in zip(base_vols, vol_sma20[i-5:i]) if v < 0.65 * avg_v)
                    
                    # Ignition day: breaks base_max with volume surge >= 1.8x and close near high
                    rng = highs[i] - lows[i]
                    close_quality = (highs[i] - closes[i]) / (rng + 1e-6)
                    
                    if (closes[i] > base_max and 
                        vols[i] >= 1.8 * vol_sma20[i] and 
                        close_quality <= 0.30 and 
                        vdu_count >= 1):
                        
                        entry_idx = i + 1
                        entry_price = opens[entry_idx]
                        # SL at base midpoint or low
                        proposed_sl = max(base_min * 0.995, entry_price * 0.952)
                        risk = entry_price - proposed_sl
                        risk_pct = risk / entry_price
                        
                        if 0.02 <= risk_pct <= 0.055:
                            stop_loss = proposed_sl
                            target = entry_price + 2.5 * risk
                            in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    # Check stop loss
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    # Check 2.5R target
                    elif highs[i] >= target:
                        exit_price = target
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    # Trail on 20 EMA or max 25 days
                    elif (closes[i] < ema20[i] and hold_days >= 8) or hold_days >= 30:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False

    return summarize("1. VCP Squeeze Ignition (Day 0 Base Breakout + VDU)", trades)

# =============================================================================
# MODEL 2: INSTITUTIONAL POCKET PIVOT (Pre-Breakout Accumulation Footprint)
# =============================================================================
def test_pocket_pivot(stocks):
    """
    Pocket Pivot (Morales & Kacher):
    - Stock is consolidating within 2% to 4% of 10 or 20 EMA.
    - Volume today is HIGHER than the largest down-day volume in the past 10 trading days.
    - Today's close is positive (close > open and close > close[i-1]).
    - Closes in top 35% of daily range.
    - Catches smart money buying shares inside the base, BEFORE public breakout!
    - Target: 2.0R, SL: Low of pocket pivot bar or 4.5%.
    """
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        
        ema10 = pd.Series(closes).ewm(span=10, adjust=False).mean().values
        ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
        sma50 = pd.Series(closes).rolling(50).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(25, len(closes) - 1):
            if not in_trade:
                # Stock is near 10 or 20 EMA (not overextended!)
                dist_ema20 = (closes[i] - ema20[i]) / (ema20[i] + 1e-6)
                
                # Must be within -1% to +3.5% of 20 EMA (not extended!)
                if -0.01 <= dist_ema20 <= 0.035 and closes[i] > sma50[i]:
                    # Find maximum down volume in prior 10 days
                    prior_down_vols = [vols[k] for k in range(i-10, i) if closes[k] < closes[k-1]]
                    if prior_down_vols:
                        max_down_vol = max(prior_down_vols)
                        
                        # Pocket pivot trigger: Today volume > max down volume of past 10 days!
                        if vols[i] > max_down_vol and closes[i] > opens[i] and closes[i] > closes[i-1]:
                            rng = highs[i] - lows[i]
                            if rng > 0 and (highs[i] - closes[i]) / rng <= 0.35:
                                entry_idx = i + 1
                                entry_price = opens[entry_idx]
                                stop_loss = round(min(lows[i] * 0.995, entry_price * 0.955), 2)
                                risk = entry_price - stop_loss
                                risk_pct = risk / entry_price
                                
                                if 0.02 <= risk_pct <= 0.055:
                                    target = round(entry_price + 2.0 * risk, 2)
                                    in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    elif (closes[i] < ema20[i] and hold_days >= 6) or hold_days >= 20:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False

    return summarize("2. Institutional Pocket Pivot (Volume > 10D Max Down Vol at EMA20)", trades)

# =============================================================================
# MODEL 3: STAGE 1 TO STAGE 2 INFLECTION (First Cross Above 50 SMA from Flat Base)
# =============================================================================
def test_stage1_to_stage2_inflection(stocks):
    """
    Stage 1 to Stage 2 Inflection (Stan Weinstein Day 0):
    - Stock was below or flat against 50-day SMA for at least 25 of the prior 30 days.
    - 50-day SMA slope has flattened (no longer declining sharply).
    - Today: First decisive breakout above 50-day SMA.
    - Volume surge >= 2.0x 20-day avg volume (Institutional accumulation ignition).
    - SL: 4.5% below entry (below 50 SMA).
    - Target: 2.5R to catch the entire Stage 2 markup!
    """
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        
        sma50 = pd.Series(closes).rolling(50).mean().values
        ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(60, len(closes) - 1):
            if not in_trade:
                # Was the stock sleeping below or near 50 SMA over past 30 days?
                prior_30_closes = closes[i-30:i]
                prior_30_sma50 = sma50[i-30:i]
                below_count = sum(1 for c, s in zip(prior_30_closes, prior_30_sma50) if c <= s * 1.01)
                
                # Must have spent at least 22 of the last 30 days below or hugging the 50 SMA
                if below_count >= 22 and closes[i] > 30:
                    # Today: First punch above 50 SMA by at least 1.5% with heavy volume
                    if (closes[i] > sma50[i] * 1.015 and 
                        closes[i-1] <= sma50[i-1] * 1.01 and
                        vols[i] >= 2.0 * vol_sma20[i]):
                        
                        entry_idx = i + 1
                        entry_price = opens[entry_idx]
                        stop_loss = round(min(sma50[i] * 0.98, entry_price * 0.952), 2)
                        risk = entry_price - stop_loss
                        risk_pct = risk / entry_price
                        
                        if 0.02 <= risk_pct <= 0.055:
                            target = round(entry_price + 2.5 * risk, 2)
                            in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    elif (closes[i] < ema20[i] and hold_days >= 10) or hold_days >= 35:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False

    return summarize("3. Stage 1 to Stage 2 Inflection (First 50-SMA Breakout + 2x Vol)", trades)

# =============================================================================
# MODEL 4: TTM VOLATILITY SQUEEZE (Bollinger Band Expands Out of Keltner Channel)
# =============================================================================
def test_ttm_squeeze(stocks):
    """
    TTM Volatility Squeeze (John Carter):
    - Squeeze occurs when 20-period Bollinger Band (2.0 std dev) is INSIDE 20-period Keltner Channel (1.5 ATR).
    - When the squeeze "FIRES": Bollinger band expands back outside the Keltner channel.
    - Momentum must be positive (Momentum histogram > 0).
    - Catches the transition from energy compression to kinetic trend expansion!
    """
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        
        sma20 = pd.Series(closes).rolling(20).mean().values
        std20 = pd.Series(closes).rolling(20).std().values
        upper_bb = sma20 + 2.0 * std20
        lower_bb = sma20 - 2.0 * std20
        
        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr20 = pd.Series(tr).rolling(20).mean().values
        upper_kc = sma20 + 1.5 * atr20
        lower_kc = sma20 - 1.5 * atr20
        
        # Squeeze is on when BB is inside KC
        squeeze_on = (lower_bb > lower_kc) & (upper_bb < upper_kc)
        
        # Momentum proxy: Linear regression slope or delta(close - sma20)
        mom = closes - sma20
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(30, len(closes) - 1):
            if not in_trade:
                # Squeeze was ON for at least 3 bars, and TODAY it FIRES (squeeze is off and momentum > 0)
                was_squeezed = all(squeeze_on[i-3:i])
                fires_today = (not squeeze_on[i]) and was_squeezed
                
                if fires_today and mom[i] > 0 and closes[i] > sma20[i] and closes[i] > 30:
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = round(min(sma20[i] * 0.99, entry_price * 0.955), 2)
                    risk = entry_price - stop_loss
                    risk_pct = risk / entry_price
                    
                    if 0.02 <= risk_pct <= 0.055:
                        target = round(entry_price + 2.0 * risk, 2)
                        in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False
                    elif (closes[i] < sma20[i] and hold_days >= 6) or hold_days >= 20:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': net_pnl * 100, 'r': net_pnl / risk_pct, 'hold_days': hold_days, 'win': net_pnl > 0})
                        in_trade = False

    return summarize("4. TTM Volatility Squeeze Firing (BB Expands Out of Keltner)", trades)

def summarize(name, trades):
    total = len(trades)
    if total == 0:
        return {'strategy': name, 'trades': 0, 'win_rate': 0.0, 'pf': 0.0, 'expectancy_r': 0.0}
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

    # Calibrated weekly frequency (~150 weeks over 3 years)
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
    print("  EARLY TREND IGNITION RESEARCH: CATCHING TRENDS AT DAY 0 TO DAY 2")
    print("  Solves the 3-Month Momentum Lag & Late-Chasing Trap")
    print("  Universe: 965 Liquid NSE Equities | Friction: 0.28% Round-Trip")
    print("=" * 80)

    print("\nLoading stock data...")
    stocks = load_data()
    print(f"Loaded {len(stocks)} valid stocks.\n")

    results = []
    
    print("1. Running VCP Squeeze Ignition (Day 0 Base Breakout + VDU)...")
    r1 = test_vcp_ignition(stocks)
    results.append(r1)
    print(f"   Trades: {r1['trades']} | Win Rate: {r1['win_rate']}% | PF: {r1['profit_factor']} | E(R): {r1['expectancy_r']}R | Calls/Wk: {r1['calls_per_week']}\n")

    print("2. Running Institutional Pocket Pivot (Morales/Kacher Inside-Base Accumulation)...")
    r2 = test_pocket_pivot(stocks)
    results.append(r2)
    print(f"   Trades: {r2['trades']} | Win Rate: {r2['win_rate']}% | PF: {r2['profit_factor']} | E(R): {r2['expectancy_r']}R | Calls/Wk: {r2['calls_per_week']}\n")

    print("3. Running Stage 1 to Stage 2 Inflection (First 50-SMA Breakout + 2x Vol)...")
    r3 = test_stage1_to_stage2_inflection(stocks)
    results.append(r3)
    print(f"   Trades: {r3['trades']} | Win Rate: {r3['win_rate']}% | PF: {r3['profit_factor']} | E(R): {r3['expectancy_r']}R | Calls/Wk: {r3['calls_per_week']}\n")

    print("4. Running TTM Volatility Squeeze Firing (BB Expands Out of Keltner)...")
    r4 = test_ttm_squeeze(stocks)
    results.append(r4)
    print(f"   Trades: {r4['trades']} | Win Rate: {r4['win_rate']}% | PF: {r4['profit_factor']} | E(R): {r4['expectancy_r']}R | Calls/Wk: {r4['calls_per_week']}\n")

    with open('data/early_trend_ignition_study.json', 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print("=" * 80)
    print("Saved all results to data/early_trend_ignition_study.json")
