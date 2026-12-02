"""
Test Entry Modes and Stop Structuring for SwingTrend Breakouts:
1. Limit entry at SPH (breakout level) vs Next-day Open
2. Stop: 1.5x ATR, 2x ATR, Low of Breakout Bar, vs CoCh
3. Targets: 2R, 2.5R, 3R, 4R, 8%, 10%, Time Exit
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

print(f"Loaded {len(stocks)} stocks.")

def test_combination(entry_mode, stop_mode, target_mode, limit_wait=5, max_hold=30):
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
            coc = sig['coc']
            if coc is None or coc >= cl: continue
            
            atr = atrs[i]
            if atr <= 0: continue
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
                    
            # Determine Entry and Entry Day
            fill_bar = -1
            entry_price = 0.0
            
            if entry_mode == 'open':
                fill_bar = i + 1
                entry_price = opens[fill_bar]
            elif entry_mode == 'limit_sph':
                limit_p = sph
                # Wait up to limit_wait bars for low <= limit_p
                for w in range(1, limit_wait + 1):
                    bar_idx = i + w
                    if bar_idx >= n: break
                    if lows[bar_idx] <= limit_p:
                        fill_bar = bar_idx
                        # Fill at limit_p, or open if opened below limit_p
                        entry_price = min(limit_p, opens[bar_idx])
                        break
            elif entry_mode == 'close':
                fill_bar = i
                entry_price = closes[fill_bar]
                
            if fill_bar == -1 or fill_bar >= n: continue
            
            # Stop determination
            if stop_mode == 'coc':
                stop_price = coc
            elif stop_mode == 'atr_1.5':
                stop_price = entry_price - 1.5 * atr
            elif stop_mode == 'atr_2.0':
                stop_price = entry_price - 2.0 * atr
            elif stop_mode == 'bar_low':
                stop_price = min(lows[i], lows[fill_bar]) * 0.995
            elif stop_mode == 'coc_hybrid':
                # Whichever is tighter: coc or 2*ATR
                stop_price = max(coc, entry_price - 2.0 * atr)
            else:
                stop_price = coc
                
            if entry_price <= stop_price: continue
            cash_risk = entry_price - stop_price
            risk_pct = (cash_risk / entry_price) * 100.0
            if risk_pct < 1.0 or risk_pct > 15.0: continue
            
            # Forward simulation
            exit_p = None
            exit_r = None
            held = 0
            
            end_bar = min(n, fill_bar + max_hold + 1)
            for bar_idx in range(fill_bar + 1, end_bar):
                held = bar_idx - fill_bar
                b_low = lows[bar_idx]
                b_high = highs[bar_idx]
                
                if b_low <= stop_price:
                    exit_p = stop_price
                    exit_r = 'STOP'
                    break
                    
                if target_mode == '2r':
                    if b_high >= entry_price + 2.0 * cash_risk:
                        exit_p = entry_price + 2.0 * cash_risk
                        exit_r = 'TARGET'
                        break
                elif target_mode == '3r':
                    if b_high >= entry_price + 3.0 * cash_risk:
                        exit_p = entry_price + 3.0 * cash_risk
                        exit_r = 'TARGET'
                        break
                elif target_mode == '2r_3r':
                    if b_high >= entry_price + 3.0 * cash_risk:
                        exit_p = entry_price + 3.0 * cash_risk
                        exit_r = 'T2'
                        break
                    elif b_high >= entry_price + 2.0 * cash_risk:
                        exit_p = entry_price + 2.0 * cash_risk
                        exit_r = 'T1'
                        break
                elif target_mode == 'time':
                    pass
                    
            if exit_p is None:
                last_idx = min(n - 1, fill_bar + max_hold)
                exit_p = closes[last_idx]
                exit_r = 'MAX_HOLD'
                held = last_idx - fill_bar
                
            busy_until = fill_bar + held
            gross = ((exit_p - entry_price) / entry_price) * 100.0
            net = gross - FRICTION_PCT
            r = (entry_price * (net / 100.0)) / cash_risk
            
            trades.append({
                'r': r,
                'is_is': dates[fill_bar] < '2025-09-15',
                'reason': exit_r,
                'held': held,
            })
            
    n_t = len(trades)
    if n_t == 0:
        print(f"{entry_mode} + {stop_mode} + {target_mode}: 0 trades")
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
    
    label = f"{entry_mode} | {stop_mode} | {target_mode}"
    print(f"{label:35s} | N: {n_t:3d} ({n_t/150.0:4.2f}/wk) | Win%: {wr:4.1f}% | Net R: {net_r:+6.1f}R | Avg R: {avg_r:+5.3f}R | PF: {pf:4.2f} | IS: {is_pf:4.2f} | OOS: {oos_pf:4.2f}")

combos = [
    ('open', 'coc', 'time'),
    ('open', 'atr_2.0', 'time'),
    ('open', 'atr_2.0', '2r'),
    ('open', 'atr_2.0', '3r'),
    ('open', 'coc_hybrid', '2r_3r'),
    ('open', 'coc_hybrid', 'time'),
    ('limit_sph', 'coc', 'time'),
    ('limit_sph', 'atr_2.0', 'time'),
    ('limit_sph', 'atr_2.0', '2r'),
    ('limit_sph', 'coc_hybrid', '2r'),
    ('limit_sph', 'coc_hybrid', 'time'),
]

print("\n--- RESULTS MATRIX ---")
for e, s, t in combos:
    test_combination(e, s, t)
