"""
scripts/test_hold_durations.py
Test returns by hold duration: 3, 5, 7, 10, 14, 21, 28 days
"""
import os
import json
import numpy as np

OHLCV_DIR = "data/ohlcv"
FILTERED_FILE = "data/universe_filtered.json"

def main():
    with open(FILTERED_FILE, 'r') as f:
        symbols = [s['symbol'] for s in json.load(f).get('stocks', [])]

    hold_periods = [3, 5, 7, 10, 14, 21, 28]
    stats_breakout = {d: [] for d in hold_periods}
    stats_bounce = {d: [] for d in hold_periods}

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
        closes = np.array([float(c[4]) for c in candles])
        highs = np.array([float(c[2]) for c in candles])
        lows = np.array([float(c[3]) for c in candles])
        opens = np.array([float(c[1]) for c in candles])
        vols = np.array([float(c[5]) for c in candles])

        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr = np.zeros(n)
        atr[13] = np.mean(tr[:14])
        for i in range(14, n):
            atr[i] = (atr[i - 1] * 13 + tr[i]) / 14

        vol_sma20 = np.zeros(n)
        csum = np.cumsum(vols)
        vol_sma20[19:] = (csum[19:] - csum[:-19] + vols[:-19]) / 20.0

        for i in range(205, n - 29):
            c = closes[i]
            cur_atr = atr[i]
            rng = highs[i] - lows[i]
            if cur_atr <= 0 or rng <= 0 or c < 20:
                continue

            vol_mult = vols[i] / vol_sma20[i] if vol_sma20[i] > 0 else 1.0
            close_pos = (c - lows[i]) / rng
            lower_wick = max(0.0, min(opens[i], c) - lows[i]) / rng

            prior_20h = highs[i - 20 : i]
            res_20 = np.max(prior_20h)
            is_breakout = (c > res_20 + 0.15 * cur_atr) and (close_pos >= 0.65) and (vol_mult >= 1.4)

            prior_40l = lows[max(0, i - 40) : i]
            sup_40 = np.min(prior_40l)
            is_bounce = (lows[i] <= sup_40 + 0.6 * cur_atr) and (c > sup_40 + 0.15 * cur_atr) and (close_pos >= 0.50) and (lower_wick >= 0.20 or c > opens[i])

            if not is_breakout and not is_bounce:
                continue

            stype = 'breakout' if is_breakout else 'bounce'
            stop = max(res_20 - 0.4 * cur_atr, lows[i]) if is_breakout else (sup_40 - 0.35 * cur_atr)
            risk = c - stop
            if risk <= 0 or (risk / c) > 0.08:
                continue

            # Check forward returns at each hold period
            for hp in hold_periods:
                end_k = i + hp
                # Check if stopped out before hp
                stopped = False
                for k in range(i + 1, end_k + 1):
                    if lows[k] <= stop:
                        stopped = True
                        break
                if stopped:
                    r_val = -1.05  # -1R - friction
                    ret = ((stop - c) / c) * 100
                else:
                    exit_price = closes[end_k]
                    r_val = ((exit_price - c) / risk) - 0.05
                    ret = ((exit_price - c) / c) * 100

                target_dict = stats_breakout if stype == 'breakout' else stats_bounce
                target_dict[hp].append({'r': r_val, 'ret': ret, 'win': r_val > 0})

    print("=== PERFORMANCE BY HOLDING DURATION ===")
    print("\n1. RESISTANCE BREAKOUTS:")
    print(f"{'Hold Days':<10} | {'Trades':<7} | {'Win %':<7} | {'Profit Factor':<13} | {'Avg Net R':<10} | {'Avg Return':<10}")
    print("-" * 65)
    for hp in hold_periods:
        arr = stats_breakout[hp]
        if not arr: continue
        wins = [x for x in arr if x['win']]
        losses = [x for x in arr if not x['win']]
        win_pct = len(wins) / len(arr) * 100
        g_w = sum(x['r'] for x in wins)
        g_l = abs(sum(x['r'] for x in losses))
        pf = g_w / g_l if g_l > 0 else 0
        avg_r = np.mean([x['r'] for x in arr])
        avg_ret = np.mean([x['ret'] for x in arr])
        print(f"{hp:<10} | {len(arr):<7} | {win_pct:>5.1f}% | {pf:>13.2f} | {avg_r:>+9.3f}R | {avg_ret:>+9.2f}%")

    print("\n2. SUPPORT BOUNCES:")
    print(f"{'Hold Days':<10} | {'Trades':<7} | {'Win %':<7} | {'Profit Factor':<13} | {'Avg Net R':<10} | {'Avg Return':<10}")
    print("-" * 65)
    for hp in hold_periods:
        arr = stats_bounce[hp]
        if not arr: continue
        wins = [x for x in arr if x['win']]
        losses = [x for x in arr if not x['win']]
        win_pct = len(wins) / len(arr) * 100
        g_w = sum(x['r'] for x in wins)
        g_l = abs(sum(x['r'] for x in losses))
        pf = g_w / g_l if g_l > 0 else 0
        avg_r = np.mean([x['r'] for x in arr])
        avg_ret = np.mean([x['ret'] for x in arr])
        print(f"{hp:<10} | {len(arr):<7} | {win_pct:>5.1f}% | {pf:>13.2f} | {avg_r:>+9.3f}R | {avg_ret:>+9.2f}%")

if __name__ == '__main__':
    main()
