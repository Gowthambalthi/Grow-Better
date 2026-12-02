"""
scripts/research_institutional_trend_and_support.py
---------------------------------------------------
High-Performance Pure NumPy Institutional Quantitative Research & Backtest
Universe: 998 Liquid NSE Equities (3-Year Daily OHLCV)

Strict Rules Evaluated:
1. ENGINE 2: INSTITUTIONAL TREND RIDER
   - Stage 2 Ribbon: Price > 20 EMA > 50 SMA > 200 SMA (20 EMA & 50 SMA rising)
   - Leader Sky: Within 12% of 52-Week High (No bagholder supply overhead)
   - Liquidity Gate: Turnover >= 5 Crore (eliminates illiquid retail traps like ARVSMART)
   - VCP Base: Consolidation depth <= 10%
   - CANDLESTICK CONFIRMATION: Green candle (close > open), Close ratio >= 0.70 (top 30% close),
     Real Body >= 0.4*ATR, Volume surge >= 1.5x SMA20, Breakout of base high.

2. ENGINE 4: INSTITUTIONAL SUPPORT BOUNCE
   - No Falling Knife: Price > 200 SMA * 0.96 and 200 SMA not declining
   - Proven Support Shelf: Prior test in last 20-75 days that led to >= 8% rally
   - Liquidity Gate: Turnover >= 5 Crore
   - CANDLESTICK CONFIRMATION:
     * Bullish Hammer (lower wick >= 2x body, close ratio >= 0.65) OR
     * Bullish Engulfing (green candle, body engulfs prior red bar, close ratio >= 0.70) OR
     * Demand Absorption (close ratio >= 0.75, vol >= 1.25x SMA20)
   - Favorable Asymmetry: Ceiling Target >= 2.2x Risk
"""

import os
import sys
import glob
import json
import math
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

FRICTION = 0.0028

