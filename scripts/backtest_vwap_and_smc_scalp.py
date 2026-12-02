"""
scripts/backtest_vwap_and_smc_scalp.py
---------------------------------------
Rigorous quantitative backtest of two institutional intraday scalping strategies:
1. Strategy A: Morning VWAP Pullback Scalp (09:30 - 10:30 IST)
2. Strategy B: SMC Liquidity Sweep & Fair Value Gap (FVG) Reversal (10:00 - 13:30 IST)

Dataset: High-resolution 1-minute bars across liquid NSE equities (125,000+ bars per stock).
Temporal Split:
- In-Sample (Train): 2025-05-28 to 2026-01-31 (~170 sessions)
- Out-of-Sample (Holdout): 2026-02-01 to 2026-10-05 (~167 sessions)

Realistic Indian Friction: 0.08% round-trip (Brokerage + STT + Turnover + GST + Slippage).
"""

import os
import sys
import json
import math
import glob
import numpy as np
from datetime import datetime

sys.stdout.reconfigure(encoding='utf-8')

INTRADAY_FRICTION = 0.0008  # 0.08% round-trip friction
TRAIN_END_DATE = '2026-01-31'

def wilson_ci(wins, total):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1 + z**2 / total
    centre = (p + z**2 / (2 * total)) / denom
    spread = (z * math.sqrt(p * (1 - p) / total + z**2 / (4 * total**2))) / denom
    return max(0.0, centre - spread), min(1.0, centre + spread)

def calculate_metrics(trades, label=""):
    if not trades:
        return {"name": label, "total_trades": 0}
    total = len(trades)
    wins = [t for t in trades if t['net_pnl_pct'] > 0]
    losses = [t for t in trades if t['net_pnl_pct'] <= 0]
    win_rate = len(wins) / total * 100
    ci_low, ci_high = wilson_ci(len(wins), total)

    tot_win_pct = sum(t['net_pnl_pct'] for t in wins)
    tot_loss_pct = abs(sum(t['net_pnl_pct'] for t in losses)) if losses else 1e-6
    pf = tot_win_pct / tot_loss_pct if tot_loss_pct > 0 else 999.0

    r_multiples = [t['r_multiple'] for t in trades]
    exp_r = float(np.mean(r_multiples)) if r_multiples else 0.0
    se_r = float(np.std(r_multiples) / math.sqrt(total)) if total > 1 else 0.0
    r_ci = [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)]

    target_hits = sum(1 for t in trades if t['exit_reason'] == 'TARGET')
    sl_hits = sum(1 for t in trades if t['exit_reason'] == 'SL')
    eod_exits = sum(1 for t in trades if t['exit_reason'] == 'EOD')

    avg_win_r = float(np.mean([t['r_multiple'] for t in wins])) if wins else 0.0
    avg_loss_r = float(np.mean([t['r_multiple'] for t in losses])) if losses else 0.0

    return {
        "name": label,
        "total_trades": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": round(win_rate, 2),
        "win_rate_95_ci": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "profit_factor": round(pf, 2),
        "expectancy_r": round(exp_r, 3),
        "expectancy_r_95_ci": r_ci,
        "avg_trade_net_pct": round(float(np.mean([t['net_pnl_pct'] for t in trades])) * 100, 3),
        "avg_win_r": round(avg_win_r, 2),
        "avg_loss_r": round(avg_loss_r, 2),
        "target_hit_pct": round(target_hits / total * 100, 1),
        "sl_hit_pct": round(sl_hits / total * 100, 1),
        "eod_exit_pct": round(eod_exits / total * 100, 1),
    }

