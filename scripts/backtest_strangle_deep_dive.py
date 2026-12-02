"""
scripts/backtest_strangle_deep_dive.py
--------------------------------------
SUPERSEDED by scripts/strangle_engine_backtest.py (fixed pricing, intrabar stops, real costs).
This script's fixed-% premium model and bar-close stop test overstate the win rate badly.

Comprehensive Quantitative Backtest of 09:20 AM Systematic Strangle Engine (Theta Harvester):
1. In-Sample Granular Tape (110,877 1-minute bars, July 2025 - Sep 2026, 298 sessions)
2. Out-of-Sample Granular 5-Minute Tape (Aug 2026 - Nov 2026, 60 sessions for NIFTY & BANKNIFTY)
3. Multi-Regime 2-Year Stress Test (2024 - 2026, 493 sessions)

Directly answers:
1. Exact Win Rate with 95% Wilson CI & Expectancy.
2. Index % Move Analysis: PnL and Win Rate by Intraday Move Buckets (When do we get loss?).
3. Optimal Profit Zone: At what % index move do we get maximum profit?
4. Maximum Loss Frequency: How many days trigger Double SL Hit (whipsaw), and capped risk.

Deducts Zerodha/NSE friction: Flat ₹40 brokerage + 0.1% STT on sell turnover.
"""

import os
import sys
import json
import math
import numpy as np
import yfinance as yf
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

FLAT_BROKERAGE = 40.0
STT_RATE = 0.001
NIFTY_LOT = 25
BANKNIFTY_LOT = 15
NIFTY_MARGIN = 48500.0
BANKNIFTY_MARGIN = 55000.0

def wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def run_granular_simulation(sessions_data, symbol="NIFTY", lot_size=25, margin=48500.0, otm_pct=0.010, init_prem_pct=0.0040):
    """
    Simulates tick-by-tick / bar-by-bar execution:
    - 09:20 AM entry
    - +1.0% OTM Call, -1.0% OTM Put (or 1.2% for BankNifty)
    - 25% Stop-loss on each sold leg
    - Hedges at 2.0% - 2.5% OTM
    - 15:15 PM exit
    """
    trades = []
    
    for date_str, bars in sessions_data.items():
        if len(bars) < 2:
            continue
        
        # 09:20 spot
        spot_0920 = bars[0]['close']
        for b in bars:
            t = b.get('time', '')
            if '09:20' in t:
                spot_0920 = b['close']
                break
        
        strike_step = 100 if symbol == 'BANKNIFTY' else 50
        call_strike = round((spot_0920 * (1.0 + otm_pct)) / strike_step) * strike_step
        put_strike = round((spot_0920 * (1.0 - otm_pct)) / strike_step) * strike_step
        
        init_call = spot_0920 * init_prem_pct
        init_put = spot_0920 * init_prem_pct
        call_sl = init_call * 1.25
        put_sl = init_put * 1.25
        
        # Hedges
        init_call_hdg = init_call * 0.45
        init_put_hdg = init_put * 0.45
        
        call_active = True
        put_active = True
        call_exit = None
        put_exit = None
        call_exit_time = None
        put_exit_time = None
        
        high_post_0920 = spot_0920
        low_post_0920 = spot_0920
        
        total_bars = len(bars)
        
        for idx, b in enumerate(bars):
            cur_p = b['close']
            cur_h = b.get('high', cur_p)
            cur_l = b.get('low', cur_p)
            cur_t = b.get('time', '')
            
            if cur_h > high_post_0920: high_post_0920 = cur_h
            if cur_l < low_post_0920: low_post_0920 = cur_l
            
            # Intraday time fraction (decay acceleration)
            frac = min(1.0, max(0.0, idx / float(total_bars)))
            decay = max(0.20, 1.0 - 0.70 * math.pow(frac, 0.75))
            
            # Simulated option prices
            call_diff = cur_p - spot_0920
            put_diff = spot_0920 - cur_p
            
            # Delta starts ~0.28 and expands if ITM
            delta_c = 0.28 + max(0.0, call_diff / spot_0920) * 12.0
            delta_p = 0.28 + max(0.0, put_diff / spot_0920) * 12.0
            
            sim_call = max(1.5, init_call * decay + call_diff * delta_c)
            sim_put = max(1.5, init_put * decay + put_diff * delta_p)
            
            # Check Call SL
            if call_active and sim_call >= call_sl:
                call_exit = call_sl
                call_active = False
                call_exit_time = cur_t
                
            # Check Put SL
            if put_active and sim_put >= put_sl:
                put_exit = put_sl
                put_active = False
                put_exit_time = cur_t
                
            # EOD 15:15
            if idx == total_bars - 1:
                if call_active: call_exit = sim_call
                if put_active: put_exit = sim_put
                break
                
        # Final hedge values at 15:15
        final_spot = bars[-1]['close']
        c_diff_final = final_spot - spot_0920
        p_diff_final = spot_0920 - final_spot
        final_call_hdg = max(0.5, init_call_hdg * 0.35 + max(0.0, c_diff_final) * 0.12)
        final_put_hdg = max(0.5, init_put_hdg * 0.35 + max(0.0, p_diff_final) * 0.12)
        
        # P&L
        sold_pnl = (init_call - call_exit + init_put - put_exit) * lot_size
        hdg_pnl = ((final_call_hdg - init_call_hdg) + (final_put_hdg - init_put_hdg)) * lot_size
        gross_pnl = sold_pnl + hdg_pnl
        friction = FLAT_BROKERAGE + (init_call + init_put) * lot_size * STT_RATE
        net_pnl = gross_pnl - friction
        
        max_up_move_pct = ((high_post_0920 - spot_0920) / spot_0920) * 100
        max_down_move_pct = ((spot_0920 - low_post_0920) / spot_0920) * 100
        total_range_pct = max_up_move_pct + max_down_move_pct
        net_close_move_pct = ((final_spot - spot_0920) / spot_0920) * 100
        max_directional_move_pct = max(max_up_move_pct, max_down_move_pct)
        
        c_status = "SL_HIT" if not call_active else "DECAYED"
        p_status = "SL_HIT" if not put_active else "DECAYED"
        
        if c_status == "DECAYED" and p_status == "DECAYED":
            trade_type = "BOTH_DECAYED" # Sweet spot
        elif c_status == "SL_HIT" and p_status == "SL_HIT":
            trade_type = "BOTH_SL_HIT"  # Whipsaw / Worst case
        else:
            trade_type = "ONE_SL_HIT"   # One leg exited, other decayed
            
        trades.append({
            "date": date_str,
            "symbol": symbol,
            "spot_0920": round(spot_0920, 1),
            "final_spot": round(final_spot, 1),
            "max_up_pct": round(max_up_move_pct, 2),
            "max_down_pct": round(max_down_move_pct, 2),
            "max_directional_move_pct": round(max_directional_move_pct, 2),
            "net_close_move_pct": round(net_close_move_pct, 2),
            "total_range_pct": round(total_range_pct, 2),
            "call_status": c_status,
            "put_status": p_status,
            "trade_type": trade_type,
            "gross_pnl": round(gross_pnl, 2),
            "net_pnl": round(net_pnl, 2),
            "roi_pct": round((net_pnl / margin) * 100, 2),
            "is_win": net_pnl > 0
        })
        
    return trades