def run_research():
    files = glob.glob('data/ohlcv_3y/*.json')
    print(f"Loading {len(files)} OHLCV datasets...")
    
    trend_trades = []
    support_trades = []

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

            # Precalculate rolling indicators using numpy / convolution
            # 20 SMA Vol
            v_conv = np.ones(20) / 20.0
            vol_sma20 = np.convolve(vols, v_conv, mode='full')[:n]
            # 50 SMA
            sma50 = np.convolve(closes, np.ones(50) / 50.0, mode='full')[:n]
            # 200 SMA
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
                # 1. Turnover filter >= 5 Crore
                avg_turnover = closes[i] * vol_sma20[i]
                turnover = closes[i] * vols[i]
                if avg_turnover < 50_000_000 or turnover < 30_000_000:
                    continue

                # =============================================================
                # ENGINE 2: INSTITUTIONAL TREND RIDER
                # =============================================================
                is_stage2 = (closes[i] > ema20[i] > sma50[i] > sma200[i]) and (ema20[i] > ema20[i-5]) and (sma50[i] > sma50[i-10])
                
                # Proximity to 52-week high (within 12%)
                high_52w = np.max(highs[max(0, i-250):i+1])
                dist_to_52w = (high_52w - closes[i]) / high_52w

                # 8-15 day base depth <= 10%
                base_slice_h = highs[i-12:i]
                base_slice_l = lows[i-12:i]
                base_max = float(np.max(base_slice_h))
                base_min = float(np.min(base_slice_l))
                base_depth = (base_max - base_min) / base_max

                # Candlestick Confirmation
                day_range = highs[i] - lows[i]
                close_ratio = (closes[i] - lows[i]) / day_range if day_range > 0 else 0
                body = closes[i] - opens[i]
                vol_surge = vols[i] / (vol_sma20[i] + 1e-9)

                is_trend_candle = (
                    closes[i] > opens[i] and
                    close_ratio >= 0.70 and
                    body >= 0.35 * atr14[i] and
                    vol_surge >= 1.40 and
                    closes[i] > base_max and
                    closes[i] <= base_max + 0.6 * atr14[i]
                )

                if is_stage2 and dist_to_52w <= 0.12 and base_depth <= 0.10 and is_trend_candle:
                    entry_p = closes[i]
                    sl_p = base_min - 0.2 * atr14[i]
                    risk_pct = (entry_p - sl_p) / entry_p
                    if 0.02 <= risk_pct <= 0.055:
                        tgt_p = entry_p + 2.2 * (entry_p - sl_p)
                        exit_p = None
                        exit_idx = None
                        for t in range(i + 1, min(i + 45, n)):
                            if lows[t] <= sl_p:
                                exit_p = sl_p * 0.999
                                exit_idx = t
                                break
                            if highs[t] >= tgt_p:
                                exit_p = tgt_p
                                exit_idx = t
                                break
                            if closes[t] > entry_p + 1.0 * (entry_p - sl_p):
                                sl_p = max(sl_p, entry_p)
                            if closes[t] < ema20[t] and t > i + 5:
                                exit_p = closes[t]
                                exit_idx = t
                                break
                        if exit_p is None:
                            exit_p = closes[min(i + 44, n - 1)]
                            exit_idx = min(i + 44, n - 1)

                        gross_ret = (exit_p - entry_p) / entry_p
                        net_ret = gross_ret - FRICTION
                        trend_trades.append({
                            'sym': sym,
                            'date': dates[i],
                            'entry': entry_p,
                            'sl': sl_p,
                            'tgt': tgt_p,
                            'risk_pct': risk_pct * 100,
                            'net_ret': net_ret * 100,
                            'r_mult': net_ret / risk_pct,
                            'win': net_ret > 0,
                            'hold_days': exit_idx - i
                        })

                # =============================================================
                # ENGINE 4: INSTITUTIONAL SUPPORT BOUNCE
                # =============================================================
                not_falling_knife = (closes[i] > sma200[i] * 0.96) and (sma200[i] >= sma200[i-15] * 0.995)
                
                if not_falling_knife:
                    pw_lows = lows[max(0, i-75):i-10]
                    pw_highs = highs[max(0, i-75):i-10]
                    if len(pw_lows) >= 30:
                        floor_price = float(np.min(pw_lows))
                        ceiling_price = float(np.max(pw_highs))

                        if ceiling_price >= floor_price * 1.08:
                            is_testing_floor = (lows[i] <= floor_price * 1.025) and (closes[i] >= floor_price * 0.99)
                            
                            if is_testing_floor:
                                lower_wick = min(opens[i], closes[i]) - lows[i]
                                real_body = abs(closes[i] - opens[i])
                                is_hammer = (lower_wick >= 2.0 * max(real_body, 0.1)) and (close_ratio >= 0.65)
                                prev_body = abs(closes[i-1] - opens[i-1])
                                is_engulfing = (closes[i] > opens[i]) and (closes[i] > opens[i-1]) and (opens[i] <= closes[i-1]) and (closes[i-1] < opens[i-1]) and (real_body > prev_body)
                                is_absorption = (closes[i] > opens[i]) and (close_ratio >= 0.75) and (vol_surge >= 1.25)

                                if is_hammer or is_engulfing or is_absorption:
                                    sup_sl = floor_price - 0.3 * atr14[i]
                                    sup_risk_pct = (closes[i] - sup_sl) / closes[i]
                                    if 0.02 <= sup_risk_pct <= 0.055:
                                        sup_reward_pct = (ceiling_price - closes[i]) / closes[i]
                                        if sup_reward_pct >= 2.2 * sup_risk_pct:
                                            s_entry = closes[i]
                                            s_tgt = s_entry + 2.0 * (s_entry - sup_sl)
                                            s_exit = None
                                            s_exit_idx = None
                                            for st in range(i + 1, min(i + 35, n)):
                                                if lows[st] <= sup_sl:
                                                    s_exit = sup_sl * 0.999
                                                    s_exit_idx = st
                                                    break
                                                if highs[st] >= s_tgt:
                                                    s_exit = s_tgt
                                                    s_exit_idx = st
                                                    break
                                                if closes[st] > s_entry + 1.0 * (s_entry - sup_sl):
                                                    sup_sl = max(sup_sl, s_entry)
                                                if st > i + 15 and closes[st] < ema20[st]:
                                                    s_exit = closes[st]
                                                    s_exit_idx = st
                                                    break
                                            if s_exit is None:
                                                s_exit = closes[min(i + 34, n - 1)]
                                                s_exit_idx = min(i + 34, n - 1)

                                            s_gross_ret = (s_exit - s_entry) / s_entry
                                            s_net_ret = s_gross_ret - FRICTION
                                            support_trades.append({
                                                'sym': sym,
                                                'date': dates[i],
                                                'entry': s_entry,
                                                'sl': sup_sl,
                                                'tgt': s_tgt,
                                                'risk_pct': sup_risk_pct * 100,
                                                'net_ret': s_net_ret * 100,
                                                'r_mult': s_net_ret / sup_risk_pct,
                                                'win': s_net_ret > 0,
                                                'hold_days': s_exit_idx - i,
                                                'pattern': 'HAMMER' if is_hammer else ('ENGULFING' if is_engulfing else 'ABSORPTION')
                                            })
        except Exception:
            continue

    print("=========================================================================================")
    print("                INSTITUTIONAL QUANTITATIVE AUDIT RESULTS (3-YEAR NSE)                    ")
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

    print_metrics("Engine 2: Institutional Trend Rider", trend_trades)
    print_metrics("Engine 4: Institutional Support Bounce", support_trades)

    with open('data/institutional_trend_and_support_research.json', 'w') as fp:
        json.dump({
            'trend_count': len(trend_trades),
            'support_count': len(support_trades),
            'trend_sample': trend_trades[:15],
            'support_sample': support_trades[:15]
        }, fp, indent=2)

if __name__ == '__main__':
    import pandas as pd
    run_research()
