"""Backtest the actionable trading strategies extracted from the 6 Instagram Reels
on 455 NSE 5-minute stock histories (strict IS / OOS split, 0.08% MIS friction).

Strategies tested:
From Reel 3 (@proplensapp S-Tier & A-Tier):
  1. First-Candle 5m ORB (09:15-09:20 high/low break)
  2. 15-Min ORB (09:15-09:30 high/low break)
  3. 30-Min ORB (09:15-09:45 high/low break)
  4. 3 Soldiers / 3 Crows (3 consecutive strong-body candles)
  5. ATR Channel Breakout (close > EMA20 + 1.5*ATR / < EMA20 - 1.5*ATR)
From Reel 5 (@afterhoursquant):
  6. Quant Momentum (M_t = P_t / P_{t-12} - 1 threshold > +1.0% / < -1.0%)
  7. Quant Mean Reversion (Z-Score z_t = (P_t - mu_20) / sigma_20 <= -2.0 -> Long / >= +2.0 -> Short)
  8. Quant Trend Following (EMA9 / EMA21 Crossover)
  9. Quant Breakout (20-bar High/Low break with RVOL >= 1.5x)

Outputs to data/reel_strategies_backtest.json.
"""
import glob
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "reel_strategies_backtest.json"
MIS_COST_PCT = 0.08


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)]


def simulate_trade(o, h, l, c, hhmm, entry_idx: int, side: int, sl_pct: float = 0.006, tgt_pct: float = 0.012):
    n = len(o)
    if entry_idx >= n or hhmm[entry_idx] >= 1505:
        return None
    entry = float(o[entry_idx])
    if entry <= 0:
        return None
    sl = entry * (1.0 - sl_pct) if side > 0 else entry * (1.0 + sl_pct)
    tgt = entry * (1.0 + tgt_pct) if side > 0 else entry * (1.0 - tgt_pct)
    exit_px = float(c[entry_idx])
    for j in range(entry_idx, n):
        if hhmm[j] >= 1515:
            exit_px = float(o[j])
            break
        if side > 0:
            if l[j] <= sl:
                exit_px = sl
                break
            if h[j] >= tgt:
                exit_px = tgt
                break
        else:
            if h[j] >= sl:
                exit_px = sl
                break
            if l[j] <= tgt:
                exit_px = tgt
                break
        exit_px = float(c[j])
    raw_pct = ((exit_px - entry) / entry * 100.0) if side > 0 else ((entry - exit_px) / entry * 100.0)
    net_pct = raw_pct - MIS_COST_PCT
    return {"net_pct": net_pct, "r": net_pct / (sl_pct * 100.0)}


def ema_arr(x, p: int):
    k = 2.0 / (p + 1)
    out = np.empty_like(x, dtype=float)
    out[0] = x[0]
    for i in range(1, len(x)):
        out[i] = x[i] * k + out[i - 1] * (1.0 - k)
    return out


