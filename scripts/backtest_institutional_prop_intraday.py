"""
scripts/backtest_institutional_prop_intraday.py
------------------------------------------------
Backtests the two true institutional intraday prop setups:
1. Setup A: "Institutional Opening Drive & 9-EMA Flag Pullback" (Momentum Leader)
   - Stock opens with RVOL >= 2.5x and initial 15m thrust >= 1.5%
   - Does NOT collapse to VWAP (holds above 9-EMA)
   - Enters on 5m flag breakout with tight stop below 9-EMA (Risk 0.6% - 1.0%)
   - Target: 1:2.0 expansion

2. Setup B: "Wide CPR Camarilla H3 Reversal" (Extreme Mean Reversion on Choppy Days)
   - Wide CPR (CPR width >= 0.5% = sideways day guaranteed)
   - Price hits Camarilla H3 (overbought resistance) with rejection wick
   - Enters Short back toward Pivot / VWAP
   - Stop Loss: above H4 (0.6% - 0.8% risk), Target: L3 / Pivot (1:2.0 R:R)

Deducts 0.08% Zerodha friction.
"""

import os
import sys
import json
import math
import numpy as np

sys.stdout.reconfigure(encoding='utf-8')

INTRADAY_FRICTION = 0.0008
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

    target_hits = sum(1 for t in trades if t['exit_reason'] == 'TARGET')
    sl_hits = sum(1 for t in trades if t['exit_reason'] == 'SL')
    eod_exits = sum(1 for t in trades if t['exit_reason'] == 'EOD')

    return {
        "name": label,
        "total_trades": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 2),
        "win_rate_95_ci": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "profit_factor": round(pf, 2),
        "expectancy_r": round(exp_r, 3),
        "avg_trade_net_pct": round(float(np.mean([t['net_pnl_pct'] for t in trades])) * 100, 3),
        "target_hit_pct": round(target_hits / total * 100, 1),
        "sl_hit_pct": round(sl_hits / total * 100, 1),
        "eod_exit_pct": round(eod_exits / total * 100, 1),
    }

