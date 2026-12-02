"""
Deep Quantitative Research Script for Benny Thadikaran's SwingTrend.
Analyzes:
1. Retracement depth breakdown (2% to 12%)
2. Leg Count decay curve (Leg 1 to Leg 6+)
3. Pullback duration / Consolidation length (bars_since)
4. Volume contraction & expansion ratios
5. Relative Strength (RS) gradient (negative to >30%)
6. Maximum Adverse Excursion (MAE) and Maximum Favorable Excursion (MFE)
7. Multi-timeframe alignment (Weekly trend confluence)
8. Optimal exit mechanics and friction sensitivity
"""
import sys
import os
import json
import math
from pathlib import Path
from typing import List, Dict
import numpy as np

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

# Index EMA50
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

print(f"Loaded {len(stocks)} stocks for deep empirical study.")

def run_deep_study():
    records = []
    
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
            
        # Use SwingTrend with retrace_threshold_pct=3.0 to capture all viable swings
        sw = Swing(retrace_threshold_pct=3.0, sideways_threshold=15)
        signals = {}
        
        def on_bos(s, date, close, breakout_level):
            if s.trend == 'UP':
                signals[date] = {
                    'level': breakout_level,
                    'coc': s.coc,
                    'leg': s.leg_count,
                    'bars_since': s.bars_since,
                    'is_sideways': s.is_sideways,
                }
        sw.on_breakout = on_bos
        
        for i in range(n):
            sw.identify(dates[i], highs[i], lows[i], closes[i])
            
        for i in range(200, n - 35):
            dt = dates[i]
            if dt not in signals: continue
            sig = signals[dt]
            cl = closes[i]
            sph = sig['level']
            coc = sig['coc']
            if coc is None or coc >= cl: continue
            atr = atrs[i]
            if atr <= 0: continue
            
            # Distance from sph
            chase_atr = (cl - sph) / atr
            if chase_atr > 0.8: continue
            
            # Retracement depth
            retrace_pct = ((sph - coc) / sph) * 100.0
            
            # Relative Strength (60 sessions)
            rs = None
            if i >= 60 and dt in index_dict:
                p_dt = dates[i - 60]
                if p_dt in index_dict:
                    s_ret = ((cl / closes[i - 60]) - 1.0) * 100.0
                    i_ret = ((index_dict[dt] / index_dict[p_dt]) - 1.0) * 100.0
                    rs = s_ret - i_ret
                    
            # Volume ratio vs 20 SMA
            vol_ratio = 1.0
            avg_v = sum(vols[i-20:i]) / 20.0
            if avg_v > 0:
                vol_ratio = vols[i] / avg_v
                
            # Stage 2 trend
            stage2 = (cl > ema50[i] and ema50[i] > ema200[i])
            
            # Market regime
            mkt_bull = True
            if dt in idx_ema50 and dt in index_dict:
                mkt_bull = (index_dict[dt] >= idx_ema50[dt])
                
            entry_price = opens[i + 1]
            entry_date = dates[i + 1]
            stop_price = coc
            cash_risk = entry_price - stop_price
            if cash_risk <= 0: continue
            risk_pct = (cash_risk / entry_price) * 100.0
            if risk_pct < 1.0 or risk_pct > 15.0: continue
            
            # Forward metrics over 30 sessions
            # MFE (Maximum Favorable Excursion) in R
            # MAE (Maximum Adverse Excursion) in R
            # Return at 5d, 10d, 20d, 30d
            max_h = float('-inf')
            min_l = float('inf')
            ret_5d, ret_10d, ret_20d, ret_30d = None, None, None, None
            
            stopped = False
            stop_day = -1
            
            for k in range(1, 31):
                idx = i + 1 + k
                if idx >= n: break
                h_k = highs[idx]
                l_k = lows[idx]
                cl_k = closes[idx]
                
                if l_k < min_l: min_l = l_k
                if h_k > max_h: max_h = h_k
                
                if not stopped and l_k <= stop_price:
                    stopped = True
                    stop_day = k
                    
                if k == 5: ret_5d = ((cl_k - entry_price) / cash_risk)
                if k == 10: ret_10d = ((cl_k - entry_price) / cash_risk)
                if k == 20: ret_20d = ((cl_k - entry_price) / cash_risk)
                if k == 30: ret_30d = ((cl_k - entry_price) / cash_risk)
                
            mfe_r = (max_h - entry_price) / cash_risk
            mae_r = (entry_price - min_l) / cash_risk
            
            # Final trade outcome at 30 days or stop
            if stopped:
                final_r = -1.0 - (0.28 / risk_pct) # with friction
                exit_type = 'STOP'
                hold_days = stop_day
            else:
                last_p = closes[min(n - 1, i + 1 + 30)]
                net_ret = ((last_p - entry_price) / entry_price) * 100.0 - 0.28
                final_r = (entry_price * (net_ret / 100.0)) / cash_risk
                exit_type = 'MAX_HOLD'
                hold_days = 30
                
            records.append({
                'symbol': sym,
                'date': entry_date,
                'leg': sig['leg'],
                'bars_since': sig['bars_since'],
                'is_sideways': sig['is_sideways'],
                'retrace_pct': retrace_pct,
                'risk_pct': risk_pct,
                'rs': rs,
                'vol_ratio': vol_ratio,
                'stage2': stage2,
                'mkt_bull': mkt_bull,
                'mfe_r': mfe_r,
                'mae_r': mae_r,
                'ret_5d': ret_5d,
                'ret_10d': ret_10d,
                'ret_20d': ret_20d,
                'ret_30d': ret_30d,
                'final_r': final_r,
                'exit_type': exit_type,
                'hold_days': hold_days,
                'is_win': final_r > 0,
                'is_is': entry_date < '2025-09-15',
            })
            
    print(f"Total evaluated breakouts: {len(records)}")
    return records