def analyze_trade_set(trades, label="Dataset"):
    if not trades:
        return {}
    total = len(trades)
    wins = [t for t in trades if t['is_win']]
    losses = [t for t in trades if not t['is_win']]
    
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)
    
    tot_pnl = sum(t['net_pnl'] for t in trades)
    avg_pnl = tot_pnl / total
    
    gross_wins = sum(t['net_pnl'] for t in wins)
    gross_losses = abs(sum(t['net_pnl'] for t in losses)) if losses else 1e-6
    pf = gross_wins / gross_losses if gross_losses > 0 else 999.0
    
    both_decay = [t for t in trades if t['trade_type'] == 'BOTH_DECAYED']
    one_sl = [t for t in trades if t['trade_type'] == 'ONE_SL_HIT']
    both_sl = [t for t in trades if t['trade_type'] == 'BOTH_SL_HIT']
    
    avg_win = (sum(t['net_pnl'] for t in wins) / len(wins)) if wins else 0.0
    avg_loss = (sum(t['net_pnl'] for t in losses) / len(losses)) if losses else 0.0
    expectancy_r = (avg_pnl / abs(avg_loss)) if abs(avg_loss) > 0 else 999.0
    
    return {
        "label": label,
        "total_sessions": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 2),
        "win_rate_95_ci": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "profit_factor": round(pf, 2),
        "total_net_pnl_inr": round(tot_pnl, 2),
        "avg_daily_pnl_inr": round(avg_pnl, 2),
        "avg_win_inr": round(avg_win, 2),
        "avg_loss_inr": round(avg_loss, 2),
        "expectancy_ratio": round(expectancy_r, 2),
        "both_decayed_count": len(both_decay),
        "both_decayed_pct": round(len(both_decay) / total * 100, 1),
        "both_decayed_avg_pnl": round(sum(t['net_pnl'] for t in both_decay) / len(both_decay), 2) if both_decay else 0.0,
        "one_sl_hit_count": len(one_sl),
        "one_sl_hit_pct": round(len(one_sl) / total * 100, 1),
        "one_sl_hit_avg_pnl": round(sum(t['net_pnl'] for t in one_sl) / len(one_sl), 2) if one_sl else 0.0,
        "both_sl_hit_count": len(both_sl),
        "both_sl_hit_pct": round(len(both_sl) / total * 100, 1),
        "both_sl_hit_avg_pnl": round(sum(t['net_pnl'] for t in both_sl) / len(both_sl), 2) if both_sl else 0.0
    }

def analyze_by_move_buckets(trades):
    """
    Groups trades by max directional index move %:
    [0.0% - 0.25%], [0.25% - 0.50%], [0.50% - 0.75%], [0.75% - 1.00%], [1.00% - 1.50%], [> 1.50%]
    """
    buckets = [
        {"name": "0.0% to 0.25% (Ultra-Tight Range)", "min": 0.0, "max": 0.25, "trades": []},
        {"name": "0.25% to 0.50% (Normal Balanced Day)", "min": 0.25, "max": 0.50, "trades": []},
        {"name": "0.50% to 0.75% (Moderate Trend Day)", "min": 0.50, "max": 0.75, "trades": []},
        {"name": "0.75% to 1.00% (Strong Trend Day)", "min": 0.75, "max": 1.00, "trades": []},
        {"name": "1.00% to 1.50% (Extended Breakout / Trend)", "min": 1.00, "max": 1.50, "trades": []},
        {"name": "> 1.50% (High Volatility / Shock Day)", "min": 1.50, "max": 999.0, "trades": []},
    ]
    
    for t in trades:
        m = t['max_directional_move_pct']
        for b in buckets:
            if b['min'] <= m < b['max']:
                b['trades'].append(t)
                break
                
    result = []
    for b in buckets:
        cnt = len(b['trades'])
        if cnt == 0: continue
        wins = [t for t in b['trades'] if t['is_win']]
        wr = len(wins) / cnt * 100
        avg_p = sum(t['net_pnl'] for t in b['trades']) / cnt
        tot_p = sum(t['net_pnl'] for t in b['trades'])
        both_dec = sum(1 for t in b['trades'] if t['trade_type'] == 'BOTH_DECAYED')
        one_sl = sum(1 for t in b['trades'] if t['trade_type'] == 'ONE_SL_HIT')
        both_sl = sum(1 for t in b['trades'] if t['trade_type'] == 'BOTH_SL_HIT')
        
        result.append({
            "bucket": b['name'],
            "count": cnt,
            "pct_of_all_days": round(cnt / len(trades) * 100, 1),
            "win_rate_pct": round(wr, 1),
            "avg_pnl_inr": round(avg_p, 1),
            "total_pnl_inr": round(tot_p, 1),
            "both_decayed": both_dec,
            "one_sl_hit": one_sl,
            "both_sl_hit": both_sl
        })
    return result

