import os
import json
import numpy as np

def run_live_trend_scan():
    print("Screening Full NSE Universe for Institutional Trend Following Setups...", flush=True)
    with open('data/universe_filtered.json') as f:
        u = json.load(f)
    symbols = [s['symbol'] for s in u['stocks']]
    
    # Load today's live quotes if available
    quotes = {}
    quote_files = [f for f in os.listdir('data') if f.startswith('today_angel_quotes_')]
    if quote_files:
        latest_quote_file = sorted(quote_files)[-1]
        with open(os.path.join('data', latest_quote_file)) as f:
            quotes = json.load(f)
        print(f"Loaded {len(quotes)} quotes from {latest_quote_file}")

    candidates = []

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

            o = mat[:, 0]
            h = mat[:, 1]
            l = mat[:, 2]
            c = mat[:, 3]
            v = mat[:, 4]

            # Use live quote if available
            cNow = c[-1]
            oNow = o[-1]
            hNow = h[-1]
            lNow = l[-1]
            vNow = v[-1]
            day_chg = 0.0

            if sym in quotes:
                q = quotes[sym]
                if q.get('ltp'):
                    cNow = float(q['ltp'])
                    oNow = float(q.get('open', oNow))
                    hNow = max(float(q.get('high', hNow)), cNow)
                    lNow = min(float(q.get('low', lNow)), cNow)
                    vNow = float(q.get('volume', vNow))
                    day_chg = float(q.get('pctChange', 0.0))

            # 20 SMA Vol
            vAvg = np.mean(v[-21:-1])
            volRatio = vNow / vAvg if vAvg > 0 else 1.0

            # 50 SMA & 200 SMA
            sma50 = np.mean(c[-50:])
            sma50_prev = np.mean(c[-60:-10])
            sma200 = np.mean(c[-200:])
            sma200_prev = np.mean(c[-220:-20])

            # Trend Check: Price > 50 SMA > 200 SMA, 50 SMA rising
            stage2 = (cNow > sma50) and (sma50 > sma200) and (sma50 > sma50_prev)
            if not stage2:
                continue

            # ADX Calculation
            tr = np.zeros(n)
            tr[0] = h[0] - l[0]
            tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - c[:-1]), np.abs(l[1:] - c[:-1])))
            atr14 = np.mean(tr[-14:])
            
            up_move = h[1:] - h[:-1]
            down_move = l[:-1] - l[1:]
            plus_dm = np.where((up_move > down_move) & (up_move > 0), up_move, 0.0)
            minus_dm = np.where((down_move > up_move) & (down_move > 0), down_move, 0.0)
            
            # 14-period sums
            s_tr = np.sum(tr[-14:])
            s_pdm = np.sum(plus_dm[-14:])
            s_mdm = np.sum(minus_dm[-14:])
            pdi = 100 * (s_pdm / (s_tr + 1e-9))
            mdi = 100 * (s_mdm / (s_tr + 1e-9))
            dx = 100 * (abs(pdi - mdi) / (pdi + mdi + 1e-9))

            # ADX filter: directional trend
            has_momentum = (pdi > mdi) and (pdi >= 20)

            # Proximity to 52-week High (Clear Sky)
            high_52w = np.max(h[-250:])
            dist_to_52w = (high_52w - cNow) / high_52w if high_52w > 0 else 1.0
            is_near_52w = dist_to_52w <= 0.12 # Within 12% of 52-week high

            # Up/Down Volume Ratio (past 20 sessions)
            up_vol = sum(v[k] for k in range(-21, -1) if c[k] >= o[k])
            dn_vol = sum(v[k] for k in range(-21, -1) if c[k] < o[k]) + 1e-9
            up_dn_ratio = up_vol / dn_vol

            # Consolidation / Flag in Trend (past 8-15 days)
            recent_8_h = np.max(h[-9:-1])
            recent_8_l = np.min(l[-9:-1])
            base_spread = (recent_8_h - recent_8_l) / recent_8_l

            # 3-Month Performance
            perf_3m = ((cNow - c[-60]) / c[-60]) * 100 if n >= 60 else 0.0

            # Trend Continuation Setup A: Base Breakout in Trend
            is_base_breakout = (cNow >= recent_8_h * 0.995) and (cNow <= recent_8_h + 0.6 * atr14) and (volRatio >= 1.35)
            # Trend Continuation Setup B: Pre-Breakout Coiling in Trend Base
            is_coiling_base = (cNow < recent_8_h) and ((recent_8_h - cNow) / recent_8_h <= 0.025) and (base_spread <= 0.08)

            if stage2 and is_near_52w and has_momentum and up_dn_ratio >= 1.25:
                proposed_sl = round(recent_8_l - 0.3 * atr14, 2)
                risk_pct = round(((cNow - proposed_sl) / cNow) * 100, 2)

                if 1.5 <= risk_pct <= 5.0:
                    status = 'TRIGGERED' if is_base_breakout else ('COILING_IN_BASE' if is_coiling_base else 'TRENDING_STRONG')
                    candidates.append({
                        'symbol': sym,
                        'setup': 'TREND_FOLLOW_CONTINUATION',
                        'status': status,
                        'ltp': round(cNow, 2),
                        'baseHigh': round(recent_8_h, 2),
                        'baseLow': round(recent_8_l, 2),
                        'distTo52wPct': round(dist_to_52w * 100, 1),
                        'perf3m': round(perf_3m, 1),
                        'upDnVolRatio': round(up_dn_ratio, 2),
                        'volumeSurge': round(volRatio, 2),
                        'dayChange': round(day_chg, 2),
                        'stopLoss': proposed_sl,
                        'riskPct': risk_pct,
                        'target1': round(cNow * 1.08, 2), # +8%
                        'target2': round(cNow * 1.18, 2), # +18%
                        'adxPdiMdi': f"+DI: {round(pdi, 1)} / -DI: {round(mdi, 1)}"
                    })
        except Exception as e:
            continue

    candidates.sort(key=lambda x: (x['status'] == 'TRIGGERED', x['volumeSurge']), reverse=True)

    print(f"\nIdentified {len(candidates)} Institutional Trend Following Candidates!")
    print("=" * 115)
    print(f"{'SYMBOL':<12} | {'STATUS':<15} | {'LTP':<9} | {'BASE HIGH':<10} | {'52W DIST':<9} | {'3M PERF':<9} | {'VOL RATIO':<9} | {'SL':<9} | {'TGT 1 (+8%)':<11}")
    print("=" * 115)
    for c in candidates[:20]:
        print(f"{c['symbol']:<12} | {c['status']:<15} | Rs.{c['ltp']:<6} | Rs.{c['baseHigh']:<7} | -{c['distTo52wPct']:<6}% | +{c['perf3m']:<6}% | {c['volumeSurge']:<5}x   | Rs.{c['stopLoss']:<6} | Rs.{c['target1']:<8}")
    print("=" * 115)

    with open('data/live_trend_follow_calls.json', 'w') as f:
        json.dump(candidates, f, indent=2)
    print("Saved candidates to data/live_trend_follow_calls.json")

if __name__ == '__main__':
    run_live_trend_scan()
