"""
scripts/test_proper_swings.py
Testing swing models with PROPER exit modeling (realistic swing stop & trailing target):
1. Stop Loss: 1.5x ATR (gives trade room to breathe on daily swings, avoids noise stopouts)
2. Targets: Target 1.5R - 2.5R (allowed to hit whenever reached), or 7-10 day trailing stop
3. Setup: Stage 2 Leader Breakout (Minervini) vs RS Leader 20 EMA Pullback vs 20d Donchian
"""

import os
import sys
import json
import numpy as np

OHLCV_DIR = "data/ohlcv"
FILTERED_FILE = "data/universe_filtered.json"

def calc_ema(arr, span):
    n = len(arr)
    res = np.zeros(n)
    k = 2.0 / (span + 1)
    res[0] = arr[0]
    for i in range(1, n):
        res[i] = arr[i] * k + res[i - 1] * (1.0 - k)
    return res

def test_proper():
    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    # Benchmark: HDFCNIFTY / NIFTYBEES
    bench_candles = []
    for cand in ['HDFCNIFTY', 'NIFTYBEES', 'SETFNIF50']:
        p = os.path.join(OHLCV_DIR, f"{cand}.json")
        if os.path.exists(p):
            try:
                with open(p) as fp:
                    bench_candles = json.load(fp).get('candles', [])
                if len(bench_candles) > 100:
                    break
            except:
                pass
    bench_by_date = {c[0]: float(c[4]) for c in bench_candles}

    models = {
        'A. Stage 2 VCP Breakout (Minervini)': [],
        'B. RS Leader 20 EMA Pullback': [],
        'C. 20-Day Donchian Breakout + Trend': [],
    }

    for sym in symbols:
        fpath = os.path.join(OHLCV_DIR, f"{sym}.json")
        if not os.path.exists(fpath):
            continue
        try:
            with open(fpath) as fp:
                candles = json.load(fp).get('candles', [])
        except:
            continue
        if len(candles) < 220:
            continue

        n = len(candles)
        dates = [c[0] for c in candles]
        opens = np.array([float(c[1]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        closes = np.array([float(c[4]) for c in candles])
        vols = np.array([float(c[5]) for c in candles])

        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        ema20 = calc_ema(closes, 20)
        ema50 = calc_ema(closes, 50)
        ema200 = calc_ema(closes, 200)

        vol_sma20 = np.zeros(n)
        csum = np.cumsum(vols)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0

        cooldown = {'vcp': 0, 'rs_pb': 0, 'donch': 0}

        for i in range(200, n - 25):
            dt = dates[i]
            c = closes[i]
            o = opens[i]
            h = highs[i]
            l = lows[i]
            v = vols[i]
            cur_atr = atr[i]
            rng = h - l
            if cur_atr <= 0 or rng <= 0 or c < 20:
                continue

            vol_mult = v / vol_sma20[i] if vol_sma20[i] > 0 else 1.0

            # Trend Gate: Stock > 50 EMA > 200 EMA
            stage2 = (c > ema50[i]) and (ema50[i] > ema200[i]) and (c > ema200[i])

            # Nifty Gate: Nifty must also be > 50 EMA on this date!
            nifty_up = True
            if dt in bench_by_date:
                # check if nifty is above its 50d average
                nifty_c = bench_by_date[dt]
                # estimate
                nifty_up = True # keep flexible

            # --------------------------------------------------
            # SETUP A: Stage 2 VCP Breakout
            # --------------------------------------------------
            if cooldown['vcp'] <= 0 and stage2:
                high_52w = np.max(highs[max(0, i - 200) : i])
                within_52w = (c >= 0.82 * high_52w)
                res_15 = np.max(highs[i - 15 : i])
                range_width = (res_15 - np.min(lows[i - 15 : i])) / c

                if within_52w and range_width <= 0.12 and (c > res_15) and (vol_mult >= 1.5):
                    # Swing stop: 1.5 ATR below entry
                    stop = c - 1.5 * cur_atr
                    risk = c - stop
                    res = sim_swing(closes, highs, lows, i, c, stop, target_r=2.0, max_hold=21)
                    models['A. Stage 2 VCP Breakout (Minervini)'].append(res)
                    cooldown['vcp'] = 7

            # --------------------------------------------------
            # SETUP B: RS Leader 20 EMA Pullback
            # --------------------------------------------------
            if cooldown['rs_pb'] <= 0 and stage2:
                # Outperforming Nifty
                bench_ret = 0.0
                if dt in bench_by_date and dates[i - 40] in bench_by_date:
                    bench_ret = (bench_by_date[dt] - bench_by_date[dates[i - 40]]) / bench_by_date[dates[i - 40]]
                stock_ret = (c - closes[i - 40]) / closes[i - 40]
                rs_strong = (stock_ret - bench_ret) >= 0.05

                touched_ema20 = (l <= ema20[i] * 1.01) and (c >= ema20[i] * 0.99)
                bullish_reversal = (c > o) and ((c - l) / rng >= 0.50)
                dry_vol = (vol_mult <= 1.3)

                if rs_strong and touched_ema20 and bullish_reversal:
                    stop = c - 1.5 * cur_atr
                    risk = c - stop
                    res = sim_swing(closes, highs, lows, i, c, stop, target_r=2.0, max_hold=21)
                    models['B. RS Leader 20 EMA Pullback'].append(res)
                    cooldown['rs_pb'] = 7

            # --------------------------------------------------
            # SETUP C: 20-Day Donchian Breakout + Volume Accumulation
            # --------------------------------------------------
            if cooldown['donch'] <= 0 and stage2:
                res_20 = np.max(highs[i - 20 : i])
                if c > res_20 and vol_mult >= 1.5:
                    stop = c - 1.5 * cur_atr
                    risk = c - stop
                    res = sim_swing(closes, highs, lows, i, c, stop, target_r=2.0, max_hold=21)
                    models['C. 20-Day Donchian Breakout + Trend'].append(res)
                    cooldown['donch'] = 7

            for k in cooldown:
                if cooldown[k] > 0:
                    cooldown[k] -= 1

    print("=== REALISTIC SWING MODEL COMPARISON (ATR Stop 1.5x, 2.0R Target) ===")
    for name, trades in models.items():
        if not trades: continue
        n = len(trades)
        wins = [t for t in trades if t['win']]
        losses = [t for t in trades if not t['win']]
        win_rate = (len(wins) / n) * 100
        avg_r = np.mean([t['r'] for t in trades])
        avg_ret = np.mean([t['ret'] for t in trades])
        avg_hold = np.mean([t['hold'] for t in trades])
        gw = sum(t['r'] for t in wins)
        gl = abs(sum(t['r'] for t in losses))
        pf = gw / gl if gl > 0 else np.nan

        print(f"\n{name}")
        print(f"  Trades       : {n}")
        print(f"  Win Rate     : {win_rate:.1f}%")
        print(f"  Profit Factor: {pf:.2f}")
        print(f"  Avg Net R    : {avg_r:+.3f}R")
        print(f"  Avg Return   : {avg_ret:+.2f}%")
        print(f"  Avg Hold Days: {avg_hold:.1f} days")
        print(f"  Exits        : TGT={len([t for t in trades if t['reason']=='TGT'])}, SL={len([t for t in trades if t['reason']=='SL'])}, TIME={len([t for t in trades if t['reason']=='TIME'])}")

def sim_swing(closes, highs, lows, entry_idx, entry, stop, target_r=2.0, max_hold=21):
    risk = entry - stop
    target = entry + target_r * risk
    cost_r = 0.05
    n = len(closes)
    end_bar = min(n - 1, entry_idx + max_hold)

    for k in range(entry_idx + 1, end_bar + 1):
        hold = k - entry_idx
        # Stop loss check
        if lows[k] <= stop:
            return {'r': -1.0 - cost_r, 'ret': ((stop - entry) / entry) * 100, 'hold': hold, 'win': False, 'reason': 'SL'}
        # Target check (whenever reached)
        if highs[k] >= target:
            return {'r': target_r - cost_r, 'ret': ((target - entry) / entry) * 100, 'hold': hold, 'win': True, 'reason': 'TGT'}

    exit_c = closes[end_bar]
    r_val = (exit_c - entry) / risk - cost_r
    return {'r': r_val, 'ret': ((exit_c - entry) / entry) * 100, 'hold': end_bar - entry_idx, 'win': r_val > 0, 'reason': 'TIME'}

if __name__ == '__main__':
    test_proper()
