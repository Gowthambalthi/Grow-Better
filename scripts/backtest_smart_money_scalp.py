"""Scalping backtest of Smart Money Concepts (Liquidity Sweep, Order Blocks, FVG, BOS, CHoCH)
on 5-minute NSE F&O / Nifty 500 bars with strict In-Sample / Out-of-Sample split and MIS friction.

Outputs results to data/smart_money_scalp_backtest.json.
"""
import glob
import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "smart_money_scalp_backtest.json"

MIS_COST_PCT = 0.08  # 0.08% round-trip NSE/Zerodha MIS intraday friction (STT + exchange + GST + stamp + slippage)


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1))


def mean_ci(vals, z: float = 1.96):
    n = len(vals)
    if n < 2:
        m = float(np.mean(vals)) if n == 1 else 0.0
        return (round(m, 3), round(m, 3))
    arr = np.asarray(vals, dtype=float)
    m = float(arr.mean())
    se = float(arr.std(ddof=1)) / math.sqrt(n)
    return (round(m - z * se, 3), round(m + z * se, 3))


def simulate_scalp(o, h, l, c, hhmm, entry_idx: int, side: int, sl_pct: float = 0.005, tgt_pct: float = 0.010):
    """Simulate causal scalping trade from entry_idx (open of signal+1 bar) up to 15:15 IST."""
    n = len(o)
    if entry_idx >= n or hhmm[entry_idx] >= 1510:
        return None
    entry = float(o[entry_idx])
    if entry <= 0:
        return None
    if side > 0:
        sl = entry * (1.0 - sl_pct)
        tgt = entry * (1.0 + tgt_pct)
    else:
        sl = entry * (1.0 + sl_pct)
        tgt = entry * (1.0 - tgt_pct)

    exit_px = float(c[entry_idx])
    exit_reason = "EOD"
    for j in range(entry_idx, n):
        if hhmm[j] >= 1515:
            exit_px = float(o[j])
            exit_reason = "EOD"
            break
        if side > 0:
            if l[j] <= sl:
                exit_px = sl
                exit_reason = "SL"
                break
            if h[j] >= tgt:
                exit_px = tgt
                exit_reason = "TARGET"
                break
        else:
            if h[j] >= sl:
                exit_px = sl
                exit_reason = "SL"
                break
            if l[j] <= tgt:
                exit_px = tgt
                exit_reason = "TARGET"
                break
        exit_px = float(c[j])

    raw_pct = ((exit_px - entry) / entry * 100.0) if side > 0 else ((entry - exit_px) / entry * 100.0)
    net_pct = raw_pct - MIS_COST_PCT
    r_mult = net_pct / (sl_pct * 100.0)
    return {"net_pct": net_pct, "r": r_mult, "reason": exit_reason}


