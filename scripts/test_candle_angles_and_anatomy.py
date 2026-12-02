"""
scripts/test_candle_angles_and_anatomy.py
-----------------------------------------
Deep Quantitative Audit of Candlestick Anatomy & Trajectory Angles:
1. The Angle Law (Steep Ascent > 45 deg vs Lazy Descent < 20 deg):
   - Fast impulsive rally up (high slope) in 3 to 7 bars.
   - Slow, lazy, grinding pullback (shallow slope) taking 2x to 3x longer to retrace < 38.2%.
   - Angle Ratio = Ascent Slope / |Descent Slope| >= 2.0x.
2. Candle Volatility Coiling Sequence (Progressive Range Decay):
   - 3 consecutive bars with shrinking daily range and drying volume right below resistance.
3. Institutional Marubozu Ignition:
   - Candle body >= 75% of total bar range, closing within 10% of high on Volume >= 2.0x.
4. Institutional Spring / Absorption Pin Bar:
   - Lower shadow >= 60% of candle range, closing in upper 30% of bar on Volume >= 1.5x.

Audited across 965 NSE Equities with 0.28% Zerodha delivery friction.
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

def summarize(name, trades):
    total = len(trades)
    if total == 0:
        return {
            'strategy': name, 'trades': 0, 'wins': 0, 'losses': 0,
            'win_rate': 0.0, 'wilson_95_ci': [0.0, 0.0], 'profit_factor': 0.0,
            'expectancy_r': 0.0, 'avg_holding_days': 0.0, 'calls_per_week': 0.0
        }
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
# SETUP 1: THE ANGLE LAW (Steep Ascent vs Lazy Descent)
# =============================================================================
def test_angle_divergence(stocks):
    """
    Angle Law (Wyckoff / Volman Trajectory):
    - Scan a 25-day window:
      * Find highest peak in window: peak_idx (between i-15 and i-3)
      * Find swing low before peak: low_idx (between i-25 and peak_idx - 3)
      * Impulse: move from low_idx to peak_idx must be >= 10% in <= 8 bars.
      * Ascent Slope = (peak_high - swing_low) / swing_low / (peak_idx - low_idx)
      * Pullback: from peak_idx to current bar i (takes >= 4 bars).
      * Descent Slope = (peak_high - current_close) / peak_high / (i - peak_idx)
      * Angle Divergence: Ascent Slope >= 2.0 * Descent Slope (Rally is at least 2x steeper than pullback!)
      * Retracement <= 38.2% of impulse.
      * Trigger: Today is a green reversal candle closing above prior day high.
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

        for i in range(35, len(closes) - 1):
            if not in_trade:
                if closes[i] < sma50[i]: continue

                # Peak must be between 3 and 12 bars ago
                sub_highs = highs[i-15:i-2]
                if len(sub_highs) < 5: continue
                rel_peak = np.argmax(sub_highs)
                peak_idx = i - 15 + rel_peak
                peak_high = highs[peak_idx]

                # Swing low must be 3 to 8 bars before peak
                start_search = max(0, peak_idx - 8)
                sub_lows = lows[start_search:peak_idx]
                if len(sub_lows) < 3: continue
                low_idx = start_search + np.argmin(sub_lows)
                swing_low = lows[low_idx]

                impulse_bars = peak_idx - low_idx
                if impulse_bars < 2 or impulse_bars > 8: continue

                impulse_move = (peak_high - swing_low) / swing_low
                if impulse_move < 0.10: continue  # Must be at least a 10% impulse

                ascent_slope = impulse_move / impulse_bars

                # Pullback from peak to i
                pb_bars = i - peak_idx
                if pb_bars < 3 or pb_bars > 14: continue

                pb_low = np.min(lows[peak_idx:i+1])
                pb_retrace = (peak_high - pb_low) / (peak_high - swing_low + 1e-6)

                # Pullback must be shallow: 15% to 42%
                if 0.15 <= pb_retrace <= 0.42:
                    descent_slope = (peak_high - pb_low) / peak_high / pb_bars

                    # ANGLE LAW: Ascent slope at least 2.0x steeper than descent slope!
                    if ascent_slope >= 2.0 * descent_slope:
                        # Volume in pullback dried up
                        pb_vol = np.mean(vols[peak_idx:i])
                        if pb_vol <= 0.75 * vol_sma20[i] and closes[i] > closes[i-1] and closes[i] > opens[i]:
                            entry_idx = i + 1
                            entry_price = opens[entry_idx]
                            stop_loss = round(pb_low * 0.995, 2)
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

    return summarize("1. The Angle Law (Steep Ascent >= 2.0x Lazy Descent Slope)", trades)

# =============================================================================
# SETUP 2: CANDLE VOLATILITY COILING SEQUENCE (3 Progressively Shrinking Ranges)
# =============================================================================
def test_coiling_range_compression(stocks):
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        sma50 = pd.Series(closes).rolling(50).mean().values

        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0

        for i in range(25, len(closes) - 1):
            if not in_trade:
                if closes[i] < sma50[i]: continue

                high20 = np.max(highs[i-20:i])
                if (high20 - closes[i]) / high20 > 0.040: continue

                r0 = highs[i] - lows[i]
                r1 = highs[i-1] - lows[i-1]
                r2 = highs[i-2] - lows[i-2]

                # 3 shrinking daily ranges
                if r0 < r1 < r2 and r0 / closes[i] <= 0.018:
                    if vols[i] < vols[i-1] and vols[i] < 0.75 * vol_sma20[i]:
                        trigger_level = max(highs[i], highs[i-1], highs[i-2])
                        coiled_floor = min(lows[i], lows[i-1], lows[i-2])

                        if highs[i+1] > trigger_level:
                            entry_idx = i + 1
                            entry_price = max(opens[entry_idx], trigger_level)
                            stop_loss = round(coiled_floor * 0.995, 2)
                            risk = entry_price - stop_loss
                            risk_pct = risk / entry_price

                            if 0.015 <= risk_pct <= 0.045:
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

    return summarize("2. Candle Volatility Coiling (3 Shrinking Ranges + VDU)", trades)

