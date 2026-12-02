"""
scripts/backtest_htf_filtered_intraday.py
-----------------------------------------
Exhaustive Quantitative Research on HTF-Filtered Intraday Trading & Scalping:
1. HTF (Daily Stage 2 / Stage 4) Trend Alignment vs. Unfiltered Intraday
2. Institutional RVOL Selectivity Sweeps: RVOL >= 1.0x vs 1.8x vs 2.5x (Rare Calls)
3. Risk-to-Reward (R:R) Ratio Sweeps: 1:1.5 vs 1:2.0 vs 1:2.5 vs 1:3.0
4. Time Window / Session Sweeps:
   - Morning Drive (09:20 - 10:30 IST)
   - Extended Morning (09:20 - 11:30 IST)
   - Midday Chop (11:30 - 13:30 IST)
   - Afternoon Power Hour (13:30 - 15:00 IST)
5. Trade Minimum / Frequency Calibration (Calls per week)
6. Realistic Indian Friction: 0.08% round-trip (Brokerage + STT + GST + Turnover + Slippage)
7. Temporal Split: In-Sample (Train to 2026-01-31) vs Out-of-Sample (Holdout after)
"""

import os
import sys
import json
import math
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

INTRADAY_FRICTION = 0.0008  # 0.08% round-trip friction
TRAIN_END_DATE = '2026-01-31'

def wilson_ci(wins, total):
    if total == 0: return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def calculate_metrics(trades, label=""):
    if not trades: return {"name": label, "total_trades": 0}
    total = len(trades)
    wins = [t for t in trades if t['net_pnl_pct'] > 0]
    losses = [t for t in trades if t['net_pnl_pct'] <= 0]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)

    tot_win = sum(t['net_pnl_pct'] for t in wins)
    tot_loss = abs(sum(t['net_pnl_pct'] for t in losses)) if losses else 1e-6
    pf = tot_win / tot_loss if tot_loss > 0 else 999.0

    r_vals = [t['r_multiple'] for t in trades]
    exp_r = float(np.mean(r_vals)) if r_vals else 0.0
    se_r = float(np.std(r_vals) / math.sqrt(total)) if total > 1 else 0.0
    r_ci = [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)]

    target_hits = sum(1 for t in trades if t['exit_reason'] == 'TARGET')
    sl_hits = sum(1 for t in trades if t['exit_reason'] == 'SL')
    eod_exits = sum(1 for t in trades if t['exit_reason'] == 'EOD')

    # Weekly call frequency (assuming ~68 trading weeks over 337 sessions)
    calls_per_week = round(total / 68.0, 1)

    return {
        "name": label,
        "total_trades": total,
        "calls_per_week": calls_per_week,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 2),
        "win_rate_95_ci": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "profit_factor": round(pf, 2),
        "expectancy_r": round(exp_r, 3),
        "expectancy_r_95_ci": r_ci,
        "avg_trade_net_pct": round(float(np.mean([t['net_pnl_pct'] for t in trades])) * 100, 3),
        "target_hit_pct": round(target_hits / total * 100, 1),
        "sl_hit_pct": round(sl_hits / total * 100, 1),
        "eod_exit_pct": round(eod_exits / total * 100, 1),
    }

def compute_daily_emas(symbol):
    """
    Computes rolling Daily 20, 50, 200 EMA from data/ohlcv_3y/
    Returns a dict: { 'YYYY-MM-DD': { 'close': float, 'ema20': float, 'ema50': float, 'ema200': float, 'stage2': bool, 'avg_vol': float } }
    """
    p = f"data/ohlcv_3y/{symbol}.json"
    if not os.path.exists(p):
        return {}
    try:
        with open(p, encoding='utf-8') as f:
            candles = json.load(f).get('candles', [])
        if len(candles) < 200:
            return {}

        closes = [float(c[4]) for c in candles]
        volumes = [float(c[5]) for c in candles]
        dates = [c[0].split(' ')[0] for c in candles]

        # Calculate EMAs
        def calc_ema(arr, span):
            res = [arr[0]]
            alpha = 2.0 / (span + 1.0)
            for v in arr[1:]:
                res.append(alpha * v + (1.0 - alpha) * res[-1])
            return res

        ema20 = calc_ema(closes, 20)
        ema50 = calc_ema(closes, 50)
        ema200 = calc_ema(closes, 200)

        # 20-day rolling average volume
        rolling_vol = []
        for idx in range(len(volumes)):
            start_i = max(0, idx - 19)
            rolling_vol.append(np.mean(volumes[start_i:idx+1]))

        daily_map = {}
        for idx in range(200, len(dates)):
            d_str = dates[idx]
            c_val = closes[idx]
            e20 = ema20[idx]
            e50 = ema50[idx]
            e200 = ema200[idx]
            prev_e20 = ema20[idx - 5] if idx >= 5 else e20

            # STAGE 2 DEFINITION: Close > 20 EMA > 50 EMA > 200 EMA and rising 20 EMA
            is_stage2 = (c_val > e20) and (e20 > e50) and (e50 > e200) and (e20 > prev_e20)
            # STAGE 4 DEFINITION (Downtrend): Close < 20 EMA < 50 EMA
            is_stage4 = (c_val < e20) and (e20 < e50)

            daily_map[d_str] = {
                'close': c_val,
                'ema20': e20,
                'ema50': e50,
                'ema200': e200,
                'stage2': is_stage2,
                'stage4': is_stage4,
                'avg_vol_20': rolling_vol[idx]
            }
        return daily_map
    except Exception:
        return {}