def scan_day_smc(o, h, l, c, hhmm, pdh: float, pdl: float):
    """Causal per-day Smart Money Concepts signal scanner on 5m bars."""
    n = len(o)
    signals = {
        "sweep": [],
        "obTested": [],
        "obBroken": [],
        "fvg": [],
        "bos": [],
        "choch": [],
    }
    if n < 12:
        return signals

    # 1) Liquidity Sweep (PDH/PDL wick through level & close back inside, 09:30-14:45)
    swept_pdh = False
    swept_pdl = False
    if pdh > 0 and pdl > 0:
        for i in range(3, n - 2):
            if hhmm[i] < 930 or hhmm[i] > 1445:
                continue
            if not swept_pdh and h[i] > pdh and c[i] < pdh:
                swept_pdh = True
                signals["sweep"].append((i + 1, -1))
            if not swept_pdl and l[i] < pdl and c[i] > pdl:
                swept_pdl = True
                signals["sweep"].append((i + 1, 1))

    # 2) Fair Value Gaps (FVG) formed, 09:30-14:45
    last_fvg_i = -10
    for i in range(4, n - 2):
        if hhmm[i] < 930 or hhmm[i] > 1445 or i - last_fvg_i < 3:
            continue
        if l[i] > h[i - 2]:
            last_fvg_i = i
            signals["fvg"].append((i + 1, 1))
        elif h[i] < l[i - 2]:
            last_fvg_i = i
            signals["fvg"].append((i + 1, -1))

    # 3) Causal Swing Pivots (swing=2 -> confirmed at p + 2), BOS, CHoCH, and Order Blocks
    swing_highs = []  # (confirm_i, px)
    swing_lows = []   # (confirm_i, px)
    for p in range(2, n - 3):
        if h[p] > h[p - 1] and h[p] > h[p - 2] and h[p] >= h[p + 1] and h[p] >= h[p + 2]:
            swing_highs.append((p + 2, float(h[p])))
        if l[p] < l[p - 1] and l[p] < l[p - 2] and l[p] <= l[p + 1] and l[p] <= l[p + 2]:
            swing_lows.append((p + 2, float(l[p])))

    trend = 0  # +1 bull, -1 bear
    last_sh = None
    last_sl = None
    sh_ptr = 0
    sl_ptr = 0
    active_obs = []  # dicts: dir, lo, hi, tested, broken
    last_bos_i = -10
    last_choch_i = -10

    for i in range(4, n - 2):
        while sh_ptr < len(swing_highs) and swing_highs[sh_ptr][0] <= i:
            last_sh = swing_highs[sh_ptr][1]
            sh_ptr += 1
        while sl_ptr < len(swing_lows) and swing_lows[sl_ptr][0] <= i:
            last_sl = swing_lows[sl_ptr][1]
            sl_ptr += 1

        # Check active Order Blocks (formed before bar i) for causal Test or Break
        for ob in active_obs:
            if ob["broken"] or hhmm[i] < 930 or hhmm[i] > 1445:
                continue
            s = ob["dir"]
            if s > 0:
                if c[i] < ob["lo"]:
                    ob["broken"] = True
                    signals["obBroken"].append((i + 1, -1))
                elif not ob["tested"] and l[i] <= ob["hi"] and c[i] > o[i]:
                    ob["tested"] = True
                    signals["obTested"].append((i + 1, 1))
            else:
                if c[i] > ob["hi"]:
                    ob["broken"] = True
                    signals["obBroken"].append((i + 1, 1))
                elif not ob["tested"] and h[i] >= ob["lo"] and c[i] < o[i]:
                    ob["tested"] = True
                    signals["obTested"].append((i + 1, -1))

        # Check BOS / CHoCH
        broke_dir = 0
        if last_sh is not None and c[i] > last_sh:
            broke_dir = 1
            last_sh = None
        elif last_sl is not None and c[i] < last_sl:
            broke_dir = -1
            last_sl = None

        if broke_dir != 0 and 930 <= hhmm[i] <= 1445:
            is_choch = (trend != 0 and trend != broke_dir)
            trend = broke_dir
            if is_choch and i - last_choch_i >= 3:
                last_choch_i = i
                signals["choch"].append((i + 1, broke_dir))
            elif not is_choch and i - last_bos_i >= 3:
                last_bos_i = i
                signals["bos"].append((i + 1, broke_dir))

            # Form causal Order Block: last opposite-colour candle before impulse
            for m in range(i - 1, max(i - 12, 0), -1):
                if (c[m] < o[m]) if broke_dir > 0 else (c[m] > o[m]):
                    active_obs.append({
                        "dir": broke_dir,
                        "lo": float(l[m]),
                        "hi": float(h[m]),
                        "tested": False,
                        "broken": False,
                    })
                    break

    return signals


