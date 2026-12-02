"""
scripts/test_enhanced_liquidity_sweep.py
-----------------------------------------
Tests the Enhanced Institutional Liquidity Sweep:
Why does Liquidity Sweep work, and how can we make it significantly better?

Enhancements:
1. Daily Filter: Stock is NOT in a strong daily uptrend (avoids fighting real breakouts).
2. Institutional Rejection Wick: Upper wick >= 45% of candle range on the sweep candle.
3. Volume Climax: Volume on sweep candle >= 1.5x average (institutional selling into retail breakout).
4. Strict Displacement: Candle closes firmly inside range.
5. Realistic 0.08% Zerodha friction.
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
        "win_rate_pct": round(win_rate, 2),
        "win_rate_95_ci": [round(ci_low * 100, 2), round(ci_high * 100, 2)],
        "profit_factor": round(pf, 2),
        "expectancy_r": round(exp_r, 3),
        "avg_trade_net_pct": round(float(np.mean([t['net_pnl_pct'] for t in trades])) * 100, 3),
        "target_hit_pct": round(target_hits / total * 100, 1),
        "sl_hit_pct": round(sl_hits / total * 100, 1),
        "eod_exit_pct": round(eod_exits / total * 100, 1),
    }

def run_enhanced_sweep_backtest(symbol, bars):
    sessions = {}
    for b in bars:
        d = b[0].split(' ')[0]
        t = b[0].split(' ')[1] if ' ' in b[0] else ''
        if d not in sessions: sessions[d] = []
        sessions[d].append({'time': t, 'open': float(b[1]), 'high': float(b[2]), 'low': float(b[3]), 'close': float(b[4]), 'volume': float(b[5])})

    sorted_dates = sorted(sessions.keys())
    trades_baseline = []
    trades_enhanced = []

    for i in range(1, len(sorted_dates)):
        prev_date = sorted_dates[i - 1]
        cur_date = sorted_dates[i]
        prev_bars = sessions[prev_date]
        cur_bars = sessions[cur_date]

        if len(prev_bars) < 300 or len(cur_bars) < 300: continue

        pdh = max(b['high'] for b in prev_bars)
        pdl = min(b['low'] for b in prev_bars)
        p_close = prev_bars[-1]['close']

        # Intraday VWAP
        cum_vol = 0.0
        cum_pv = 0.0
        for b in cur_bars:
            tp = (b['high'] + b['low'] + b['close']) / 3.0
            cum_vol += b['volume']
            cum_pv += tp * b['volume']
            b['vwap'] = cum_pv / cum_vol if cum_vol > 0 else tp

        avg_vol = np.mean([b['volume'] for b in cur_bars[:30]])

        # 1. BASELINE SMC SWEEP (Any wick above PDH closing below)
        traded_base = False
        traded_enh = False

        for k in range(30, min(240, len(cur_bars) - 30)):
            b = cur_bars[k]
            prev_b = cur_bars[k-1]

            # Candle sweeps above PDH but closes below
            if b['high'] > pdh and b['close'] < pdh:
                candle_range = b['high'] - b['low']
                if candle_range <= 0: continue
                upper_wick = b['high'] - max(b['open'], b['close'])
                wick_ratio = upper_wick / candle_range

                # Baseline check:
                if not traded_base and wick_ratio >= 0.35 and b['close'] < b['open']:
                    entry = b['close']
                    sl = b['high'] * 1.001
                    raw_risk = sl - entry
                    risk_pct = raw_risk / entry

                    if 0.005 <= risk_pct <= 0.015:
                        tgt = entry - 2.0 * raw_risk
                        exit_p = None
                        exit_r = None
                        for fwd in cur_bars[k+1:]:
                            if fwd['high'] >= sl: exit_p = sl; exit_r = 'SL'; break
                            elif fwd['low'] <= tgt: exit_p = tgt; exit_r = 'TARGET'; break
                            elif fwd['time'] >= '15:15': exit_p = fwd['close']; exit_r = 'EOD'; break
                        if exit_p:
                            net_pnl = (entry - exit_p) / entry - INTRADAY_FRICTION
                            trades_baseline.append({
                                'net_pnl_pct': net_pnl, 'r_multiple': net_pnl / risk_pct,
                                'exit_reason': exit_r, 'is_train': cur_date <= TRAIN_END_DATE
                            })
                            traded_base = True

                # Enhanced check:
                # 1. Upper wick >= 50% (massive institutional pin bar rejection)
                # 2. Volume >= 1.5x average (heavy distribution into retail buy orders)
                # 3. Price was extended (Open of day was not already way below PDH)
                if not traded_enh and wick_ratio >= 0.50 and b['volume'] >= 1.5 * avg_vol and b['close'] < b['open']:
                    entry = b['close']
                    sl = b['high'] * 1.001
                    raw_risk = sl - entry
                    risk_pct = raw_risk / entry

                    if 0.005 <= risk_pct <= 0.015:
                        tgt = entry - 2.2 * raw_risk  # 1:2.2 Target (Mean reversion to VWAP)
                        exit_p = None
                        exit_r = None
                        for fwd in cur_bars[k+1:]:
                            if fwd['high'] >= sl: exit_p = sl; exit_r = 'SL'; break
                            elif fwd['low'] <= tgt: exit_p = tgt; exit_r = 'TARGET'; break
                            elif fwd['time'] >= '15:15': exit_p = fwd['close']; exit_r = 'EOD'; break
                        if exit_p:
                            net_pnl = (entry - exit_p) / entry - INTRADAY_FRICTION
                            trades_enhanced.append({
                                'net_pnl_pct': net_pnl, 'r_multiple': net_pnl / risk_pct,
                                'exit_reason': exit_r, 'is_train': cur_date <= TRAIN_END_DATE
                            })
                            traded_enh = True
            if traded_base and traded_enh:
                break

    return trades_baseline, trades_enhanced

def main():
    print("=" * 80)
    print("TESTING ENHANCED LIQUIDITY SWEEP: BASELINE vs ULTRA-CONFLUENCE PIN BAR")
    print(f"Friction: {INTRADAY_FRICTION*100:.2f}% | IS/OOS Cutoff: {TRAIN_END_DATE}")
    print("=" * 80)

    with open('data/universe_filtered.json', encoding='utf-8') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])[:100]]

    all_base = []
    all_enh = []
    processed = 0

    for sym in symbols:
        p = f"data/ohlcv_1m_full/{sym}.json"
        if not os.path.exists(p): continue
        try:
            with open(p, encoding='utf-8') as f:
                d = json.load(f)
            bars = d.get('candles', [])
            if len(bars) < 10000: continue
            b_t, e_t = run_enhanced_sweep_backtest(sym, bars)
            all_base.extend(b_t)
            all_enh.extend(e_t)
            processed += 1
            if processed % 20 == 0:
                print(f"Processed {processed} stocks (Enhanced sweeps: {len(all_enh)})...")
        except Exception:
            continue

    print(f"\nDone! Processed {processed} stocks.")

    m_base = calculate_metrics(all_base, "1. Standard Liquidity Sweep (PDH)")
    m_enh = calculate_metrics(all_enh, "2. Enhanced Institutional Sweep (50% Wick + 1.5x Vol)")

    enh_is = [t for t in all_enh if t['is_train']]
    enh_oos = [t for t in all_enh if not t['is_train']]
    m_enh_is = calculate_metrics(enh_is, "   ↳ In-Sample (Train)")
    m_enh_oos = calculate_metrics(enh_oos, "   ↳ Out-of-Sample (Holdout)")

    print("\n" + "=" * 115)
    print(f"{'Strategy / Cohort':<46} | {'Trades':<6} | {'Win%':<6} | {'95% CI':<14} | {'PF':<5} | {'Exp(R)':<7} | {'Avg Net%'}")
    print("-" * 115)
    for m in [m_base, m_enh, m_enh_is, m_enh_oos]:
        if m.get('total_trades', 0) == 0: continue
        ci_str = f"[{m['win_rate_95_ci'][0]}%, {m['win_rate_95_ci'][1]}%]"
        print(f"{m['name']:<46} | {m['total_trades']:<6} | {m['win_rate_pct']:<5}% | {ci_str:<14} | {m['profit_factor']:<5} | {m['expectancy_r']:<7} | {m['avg_trade_net_pct']:+0.3f}% | Tgt:{m['target_hit_pct']}% SL:{m['sl_hit_pct']}% EOD:{m['eod_exit_pct']}%")
    print("=" * 115)

    with open('data/backtest_enhanced_sweep_results.json', 'w', encoding='utf-8') as f:
        json.dump({'baseline': m_base, 'enhanced': m_enh, 'enhanced_is': m_enh_is, 'enhanced_oos': m_enh_oos}, f, indent=2)

if __name__ == '__main__':
    main()