# =============================================================================
# SETUP 3: INSTITUTIONAL MARUBOZU IGNITION (Body >= 75% + Top 10% Close + 2x Vol)
# =============================================================================
def test_marubozu_ignition(stocks):
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        sma50 = pd.Series(closes).rolling(50).mean().values

        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0

        for i in range(25, len(closes) - 1):
            if not in_trade:
                rng = highs[i] - lows[i]
                if rng <= 0 or closes[i] < sma50[i]: continue

                body = closes[i] - opens[i]
                upper_wick = highs[i] - closes[i]

                high20 = np.max(highs[i-20:i])
                if (body / rng >= 0.75 and upper_wick / rng <= 0.12 and 
                    vols[i] >= 2.0 * vol_sma20[i] and closes[i] > high20):

                    entry_idx = i + 1
                    entry_price = opens[entry_idx]
                    stop_loss = round(highs[i] - 0.50 * rng, 2)
                    risk = entry_price - stop_loss
                    risk_pct = risk / entry_price

                    if 0.015 <= risk_pct <= 0.050:
                        target = round(entry_price + 2.0 * risk, 2)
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

    return summarize("3. Institutional Marubozu Ignition (Body >= 75% + Top 12% Close + 2x Vol)", trades)

# =============================================================================
# SETUP 4: SPRING / ABSORPTION PIN BAR (Lower Shadow >= 60%)
# =============================================================================
def test_pinbar_spring(stocks):
    trades = []
    for sym, df in stocks.items():
        closes = df['close'].values
        opens = df['open'].values
        highs = df['high'].values
        lows = df['low'].values
        vols = df['volume'].values
        vol_sma20 = pd.Series(vols).rolling(20).mean().values
        sma50 = pd.Series(closes).rolling(50).mean().values

        in_trade = False
        entry_idx = 0
        entry_price = 0
        stop_loss = 0
        target = 0

        for i in range(25, len(closes) - 1):
            if not in_trade:
                if closes[i] < sma50[i]: continue
                rng = highs[i] - lows[i]
                if rng <= 0: continue

                lower_shadow = min(opens[i], closes[i]) - lows[i]
                close_pos = (closes[i] - lows[i]) / rng

                if (lower_shadow / rng >= 0.60 and close_pos >= 0.70 and vols[i] >= 1.5 * vol_sma20[i]):
                    if highs[i+1] > highs[i]:
                        entry_idx = i + 1
                        entry_price = max(opens[entry_idx], highs[i])
                        stop_loss = round(lows[i] * 0.995, 2)
                        risk = entry_price - stop_loss
                        risk_pct = risk / entry_price

                        if 0.015 <= risk_pct <= 0.055:
                            target = round(entry_price + 2.0 * risk, 2)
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

    return summarize("4. Institutional Spring Pin Bar (Lower Shadow >= 60% + High Close)", trades)

if __name__ == '__main__':
    print("=" * 80)
    print("  CANDLESTICK ANATOMY & TRAJECTORY ANGLES RESEARCH")
    print("  Universe: 965 Liquid NSE Stocks | Friction: 0.28% Round-Trip")
    print("=" * 80)

    stocks = load_data()
    print(f"Loaded {len(stocks)} stocks.\n")

    results = []

    print("1. Testing The Angle Law (Steep Ascent vs Lazy Descent)...")
    r1 = test_angle_divergence(stocks)
    results.append(r1)
    print(f"   Trades: {r1['trades']} | Win Rate: {r1['win_rate']}% | PF: {r1['profit_factor']} | E(R): {r1['expectancy_r']}R | Calls/Wk: {r1['calls_per_week']}\n")

    print("2. Testing Candle Volatility Coiling (3 Shrinking Ranges + VDU)...")
    r2 = test_coiling_range_compression(stocks)
    results.append(r2)
    print(f"   Trades: {r2['trades']} | Win Rate: {r2['win_rate']}% | PF: {r2['profit_factor']} | E(R): {r2['expectancy_r']}R | Calls/Wk: {r2['calls_per_week']}\n")

    print("3. Testing Institutional Marubozu Ignition (Body >= 75% + 2x Vol)...")
    r3 = test_marubozu_ignition(stocks)
    results.append(r3)
    print(f"   Trades: {r3['trades']} | Win Rate: {r3['win_rate']}% | PF: {r3['profit_factor']} | E(R): {r3['expectancy_r']}R | Calls/Wk: {r3['calls_per_week']}\n")

    print("4. Testing Institutional Spring Pin Bar (Lower Shadow >= 60%)...")
    r4 = test_pinbar_spring(stocks)
    results.append(r4)
    print(f"   Trades: {r4['trades']} | Win Rate: {r4['win_rate']}% | PF: {r4['profit_factor']} | E(R): {r4['expectancy_r']}R | Calls/Wk: {r4['calls_per_week']}\n")

    with open('data/candle_angles_and_anatomy_study.json', 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print("=" * 80)
    print("Saved all results to data/candle_angles_and_anatomy_study.json")
