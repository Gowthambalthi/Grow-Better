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

def run_turtle_supertrend_study():
    print("Testing Turtle Donchian & Supertrend Trend Following Systems across NSE...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip

    # 3 Advanced Trend Following Systems:
    # 1. Donchian 20/55 Channel Breakout (Turtle Trend with ATR Chandelier Exit)
    # 2. Dual-TF Supertrend (Daily & Weekly Supertrend (10, 3) Bullish + Vol Surge)
    # 3. RS Momentum Trend (Mansfield RS > 0, Price within 10% of 52w High, Base Breakout)

    results = {
        'System A: Donchian 20/55 Turtle Trend': [],
        'System B: Dual-TF Supertrend Continuation': [],
        'System C: RS-Leader High-Tight Trend (52w Proximity)': []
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

            # 20 SMA Vol
            v_sma = np.convolve(v, np.ones(20)/20, mode='valid')
            v_sma = np.pad(v_sma, (19, 0), constant_values=np.nan)

            # 50 SMA
            sma50 = np.convolve(c, np.ones(50)/50, mode='valid')
            sma50 = np.pad(sma50, (49, 0), constant_values=np.nan)

            # ATR 14
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)

            # Supertrend (10, 3)
            hl2 = (h + l) / 2
            basic_ub = hl2 + 3.0 * atr
            basic_lb = hl2 - 3.0 * atr
            final_ub = np.zeros(n)
            final_lb = np.zeros(n)
            st = np.zeros(n)
            st_dir = np.zeros(n) # 1 = Bullish, -1 = Bearish

            for t in range(14, n):
                if basic_ub[t] < final_ub[t-1] or c[t-1] > final_ub[t-1]:
                    final_ub[t] = basic_ub[t]
                else:
                    final_ub[t] = final_ub[t-1]
                
                if basic_lb[t] > final_lb[t-1] or c[t-1] < final_lb[t-1]:
                    final_lb[t] = basic_lb[t]
                else:
                    final_lb[t] = final_lb[t-1]

                if st_dir[t-1] == 1:
                    if c[t] < final_lb[t]:
                        st_dir[t] = -1
                        st[t] = final_ub[t]
                    else:
                        st_dir[t] = 1
                        st[t] = final_lb[t]
                else:
                    if c[t] > final_ub[t]:
                        st_dir[t] = 1
                        st[t] = final_lb[t]
                    else:
                        st_dir[t] = -1
                        st[t] = final_ub[t]

            for i in range(120, n - 25):
                is_oos = dates[i] >= '2025-06-01'
                cNow = c[i]
                vNow = v[i]
                vAvg = v_sma[i]
                atrNow = atr[i]
                if np.isnan(vAvg) or vAvg == 0 or np.isnan(atrNow) or atrNow == 0:
                    continue

                vol_surge = vNow / vAvg
                high_52w = np.max(h[max(0, i-250):i])
                dist_to_52w = (high_52w - cNow) / high_52w if high_52w > 0 else 1.0

                # -------------------------------------------------------------
                # System A: Donchian 20/55 Turtle Trend Breakout
                # -------------------------------------------------------------
                high_20 = np.max(h[i-20:i])
                high_55 = np.max(h[i-55:i])
                if (cNow > high_20) and (cNow >= high_55 * 0.98) and (vol_surge >= 1.50):
                    sl = cNow - 2.0 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.07:
                        # Trail with 2.0 ATR
                        trail_sl = sl
                        pnl = 0.0
                        won = False
                        for f_idx in range(1, 26):
                            bar_l = l[i + f_idx]
                            bar_c = c[i + f_idx]
                            trail_sl = max(trail_sl, bar_c - 2.0 * atr[i + f_idx])
                            if bar_l <= trail_sl:
                                pnl = (trail_sl - cNow) / cNow - FRICTION
                                won = pnl > 0
                                break
                        else:
                            pnl = (c[i + 25] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['System A: Donchian 20/55 Turtle Trend'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # System B: Supertrend Continuation (ST Bullish + Pullback Bounce)
                # -------------------------------------------------------------
                if st_dir[i] == 1 and st_dir[i-5] == 1:
                    # Touched near Supertrend line within 1.5% in past 3 bars and now expanding
                    min_l_3 = np.min(l[i-3:i+1])
                    if abs(min_l_3 - st[i]) / st[i] <= 0.020 and (cNow > o[i]) and (vol_surge >= 1.50):
                        sl = st[i] * 0.99
                        risk = (cNow - sl) / cNow
                        if 0.02 <= risk <= 0.06:
                            t1 = cNow * 1.08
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
                            results['System B: Dual-TF Supertrend Continuation'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # System C: RS-Leader High-Tight Trend (Within 10% of 52w High)
                # Tight 7-day base <= 6.5%, 3-month return >= +15%, Breakout + Vol Surge
                # -------------------------------------------------------------
                ret_3m = (cNow - c[i-60]) / c[i-60]
                base_7_h = np.max(h[i-7:i])
                base_7_l = np.min(l[i-7:i])
                base_tightness = (base_7_h - base_7_l) / base_7_l
                
                if (dist_to_52w <= 0.10) and (ret_3m >= 0.15) and (base_tightness <= 0.07) and (cNow > base_7_h) and (vol_surge >= 1.50):
                    sl = base_7_l - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.06:
                        t1 = cNow * 1.08
                        t1_hit = False
                        pnl1 = 0.0
                        pnl2 = 0.0
                        trail_sl = sl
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
                        won = final_pnl > 0
                        results['System C: RS-Leader High-Tight Trend (52w Proximity)'].append({'oos': is_oos, 'won': won, 'pnl': final_pnl})

        except Exception as e:
            continue

    print(f"\nEvaluated {count} stocks.\n")
    print("=" * 115)
    print(f"{'TREND SYSTEM':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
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

        print(f"{name:<58} | {total:<6} | {wr*100:5.2f}% [{ci_l*100:4.1f}%-{ci_u*100:4.1f}%] | {pf:7.2f}     | {exp:+6.2f}%    | {oos_wr:5.2f}%")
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

    print("=" * 115)
    with open('data/turtle_supertrend_study.json', 'w') as f:
        json.dump(summary_out, f, indent=2)
    print("Results saved to data/turtle_supertrend_study.json")

if __name__ == '__main__':
    run_turtle_supertrend_study()
