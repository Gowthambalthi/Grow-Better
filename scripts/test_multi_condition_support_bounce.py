import os
import json
import math
import numpy as np
import pandas as pd

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def run_multi_condition_study():
    print("Loading 3-year OHLCV data across full universe...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip
    
    # We will test 4 progressive models:
    # Model 1: Naive EMA Bounce (Close touched 50 EMA and bounced)
    # Model 2: Structural Horizontal Demand Floor (2+ touches, NO EMA dependence)
    # Model 3: Structural Horizontal + Volume Dry-up on dip + Volume Ignition on bounce + Candle Wick Rejection
    # Model 4: Full Institutional Multi-Condition Confluence (Horizontal Floor + VDU Pullback + Rejection Wick + Vol Surge + RSI Divergence + Overhead Room + Weekly Uptrend)

    results = {
        'Model 1: Naive EMA Bounce': [],
        'Model 2: Horizontal Structural Floor (2+ Touches)': [],
        'Model 3: Structural + VDU Pullback + Rejection Wick + Vol Surge': [],
        'Model 4: Institutional Confluence (Structural + VDU + Wick + Vol Surge + RSI Divergence + Sky Clearance)': []
    }

    total_stocks = 0

    for sym in symbols:
        p = f'data/ohlcv_3y/{sym}.json'
        if not os.path.exists(p):
            continue
        try:
            with open(p) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 220:
                continue
            
            arr = []
            dates = []
            for c in candles:
                dates.append(c[0])
                arr.append([c[1], c[2], c[3], c[4], c[5]]) # O, H, L, C, V
            mat = np.array(arr, dtype=np.float64)
            n = len(mat)
            total_stocks += 1

            o = mat[:, 0]
            h = mat[:, 1]
            l = mat[:, 2]
            c = mat[:, 3]
            v = mat[:, 4]

            # 20 SMA Vol
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)

            # 50 EMA
            alpha50 = 2.0 / (50 + 1)
            ema50 = np.zeros(n)
            ema50[0] = c[0]
            for t in range(1, n):
                ema50[t] = alpha50 * c[t] + (1 - alpha50) * ema50[t-1]

            # 200 EMA
            alpha200 = 2.0 / (200 + 1)
            ema200 = np.zeros(n)
            ema200[0] = c[0]
            for t in range(1, n):
                ema200[t] = alpha200 * c[t] + (1 - alpha200) * ema200[t-1]

            # ATR 14
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)

            # RSI 14
            delta = np.diff(c)
            gain = np.where(delta > 0, delta, 0.0)
            loss = np.where(delta < 0, -delta, 0.0)
            rsi = np.zeros(n)
            rsi[:14] = 50.0
            avg_gain = np.mean(gain[:14])
            avg_loss = np.mean(loss[:14])
            for t in range(14, n - 1):
                avg_gain = (avg_gain * 13 + gain[t]) / 14
                avg_loss = (avg_loss * 13 + loss[t]) / 14
                rs = avg_gain / (avg_loss + 1e-9)
                rsi[t+1] = 100 - (100 / (1 + rs))

            # Simulate through bars
            for i in range(120, n - 15):
                date_str = dates[i]
                is_oos = date_str >= '2025-06-01'
                
                # Check candidate conditions
                cNow = c[i]
                oNow = o[i]
                hNow = h[i]
                lNow = l[i]
                vNow = v[i]
                vAvg = v_sma[i]
                atrNow = atr[i]
                
                if np.isnan(vAvg) or vAvg == 0 or np.isnan(atrNow) or atrNow == 0:
                    continue

                candle_range = hNow - lNow
                if candle_range <= 0:
                    continue
                lower_wick = min(oNow, cNow) - lNow
                lower_wick_ratio = lower_wick / candle_range
                close_pos_in_range = (cNow - lNow) / candle_range
                is_bullish_close = cNow >= oNow and close_pos_in_range >= 0.60
                vol_surge = vNow / vAvg

                # -------------------------------------------------------------
                # Model 1: Naive EMA Bounce (Touched 50-EMA & closed green)
                # -------------------------------------------------------------
                m1_trigger = (lNow <= ema50[i] * 1.01) and (cNow > ema50[i]) and is_bullish_close and (cNow > ema200[i])
                if m1_trigger:
                    sl = lNow - 0.5 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.07:
                        t1 = cNow * (1 + 1.5 * risk)
                        # evaluate outcome
                        won = False
                        pnl = 0.0
                        for f_idx in range(1, 16):
                            bar_h = h[i + f_idx]
                            bar_l = l[i + f_idx]
                            if bar_l <= sl:
                                pnl = (sl - cNow) / cNow - FRICTION
                                won = False
                                break
                            if bar_h >= t1:
                                pnl = (t1 - cNow) / cNow - FRICTION
                                won = True
                                break
                        else:
                            pnl = (c[i + 15] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Model 1: Naive EMA Bounce'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Find Structural Horizontal Support Floor (Past 60 bars)
                # -------------------------------------------------------------
                past_lows = l[i-60:i-3]
                past_highs = h[i-60:i-3]
                
                # Check for structural pivot touches: at least 2 distinct swing lows within 1.5% of each other
                floor_candidates = []
                for p_idx in range(len(past_lows)):
                    val = past_lows[p_idx]
                    # check if it was a local pivot low
                    if p_idx >= 2 and p_idx < len(past_lows) - 2:
                        if val <= past_lows[p_idx-1] and val <= past_lows[p_idx-2] and val <= past_lows[p_idx+1] and val <= past_lows[p_idx+2]:
                            floor_candidates.append(val)
                
                # Multi-touch structural demand zone:
                has_multi_touch_floor = False
                matched_floor = 0.0
                for fc in floor_candidates:
                    touches = sum(1 for pl in floor_candidates if abs(pl - fc) / fc <= 0.02)
                    if touches >= 2 and abs(lNow - fc) / fc <= 0.018:
                        has_multi_touch_floor = True
                        matched_floor = fc
                        break

                # -------------------------------------------------------------
                # Model 2: Horizontal Structural Floor (NO EMA DEPENDENCE)
                # -------------------------------------------------------------
                if has_multi_touch_floor and (cNow > matched_floor) and is_bullish_close:
                    sl = min(lNow, matched_floor) - 0.5 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.07:
                        t1 = cNow * (1 + 1.5 * risk)
                        won = False
                        pnl = 0.0
                        for f_idx in range(1, 16):
                            bar_h = h[i + f_idx]
                            bar_l = l[i + f_idx]
                            if bar_l <= sl:
                                pnl = (sl - cNow) / cNow - FRICTION
                                won = False
                                break
                            if bar_h >= t1:
                                pnl = (t1 - cNow) / cNow - FRICTION
                                won = True
                                break
                        else:
                            pnl = (c[i + 15] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Model 2: Horizontal Structural Floor (2+ Touches)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Volume Dry-up on Pullback Check (Bars i-3 to i-1)
                # -------------------------------------------------------------
                prior_3_vol = v[i-3:i]
                prior_3_avg_vol = v_sma[i-3:i]
                vdu_pullback = np.all(prior_3_vol <= prior_3_avg_vol * 0.95) or (np.mean(prior_3_vol) < vAvg * 0.80)
                rejection_wick = lower_wick_ratio >= 0.35 and close_pos_in_range >= 0.65
                bounce_vol_surge = vol_surge >= 1.35

                # -------------------------------------------------------------
                # Model 3: Structural + VDU Pullback + Rejection Wick + Vol Surge
                # -------------------------------------------------------------
                if has_multi_touch_floor and vdu_pullback and rejection_wick and bounce_vol_surge:
                    sl = min(lNow, matched_floor) - 0.5 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.07:
                        t1 = cNow * (1 + 1.5 * risk)
                        won = False
                        pnl = 0.0
                        for f_idx in range(1, 16):
                            bar_h = h[i + f_idx]
                            bar_l = l[i + f_idx]
                            if bar_l <= sl:
                                pnl = (sl - cNow) / cNow - FRICTION
                                won = False
                                break
                            if bar_h >= t1:
                                pnl = (t1 - cNow) / cNow - FRICTION
                                won = True
                                break
                        else:
                            pnl = (c[i + 15] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Model 3: Structural + VDU Pullback + Rejection Wick + Vol Surge'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Model 4: Full Institutional Confluence:
                # - Structural Multi-Touch Floor
                # - VDU Pullback (supply exhaustion)
                # - Rejection Wick (buyers absorption)
                # - Volume Ignition Surge (institutional accumulation)
                # - RSI Divergence / Non-oversold stabilization (35 <= RSI <= 55, rsi[i] > rsi[i-2])
                # - Sky Clearance: Distance to 30-day highest high is >= 2.5x risk (no immediate supply brick wall)
                # - Macro Trend: Close > 200 EMA (Institutional Bull Regime)
                # -------------------------------------------------------------
                rsi_stabilized = (35 <= rsi[i] <= 58) and (rsi[i] >= rsi[i-2])
                overhead_resistance = np.max(past_highs)
                risk_amt = cNow - (min(lNow, matched_floor) - 0.5 * atrNow)
                reward_amt = overhead_resistance - cNow
                rr_ratio = reward_amt / (risk_amt + 1e-9)
                sky_clearance = rr_ratio >= 2.0 and overhead_resistance >= cNow * 1.08
                above_200_macro = cNow > ema200[i]

                if has_multi_touch_floor and vdu_pullback and rejection_wick and bounce_vol_surge and rsi_stabilized and sky_clearance and above_200_macro:
                    sl = min(lNow, matched_floor) - 0.5 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.07:
                        # Target 1: intermediate, Target 2: overhead resistance
                        t1 = cNow * (1 + 1.5 * risk)
                        won = False
                        pnl = 0.0
                        for f_idx in range(1, 16):
                            bar_h = h[i + f_idx]
                            bar_l = l[i + f_idx]
                            if bar_l <= sl:
                                pnl = (sl - cNow) / cNow - FRICTION
                                won = False
                                break
                            if bar_h >= t1:
                                pnl = (t1 - cNow) / cNow - FRICTION
                                won = True
                                break
                        else:
                            pnl = (c[i + 15] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Model 4: Institutional Confluence (Structural + VDU + Wick + Vol Surge + RSI Divergence + Sky Clearance)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

        except Exception as e:
            continue

    print(f"\nCompleted study across {total_stocks} liquid stocks.\n")
    print("=" * 110)
    print(f"{'STRATEGY MODEL':<55} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
    print("=" * 110)

    summary_out = {}
    for name, trades in results.items():
        total = len(trades)
        if total == 0:
            print(f"{name:<55} | 0 trades")
            continue
        wins = sum(1 for t in trades if t['won'])
        wr, ci_l, ci_u = calculate_wilson_ci(wins, total)
        
        gross_win = sum(t['pnl'] for t in trades if t['pnl'] > 0)
        gross_loss = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))
        pf = gross_win / gross_loss if gross_loss > 0 else 99.0
        exp = np.mean([t['pnl'] for t in trades]) * 100

        # OOS stats
        oos_trades = [t for t in trades if t['oos']]
        oos_total = len(oos_trades)
        oos_wins = sum(1 for t in oos_trades if t['won'])
        oos_wr = (oos_wins / oos_total * 100) if oos_total > 0 else 0.0

        print(f"{name:<55} | {total:<6} | {wr*100:5.2f}% [{ci_l*100:4.1f}%-{ci_u*100:4.1f}%] | {pf:7.2f}     | {exp:+6.2f}%    | {oos_wr:5.2f}%")
        
        summary_out[name] = {
            'total': total,
            'win_rate': round(wr * 100, 2),
            'ci_lower': round(ci_l * 100, 2),
            'ci_upper': round(ci_u * 100, 2),
            'profit_factor': round(pf, 2),
            'expectancy_pct': round(exp, 2),
            'oos_win_rate': round(oos_wr, 2),
            'oos_trades': oos_total
        }

    print("=" * 110)
    with open('data/multi_condition_support_bounce_study.json', 'w') as f:
        json.dump(summary_out, f, indent=2)
    print("Saved results to data/multi_condition_support_bounce_study.json")

if __name__ == '__main__':
    run_multi_condition_study()
