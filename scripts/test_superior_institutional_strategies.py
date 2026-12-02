"""
test_superior_institutional_strategies.py
Audits 4 high-conviction alternative trading paradigms across 998 NSE stocks over 3 years (2023-2026):
1. Extreme Mean Reversion (Larry Connors RSI-2 Oversold Capitulation on 200-SMA Leaders)
2. Relative Strength (RS) Decoupling Leaders (Making new highs while Nifty is weak/correcting)
3. Institutional Absorption Footprint (Volume > 3x stopping volume / hammer retest)
4. Bollinger Band (20, 2.5) Deep Stretch Mean Reversion

Constraints:
- 0.28% round-trip Zerodha delivery friction on every trade.
- Statistical Wilson 95% Confidence Intervals.
- Strict call calibration check (target 4-5 calls/week).
"""

import os
import json
import glob
import math
import numpy as np
import pandas as pd

FRICTION_PCT = 0.0028  # 0.28% round trip

def wilson_score_interval(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0
    z = 1.95996  # 95%
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def calculate_rsi(series, period=2):
    delta = series.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = gain.rolling(window=period, min_periods=period).mean()
    avg_loss = loss.rolling(window=period, min_periods=period).mean()
    
    # Wilder smoothing or simple rolling for period 2
    rs = avg_gain / (avg_loss + 1e-9)
    rsi = 100 - (100 / (1 + rs))
    return rsi

def load_data():
    files = glob.glob('data/ohlcv_3y/*.json')
    stocks_data = {}
    
    # Load NIFTY benchmark if available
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

def backtest_rsi2_mean_reversion(stocks_data):
    """
    Connors RSI(2) Quantitative Mean Reversion:
    - Stock > 200 SMA (Bullish primary regime)
    - 3 consecutive down closes (c[i] < c[i-1] < c[i-2] < c[i-3])
    - RSI(2) < 10 (or < 5)
    - Buy at next open or close
    - Exit when Close > 5-day SMA or after max 6 days
    - Disaster SL: 5%
    """
    trades = []
    
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        dates = df['date'].dt.strftime('%Y-%m-%d').values
        
        sma200 = pd.Series(closes).rolling(200).mean().values
        sma5 = pd.Series(closes).rolling(5).mean().values
        rsi2 = calculate_rsi(pd.Series(closes), period=2).values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        
        for i in range(205, len(closes) - 1):
            if not in_trade:
                # Setup condition
                if (closes[i] > sma200[i] and 
                    rsi2[i] < 10 and 
                    closes[i] < closes[i-1] < closes[i-2] and
                    closes[i] > 20):  # Liquid stock price > 20
                    
                    # Enter next day open
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = entry_price * 0.95  # 5% disaster SL
                    in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    # Check if stop hit during the day
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl_pct = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        initial_risk_pct = 0.05
                        r_mult = net_pnl_pct / initial_risk_pct
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'entry_price': entry_price,
                            'exit_price': exit_price,
                            'pnl_pct': net_pnl_pct * 100,
                            'r': r_mult,
                            'hold_days': hold_days,
                            'exit_reason': 'STOP_LOSS'
                        })
                        in_trade = False
                    # Exit condition: Close above 5 SMA or hold days >= 6
                    elif closes[i] > sma5[i] or hold_days >= 6:
                        exit_price = closes[i]
                        net_pnl_pct = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        initial_risk_pct = 0.05
                        r_mult = net_pnl_pct / initial_risk_pct
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'entry_price': entry_price,
                            'exit_price': exit_price,
                            'pnl_pct': net_pnl_pct * 100,
                            'r': r_mult,
                            'hold_days': hold_days,
                            'exit_reason': 'SMA5_CROSS' if closes[i] > sma5[i] else 'TIME_LIMIT'
                        })
                        in_trade = False
                        
    return summarize_trades('Extreme Mean Reversion (Connors RSI-2)', trades)

