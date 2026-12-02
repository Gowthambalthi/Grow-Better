"""
scripts/research_true_vs_false_breakouts.py
Deep Quantitative Research Study on NSE Equities (3-Year Dataset, 904 Liquid Stocks)
Topic: Mathematically distinguishing True Breakouts from False Breakouts (Bull Traps).

Definitions:
- Breakout Event: Daily Close > 30-Day Base High (excluding current bar)
- True Breakout: Reaches >= +10% gain within 20 sessions without breaking base low.
- False Breakout: Closes back below base high within 3 sessions and drops to <= -5% or stops out.

Metrics Evaluated:
1. Base Tightness: Base Range % (High - Low) / Low over 30 days
2. Volatility Contraction: Ratio of ATR(5) / ATR(20) before breakout day
3. Volume Dry-Up before Break: 3-day avg volume before break / 20-day SMA volume
4. Breakout Day Close Location: (Close - Low) / (High - Low) (Closing strength)
5. Breakout Day Volume Surge: Breakout Volume / 20-day SMA volume
6. Breakout Candle Range vs ATR: (High - Low) / ATR(14)
7. Relative Strength vs NIFTY: 60-day stock return - 60-day Nifty return
8. Market Regime: NIFTY > 50 EMA
"""

import os
import sys
sys.path.append(os.getcwd())
import json
import numpy as np
import pandas as pd

OHLCV_3Y_DIR = "data/ohlcv_3y"
FILTERED_FILE = "data/universe_filtered.json"

