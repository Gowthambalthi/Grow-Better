"""
scripts/backtest_past_10d.py
Swing Trade Backtest on the Past 10 Trading Days (2026-10-12 to 2026-10-29).
Stitches daily OHLCV with 1m tape data to get continuous daily candles up to yesterday.
Evaluates Support Bounces and Resistance Breakouts triggered in the last 10 sessions.
"""

import os
import sys
import json
import glob
import numpy as np
import pandas as pd
from datetime import datetime

OHLCV_DIR = "data/ohlcv"
TAPE_DIR = "data/ohlcv_1m_tape14"
FILTERED_FILE = "data/universe_filtered.json"

LAST_10_SESSIONS = [
    '2026-10-12', '2026-10-13', '2026-10-16', '2026-10-19', '2026-10-21',
    '2026-10-23', '2026-10-26', '2026-10-27', '2026-10-28', '2026-10-29'
]

def get_merged_daily_candles(symbol):
    daily_file = os.path.join(OHLCV_DIR, f"{symbol}.json")
    tape_file = os.path.join(TAPE_DIR, f"{symbol}.json")

    daily_candles = []
    if os.path.exists(daily_file):
        try:
            with open(daily_file, 'r') as f:
                daily_candles = json.load(f).get('candles', [])
        except:
            pass

    tape_candles = []
    if os.path.exists(tape_file):
        try:
            with open(tape_file, 'r') as f:
                tape_candles = json.load(f).get('candles', [])
        except:
            pass

    if not daily_candles and not tape_candles:
        return None

    # Resample tape 1m bars into daily bars
    tape_daily = {}
    for bar in tape_candles:
        ts = bar[0]
        dt = ts.split()[0]
        o, h, l, c, v = float(bar[1]), float(bar[2]), float(bar[3]), float(bar[4]), float(bar[5])
        if dt not in tape_daily:
            tape_daily[dt] = {'date': dt, 'o': o, 'h': h, 'l': l, 'c': c, 'v': v}
        else:
            tape_daily[dt]['h'] = max(tape_daily[dt]['h'], h)
            tape_daily[dt]['l'] = min(tape_daily[dt]['l'], l)
            tape_daily[dt]['c'] = c
            tape_daily[dt]['v'] += v

    # Combine: daily candles up to where tape starts, then tape daily
    daily_by_date = {}
    for c in daily_candles:
        daily_by_date[c[0]] = {
            'date': c[0], 'o': float(c[1]), 'h': float(c[2]),
            'l': float(c[3]), 'c': float(c[4]), 'v': float(c[5])
        }

    # Tape daily overrides or appends
    for dt, d_bar in tape_daily.items():
        daily_by_date[dt] = d_bar

    # Sort by date
    merged = [daily_by_date[d] for d in sorted(daily_by_date.keys())]
    if len(merged) < 60:
        return None

    return merged

