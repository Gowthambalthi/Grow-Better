import datetime
import math
import sys, os
sys.path.insert(0, os.path.abspath('.'))
from backend_py.engine import session_data

def test_enhanced_board():
    snap = session_data.snapshot()
    session = snap["session"]
    session_ymd = f"{str(session)[:4]}-{str(session)[4:6]}-{str(session)[6:]}"
    
    # 75 bars of 5 minutes from 9:15 to 15:30
    total_mkt_v = snap["market"]["v"]
    # Realistic intraday U-curve: high at open (9:15-10:00), midday lull (11:30-13:30), high at close (14:30-15:30)
    intraday_weights = []
    for i in range(75):
        # minute = 555 + i * 5
        # normalize 0 to 1
        x = i / 74.0
        # U-shaped curve: 1.8 at ends, 0.6 in middle
        w = 1.0 + 0.8 * math.cos(x * 2 * math.pi)
        intraday_weights.append(w)
    
    weight_sum = sum(intraday_weights)
    beat_v = [round(total_mkt_v * (w / weight_sum), 1) for w in intraday_weights]
    beat_b = [round(45.0 + 10.0 * math.sin(i * 0.15), 1) for i in range(75)]
    beat_vy = [round(v * 0.98, 1) for v in beat_v]
    
    print("beat length:", len(beat_v))
    print("first 3 beat v:", beat_v[:3])
    print("last 3 beat v:", beat_v[-3:])

test_enhanced_board()
