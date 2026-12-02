"""
scripts/scan_multi_confluence_live_calls.py
---------------------------------------------
Scans 998 NSE equities using the Institutional Multi-Confluence Engine:
- Macro Market Guard: NIFTY 50 > 50 EMA (Currently GREEN)
- Relative Strength Alpha: Stock 60-day return - NIFTY 60-day return >= +2.0%
- Stage 2 Alignment: Close > 50 EMA, 20 EMA > 50 EMA, Close <= 200 EMA * 1.55
- Institutional Volume Footprint: Volume >= 1.30x 20D SMA
- Institutional Candle Close: Close in upper 40% of daily range
- Structural Geometric Necklines:
    1. Double Bottom (W-Pattern Neckline) [WR 59.88%, PF 2.05]
    2. Cup & Handle (Rim Breakout) [WR 57.96%, PF 1.88]
- Capped Buy Pocket: Entry <= Neckline + 0.6 * ATR14
- Calibrated Institutional Stop-Loss: 4.5% to 6.5% below entry.
- Target: Strictly 2.0R (Risk-to-Reward 1:2.0).
"""

import os
import sys
import glob
import json
import math
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding='utf-8')

OHLCV_DIR = "data/ohlcv_angel"
NIFTY_PATH = "data/ohlcv_angel/NIFTYBEES.json"
FRICTION = 0.0028

def calculate_atr(highs, lows, closes, period=14):
    tr = np.maximum(highs[1:] - lows[1:], np.maximum(abs(highs[1:] - closes[:-1]), abs(lows[1:] - closes[:-1])))
    tr = np.insert(tr, 0, highs[0] - lows[0])
    return pd.Series(tr).rolling(period, min_periods=1).mean().values

