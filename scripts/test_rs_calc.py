import os
import json
import glob

def test_rs_calc():
    files = glob.glob('data/ohlcv/*.json')
    print("Found OHLCV files:", len(files))
    
    scores = []
    for f in files[:200]:
        try:
            with open(f, 'r') as fp:
                d = json.load(fp)
                candles = d.get('candles', [])
                if len(candles) >= 63:
                    sym = d.get('symbol', os.path.basename(f).replace('.json', ''))
                    p_now = candles[-1][4]
                    p_3m = candles[-63][4]
                    p_6m = candles[-126][4] if len(candles) >= 126 else p_3m
                    p_12m = candles[0][4]
                    
                    r_3m = (p_now - p_3m) / p_3m
                    r_6m = (p_now - p_6m) / p_6m
                    r_12m = (p_now - p_12m) / p_12m
                    score = 2 * r_3m + r_6m + r_12m
                    scores.append((sym, p_now, score, r_3m))
        except Exception:
            pass
            
    scores.sort(key=lambda x: x[2], reverse=True)
    print(f"Computed scores for {len(scores)} stocks.")
    print("Top 10 RS Leaders:")
    for i, s in enumerate(scores[:10]):
        print(f"  {i+1}. {s[0]}: Price ₹{s[1]:.2f}, Score {s[2]:.2f}, 3M Return {s[3]*100:.1f}%")

test_rs_calc()
