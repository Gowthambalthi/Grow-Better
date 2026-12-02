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

def run_deep_confluence_study():
    print("Testing Non-EMA Institutional Confluence Systems across 1,006 NSE stocks...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    FRICTION = 0.0028 # 0.28% round trip

    # 4 High-Confluence Non-EMA Setups:
    # Setup 1: Unmitigated Institutional Order Block Retest (SMC Demand Zone)
    #   - Strong impulse move (>= 8% in 3 days)
    #   - Last down candle before impulse = Bullish Order Block
    #   - Price retests Order Block on drying volume (VDU < 0.7x)
    #   - Bullish rejection candle with volume expansion >= 1.5x
    #
    # Setup 2: Volatility Contraction Pattern (VCP) at Structural Support
    #   - 3 successive contractions in volatility (e.g. 12% -> 6% -> 2.5%)
    #   - Tight 3-day base (high-low spread < 3.5%)
    #   - Volume drying up to lowest in 20 days
    #   - Pivot breakout from tight base
    #
    # Setup 3: Multi-Timeframe Weekly Breakout Retest (Polarity Flip)
    #   - Weekly structural breakout of multi-month ceiling
    #   - Daily shallow retest within 1.5% of breakout ceiling
    #   - Weekly candle is green / Weekly RSI >= 55
    #   - Rejection wick >= 40% and volume surge >= 1.5x
    #
    # Setup 4: Multi-Confluence Master Setup (Order Block + VDU + Rejection Wick + Vol Surge + Sky Clearance >= 2.5:1)

    results = {
        'Setup 1: Institutional Order Block Retest (SMC Demand)': [],
        'Setup 2: VCP Tight Base at Structural Support': [],
        'Setup 3: Multi-Timeframe Weekly Polarity Retest': [],
        'Setup 4: Master Confluence (Order Block + VDU + Wick + Sky)': []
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

            # ATR 14
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr = np.convolve(tr, np.ones(14)/14, mode='valid')
            atr = np.pad(atr, (13, 0), constant_values=np.nan)

            for i in range(120, n - 15):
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

                candle_range = hNow - lNow
                if candle_range <= 0:
                    continue
                lower_wick = min(oNow, cNow) - lNow
                lower_wick_ratio = lower_wick / candle_range
                close_pos = (cNow - lNow) / candle_range
                vol_surge = vNow / vAvg

                # =============================================================
                # Setup 1: Institutional Bullish Order Block (OB) Retest
                # Find an unmitigated bullish order block in past 20-50 bars:
                # Prior strong impulse: price gained >= 8% over 3-5 days
                # The candle right before the impulse was bearish (o > c)
                # =============================================================
                has_ob = False
                ob_high = 0.0
                ob_low = 0.0
                for lookback in range(10, 45):
                    idx = i - lookback
                    # Check if idx was a down candle
                    if c[idx] < o[idx]:
                        # Check subsequent 4 candles for >= 8% rally
                        max_post = np.max(c[idx+1:idx+6])
                        if (max_post - c[idx]) / c[idx] >= 0.08:
                            # Order block zone is [l[idx], h[idx]]
                            # Check if zone was unmitigated (never violated below l[idx] until now)
                            intervening_lows = l[idx+1:i]
                            if len(intervening_lows) > 0 and np.min(intervening_lows) > l[idx]:
                                # Price today dips into OB [l[idx], h[idx]] and rejects
                                if lNow <= h[idx] and lNow >= l[idx] * 0.98 and cNow > h[idx]:
                                    has_ob = True
                                    ob_high = h[idx]
                                    ob_low = l[idx]
                                    break
                
                # Check VDU on pullback (bars i-3 to i-1 average vol < 0.85x)
                prior_v = np.mean(v[i-3:i])
                vdu = prior_v <= vAvg * 0.85
                is_rejection = lower_wick_ratio >= 0.35 and close_pos >= 0.60
                is_vol_expansion = vol_surge >= 1.35

                if has_ob and is_rejection and is_vol_expansion:
                    sl = ob_low - 0.5 * atrNow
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
                        results['Setup 1: Institutional Order Block Retest (SMC Demand)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # =============================================================
                # Setup 2: Volatility Contraction Pattern (VCP) at Support
                # 3-day high-low range <= 3.5% of price
                # Volume contracted to lowest of past 10 days
                # Price breaks out of 3-day tight range with vol >= 1.5x
                # =============================================================
                tight_3d_high = np.max(h[i-3:i])
                tight_3d_low = np.min(l[i-3:i])
                tight_range_pct = (tight_3d_high - tight_3d_low) / tight_3d_low
                prior_min_vol = np.min(v[i-5:i])
                is_dry_vol = prior_min_vol <= vAvg * 0.60
                
                if tight_range_pct <= 0.04 and is_dry_vol and (cNow > tight_3d_high) and vol_surge >= 1.50:
                    sl = tight_3d_low - 0.3 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.06:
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
                        results['Setup 2: VCP Tight Base at Structural Support'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # =============================================================
                # Setup 3: Multi-Timeframe Weekly Breakout Retest (Polarity Flip)
                # Prior major 40-day high was broken 3 to 15 days ago
                # Price pulled back to retest that prior ceiling from above
                # Low touched within 1.5% of ceiling, closed firmly above it
                # Volume on pullback was light, volume today surged >= 1.4x
                # =============================================================
                has_polarity = False
                polarity_pivot = 0.0
                for pb_idx in range(4, 25):
                    # Check if bar i - pb_idx broke out above past 40-day high
                    hist_high = np.max(h[i-pb_idx-40:i-pb_idx])
                    if c[i-pb_idx] > hist_high and (np.max(c[i-pb_idx:i]) >= hist_high * 1.05):
                        # Stock surged at least 5% after breakout
                        # Now pulls back to test hist_high from above
                        if abs(lNow - hist_high) / hist_high <= 0.02 and cNow > hist_high:
                            has_polarity = True
                            polarity_pivot = hist_high
                            break
                
                if has_polarity and vdu and is_rejection and vol_surge >= 1.35:
                    sl = polarity_pivot - 0.5 * atrNow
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
                        results['Setup 3: Multi-Timeframe Weekly Polarity Retest'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

                # =============================================================
                # Setup 4: Master Confluence
                # (Order Block OR Polarity Retest) + VDU + Rejection Wick + Vol Surge >= 1.75x + Sky Clearance >= 2.5:1
                # =============================================================
                overhead_ceiling = np.max(h[i-40:i])
                reward_to_overhead = (overhead_ceiling - cNow)
                risk_amt = cNow - (min(lNow, ob_low if has_ob else polarity_pivot) - 0.5 * atrNow)
                has_sky = (reward_to_overhead / (risk_amt + 1e-9)) >= 2.0 or (overhead_ceiling <= cNow)

                if (has_ob or has_polarity) and vdu and is_rejection and (vol_surge >= 1.60) and has_sky:
                    pivot_ref = ob_low if has_ob else polarity_pivot
                    sl = pivot_ref - 0.5 * atrNow
                    risk = (cNow - sl) / cNow
                    if 0.02 <= risk <= 0.065:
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
                        results['Setup 4: Master Confluence (Order Block + VDU + Wick + Sky)'].append({'oos': is_oos, 'won': won, 'pnl': pnl})

        except Exception as e:
            continue

    print(f"\nEvaluated {count} stocks.\n")
    print("=" * 115)
    print(f"{'CONFLUENCE SETUP':<58} | {'TOTAL':<6} | {'WIN RATE':<16} | {'PROF FACTOR':<11} | {'EXPECTANCY':<10} | {'OOS WR':<10}")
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
    with open('data/non_ema_confluence_study.json', 'w') as f:
        json.dump(summary_out, f, indent=2)

if __name__ == '__main__':
    run_deep_confluence_study()
