"""
scripts/backtest_cpr_camarilla_vwap.py
---------------------------------------
Quantitative backtest of the "Triple-Lock Intraday System":
1. Narrow CPR (Central Pivot Range) Filter: Detects institutional trend days before open.
2. Camarilla H4 Breakout (Long) & L4 Breakdown (Short): Detects true institutional range expansion.
3. VWAP + Volume Confluence: Validates institutional sponsorship.
4. Time Window: 09:20 - 11:15 IST (No midday chop).

Deducts realistic 0.08% round-trip Zerodha friction.
In-Sample vs. Out-of-Sample temporal split (Train up to 2026-01-31, Holdout after).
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
        "target_hit_pct": round(target_hits / total * 100, 1),
        "sl_hit_pct": round(sl_hits / total * 100, 1),
        "eod_exit_pct": round(eod_exits / total * 100, 1),
    }

def run_cpr_camarilla_backtest(symbol, bars):
    """
    Backtests CPR + Camarilla H4/L4 on 1-minute bars.
    """
    sessions = {}
    for b in bars:
        d = b[0].split(' ')[0]
        t = b[0].split(' ')[1] if ' ' in b[0] else ''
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
    trades = []

    prev_high = None
    prev_low = None
    prev_close = None

    for i in range(1, len(sorted_dates)):
        prev_date = sorted_dates[i - 1]
        cur_date = sorted_dates[i]
        prev_bars = sessions[prev_date]
        cur_bars = sessions[cur_date]

        if len(prev_bars) < 300 or len(cur_bars) < 300:
            continue

        # Calculate Yesterday's High, Low, Close
        p_high = max(b['high'] for b in prev_bars)
        p_low = min(b['low'] for b in prev_bars)
        p_close = prev_bars[-1]['close']
        p_range = p_high - p_low

        if p_range <= 0 or p_close <= 0:
            continue

        # CPR FORMULA
        pivot = (p_high + p_low + p_close) / 3.0
        bc = (p_high + p_low) / 2.0
        tc = 2.0 * pivot - bc
        cpr_width_pct = abs(tc - bc) / pivot

        # CAMARILLA PIVOT FORMULA
        h4 = p_close + p_range * 1.1 / 2.0
        h3 = p_close + p_range * 1.1 / 4.0
        l3 = p_close - p_range * 1.1 / 4.0
        l4 = p_close - p_range * 1.1 / 2.0

        # Calculate Intraday Cumulative VWAP
        cum_vol = 0.0
        cum_pv = 0.0
        for b in cur_bars:
            tp = (b['high'] + b['low'] + b['close']) / 3.0
            cum_vol += b['volume']
            cum_pv += tp * b['volume']
            b['vwap'] = cum_pv / cum_vol if cum_vol > 0 else tp

        # Average morning volume
        avg_morning_vol = np.mean([b['volume'] for b in cur_bars[:30]])

        # FILTER 1: NARROW CPR (Range <= 0.35% of stock price)
        # Narrow CPR = Institutional Expansion Day
        is_narrow_cpr = cpr_width_pct <= 0.0035

        traded_today = False

        if is_narrow_cpr:
            # Look for H4 Breakout (Long) or L4 Breakdown (Short) between 09:20 and 11:15 IST
            for bar_idx in range(5, min(120, len(cur_bars) - 30)):
                if traded_today:
                    break
                b = cur_bars[bar_idx]
                prev_b = cur_bars[bar_idx - 1]

                # --- LONG SETUP: H4 BREAKOUT ---
                # Candle crosses above H4 with Close > VWAP and Volume > 1.3x avg
                if (prev_b['close'] <= h4 and b['close'] > h4 and 
                    b['close'] > b['vwap'] and b['close'] > b['open'] and 
                    b['volume'] >= avg_morning_vol * 1.25):

                    entry_price = b['close']
                    # Stop loss below H3 or 5-bar swing low
                    swing_low_5 = min(cur_bars[j]['low'] for j in range(max(0, bar_idx - 5), bar_idx + 1))
                    sl_price = min(h3 * 0.999, swing_low_5 * 0.999)
                    raw_risk = entry_price - sl_price
                    risk_pct = raw_risk / entry_price

                    if 0.006 <= risk_pct <= 0.018:
                        target_price = entry_price + 2.0 * raw_risk  # 1:2.0 Target
                        exit_price = None
                        exit_reason = None
                        hold_bars = 0

                        for fwd_idx in range(bar_idx + 1, len(cur_bars)):
                            fwd = cur_bars[fwd_idx]
                            hold_bars += 1

                            if fwd['low'] <= sl_price:
                                exit_price = sl_price
                                exit_reason = 'SL'
                                break
                            elif fwd['high'] >= target_price:
                                exit_price = target_price
                                exit_reason = 'TARGET'
                                break
                            elif fwd['time'] >= '15:15':
                                exit_price = fwd['close']
                                exit_reason = 'EOD'
                                break

                        if exit_price:
                            net_pnl = (exit_price - entry_price) / entry_price - INTRADAY_FRICTION
                            r_mult = net_pnl / risk_pct
                            trades.append({
                                'symbol': symbol,
                                'date': cur_date,
                                'side': 'BUY',
                                'setup': 'NARROW_CPR_H4_BREAKOUT',
                                'entry_price': entry_price,
                                'exit_price': exit_price,
                                'net_pnl_pct': net_pnl,
                                'r_multiple': r_mult,
                                'exit_reason': exit_reason,
                                'hold_bars': hold_bars,
                                'is_train': cur_date <= TRAIN_END_DATE
                            })
                            traded_today = True
                            break

                # --- SHORT SETUP: L4 BREAKDOWN ---
                elif (prev_b['close'] >= l4 and b['close'] < l4 and 
                      b['close'] < b['vwap'] and b['close'] < b['open'] and 
                      b['volume'] >= avg_morning_vol * 1.25):

                    entry_price = b['close']
                    swing_high_5 = max(cur_bars[j]['high'] for j in range(max(0, bar_idx - 5), bar_idx + 1))
                    sl_price = max(l3 * 1.001, swing_high_5 * 1.001)
                    raw_risk = sl_price - entry_price
                    risk_pct = raw_risk / entry_price

                    if 0.006 <= risk_pct <= 0.018:
                        target_price = entry_price - 2.0 * raw_risk  # 1:2.0 Target
                        exit_price = None
                        exit_reason = None
                        hold_bars = 0

                        for fwd_idx in range(bar_idx + 1, len(cur_bars)):
                            fwd = cur_bars[fwd_idx]
                            hold_bars += 1

                            if fwd['high'] >= sl_price:
                                exit_price = sl_price
                                exit_reason = 'SL'
                                break
                            elif fwd['low'] <= target_price:
                                exit_price = target_price
                                exit_reason = 'TARGET'
                                break
                            elif fwd['time'] >= '15:15':
                                exit_price = fwd['close']
                                exit_reason = 'EOD'
                                break

                        if exit_price:
                            net_pnl = (entry_price - exit_price) / entry_price - INTRADAY_FRICTION
                            r_mult = net_pnl / risk_pct
                            trades.append({
                                'symbol': symbol,
                                'date': cur_date,
                                'side': 'SHORT',
                                'setup': 'NARROW_CPR_L4_BREAKDOWN',
                                'entry_price': entry_price,
                                'exit_price': exit_price,
                                'net_pnl_pct': net_pnl,
                                'r_multiple': r_mult,
                                'exit_reason': exit_reason,
                                'hold_bars': hold_bars,
                                'is_train': cur_date <= TRAIN_END_DATE
                            })
                            traded_today = True
                            break

    return trades

def main():
    print("=" * 80)
    print("INSTITUTIONAL INTRADAY: TRIPLE-LOCK (NARROW CPR + CAMARILLA H4/L4 + VWAP)")
    print(f"Realistic Zerodha Round-Trip Friction: {INTRADAY_FRICTION*100:.2f}% | IS/OOS Cutoff: {TRAIN_END_DATE}")
    print("=" * 80)

    with open('data/universe_filtered.json', encoding='utf-8') as f:
        all_stocks = json.load(f).get('stocks', [])
    symbols = [s['symbol'] for s in all_stocks[:100]]

    all_trades = []
    processed = 0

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
            t = run_cpr_camarilla_backtest(sym, bars)
            all_trades.extend(t)
            processed += 1
            if processed % 20 == 0:
                print(f"Processed {processed} stocks (Total Trades so far: {len(all_trades)})...")
        except Exception as e:
            continue

    print(f"\nDone! Processed {processed} liquid stocks. Total Trades: {len(all_trades)}")

    # In-Sample vs Out-of-Sample
    is_trades = [t for t in all_trades if t['is_train']]
    oos_trades = [t for t in all_trades if not t['is_train']]

    # Long vs Short
    longs = [t for t in all_trades if t['side'] == 'BUY']
    shorts = [t for t in all_trades if t['side'] == 'SHORT']

    summary = {
        'cpr_overall': calculate_metrics(all_trades, "Narrow CPR + Camarilla H4/L4 (Overall)"),
        'cpr_is': calculate_metrics(is_trades, "Narrow CPR + Camarilla (In-Sample Train)"),
        'cpr_oos': calculate_metrics(oos_trades, "Narrow CPR + Camarilla (Out-of-Sample Holdout)"),
        'cpr_longs': calculate_metrics(longs, "H4 Breakout Longs"),
        'cpr_shorts': calculate_metrics(shorts, "L4 Breakdown Shorts"),
    }

    print("\n" + "=" * 115)
    print(f"{'Strategy / Cohort':<40} | {'Trades':<6} | {'Win%':<6} | {'95% CI':<14} | {'PF':<5} | {'Exp(R)':<7} | {'Avg Net%'}")
    print("-" * 115)
    for k, v in summary.items():
        if v.get('total_trades', 0) == 0:
            continue
        ci_str = f"[{v['win_rate_95_ci'][0]}%, {v['win_rate_95_ci'][1]}%]"
        print(f"{v['name']:<40} | {v['total_trades']:<6} | {v['win_rate_pct']:<5}% | {ci_str:<14} | {v['profit_factor']:<5} | {v['expectancy_r']:<7} | {v['avg_trade_net_pct']:+0.3f}% | Tgt:{v['target_hit_pct']}% SL:{v['sl_hit_pct']}% EOD:{v['eod_exit_pct']}%")
    print("=" * 115)

    with open('data/backtest_cpr_camarilla_results.json', 'w', encoding='utf-8') as f:
        json.dump({'summary': summary, 'sample_trades': all_trades[:25]}, f, indent=2)

if __name__ == '__main__':
    main()