def summarize(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "win_rate": 0.0, "wilson_ci_95": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_r_ci_95": [0.0, 0.0], "avg_net_pct": 0.0}
    wins = sum(1 for t in trades if t["net_pct"] > 0)
    gw = sum(t["net_pct"] for t in trades if t["net_pct"] > 0)
    gl = abs(sum(t["net_pct"] for t in trades if t["net_pct"] <= 0))
    pf = round(gw / gl, 2) if gl > 0 else 99.0
    rs = [t["r"] for t in trades]
    return {
        "n": n,
        "wins": wins,
        "win_rate": round(wins / n * 100.0, 1),
        "wilson_ci_95": list(wilson_ci(wins, n)),
        "pf": pf,
        "exp_r": round(float(np.mean(rs)), 3),
        "exp_r_ci_95": list(mean_ci(rs)),
        "avg_net_pct": round(float(np.mean([t["net_pct"] for t in trades])), 3),
    }


def main():
    t0 = time.time()
    files = sorted(glob.glob(str(BARS_DIR / "*.pkl")))
    print(f"Found {len(files)} 5m symbol files in {BARS_DIR}")

    # Collect all dates from a benchmark file to define strict IS / OOS split
    sample = pd.read_pickle(files[0])
    all_dates = sorted(set(sample.index.tz_convert("Asia/Kolkata").date))
    split_idx = int(len(all_dates) * 0.60)
    split_date = all_dates[split_idx]
    print(f"Date range: {all_dates[0]} .. {all_dates[-1]} ({len(all_dates)} days). IS < {split_date}, OOS >= {split_date}")

    configs = [
        ("2R (SL 0.5% / Tgt 1.0%)", 0.005, 0.010),
        ("1.5R (SL 0.5% / Tgt 0.75%)", 0.005, 0.0075),
    ]
    names = {
        "sweep": "Liquidity Sweep (PDH/PDL)",
        "obTested": "Order Block Tested (Bounce)",
        "obBroken": "Order Block Broken (Breakout)",
        "fvg": "Fair Value Gap (FVG)",
        "bos": "Break of Structure (BOS)",
        "choch": "Change of Character (CHoCH)",
    }

    results = {}
    for cfg_name, sl_pct, tgt_pct in configs:
        is_trades = {k: [] for k in names}
        oos_trades = {k: [] for k in names}

        for fp in files:
            try:
                df = pd.read_pickle(fp)
            except Exception:
                continue
            if df is None or len(df) < 50:
                continue
            idx_ist = df.index.tz_convert("Asia/Kolkata")
            dates = idx_ist.date
            hhmm_all = idx_ist.hour * 100 + idx_ist.minute
            o_all = df["open"].values
            h_all = df["high"].values
            l_all = df["low"].values
            c_all = df["close"].values

            # Group slices by date
            uniq_dates, starts = np.unique(dates, return_index=True)
            ends = list(starts[1:]) + [len(dates)]
            prev_h, prev_l = 0.0, 0.0

            for d_val, st, en in zip(uniq_dates, starts, ends):
                if en - st < 15:
                    prev_h = float(h_all[st:en].max())
                    prev_l = float(l_all[st:en].min())
                    continue
                sigs = scan_day_smc(o_all[st:en], h_all[st:en], l_all[st:en], c_all[st:en], hhmm_all[st:en], prev_h, prev_l)
                bucket = is_trades if d_val < split_date else oos_trades
                for k, sig_list in sigs.items():
                    for entry_i, side in sig_list:
                        tr = simulate_scalp(o_all[st:en], h_all[st:en], l_all[st:en], c_all[st:en], hhmm_all[st:en], entry_i, side, sl_pct, tgt_pct)
                        if tr is not None:
                            bucket[k].append(tr)
                prev_h = float(h_all[st:en].max())
                prev_l = float(l_all[st:en].min())

        results[cfg_name] = {}
        print(f"\n=== {cfg_name} (MIS cost {MIS_COST_PCT}% round-trip) ===")
        print(f"{'Strategy':<30} | {'IS N':>7} {'IS WR%':>7} {'IS PF':>6} | {'OOS N':>7} {'OOS WR%':>7} {'95% CI':>14} {'OOS PF':>6} {'OOS E(R)':>9}")
        print("-" * 105)
        for k, label in names.items():
            is_s = summarize(is_trades[k])
            oos_s = summarize(oos_trades[k])
            results[cfg_name][k] = {"name": label, "in_sample": is_s, "out_of_sample": oos_s}
            ci_str = f"[{oos_s['wilson_ci_95'][0]}%, {oos_s['wilson_ci_95'][1]}%]"
            print(f"{label:<30} | {is_s['n']:>7} {is_s['win_rate']:>6.1f}% {is_s['pf']:>6.2f} | {oos_s['n']:>7} {oos_s['win_rate']:>6.1f}% {ci_str:>14} {oos_s['pf']:>6.2f} {oos_s['exp_r']:>+8.3f}R")

    payload = {
        "symbols": len(files),
        "days": len(all_dates),
        "split_date": str(split_date),
        "mis_cost_pct": MIS_COST_PCT,
        "elapsed_sec": round(time.time() - t0, 1),
        "results": results,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH} in {payload['elapsed_sec']}s")


if __name__ == "__main__":
    main()
