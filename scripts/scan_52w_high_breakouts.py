import json
import glob
import os
import numpy as np

def scan_52w_high_breakouts():
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    print(f'Scanning {len(stock_files)} stocks for 52-Week High Breakouts in 2026...')
    
    candidates = []
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 300: # Need at least 250 bars prior history
                continue
                
            dates = [c[0] for c in candles]
            highs = np.array([c[2] for c in candles], dtype=float)
            lows = np.array([c[3] for c in candles], dtype=float)
            closes = np.array([c[4] for c in candles], dtype=float)
            opens = np.array([c[1] for c in candles], dtype=float)
            vols = np.array([c[5] for c in candles], dtype=float)
            n = len(candles)
            
            # Scan potential breakout dates in 2026
            for i in range(250, n - 5):
                b_date = dates[i]
                if b_date < '2026-02-01' or b_date > '2026-09-01':
                    continue
                    
                # The 250 bars prior to bar i (52-week lookback)
                prior_250_highs = highs[i-250:i]
                prior_250_vols = vols[i-250:i]
                
                # We want a base of 20 to 60 bars right before the breakout
                # Let's test base lengths of 25, 35, 45, 60 bars
                for base_len in [25, 35, 45]:
                    base_highs = highs[i-base_len:i]
                    base_lows = lows[i-base_len:i]
                    base_vols = vols[i-base_len:i]
                    
                    ceiling = float(np.max(base_highs))
                    
                    # 1. Strict 52-Week High Rule:
                    # The ceiling of the base MUST BE the highest price in the ENTIRE prior 250 bars!
                    # No prior bar in the last 250 bars can exceed ceiling by more than 0.5%
                    max_prior_250 = float(np.max(prior_250_highs))
                    if max_prior_250 > ceiling * 1.005:
                        continue # There was a higher peak in the last 52 weeks!
                        
                    # 2. Base tightness: depth between 6% and 18%
                    floor = float(np.min(base_lows))
                    base_depth = (ceiling - floor) / ceiling
                    if not (0.05 <= base_depth <= 0.18):
                        continue
                        
                    # 3. Multiple touches of ceiling: at least 3 distinct touches within 1.2%
                    touch_indices = []
                    for b_idx in range(i - base_len, i):
                        if highs[b_idx] >= ceiling * 0.988:
                            if not touch_indices or (b_idx - touch_indices[-1] >= 3):
                                touch_indices.append(b_idx)
                                
                    if len(touch_indices) < 3:
                        continue
                        
                    # 4. Breakout Bar (bar i):
                    # Closes decisively above ceiling, is a green bar (close > open)
                    if closes[i] <= ceiling or closes[i] <= opens[i]:
                        continue
                        
                    avg_vol = float(np.mean(prior_250_vols[-20:]))
                    if avg_vol < 150000:
                        continue # Liquid stocks only
                        
                    vol_surge = vols[i] / avg_vol
                    if vol_surge < 2.0:
                        continue # Heavy institutional volume
                        
                    # 5. Follow-through check
                    fwd_highs = highs[i+1:min(n, i+15)]
                    fwd_max = float(np.max(fwd_highs)) if len(fwd_highs) > 0 else closes[i]
                    fwd_gain = (fwd_max - closes[i]) / closes[i]
                    
                    touch_dates = [dates[t] for t in touch_indices]
                    touch_vals = [round(float(highs[t]), 2) for t in touch_indices]
                    
                    candidates.append({
                        'sym': sym,
                        'base_start': dates[i-base_len],
                        'base_bars': base_len,
                        'ceiling_52w': round(ceiling, 2),
                        'floor': round(floor, 2),
                        'depth_pct': round(base_depth * 100, 1),
                        'touches': list(zip(touch_dates, touch_vals)),
                        'break_date': b_date,
                        'break_open': round(float(opens[i]), 2),
                        'break_close': round(float(closes[i]), 2),
                        'vol_surge': round(vol_surge, 1),
                        'avg_vol_k': round(avg_vol / 1000, 1),
                        'fwd_gain_pct': round(fwd_gain * 100, 1)
                    })
                    break # Don't duplicate for different base lengths
        except Exception:
            pass
            
    # Deduplicate candidates by sym and break_date
    unique = {}
    for c in candidates:
        key = (c['sym'], c['break_date'])
        if key not in unique or len(c['touches']) > len(unique[key]['touches']):
            unique[key] = c
            
    res = list(unique.values())
    print(f'Found {len(res)} pristine 52-Week High Breakouts in 2026!')
    
    # Sort by touch count and volume surge
    res.sort(key=lambda x: (len(x['touches']), x['vol_surge']), reverse=True)
    
    with open('data/pristine_52w_high_breakouts.json', 'w') as f:
        json.dump(res, f, indent=2)
        
    for c in res[:10]:
        print(f"{c['sym']}: Base {c['base_start']} to {c['break_date']} | 52W Ceil={c['ceiling_52w']} ({len(c['touches'])} touches: {c['touches']}) | Flr={c['floor']} (Depth: {c['depth_pct']}%) | Break {c['break_date']} Cl={c['break_close']} Vol={c['vol_surge']}x (Avg {c['avg_vol_k']}k) | Gain={c['fwd_gain_pct']}%")


if __name__ == '__main__':
    scan_52w_high_breakouts()
