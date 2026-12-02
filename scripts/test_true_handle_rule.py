import json
import numpy as np

def test_true_handle(sym, date_str):
    with open(f"data/ohlcv_3y/{sym}.json") as fp:
        candles = json.load(fp)['candles']
    dates = [c[0][:10] for c in candles]
    if date_str not in dates: return 'NOT_FOUND'
    idx = dates.index(date_str)
    
    highs = np.array([c[2] for c in candles[:idx+1]])
    lows = np.array([c[3] for c in candles[:idx+1]])
    closes = np.array([c[4] for c in candles[:idx+1]])
    vols = np.array([c[5] for c in candles[:idx+1]])
    n = len(closes)
    
    # Check if there is ANY true handle:
    # 1. Cup duration 35 to 120 bars
    # 2. Left rim lr, Cup bottom cup_bot, Right rim rr
    # 3. Right rim must be a confirmed peak >= 5 bars ago: (n - 1) - r_idx >= 5
    # 4. Handle: between r_idx+1 and n-2, price MUST pull back (h_bot <= rr * 0.980) AND stay below rim (max(closes) <= rr)
    
    found = None
    for clen in [35, 45, 55, 65, 75, 90, 110]:
        for hlen in range(5, 21, 2):
            tot = clen + hlen
            if n < tot + 30: continue
            cs = n - 1 - tot
            ce = n - 1 - hlen
            
            lr = np.max(highs[cs : cs + 18])
            l_idx = cs + int(np.argmax(highs[cs : cs + 18]))
            
            # Find the true right rim peak
            rr = np.max(highs[max(cs + 30, ce - 8) : ce + 1])
            r_idx = max(cs + 30, ce - 8) + int(np.argmax(highs[max(cs + 30, ce - 8) : ce + 1]))
            
            rim_dist = r_idx - l_idx
            if rim_dist < 30 or rim_dist > 120: continue
            if abs(rr - lr) / lr > 0.030: continue
            rim = max(lr, rr)
            
            cup_bot = np.min(lows[l_idx : r_idx + 1])
            bot_idx = l_idx + int(np.argmin(lows[l_idx : r_idx + 1]))
            cup_depth = (rim - cup_bot) / rim
            if cup_depth < 0.12 or cup_depth > 0.35: continue
            
            actual_handle_len = (n - 1) - r_idx
            if actual_handle_len < 5 or actual_handle_len > 20: continue
            
            # HANDLE INTEGRITY GATES:
            # A. Right rim must be a confirmed swing high:
            if r_idx < 2 or highs[r_idx] < highs[r_idx-1] or highs[r_idx] < highs[r_idx-2]:
                continue
                
            # B. Real pullback in handle (at least 2% below right rim):
            h_bot = np.min(lows[r_idx + 1 : n - 1])
            handle_pullback = (rr - h_bot) / rr
            if handle_pullback < 0.020 or handle_pullback > 0.12:
                continue
                
            # C. Handle must remain below rim (every candle closes below rim):
            if np.max(closes[r_idx + 1 : n - 1]) > rr * 1.002:
                continue
                
            # D. Handle ratio:
            handle_ratio = handle_pullback / cup_depth
            if handle_ratio > 0.35:
                continue
                
            # E. Upper half gate:
            if h_bot < cup_bot + 0.50 * (rim - cup_bot):
                continue
                
            # F. Volume Dry-Up:
            if np.mean(vols[r_idx : n - 1]) > np.mean(vols[cs : r_idx]) * 0.95:
                continue
                
            # Breakout on bar n-1:
            if closes[-1] > rim and closes[-2] <= rim * 1.008:
                return f"VALID CUP & HANDLE (handle_len={actual_handle_len}, pullback={handle_pullback*100:.1f}%)"
                
    return "NO_HANDLE (Straight run-up / No handle consolidation below rim)"

targets = [
    ("ASTRAZEN", "2025-11-03"),
    ("WELSPUNLIV", "2025-11-28"),
    ("MASTEK", "2024-08-21"),
    ("JYOTICNC", "2026-08-03"),
    ("CHENNPETRO", "2025-10-06"),
    ("KROSS", "2026-02-16")
]

for sym, dt in targets:
    res = test_true_handle(sym, dt)
    print(f"{sym:12} on {dt}: {res}")