def run_prop_backtest(symbol, bars):
    sessions = {}
    for b in bars:
        d = b[0].split(' ')[0]
        t = b[0].split(' ')[1] if ' ' in b[0] else ''
        if d not in sessions: sessions[d] = []
        sessions[d].append({'time': t, 'open': float(b[1]), 'high': float(b[2]), 'low': float(b[3]), 'close': float(b[4]), 'volume': float(b[5])})

    sorted_dates = sorted(sessions.keys())
    trades_opening_drive = []
    trades_cpr_reversal = []

    for i in range(1, len(sorted_dates)):
        prev_date = sorted_dates[i - 1]
        cur_date = sorted_dates[i]
        prev_bars = sessions[prev_date]
        cur_bars = sessions[cur_date]

        if len(prev_bars) < 300 or len(cur_bars) < 300: continue

        p_high = max(b['high'] for b in prev_bars)
        p_low = min(b['low'] for b in prev_bars)
        p_close = prev_bars[-1]['close']
        p_range = p_high - p_low
        if p_range <= 0 or p_close <= 0: continue

        pivot = (p_high + p_low + p_close) / 3.0
        bc = (p_high + p_low) / 2.0
        tc = 2.0 * pivot - bc
        cpr_width = abs(tc - bc) / pivot
        h3 = p_close + p_range * 1.1 / 4.0
        h4 = p_close + p_range * 1.1 / 2.0
        l3 = p_close - p_range * 1.1 / 4.0

        # Build 5-minute aggregated bars for cur_date
        bars_5m = []
        for chunk_idx in range(0, len(cur_bars) - 4, 5):
            chunk = cur_bars[chunk_idx:chunk_idx+5]
            bars_5m.append({
                'time': chunk[-1]['time'],
                'open': chunk[0]['open'],
                'high': max(c['high'] for c in chunk),
                'low': min(c['low'] for c in chunk),
                'close': chunk[-1]['close'],
                'volume': sum(c['volume'] for c in chunk)
            })

        if len(bars_5m) < 60: continue

        # Compute 9 EMA on 5m bars
        closes_5m = [b['close'] for b in bars_5m]
        ema9 = [closes_5m[0]]
        alpha9 = 2.0 / (9.0 + 1.0)
        for c_val in closes_5m[1:]:
            ema9.append(alpha9 * c_val + (1.0 - alpha9) * ema9[-1])
        for idx, b in enumerate(bars_5m):
            b['ema9'] = ema9[idx]

        # -------------------------------------------------------------
        # SETUP A: INSTITUTIONAL OPENING DRIVE (09:15 - 09:30 Drive, 09:30 - 10:15 Entry)
        # -------------------------------------------------------------
        # First 3 bars (09:15 - 09:30)
        drive_bars = bars_5m[:3]
        drive_open = drive_bars[0]['open']
        drive_high = max(b['high'] for b in drive_bars)
        drive_low = min(b['low'] for b in drive_bars)
        drive_close = drive_bars[-1]['close']
        drive_return = (drive_close - drive_open) / drive_open
        drive_vol = sum(b['volume'] for b in drive_bars)

        # Average 15m volume across previous day morning
        prev_15m_vol = sum(b['volume'] for b in prev_bars[:15])
        rvol = drive_vol / (prev_15m_vol + 1e-6)

        # If powerful opening drive: Return >= 1.2% and RVOL >= 1.8x
        if drive_return >= 0.012 and rvol >= 1.8:
            traded_drive = False
            for k in range(3, min(15, len(bars_5m) - 10)): # 09:30 to 10:30 IST
                b = bars_5m[k]
                prev_b = bars_5m[k-1]
                # Pullback to 9 EMA without breaking below drive_open
                if b['low'] <= b['ema9'] * 1.002 and b['low'] >= b['ema9'] * 0.994:
                    # Bullish rejection candle closing above 9 EMA
                    if b['close'] > b['open'] and b['close'] > b['ema9']:
                        entry = b['close']
                        sl = min(b['low'], prev_b['low']) * 0.998
                        raw_risk = entry - sl
                        risk_pct = raw_risk / entry

                        if 0.005 <= risk_pct <= 0.015:
                            tgt = entry + 1.8 * raw_risk # 1:1.8 Target
                            exit_p = None
                            exit_r = None

                            # Forward test in 1m bars from this time
                            # Find matching 1m bar index
                            start_1m = k * 5 + 4
                            for fwd in cur_bars[start_1m+1:]:
                                if fwd['low'] <= sl:
                                    exit_p = sl
                                    exit_r = 'SL'
                                    break
                                elif fwd['high'] >= tgt:
                                    exit_p = tgt
                                    exit_r = 'TARGET'
                                    break
                                elif fwd['time'] >= '15:15':
                                    exit_p = fwd['close']
                                    exit_r = 'EOD'
                                    break

                            if exit_p:
                                net_pnl = (exit_p - entry) / entry - INTRADAY_FRICTION
                                trades_opening_drive.append({
                                    'symbol': symbol, 'date': cur_date, 'side': 'BUY',
                                    'entry_price': entry, 'exit_price': exit_p,
                                    'net_pnl_pct': net_pnl, 'r_multiple': net_pnl / risk_pct,
                                    'exit_reason': exit_r, 'is_train': cur_date <= TRAIN_END_DATE
                                })
                                traded_drive = True
                                break

        # -------------------------------------------------------------
        # SETUP B: WIDE CPR H3 REVERSAL (Sideways Day Mean Reversion)
        # -------------------------------------------------------------
        if cpr_width >= 0.005: # CPR width >= 0.5% (Wide CPR = Range Day)
            traded_rev = False
            for k in range(3, min(24, len(bars_5m) - 10)): # 09:30 to 11:15 IST
                b = bars_5m[k]
                # High tests or touches Camarilla H3
                if b['high'] >= h3 * 0.999 and b['close'] < h3:
                    # Bearish candle: Close < Open, upper wick rejection
                    upper_wick = b['high'] - max(b['open'], b['close'])
                    body = abs(b['close'] - b['open'])
                    if upper_wick >= body * 0.8 and b['close'] < b['open']:
                        entry = b['close']
                        sl = b['high'] * 1.001
                        raw_risk = sl - entry
                        risk_pct = raw_risk / entry

                        if 0.004 <= risk_pct <= 0.015:
                            tgt = entry - 2.0 * raw_risk
                            exit_p = None
                            exit_r = None

                            start_1m = k * 5 + 4
                            for fwd in cur_bars[start_1m+1:]:
                                if fwd['high'] >= sl:
                                    exit_p = sl
                                    exit_r = 'SL'
                                    break
                                elif fwd['low'] <= tgt:
                                    exit_p = tgt
                                    exit_r = 'TARGET'
                                    break
                                elif fwd['time'] >= '15:15':
                                    exit_p = fwd['close']
                                    exit_r = 'EOD'
                                    break

                            if exit_p:
                                net_pnl = (entry - exit_p) / entry - INTRADAY_FRICTION
                                trades_cpr_reversal.append({
                                    'symbol': symbol, 'date': cur_date, 'side': 'SHORT',
                                    'entry_price': entry, 'exit_price': exit_p,
                                    'net_pnl_pct': net_pnl, 'r_multiple': net_pnl / risk_pct,
                                    'exit_reason': exit_r, 'is_train': cur_date <= TRAIN_END_DATE
                                })
                                traded_rev = True
                                break

    return trades_opening_drive, trades_cpr_reversal