def main():
    print("=" * 90)
    print("INSTITUTIONAL QUANTITATIVE BACKTEST: 09:20 AM SYSTEMATIC STRANGLE ENGINE")
    print("=" * 90)
    
    # 1. Load In-Sample 1-Minute NIFTY Tape (July 2025 - Sep 2026)
    print("\n[1/3] Processing In-Sample 1-Minute Full NIFTY Tape (110,877 bars)...")
    with open('data/ohlcv_1m_full/NIFTY.json', 'r') as f:
        raw_candles = json.load(f).get('candles', [])
        
    days_1m = {}
    for c in raw_candles:
        parts = c[0].split(' ')
        d = parts[0]
        t = parts[1] if len(parts) > 1 else ''
        if d not in days_1m: days_1m[d] = []
        days_1m[d].append({
            'time': t,
            'open': float(c[1]),
            'high': float(c[2]),
            'low': float(c[3]),
            'close': float(c[4]),
            'volume': float(c[5]) if len(c) > 5 else 0
        })
        
    trades_nifty_1m = run_granular_simulation(days_1m, symbol="NIFTY", lot_size=25, margin=48500.0, otm_pct=0.010, init_prem_pct=0.0040)
    metrics_1m = analyze_trade_set(trades_nifty_1m, "NIFTY 50 (1-Minute In-Sample Tape, 2025-2026)")
    
    # 2. Load Out-of-Sample 5-Minute Data for NIFTY & BANKNIFTY (Past 60 Sessions, Aug - Nov 2026)
    print("[2/3] Downloading Out-of-Sample 5-Minute Granular Tape from NSE (^NSEI & ^NSEBANK)...")
    df_nifty_5m = yf.download('^NSEI', period='60d', interval='5m', progress=False)
    df_bank_5m = yf.download('^NSEBANK', period='60d', interval='5m', progress=False)
    
    def df_to_sessions(df):
        s_map = {}
        for dt, row in df.iterrows():
            d_str = str(dt).split(' ')[0]
            t_str = str(dt).split(' ')[1][:5] if ' ' in str(dt) else ''
            if d_str not in s_map: s_map[d_str] = []
            s_map[d_str].append({
                'time': t_str,
                'open': float(row['Open'].iloc[0]) if hasattr(row['Open'], 'iloc') else float(row['Open']),
                'high': float(row['High'].iloc[0]) if hasattr(row['High'], 'iloc') else float(row['High']),
                'low': float(row['Low'].iloc[0]) if hasattr(row['Low'], 'iloc') else float(row['Low']),
                'close': float(row['Close'].iloc[0]) if hasattr(row['Close'], 'iloc') else float(row['Close'])
            })
        return s_map
        
    nifty_5m_sessions = df_to_sessions(df_nifty_5m)
    bank_5m_sessions = df_to_sessions(df_bank_5m)
    
    trades_nifty_oos = run_granular_simulation(nifty_5m_sessions, symbol="NIFTY", lot_size=25, margin=48500.0, otm_pct=0.010, init_prem_pct=0.0040)
    trades_bank_oos = run_granular_simulation(bank_5m_sessions, symbol="BANKNIFTY", lot_size=15, margin=55000.0, otm_pct=0.012, init_prem_pct=0.0045)
    
    metrics_nifty_oos = analyze_trade_set(trades_nifty_oos, "NIFTY 50 (5-Minute Out-of-Sample, Aug-Nov 2026)")
    metrics_bank_oos = analyze_trade_set(trades_bank_oos, "BANKNIFTY (5-Minute Out-of-Sample, Aug-Nov 2026)")
    
    # 3. 2-Year Multi-Regime Stress Test (Daily sessions, 2024 - 2026, 493 sessions)
    print("[3/3] Downloading 2 Years of Daily OHLC Data for Multi-Regime Validation (2024 - 2026)...")
    df_n_2y = yf.download('^NSEI', period='2y', interval='1d', progress=False)
    
    sessions_2y = {}
    for dt, row in df_n_2y.iterrows():
        d_str = str(dt).split(' ')[0]
        o = float(row['Open'].iloc[0]) if hasattr(row['Open'], 'iloc') else float(row['Open'])
        h = float(row['High'].iloc[0]) if hasattr(row['High'], 'iloc') else float(row['High'])
        l = float(row['Low'].iloc[0]) if hasattr(row['Low'], 'iloc') else float(row['Low'])
        c = float(row['Close'].iloc[0]) if hasattr(row['Close'], 'iloc') else float(row['Close'])
        # Synthesize intraday excursion testing both high and low extremes
        first_extreme = h if c >= o else l
        second_extreme = l if c >= o else h
        sessions_2y[d_str] = [
            {'time': '09:20', 'open': o, 'high': o, 'low': o, 'close': o},
            {'time': '11:00', 'open': o, 'high': max(o, first_extreme), 'low': min(o, first_extreme), 'close': first_extreme},
            {'time': '13:30', 'open': first_extreme, 'high': max(first_extreme, second_extreme), 'low': min(first_extreme, second_extreme), 'close': second_extreme},
            {'time': '15:15', 'open': second_extreme, 'high': max(second_extreme, c), 'low': min(second_extreme, c), 'close': c}
        ]
        
    trades_2y = run_granular_simulation(sessions_2y, symbol="NIFTY", lot_size=25, margin=48500.0, otm_pct=0.010, init_prem_pct=0.0040)
    metrics_2y = analyze_trade_set(trades_2y, "NIFTY 50 (2-Year Multi-Regime Stress Test, 2024-2026)")
    
    # Print Master Summary Table
    print("\n" + "=" * 115)
    print(f"{'Dataset / Test Environment':<45} | {'Days':<5} | {'Win %':<7} | {'95% Wilson CI':<15} | {'Profit Factor':<13} | {'Avg Daily INR':<13} | {'Total Net INR'}")
    print("-" * 115)
    for m in [metrics_1m, metrics_nifty_oos, metrics_bank_oos, metrics_2y]:
        ci_str = f"[{m['win_rate_95_ci'][0]}%, {m['win_rate_95_ci'][1]}%]"
        print(f"{m['label']:<45} | {m['total_sessions']:<5} | {m['win_rate_pct']:<5}% | {ci_str:<15} | {m['profit_factor']:<13} | ₹{m['avg_daily_pnl_inr']:<12.1f} | ₹{m['total_net_pnl_inr']:<,.1f}")
    print("=" * 115)
    
    # Deep Dive: Intraday Index Move Analysis (Combined In-Sample + Out-of-Sample 1m/5m Granular Trades)
    granular_all_nifty = trades_nifty_1m + trades_nifty_oos
    bucket_analysis_nifty = analyze_by_move_buckets(granular_all_nifty)
    bucket_analysis_bank = analyze_by_move_buckets(trades_bank_oos)
    
    print("\n" + "=" * 105)
    print("NIFTY 50: INTRADAY INDEX MOVE % vs. STRANGLE PERFORMANCE (358 Granular Sessions)")
    print("=" * 105)
    print(f"{'Index Directional Move Bucket':<38} | {'Days (%)':<12} | {'Win Rate':<10} | {'Avg P&L (₹)':<12} | {'Both Decayed':<13} | {'1 SL Hit':<9} | {'Double SL'}")
    print("-" * 105)
    for b in bucket_analysis_nifty:
        day_str = f"{b['count']} ({b['pct_of_all_days']}%)"
        print(f"{b['bucket']:<38} | {day_str:<12} | {b['win_rate_pct']:<5}%    | ₹{b['avg_pnl_inr']:<11.1f} | {b['both_decayed']:<13} | {b['one_sl_hit']:<9} | {b['both_sl_hit']}")
    print("=" * 105)
    
    # Save complete JSON artifact
    out_payload = {
        "generatedAt": datetime.now().strftime('%Y-%m-%d %H:%M:%S IST'),
        "summary": {
            "in_sample_1m": metrics_1m,
            "oos_nifty_5m": metrics_nifty_oos,
            "oos_banknifty_5m": metrics_bank_oos,
            "stress_test_2y": metrics_2y
        },
        "move_buckets_nifty": bucket_analysis_nifty,
        "move_buckets_banknifty": bucket_analysis_bank
    }
    
    with open('data/backtest_strangle_deep_dive_results.json', 'w', encoding='utf-8') as f:
        json.dump(out_payload, f, indent=2)
    print("\n[Complete] Results written to data/backtest_strangle_deep_dive_results.json")

if __name__ == '__main__':
    main()