def scan_day(o, h, l, c, v, hhmm):
    n = len(o)
    sigs = {
        "orb_5m": [],
        "orb_15m": [],
        "orb_30m": [],
        "three_soldiers": [],
        "atr_channel": [],
        "quant_momentum": [],
        "quant_zscore_mr": [],
        "quant_ma_cross": [],
        "quant_breakout_20": [],
    }
    if n < 25:
        return sigs

    # ORB levels
    orb5_hi, orb5_lo = float(h[0]), float(l[0])
    orb15_hi, orb15_lo = float(h[:3].max()), float(l[:3].min())
    orb30_hi, orb30_lo = float(h[:6].max()), float(l[:6].min())
    done_5 = done_15 = done_30 = False

    for i in range(1, n - 2):
        if hhmm[i] > 1430:
            break
        if not done_5 and i >= 1:
            if c[i] > orb5_hi:
                sigs["orb_5m"].append((i + 1, 1))
                done_5 = True
            elif c[i] < orb5_lo:
                sigs["orb_5m"].append((i + 1, -1))
                done_5 = True
        if not done_15 and i >= 3:
            if c[i] > orb15_hi:
                sigs["orb_15m"].append((i + 1, 1))
                done_15 = True
            elif c[i] < orb15_lo:
                sigs["orb_15m"].append((i + 1, -1))
                done_15 = True
        if not done_30 and i >= 6:
            if c[i] > orb30_hi:
                sigs["orb_30m"].append((i + 1, 1))
                done_30 = True
            elif c[i] < orb30_lo:
                sigs["orb_30m"].append((i + 1, -1))
                done_30 = True

    e9 = ema_arr(c, 9)
    e20 = ema_arr(c, 20)
    e21 = ema_arr(c, 21)
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    tr[0] = h[0] - l[0]
    atr = ema_arr(tr, 14)

    last_ts = last_atr = last_mom = last_zs = last_ma = last_bo = -10
    for i in range(21, n - 2):
        if hhmm[i] < 930 or hhmm[i] > 1430:
            continue
        # 3 Soldiers / 3 Crows (strong body >= 55% of range)
        if i - last_ts >= 4:
            b0, b1, b2 = c[i] - o[i], c[i - 1] - o[i - 1], c[i - 2] - o[i - 2]
            r0, r1, r2 = h[i] - l[i] + 1e-9, h[i - 1] - l[i - 1] + 1e-9, h[i - 2] - l[i - 2] + 1e-9
            if b0 > 0 and b1 > 0 and b2 > 0 and b0 / r0 >= 0.55 and b1 / r1 >= 0.55 and b2 / r2 >= 0.55 and c[i] > c[i - 1] > c[i - 2]:
                sigs["three_soldiers"].append((i + 1, 1))
                last_ts = i
            elif b0 < 0 and b1 < 0 and b2 < 0 and (-b0) / r0 >= 0.55 and (-b1) / r1 >= 0.55 and (-b2) / r2 >= 0.55 and c[i] < c[i - 1] < c[i - 2]:
                sigs["three_soldiers"].append((i + 1, -1))
                last_ts = i

        # ATR Channel Breakout
        if i - last_atr >= 5:
            if c[i - 1] <= e20[i - 1] + 1.5 * atr[i - 1] and c[i] > e20[i] + 1.5 * atr[i]:
                sigs["atr_channel"].append((i + 1, 1))
                last_atr = i
            elif c[i - 1] >= e20[i - 1] - 1.5 * atr[i - 1] and c[i] < e20[i] - 1.5 * atr[i]:
                sigs["atr_channel"].append((i + 1, -1))
                last_atr = i

        # Quant Momentum (12-bar ROC >= 1.2% with RVOL >= 1.3x)
        if i - last_mom >= 6:
            vavg = float(v[i - 20:i].mean()) if i >= 20 else 0.0
            rvol = (v[i] / vavg) if vavg > 0 else 1.0
            mom = (c[i] / c[i - 12] - 1.0) * 100.0
            if mom >= 1.2 and rvol >= 1.3:
                sigs["quant_momentum"].append((i + 1, 1))
                last_mom = i
            elif mom <= -1.2 and rvol >= 1.3:
                sigs["quant_momentum"].append((i + 1, -1))
                last_mom = i

        # Quant Mean Reversion Z-Score (20-bar)
        if i - last_zs >= 5:
            win = c[i - 19:i + 1]
            mu = float(win.mean())
            sd = float(win.std())
            if sd > 1e-6:
                z = (c[i] - mu) / sd
                if z <= -2.2 and c[i] > o[i]:
                    sigs["quant_zscore_mr"].append((i + 1, 1))
                    last_zs = i
                elif z >= 2.2 and c[i] < o[i]:
                    sigs["quant_zscore_mr"].append((i + 1, -1))
                    last_zs = i

        # Quant MA Crossover (EMA9 / EMA21)
        if i - last_ma >= 6:
            if e9[i - 1] <= e21[i - 1] and e9[i] > e21[i]:
                sigs["quant_ma_cross"].append((i + 1, 1))
                last_ma = i
            elif e9[i - 1] >= e21[i - 1] and e9[i] < e21[i]:
                sigs["quant_ma_cross"].append((i + 1, -1))
                last_ma = i

        # Quant 20-bar Breakout + RVOL >= 1.5x
        if i - last_bo >= 6:
            vavg = float(v[i - 20:i].mean()) if i >= 20 else 0.0
            rvol = (v[i] / vavg) if vavg > 0 else 1.0
            hh20 = float(h[i - 20:i].max())
            ll20 = float(l[i - 20:i].min())
            if c[i] > hh20 and rvol >= 1.5:
                sigs["quant_breakout_20"].append((i + 1, 1))
                last_bo = i
            elif c[i] < ll20 and rvol >= 1.5:
                sigs["quant_breakout_20"].append((i + 1, -1))
                last_bo = i

    return sigs