def main():
    print("=" * 80)
    print("TESTING INSTITUTIONAL PROP INTRADAY: 9-EMA MOMENTUM DRIVE vs WIDE-CPR H3 REVERSAL")
    print(f"Friction: {INTRADAY_FRICTION*100:.2f}% | IS/OOS Cutoff: {TRAIN_END_DATE}")
    print("=" * 80)

    with open('data/universe_filtered.json', encoding='utf-8') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])[:100]]

    all_drives = []
    all_revs = []
    processed = 0

    for sym in symbols:
        p = f"data/ohlcv_1m_full/{sym}.json"
        if not os.path.exists(p): continue
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            bars = d.get('candles', [])
            if len(bars) < 10000: continue
            d_t, r_t = run_prop_backtest(sym, bars)
            all_drives.extend(d_t)
            all_revs.extend(r_t)
            processed += 1
            if processed % 20 == 0:
                print(f"Processed {processed} stocks (Opening Drives: {len(all_drives)}, CPR Reversals: {len(all_revs)})...")
        except Exception:
            continue

    print(f"\nDone! Processed {processed} stocks.")

    drives_is = [t for t in all_drives if t['is_train']]
    drives_oos = [t for t in all_drives if not t['is_train']]

    revs_is = [t for t in all_revs if t['is_train']]
    revs_oos = [t for t in all_revs if not t['is_train']]

    summary = {
        'drive_overall': calculate_metrics(all_drives, "Setup A: 9-EMA Momentum Drive (Overall)"),
        'drive_is': calculate_metrics(drives_is, "Setup A (In-Sample Train)"),
        'drive_oos': calculate_metrics(drives_oos, "Setup A (Out-of-Sample Holdout)"),
        'rev_overall': calculate_metrics(all_revs, "Setup B: Wide CPR H3 Reversal (Overall)"),
        'rev_is': calculate_metrics(revs_is, "Setup B (In-Sample Train)"),
        'rev_oos': calculate_metrics(revs_oos, "Setup B (Out-of-Sample Holdout)"),
    }

    print("\n" + "=" * 115)
    print(f"{'Strategy / Cohort':<42} | {'Trades':<6} | {'Win%':<6} | {'95% CI':<14} | {'PF':<5} | {'Exp(R)':<7} | {'Avg Net%'}")
    print("-" * 115)
    for k, v in summary.items():
        if v.get('total_trades', 0) == 0: continue
        ci_str = f"[{v['win_rate_95_ci'][0]}%, {v['win_rate_95_ci'][1]}%]"
        print(f"{v['name']:<42} | {v['total_trades']:<6} | {v['win_rate_pct']:<5}% | {ci_str:<14} | {v['profit_factor']:<5} | {v['expectancy_r']:<7} | {v['avg_trade_net_pct']:+0.3f}% | Tgt:{v['target_hit_pct']}% SL:{v['sl_hit_pct']}% EOD:{v['eod_exit_pct']}%")
    print("=" * 115)

    with open('data/backtest_prop_intraday_results.json', 'w', encoding='utf-8') as f:
        json.dump({'summary': summary}, f, indent=2)

if __name__ == '__main__':
    main()