def run_backtest_past_10d():
    print("=== SWING TRADE BACKTEST: PAST 10 TRADING SESSIONS ===", flush=True)
    print(f"Window: {LAST_10_SESSIONS[0]} to {LAST_10_SESSIONS[-1]} (10 Sessions)", flush=True)

    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]
    print(f"Scanning universe of {len(symbols)} liquid stocks...", flush=True)

    trades = []
    scanned_stocks = 0

    for sym in symbols:
        candles = get_merged_daily_candles(sym)
        if not candles or len(candles) < 60:
            continue

        scanned_stocks += 1
        n = len(candles)
        dates = [c['date'] for c in candles]
        opens = np.array([c['o'] for c in candles])
        highs = np.array([c['h'] for c in candles])
        lows = np.array([c['l'] for c in candles])
        closes = np.array([c['c'] for c in candles])
        vols = np.array([c['v'] for c in candles])

        # Precompute ATR(14)
        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        # Precompute Volume SMA 20
        csum = np.cumsum(vols)
        vol_sma20 = np.zeros(n)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0
        if n > 20:
            vol_sma20[:19] = np.mean(vols[:20])

        # Find signals that occurred in LAST_10_SESSIONS
        for dt_idx, target_dt in enumerate(LAST_10_SESSIONS):
            if target_dt not in dates:
                continue
            i = dates.index(target_dt)
            if i < 40 or i >= n:
                continue

            c = closes[i]
            o = opens[i]
            h = highs[i]
            l = lows[i]
            v = vols[i]
            cur_atr = atr[i]
            rng = h - l

            if cur_atr <= 0 or rng <= 0 or c < 20:
                continue

            vol_mult = (v / vol_sma20[i]) if vol_sma20[i] > 0 else 1.0
            close_pos = (c - l) / rng
            lower_wick = max(0.0, min(o, c) - l) / rng

            # 1. RESISTANCE BREAKOUT
            prior_20h = highs[i - 20 : i]
            res_20 = np.max(prior_20h)
            touches_res = np.sum(prior_20h >= res_20 - 0.4 * cur_atr)
            is_breakout = (
                (c > res_20 + 0.15 * cur_atr) and
                (close_pos >= 0.65) and
                (vol_mult >= 1.4) and
                (touches_res >= 2)
            )

            # 2. SUPPORT BOUNCE
            prior_40l = lows[max(0, i - 40) : i]
            sup_40 = np.min(prior_40l)
            touches_sup = np.sum(prior_40l <= sup_40 + 0.5 * cur_atr)
            is_bounce = (
                (l <= sup_40 + 0.6 * cur_atr) and
                (c > sup_40 + 0.15 * cur_atr) and
                (close_pos >= 0.50) and
                (lower_wick >= 0.20 or c > o) and
                (touches_sup >= 2) and
                (vol_mult >= 0.8)
            )

            if not is_breakout and not is_bounce:
                continue

            stype = 'RESISTANCE_BREAKOUT' if is_breakout else 'SUPPORT_BOUNCE'
            stop = max(res_20 - 0.4 * cur_atr, l) if is_breakout else (sup_40 - 0.35 * cur_atr)
            risk = c - stop
            risk_pct = (risk / c) * 100
            if risk <= 0 or risk_pct > 8.0:
                continue

            entry = c
            target1 = c + 1.5 * risk
            target2 = c + 2.5 * risk

            # Simulate forward to the end of the available dataset (2026-10-29)
            outcome = 'OPEN'
            exit_price = closes[-1]
            exit_date = dates[-1]
            hold_days = (n - 1) - i
            exit_bar = n - 1

            for k in range(i + 1, n):
                cur_l = lows[k]
                cur_h = highs[k]

                # Stop loss check
                if cur_l <= stop:
                    outcome = 'STOP_LOSS'
                    exit_price = stop
                    exit_date = dates[k]
                    hold_days = k - i
                    exit_bar = k
                    break

                # Target check
                if cur_h >= target2:
                    outcome = 'TARGET_HIT'
                    exit_price = target2
                    exit_date = dates[k]
                    hold_days = k - i
                    exit_bar = k
                    break

            ret_pct = ((exit_price - entry) / entry) * 100
            r_net = ((exit_price - entry) / risk) - 0.05  # -0.05R round trip friction

            trades.append({
                'symbol': sym,
                'setup_type': stype,
                'signal_date': target_dt,
                'entry_price': float(entry),
                'stop_loss': float(stop),
                'target1': float(target1),
                'target2': float(target2),
                'risk_pct': float(risk_pct),
                'vol_mult': float(vol_mult),
                'outcome': outcome,
                'exit_price': float(exit_price),
                'exit_date': exit_date,
                'hold_days': int(hold_days),
                'ret_pct': float(ret_pct),
                'r_net': float(r_net),
                'win': bool(r_net > 0)
            })

    print(f"Scanned {scanned_stocks} stocks successfully.", flush=True)
    print(f"Total swing setups triggered in past 10 sessions: {len(trades)}", flush=True)

    if not trades:
        print("No trades triggered in the past 10 sessions.")
        return

    # Results Breakdown
    df_trades = pd.DataFrame(trades)
    
    # 1. Overall stats
    n_total = len(df_trades)
    closed = df_trades[df_trades['outcome'] != 'OPEN']
    open_pos = df_trades[df_trades['outcome'] == 'OPEN']

    print("\n=================== PAST 10-DAY BACKTEST SUMMARY ===================", flush=True)
    print(f"Total Signals Triggered : {n_total}")
    print(f"Closed Positions        : {len(closed)} (Hit Target or Stop)")
    print(f"Active / Open Positions : {len(open_pos)} (Currently Holding)")

    # Performance across all trades (realized + open mark-to-market)
    wins = df_trades[df_trades['win']]
    losses = df_trades[~df_trades['win']]
    win_rate = (len(wins) / n_total) * 100
    avg_r = df_trades['r_net'].mean()
    avg_ret = df_trades['ret_pct'].mean()
    gross_w = wins['r_net'].sum()
    gross_l = abs(losses['r_net'].sum())
    pf = gross_w / gross_l if gross_l > 0 else 0

    print(f"\n[Overall 10-Day Performance]")
    print(f"Win Rate     : {win_rate:.1f}%")
    print(f"Profit Factor: {pf:.2f}")
    print(f"Avg Net R    : {avg_r:+.2f}R")
    print(f"Avg Return   : {avg_ret:+.2f}%")
    print(f"Outcomes     : {df_trades['outcome'].value_counts().to_dict()}")

    # Setup breakdown
    for stype in ['RESISTANCE_BREAKOUT', 'SUPPORT_BOUNCE']:
        sub = df_trades[df_trades['setup_type'] == stype]
        if len(sub) == 0:
            continue
        sub_wins = sub[sub['win']]
        sub_losses = sub[~sub['win']]
        sub_wr = (len(sub_wins) / len(sub)) * 100
        sub_gw = sub_wins['r_net'].sum()
        sub_gl = abs(sub_losses['r_net'].sum())
        sub_pf = sub_gw / sub_gl if sub_gl > 0 else 0
        print(f"\n--- {stype} ({len(sub)} trades) ---")
        print(f"Win Rate     : {sub_wr:.1f}%")
        print(f"Profit Factor: {sub_pf:.2f}")
        print(f"Avg Net R    : {sub['r_net'].mean():+.2f}R")
        print(f"Avg Return   : {sub['ret_pct'].mean():+.2f}%")
        print(f"Outcomes     : {sub['outcome'].value_counts().to_dict()}")

    # Print all trades in detail
    print("\n" + "="*85)
    print(f"{'Symbol':<12} {'Date':<11} {'Setup':<20} {'Entry':<9} {'Exit/LTP':<9} {'SL':<9} {'Tgt2':<9} {'P&L %':<8} {'Hold':<6} {'Outcome'}")
    print("="*85)
    for t in sorted(trades, key=lambda x: x['signal_date']):
        print(f"{t['symbol']:<12} {t['signal_date']:<11} {t['setup_type']:<20} {t['entry_price']:<9.2f} {t['exit_price']:<9.2f} {t['stop_loss']:<9.2f} {t['target2']:<9.2f} {t['ret_pct']:>+6.2f}% {str(t['hold_days'])+'d':<6} {t['outcome']}")

    # Output detailed trades list to JSON
    out_file = 'data/past_10d_backtest.json'
    with open(out_file, 'w') as f:
        json.dump({
            'period': f"{LAST_10_SESSIONS[0]} to {LAST_10_SESSIONS[-1]}",
            'total_trades': n_total,
            'summary': {
                'win_rate': round(win_rate, 1),
                'profit_factor': round(pf, 2),
                'avg_r': round(float(avg_r), 2),
                'avg_ret_pct': round(float(avg_ret), 2)
            },
            'trades': trades
        }, f, indent=2)
    print(f"\nSaved trade ledger to {out_file}", flush=True)

if __name__ == '__main__':
    run_backtest_past_10d()