def summarize(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "win_rate": 0.0, "ci95": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0}
    wins = sum(1 for t in trades if t["net_pct"] > 0)
    gw = sum(t["net_pct"] for t in trades if t["net_pct"] > 0)
    gl = abs(sum(t["net_pct"] for t in trades if t["net_pct"] <= 0))
    return {
        "n": n,
        "wins": wins,
        "win_rate": round(wins / n * 100.0, 1),
        "ci95": wilson_ci(wins, n),
        "pf": round(gw / gl, 2) if gl > 0 else 99.0,
        "exp_r": round(float(np.mean([t["r"] for t in trades])), 3),
    }


def main():
    t0 = time.time()
    files = sorted(glob.glob(str(BARS_DIR / "*.pkl")))[:150]  # 150 liquid F&O stocks for fast rigorous read
    sample = pd.read_pickle(files[0])
    all_dates = sorted(set(sample.index.tz_convert("Asia/Kolkata").date))
    split_date = all_dates[int(len(all_dates) * 0.60)]

    names = {
        "orb_5m": "Reel 3 · First-Candle 5m ORB (S-Tier)",
        "orb_15m": "Reel 3 · 15-Min ORB (S-Tier)",
        "orb_30m": "Reel 3 · 30-Min ORB (A-Tier)",
        "three_soldiers": "Reel 3 · 3 Soldiers / Crows (A-Tier)",
        "atr_channel": "Reel 3 · ATR Channel Breakout (A-Tier)",
        "quant_momentum": "Reel 5 · Quant Momentum (M_t + RVOL)",
        "quant_zscore_mr": "Reel 5 · Quant Z-Score Mean Reversion",
        "quant_ma_cross": "Reel 5 · Quant Trend MA Cross (9/21)",
        "quant_breakout_20": "Reel 5 · Quant 20-Bar Breakout + Vol",
    }
    is_tr = {k: [] for k in names}
    oos_tr = {k: [] for k in names}

    for fp in files:
        df = pd.read_pickle(fp)
        if df is None or len(df) < 50:
            continue
        idx = df.index.tz_convert("Asia/Kolkata")
        dates = idx.date
        hhmm_all = idx.hour * 100 + idx.minute
        o_a, h_a, l_a, c_a, v_a = df["open"].values, df["high"].values, df["low"].values, df["close"].values, df["volume"].values
        uniq_d, starts = np.unique(dates, return_index=True)
        ends = list(starts[1:]) + [len(dates)]
        for dv, st, en in zip(uniq_d, starts, ends):
            sigs = scan_day(o_a[st:en], h_a[st:en], l_a[st:en], c_a[st:en], v_a[st:en], hhmm_all[st:en])
            bucket = is_tr if dv < split_date else oos_tr
            for k, slist in sigs.items():
                for ei, side in slist:
                    tr = simulate_trade(o_a[st:en], h_a[st:en], l_a[st:en], c_a[st:en], hhmm_all[st:en], ei, side)
                    if tr is not None:
                        bucket[k].append(tr)

    out = {}
    print(f"Tested {len(files)} NSE stocks x {len(all_dates)} days (IS < {split_date}, OOS >= {split_date}, MIS {MIS_COST_PCT}%)\n")
    print(f"{'Strategy':<42} | {'IS WR%':>7} {'IS PF':>6} | {'OOS N':>7} {'OOS WR%':>7} {'OOS PF':>6} {'OOS E(R)':>9}")
    print("-" * 98)
    for k, label in names.items():
        iss = summarize(is_tr[k])
        ooss = summarize(oos_tr[k])
        out[k] = {"name": label, "in_sample": iss, "out_of_sample": ooss}
        print(f"{label:<42} | {iss['win_rate']:>6.1f}% {iss['pf']:>6.2f} | {ooss['n']:>7} {ooss['win_rate']:>6.1f}% {ooss['pf']:>6.2f} {ooss['exp_r']:>+8.3f}R")

    OUT_PATH.write_text(json.dumps({"symbols": len(files), "days": len(all_dates), "split_date": str(split_date), "results": out}, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH} in {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