def run_htf_simulation_for_symbol(symbol, bars, daily_map):
    sessions = {}
    for b in bars:
        ts = b[0]
        d = ts.split(' ')[0]
        t = ts.split(' ')[1] if ' ' in ts else ''
        if d not in sessions: sessions[d] = []
        sessions[d].append({'time': t, 'open': float(b[1]), 'high': float(b[2]), 'low': float(b[3]), 'close': float(b[4]), 'volume': float(b[5])})

    sorted_dates = sorted(sessions.keys())

    # We will collect trades under various test configurations:
    # 1. Unfiltered Intraday Baseline (ORB Breakout)
    # 2. HTF Stage 2 Filter Only
    # 3. HTF Stage 2 + RVOL >= 1.8x
    # 4. HTF Stage 2 + RVOL >= 2.5x ("Rare High-Conviction Calls")
    # 5. R:R Variations on Rare Calls: 1:1.5 vs 1:2.0 vs 1:2.5 vs 1:3.0
    # 6. Session Time Variations: Morning (09:20-10:30) vs Midday (11:30-13:30) vs Power Hour (13:30-15:00)

    trades_by_cfg = {
        'unfiltered_baseline': [],
        'htf_stage2_only': [],
        'htf_rvol_18': [],
        'htf_rare_rvol_25': [],
        'rr_1_5': [],
        'rr_2_0': [],
        'rr_2_5': [],
        'rr_3_0': [],
        'time_morning_drive': [],
        'time_midday_chop': [],
        'time_power_hour': [],
    }

    for i in range(1, len(sorted_dates)):
        cur_date = sorted_dates[i]
        prev_date = sorted_dates[i - 1]
        cur_bars = sessions[cur_date]
        prev_bars = sessions[prev_date]

        if len(cur_bars) < 300 or len(prev_bars) < 300:
            continue

        # Look up HTF Daily Trend from yesterday's daily close
        htf_info = daily_map.get(prev_date, daily_map.get(cur_date, None))
        is_stage2 = htf_info['stage2'] if htf_info else False
        is_stage4 = htf_info['stage4'] if htf_info else False

        # Calculate Intraday VWAP
        cum_vol = 0.0
        cum_pv = 0.0
        for b in cur_bars:
            tp = (b['high'] + b['low'] + b['close']) / 3.0
            cum_vol += b['volume']
            cum_pv += tp * b['volume']
            b['vwap'] = cum_pv / cum_vol if cum_vol > 0 else tp

        # Opening 15m Range (09:15 - 09:30)
        orb_bars = cur_bars[:15]
        orb_high = max(b['high'] for b in orb_bars)
        orb_low = min(b['low'] for b in orb_bars)
        orb_vol = sum(b['volume'] for b in orb_bars)

        # Baseline morning volume from previous day
        prev_morning_vol = sum(b['volume'] for b in prev_bars[:15])
        rvol = orb_vol / (prev_morning_vol + 1e-6)

        # --- SIMULATE TRADES ACROSS CONFIGURATIONS ---

        def execute_trade(entry_idx, entry_price, sl_price, rr, cfg_key):
            raw_risk = entry_price - sl_price
            risk_pct = raw_risk / entry_price
            if risk_pct < 0.005 or risk_pct > 0.018:
                return False
            tgt_price = entry_price + rr * raw_risk
            exit_p = None
            exit_r = None

            for fwd in cur_bars[entry_idx + 1:]:
                if fwd['low'] <= sl_price:
                    exit_p = sl_price
                    exit_r = 'SL'
                    break
                elif fwd['high'] >= tgt_price:
                    exit_p = tgt_price
                    exit_r = 'TARGET'
                    break
                elif fwd['time'] >= '15:15':
                    exit_p = fwd['close']
                    exit_r = 'EOD'
                    break

            if exit_p:
                net_pnl = (exit_p - entry_price) / entry_price - INTRADAY_FRICTION
                r_mult = net_pnl / risk_pct
                trades_by_cfg[cfg_key].append({
                    'symbol': symbol,
                    'date': cur_date,
                    'net_pnl_pct': net_pnl,
                    'r_multiple': r_mult,
                    'exit_reason': exit_r,
                    'is_train': cur_date <= TRAIN_END_DATE
                })
                return True
            return False

        # 1. Unfiltered Baseline (Any ORB Breakout 09:30 - 11:30 with Close > VWAP)
        for idx in range(15, min(135, len(cur_bars) - 30)):
            b = cur_bars[idx]
            prev_b = cur_bars[idx - 1]
            if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                sl = max(orb_low, b['close'] * 0.99)
                execute_trade(idx, b['close'], sl, 1.8, 'unfiltered_baseline')
                break

        # 2. HTF Stage 2 Filter Only (ORB Breakout ONLY when Daily is in Stage 2)
        if is_stage2:
            for idx in range(15, min(135, len(cur_bars) - 30)):
                b = cur_bars[idx]
                prev_b = cur_bars[idx - 1]
                if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                    sl = max(orb_low, b['close'] * 0.99)
                    execute_trade(idx, b['close'], sl, 1.8, 'htf_stage2_only')
                    break

        # 3. HTF Stage 2 + RVOL >= 1.8x
        if is_stage2 and rvol >= 1.8:
            for idx in range(15, min(135, len(cur_bars) - 30)):
                b = cur_bars[idx]
                prev_b = cur_bars[idx - 1]
                if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                    sl = max(orb_low, b['close'] * 0.99)
                    execute_trade(idx, b['close'], sl, 1.8, 'htf_rvol_18')
                    break

        # 4. HTF Stage 2 + RVOL >= 2.5x ("Rare High-Conviction Calls")
        if is_stage2 and rvol >= 2.5:
            for idx in range(15, min(135, len(cur_bars) - 30)):
                b = cur_bars[idx]
                prev_b = cur_bars[idx - 1]
                if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                    # SL placed structurally at pullback low or 50% ORB
                    sl = max(orb_low + (orb_high - orb_low) * 0.3, b['close'] * 0.991)
                    # Test different R:R ratios on this high conviction signal
                    execute_trade(idx, b['close'], sl, 1.8, 'htf_rare_rvol_25')
                    execute_trade(idx, b['close'], sl, 1.5, 'rr_1_5')
                    execute_trade(idx, b['close'], sl, 2.0, 'rr_2_0')
                    execute_trade(idx, b['close'], sl, 2.5, 'rr_2_5')
                    execute_trade(idx, b['close'], sl, 3.0, 'rr_3_0')
                    break

        # 5. Time Window / Session Sweeps (Under HTF Stage 2 + RVOL >= 1.8x)
        if is_stage2 and rvol >= 1.8:
            # Morning Drive: 09:20 - 10:30 (indices 15 to 74)
            for idx in range(15, min(75, len(cur_bars) - 30)):
                b = cur_bars[idx]
                prev_b = cur_bars[idx - 1]
                if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                    sl = max(orb_low, b['close'] * 0.99)
                    execute_trade(idx, b['close'], sl, 1.8, 'time_morning_drive')
                    break

            # Midday Chop: 11:30 - 13:30 (indices 135 to 254)
            for idx in range(135, min(255, len(cur_bars) - 30)):
                b = cur_bars[idx]
                prev_b = cur_bars[idx - 1]
                if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                    sl = max(orb_low, b['close'] * 0.99)
                    execute_trade(idx, b['close'], sl, 1.8, 'time_midday_chop')
                    break

            # Afternoon Power Hour: 13:30 - 15:00 (indices 255 to 345)
            for idx in range(255, min(345, len(cur_bars) - 20)):
                b = cur_bars[idx]
                prev_b = cur_bars[idx - 1]
                if prev_b['close'] <= orb_high and b['close'] > orb_high and b['close'] > b['vwap']:
                    sl = max(orb_low, b['close'] * 0.99)
                    execute_trade(idx, b['close'], sl, 1.8, 'time_power_hour')
                    break

    return trades_by_cfg

