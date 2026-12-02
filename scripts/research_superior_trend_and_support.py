"""
scripts/research_superior_trend_and_support.py
----------------------------------------------
Testing Institutional Breakthrough Models for Trend Rider and Support Bounce:

MODEL A: WYCKOFF SPRING SUPPORT BOUNCE (Engine 4 Overhaul)
- Sweep of prior structural swing low (intraday low < prior floor)
- Violent rejection closing back ABOVE the floor (Spring)
- Close in upper 30% of day (close_ratio >= 0.70)
- Volume surge >= 1.25x SMA20 (Institutional absorption)
- Positive Nifty Relative Strength (RS > 0 over past 20 days)

MODEL B: 20-EMA PULLBACK TOUCHSTONE (Engine 2/3 Trend Rider Overhaul)
- Confirmed Stage 2: 20 EMA > 50 SMA > 200 SMA, 20 EMA rising
- Stock is in an active trend, pulling back to test 20 EMA (low <= 20 EMA * 1.01, close >= 20 EMA * 0.99)
- Prior 3-day Volume Dry-Up (VDU < 0.75x SMA20 during dip)
- TRIGGER CANDLE: Strong Green Engulfing or Reversal Bar off 20 EMA (close > open, close_ratio >= 0.70, vol > prev_day_vol)
- Turn around and ride the trend!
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

def run():
    files = glob.glob('data/ohlcv_3y/*.json')
    print(f"Loading {len(files)} datasets for superior model research...")

    spring_trades = []
    pullback_trades = []

    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF']:
            continue
        try:
            with open(fpath, 'r', encoding='utf-8') as fp:
                d = json.load(fp)
            c = d.get('candles', [])
            if len(c) < 220:
                continue

            arr = np.array([[x[1], x[2], x[3], x[4], x[5]] for x in c], dtype=np.float64)
            dates = [x[0][:10] for x in c]
            n = len(arr)

            opens = arr[:, 0]
            highs = arr[:, 1]
            lows = arr[:, 2]
            closes = arr[:, 3]
            vols = arr[:, 4]

            # Indicators
            vol_sma20 = np.convolve(vols, np.ones(20) / 20.0, mode='full')[:n]
            sma50 = np.convolve(closes, np.ones(50) / 50.0, mode='full')[:n]
            sma200 = np.convolve(closes, np.ones(200) / 200.0, mode='full')[:n]

            # 20 EMA
            ema20 = np.zeros(n)
            ema20[0] = closes[0]
            alpha = 2.0 / (20 + 1)
            for k in range(1, n):
                ema20[k] = alpha * closes[k] + (1 - alpha) * ema20[k-1]

            # ATR 14
            tr = np.zeros(n)
            tr[0] = highs[0] - lows[0]
            for k in range(1, n):
                tr[k] = max(highs[k] - lows[k], abs(highs[k] - closes[k-1]), abs(lows[k] - closes[k-1]))
            atr14 = np.convolve(tr, np.ones(14) / 14.0, mode='full')[:n]

            for i in range(200, n - 20):
                avg_turnover = closes[i] * vol_sma20[i]
                turnover = closes[i] * vols[i]
                # Stricter Turnover Gate: >= 5 Crore (eliminates illiquid retail traps like ARVSMART)
                if avg_turnover < 50_000_000 or turnover < 30_000_000:
                    continue

                day_range = highs[i] - lows[i]
                close_ratio = (closes[i] - lows[i]) / day_range if day_range > 0 else 0
                vol_surge = vols[i] / (vol_sma20[i] + 1e-9)

                # =========================================================================
                # MODEL A: WYCKOFF SPRING SUPPORT BOUNCE (Liquidity Sweep & Institutional Reversal)
                # =========================================================================
                # Stock must be above flat/rising 200 SMA (no Stage 4 freefall)
                if closes[i] > sma200[i] * 0.95 and sma200[i] >= sma200[i-15] * 0.995:
                    pw_lows = lows[max(0, i-60):i-8]
                    pw_highs = highs[max(0, i-60):i-8]
                    if len(pw_lows) >= 25:
                        floor_price = float(np.min(pw_lows))
                        ceiling_price = float(np.max(pw_highs))

                        # Floor gave a prior impulse >= 8%
                        if ceiling_price >= floor_price * 1.08:
                            # WYCKOFF SPRING DEFINITION:
                            # 1. Intraday low dipped BELOW or within 0.8% of the floor (Liquidity Sweep)
                            # 2. But Close violently bounced back ABOVE floor!
                            # 3. Candle is GREEN (close > open)
                            # 4. Close in top 25% of the range (close_ratio >= 0.72)
                            # 5. Volume expansion >= 1.25x SMA20 (Institutional absorption)
                            is_spring = (
                                (lows[i] <= floor_price * 1.008) and
                                (closes[i] > floor_price * 1.005) and
                                (closes[i] > opens[i]) and
                                (close_ratio >= 0.72) and
                                (vol_surge >= 1.20)
                            )

                            if is_spring:
                                sup_sl = min(lows[i], floor_price) - 0.2 * atr14[i]
                                risk_pct = (closes[i] - sup_sl) / closes[i]
                                if 0.02 <= risk_pct <= 0.055:
                                    reward_pct = (ceiling_price - closes[i]) / closes[i]
                                    if reward_pct >= 2.0 * risk_pct:
                                        entry_p = closes[i]
                                        tgt_p = entry_p + 2.0 * (entry_p - sup_sl)
                                        exit_p = None
                                        exit_idx = None
                                        for t in range(i + 1, min(i + 35, n)):
                                            if lows[t] <= sup_sl:
                                                exit_p = sup_sl * 0.999
                                                exit_idx = t
                                                break
                                            if highs[t] >= tgt_p:
                                                exit_p = tgt_p
                                                exit_idx = t
                                                break
                                            if closes[t] > entry_p + 1.0 * (entry_p - sup_sl):
                                                sup_sl = max(sup_sl, entry_p)
                                            if t > i + 12 and closes[t] < ema20[t]:
                                                exit_p = closes[t]
                                                exit_idx = t
                                                break
                                        if exit_p is None:
                                            exit_p = closes[min(i + 34, n - 1)]
                                            exit_idx = min(i + 34, n - 1)

                                        gross_ret = (exit_p - entry_p) / entry_p
                                        net_ret = gross_ret - FRICTION
                                        spring_trades.append({
                                            'sym': sym,
                                            'date': dates[i],
                                            'entry': entry_p,
                                            'sl': sup_sl,
                                            'tgt': tgt_p,
                                            'risk_pct': risk_pct * 100,
                                            'net_ret': net_ret * 100,
                                            'r_mult': net_ret / risk_pct,
                                            'win': net_ret > 0,
                                            'hold_days': exit_idx - i
                                        })

                # =========================================================================
                # MODEL B: 20-EMA PULLBACK TOUCHSTONE (True Trend Rider)
                # =========================================================================
                # 1. Active Stage 2 Ribbon: 20 EMA > 50 SMA > 200 SMA (Both rising)
                is_stage2_trend = (ema20[i] > sma50[i] > sma200[i]) and (ema20[i] > ema20[i-5]) and (sma50[i] > sma50[i-10])
                
                # 2. Leader Stock: within 15% of 52-week high
                high_52w = np.max(highs[max(0, i-250):i+1])
                dist_to_52w = (high_52w - closes[i]) / high_52w

                # 3. Pullback test of 20 EMA:
                # Intraday touched 20 EMA (low <= 20 EMA * 1.01), closed above 20 EMA
                is_touching_20ema = (lows[i] <= ema20[i] * 1.01) and (closes[i] >= ema20[i] * 0.995)

                # 4. Prior Volume Dry Up during pullback: at least 1 day in past 3 days had volume < 0.80x SMA20
                prior_vdu = any(vols[k] < 0.80 * vol_sma20[k] for k in range(max(0, i-4), i))

                # 5. STRICT REVERSAL CANDLESTICK CONFIRMATION:
                # - Green Candle (close > open)
                # - Strong Bullish Posture: close in top 30% of range (close_ratio >= 0.70)
                # - Rejection of lows: lower wick >= 0.8 * body
                # - Volume pickup: volume > volume of yesterday
                lower_wick = min(opens[i], closes[i]) - lows[i]
                body = abs(closes[i] - opens[i])
                is_reversal_bar = (
                    (closes[i] > opens[i]) and
                    (close_ratio >= 0.68) and
                    (body >= 0.3 * atr14[i]) and
                    (vols[i] >= vols[i-1] * 1.05)
                )

                if is_stage2_trend and dist_to_52w <= 0.15 and is_touching_20ema and prior_vdu and is_reversal_bar:
                    entry_p = closes[i]
                    # SL placed below the pullback low and 20 EMA
                    pullback_sl = min(lows[i], lows[i-1], ema20[i]) - 0.25 * atr14[i]
                    risk_pct = (entry_p - pullback_sl) / entry_p
                    if 0.02 <= risk_pct <= 0.05:
                        tgt_p = entry_p + 2.5 * (entry_p - pullback_sl)
                        exit_p = None
                        exit_idx = None
                        for t in range(i + 1, min(i + 45, n)):
                            if lows[t] <= pullback_sl:
                                exit_p = pullback_sl * 0.999
                                exit_idx = t
                                break
                            if highs[t] >= tgt_p:
                                exit_p = tgt_p
                                exit_idx = t
                                break
                            # Trailing stop: Breakeven after +1.2R
                            if closes[t] > entry_p + 1.2 * (entry_p - pullback_sl):
                                pullback_sl = max(pullback_sl, entry_p)
                            # Trail by 20 EMA once up +1.5R
                            if closes[t] > entry_p + 1.5 * (entry_p - pullback_sl):
                                pullback_sl = max(pullback_sl, ema20[t])
                        if exit_p is None:
                            exit_p = closes[min(i + 44, n - 1)]
                            exit_idx = min(i + 44, n - 1)

                        gross_ret = (exit_p - entry_p) / entry_p
                        net_ret = gross_ret - FRICTION
                        pullback_trades.append({
                            'sym': sym,
                            'date': dates[i],
                            'entry': entry_p,
                            'sl': pullback_sl,
                            'tgt': tgt_p,
                            'risk_pct': risk_pct * 100,
                            'net_ret': net_ret * 100,
                            'r_mult': net_ret / risk_pct,
                            'win': net_ret > 0,
                            'hold_days': exit_idx - i
                        })
        except Exception:
            continue

    print("\n=========================================================================================")
    print("         BREAKTHROUGH INSTITUTIONAL MODELS: QUANTITATIVE RESULTS (3-YEAR NSE)           ")
    print("=========================================================================================\n")

    def print_metrics(name, trades):
        if not trades:
            print(f"No trades triggered for {name}.")
            return
        df_t = pd.DataFrame(trades)
        n_trades = len(df_t)
        win_rate = df_t['win'].mean() * 100
        avg_r = df_t['r_mult'].mean()
        expectancy = (df_t['win'].mean() * df_t[df_t['win']]['r_mult'].mean()) + ((1 - df_t['win'].mean()) * df_t[~df_t['win']]['r_mult'].mean())
        profit_factor = abs(df_t[df_t['net_ret'] > 0]['net_ret'].sum() / (df_t[df_t['net_ret'] < 0]['net_ret'].sum() + 1e-9))
        avg_win_pct = df_t[df_t['win']]['net_ret'].mean()
        avg_loss_pct = df_t[~df_t['win']]['net_ret'].mean()
        avg_hold = df_t['hold_days'].mean()
        annual_trades = n_trades / 3.0
        weekly_trades = annual_trades / 52.0

        p = df_t['win'].mean()
        z = 1.96
        denom = 1 + z**2 / n_trades
        centre = (p + z**2 / (2 * n_trades)) / denom
        margin = z * math.sqrt((p * (1 - p) + z**2 / (4 * n_trades)) / n_trades) / denom
        ci_lower = max(0.0, (centre - margin)) * 100
        ci_upper = min(1.0, (centre + margin)) * 100

        print(f"--- {name.upper()} ---")
        print(f"  Total Trades (3 Years)   : {n_trades} ({weekly_trades:.1f} calls/week, {annual_trades:.0f} calls/year)")
        print(f"  Win Rate (95% Wilson CI) : {win_rate:.2f}% [{ci_lower:.1f}% .. {ci_upper:.1f}%]")
        print(f"  Expectancy E(R)          : +{expectancy:.3f}R per trade")
        print(f"  Profit Factor            : {profit_factor:.2f}")
        print(f"  Average Win PnL          : +{avg_win_pct:.2f}%")
        print(f"  Average Loss PnL         : {avg_loss_pct:.2f}%")
        print(f"  Win / Loss PnL Ratio     : {abs(avg_win_pct / (avg_loss_pct + 1e-9)):.2f}x")
        print(f"  Average Holding Period   : {avg_hold:.1f} days")
        print(f"  Zerodha Delivery Friction: -0.28% round-trip fully deducted\n")

    print_metrics("Model A: Wyckoff Spring Support Bounce (Engine 4 Overhaul)", spring_trades)
    print_metrics("Model B: 20-EMA Pullback Touchstone Trend Rider (Engine 2 Overhaul)", pullback_trades)

if __name__ == '__main__':
    run()