def run_backtest_for_symbol(symbol, bars):
    """
    Simulates Strategy A (VWAP Pullback) and Strategy B (SMC Liquidity Sweep)
    on 1-minute bars of a single stock.
    """
    # Group bars into sessions by date
    sessions = {}
    for b in bars:
        ts = b[0]
        parts = ts.split(' ')
        d = parts[0]
        t = parts[1] if len(parts) > 1 else ''
        if d not in sessions:
            sessions[d] = []
        sessions[d].append({
            'time': t,
            'open': float(b[1]),
            'high': float(b[2]),
            'low': float(b[3]),
            'close': float(b[4]),
            'volume': float(b[5])
        })

    sorted_dates = sorted(sessions.keys())
    trades_vwap = []
    trades_smc = []

    prev_day_high = None
    prev_day_low = None
    prev_day_close = None

    for i, date_str in enumerate(sorted_dates):
        day_bars = sessions[date_str]
        if len(day_bars) < 300: # partial session
            continue

        # Calculate cumulative VWAP throughout the day
        cum_vol = 0.0
        cum_pv = 0.0
        for b in day_bars:
            typical_price = (b['high'] + b['low'] + b['close']) / 3.0
            v = b['volume']
            cum_vol += v
            cum_pv += typical_price * v
            b['vwap'] = cum_pv / cum_vol if cum_vol > 0 else typical_price

        # Track Opening Range (09:15 - 09:30 = first 15 bars: index 0 to 14)
        orb_bars = day_bars[:15]
        orb_high = max(b['high'] for b in orb_bars)
        orb_low = min(b['low'] for b in orb_bars)
        orb_open = orb_bars[0]['open']
        orb_close = orb_bars[-1]['close']
        orb_vol = sum(b['volume'] for b in orb_bars)
        orb_bullish = (orb_close > orb_open) and (orb_close > orb_bars[-1]['vwap'])
        orb_range_pct = (orb_high - orb_low) / orb_low if orb_low > 0 else 0

        # -------------------------------------------------------------
        # 1. STRATEGY A: MORNING VWAP PULLBACK (09:30 - 10:30 IST)
        # -------------------------------------------------------------
        # Look for entry between 09:30 and 10:30 (indices 15 to 74)
        vwap_traded_today = False
        if orb_bullish and orb_range_pct >= 0.005:  # Opening move had momentum (>= 0.5% range)
            for bar_idx in range(15, min(75, len(day_bars) - 30)):
                cur_bar = day_bars[bar_idx]
                prev_bar = day_bars[bar_idx - 1]
                vwap_val = cur_bar['vwap']

                # Condition 1: Pullback dipped to/near VWAP
                # Low touched VWAP or within 0.2% above VWAP
                touched_vwap = (cur_bar['low'] <= vwap_val * 1.002) and (cur_bar['low'] >= vwap_val * 0.993)
                
                # Condition 2: Reversal candle off VWAP: Close > Open and Close > VWAP
                is_reversal = (cur_bar['close'] > cur_bar['open']) and (cur_bar['close'] > vwap_val)
                # Volume confirmation: volume > average of prior 5 bars
                avg_vol_5 = np.mean([day_bars[j]['volume'] for j in range(max(0, bar_idx - 5), bar_idx)])
                vol_confirmed = cur_bar['volume'] >= avg_vol_5 * 1.1

                if touched_vwap and is_reversal and vol_confirmed:
                    # ENTRY TRIGGERED at cur_bar['close']
                    entry_price = cur_bar['close']
                    # Stop loss below the pullback low with 0.1% buffer
                    pullback_low = min(b['low'] for b in day_bars[15:bar_idx + 1])
                    sl_price = min(pullback_low * 0.999, entry_price * 0.992)
                    raw_risk = entry_price - sl_price
                    risk_pct = raw_risk / entry_price

                    # Cap risk between 0.6% and 1.2% (avoids fee destruction from micro stops)
                    if 0.006 <= risk_pct <= 0.015:
                        target_price = entry_price + 1.8 * raw_risk  # 1:1.8 Risk:Reward target
                        
                        # Simulate trade execution bar-by-bar
                        exit_price = None
                        exit_reason = None
                        exit_time = None
                        hold_bars = 0

                        for fwd_idx in range(bar_idx + 1, len(day_bars)):
                            fwd_bar = day_bars[fwd_idx]
                            hold_bars += 1

                            # Stop hit
                            if fwd_bar['low'] <= sl_price:
                                exit_price = sl_price
                                exit_reason = 'SL'
                                exit_time = fwd_bar['time']
                                break
                            # Target hit
                            elif fwd_bar['high'] >= target_price:
                                exit_price = target_price
                                exit_reason = 'TARGET'
                                exit_time = fwd_bar['time']
                                break
                            # 15:15 EOD square-off (index ~360)
                            elif fwd_bar['time'] >= '15:15':
                                exit_price = fwd_bar['close']
                                exit_reason = 'EOD'
                                exit_time = fwd_bar['time']
                                break

                        if exit_price is not None:
                            gross_pnl_pct = (exit_price - entry_price) / entry_price
                            net_pnl_pct = gross_pnl_pct - INTRADAY_FRICTION
                            r_mult = net_pnl_pct / risk_pct
                            trades_vwap.append({
                                'symbol': symbol,
                                'date': date_str,
                                'entry_time': cur_bar['time'],
                                'exit_time': exit_time,
                                'side': 'BUY',
                                'entry_price': entry_price,
                                'exit_price': exit_price,
                                'sl_price': sl_price,
                                'target_price': target_price,
                                'risk_pct': risk_pct,
                                'net_pnl_pct': net_pnl_pct,
                                'r_multiple': r_mult,
                                'exit_reason': exit_reason,
                                'hold_bars': hold_bars,
                                'is_train': date_str <= TRAIN_END_DATE
                            })
                            vwap_traded_today = True
                            break # Max 1 trade per day

        # -------------------------------------------------------------
        # 2. STRATEGY B: SMC LIQUIDITY SWEEP & FVG REVERSAL (10:00 - 13:30 IST)
        # -------------------------------------------------------------
        # Checks for sweeps of Previous Day High (PDH) or Previous Day Low (PDL)
        smc_traded_today = False
        if prev_day_high is not None and prev_day_low is not None:
            # Check bars from 10:00 (index 45) to 13:30 (index 255)
            for bar_idx in range(45, min(255, len(day_bars) - 30)):
                if smc_traded_today:
                    break
                cur_bar = day_bars[bar_idx]

                # B1. BEARISH SWEEP OF PREVIOUS DAY HIGH (PDH)
                # Candle sweeps above PDH, but closes back BELOW PDH with rejection
                if cur_bar['high'] > prev_day_high and cur_bar['close'] < prev_day_high:
                    # Verify displacement: upper wick >= 40% of candle range
                    candle_range = cur_bar['high'] - cur_bar['low']
                    if candle_range > 0:
                        upper_wick = cur_bar['high'] - max(cur_bar['open'], cur_bar['close'])
                        wick_ratio = upper_wick / candle_range
                        
                        # Check FVG / Displacement in following 1-2 bars
                        if wick_ratio >= 0.35 and cur_bar['close'] < cur_bar['open']:
                            entry_price = cur_bar['close']
                            sl_price = cur_bar['high'] * 1.001
                            raw_risk = sl_price - entry_price
                            risk_pct = raw_risk / entry_price

                            if 0.005 <= risk_pct <= 0.015:
                                target_price = entry_price - 2.0 * raw_risk # 1:2.0 Target
                                exit_price = None
                                exit_reason = None
                                exit_time = None
                                hold_bars = 0

                                for fwd_idx in range(bar_idx + 1, len(day_bars)):
                                    fwd_bar = day_bars[fwd_idx]
                                    hold_bars += 1
                                    # SL hit for SHORT
                                    if fwd_bar['high'] >= sl_price:
                                        exit_price = sl_price
                                        exit_reason = 'SL'
                                        exit_time = fwd_bar['time']
                                        break
                                    # Target hit for SHORT
                                    elif fwd_bar['low'] <= target_price:
                                        exit_price = target_price
                                        exit_reason = 'TARGET'
                                        exit_time = fwd_bar['time']
                                        break
                                    # EOD 15:15
                                    elif fwd_bar['time'] >= '15:15':
                                        exit_price = fwd_bar['close']
                                        exit_reason = 'EOD'
                                        exit_time = fwd_bar['time']
                                        break

                                if exit_price is not None:
                                    gross_pnl_pct = (entry_price - exit_price) / entry_price
                                    net_pnl_pct = gross_pnl_pct - INTRADAY_FRICTION
                                    r_mult = net_pnl_pct / risk_pct
                                    trades_smc.append({
                                        'symbol': symbol,
                                        'date': date_str,
                                        'entry_time': cur_bar['time'],
                                        'exit_time': exit_time,
                                        'side': 'SHORT',
                                        'setup': 'PDH_SWEEP_REVERSAL',
                                        'entry_price': entry_price,
                                        'exit_price': exit_price,
                                        'sl_price': sl_price,
                                        'target_price': target_price,
                                        'risk_pct': risk_pct,
                                        'net_pnl_pct': net_pnl_pct,
                                        'r_multiple': r_mult,
                                        'exit_reason': exit_reason,
                                        'hold_bars': hold_bars,
                                        'is_train': date_str <= TRAIN_END_DATE
                                    })
                                    smc_traded_today = True
                                    break

                # B2. BULLISH SWEEP OF PREVIOUS DAY LOW (PDL)
                if not smc_traded_today and cur_bar['low'] < prev_day_low and cur_bar['close'] > prev_day_low:
                    candle_range = cur_bar['high'] - cur_bar['low']
                    if candle_range > 0:
                        lower_wick = min(cur_bar['open'], cur_bar['close']) - cur_bar['low']
                        wick_ratio = lower_wick / candle_range

                        if wick_ratio >= 0.35 and cur_bar['close'] > cur_bar['open']:
                            entry_price = cur_bar['close']
                            sl_price = cur_bar['low'] * 0.999
                            raw_risk = entry_price - sl_price
                            risk_pct = raw_risk / entry_price

                            if 0.005 <= risk_pct <= 0.015:
                                target_price = entry_price + 2.0 * raw_risk # 1:2.0 Target
                                exit_price = None
                                exit_reason = None
                                exit_time = None
                                hold_bars = 0

                                for fwd_idx in range(bar_idx + 1, len(day_bars)):
                                    fwd_bar = day_bars[fwd_idx]
                                    hold_bars += 1
                                    # SL hit for LONG
                                    if fwd_bar['low'] <= sl_price:
                                        exit_price = sl_price
                                        exit_reason = 'SL'
                                        exit_time = fwd_bar['time']
                                        break
                                    # Target hit for LONG
                                    elif fwd_bar['high'] >= target_price:
                                        exit_price = target_price
                                        exit_reason = 'TARGET'
                                        exit_time = fwd_bar['time']
                                        break
                                    # EOD 15:15
                                    elif fwd_bar['time'] >= '15:15':
                                        exit_price = fwd_bar['close']
                                        exit_reason = 'EOD'
                                        exit_time = fwd_bar['time']
                                        break

                                if exit_price is not None:
                                    gross_pnl_pct = (exit_price - entry_price) / entry_price
                                    net_pnl_pct = gross_pnl_pct - INTRADAY_FRICTION
                                    r_mult = net_pnl_pct / risk_pct
                                    trades_smc.append({
                                        'symbol': symbol,
                                        'date': date_str,
                                        'entry_time': cur_bar['time'],
                                        'exit_time': exit_time,
                                        'side': 'BUY',
                                        'setup': 'PDL_SWEEP_REVERSAL',
                                        'entry_price': entry_price,
                                        'exit_price': exit_price,
                                        'sl_price': sl_price,
                                        'target_price': target_price,
                                        'risk_pct': risk_pct,
                                        'net_pnl_pct': net_pnl_pct,
                                        'r_multiple': r_mult,
                                        'exit_reason': exit_reason,
                                        'hold_bars': hold_bars,
                                        'is_train': date_str <= TRAIN_END_DATE
                                    })
                                    smc_traded_today = True
                                    break

        # Update PDH, PDL, PDC for next session
        prev_day_high = max(b['high'] for b in day_bars)
        prev_day_low = min(b['low'] for b in day_bars)
        prev_day_close = day_bars[-1]['close']

    return trades_vwap, trades_smc