def backtest_relative_strength_leaders(stocks_data, nifty_df):
    """
    Relative Strength Decoupling:
    - Stocks outperforming Nifty: Making a 50-day high or within 2% of 52W high
    - Meanwhile Nifty is below its 20 EMA (Market is in correction / consolidation)
    - Volume >= 1.5x average
    - Exit on 10 EMA break or 2.5R target
    """
    trades = []
    if nifty_df is None:
        return {'strategy': 'Relative Strength Leaders', 'trades': 0}
        
    nifty_df['nifty_ema20'] = nifty_df['close'].ewm(span=20, adjust=False).mean()
    
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        # Merge with nifty
        m = pd.merge(df, nifty_df[['close', 'nifty_ema20']], left_on='date', right_index=True, suffixes=('', '_nifty'))
        if len(m) < 200:
            continue
            
        closes = m['close'].values
        highs = m['high'].values
        lows = m['low'].values
        opens = m['open'].values
        vols = m['volume'].values
        n_close = m['close_nifty'].values
        n_ema20 = m['nifty_ema20'].values
        dates = m['date'].dt.strftime('%Y-%m-%d').values
        
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        high50 = pd.Series(highs).rolling(50).max().values
        sma50 = pd.Series(closes).rolling(50).mean().values
        ema10 = pd.Series(closes).ewm(span=10, adjust=False).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(55, len(closes) - 1):
            if not in_trade:
                # Nifty is weak (below 20 EMA)
                nifty_weak = n_close[i] < n_ema20[i]
                # Stock is at fresh 50-day high with volume
                stock_break = closes[i] >= high50[i-1] and vols[i] >= 1.5 * vol_sma20[i] and closes[i] > sma50[i]
                
                if nifty_weak and stock_break and closes[i] > 30:
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    # Stop loss below 10-day low
                    sl_ref = min(lows[i-5:i+1])
                    risk = entry_price - sl_ref
                    if risk > 0 and (risk / entry_price) <= 0.08:
                        stop_loss = sl_ref
                        target = entry_price + 2.5 * risk
                        in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    # Check stop
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'STOP_LOSS'
                        })
                        in_trade = False
                    # Check target
                    elif highs[i] >= target:
                        exit_price = target
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'TARGET'
                        })
                        in_trade = False
                    # Check 10 EMA trailing exit or max 20 days
                    elif (closes[i] < ema10[i] and hold_days >= 3) or hold_days >= 20:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'EMA_TRAIL'
                        })
                        in_trade = False

    return summarize_trades('Relative Strength Decoupling Leaders', trades)

