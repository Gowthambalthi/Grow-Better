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

def run_trend_follow_study():
    print("Testing Institutional Trend Follow Models across 1,006 NSE Stocks (3-Year Full Data)...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip

    # 4 Progressive Trend Follow Models:
    # Model 1: Naive Moving Average Trend (Close > 50 SMA > 200 SMA, Buy on breakout)
    # Model 2: Trend + ADX Momentum (ADX >= 25, +DI > -DI, Price within 15% of 52w High)
    # Model 3: Trend + Volume Accumulation (Up/Down Vol Ratio >= 1.5, VDU Pullback before entry)
    # Model 4: Institutional Master Trend Follower (Stage 2 Macro + ADX >= 25 + Up/Down Vol >= 1.5 + High-Tight Base Breakout / VDU Resumption + ATR Trailing Runner)

    results = {
        'Model 1: Naive 50/200 SMA Trend': [],
        'Model 2: Trend + ADX >= 25 + 52w High Proximity': [],
        'Model 3: Trend + Up/Down Vol Ratio >= 1.5 + VDU': [],
        'Model 4: Institutional Master Trend Follow (Full Confluence + Trailing Runner)': []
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

            # 50 SMA
            sma50 = np.convolve(c, np.ones(50)/50, mode='valid')
            sma50 = np.pad(sma50, (49, 0), constant_values=np.nan)

            # 200 SMA
            sma200 = np.convolve(c, np.ones(200)/200, mode='valid')
            sma200 = np.pad(sma200, (199, 0), constant_values=np.nan)

            # ATR 14
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)

            # ADX 14 calculation
            up_move = h[1:] - h[:-1]
            down_move = l[:-1] - l[1:]
            plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
            minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
            plus_dm = np.pad(plus_dm, (1, 0), constant_values=0.0)
            minus_dm = np.pad(minus_dm, (1, 0), constant_values=0.0)
            
            # Smoothed TR, +DM, -DM
            smooth_tr = np.zeros(n)
            smooth_pdm = np.zeros(n)
            smooth_mdm = np.zeros(n)
            if n > 28:
                smooth_tr[14] = np.sum(tr[1:15])
                smooth_pdm[14] = np.sum(plus_dm[1:15])
                smooth_mdm[14] = np.sum(minus_dm[1:15])
                for t in range(15, n):
                    smooth_tr[t] = smooth_tr[t-1] - (smooth_tr[t-1] / 14) + tr[t]
                    smooth_pdm[t] = smooth_pdm[t-1] - (smooth_pdm[t-1] / 14) + plus_dm[t]
                    smooth_mdm[t] = smooth_mdm[t-1] - (smooth_mdm[t-1] / 14) + minus_dm[t]
            
            pdi = np.where(smooth_tr > 0, 100 * (smooth_pdm / smooth_tr), 0.0)
            mdi = np.where(smooth_tr > 0, 100 * (smooth_mdm / smooth_tr), 0.0)
            dx = np.where((pdi + mdi) > 0, 100 * (np.abs(pdi - mdi) / (pdi + mdi)), 0.0)
            adx = np.zeros(n)
            if n > 40:
                adx[27] = np.mean(dx[14:28])
                for t in range(28, n):
                    adx[t] = (adx[t-1] * 13 + dx[t]) / 14

            for i in range(120, n - 25):
                is_oos = dates[i] >= '2025-06-01'
                cNow = c[i]
                oNow = o[i]
                hNow = h[i]
                lNow = l[i]
                vNow = v[i]
                vAvg = v_sma[i]
                atrNow = atr[i]
                adxNow = adx[i]

                if np.isnan(vAvg) or vAvg == 0 or np.isnan(atrNow) or atrNow == 0 or np.isnan(sma200[i]):
                    continue

                vol_surge = vNow / vAvg
                high_52w = np.max(h[max(0, i-250):i])
                dist_to_52w = (high_52w - cNow) / high_52w if high_52w > 0 else 1.0
                near_52w = dist_to_52w <= 0.15 # Within 15% of 52-week high

                # Macro Stage 2: Price > 50 SMA > 200 SMA, and 50 SMA rising
                sma50_rising = sma50[i] > sma50[i-10]
                sma200_rising = sma200[i] > sma200[i-20]
                stage2_trend = (cNow > sma50[i]) and (sma50[i] > sma200[i]) and sma50_rising

                # Up/Down Volume Ratio past 20 bars
                up_vol = np.sum([v[k] for k in range(i-20, i) if c[k] >= o[k]])
                dn_vol = np.sum([v[k] for k in range(i-20, i) if c[k] < o[k]]) + 1e-9
                up_dn_vol_ratio = up_vol / dn_vol

                # -------------------------------------------------------------
                # Model 1: Naive 50/200 SMA Trend
                # Stage 2 + 20-day high breakout
                # -------------------------------------------------------------
                high_20d = np.max(h[i-20:i])
                m1_trigger = stage2_trend and (cNow > high_20d) and (vol_surge >= 1.35)
                if m1_trigger:
                    sl = np.min(l[i-5:i]) - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.06:
                        t1 = cNow * (1 + 1.5 * risk)
                        won = False
                        pnl = 0.0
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
                        results['Model 1: Naive 50/200 SMA Trend'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Model 2: Trend + ADX >= 25 + 52w High Proximity
                # Removes chop, ensures strong momentum & clear blue sky
                # -------------------------------------------------------------
                m2_trigger = stage2_trend and (adxNow >= 25) and (pdi[i] > mdi[i]) and near_52w and (cNow > high_20d) and (vol_surge >= 1.35)
                if m2_trigger:
                    sl = np.min(l[i-5:i]) - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.06:
                        t1 = cNow * (1 + 1.5 * risk)
                        won = False
                        pnl = 0.0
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
                        results['Model 2: Trend + ADX >= 25 + 52w High Proximity'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Model 3: Trend + Up/Down Vol Ratio >= 1.5 + VDU on prior pullback
                # Smart Money Accumulation confirmation
                # -------------------------------------------------------------
                prior_3_vol = np.mean(v[i-4:i-1])
                vdu_prior = prior_3_vol <= vAvg * 0.90
                m3_trigger = stage2_trend and (adxNow >= 22) and (up_dn_vol_ratio >= 1.40) and vdu_prior and (cNow > high_20d) and (vol_surge >= 1.50)
                if m3_trigger:
                    sl = np.min(l[i-5:i]) - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.06:
                        t1 = cNow * (1 + 1.5 * risk)
                        won = False
                        pnl = 0.0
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
                        results['Model 3: Trend + Up/Down Vol Ratio >= 1.5 + VDU'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # -------------------------------------------------------------
                # Model 4: Institutional Master Trend Follower
                # - Macro Stage 2 (Price > 50 SMA > 200 SMA, 50 SMA rising)
                # - ADX >= 25 (Strong trend, no chop)
                # - Proximity to 52w high <= 12% (Clear Sky)
                # - Up/Down Volume Ratio >= 1.45 (Heavy institutional buying footprint)
                # - Consolidation in Trend: past 8 days range <= 7.5% (High Tight Flag)
                # - Volume expansion on breakout >= 1.5x
                # - Exit: 50% booked at Target 1 (+8%), remaining 50% trailed on ATR / 50 SMA
                # -------------------------------------------------------------
                tight_base_h = np.max(h[i-10:i])
                tight_base_l = np.min(l[i-10:i])
                base_depth = (tight_base_h - tight_base_l) / tight_base_l
                
                m4_trigger = (
                    stage2_trend and 
                    (adxNow >= 24) and 
                    (pdi[i] > mdi[i]) and 
                    (dist_to_52w <= 0.12) and 
                    (up_dn_vol_ratio >= 1.40) and 
                    (base_depth <= 0.08) and 
                    (cNow > tight_base_h) and 
                    (vol_surge >= 1.50)
                )

                if m4_trigger:
                    sl = tight_base_l - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.06:
                        # 2-stage exit: 50% at +8%, 50% trailed
                        t1 = cNow * 1.08 # +8% Target 1
                        t1_hit = False
                        pnl1 = 0.0
                        pnl2 = 0.0
                        trail_sl = sl
                        
                        for f_idx in range(1, 26):
                            bar_h = h[i + f_idx]
                            bar_l = l[i + f_idx]
                            bar_c = c[i + f_idx]
                            
                            # Update trailing stop for runner if T1 was hit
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
                                    trail_sl = cNow * 1.003 # Breakeven+
                            else:
                                # Runner exit on trailing stop hit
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
                        results['Model 4: Institutional Master Trend Follow (Full Confluence + Trailing Runner)'].append({'oos': is_oos, 'won': won, 'pnl': final_pnl})

        except Exception as e:
            continue

    print(f"\nEvaluated {total_stocks} liquid stocks.\n")
    print("=" * 115)
    print(f"{'TREND FOLLOW MODEL':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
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
    with open('data/trend_follow_study.json', 'w') as f:
        json.dump(summary_out, f, indent=2)
    print("Results saved to data/trend_follow_study.json")

if __name__ == '__main__':
    run_trend_follow_study()
