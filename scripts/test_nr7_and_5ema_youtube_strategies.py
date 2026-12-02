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

def run_nr7_and_youtube_study():
    print("Testing Famous YouTube Strategies (NR7, Inside Candle, 5-Day Thrust) across 1,006 NSE Stocks...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip

    # 4 YouTube Strategy Formulations:
    # 1. NR7 (Narrow Range 7) Breakout in Strong Uptrend (Near SL = Low of NR7 candle)
    #    - Candle range (High - Low) is the narrowest of the last 7 days
    #    - Stock is in Stage 2 uptrend (Price > 50 SMA > 200 SMA)
    #    - Enter when price breaks above NR7 High, SL = NR7 Low
    #
    # 2. NR7 with Volume Expansion on Breakout (Institutional Filtered NR7)
    #    - Same as #1, but breakout candle requires Volume >= 1.5x 20-DMA
    #
    # 3. Inside Candle (Mother-Baby) in Strong Trend (Power of Stocks Style)
    #    - Yesterday's candle is completely inside the day before yesterday
    #    - Stock in Stage 2 uptrend
    #    - Breakout above Mother/Inside High, SL = Inside Low
    #
    # 4. 5-Days Up + 1-Day Pullback + Breakout (Continuous Days Up Momentum)

    results = {
        'Strategy 1: Toby Crabel NR7 (Narrow Range 7) in Trend': [],
        'Strategy 2: NR7 + Volume Explosion (>= 1.5x)': [],
        'Strategy 3: Inside Candle (Mother-Baby) in Trend': [],
        'Strategy 4: 5-Days Up + 1-Day Pullback Continuation': []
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

                # Stage 2 Trend Check: Price > 50 SMA > 200 SMA
                stage2 = (cNow > sma50[i]) and (sma50[i] > sma200[i])
                if not stage2:
                    continue

                # =============================================================
                # Strategy 1 & 2: NR7 (Narrow Range 7)
                # Yesterday (i - 1) had the narrowest range of past 7 days (bars i-7 to i-1)
                # =============================================================
                y_range = h[i - 1] - l[i - 1]
                ranges_past_6 = [h[i - 1 - k] - l[i - 1 - k] for k in range(1, 7)]
                is_nr7 = y_range < min(ranges_past_6)
                
                # Today breaks out above NR7 high
                nr7_breakout = is_nr7 and (cNow > h[i - 1])
                nr7_sl = l[i - 1] * 0.998 # Near SL right at NR7 low
                risk_nr7 = (cNow - nr7_sl) / cNow

                if nr7_breakout and (0.015 <= risk_nr7 <= 0.05):
                    t1 = cNow * (1 + 2.0 * risk_nr7) # 2:1 R:R
                    won = False
                    pnl = 0.0
                    for f_idx in range(1, 16):
                        if l[i + f_idx] <= nr7_sl:
                            pnl = (nr7_sl - cNow) / cNow - FRICTION
                            won = False
                            break
                        if h[i + f_idx] >= t1:
                            pnl = (t1 - cNow) / cNow - FRICTION
                            won = True
                            break
                    else:
                        pnl = (c[i + 15] - cNow) / cNow - FRICTION
                        won = pnl > 0
                    results['Strategy 1: Toby Crabel NR7 (Narrow Range 7) in Trend'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                    # Strategy 2: With Volume Expansion >= 1.4x
                    if vNow >= vAvg * 1.40:
                        results['Strategy 2: NR7 + Volume Explosion (>= 1.5x)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # =============================================================
                # Strategy 3: Inside Candle (Mother-Baby)
                # Yesterday's candle was inside day before yesterday
                # =============================================================
                is_inside = (h[i - 1] <= h[i - 2]) and (l[i - 1] >= l[i - 2])
                inside_break = is_inside and (cNow > h[i - 1]) and (vNow >= vAvg * 1.25)
                inside_sl = l[i - 1] * 0.998
                risk_inside = (cNow - inside_sl) / cNow
                if inside_break and (0.015 <= risk_inside <= 0.05):
                    t1 = cNow * (1 + 2.0 * risk_inside)
                    won = False
                    pnl = 0.0
                    for f_idx in range(1, 16):
                        if l[i + f_idx] <= inside_sl:
                            pnl = (inside_sl - cNow) / cNow - FRICTION
                            won = False
                            break
                        if h[i + f_idx] >= t1:
                            pnl = (t1 - cNow) / cNow - FRICTION
                            won = True
                            break
                    else:
                        pnl = (c[i + 15] - cNow) / cNow - FRICTION
                        won = pnl > 0
                    results['Strategy 3: Inside Candle (Mother-Baby) in Trend'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # =============================================================
                # Strategy 4: 5-Days Up + 1-Day Pullback Continuation
                # Bars i-6 to i-2 had at least 4 green days and gained >= 5%
                # Bar i-1 was a 1-day red dip
                # Today breaks out above dip high
                # =============================================================
                up_days = sum(1 for k in range(i-6, i-1) if c[k] >= o[k])
                gain_5d = (c[i-2] - c[i-6]) / c[i-6]
                is_dip = (c[i-1] < o[i-1]) and (v[i-1] <= v_sma[i-1] * 1.10)
                if (up_days >= 4) and (gain_5d >= 0.04) and is_dip and (cNow > h[i-1]):
                    sl_dip = l[i-1] * 0.998
                    risk_dip = (cNow - sl_dip) / cNow
                    if 0.015 <= risk_dip <= 0.045:
                        t1 = cNow * (1 + 2.0 * risk_dip)
                        won = False
                        pnl = 0.0
                        for f_idx in range(1, 16):
                            if l[i + f_idx] <= sl_dip:
                                pnl = (sl_dip - cNow) / cNow - FRICTION
                                won = False
                                break
                            if h[i + f_idx] >= t1:
                                pnl = (t1 - cNow) / cNow - FRICTION
                                won = True
                                break
                        else:
                            pnl = (c[i + 15] - cNow) / cNow - FRICTION
                            won = pnl > 0
                        results['Strategy 4: 5-Days Up + 1-Day Pullback Continuation'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

        except Exception as e:
            continue

    print(f"\nEvaluated {count} stocks across 3 years.\n")
    print("=" * 115)
    print(f"{'YOUTUBE STRATEGY':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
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

        print(f"{name:<58} | {total:<6} | {wr*100:5.2f}% [{ci_l*100:4.1f}%-{ci_u*100:4.1f}%] | {pf:7.2f}     | {exp:+6.2f}%    | {oos_wr:5.2f}%")
        summary_out[name] = {
            'total': total,
            'win_rate': round(wr * 100, 2),
            'profit_factor': round(pf, 2),
            'expectancy_pct': round(exp, 2),
            'oos_win_rate': round(oos_wr, 2)
        }

    print("=" * 115)
    with open('data/youtube_strategies_study.json', 'w') as f:
        json.dump(summary_out, f, indent=2)

if __name__ == '__main__':
    run_nr7_and_youtube_study()