def run_study():
    print("=" * 115)
    print("      DEEP QUANTITATIVE RESEARCH: TRUE BREAKOUTS VS FALSE BREAKOUTS (NSE 3-YEAR AUDIT)      ")
    print("=" * 115, flush=True)

    with open(FILTERED_FILE) as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    with open('data/ohlcv_3y/NIFTYBEES.json') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values
    nifty_map = {n_dates[k]: (n_closes[k] > n_ema50[k]) for k in range(len(n_dates))}
    nifty_close_map = {n_dates[k]: n_closes[k] for k in range(len(n_dates))}

    true_breakouts = []
    false_breakouts = []

    for sym in symbols:
        p = f"{OHLCV_3Y_DIR}/{sym}.json"
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                candles = json.load(f).get('candles', [])
        except:
            continue
        if len(candles) < 260:
            continue

        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        volumes = np.array([float(c[5]) for c in candles])

        tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
        tr = np.insert(tr, 0, highs[0] - lows[0])
        atr14 = pd.Series(tr).rolling(14).mean().values
        atr5 = pd.Series(tr).rolling(5).mean().values
        atr20 = pd.Series(tr).rolling(20).mean().values

        avgVol20 = pd.Series(volumes).rolling(20).mean().values
        volRatio = volumes / (avgVol20 + 1e-9)

        base_high_30 = pd.Series(highs).shift(1).rolling(30).max().values
        base_low_30 = pd.Series(lows).shift(1).rolling(30).min().values

        for i in range(200, len(closes) - 25):
            c_date = dates[i]
            curr_c = closes[i]
            bH = base_high_30[i]
            bL = base_low_30[i]
            curr_atr = atr14[i]

            if np.isnan(bH) or bH <= 0 or np.isnan(bL) or bL <= 0 or np.isnan(curr_atr) or curr_atr <= 0:
                continue

            # Check if breakout occurred on bar i (first close above baseHigh)
            if not (curr_c > bH * 1.005 and closes[i-1] <= bH):
                continue

            # Quant features at moment of breakout:
            # 1. Base tightness (%)
            base_range_pct = ((bH - bL) / bL) * 100.0

            # 2. Volatility contraction prior to break (ATR5 / ATR20)
            vol_contraction_ratio = (atr5[i-1] / (atr20[i-1] + 1e-9)) if not np.isnan(atr5[i-1]) and not np.isnan(atr20[i-1]) else 1.0

            # 3. Volume dry up before break (3-day avg vol before break / 20-day SMA)
            pre_break_vol_ratio = np.mean(volumes[i-3:i]) / (avgVol20[i-1] + 1e-9)

            # 4. Breakout day candle close location (0.0 to 1.0)
            candle_range = highs[i] - lows[i]
            close_location = (curr_c - lows[i]) / (candle_range + 1e-9) if candle_range > 0 else 0.5
            upper_wick_ratio = (highs[i] - max(opens[i], curr_c)) / (candle_range + 1e-9) if candle_range > 0 else 0.0

            # 5. Breakout day volume surge
            bo_vol_surge = volRatio[i]

            # 6. Breakout candle range vs ATR14
            range_expansion_ratio = candle_range / curr_atr

            # 7. Relative strength vs Nifty 60d
            n_curr = nifty_close_map.get(c_date, 1.0)
            n_prev = nifty_close_map.get(dates[i-60], n_curr)
            n_ret60 = ((n_curr - n_prev) / n_prev) * 100.0 if n_prev > 0 else 0.0
            stock_ret60 = ((curr_c - closes[i-60]) / closes[i-60]) * 100.0
            rs60 = stock_ret60 - n_ret60

            # 8. Market regime
            market_bull = 1 if nifty_map.get(c_date, True) else 0

            # 9. Track outcome over next 20 sessions
            target_hit = False
            failed = False
            max_gain = 0.0
            max_loss = 0.0

            for d in range(1, 21):
                f_idx = i + d
                if f_idx >= len(closes):
                    break
                gain = ((highs[f_idx] - curr_c) / curr_c) * 100.0
                loss = ((lows[f_idx] - curr_c) / curr_c) * 100.0
                if gain > max_gain:
                    max_gain = gain
                if loss < max_loss:
                    max_loss = loss

                # Target criteria (+10%)
                if gain >= 10.0:
                    target_hit = True
                    break

                # Failure criteria: closed below base within 3 sessions and hit <= -5%
                if d <= 3 and closes[f_idx] < bH * 0.99:
                    failed = True

                if loss <= -5.0:
                    failed = True
                    break

            record = {
                'symbol': sym,
                'date': c_date,
                'base_range_pct': base_range_pct,
                'vol_contraction_ratio': vol_contraction_ratio,
                'pre_break_vol_ratio': pre_break_vol_ratio,
                'close_location': close_location,
                'upper_wick_ratio': upper_wick_ratio,
                'bo_vol_surge': bo_vol_surge,
                'range_expansion_ratio': range_expansion_ratio,
                'rs60': rs60,
                'market_bull': market_bull,
                'max_gain': max_gain,
                'max_loss': max_loss
            }

            if target_hit and max_loss > -6.0:
                true_breakouts.append(record)
            elif failed or max_loss <= -5.0:
                false_breakouts.append(record)

    df_true = pd.DataFrame(true_breakouts)
    df_false = pd.DataFrame(false_breakouts)

    print(f"Total Breakout Events Analyzed: {len(df_true) + len(df_false)}")
    print(f"  • True Breakouts (Clean +10%+ follow-through): {len(df_true)} ({len(df_true)/(len(df_true)+len(df_false))*100:.1f}%)")
    print(f"  • False Breakouts (Quick failure / bull trap): {len(df_false)} ({len(df_false)/(len(df_true)+len(df_false))*100:.1f}%)\n")

    print("=" * 115)
    print("      QUANTITATIVE SIGNATURE COMPARISON: TRUE BREAKOUTS VS FALSE BREAKOUTS (BULL TRAPS)      ")
    print("=" * 115)
    print(f"{'Feature / Metric':<38} {'True Breakout (Mean)':<24} {'False Breakout (Mean)':<24} {'Divergence / Statistical Edge'}")
    print("-" * 115)

    metrics = [
        ('Base Tightness (Range %)', 'base_range_pct', 'Lower is better (Tighter base)', '%'),
        ('Volatility Contraction (ATR5 / ATR20)', 'vol_contraction_ratio', '< 1.0 indicates pre-break coiling', 'x'),
        ('Pre-Break Volume Dry-Up (Vol / SMA20)', 'pre_break_vol_ratio', '< 1.0 indicates quiet absorption', 'x'),
        ('Breakout Day Close Location (0 to 1)', 'close_location', '>= 0.75 means closing at highs', ''),
        ('Breakout Day Upper Wick Ratio', 'upper_wick_ratio', 'Lower means minimal overhead rejection', ''),
        ('Breakout Day Volume Surge (Vol / SMA20)', 'bo_vol_surge', '>= 1.5x proves institutional buying', 'x'),
        ('Range Expansion Ratio (Range / ATR14)', 'range_expansion_ratio', '> 1.3x indicates energetic ignition', 'x'),
        ('3-Month Relative Strength vs NIFTY', 'rs60', 'Positive means institutional market leader', '%'),
        ('Market Regime Bullish (NIFTY > 50 EMA)', 'market_bull', '1.0 = Bull market backdrop', '')
    ]

    summary_comparison = []

    for label, col, note, unit in metrics:
        t_val = df_true[col].mean()
        f_val = df_false[col].mean()
        diff = t_val - f_val

        t_str = f"{t_val:.2f}{unit}"
        f_str = f"{f_val:.2f}{unit}"
        diff_str = f"{diff:+.2f}{unit} ({note})"

        print(f"{label:<38} {t_str:<24} {f_str:<24} {diff_str}")

        summary_comparison.append({
            'metric': label,
            'true_mean': round(t_val, 3),
            'false_mean': round(f_val, 3),
            'divergence': round(diff, 3),
            'note': note
        })

    print("=" * 115)

    with open('data/true_vs_false_breakout_study.json', 'w') as f:
        json.dump(summary_comparison, f, indent=2)

if __name__ == '__main__':
    run_study()
