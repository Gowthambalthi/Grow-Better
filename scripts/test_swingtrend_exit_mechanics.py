"""
Test Exit Mechanics for SwingTrend BOS Breakouts:
1. CoCh Invalidation (exit when trend reverses / close < coc)
2. Trailing EMA20
3. Fixed targets (2R/3R, 8%/10%)
4. Breakeven at 1R then CoCh trailing
5. Time exit (30 bars)
"""
import sys
import os
import json
import math
from pathlib import Path

sys.path.append(os.path.abspath('.temp/SwingTrend'))
from swingtrend.Swing import Swing

ROOT = Path(__file__).resolve().parent.parent
OHLCV_DIR = ROOT / 'data' / 'ohlcv_3y'
UNIVERSE_FILE = ROOT / 'data' / 'universe_filtered.json'
INDEX_FILE = OHLCV_DIR / 'NIFTYBEES.json'
FRICTION_PCT = 0.28

with open(UNIVERSE_FILE, 'r', encoding='utf-8') as f:
    uni = json.load(f)
symbols = [s['symbol'] for s in uni['stocks']]

with open(INDEX_FILE, 'r', encoding='utf-8') as f:
    idx_raw = json.load(f)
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

# Preload stocks
stocks = {}
for sym in symbols:
    fp = OHLCV_DIR / f"{sym}.json"
    if not fp.exists(): continue
    try:
        with open(fp, 'r', encoding='utf-8') as f: d = json.load(f)
    except Exception: continue
    c = d.get('candles', [])
    if len(c) >= 210:
        stocks[sym] = c

print(f"Loaded {len(stocks)} stocks.")

def test_exits(exit_mode, max_hold=30):
    trades = []
    
    for sym, candles in stocks.items():
        closes = [float(c[4]) for c in candles]
        highs = [float(c[2]) for c in candles]
        lows = [float(c[3]) for c in candles]
        opens = [float(c[1]) for c in candles]
        vols = [float(c[5]) for c in candles]
        dates = [c[0] for c in candles]
        n = len(candles)
        
        # ATR
        atrs = [0.0] * n
        tr_list = []
        for i in range(1, n):
            tr = max(highs[i] - lows[i], abs(highs[i] - closes[i-1]), abs(lows[i] - closes[i-1]))
            tr_list.append(tr)
            if len(tr_list) == 14: atrs[i] = sum(tr_list) / 14.0
            elif len(tr_list) > 14: atrs[i] = (atrs[i-1] * 13.0 + tr) / 14.0
            
        # EMA20, EMA50, EMA200
        ema20 = [0.0] * n
        m20 = 2.0 / 21.0
        v20 = closes[0]
        for i, cl in enumerate(closes):
            v20 = (cl - v20) * m20 + v20 if i > 0 else cl
            ema20[i] = v20
            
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
            
        sw = Swing(retrace_threshold_pct=5.0)
        bos_events = {}
        
        def on_bos(s, date, close, breakout_level):
            if s.trend == 'UP':
                bos_events[date] = {
                    'sph': breakout_level,
                    'coc': s.coc,
                    'leg': s.leg_count,
                }
        sw.on_breakout = on_bos
        
        for i in range(n):
            sw.identify(dates[i], highs[i], lows[i], closes[i])
            
        busy_until = -1
        for i in range(200, n - 1):
            if i <= busy_until: continue
            dt = dates[i]
            if dt not in bos_events: continue
            
            sig = bos_events[dt]
            if sig['leg'] > 3: continue
            
            cl = closes[i]
            sph = sig['sph']
            initial_coc = sig['coc']
            if initial_coc is None or initial_coc >= cl: continue
            
            atr = atrs[i]
            if cl > sph + 0.8 * atr: continue
            
            rng = highs[i] - lows[i]
            if rng > 0:
                loc = (cl - lows[i]) / rng
                wick = (highs[i] - max(opens[i], cl)) / rng
                if loc < 0.60 or wick > 0.35: continue
                
            if not (cl > ema50[i] and ema50[i] > ema200[i]): continue
            if dt in idx_ema50 and dt in index_dict and index_dict[dt] < idx_ema50[dt]: continue
            
            if i >= 60 and dt in index_dict:
                p_dt = dates[i - 60]
                if p_dt in index_dict:
                    s_ret = ((cl / closes[i - 60]) - 1.0) * 100.0
                    i_ret = ((index_dict[dt] / index_dict[p_dt]) - 1.0) * 100.0
                    if s_ret - i_ret < 10.0: continue
                    
            entry = opens[i + 1]
            entry_date = dates[i + 1]
            initial_stop = initial_coc
            if entry <= initial_stop: continue
            
            cash_risk = entry - initial_stop
            risk_pct = (cash_risk / entry) * 100.0
            if risk_pct < 1.5 or risk_pct > 15.0: continue
            
            # Now simulate forward
            exit_p = None
            exit_r = None
            held = 0
            
            # Active tracking swing instance from entry forward
            trail_stop = initial_stop
            be_active = False
            
            end_bar = min(n, i + 1 + max_hold)
            for bar_idx in range(i + 1, end_bar):
                held = bar_idx - (i + 1)
                b_low = lows[bar_idx]
                b_high = highs[bar_idx]
                b_close = closes[bar_idx]
                b_date = dates[bar_idx]
                
                # Check stop
                if b_low <= trail_stop:
                    exit_p = trail_stop
                    exit_r = 'STOP'
                    break
                    
                if exit_mode == 'target_2r_3r':
                    if b_high >= entry + 3.0 * cash_risk:
                        exit_p = entry + 3.0 * cash_risk
                        exit_r = 'TARGET2'
                        break
                    elif b_high >= entry + 2.0 * cash_risk:
                        exit_p = entry + 2.0 * cash_risk
                        exit_r = 'TARGET1'
                        break
                        
                elif exit_mode == 'target_8pct_12pct':
                    if b_high >= entry * 1.12:
                        exit_p = entry * 1.12
                        exit_r = 'TARGET2'
                        break
                    elif b_high >= entry * 1.08:
                        exit_p = entry * 1.08
                        exit_r = 'TARGET1'
                        break
                        
                elif exit_mode == 'be_then_trail_ema20':
                    # If high reached +1R, move stop to breakeven + buffer
                    if b_high >= entry + 1.0 * cash_risk:
                        trail_stop = max(trail_stop, entry * 1.002)
                        be_active = True
                    # Trail below EMA20 after day 5
                    if be_active and held >= 5:
                        trail_stop = max(trail_stop, ema20[bar_idx] * 0.995)
                        
                elif exit_mode == 'trail_ema20':
                    if held >= 3:
                        trail_stop = max(trail_stop, ema20[bar_idx] * 0.995)
                        
                elif exit_mode == 'time_exit':
                    # No target, only stop and time exit
                    pass
                    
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
        print(f"{exit_mode}: 0 trades")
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
    
    print(f"{exit_mode.padEnd(25) if hasattr(str, 'padEnd') else exit_mode:25s} | Trades: {n_t:3d} ({n_t/150.0:.2f}/wk) | Win%: {wr:4.1f}% | Net R: {net_r:+6.1f}R | Avg R: {avg_r:+5.3f}R | PF: {pf:4.2f} | IS PF: {is_pf:4.2f} | OOS PF: {oos_pf:4.2f}")

modes = [
    'target_2r_3r',
    'target_8pct_12pct',
    'be_then_trail_ema20',
    'trail_ema20',
    'time_exit',
]

for m in modes:
    test_exits(m)