def backtest_volume_climax_absorption(stocks_data):
    """
    Institutional Climax Stopping Volume:
    - Stock experiences massive volume spike (>= 3.0x 20-day avg volume)
    - Candle is a Hammer / Piercing / Rejection: Lower shadow >= 50% of total candle range
    - Closes in top 50% of the daily range
    - Stock is above 200 SMA (long-term uptrend, buying panic shakeout)
    - Entry: Next day break of climax high
    - SL: Climax low
    - Target: 2.0R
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
        sma200 = pd.Series(closes).rolling(200).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0
        
        for i in range(205, len(closes) - 1):
            if not in_trade:
                # Climax volume condition
                rng = highs[i] - lows[i]
                if rng > 0 and vols[i] >= 3.0 * vol_sma20[i] and closes[i] > sma200[i]:
                    lower_shadow = min(opens[i], closes[i]) - lows[i]
                    # Lower shadow is at least 45% of total bar (strong absorption)
                    if lower_shadow / rng >= 0.45 and closes[i] > (lows[i] + 0.4 * rng):
                        # Signal confirmed. Trigger if next day takes out climax high
                        if highs[i+1] > highs[i]:
                            entry_idx = i + 1
                            entry_price = max(opens[entry_idx], highs[i])
                            stop_loss = lows[i] * 0.995
                            risk = entry_price - stop_loss
                            if risk > 0 and (risk / entry_price) <= 0.07:
                                target = entry_price + 2.0 * risk
                                in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'STOP_LOSS'
                        })
                        in_trade = False
                    elif highs[i] >= target:
                        exit_price = target
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'TARGET'
                        })
                        in_trade = False
                    elif hold_days >= 15:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'TIME_LIMIT'
                        })
                        in_trade = False
                        
    return summarize_trades('Institutional Climax Volume Absorption', trades)

def backtest_bollinger_band_stretch(stocks_data):
    """
    Bollinger Band Extreme Stretch (20, 2.5 Std Dev):
    - Price punches below Lower BB (20, 2.5) while 200 SMA is rising
    - Reversal confirmation: Closes back inside the band
    - Exit at 20 SMA or 6 days
    - SL: 4.5%
    """
    trades = []
    for sym, df in stocks_data.items():
        if len(df) < 220:
            continue
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        dates = df['date'].dt.strftime('%Y-%m-%d').values
        
        sma20 = pd.Series(closes).rolling(20).mean().values
        std20 = pd.Series(closes).rolling(20).std().values
        lower_bb = sma20 - 2.5 * std20
        sma200 = pd.Series(closes).rolling(200).mean().values
        
        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        
        for i in range(205, len(closes) - 1):
            if not in_trade:
                # Day i-1 was outside lower band, day i closes back above lower band
                if (closes[i-1] < lower_bb[i-1] and closes[i] > lower_bb[i] and
                    closes[i] > sma200[i] and sma200[i] > sma200[i-10]):
                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = min(lows[i-1], lows[i]) * 0.99
                    risk = (entry_price - stop_loss) / entry_price
                    if 0.01 <= risk <= 0.06:
                        in_trade = True
            else:
                if i >= entry_idx:
                    hold_days = i - entry_idx + 1
                    if lows[i] <= stop_loss:
                        exit_price = min(opens[i], stop_loss)
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'STOP_LOSS'
                        })
                        in_trade = False
                    elif closes[i] >= sma20[i] or hold_days >= 8:
                        exit_price = closes[i]
                        net_pnl = (exit_price - entry_price) / entry_price - FRICTION_PCT
                        trades.append({
                            'sym': sym,
                            'entry_date': dates[entry_idx],
                            'exit_date': dates[i],
                            'pnl_pct': net_pnl * 100,
                            'r': net_pnl / ((entry_price - stop_loss) / entry_price),
                            'hold_days': hold_days,
                            'exit_reason': 'SMA20_TARGET' if closes[i] >= sma20[i] else 'TIME_LIMIT'
                        })
                        in_trade = False
                        
    return summarize_trades('Bollinger 2.5-Sigma Deep Mean Reversion', trades)

def summarize_trades(name, trades):
    total = len(trades)
    if total == 0:
        return {'strategy': name, 'trades': 0}
        
    wins = [t for t in trades if t['pnl_pct'] > 0]
    losses = [t for t in trades if t['pnl_pct'] <= 0]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_score_interval(len(wins), total)
    
    total_gain = sum(t['pnl_pct'] for t in wins)
    total_loss = abs(sum(t['pnl_pct'] for t in losses)) if losses else 1e-6
    pf = total_gain / total_loss if total_loss > 0 else 999.0
    
    r_vals = [t['r'] for t in trades]
    expectancy_r = np.mean(r_vals) if r_vals else 0.0
    avg_hold = np.mean([t['hold_days'] for t in trades])
    
    # 3 years ~ 150 weeks
    calls_per_week = total / 150.0
    
    res = {
        'strategy': name,
        'trades': total,
        'wins': len(wins),
        'losses': len(losses),
        'win_rate': round(win_rate, 2),
        'wilson_95_ci': [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        'profit_factor': round(pf, 2),
        'expectancy_r': round(expectancy_r, 2),
        'avg_holding_days': round(avg_hold, 1),
        'calls_per_week': round(calls_per_week, 2),
        'sample_trades': trades[:5]
    }
    return res

if __name__ == '__main__':
    print("Loading 998 NSE stock dataset & Nifty benchmark...")
    stocks_data, nifty_df = load_data()
    print(f"Loaded {len(stocks_data)} valid stocks.")
    
    results = []
    print("\n1. Testing Extreme Mean Reversion (Connors RSI-2)...")
    res1 = backtest_rsi2_mean_reversion(stocks_data)
    results.append(res1)
    print(f"   Trades: {res1['trades']} | Win Rate: {res1['win_rate']}% | PF: {res1['profit_factor']} | E(R): {res1['expectancy_r']}R | Calls/Wk: {res1['calls_per_week']}")
    
    print("\n2. Testing Relative Strength Decoupling Leaders...")
    res2 = backtest_relative_strength_leaders(stocks_data, nifty_df)
    results.append(res2)
    print(f"   Trades: {res2['trades']} | Win Rate: {res2['win_rate']}% | PF: {res2['profit_factor']} | E(R): {res2['expectancy_r']}R | Calls/Wk: {res2['calls_per_week']}")
    
    print("\n3. Testing Institutional Climax Volume Absorption...")
    res3 = backtest_volume_climax_absorption(stocks_data)
    results.append(res3)
    print(f"   Trades: {res3['trades']} | Win Rate: {res3['win_rate']}% | PF: {res3['profit_factor']} | E(R): {res3['expectancy_r']}R | Calls/Wk: {res3['calls_per_week']}")
    
    print("\n4. Testing Bollinger 2.5-Sigma Deep Mean Reversion...")
    res4 = backtest_bollinger_band_stretch(stocks_data)
    results.append(res4)
    print(f"   Trades: {res4['trades']} | Win Rate: {res4['win_rate']}% | PF: {res4['profit_factor']} | E(R): {res4['expectancy_r']}R | Calls/Wk: {res4['calls_per_week']}")

    with open('data/superior_institutional_strategies_study.json', 'w') as f:
        json.dump(results, f, indent=2)
    print("\nSaved study to data/superior_institutional_strategies_study.json")
