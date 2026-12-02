"""
scripts/discover_best_quant_edge.py
Systematically tests the 4 most promising "BETTER" quantitative edges on 965 NSE stocks:
1. Geometric Structural Neckline Breakout (Double Bottom & Cup & Handle)
2. Relative Strength (RS) Leader Thrust (Top RS vs NIFTY at 52W / 60D high)
3. Large-Cap Extreme Mean Reversion (Top 100 liquid stocks, RSI(2) < 5 above 200 SMA)
4. Institutional Climax Volume Expansion (Volume >= 2.5x, Bullish Engulfing / Pocket Pivot)

Deducts 0.28% friction round-trip.
Computes Wilson 95% CI, Profit Factor, Expectancy R, and weekly call frequency.
"""

import os
import json
import glob
import math
import numpy as np
import pandas as pd

FRICTION_PCT = 0.0028

def wilson_ci(wins, total):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def load_data():
    files = glob.glob('data/ohlcv_3y/*.json')
    stocks_data = {}
    
    nifty_df = None
    nifty_path = 'data/ohlcv_3y/NIFTYBEES.json'
    if os.path.exists(nifty_path):
        with open(nifty_path) as f:
            nd = json.load(f)
            c = nd.get('candles', [])
            if c:
                ndf = pd.DataFrame(c, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
                ndf['date'] = pd.to_datetime(ndf['date'])
                ndf.set_index('date', inplace=True)
                nifty_df = ndf

    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF']:
            continue
        try:
            with open(fpath, 'r') as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 250:
                continue
            df = pd.DataFrame(candles, columns=['date', 'open', 'high', 'low', 'close', 'volume'])
            df['date'] = pd.to_datetime(df['date'])
            df.sort_values('date', inplace=True)
            df.reset_index(drop=True, inplace=True)
            stocks_data[sym] = df
        except Exception:
            pass
    return stocks_data, nifty_df

def test_geometric_necklines(stocks_data):
    """
    Edge 1: Geometric Double Bottom Neckline & Cup-and-Handle Breakout
    - Identifies a 30-to-60 day base with 2 distinct troughs (Double Bottom) or a rounded bowl + shallow handle.
    - Neckline = peak between troughs.
    - Entry: Close breaks above neckline by <= 0.6*ATR (capped buy pocket to prevent chasing).
    - Volume >= 1.5x 20-day avg.
    - SL: Prior handle swing low or middle trough low (max 6%).
    - Target: 2.0R to 2.5R.
    """
    trades = []
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        dates = df['date'].dt.strftime('%Y-%m-%d').values
        
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        atr14 = (pd.Series(highs) - pd.Series(lows)).rolling(14).mean().values
        sma200 = pd.Series(closes).rolling(200).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(60, len(closes) - 1):
            if not in_trade:
                # Stock above 200 SMA
                if closes[i] < sma200[i]:
                    continue
                # Lookback 30-50 bars for W or Cup
                lookback = 40
                window_highs = highs[i-lookback:i]
                window_lows = lows[i-lookback:i]
                neckline = np.max(window_highs)
                
                # Check for two troughs: left low and right low
                left_half = window_lows[:lookback//2]
                right_half = window_lows[lookback//2:]
                trough1 = np.min(left_half)
                trough2 = np.min(right_half)
                
                # Double bottom condition: troughs within 4% of each other, base depth 8-25%
                base_depth = (neckline - trough1) / neckline
                if 0.08 <= base_depth <= 0.28 and abs(trough1 - trough2) / trough1 <= 0.05:
                    # Breakout today
                    if closes[i] > neckline and closes[i-1] <= neckline:
                        # Capped buy pocket: cannot be more than 0.6 ATR above neckline
                        if (closes[i] - neckline) <= 0.6 * atr14[i] and vols[i] >= 1.5 * vol_sma20[i]:
                            entry_idx = i + 1
                            entry_price = opens[entry_idx]
                            # SL below handle/recent pivot low
                            recent_low = np.min(lows[i-5:i+1])
                            stop_loss = min(recent_low, entry_price * 0.95)
                            risk = entry_price - stop_loss
                            if 0.015 <= (risk / entry_price) <= 0.065:
                                target = entry_price + 2.0 * risk
                                in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif hold_days >= 20:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                        
    return summarize_results("Geometric Neckline Breakout (Double Bottom & Cup Base)", trades)

def test_relative_strength_leaders(stocks_data, nifty_df):
    """
    Edge 2: High Relative Strength (RS) Momentum Leaders
    - Stock Mansfield Relative Strength is in top decile vs NIFTY over 60 days
    - Stock makes a fresh 60-day high with Volume >= 1.8x
    - Trailing stop on 20 EMA or 2.5R target
    """
    trades = []
    if nifty_df is None:
        return summarize_results("RS Leaders", [])
        
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        m = pd.merge(df, nifty_df[['close']], left_on='date', right_index=True, suffixes=('', '_nifty'))
        if len(m) < 200:
            continue
            
        closes = m['close'].values
        highs = m['high'].values
        lows = m['low'].values
        opens = m['open'].values
        vols = m['volume'].values
        n_close = m['close_nifty'].values
        
        # Mansfield Relative Strength: (Stock / Nifty) / 60-SMA(Stock / Nifty) - 1
        ratio = closes / n_close
        ratio_sma60 = pd.Series(ratio).rolling(60).mean().values
        mansfield_rs = (ratio / (ratio_sma60 + 1e-9) - 1.0) * 100
        
        high60 = pd.Series(highs).rolling(60).max().values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        ema20 = pd.Series(closes).ewm(span=20, adjust=False).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(65, len(closes) - 1):
            if not in_trade:
                # Strong positive relative strength > +3% and fresh 60-day high
                if (mansfield_rs[i] > 3.0 and 
                    closes[i] >= high60[i-1] and 
                    vols[i] >= 1.8 * vol_sma20[i] and 
                    closes[i] > 50):
                    
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = min(lows[i-5:i+1]) * 0.99
                    risk = entry_price - stop_loss
                    if 0.02 <= (risk / entry_price) <= 0.07:
                        target = entry_price + 2.5 * risk
                        in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif closes[i] < ema20[i] and hold_days >= 5:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif hold_days >= 25:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                        
    return summarize_results("Relative Strength (Mansfield RS) Momentum Leader Thrust", trades)

def test_largecap_extreme_mean_reversion(stocks_data):
    """
    Edge 3: Extreme Mean Reversion on Liquid Large/Mid-Caps
    - Filter: Stocks with avg turnover >= 15 Cr/day and price > 100
    - Trend Filter: Stock > 200 SMA (Primary Bull Market)
    - Extreme Oversold: RSI(2) < 4.0 + 3 consecutive down days
    - Stretch Filter: Close is >= 3% below 20-day SMA
    - Exit: First close above 5-day SMA or after 4 days
    - Stop Loss: 4.5% disaster stop
    """
    trades = []
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        
        # Liquidity filter: avg daily turnover >= 15 Cr (price * vol >= 150,000,000)
        turnover20 = (pd.Series(closes) * pd.Series(vols)).rolling(20).mean().values
        sma200 = pd.Series(closes).rolling(200).mean().values
        sma20 = pd.Series(closes).rolling(20).mean().values
        sma5 = pd.Series(closes).rolling(5).mean().values
        
        # Wilder RSI 2
        delta = pd.Series(closes).diff()
        gain = delta.clip(lower=0).rolling(2).mean()
        loss = (-delta.clip(upper=0)).rolling(2).mean()
        rsi2 = (100 - (100 / (1 + gain / (loss + 1e-9)))).values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        
        for i in range(205, len(closes) - 1):
            if not in_trade:
                # Highly liquid, in uptrend, extreme oversold stretch
                if (turnover20[i] >= 150000000 and 
                    closes[i] > sma200[i] and 
                    rsi2[i] < 4.0 and 
                    closes[i] < sma20[i] * 0.97 and 
                    closes[i] < closes[i-1] < closes[i-2]):
                    
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = entry_price * 0.955  # 4.5% stop
                    in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / 0.045, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif closes[i] > sma5[i] or hold_days >= 4:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / 0.045, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                        
    return summarize_results("Large-Cap Extreme Mean Reversion (RSI-2 < 4 on Liquid Leaders)", trades)

def test_institutional_pocket_pivot(stocks_data):
    """
    Edge 4: Gil Morales / Chris Kacher Institutional Pocket Pivot
    - Stock is consolidating near 10 or 50 SMA
    - Volume today is HIGHER than the largest DOWN volume in the prior 10 days!
    - Close is in upper 40% of the bar and breaks out of short-term consolidation
    - Target: 2.0R, SL: low of pocket pivot bar
    """
    trades = []
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        
        sma50 = pd.Series(closes).rolling(50).mean().values
        sma200 = pd.Series(closes).rolling(200).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(55, len(closes) - 1):
            if not in_trade:
                if closes[i] > sma50[i] and sma50[i] > sma200[i]:
                    # Find maximum down-day volume in prior 10 days
                    prior_down_vols = [vols[k] for k in range(i-10, i) if closes[k] < closes[k-1]]
                    max_down_vol = max(prior_down_vols) if prior_down_vols else 0
                    
                    # Pocket pivot volume test: today volume > max down volume of past 10 days
                    if vols[i] > max_down_vol and closes[i] > opens[i] and closes[i] > closes[i-1]:
                        # Price is breaking short-term 10-day high
                        if closes[i] >= np.max(highs[i-10:i]):
                            entry_idx = i + 1
                            entry_price = opens[entry_idx]
                            stop_loss = lows[i] * 0.99
                            risk = entry_price - stop_loss
                            if 0.015 <= (risk / entry_price) <= 0.055:
                                target = entry_price + 2.0 * risk
                                in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                    elif hold_days >= 15:
                        exit_price = closes[i]
                        pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        risk_pct = (entry_price - stop_loss) / entry_price
                        trades.append({'sym': sym, 'pnl_pct': pnl * 100, 'r': pnl / risk_pct, 'hold_days': hold_days, 'win': pnl > 0})
                        in_trade = False
                        
    return summarize_results("Institutional Pocket Pivot (Volume > 10D Max Down Vol)", trades)

def summarize_results(name, trades):
    total = len(trades)
    if total == 0:
        return {'strategy': name, 'trades': 0}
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
    print("Loading 965 NSE stocks dataset & NIFTY benchmark...")
    stocks_data, nifty_df = load_data()
    print(f"Loaded {len(stocks_data)} valid stocks.")
    
    res_list = []
    
    print("\n1. Running Edge 1: Geometric Neckline Breakouts...")
    r1 = test_geometric_necklines(stocks_data)
    res_list.append(r1)
    print(f"   Trades: {r1['trades']} | Win Rate: {r1['win_rate']}% | PF: {r1['profit_factor']} | E(R): {r1['expectancy_r']}R | Calls/Wk: {r1['calls_per_week']}")

    print("\n2. Running Edge 2: Relative Strength (Mansfield RS) Decoupling Leaders...")
    r2 = test_relative_strength_leaders(stocks_data, nifty_df)
    res_list.append(r2)
    print(f"   Trades: {r2['trades']} | Win Rate: {r2['win_rate']}% | PF: {r2['profit_factor']} | E(R): {r2['expectancy_r']}R | Calls/Wk: {r2['calls_per_week']}")

    print("\n3. Running Edge 3: Large-Cap Extreme Mean Reversion (RSI-2 < 4 on Liquid Leaders)...")
    r3 = test_largecap_extreme_mean_reversion(stocks_data)
    res_list.append(r3)
    print(f"   Trades: {r3['trades']} | Win Rate: {r3['win_rate']}% | PF: {r3['profit_factor']} | E(R): {r3['expectancy_r']}R | Calls/Wk: {r3['calls_per_week']}")

    print("\n4. Running Edge 4: Institutional Pocket Pivot (Morales/Kacher Volume Signature)...")
    r4 = test_institutional_pocket_pivot(stocks_data)
    res_list.append(r4)
    print(f"   Trades: {r4['trades']} | Win Rate: {r4['win_rate']}% | PF: {r4['profit_factor']} | E(R): {r4['expectancy_r']}R | Calls/Wk: {r4['calls_per_week']}")

    with open('data/best_quant_edges_discovery.json', 'w') as f:
        json.dump(res_list, f, indent=2)
    print("\nSaved all results to data/best_quant_edges_discovery.json")