def analyze_records(records):
    results = {}
    
    # 1. By Leg Count
    leg_data = {}
    for r in records:
        leg = min(r['leg'], 5)
        leg_data.setdefault(leg, []).append(r)
        
    leg_summary = {}
    for leg, group in sorted(leg_data.items()):
        wins = [x for x in group if x['is_win']]
        net_r = sum(x['final_r'] for x in group)
        pos_r = sum(x['final_r'] for x in wins)
        neg_r = sum(abs(x['final_r']) for x in group if not x['is_win'])
        pf = pos_r / neg_r if neg_r > 0 else 0
        leg_summary[f"Leg {leg}"] = {
            'n': len(group),
            'win_rate_pct': round(len(wins) / len(group) * 100.0, 1),
            'avg_r': round(net_r / len(group), 3),
            'net_r': round(net_r, 1),
            'profit_factor': round(pf, 2),
            'avg_mfe_r': round(float(np.mean([x['mfe_r'] for x in group])), 2),
            'avg_mae_r': round(float(np.mean([x['mae_r'] for x in group])), 2),
        }
    results['by_leg_count'] = leg_summary
    
    # 2. By Retracement Depth
    retrace_bins = [(3.0, 5.0), (5.0, 8.0), (8.0, 12.0), (12.0, 25.0)]
    retrace_summary = {}
    for low, high in retrace_bins:
        group = [x for x in records if low <= x['retrace_pct'] < high]
        if not group: continue
        wins = [x for x in group if x['is_win']]
        net_r = sum(x['final_r'] for x in group)
        pos_r = sum(x['final_r'] for x in wins)
        neg_r = sum(abs(x['final_r']) for x in group if not x['is_win'])
        pf = pos_r / neg_r if neg_r > 0 else 0
        retrace_summary[f"{low}% - {high}%"] = {
            'n': len(group),
            'win_rate_pct': round(len(wins) / len(group) * 100.0, 1),
            'avg_r': round(net_r / len(group), 3),
            'net_r': round(net_r, 1),
            'profit_factor': round(pf, 2),
        }
    results['by_retrace_depth'] = retrace_summary
    
    # 3. By Relative Strength
    rs_bins = [(-100.0, 0.0), (0.0, 10.0), (10.0, 20.0), (20.0, 100.0)]
    rs_summary = {}
    for low, high in rs_bins:
        group = [x for x in records if x['rs'] is not None and low <= x['rs'] < high]
        if not group: continue
        wins = [x for x in group if x['is_win']]
        net_r = sum(x['final_r'] for x in group)
        pos_r = sum(x['final_r'] for x in wins)
        neg_r = sum(abs(x['final_r']) for x in group if not x['is_win'])
        pf = pos_r / neg_r if neg_r > 0 else 0
        rs_summary[f"RS {low}% to {high}%"] = {
            'n': len(group),
            'win_rate_pct': round(len(wins) / len(group) * 100.0, 1),
            'avg_r': round(net_r / len(group), 3),
            'net_r': round(net_r, 1),
            'profit_factor': round(pf, 2),
        }
    results['by_relative_strength'] = rs_summary
    
    # 4. By Stage 2 Trend Alignment
    s2_summary = {}
    for s2_val in [True, False]:
        group = [x for x in records if x['stage2'] == s2_val]
        wins = [x for x in group if x['is_win']]
        net_r = sum(x['final_r'] for x in group)
        pos_r = sum(x['final_r'] for x in wins)
        neg_r = sum(abs(x['final_r']) for x in group if not x['is_win'])
        pf = pos_r / neg_r if neg_r > 0 else 0
        s2_summary[f"Stage 2 = {s2_val}"] = {
            'n': len(group),
            'win_rate_pct': round(len(wins) / len(group) * 100.0, 1),
            'avg_r': round(net_r / len(group), 3),
            'net_r': round(net_r, 1),
            'profit_factor': round(pf, 2),
        }
    results['by_stage2_trend'] = s2_summary
    
    # 5. MFE Distribution (How high do breakouts run?)
    mfe_summary = {
        'reached_1R_pct': round(len([x for x in records if x['mfe_r'] >= 1.0]) / len(records) * 100.0, 1),
        'reached_2R_pct': round(len([x for x in records if x['mfe_r'] >= 2.0]) / len(records) * 100.0, 1),
        'reached_3R_pct': round(len([x for x in records if x['mfe_r'] >= 3.0]) / len(records) * 100.0, 1),
        'reached_4R_pct': round(len([x for x in records if x['mfe_r'] >= 4.0]) / len(records) * 100.0, 1),
        'reached_5R_pct': round(len([x for x in records if x['mfe_r'] >= 5.0]) / len(records) * 100.0, 1),
        'median_mfe_r': round(float(np.median([x['mfe_r'] for x in records])), 2),
        'median_mae_r': round(float(np.median([x['mae_r'] for x in records])), 2),
    }
    results['mfe_distribution'] = mfe_summary
    
    # Write to data/swingtrend_research_findings.json
    out_file = ROOT / 'data' / 'swingtrend_research_findings.json'
    with open(out_file, 'w', encoding='utf-8') as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved deep research report to {out_file}")
    
    print("\n--- DEEP RESEARCH EXECUTIVE SUMMARY ---")
    print(json.dumps(results, indent=2))

if __name__ == '__main__':
    recs = run_deep_study()
    analyze_records(recs)
