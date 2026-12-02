import json
import glob
import os
import numpy as np

def scan_all_classic_patterns():
    stock_files = glob.glob('data/ohlcv_3y/*.json')
    print(f'Scanning {len(stock_files)} stocks for top classical pattern breakouts in 2026...')
    
    cups = []
    triangles = []
    double_bottoms = []
    
    for fpath in stock_files:
        sym = os.path.basename(fpath).replace('.json', '')
        try:
            with open(fpath) as f:
                d = json.load(f)
            candles = d.get('candles', [])
            if len(candles) < 250: continue
            
            dates = [c[0] for c in candles]
            opens = np.array([c[1] for c in candles], dtype=float)
            highs = np.array([c[2] for c in candles], dtype=float)
            lows = np.array([c[3] for c in candles], dtype=float)
            closes = np.array([c[4] for c in candles], dtype=float)
            vols = np.array([c[5] for c in candles], dtype=float)
            n = len(candles)
            
            avg_vol_20 = np.zeros(n)
            for t in range(19, n):
                avg_vol_20[t] = np.mean(vols[t-19:t+1])
                
            # Scan in 2026
            for i in range(150, n - 10):
                b_date = dates[i]
                if not ('2026-02-01' <= b_date <= '2026-08-25'): continue
                
                # Liquid only
                if avg_vol_20[i-1] < 150000: continue
                # Bullish breakout candle
                if closes[i] <= opens[i] or vols[i] < 2.0 * avg_vol_20[i-1]: continue
                
                # -------------------------------------------------------------
                # 1. CUP AND HANDLE PATTERN
                # Total length: Cup (25 to 55 bars) + Handle (5 to 15 bars)
                # Left Rim (R1), Cup Bottom (U), Right Rim (R2), Handle Dip (H), Breakout (B)
                # -------------------------------------------------------------
                for c_len in [30, 40, 50]:
                    for h_len in [5, 8, 12]:
                        tot_len = c_len + h_len
                        if i - tot_len < 0: continue
                        
                        cup_highs = highs[i-tot_len : i-h_len]
                        cup_lows = lows[i-tot_len : i-h_len]
                        handle_highs = highs[i-h_len : i]
                        handle_lows = lows[i-h_len : i]
                        
                        r1 = float(cup_highs[0])
                        r2 = float(np.max(cup_highs[-5:]))
                        rim = max(r1, r2)
                        
                        # Rims must be roughly even (within 4%)
                        if abs(r1 - r2) / rim > 0.04: continue
                        
                        bottom = float(np.min(cup_lows))
                        cup_depth = (rim - bottom) / rim
                        # Healthy cup depth: 10% to 25%
                        if not (0.10 <= cup_depth <= 0.28): continue
                        
                        # Handle rule: Handle dip must remain in the UPPER HALF of the cup!
                        h_low = float(np.min(handle_lows))
                        handle_retrace = (rim - h_low) / (rim - bottom)
                        if not (0.15 <= handle_retrace <= 0.48): continue
                        
                        # Breakout: close > rim
                        if closes[i] > rim:
                            fw = highs[i+1:min(n, i+15)]
                            max_fw = float(np.max(fw)) if len(fw) > 0 else closes[i]
                            gain = (max_fw - closes[i]) / closes[i]
                            
                            cups.append({
                                'sym': sym,
                                'cup_start': dates[i-tot_len],
                                'r1': round(r1, 2),
                                'cup_bottom_date': dates[i-tot_len + int(np.argmin(cup_lows))],
                                'bottom': round(bottom, 2),
                                'r2_date': dates[i-h_len],
                                'r2': round(r2, 2),
                                'handle_low': round(h_low, 2),
                                'break_date': b_date,
                                'break_close': round(closes[i], 2),
                                'vol_surge': round(vols[i] / avg_vol_20[i-1], 1),
                                'gain_pct': round(gain * 100, 1),
                                'cup_depth_pct': round(cup_depth * 100, 1),
                                'handle_retrace_pct': round(handle_retrace * 100, 1)
                            })
                            break
                            
                # -------------------------------------------------------------
                # 2. ASCENDING TRIANGLE PATTERN
                # Flat Ceiling (tested 3+ times) + Strictly Ascending Swing Lows
                # -------------------------------------------------------------
                for t_len in [25, 35, 45]:
                    if i - t_len < 0: continue
                    w_highs = highs[i-t_len:i]
                    w_lows = lows[i-t_len:i]
                    ceil = float(np.max(w_highs))
                    flr = float(np.min(w_lows))
                    depth = (ceil - flr) / ceil
                    if not (0.08 <= depth <= 0.22): continue
                    
                    # Ceiling touches within 1.2%
                    c_touches = []
                    for t_idx in range(i-t_len, i):
                        if highs[t_idx] >= ceil * 0.988:
                            if not c_touches or (t_idx - c_touches[-1] >= 4):
                                c_touches.append(t_idx)
                    if len(c_touches) < 3: continue
                    
                    # Swing lows in 3 equal segments
                    seg = t_len // 3
                    low1 = float(np.min(lows[i-t_len : i-2*seg]))
                    low2 = float(np.min(lows[i-2*seg : i-seg]))
                    low3 = float(np.min(lows[i-seg : i]))
                    
                    # Ascending floor: low3 > low2 > low1
                    if low3 > low2 * 1.015 and low2 > low1 * 1.015:
                        if closes[i] > ceil:
                            fw = highs[i+1:min(n, i+15)]
                            max_fw = float(np.max(fw)) if len(fw) > 0 else closes[i]
                            gain = (max_fw - closes[i]) / closes[i]
                            
                            triangles.append({
                                'sym': sym,
                                'start_date': dates[i-t_len],
                                'ceil': round(ceil, 2),
                                'low1': round(low1, 2),
                                'low2': round(low2, 2),
                                'low3': round(low3, 2),
                                'break_date': b_date,
                                'break_close': round(closes[i], 2),
                                'vol_surge': round(vols[i] / avg_vol_20[i-1], 1),
                                'gain_pct': round(gain * 100, 1),
                                'touches': len(c_touches)
                            })
                            break
        except Exception:
            pass
            
    print(f'Total Cup and Handles found: {len(cups)}')
    print(f'Total Ascending Triangles found: {len(triangles)}')
    
    # Deduplicate and sort
    cups.sort(key=lambda x: (x['vol_surge'], x['gain_pct']), reverse=True)
    triangles.sort(key=lambda x: (x['touches'], x['vol_surge']), reverse=True)
    
    with open('data/top_cups_2026.json', 'w') as f:
        json.dump(cups, f, indent=2)
    with open('data/top_triangles_2026.json', 'w') as f:
        json.dump(triangles, f, indent=2)
        
    print('\n--- TOP 3 CUP AND HANDLES (2026) ---')
    for c in cups[:3]:
        print(f"{c['sym']}: Cup {c['cup_start']} to {c['r2_date']} | Rim={c['r2']} | Bottom={c['bottom']} (Depth {c['cup_depth_pct']}%) | Handle Low={c['handle_low']} (Retrace {c['handle_retrace_pct']}%) | Break {c['break_date']} Cl={c['break_close']} Vol={c['vol_surge']}x | Gain={c['gain_pct']}%")
        
    print('\n--- TOP 3 ASCENDING TRIANGLES (2026) ---')
    for t in triangles[:3]:
        print(f"{t['sym']}: Start {t['start_date']} | Ceil={t['ceil']} ({t['touches']} touches) | Rising Lows: {t['low1']} -> {t['low2']} -> {t['low3']} | Break {t['break_date']} Cl={t['break_close']} Vol={t['vol_surge']}x | Gain={t['gain_pct']}%")

if __name__ == '__main__':
    scan_all_classic_patterns()
