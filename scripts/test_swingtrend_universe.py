"""
Test SwingTrend across the NSE Universe.
Examines Break of Structure (BOS) breakouts and Change of Character (CoCh) reversals.
"""
import sys
import os
import json
from pathlib import Path

# Add SwingTrend to path
sys.path.append(os.path.abspath('.temp/SwingTrend'))
from swingtrend.Swing import Swing

ROOT = Path(__file__).resolve().parent.parent
OHLCV_DIR = ROOT / 'data' / 'ohlcv_3y'
UNIVERSE_FILE = ROOT / 'data' / 'universe_filtered.json'

with open(UNIVERSE_FILE, 'r', encoding='utf-8') as f:
    uni = json.load(f)
symbols = [s['symbol'] for s in uni['stocks']]

print(f"Loaded {len(symbols)} symbols from universe_filtered.json")

# Let's test various retrace_threshold_pct: 3.0, 5.0, 8.0
for retrace_pct in [3.0, 5.0, 8.0]:
    total_symbols = 0
    total_bos_up = 0
    total_coch_up = 0
    leg_distribution = {}
    
    for sym in symbols:
        file_path = OHLCV_DIR / f"{sym}.json"
        if not file_path.exists():
            continue
        with open(file_path, 'r', encoding='utf-8') as f:
            try:
                data = json.load(f)
            except Exception:
                continue
        candles = data.get('candles', [])
        if len(candles) < 210:
            continue
        total_symbols += 1
        
        sw = Swing(retrace_threshold_pct=retrace_pct)
        bos_events = []
        coch_events = []
        
        def on_bos(s, date, close, breakout_level):
            if s.trend == 'UP':
                bos_events.append((date, close, breakout_level, s.coc, s.leg_count))
                leg_distribution[s.leg_count] = leg_distribution.get(s.leg_count, 0) + 1
                
        def on_rev(s, date, close, reversal_level):
            if s.trend == 'UP':
                coch_events.append((date, close, reversal_level, s.coc))
                
        sw.on_breakout = on_bos
        sw.on_reversal = on_rev
        
        for c in candles:
            # c: [date, open, high, low, close, volume]
            dt = c[0]
            h, l, cl = float(c[2]), float(c[3]), float(c[4])
            sw.identify(dt, h, l, cl)
            
        total_bos_up += len(bos_events)
        total_coch_up += len(coch_events)
        
    print(f"\n--- Retrace Threshold: {retrace_pct}% ({total_symbols} stocks) ---")
    print(f"Total BOS (Uptrend Breakouts): {total_bos_up} ({total_bos_up / total_symbols:.1f} per stock over ~3y)")
    print(f"Total CoCh (Reversals to UP):  {total_coch_up} ({total_coch_up / total_symbols:.1f} per stock over ~3y)")
    print(f"BOS Leg Distribution: {dict(sorted(leg_distribution.items()))}")
