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

def run_pullback_calibration():
    print("Testing Pullback Depth & Stop Loss Cushion in Trend Follow across NSE...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip

    # 4 Tests to solve the user's question:
    # 1. 1-Day Dip with Near SL (Low of dip) -> User's setup (High noise, tight stop)
    # 2. 1-Day Dip with ATR Buffer SL (Low of dip - 1.0 ATR) -> Giving the trend breathing room
    # 3. 3-to-5 Day Multi-Day Base Consolidation (Tight Flag) in Trend
    # 4. Inside Bar Contraction (NR4 / Inside Day) in Stage 2 Trend + 1.2 ATR SL

    results = {
        '1. 1-Day Dip with Near SL (Low of dip)': [],
        '2. 1-Day Dip with 1.0 ATR Cushion SL': [],
        '3. 3-to-5 Day Tight Flag Consolidation in Trend': [],
        '4. Inside-Day (NR4) Volatility Contraction in Trend': []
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

            for i in range(120, n - 20):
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

                # Stage 2 Trend Check
                stage2 = (cNow > sma50[i]) and (sma50[i] > sma200[i])
                if not stage2:
                    continue

                # Setup 1 & 2: 1-Day Dip after multi-day up
                # Yesterday was red dip
                cDip = c[i - 1]
                oDip = o[i - 1]
                hDip = h[i - 1]
                lDip = l[i - 1]
                is_1d_dip = (cDip < oDip) and (c[i-2] > c[i-6]) # Up over prior 4 days, 1 red day
                resumed_1d = is_1d_dip and (cNow > hDip)

                if resumed_1d:
                    # Test 1: Near SL (Right below dip low)
                    near_sl = lDip * 0.998
                    risk1 = (cNow - near_sl) / cNow
                    if 0.015 <= risk1 <= 0.045:
                        t1 = cNow * (1 + 1.8 * risk1)
                        won1 = False
                        pnl1 = 0.0
                        for f_idx in range(1, 16):
                            if l[i + f_idx] <= near_sl:
                                pnl1 = (near_sl - cNow) / cNow - FRICTION
                                won1 = False
                                break
                            if h[i + f_idx] >= t1:
                                pnl1 = (t1 - cNow) / cNow - FRICTION
                                won1 = True
                                break
                        else:
                            pnl1 = (c[i + 15] - cNow) / cNow - FRICTION
                            won1 = pnl1 > 0
                        results['1. 1-Day Dip with Near SL (Low of dip)'].append({'oos': is_oos, 'won': won1, 'pnl': pnl1})

                    # Test 2: 1.0 ATR Cushion SL (Gives market breathing room)
                    atr_sl = lDip - 0.8 * atrNow
                    risk2 = (cNow - atr_sl) / cNow
                    if 0.025 <= risk2 <= 0.065:
                        t2 = cNow * (1 + 1.8 * risk2)
                        won2 = False
                        pnl2 = 0.0
                        for f_idx in range(1, 16):
                            if l[i + f_idx] <= atr_sl:
                                pnl2 = (atr_sl - cNow) / cNow - FRICTION
                                won2 = False
                                break
                            if h[i + f_idx] >= t2:
                                pnl2 = (t2 - cNow) / cNow - FRICTION
                                won2 = True
                                break
                        else:
                            pnl2 = (c[i + 15] - cNow) / cNow - FRICTION
                            won2 = pnl2 > 0
                        results['2. 1-Day Dip with 1.0 ATR Cushion SL'].append({'oos': is_oos, 'won': won2, 'pnl': pnl2})

                # Setup 3: 3-to-5 Day Tight Flag in Trend (Consolidation range <= 4.5%, drying volume)
                flag_h = np.max(h[i-5:i])
                flag_l = np.min(l[i-5:i])
                flag_spread = (flag_h - flag_l) / flag_l
                flag_vol = np.mean(v[i-4:i])
                vdu_flag = flag_vol <= vAvg * 0.85
                flag_breakout = (flag_spread <= 0.05) and vdu_flag and (cNow > flag_h) and (vNow >= vAvg * 1.35)

                if flag_breakout:
                    flag_sl = flag_l - 0.2 * atrNow
                    risk3 = (cNow - flag_sl) / cNow
                    if 0.02 <= risk3 <= 0.055:
                        t3 = cNow * (1 + 1.8 * risk3)
                        won3 = False
                        pnl3 = 0.0
                        for f_idx in range(1, 16):
                            if l[i + f_idx] <= flag_sl:
                                pnl3 = (flag_sl - cNow) / cNow - FRICTION
                                won3 = False
                                break
                            if h[i + f_idx] >= t3:
                                pnl3 = (t3 - cNow) / cNow - FRICTION
                                won3 = True
                                break
                        else:
                            pnl3 = (c[i + 15] - cNow) / cNow - FRICTION
                            won3 = pnl3 > 0
                        results['3. 3-to-5 Day Tight Flag Consolidation in Trend'].append({'oos': is_oos, 'won': won3, 'pnl': pnl3})

                # Setup 4: Inside-Day (NR4) Volatility Contraction in Trend
                # Yesterday bar range was smaller than past 3 days and inside day (h[i-1] < h[i-2], l[i-1] > l[i-2])
                y_range = h[i-1] - l[i-1]
                is_inside = (h[i-1] <= h[i-2]) and (l[i-1] >= l[i-2])
                prior_ranges = [h[i-2]-l[i-2], h[i-3]-l[i-3], h[i-4]-l[i-4]]
                is_nr4 = y_range <= min(prior_ranges)
                inside_breakout = is_inside and is_nr4 and (cNow > h[i-1]) and (vNow >= vAvg * 1.25)

                if inside_breakout:
                    inside_sl = l[i-1] - 0.3 * atrNow
                    risk4 = (cNow - inside_sl) / cNow
                    if 0.018 <= risk4 <= 0.05:
                        t4 = cNow * (1 + 1.8 * risk4)
                        won4 = False
                        pnl4 = 0.0
                        for f_idx in range(1, 16):
                            if l[i + f_idx] <= inside_sl:
                                pnl4 = (inside_sl - cNow) / cNow - FRICTION
                                won4 = False
                                break
                            if h[i + f_idx] >= t4:
                                pnl4 = (t4 - cNow) / cNow - FRICTION
                                won4 = True
                                break
                        else:
                            pnl4 = (c[i + 15] - cNow) / cNow - FRICTION
                            won4 = pnl4 > 0
                        results['4. Inside-Day (NR4) Volatility Contraction in Trend'].append({'oos': is_oos, 'won': won4, 'pnl': pnl4})

        except Exception as e:
            continue

    print(f"\nEvaluated {count} stocks.\n")
    print("=" * 115)
    print(f"{'PULLBACK / CONTRACTION SETUP':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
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
            'profit_factor': round(pf, 2),
            'expectancy_pct': round(exp, 2),
            'oos_win_rate': round(oos_wr, 2)
        }

    print("=" * 115)
    with open('data/pullback_depth_calibration.json', 'w') as f:
        json.dump(summary_out, f, indent=2)

if __name__ == '__main__':
    run_pullback_calibration()