def main():
    print("=" * 85)
    print("EXHAUSTIVE RESEARCH: HTF-FILTERED INTRADAY RARE CALLS, R:R & TIME ZONES")
    print(f"Friction: {INTRADAY_FRICTION*100:.2f}% | IS/OOS Cutoff: {TRAIN_END_DATE}")
    print("=" * 85)

    with open('data/universe_filtered.json', encoding='utf-8') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])[:100]]

    all_trades = {
        'unfiltered_baseline': [],
        'htf_stage2_only': [],
        'htf_rvol_18': [],
        'htf_rare_rvol_25': [],
        'rr_1_5': [],
        'rr_2_0': [],
        'rr_2_5': [],
        'rr_3_0': [],
        'time_morning_drive': [],
        'time_midday_chop': [],
        'time_power_hour': [],
    }

    processed = 0
    for sym in symbols:
        p_1m = f"data/ohlcv_1m_full/{sym}.json"
        if not os.path.exists(p_1m): continue
        daily_map = compute_daily_emas(sym)
        if not daily_map: continue

        try:
            with open(p_1m, encoding='utf-8') as f:
                d = json.load(f)
            bars = d.get('candles', [])
            if len(bars) < 10000: continue

            res = run_htf_simulation_for_symbol(sym, bars, daily_map)
            for k in all_trades:
                all_trades[k].extend(res.get(k, []))

            processed += 1
            if processed % 20 == 0:
                print(f"Processed {processed} stocks (Rare calls: {len(all_trades['htf_rare_rvol_25'])})...")
        except Exception:
            continue

    print(f"\nDone! Processed {processed} liquid stocks.")

    # Generate Scorecards
    print("\n" + "=" * 115)
    print(f"{'Strategy / Cohort':<42} | {'Trades':<6} | {'Wkly':<4} | {'Win%':<6} | {'95% CI':<14} | {'PF':<5} | {'Exp(R)':<7} | {'Avg Net%'}")
    print("-" * 115)

    labels = {
        'unfiltered_baseline': "1. Unfiltered Intraday Baseline (All)",
        'htf_stage2_only': "2. HTF Daily Stage 2 Filter Only",
        'htf_rvol_18': "3. HTF Stage 2 + RVOL >= 1.8x",
        'htf_rare_rvol_25': "4. HTF Stage 2 + RVOL >= 2.5x (Rare Calls)",
        'rr_1_5': "   ↳ R:R 1:1.5 Target (Rare Calls)",
        'rr_2_0': "   ↳ R:R 1:2.0 Target (Rare Calls)",
        'rr_2_5': "   ↳ R:R 1:2.5 Target (Rare Calls)",
        'rr_3_0': "   ↳ R:R 1:3.0 Target (Rare Calls)",
        'time_morning_drive': "5. Morning Drive (09:20 - 10:30 IST)",
        'time_midday_chop': "6. Midday Window (11:30 - 13:30 IST)",
        'time_power_hour': "7. Afternoon Power Hour (13:30 - 15:00 IST)"
    }

    summary = {}
    for k, name in labels.items():
        m = calculate_metrics(all_trades[k], name)
        summary[k] = m
        if m.get('total_trades', 0) == 0: continue
        ci_str = f"[{m['win_rate_95_ci'][0]}%, {m['win_rate_95_ci'][1]}%]"
        print(f"{name:<42} | {m['total_trades']:<6} | {m['calls_per_week']:<4} | {m['win_rate_pct']:<5}% | {ci_str:<14} | {m['profit_factor']:<5} | {m['expectancy_r']:<7} | {m['avg_trade_net_pct']:+0.3f}% | Tgt:{m['target_hit_pct']}% SL:{m['sl_hit_pct']}% EOD:{m['eod_exit_pct']}%")
    print("=" * 115)

    # In-Sample vs Out-of-Sample for Rare Calls
    rare_is = [t for t in all_trades['htf_rare_rvol_25'] if t['is_train']]
    rare_oos = [t for t in all_trades['htf_rare_rvol_25'] if not t['is_train']]
    m_is = calculate_metrics(rare_is, "HTF Rare Calls (In-Sample Train)")
    m_oos = calculate_metrics(rare_oos, "HTF Rare Calls (Out-of-Sample Holdout)")

    print("\n=== IN-SAMPLE VS OUT-OF-SAMPLE VALIDATION (RARE CALLS) ===")
    print(f"In-Sample  : Trades: {m_is['total_trades']}, Win%: {m_is['win_rate_pct']}%, PF: {m_is['profit_factor']}, Exp(R): {m_is['expectancy_r']}")
    print(f"Out-Sample : Trades: {m_oos['total_trades']}, Win%: {m_oos['win_rate_pct']}%, PF: {m_oos['profit_factor']}, Exp(R): {m_oos['expectancy_r']}")

    # Save output to data/
    with open('data/backtest_htf_filtered_intraday_results.json', 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'in_sample': m_is, 'out_sample': m_oos}, f, indent=2)

if __name__ == '__main__':
    main()
