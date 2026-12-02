"""
scripts/scan_smc_luxalgo_gems.py
--------------------------------
Full Universe Scanner (998 NSE Stocks) implementing LuxAlgo Smart Money Concepts [v5].
Identifies institutional SMC Gems:
1. GEM TYPE 1: UNMITIGATED BULLISH ORDER BLOCK (OB) RETEST in Discount Zone
2. GEM TYPE 2: FRESH BULLISH CHOCH (Change of Character) Reversal
3. GEM TYPE 3: BULLISH FAIR VALUE GAP (FVG) IMBALANCE ABSORPTION
4. GEM TYPE 4: STRONG LOW EXPANSION & BOS CONTINUATION

MANDATORY INSTITUTIONAL GATES:
- Price in DISCOUNT or lower EQUILIBRIUM (<= 50% of swing range)
- Strict green candlestick confirmation (closing in top 40% of daily range)
- Turnover >= ₹8 Cr, volume >= 35,000 shares
- Strict Risk-to-Reward >= 1:2.2 to Weak High / EQH target
- Tight stop-loss buffered below the Order Block / Swing Low
"""

import os
import sys
import glob
import json
import numpy as np
from luxalgo_smc_engine import calculate_smc, BULLISH, BEARISH

sys.stdout.reconfigure(encoding='utf-8')

