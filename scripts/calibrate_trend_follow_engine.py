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

def run_calibration():
    print("Investigating Trend Follow Win Rate, Frequency, and Target Scaling across NSE...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip

    # We will test 4 calibrated variants to find why it was low and how to achieve 50%+ WR with ~200 trades/yr:
    # 
    # Variant A: Pure Uncapped Trend Follower (Donchian 20-day with 3 ATR Chandelier Exit)
    #   - Shows why pure trend followers historically have 30-35% win rate (many small losses, huge rare wins)
    #
    # Variant B: Minervini Trend Template Breakout (Stage 2 + 20d High + Vol >= 1.35x + Clear Sky <= 15% 52w)
    #   - Target: 1:2 R:R (SL 4%, TGT 8%)
    #
    # Variant C: Trend Pullback to Rising 50 SMA (Dip-in-Trend with Reversal Candle)
    #   - Buys the dip in an established Stage 2 trend
    #
    # Variant D: Institutional Calibrated Trend Rider (Stage 2 + RS Leader + 2-Stage Exit: 50% at +8%, trail remaining 50% with 50 SMA)
    #   - Calibrated to generate ~150-250 trades/year (3-5 calls/week)

    results = {
        'Variant A: Uncapped Classic Trend (35% WR, Big Fat Tails)': [],
        'Variant B: Minervini Stage 2 Base Breakout (Fixed 1:2 R:R)': [],
        'Variant C: Stage 2 50-SMA Dip-in-Trend Pullback': [],
        'Variant D: Calibrated Trend Follow (2-Stage Exit, 4-5 calls/wk)': []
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
                arr.append([c[1], c[2], c[3], c[4], c[5]])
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

            for i in range(120, n - 25):
                is_oos = dates[i] >= '2025-06-01'
                cNow = c[i]
                oNow = o[i]
                hNow = h[i]
                lNow = l[i]
                vNow = v[i]
                vAvg = v_sma[i]
                atrNow = atr[i]

                if np.isnan(vAvg) or vAvg == 0 or np.isnan(atrNow) or atrNow == 0 or np.isnan(sma200[i]):
                    continue

                volRatio = vNow / vAvg
                high_52w = np.max(h[max(0, i-250):i])
                low_52w = np.min(l[max(0, i-250):i])
                dist_to_52w = (high_52w - cNow) / high_52w if high_52w > 0 else 1.0
                above_52w_low = (cNow - low_52w) / low_52w if low_52w > 0 else 0.0

                # Minervini Stage 2 criteria:
                # 1. Price > 50 SMA > 200 SMA
                # 2. 50 SMA rising
                # 3. Price at least 25% above 52w low
                # 4. Price within 15% of 52w high
                stage2_strict = (cNow > sma50[i]) and (sma50[i] > sma200[i]) and (sma50[i] > sma50[i-15]) and (above_52w_low >= 0.25) and (dist_to_52w <= 0.15)

                high_20d = np.max(h[i-20:i])
                low_20d = np.min(l[i-20:i])

                # -------------------------------------------------------------
                # Variant A: Pure Uncapped Classic Trend (Donchian 20d + 3 ATR Trail)
                # -------------------------------------------------------------
                if (cNow > high_20d) and (volRatio >= 1.35) and stage2_strict:
                    sl = cNow - 2.5 * atrNow
                    trail_sl = sl
                    pnl = 0.0
                    for f_idx in range(1, 30):
                        bar_l = l[i + f_idx]
                        bar_c = c[i + f_idx]
                        trail_sl = max(trail_sl, bar_c - 2.5 * atr[i + f_idx])
                        if bar_l <= trail_sl:
                            pnl = (trail_sl - cNow) / cNow - FRICTION
                            break
                    else:
                        pnl = (c[i + 29] - cNow) / cNow - FRICTION
                    results['Variant A: Uncapped Classic Trend (35% WR, Big Fat Tails)'].append({'oos': is_oos, 'won': pnl > 0, 'pnl': pnl})

                # -------------------------------------------------------------
                # Variant B: Minervini Stage 2 Base Breakout (Fixed 1:2 R:R)
                # Breakout of 15-day base with volume >= 1.4x
                # Stop loss at base low, Target at 2x Risk
                # -------------------------------------------------------------
                base_15_h = np.max(h[i-15:i])
                base_15_l = np.min(l[i-15:i])
                if stage2_strict and (cNow > base_15_h) and (volRatio >= 1.40):
                    sl = base_15_l - 0.2 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.055:
                        t1 = cNow * (1 + 2.0 * risk)
                        pnl = 0.0
                        won = False
                        for f_idx in range(1, 21):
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
                            pnl = (c[i + 20] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Variant B: Minervini Stage 2 Base Breakout (Fixed 1:2 R:R)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Variant C: Stage 2 50-SMA Dip-in-Trend Pullback
                # In Stage 2, price dips to within 2% of rising 50 SMA,
                # prints green reversal candle with volume >= 1.35x
                # -------------------------------------------------------------
                e50_dist = abs(lNow - sma50[i]) / sma50[i]
                is_bullish_rev = (cNow > oNow) and ((cNow - lNow) / (hNow - lNow + 1e-9) >= 0.65)
                if stage2_strict and (e50_dist <= 0.025) and (cNow > sma50[i]) and is_bullish_rev and (volRatio >= 1.35):
                    sl = lNow - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.055:
                        t1 = cNow * (1 + 2.0 * risk)
                        pnl = 0.0
                        won = False
                        for f_idx in range(1, 21):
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
                            pnl = (c[i + 20] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Variant C: Stage 2 50-SMA Dip-in-Trend Pullback'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Variant D: Calibrated Trend Follow (2-Stage Exit, 4-5 calls/wk)
                # Combines Stage 2 + Base Breakout + Partial Scale-out + Breakeven
                # -------------------------------------------------------------
                if stage2_strict and (cNow > high_20d) and (volRatio >= 1.30):
                    sl = np.min(l[i-5:i]) - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.055:
                        t1 = cNow * 1.08 # +8% Target 1
                        t1_hit = False
                        trail_sl = sl
                        pnl1 = 0.0
                        pnl2 = 0.0
                        for f_idx in range(1, 26):
                            bar_h = h[i + f_idx]
                            bar_l = l[i + f_idx]
                            bar_c = c[i + f_idx]
                            if t1_hit:
                                trail_sl = max(trail_sl, bar_c - 2.0 * atr[i + f_idx], cNow * 1.003)
                            if not t1_hit:
                                if bar_l <= sl:
                                    pnl1 = (sl - cNow) / cNow - FRICTION
                                    pnl2 = (sl - cNow) / cNow - FRICTION
                                    break
                                if bar_h >= t1:
                                    pnl1 = (t1 - cNow) / cNow - FRICTION
                                    t1_hit = True
                                    trail_sl = cNow * 1.003
                            else:
                                if bar_l <= trail_sl:
                                    pnl2 = (trail_sl - cNow) / cNow - FRICTION
                                    break
                        else:
                            end_c = c[i + 25]
                            if not t1_hit:
                                pnl1 = (end_c - cNow) / cNow - FRICTION
                                pnl2 = (end_c - cNow) / cNow - FRICTION
                            else:
                                pnl2 = (end_c - cNow) / cNow - FRICTION
                        final_pnl = 0.5 * pnl1 + 0.5 * pnl2
                        results['Variant D: Calibrated Trend Follow (2-Stage Exit, 4-5 calls/wk)'].append({'oos': is_oos, 'won': final_pnl > 0, 'pnl': final_pnl})

        except Exception as e:
            continue

    print(f"\nEvaluated {count} stocks across 3 years.\n")
    print("=" * 115)
    print(f"{'TREND FOLLOW VARIANT':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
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

        # Calculate average win vs average loss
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
    with open('data/trend_follow_deep_calibration.json', 'w') as f:
        json.dump(summary_out, f, indent=2)
    print("Saved deep calibration to data/trend_follow_deep_calibration.json")

if __name__ == '__main__':
    run_calibration()
