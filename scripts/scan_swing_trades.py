"""
scripts/scan_swing_trades.py
Fast vectorized Swing Trade Scanner & Backtester
Criteria:
- Horizon: Minimum hold 7 days (7-35 trading days)
- Setups:
  1. Support Bounce (multi-touch support retest + bullish rejection wick/candle + volume confirm)
  2. Resistance Breakout (20-40d base resistance breakout + 1.4x volume expansion + clean close)
"""

import os
import sys
import json
import glob
import numpy as np
from datetime import datetime

OHLCV_DIR = "data/ohlcv"
FILTERED_FILE = "data/universe_filtered.json"

def run_scanner_and_backtest():
    print("=== SWING TRADE SCANNER (MIN HOLD = 7 DAYS) ===", flush=True)

    # 1. Load symbols
    stocks_to_scan = []
    if os.path.exists(FILTERED_FILE):
        with open(FILTERED_FILE, 'r') as f:
            u = json.load(f)
            stocks_to_scan = [s['symbol'] for s in u.get('stocks', [])]
        print(f"Loaded {len(stocks_to_scan)} stocks from {FILTERED_FILE}", flush=True)
    else:
        all_files = glob.glob(os.path.join(OHLCV_DIR, "*.json"))
        stocks_to_scan = [os.path.basename(f).replace('.json', '') for f in all_files]
        print(f"Loaded {len(stocks_to_scan)} stocks from {OHLCV_DIR}", flush=True)

    current_candidates = []
    backtest_trades = []

    scanned_count = 0
    total_files = len(stocks_to_scan)

    for idx, sym in enumerate(stocks_to_scan):
        fpath = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(fpath):
            continue

        try:
            with open(fpath, 'r') as f:
                data = json.load(f)
        except Exception:
            continue

        candles = data.get('candles', [])
        if not candles or len(candles) < 60:
            continue

        scanned_count += 1
        n = len(candles)

        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles], dtype=np.float64)
        highs = np.array([float(c[2]) for c in candles], dtype=np.float64)
        lows = np.array([float(c[3]) for c in candles], dtype=np.float64)
        closes = np.array([float(c[4]) for c in candles], dtype=np.float64)
        vols = np.array([float(c[5]) for c in candles], dtype=np.float64)

        # Precompute ATR(14)
        tr = np.zeros(n, dtype=np.float64)
        tr[0] = highs[0] - lows[0]
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        
        atr = np.zeros(n, dtype=np.float64)
        if n >= 14:
            atr[13] = np.mean(tr[:14])
            for i in range(14, n):
                atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        # Precompute EMA(20)
        ema20 = np.zeros(n, dtype=np.float64)
        k_ema = 2.0 / (20 + 1)
        ema20[0] = closes[0]
        for i in range(1, n):
            ema20[i] = closes[i] * k_ema + ema20[i - 1] * (1.0 - k_ema)

        # Precompute 20-day Volume SMA
        vol_sma = np.zeros(n, dtype=np.float64)
        csum = np.cumsum(vols)
        vol_sma[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0
        if n > 20:
            vol_sma[:19] = np.mean(vols[:20])

        # Scan each bar i (from 40 to n-1)
        sim_cooldown = 0
        for i in range(40, n):
            c = closes[i]
            o = opens[i]
            h = highs[i]
            l = lows[i]
            v = vols[i]
            cur_atr = atr[i]
            cur_ema20 = ema20[i]
            cur_vol_sma = vol_sma[i]

            if cur_atr <= 0 or c < 10 or (h - l) <= 0:
                continue

            vol_mult = (v / cur_vol_sma) if cur_vol_sma > 0 else 1.0
            rng = h - l
            close_pos = (c - l) / rng
            lower_wick = max(0.0, min(o, c) - l)
            lower_wick_pct = lower_wick / rng

            found_setups = []

            # --- SETUP 1: RESISTANCE BREAKOUT ---
            lookback = 20
            prior_h = highs[i - lookback : i]
            res_level = np.max(prior_h)
            res_touches = np.sum(prior_h >= res_level - 0.4 * cur_atr)

            if (c > res_level + 0.15 * cur_atr and
                close_pos >= 0.65 and
                vol_mult >= 1.4 and
                c <= cur_ema20 + 3.0 * cur_atr and
                res_touches >= 2):

                stop = max(res_level - 0.4 * cur_atr, l)
                risk = c - stop
                risk_pct = (risk / c) * 100
                if 0 < risk_pct <= 8.5:
                    target1 = c + 1.5 * risk
                    target2 = c + 2.5 * risk
                    found_setups.append({
                        'type': 'RESISTANCE_BREAKOUT',
                        'level': float(res_level),
                        'entry': float(c),
                        'stop_loss': float(stop),
                        'risk_pct': float(risk_pct),
                        'target1': float(target1),
                        'target2': float(target2),
                        'rr': 2.5,
                        'vol_mult': float(vol_mult),
                        'touches': int(res_touches),
                        'details': f"Broke {lookback}d high {res_level:.2f} with {vol_mult:.2f}x vol (close in top {close_pos*100:.0f}% of bar)"
                    })

            # --- SETUP 2: SUPPORT BOUNCE ---
            sup_lookback = 40
            prior_l = lows[max(0, i - sup_lookback) : i]
            sup_level = np.min(prior_l)
            sup_touches = np.sum(prior_l <= sup_level + 0.5 * cur_atr)

            if (l <= sup_level + 0.6 * cur_atr and
                c > sup_level + 0.15 * cur_atr and
                close_pos >= 0.50 and
                (lower_wick_pct >= 0.20 or c > o) and
                sup_touches >= 2 and
                vol_mult >= 0.8):

                stop = sup_level - 0.35 * cur_atr
                risk = c - stop
                risk_pct = (risk / c) * 100
                if 0 < risk_pct <= 8.5:
                    target1 = c + 1.5 * risk
                    target2 = c + 2.5 * risk
                    found_setups.append({
                        'type': 'SUPPORT_BOUNCE',
                        'level': float(sup_level),
                        'entry': float(c),
                        'stop_loss': float(stop),
                        'risk_pct': float(risk_pct),
                        'target1': float(target1),
                        'target2': float(target2),
                        'rr': 2.5,
                        'vol_mult': float(vol_mult),
                        'touches': int(sup_touches),
                        'details': f"Bounced off support {sup_level:.2f} ({sup_touches} touches), lower wick {lower_wick_pct*100:.0f}%, vol {vol_mult:.2f}x"
                    })

            # Check if this bar is recent (last 3 bars of dataset)
            if i >= n - 3 and found_setups:
                for s in found_setups:
                    current_candidates.append({
                        'symbol': sym,
                        'date': dates[i],
                        'bars_ago': n - 1 - i,
                        'is_latest': (i == n - 1),
                        **s
                    })

            # Backtest simulation (with MINIMUM HOLD OF 7 DAYS)
            # Only test if trade has enough forward room or reached end
            if found_setups and sim_cooldown <= 0 and i < n - 7:
                for s in found_setups:
                    # simulate swing trade forward
                    entry = s['entry']
                    stop = s['stop_loss']
                    tgt = s['target2']
                    risk = entry - stop

                    min_hold = 7
                    max_hold = 35
                    end_bar = min(n - 1, i + max_hold)

                    exit_reason = None
                    exit_price = None
                    exit_bar = end_bar

                    for k in range(i + 1, end_bar + 1):
                        bar_hold = k - i
                        cur_l = lows[k]
                        cur_h = highs[k]

                        # Stop loss triggers anytime
                        if cur_l <= stop:
                            exit_reason = 'STOP_LOSS'
                            exit_price = stop
                            exit_bar = k
                            break

                        # Target triggers ONLY IF hold >= min_hold (7 days)
                        if bar_hold >= min_hold and cur_h >= tgt:
                            exit_reason = 'TARGET_HIT'
                            exit_price = tgt
                            exit_bar = k
                            break

                    if exit_reason is None:
                        exit_reason = 'TIME_EXIT'
                        exit_price = closes[end_bar]

                    r_mult = (exit_price - entry) / risk if risk > 0 else 0
                    ret_pct = ((exit_price - entry) / entry) * 100

                    backtest_trades.append({
                        'symbol': sym,
                        'setup_type': s['type'],
                        'entry_date': dates[i],
                        'exit_date': dates[exit_bar],
                        'hold_days': exit_bar - i,
                        'entry': entry,
                        'exit': exit_price,
                        'r_mult': r_mult,
                        'ret_pct': ret_pct,
                        'reason': exit_reason,
                        'win': r_mult > 0
                    })
                    sim_cooldown = 7  # 7-day cooldown
                    break

            if sim_cooldown > 0:
                sim_cooldown -= 1

    print(f"Scanned {scanned_count} stocks successfully.", flush=True)
    print(f"Total backtested swing trades (min hold = 7 days): {len(backtest_trades)}", flush=True)

    # Summaries
    stats = {}
    if backtest_trades:
        for stype in ['ALL', 'RESISTANCE_BREAKOUT', 'SUPPORT_BOUNCE']:
            sub = [t for t in backtest_trades if stype == 'ALL' or t['setup_type'] == stype]
            if not sub:
                continue
            wins = [t for t in sub if t['win']]
            losses = [t for t in sub if not t['win']]
            win_rate = (len(wins) / len(sub)) * 100
            avg_r = np.mean([t['r_mult'] for t in sub])
            avg_ret = np.mean([t['ret_pct'] for t in sub])
            avg_hold = np.mean([t['hold_days'] for t in sub])
            gross_win = sum(t['r_mult'] for t in wins)
            gross_loss = abs(sum(t['r_mult'] for t in losses))
            pf = gross_win / gross_loss if gross_loss > 0 else 0
            
            reasons = {}
            for t in sub:
                reasons[t['reason']] = reasons.get(t['reason'], 0) + 1

            stats[stype] = {
                'total_trades': len(sub),
                'win_rate': round(win_rate, 1),
                'profit_factor': round(pf, 2),
                'avg_r': round(float(avg_r), 2),
                'avg_ret_pct': round(float(avg_ret), 2),
                'avg_hold_days': round(float(avg_hold), 1),
                'exits': reasons
            }

            print(f"\n--- {stype} Performance (Min Hold 7 Days) ---", flush=True)
            print(f"Trades       : {len(sub)}", flush=True)
            print(f"Win Rate     : {win_rate:.1f}%", flush=True)
            print(f"Profit Factor: {pf:.2f}", flush=True)
            print(f"Avg Net R    : {avg_r:+.2f}R", flush=True)
            print(f"Avg Return   : {avg_ret:+.2f}%", flush=True)
            print(f"Avg Hold Days: {avg_hold:.1f} days", flush=True)
            print(f"Exit Breakdown: {reasons}", flush=True)

    # Save output
    out = {
        'timestamp': datetime.now().isoformat(),
        'min_hold_days': 7,
        'max_hold_days': 35,
        'scanned_universe': scanned_count,
        'stats': stats,
        'current_candidates_count': len(current_candidates),
        'current_candidates': current_candidates
    }

    out_path = "data/swing_trades_results.json"
    with open(out_path, 'w') as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved full results to {out_path}", flush=True)

if __name__ == '__main__':
    run_scanner_and_backtest()
