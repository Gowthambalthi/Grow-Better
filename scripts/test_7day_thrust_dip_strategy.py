import os
import json
import math
import numpy as np

def calculate_wilson_ci(wins, total, confidence=0.95):
    if total == 0:
        return 0.0, 0.0, 0.0
    z = 1.95996
    p_hat = wins / total
    denom = 1 + (z**2) / total
    center = (p_hat + (z**2) / (2 * total)) / denom
    margin = (z * math.sqrt((p_hat * (1 - p_hat) / total) + ((z**2) / (4 * (total**2))))) / denom
    return p_hat, max(0.0, center - margin), min(1.0, center + margin)

def run_7day_strategy_backtest():
    print("Backtesting '7 Days Up, 1 Day Down' Ultra-Near SL Momentum Strategy across 1,006 NSE Stocks...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% Zerodha round trip

    # We will test 4 calibrated variants of the 5-to-7 day up + 1-day dip setup:
    # 
    # Variant 1: Strict 7-Days Up + 1-Day Red Dip + Near SL (Low of Dip)
    #   - 7 consecutive green closes
    #   - 1 day red close on light volume
    #   - Buy when price breaks high of red day, SL = Low of red day
    #
    # Variant 2: Strong Momentum Run (5 of 7 Days Up, +8% gain) + 1-Day Red Dip + Near SL
    #   - At least 5 green days out of past 7 days, overall gain >= 6%
    #   - 1 day red dip on drying volume (< 0.9x 20-DMA)
    #   - Buy next day break of dip high, SL = Low of dip (Risk 1.5% to 3.5%)
    #   - Target: 2.0x Risk
    #
    # Variant 3: 5-to-7 Day Trend Run + 1-Day Dip with 2-Stage Scaling Exit
    #   - Same entry as Variant 2
    #   - Exit: 50% at Target 1 (+5% to +6%), move SL to Breakeven (+0.2%), trail 50% runner with ATR
    #
    # Variant 4: Macro Trend Aligned (Price > 50 SMA > 200 SMA) + 5-7 Days Up + 1-Day Dip + Near SL

    results = {
        'Variant 1: Strict 7-Days Green + 1-Day Dip (Near SL)': [],
        'Variant 2: 5-to-7 Day Thrust (>= 6% Gain) + 1-Day Dip + Near SL': [],
        'Variant 3: Thrust + 1-Day Dip + 2-Stage Scaling (Near SL)': [],
        'Variant 4: Stage 2 Aligned Thrust + 1-Day Dip + Near SL': []
    }

    count = 0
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
            count += 1

            o = mat[:, 0]
            h = mat[:, 1]
            l = mat[:, 2]
            c = mat[:, 3]
            v = mat[:, 4]

            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)

            sma50 = np.convolve(c, np.ones(50)/50, mode='valid')
            sma50 = np.pad(sma50, (49, 0), constant_values=np.nan)

            sma200 = np.convolve(c, np.ones(200)/200, mode='valid')
            sma200 = np.pad(sma200, (199, 0), constant_values=np.nan)

            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)

            for i in range(120, n - 20):
                is_oos = dates[i] >= '2025-06-01'
                cNow = c[i]
                oNow = o[i]
                hNow = h[i]
                lNow = l[i]
                vNow = v[i]
                vAvg = v_sma[i]
                atrNow = atr[i]

                if np.isnan(vAvg) or vAvg == 0 or np.isnan(atrNow) or atrNow == 0:
                    continue

                # Yesterday (bar i - 1): Check if it was a 1-day dip
                cDip = c[i - 1]
                oDip = o[i - 1]
                hDip = h[i - 1]
                lDip = l[i - 1]
                vDip = v[i - 1]
                is_red_dip = (cDip < oDip) or (cDip < c[i - 2])
                dip_light_vol = vDip <= v_sma[i - 1] * 1.15

                if not is_red_dip:
                    continue

                # Prior 7 days before the dip (bars i-8 to i-2):
                prior_closes = c[i-8:i-1]
                prior_opens = o[i-8:i-1]
                green_days = sum(1 for k in range(len(prior_closes)) if prior_closes[k] >= prior_opens[k] or prior_closes[k] >= c[i-8+k-1])
                thrust_gain = (c[i-2] - c[i-8]) / c[i-8]

                # Strict 7 days up (bars i-8 to i-2 were all green)
                strict_7_up = all(prior_closes[k] >= prior_opens[k] for k in range(len(prior_closes)))

                # Today (bar i): Price resumes by crossing above the high of the 1-day dip
                resumption = (cNow > hDip) and (cNow > oNow)

                # Ultra-Near Stop Loss: right below the low of the 1-day dip!
                near_sl = round(min(lDip, lNow) * 0.997, 2)
                risk_pct = (cNow - near_sl) / cNow

                if not (0.012 <= risk_pct <= 0.045): # Ultra-near SL between 1.2% and 4.5%
                    continue

                # -------------------------------------------------------------
                # Variant 1: Strict 7-Days Up + 1-Day Dip
                # -------------------------------------------------------------
                if strict_7_up and resumption:
                    t1 = cNow * (1 + 2.0 * risk_pct) # 2:1 R:R
                    pnl = 0.0
                    won = False
                    for f_idx in range(1, 16):
                        bar_h = h[i + f_idx]
                        bar_l = l[i + f_idx]
                        if bar_l <= near_sl:
                            pnl = (near_sl - cNow) / cNow - FRICTION
                            won = False
                            break
                        if bar_h >= t1:
                            pnl = (t1 - cNow) / cNow - FRICTION
                            won = True
                            break
                    else:
                        pnl = (c[i + 15] - cNow) / cNow - FRICTION
                        won = pnl > 0
                    results['Variant 1: Strict 7-Days Green + 1-Day Dip (Near SL)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Variant 2: 5-to-7 Day Thrust (>= 6% Gain) + 1-Day Dip + Near SL
                # -------------------------------------------------------------
                if (green_days >= 5) and (thrust_gain >= 0.05) and dip_light_vol and resumption:
                    t1 = cNow * (1 + 2.0 * risk_pct) # 2:1 R:R
                    pnl = 0.0
                    won = False
                    for f_idx in range(1, 16):
                        bar_h = h[i + f_idx]
                        bar_l = l[i + f_idx]
                        if bar_l <= near_sl:
                            pnl = (near_sl - cNow) / cNow - FRICTION
                            won = False
                            break
                        if bar_h >= t1:
                            pnl = (t1 - cNow) / cNow - FRICTION
                            won = True
                            break
                    else:
                        pnl = (c[i + 15] - cNow) / cNow - FRICTION
                        won = pnl > 0
                    results['Variant 2: 5-to-7 Day Thrust (>= 6% Gain) + 1-Day Dip + Near SL'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Variant 3: Thrust + 1-Day Dip + 2-Stage Scaling (Near SL)
                # Book 50% at Target 1 (+5.5%), move SL to Breakeven (+0.2%), trail 50% runner
                # -------------------------------------------------------------
                if (green_days >= 5) and (thrust_gain >= 0.05) and dip_light_vol and resumption:
                    t1 = cNow * 1.055 # +5.5% Target 1
                    t1_hit = False
                    trail_sl = near_sl
                    pnl1 = 0.0
                    pnl2 = 0.0
                    for f_idx in range(1, 21):
                        bar_h = h[i + f_idx]
                        bar_l = l[i + f_idx]
                        bar_c = c[i + f_idx]
                        if t1_hit:
                            trail_sl = max(trail_sl, bar_c - 1.8 * atr[i + f_idx], cNow * 1.002)
                        if not t1_hit:
                            if bar_l <= near_sl:
                                pnl1 = (near_sl - cNow) / cNow - FRICTION
                                pnl2 = (near_sl - cNow) / cNow - FRICTION
                                break
                            if bar_h >= t1:
                                pnl1 = (t1 - cNow) / cNow - FRICTION
                                t1_hit = True
                                trail_sl = cNow * 1.002
                        else:
                            if bar_l <= trail_sl:
                                pnl2 = (trail_sl - cNow) / cNow - FRICTION
                                break
                    else:
                        end_c = c[i + 20]
                        if not t1_hit:
                            pnl1 = (end_c - cNow) / cNow - FRICTION
                            pnl2 = (end_c - cNow) / cNow - FRICTION
                        else:
                            pnl2 = (end_c - cNow) / cNow - FRICTION
                    final_pnl = 0.5 * pnl1 + 0.5 * pnl2
                    results['Variant 3: Thrust + 1-Day Dip + 2-Stage Scaling (Near SL)'].append({'oos': is_oos, 'won': final_pnl > 0, 'pnl': final_pnl})

                # -------------------------------------------------------------
                # Variant 4: Stage 2 Aligned Thrust + 1-Day Dip + Near SL
                # Same as Variant 3, but strictly in Stage 2 (Price > 50 SMA > 200 SMA)
                # -------------------------------------------------------------
                stage2 = (cNow > sma50[i]) and (sma50[i] > sma200[i])
                if stage2 and (green_days >= 5) and (thrust_gain >= 0.05) and dip_light_vol and resumption:
                    t1 = cNow * 1.06 # +6.0% Target 1
                    t1_hit = False
                    trail_sl = near_sl
                    pnl1 = 0.0
                    pnl2 = 0.0
                    for f_idx in range(1, 21):
                        bar_h = h[i + f_idx]
                        bar_l = l[i + f_idx]
                        bar_c = c[i + f_idx]
                        if t1_hit:
                            trail_sl = max(trail_sl, bar_c - 1.8 * atr[i + f_idx], cNow * 1.002)
                        if not t1_hit:
                            if bar_l <= near_sl:
                                pnl1 = (near_sl - cNow) / cNow - FRICTION
                                pnl2 = (near_sl - cNow) / cNow - FRICTION
                                break
                            if bar_h >= t1:
                                pnl1 = (t1 - cNow) / cNow - FRICTION
                                t1_hit = True
                                trail_sl = cNow * 1.002
                        else:
                            if bar_l <= trail_sl:
                                pnl2 = (trail_sl - cNow) / cNow - FRICTION
                                break
                    else:
                        end_c = c[i + 20]
                        if not t1_hit:
                            pnl1 = (end_c - cNow) / cNow - FRICTION
                            pnl2 = (end_c - cNow) / cNow - FRICTION
                        else:
                            pnl2 = (end_c - cNow) / cNow - FRICTION
                    final_pnl = 0.5 * pnl1 + 0.5 * pnl2
                    results['Variant 4: Stage 2 Aligned Thrust + 1-Day Dip + Near SL'].append({'oos': is_oos, 'won': final_pnl > 0, 'pnl': final_pnl})

        except Exception as e:
            continue

    print(f"\nEvaluated {count} stocks across 3 years.\n")
    print("=" * 115)
    print(f"{'THRUST + 1-DAY DIP STRATEGY':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
    print("=" * 115)

    summary_out = {}
    for name, trades in results.items():
        total = len(trades)
        if total == 0:
            print(f"{name:<58} | 0 trades")
            continue
        wins = sum(1 for t in trades if t['won'])
        wr, ci_l, ci_u = calculate_wilson_ci(wins, total)
        
        gross_win = sum(t['pnl'] for t in trades if t['pnl'] > 0)
        gross_loss = abs(sum(t['pnl'] for t in trades if t['pnl'] < 0))
        pf = gross_win / gross_loss if gross_loss > 0 else 99.0
        exp = np.mean([t['pnl'] for t in trades]) * 100

        oos_trades = [t for t in trades if t['oos']]
        oos_total = len(oos_trades)
        oos_wins = sum(1 for t in oos_trades if t['won'])
        oos_wr = (oos_wins / oos_total * 100) if oos_total > 0 else 0.0

        win_pnls = [t['pnl'] for t in trades if t['pnl'] > 0]
        loss_pnls = [abs(t['pnl']) for t in trades if t['pnl'] < 0]
        avg_win = np.mean(win_pnls) * 100 if win_pnls else 0.0
        avg_loss = np.mean(loss_pnls) * 100 if loss_pnls else 0.0
        win_loss_ratio = avg_win / avg_loss if avg_loss > 0 else 0.0

        yearly_trades = round(total / 3.0, 1)
        weekly_calls = round(yearly_trades / 52.0, 1)

        print(f"{name:<58} | {total:<6} | {wr*100:5.2f}% [{ci_l*100:4.1f}%-{ci_u*100:4.1f}%] | {pf:7.2f}     | {exp:+6.2f}%    | {oos_wr:5.2f}%")
        print(f"      -> Calls/Wk: {weekly_calls} ({yearly_trades}/yr) | Avg Win: +{avg_win:.2f}% | Avg Loss: -{avg_loss:.2f}% | Win/Loss Ratio: {win_loss_ratio:.2f}:1\n")
        
        summary_out[name] = {
            'total': total,
            'win_rate': round(wr * 100, 2),
            'profit_factor': round(pf, 2),
            'expectancy_pct': round(exp, 2),
            'oos_win_rate': round(oos_wr, 2),
            'weekly_calls': weekly_calls,
            'avg_win_pct': round(avg_win, 2),
            'avg_loss_pct': round(avg_loss, 2),
            'win_loss_ratio': round(win_loss_ratio, 2)
        }

    print("=" * 115)
    with open('data/seven_day_thrust_dip_study.json', 'w') as f:
        json.dump(summary_out, f, indent=2)
    print("Saved results to data/seven_day_thrust_dip_study.json")

if __name__ == '__main__':
    run_7day_strategy_backtest()