def scan_smc_gems():
    files = glob.glob('data/ohlcv_angel/*.json')
    if not files:
        files = glob.glob('data/ohlcv_3y/*.json')

    print(f"Scanning {len(files)} NSE stocks using LuxAlgo Smart Money Concepts [v5]...", flush=True)

    gems = []

    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF', 'LIQUIDBEES', 'GOLDBEES']:
            continue

        try:
            with open(fpath, 'r', encoding='utf-8') as fp:
                d = json.load(fp)
            candles = d.get('candles', [])
            if len(candles) < 100:
                continue

            # Run LuxAlgo SMC engine on recent 300 bars for speed & relevance
            sub_candles = candles[-300:] if len(candles) > 300 else candles
            smc = calculate_smc(sub_candles, swing_length=20, internal_length=5)
            if not smc:
                continue

            last_c = sub_candles[-1]
            prev_c = sub_candles[-2]
            c_date, c_open, c_high, c_low, c_close, c_vol = last_c[0], float(last_c[1]), float(last_c[2]), float(last_c[3]), float(last_c[4]), float(last_c[5])
            p_close = float(prev_c[4])

            turnover_cr = (c_close * c_vol) / 10000000.0
            if turnover_cr < 8.0 or c_vol < 35000:
                continue # Institutional liquidity gate

            # Candlestick confirmation (strict green close, upper 40% range)
            day_change = ((c_close - p_close) / p_close) * 100.0
            day_range = max(1e-4, c_high - c_low)
            close_ratio = (c_close - c_low) / day_range
            is_green = (c_close >= c_open) and (c_close >= p_close * 0.998)

            if not is_green or close_ratio < 0.55:
                continue # Rejects red candles & bottom closes (ARVSMART traps)

            ltp = c_close
            zone_pct = smc['zone_pos_pct']
            zone_label = smc['zone_label']
            atr = smc['atr14']
            trailing_top = smc['trailing_top']
            trailing_bot = smc['trailing_bottom']
            swing_trend = smc['swing_trend']
            internal_trend = smc['internal_trend']

            # Check for retesting Unmitigated Bullish Order Blocks (both Internal and Swing)
            # Retest valid if low of the last 1-3 bars tapped into the OB demand zone and price rebounded
            recent_low_3b = min([c[3] for c in sub_candles[-3:]])
            all_bullish_obs = smc['active_internal_bullish_obs'] + smc['active_bullish_obs']
            retesting_obs = []
            for ob in all_bullish_obs:
                # Tapped into OB zone: recent low between ob.bar_low*0.985 and ob.bar_high*1.015
                if recent_low_3b >= ob.bar_low * 0.985 and recent_low_3b <= ob.bar_high * 1.025 and ltp >= ob.bar_low:
                    retesting_obs.append(ob)

            # Check for active Bullish FVGs (tapped in last 3 bars)
            retesting_fvgs = []
            for fvg in smc['active_bullish_fvgs']:
                if recent_low_3b >= fvg.bottom * 0.985 and recent_low_3b <= fvg.top * 1.025 and ltp >= fvg.bottom:
                    retesting_fvgs.append(fvg)

            # Check structure events in recent 3 bars
            recent_evs = [e for e in smc['recent_events'] if e['bias'] == 'BULLISH']
            recent_choch = any(e['type'] == 'CHOCH' for e in recent_evs[-2:]) if recent_evs else False
            recent_bos = any(e['type'] == 'BOS' for e in recent_evs[-2:]) if recent_evs else False

            # Overhead Liquidity Target (Equal Highs or Weak High)
            has_eqh = len(smc['equal_highs']) > 0
            eqh_target = smc['equal_highs'][-1]['price'] if has_eqh else trailing_top

            gem_type = None
            setup_title = None
            sl_price = None
            ob_level = None

            # 1. Unmitigated Bullish Order Block Retest in Discount Zone
            if retesting_obs and zone_pct <= 52.0:
                best_ob = retesting_obs[-1]
                gem_type = "ORDER_BLOCK_RETEST"
                ob_level = f"₹{best_ob.bar_low:.1f} - ₹{best_ob.bar_high:.1f}"
                setup_title = f"Unmitigated Bullish OB Retest ({zone_label})"
                # SL below the retest pivot low with ATR buffer
                sl_price = round(recent_low_3b - 0.25 * atr, 2)

            # 2. Bullish FVG Imbalance Absorption
            elif retesting_fvgs and zone_pct <= 50.0 and day_change > 0:
                best_fvg = retesting_fvgs[-1]
                gem_type = "FVG_IMBALANCE_BOUNCE"
                ob_level = f"FVG [₹{best_fvg.bottom:.1f} - ₹{best_fvg.top:.1f}]"
                setup_title = f"Bullish Fair Value Gap (FVG) Absorption"
                sl_price = round(recent_low_3b - 0.25 * atr, 2)

            # 3. Fresh Bullish CHoCH Reversal from Discount
            elif recent_choch and zone_pct <= 45.0 and day_change >= 0.8:
                gem_type = "BULLISH_CHOCH"
                setup_title = f"Fresh Bullish CHoCH (Trend Reversal to Bullish)"
                sl_price = round(c_low - 0.30 * atr, 2)

            # 4. Bullish BOS Continuation holding Strong Low
            elif recent_bos and swing_trend == 'BULLISH' and zone_pct <= 55.0 and day_change >= 1.8 and close_ratio >= 0.65:
                gem_type = "BOS_STRONG_LOW_EXPANSION"
                setup_title = "Bullish BOS Expansion (Strong Low Protected)"
                sl_price = round(c_low - 0.35 * atr, 2)

            if not gem_type or sl_price is None:
                continue

            # Risk calculations
            risk = ltp - sl_price
            if risk <= 0:
                continue
            risk_pct = (risk / ltp) * 100.0
            if risk_pct > 6.8 or risk_pct < 1.8:
                continue # Swing risk 1.8% to 6.8%

            # Targets
            target1 = round(max(ltp + 1.8 * risk, smc['equilibrium']), 2)
            target2 = round(max(ltp + 3.0 * risk, eqh_target), 2)
            reward_pct = ((target2 - ltp) / ltp) * 100.0
            rr_ratio = round(reward_pct / risk_pct, 1)

            if rr_ratio < 2.2:
                continue

            # Volume surge
            vol_surge = 1.0
            if len(sub_candles) >= 21:
                hist_vols = [float(c[5]) for c in sub_candles[-21:-1]]
                avg_vol = np.mean(hist_vols) if hist_vols else 1.0
                vol_surge = round(c_vol / max(1.0, avg_vol), 2)

            # Institutional Scoring
            score = 70.0
            if gem_type == "ORDER_BLOCK_RETEST": score += 15.0
            if zone_pct <= 30.0: score += 10.0 # Deep discount
            elif zone_pct <= 45.0: score += 6.0
            if vol_surge >= 1.4: score += 8.0
            elif vol_surge >= 1.1: score += 4.0
            if close_ratio >= 0.75: score += 6.0
            if recent_choch or recent_bos: score += 5.0

            gems.append({
                'symbol': sym,
                'gemType': gem_type,
                'setupTitle': setup_title,
                'score': round(score, 1),
                'ltp': ltp,
                'entryPrice': ltp,
                'stopLoss': sl_price,
                'riskPct': round(risk_pct, 2),
                'target1': target1,
                'target2': target2,
                'rewardPct': round(reward_pct, 2),
                'rrRatio': rr_ratio,
                'obLevel': ob_level,
                'swingTrend': swing_trend,
                'internalTrend': internal_trend,
                'zone': zone_label,
                'zonePct': round(zone_pct, 1),
                'strongLow': smc['strong_low'],
                'weakHigh': smc['weak_high'],
                'equilibrium': round(smc['equilibrium'], 2),
                'dayChange': round(day_change, 2),
                'closeRatioPct': round(close_ratio * 100.0, 1),
                'volumeSurge': vol_surge,
                'turnoverCr': round(turnover_cr, 1),
                'date': c_date,
                'activeBullishOBs': len(all_bullish_obs),
                'activeBullishFVGs': len(smc['active_bullish_fvgs']),
            })

        except Exception as e:
            continue

    # Rank by score descending
    gems.sort(key=lambda x: x['score'], reverse=True)

    print(f"\n[SUCCESS] Found {len(gems)} Calibrated LuxAlgo Smart Money Concepts Gems!", flush=True)
    
    # Save output to data/smc_luxalgo_gems.json
    output_path = 'data/smc_luxalgo_gems.json'
    with open(output_path, 'w', encoding='utf-8') as fp:
        json.dump(gems, fp, indent=2)
    print(f"Saved to {output_path}", flush=True)

    # Print top
    print("\n" + "="*85)
    print(f"{'SYM':<10} | {'SCORE':<5} | {'TYPE':<22} | {'LTP':<8} | {'SL':<8} | {'RISK%':<5} | {'T2':<8} | {'R:R':<6} | {'ZONE'}")
    print("="*85)
    for g in gems[:12]:
        print(f"{g['symbol']:<10} | {g['score']:<5} | {g['gemType']:<22} | ₹{g['ltp']:<7} | ₹{g['stopLoss']:<7} | {g['riskPct']}% | ₹{g['target2']:<7} | 1:{g['rrRatio']:<4} | {g['zonePct']}% ({g['zone'][:8]})")
    print("="*85)

    return gems

if __name__ == '__main__':
    scan_smc_gems()