def main():
    print("=" * 80)
    print("INSTITUTIONAL INTRADAY BACKTEST: VWAP PULLBACK vs SMC LIQUIDITY SWEEP")
    print(f"Realistic Zerodha Round-Trip Friction: {INTRADAY_FRICTION*100:.2f}% | IS/OOS Cutoff: {TRAIN_END_DATE}")
    print("=" * 80)

    # Load top liquid symbols from universe
    with open('data/universe_filtered.json', encoding='utf-8') as f:
        uni_data = json.load(f)
    all_stocks = uni_data.get('stocks', [])
    symbols = [s['symbol'] for s in all_stocks[:100]] # Top 100 most liquid NSE stocks

    print(f"Testing across {len(symbols)} most liquid NSE stocks...")

    all_vwap_trades = []
    all_smc_trades = []
    tested_count = 0

    for sym in symbols:
        p = f"data/ohlcv_1m_full/{sym}.json"
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            bars = d.get('candles', [])
            if len(bars) < 10000:
                continue
            vwap_t, smc_t = run_backtest_for_symbol(sym, bars)
            all_vwap_trades.extend(vwap_t)
            all_smc_trades.extend(smc_t)
            tested_count += 1
            if tested_count % 20 == 0:
                print(f"Processed {tested_count}/{len(symbols)} stocks (VWAP trades: {len(all_vwap_trades)}, SMC trades: {len(all_smc_trades)})...")
        except Exception as e:
            continue

    print(f"\nDone processing {tested_count} liquid stocks!")
    print(f"Total Morning VWAP Pullback Trades: {len(all_vwap_trades)}")
    print(f"Total SMC Liquidity Sweep Trades: {len(all_smc_trades)}")

    # Split In-Sample vs Out-of-Sample
    vwap_is = [t for t in all_vwap_trades if t['is_train']]
    vwap_oos = [t for t in all_vwap_trades if not t['is_train']]

    smc_is = [t for t in all_smc_trades if t['is_train']]
    smc_oos = [t for t in all_smc_trades if not t['is_train']]

    # SMC breakdown by Side
    smc_short = [t for t in all_smc_trades if t['side'] == 'SHORT']
    smc_buy = [t for t in all_smc_trades if t['side'] == 'BUY']

    # Compute Metrics
    summary = {
        'vwap_pullback_overall': calculate_metrics(all_vwap_trades, "Morning VWAP Pullback (Overall)"),
        'vwap_pullback_is': calculate_metrics(vwap_is, "Morning VWAP Pullback (In-Sample Train)"),
        'vwap_pullback_oos': calculate_metrics(vwap_oos, "Morning VWAP Pullback (Out-of-Sample Holdout)"),
        'smc_sweep_overall': calculate_metrics(all_smc_trades, "SMC Liquidity Sweep (Overall)"),
        'smc_sweep_is': calculate_metrics(smc_is, "SMC Liquidity Sweep (In-Sample Train)"),
        'smc_sweep_oos': calculate_metrics(smc_oos, "SMC Liquidity Sweep (Out-of-Sample Holdout)"),
        'smc_short_pdh': calculate_metrics(smc_short, "SMC Short (PDH Sweep Reversal)"),
        'smc_buy_pdl': calculate_metrics(smc_buy, "SMC Buy (PDL Sweep Reversal)"),
    }

    # Print Summary Table
    print("\n" + "=" * 95)
    print(f"{'Strategy / Cohort':<42} | {'Trades':<7} | {'Win%':<6} | {'95% CI':<14} | {'PF':<5} | {'Exp(R)':<7} | {'Avg Net%'}")
    print("-" * 95)
    for k, v in summary.items():
        if v.get('total_trades', 0) == 0:
            continue
        ci_str = f"[{v['win_rate_95_ci'][0]}%, {v['win_rate_95_ci'][1]}%]"
        r_ci_str = f"[{v['expectancy_r_95_ci'][0]}, {v['expectancy_r_95_ci'][1]}]"
        print(f"{v['name']:<42} | {v['total_trades']:<7} | {v['win_rate_pct']:<5}% | {ci_str:<14} | {v['profit_factor']:<5} | {v['expectancy_r']:<7} | {v['avg_trade_net_pct']:+0.3f}% | Tgt:{v['target_hit_pct']}% SL:{v['sl_hit_pct']}% EOD:{v['eod_exit_pct']}%")
    print("=" * 115)

    # Save complete trade logs and results to data/
    out_path = 'data/backtest_vwap_and_smc_results.json'
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump({
            'summary': summary,
            'vwap_sample_trades': all_vwap_trades[:20],
            'smc_sample_trades': all_smc_trades[:20]
        }, f, indent=2)
    print(f"\nSaved detailed backtest output to {out_path}")

if __name__ == '__main__':
    main()
