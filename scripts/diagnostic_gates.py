"""
Gate Ablation & Diagnostic Study for SwingTrend on CODEX.
Examines where signals are dropped and tests stop/target mechanics.
"""
import sys
import os
import json
from pathlib import Path

sys.path.append(os.path.abspath('.temp/SwingTrend'))
from swingtrend.Swing import Swing

ROOT = Path(__file__).resolve().parent.parent
OHLCV_DIR = ROOT / 'data' / 'ohlcv_3y'
UNIVERSE_FILE = ROOT / 'data' / 'universe_filtered.json'
INDEX_FILE = OHLCV_DIR / 'NIFTYBEES.json'

with open(UNIVERSE_FILE, 'r', encoding='utf-8') as f:
    uni = json.load(f)
symbols = [s['symbol'] for s in uni['stocks']]

with open(INDEX_FILE, 'r', encoding='utf-8') as f:
    idx_raw = json.load(f)
index_candles = idx_raw.get('candles', [])
index_dict = {c[0]: float(c[4]) for c in index_candles}

gate_counts = {
    'total_bos': 0,
    'passed_leg': 0,
    'passed_coc': 0,
    'passed_buy_pocket': 0,
    'passed_candle_shape': 0,
    'passed_stage2': 0,
    'passed_index': 0,
    'passed_rs': 0,
    'passed_vol': 0,
    'passed_risk_clamp': 0,
}

retrace_pct = 5.0
max_leg = 3
min_rs = 10.0
max_chase_atr = 0.8
max_risk_pct = 15.0

# Calculate index EMA50
idx_closes = [float(c[4]) for c in index_candles]
idx_ema50 = {}
mult = 2.0 / 51.0
val = idx_closes[0]
for i, c in enumerate(index_candles):
    cl = float(c[4])
    val = (cl - val) * mult + val if i > 0 else cl
    idx_ema50[c[0]] = val

for sym in symbols:
    fp = OHLCV_DIR / f"{sym}.json"
    if not fp.exists():
        continue
    try:
        with open(fp, 'r', encoding='utf-8') as f:
            d = json.load(f)
    except Exception:
        continue
    candles = d.get('candles', [])
    if len(candles) < 210:
        continue
        
    closes = [float(c[4]) for c in candles]
    highs = [float(c[2]) for c in candles]
    lows = [float(c[3]) for c in candles]
    opens = [float(c[1]) for c in candles]
    vols = [float(c[5]) for c in candles]
    dates = [c[0] for c in candles]
    
    # ATR
    atrs = [0.0] * len(candles)
    tr_list = []
    for i in range(1, len(candles)):
        h, l, pc = highs[i], lows[i], closes[i-1]
        tr = max(h - l, abs(h - pc), abs(l - pc))
        tr_list.append(tr)
        if len(tr_list) == 14:
            atrs[i] = sum(tr_list) / 14.0
        elif len(tr_list) > 14:
            atrs[i] = (atrs[i-1] * 13.0 + tr) / 14.0
            
    # EMAs
    ema50 = [0.0] * len(closes)
    m50 = 2.0 / 51.0
    v50 = closes[0]
    for i, cl in enumerate(closes):
        v50 = (cl - v50) * m50 + v50 if i > 0 else cl
        ema50[i] = v50
        
    ema200 = [0.0] * len(closes)
    m200 = 2.0 / 201.0
    v200 = closes[0]
    for i, cl in enumerate(closes):
        v200 = (cl - v200) * m200 + v200 if i > 0 else cl
        ema200[i] = v200
        
    sw = Swing(retrace_threshold_pct=retrace_pct)
    signals = {}
    
    def on_bos(s, date, close, breakout_level):
        if s.trend == 'UP':
            signals[date] = {
                'sph': breakout_level,
                'coc': s.coc,
                'leg': s.leg_count,
            }
    sw.on_breakout = on_bos
    
    for i in range(len(candles)):
        sw.identify(dates[i], highs[i], lows[i], closes[i])
        
    for i in range(200, len(candles) - 1):
        dt = dates[i]
        if dt not in signals:
            continue
        gate_counts['total_bos'] += 1
        
        sig = signals[dt]
        if max_leg and sig['leg'] > max_leg:
            continue
        gate_counts['passed_leg'] += 1
        
        cl = closes[i]
        sph = sig['sph']
        coc = sig['coc']
        if coc is None or coc >= cl:
            continue
        gate_counts['passed_coc'] += 1
        
        atr = atrs[i]
        if cl > sph + max_chase_atr * atr:
            continue
        gate_counts['passed_buy_pocket'] += 1
        
        rng = highs[i] - lows[i]
        if rng > 0:
            loc = (cl - lows[i]) / rng
            wick = (highs[i] - max(opens[i], cl)) / rng
            if loc < 0.60 or wick > 0.35:
                continue
        gate_counts['passed_candle_shape'] += 1
        
        if not (cl > ema50[i] and ema50[i] > ema200[i]):
            continue
        gate_counts['passed_stage2'] += 1
        
        if dt in idx_ema50 and dt in index_dict:
            if index_dict[dt] < idx_ema50[dt]:
                continue
        gate_counts['passed_index'] += 1
        
        if min_rs > 0 and i >= 60 and dt in index_dict:
            p_dt = dates[i - 60]
            if p_dt in index_dict:
                s_ret = ((cl / closes[i - 60]) - 1.0) * 100.0
                i_ret = ((index_dict[dt] / index_dict[p_dt]) - 1.0) * 100.0
                if s_ret - i_ret < min_rs:
                    continue
        gate_counts['passed_rs'] += 1
        
        avg_v = sum(vols[i-20:i]) / 20.0
        if avg_v > 0 and vols[i] < 1.2 * avg_v:
            continue
        gate_counts['passed_vol'] += 1
        
        entry = opens[i + 1]
        risk_pct = ((entry - coc) / entry) * 100.0
        if risk_pct < 1.5 or risk_pct > max_risk_pct:
            continue
        gate_counts['passed_risk_clamp'] += 1

print("GATE FUNNEL (without busy_until blocking):")
for k, v in gate_counts.items():
    print(f"  {k:20s}: {v}")
