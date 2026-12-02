"""
Test Leg 1 breakouts, Sideways Consolidation Base, and CoCh Reversals.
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
FRICTION_PCT = 0.28

with open(UNIVERSE_FILE, 'r', encoding='utf-8') as f: uni = json.load(f)
symbols = [s['symbol'] for s in uni['stocks']]

with open(INDEX_FILE, 'r', encoding='utf-8') as f: idx_raw = json.load(f)
index_candles = idx_raw.get('candles', [])
index_dict = {c[0]: float(c[4]) for c in index_candles}

idx_closes = [float(c[4]) for c in index_candles]
idx_ema50 = {}
mult = 2.0 / 51.0
val = idx_closes[0]
for i, c in enumerate(index_candles):
    cl = float(c[4])
    val = (cl - val) * mult + val if i > 0 else cl
    idx_ema50[c[0]] = val

stocks = {}
for sym in symbols:
    fp = OHLCV_DIR / f"{sym}.json"
    if not fp.exists(): continue
    try:
        with open(fp, 'r', encoding='utf-8') as f: d = json.load(f)
    except Exception: continue
    c = d.get('candles', [])
    if len(c) >= 210: stocks[sym] = c

def run_study(study_type, retrace_pct=4.0, max_leg=1, require_sideways=False, target_mode='time', max_hold=30):
    trades = []
    
    for sym, candles in stocks.items():
        closes = [float(c[4]) for c in candles]
        highs = [float(c[2]) for c in candles]
        lows = [float(c[3]) for c in candles]
        opens = [float(c[1]) for c in candles]
        vols = [float(c[5]) for c in candles]
        dates = [c[0] for c in candles]
        n = len(candles)
        
        atrs = [0.0] * n
        tr_list = []
        for i in range(1, n):
            tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
            tr_list.append(tr)
            if len(tr_list) == 14: atrs[i] = sum(tr_list) / 14.0
            elif len(tr_list) > 14: atrs[i] = (atrs[i-1] * 13.0 + tr) / 14.0
            
        ema50 = [0.0] * n
        m50 = 2.0 / 51.0
        v50 = closes[0]
        for i, cl in enumerate(closes):
            v50 = (cl - v50) * m50 + v50 if i > 0 else cl
            ema50[i] = v50
            
        ema200 = [0.0] * n
        m200 = 2.0 / 201.0
        v200 = closes[0]
        for i, cl in enumerate(closes):
            v200 = (cl - v200) * m200 + v200 if i > 0 else cl
            ema200[i] = v200
            
        sw = Swing(retrace_threshold_pct=retrace_pct, sideways_threshold=15)
        signals = {}
        
        def on_bos(s, date, close, breakout_level):
            if study_type == 'BOS' and s.trend == 'UP':
                signals[date] = {
                    'level': breakout_level,
                    'stop': s.coc,
                    'leg': s.leg_count,
                    'is_sideways': s.is_sideways,
                }
        def on_rev(s, date, close, reversal_level):
            if study_type == 'COCH' and s.trend == 'UP':
                # Reversal to UP: level was reversal_level (coc of previous downtrend), stop is the swing low that formed before reversal
                signals[date] = {
                    'level': reversal_level,
                    'stop': s.coc, # When switched to UP, coc becomes the lowest low of that turn
                    'leg': 0,
                    'is_sideways': s.is_sideways,
                }
                
        sw.on_breakout = on_bos
        sw.on_reversal = on_rev
        
        for i in range(n):
            sw.identify(dates[i], highs[i], lows[i], closes[i])
            
        busy_until = -1
        for i in range(200, n - 1):
            if i <= busy_until: continue
            dt = dates[i]
            if dt not in signals: continue
            
            sig = signals[dt]
            if study_type == 'BOS' and max_leg and sig['leg'] > max_leg: continue
            if require_sideways and not sig['is_sideways']: continue
            
            cl = closes[i]
            level = sig['level']
            stop_lvl = sig['stop']
            if stop_lvl is None or stop_lvl >= cl: continue
            
            atr = atrs[i]
            if atr <= 0: continue
            if cl > level + 0.8 * atr: continue
            
            rng = highs[i] - lows[i]
            if rng > 0:
                loc = (cl - lows[i]) / rng
                wick = (highs[i] - max(opens[i], cl)) / rng
                if loc < 0.60 or wick > 0.35: continue
                
            if dt in idx_ema50 and dt in index_dict and index_dict[dt] < idx_ema50[dt]: continue
            
            if i >= 60 and dt in index_dict:
                p_dt = dates[i - 60]
                if p_dt in index_dict:
                    s_ret = ((cl / closes[i - 60]) - 1.0) * 100.0
                    i_ret = ((index_dict[dt] / index_dict[p_dt]) - 1.0) * 100.0
                    if s_ret - i_ret < 5.0: continue
                    
            entry = opens[i + 1]
            entry_date = dates[i + 1]
            stop_price = stop_lvl
            if entry <= stop_price: continue
            
            cash_risk = entry - stop_price
            risk_pct = (cash_risk / entry) * 100.0
            if risk_pct < 1.0 or risk_pct > 15.0: continue
            
            exit_p = None
            exit_r = None
            held = 0
            
            end_bar = min(n, i + 1 + max_hold)
            for bar_idx in range(i + 1, end_bar):
                held = bar_idx - (i + 1)
                b_low = lows[bar_idx]
                b_high = highs[bar_idx]
                
                if b_low <= stop_price:
                    exit_p = stop_price
                    exit_r = 'STOP'
                    break
                    
                if target_mode == '2r':
                    if b_high >= entry + 2.0 * cash_risk:
                        exit_p = entry + 2.0 * cash_risk
                        exit_r = 'TARGET'
                        break
                elif target_mode == '3r':
                    if b_high >= entry + 3.0 * cash_risk:
                        exit_p = entry + 3.0 * cash_risk
                        exit_r = 'TARGET'
                        break
                        
            if exit_p is None:
                last_idx = min(n - 1, i + 1 + max_hold)
                exit_p = closes[last_idx]
                exit_r = 'MAX_HOLD'
                held = last_idx - (i + 1)
                
            busy_until = (i + 1) + held
            gross = ((exit_p - entry) / entry) * 100.0
            net = gross - FRICTION_PCT
            r = (entry * (net / 100.0)) / cash_risk
            
            trades.append({
                'r': r,
                'is_is': entry_date < '2025-09-15',
                'reason': exit_r,
                'held': held,
            })
            
    n_t = len(trades)
    if n_t == 0:
        print(f"{study_type} leg<={max_leg} side={require_sideways}: 0 trades")
        return
    wins = [t for t in trades if t['r'] > 0]
    wr = len(wins) / n_t * 100.0
    r_vals = [t['r'] for t in trades]
    net_r = sum(r_vals)
    pos_r = sum(t['r'] for t in wins)
    neg_r = sum(abs(t['r']) for t in trades if t['r'] <= 0)
    pf = pos_r / neg_r if neg_r > 0 else float('inf')
    avg_r = net_r / n_t
    
    is_t = [t for t in trades if t['is_is']]
    oos_t = [t for t in trades if not t['is_is']]
    is_pos = sum(t['r'] for t in is_t if t['r'] > 0)
    is_neg = sum(abs(t['r']) for t in is_t if t['r'] <= 0)
    is_pf = is_pos / is_neg if is_neg > 0 else float('inf')
    
    oos_pos = sum(t['r'] for t in oos_t if t['r'] > 0)
    oos_neg = sum(abs(t['r']) for t in oos_t if t['r'] <= 0)
    oos_pf = oos_pos / oos_neg if oos_neg > 0 else float('inf')
    
    desc = f"{study_type} leg<={max_leg} retrace={retrace_pct}% tgt={target_mode}"
    print(f"{desc:45s} | N: {n_t:3d} ({n_t/150.0:4.2f}/wk) | Win%: {wr:4.1f}% | Net R: {net_r:+6.1f}R | Avg R: {avg_r:+5.3f}R | PF: {pf:4.2f} | IS: {is_pf:4.2f} | OOS: {oos_pf:4.2f}")

print("\n--- BOS vs COCH STUDY ---")
run_study('BOS', retrace_pct=3.0, max_leg=1, target_mode='time')
run_study('BOS', retrace_pct=3.0, max_leg=2, target_mode='time')
run_study('BOS', retrace_pct=3.0, max_leg=3, target_mode='time')
run_study('BOS', retrace_pct=3.0, max_leg=1, target_mode='2r')
run_study('BOS', retrace_pct=3.0, max_leg=2, target_mode='2r')
run_study('BOS', retrace_pct=3.0, max_leg=3, target_mode='2r')
run_study('BOS', retrace_pct=4.0, max_leg=1, target_mode='time')
run_study('BOS', retrace_pct=4.0, max_leg=2, target_mode='time')
run_study('BOS', retrace_pct=4.0, max_leg=1, target_mode='2r')
run_study('COCH', retrace_pct=3.0, max_leg=0, target_mode='time')
run_study('COCH', retrace_pct=4.0, max_leg=0, target_mode='time')
run_study('COCH', retrace_pct=5.0, max_leg=0, target_mode='time')