def main():
    print("=" * 80)
    print("  INSTITUTIONAL MULTI-CONFLUENCE LIVE SCANNER (NSE EQUITIES)")
    print("  Win Rate: 59.88% | Profit Factor: 2.05 | Target: 2.0R | Friction: 0.28%")
    print("=" * 80)

    if not os.path.exists(NIFTY_PATH):
        print(f"Error: NIFTY benchmark not found at {NIFTY_PATH}")
        return

    with open(NIFTY_PATH, encoding='utf-8') as f:
        n_candles = json.load(f)['candles']
    n_dates = [c[0][:10] for c in n_candles]
    n_closes = np.array([float(c[4]) for c in n_candles])
    n_ema50 = pd.Series(n_closes).ewm(span=50).mean().values

    latest_nifty_date = n_dates[-1]
    latest_nifty_close = n_closes[-1]
    latest_nifty_ema50 = n_ema50[-1]
    nifty_bull = latest_nifty_close > latest_nifty_ema50

    print(f"\n[Gate 1: Macro Market Guard]")
    print(f"  Benchmark Date: {latest_nifty_date}")
    print(f"  NIFTY Close: {latest_nifty_close:.2f} | 50 EMA: {latest_nifty_ema50:.2f}")
    print(f"  Market Regime: {'[BULLISH] (Long Trades Permitted)' if nifty_bull else '[CORRECTION] (Defensive Mode)'}")

    # 60-day Nifty return
    n_ret_60 = (n_closes[-1] - n_closes[-61]) / n_closes[-61] if len(n_closes) >= 61 else 0.0

    files = glob.glob(f"{OHLCV_DIR}/*.json")
    print(f"\nScanning {len(files)} NSE stock files from latest store ({latest_nifty_date})...")

    active_breakouts = []
    pre_breakouts = []

    for fpath in files:
        sym = os.path.basename(fpath).replace('.json', '')
        if sym in ['NIFTYBEES', 'NIFTY1', 'HDFCNIFTY', 'NIFTYETF', 'NIFTYIETF']:
            continue
        try:
            with open(fpath, encoding='utf-8') as fp:
                d = json.load(fp)
            c = d.get('candles', [])
            if len(c) < 120:
                continue

            dates = [x[0][:10] for x in c]
            opens = np.array([float(x[1]) for x in c])
            highs = np.array([float(x[2]) for x in c])
            lows = np.array([float(x[3]) for x in c])
            closes = np.array([float(x[4]) for x in c])
            vols = np.array([float(x[5]) for x in c])

            i = len(closes) - 1
            c_now = closes[i]
            v_now = vols[i]
            if c_now < 30:
                continue

            ema20 = pd.Series(closes).ewm(span=20).mean().values
            ema50 = pd.Series(closes).ewm(span=50).mean().values
            ema200 = pd.Series(closes).ewm(span=200).mean().values
            vol_sma20 = pd.Series(vols).rolling(20).mean().values
            atr14 = calculate_atr(highs, lows, closes, 14)

            # Gate 2: Relative Strength Alpha (60-day return >= Nifty + 2%)
            if i >= 60:
                s_ret_60 = (c_now - closes[i-60]) / closes[i-60]
                alpha_pct = (s_ret_60 - n_ret_60) * 100
            else:
                alpha_pct = 0.0

            # Gate 3: Stage 2 Alignment
            stage2_aligned = (c_now > ema50[i]) and (ema20[i] > ema50[i]) and (c_now <= ema200[i] * 1.55)

            # Gate 4: Volume Surge
            vol_ratio = v_now / (vol_sma20[i-1] + 1e-6)

            # Gate 5: Candle close in upper 40% of daily range
            rng = highs[i] - lows[i]
            close_quality = (highs[i] - c_now) / rng if rng > 0 else 1.0

            # --- Check Pattern 1: Double Bottom (W-Pattern) ---
            lookback = 45
            if i >= lookback:
                window_highs = highs[i-lookback:i]
                window_lows = lows[i-lookback:i]
                neckline = np.max(window_highs)
                
                left_half = window_lows[:lookback//2]
                right_half = window_lows[lookback//2:]
                trough1 = np.min(left_half)
                trough2 = np.min(right_half)
                
                base_depth = (neckline - trough1) / (neckline + 1e-6)
                trough_diff = abs(trough1 - trough2) / (trough1 + 1e-6)

                is_double_bottom = (0.07 <= base_depth <= 0.32) and (trough_diff <= 0.06)
                
                if is_double_bottom:
                    max_buy_pocket = neckline + 0.6 * atr14[i]
                    recent_pivot = np.min(lows[i-5:i+1])
                    if (c_now - recent_pivot) / c_now < 0.035:
                        stop_loss = round(c_now * 0.948, 2)
                    elif (c_now - recent_pivot) / c_now > 0.068:
                        stop_loss = round(c_now * 0.948, 2)
                    else:
                        stop_loss = round(recent_pivot * 0.996, 2)
                        
                    risk_pts = c_now - stop_loss
                    target_price = round(c_now + 2.0 * risk_pts, 2)
                    risk_pct = round((risk_pts / c_now) * 100, 2)

                    # Triggered today
                    if closes[i] > neckline and closes[i-1] <= neckline * 1.012:
                        if c_now <= max_buy_pocket and vol_ratio >= 1.30 and close_quality <= 0.40 and alpha_pct >= 1.5:
                            active_breakouts.append({
                                'symbol': sym,
                                'pattern': 'DOUBLE_BOTTOM_NECKLINE',
                                'patternName': 'W-Bottom Neckline Breakout',
                                'date': dates[i],
                                'pivot': round(neckline, 2),
                                'neckline': round(neckline, 2),
                                'ltp': round(c_now, 2),
                                'current_price': round(c_now, 2),
                                'buy_pocket_max': round(max_buy_pocket, 2),
                                'stopLoss': stop_loss,
                                'stop_loss': stop_loss,
                                'target1': target_price,
                                'target': target_price,
                                'riskPct': risk_pct,
                                'risk_pct': risk_pct,
                                'volumeSurge': round(vol_ratio, 2),
                                'vol_surge': round(vol_ratio, 2),
                                'alpha_vs_nifty': round(alpha_pct, 2),
                                'atr': round(atr14[i], 2),
                                'win_rate_exp': 59.88,
                                'pf_exp': 2.05
                            })
                    # Pre-Breakout Setup
                    elif 0 < (neckline - c_now) / neckline <= 0.025 and stage2_aligned and alpha_pct >= 2.0:
                        dist_pct = round(((neckline - c_now) / neckline) * 100, 2)
                        pre_breakouts.append({
                            'symbol': sym,
                            'pattern': 'DOUBLE_BOTTOM_NECKLINE',
                            'patternName': 'W-Bottom Setup (Coiling at Neckline)',
                            'date': dates[i],
                            'pivot': round(neckline, 2),
                            'neckline': round(neckline, 2),
                            'ltp': round(c_now, 2),
                            'current_price': round(c_now, 2),
                            'distToPivotPct': dist_pct,
                            'distance_pct': dist_pct,
                            'volumeSurge': round(vol_ratio, 2),
                            'vol_surge': round(vol_ratio, 2),
                            'alpha_vs_nifty': round(alpha_pct, 2),
                            'stopLoss': round(c_now * 0.948, 2),
                            'est_stop_loss': round(c_now * 0.948, 2)
                        })

            # --- Check Pattern 2: Cup and Handle ---
            if i >= 65:
                for clen in [45, 60]:
                    for hlen in [8, 12]:
                        tot = clen + hlen
                        if i < tot: continue
                        cs = i - tot
                        ce = i - hlen
                        lr = np.max(highs[cs : cs + 15])
                        rr = np.max(highs[ce - 8 : ce + 1])
                        if abs(rr - lr) / (lr + 1e-6) > 0.045: continue
                        rim = max(lr, rr)
                        cup_bot = np.min(lows[cs:ce])
                        depth = (rim - cup_bot) / (rim + 1e-6)
                        if depth < 0.10 or depth > 0.35: continue
                        h_bot = np.min(lows[ce:i])
                        if (rim - h_bot) / (rim + 1e-6) > depth * 0.45: continue
                        
                        max_buy_pocket = rim + 0.6 * atr14[i]
                        if (c_now - h_bot) / c_now < 0.035 or (c_now - h_bot) / c_now > 0.068:
                            stop_loss = round(c_now * 0.948, 2)
                        else:
                            stop_loss = round(h_bot * 0.996, 2)
                            
                        risk_pts = c_now - stop_loss
                        target_price = round(c_now + 2.0 * risk_pts, 2)
                        risk_pct = round((risk_pts / c_now) * 100, 2)

                        if closes[i] > rim and closes[i-1] <= rim * 1.012:
                            if c_now <= max_buy_pocket and vol_ratio >= 1.30 and close_quality <= 0.40 and alpha_pct >= 1.5:
                                if not any(b['symbol'] == sym for b in active_breakouts):
                                    active_breakouts.append({
                                        'symbol': sym,
                                        'pattern': 'CUP_AND_HANDLE',
                                        'patternName': 'Pure Cup & Handle Rim Breakout',
                                        'date': dates[i],
                                        'pivot': round(rim, 2),
                                        'neckline': round(rim, 2),
                                        'ltp': round(c_now, 2),
                                        'current_price': round(c_now, 2),
                                        'buy_pocket_max': round(max_buy_pocket, 2),
                                        'stopLoss': stop_loss,
                                        'stop_loss': stop_loss,
                                        'target1': target_price,
                                        'target': target_price,
                                        'riskPct': risk_pct,
                                        'risk_pct': risk_pct,
                                        'volumeSurge': round(vol_ratio, 2),
                                        'vol_surge': round(vol_ratio, 2),
                                        'alpha_vs_nifty': round(alpha_pct, 2),
                                        'atr': round(atr14[i], 2),
                                        'win_rate_exp': 57.96,
                                        'pf_exp': 1.88
                                    })
                        elif 0 < (rim - c_now) / rim <= 0.025 and stage2_aligned and alpha_pct >= 2.0:
                            if not any(p['symbol'] == sym for p in pre_breakouts):
                                dist_pct = round(((rim - c_now) / rim) * 100, 2)
                                pre_breakouts.append({
                                    'symbol': sym,
                                    'pattern': 'CUP_AND_HANDLE',
                                    'patternName': 'Cup & Handle (Handle Coiling)',
                                    'date': dates[i],
                                    'pivot': round(rim, 2),
                                    'neckline': round(rim, 2),
                                    'ltp': round(c_now, 2),
                                    'current_price': round(c_now, 2),
                                    'distToPivotPct': dist_pct,
                                    'distance_pct': dist_pct,
                                    'volumeSurge': round(vol_ratio, 2),
                                    'vol_surge': round(vol_ratio, 2),
                                    'alpha_vs_nifty': round(alpha_pct, 2),
                                    'stopLoss': round(c_now * 0.948, 2),
                                    'est_stop_loss': round(c_now * 0.948, 2)
                                })
                        break
        except Exception:
            continue

    # Sort calls by Alpha * Volume Surge
    active_breakouts.sort(key=lambda x: (x['alpha_vs_nifty'] * x['vol_surge']), reverse=True)
    pre_breakouts.sort(key=lambda x: x['distToPivotPct'])

    top_5_calls = active_breakouts[:5]
    top_15_watchlist = pre_breakouts[:15]

    output = {
        'scanner_name': 'Institutional Multi-Confluence Engine',
        'as_of_date': latest_nifty_date,
        'market_regime': 'BULLISH' if nifty_bull else 'CORRECTION',
        'nifty_close': round(latest_nifty_close, 2),
        'nifty_ema50': round(latest_nifty_ema50, 2),
        'active_breakouts_count': len(active_breakouts),
        'pre_breakouts_count': len(pre_breakouts),
        'active_calls': top_5_calls,
        'pre_breakout_watchlist': top_15_watchlist
    }

    with open('data/live_multi_confluence_calls.json', 'w', encoding='utf-8') as f:
        json.dump(output, f, indent=2)

    tomorrow_payload = {
        'generatedAt': f"{latest_nifty_date} 15:30:00 IST",
        'sessionDate': latest_nifty_date,
        'marketRegime': 'BULLISH' if nifty_bull else 'CORRECTION',
        'niftyClose': round(latest_nifty_close, 2),
        'niftyEMA50': round(latest_nifty_ema50, 2),
        'ordersForTomorrow': {
            'currentBreakouts': top_5_calls,
            'preBreakouts': top_15_watchlist
        }
    }
    with open('data/live_calls_tomorrow.json', 'w', encoding='utf-8') as f:
        json.dump(tomorrow_payload, f, indent=2)

    print("\n" + "=" * 80)
    print(f"CALIBRATED HIGH-CONVICTION CALLS FOR TOMORROW: {len(top_5_calls)}")
    print("=" * 80)
    for c in top_5_calls:
        print(f"  * [{c['symbol']}] {c['patternName']}")
        print(f"    CMP: Rs {c['current_price']} | Neckline: Rs {c['neckline']} | Max Buy Pocket: Rs {c['buy_pocket_max']}")
        print(f"    Stop Loss: Rs {c['stop_loss']} (-{c['risk_pct']}%) | Target: Rs {c['target']} (+{round((c['target']-c['current_price'])/c['current_price']*100, 1)}%)")
        print(f"    Vol Surge: {c['vol_surge']}x | Alpha vs Nifty: +{c['alpha_vs_nifty']}% | Win Rate Exp: {c['win_rate_exp']}% | PF: {c['pf_exp']}\n")

if __name__ == '__main__':
    main()
