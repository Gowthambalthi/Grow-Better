"""
Multi-Timeframe (1H + 5m) Liquidity Sweep & Base Exit/RVOL Backtest
===================================================================
Evaluates across all 5m NSE equity PKLs in vendor/market-lab/data/bars/5m/*.pkl:
1. 1H + 5m MTF Liquidity Sweep (1H swing highs/lows + PDH/PDL, 5m sweep & close back inside)
   - Tests Target = 1.0R, 1.5R, 2.0R
   - Tests RVOL = All, >= 1.5x, >= 2.0x, >= 2.5x
   - Tests Candle = Any Rejection vs Wick >= 50%
2. 15m PDH/PDL Base Sweep (Wick >= 50% / 60%)
   - Tests Target = 1.0R vs 1.5R vs 2.0R and RVOL >= 1.5x / 2.0x to diagnose EOD_1515 exits

Deducts 0.06% Zerodha MIS round-trip friction.
Splits dates into 60% In-Sample (Train) / 40% Out-of-Sample (Holdout).
Reports 95% Wilson CI on Win Rate and 95% CI on Expectancy E(R).
"""

import glob
import json
import math
import os
import pickle
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "backtest_1h_5m_sweep.json"
FRICTION_PCT = 0.0006  # 0.06% Zerodha MIS round-trip


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2))


def mean_ci(vals, z: float = 1.96):
    n = len(vals)
    if n <= 1:
        m = float(vals[0]) if n == 1 else 0.0
        return (round(m, 4), round(m, 4), round(m, 4))
    arr = np.array(vals, dtype=float)
    m = float(arr.mean())
    se = float(arr.std(ddof=1)) / math.sqrt(n)
    return (round(m, 4), round(m - z * se, 4), round(m + z * se, 4))


def summarize_trades(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0}
    r_vals = [t["r_net"] for t in trades]
    wins = sum(1 for r in r_vals if r > 0)
    gross_win = sum(r for r in r_vals if r > 0)
    gross_loss = abs(sum(r for r in r_vals if r < 0))
    pf = round(gross_win / gross_loss, 3) if gross_loss > 1e-9 else (99.0 if gross_win > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci(r_vals)
    eod_pct = round(sum(1 for t in trades if t["reason"] == "EOD_1515") / n * 100, 1)
    tgt_pct = round(sum(1 for t in trades if t["reason"] == "TARGET") / n * 100, 1)
    sl_pct = round(sum(1 for t in trades if t["reason"] == "SL") / n * 100, 1)
    return {
        "n": n,
        "wins": wins,
        "wr_pct": wr,
        "wr_ci95": [w_lo, w_hi],
        "pf": pf,
        "e_r": er,
        "e_r_ci95": [er_lo, er_hi],
        "tgt_pct": tgt_pct,
        "sl_pct": sl_pct,
        "eod_pct": eod_pct,
    }


def load_5m_df(pkl_path: str):
    with open(pkl_path, "rb") as f:
        df = pickle.load(f)
    if df is None or len(df) < 100:
        return None
    idx = pd.to_datetime(df.index, utc=True).tz_convert("Asia/Kolkata").tz_localize(None)
    df = df.copy()
    df.index = idx
    df = df[~df.index.duplicated(keep="first")].sort_index()
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")
    df = df[(df["time"] >= "09:15") & (df["time"] <= "15:25")]
    return df


def simulate_exit(bars_after, side: str, entry: float, sl: float, target: float):
    risk = abs(entry - sl)
    if risk <= 1e-6 or entry <= 0:
        return None
    exit_px = entry
    reason = "EOD_1515"
    for _, b in bars_after.iterrows():
        if b["time"] > "15:15":
            break
        hi = float(b["high"])
        lo = float(b["low"])
        cl = float(b["close"])
        if side == "LONG":
            if lo <= sl:
                exit_px, reason = sl, "SL"
                break
            if hi >= target:
                exit_px, reason = target, "TARGET"
                break
        else:
            if hi >= sl:
                exit_px, reason = sl, "SL"
                break
            if lo <= target:
                exit_px, reason = target, "TARGET"
                break
        exit_px = cl
    raw_ret = (exit_px - entry) / entry if side == "LONG" else (entry - exit_px) / entry
    net_ret = raw_ret - FRICTION_PCT
    net_pnl_px = net_ret * entry
    r_net = net_pnl_px / risk
    return {"r_net": r_net, "reason": reason}


def run():
    files = sorted(glob.glob(str(BARS_DIR / "*.pkl")))
    print(f"Found {len(files)} 5m PKL files")

    # Collect all dates to establish 60/40 IS/OOS split
    all_dates = set()
    dfs = {}
    for fp in files:
        sym = Path(fp).stem
        try:
            df = load_5m_df(fp)
            if df is not None and len(df) >= 200:
                dfs[sym] = df
                all_dates.update(df["date"].unique())
        except Exception:
            continue

    sorted_dates = sorted(all_dates)
    split_idx = int(len(sorted_dates) * 0.60)
    split_date = sorted_dates[split_idx]
    print(f"Loaded {len(dfs)} stocks | Dates: {sorted_dates[0]} to {sorted_dates[-1]} ({len(sorted_dates)} days) | OOS >= {split_date}")

    # Configs for 1H+5m MTF Sweep
    mtf_configs = [
        ("MTF_1H5M_All_1.0R", 0.0, 0.0, 1.0),
        ("MTF_1H5M_All_1.5R", 0.0, 0.0, 1.5),
        ("MTF_1H5M_All_2.0R", 0.0, 0.0, 2.0),
        ("MTF_1H5M_RVOL15_1.0R", 1.5, 0.0, 1.0),
        ("MTF_1H5M_RVOL15_1.5R", 1.5, 0.0, 1.5),
        ("MTF_1H5M_RVOL20_1.0R", 2.0, 0.0, 1.0),
        ("MTF_1H5M_RVOL20_1.5R", 2.0, 0.0, 1.5),
        ("MTF_1H5M_RVOL25_1.5R", 2.5, 0.0, 1.5),
        ("MTF_1H5M_Wick50_RVOL15_1.0R", 1.5, 0.50, 1.0),
        ("MTF_1H5M_Wick50_RVOL15_1.5R", 1.5, 0.50, 1.5),
        ("MTF_1H5M_Wick50_RVOL20_1.5R", 2.0, 0.50, 1.5),
    ]
    # Configs for 15m Base PDH/PDL Sweep
    base_configs = [
        ("BASE15_Wick50_RVOL15_1.0R", 1.5, 0.50, 1.0),
        ("BASE15_Wick50_RVOL15_1.5R", 1.5, 0.50, 1.5),
        ("BASE15_Wick50_RVOL15_2.0R", 1.5, 0.50, 2.0),
        ("BASE15_Wick60_RVOL15_1.0R", 1.5, 0.60, 1.0),
        ("BASE15_Wick60_RVOL15_1.5R", 1.5, 0.60, 1.5),
        ("BASE15_Wick60_RVOL15_2.0R", 1.5, 0.60, 2.0),
        ("BASE15_Wick60_RVOL20_1.0R", 2.0, 0.60, 1.0),
        ("BASE15_Wick60_RVOL20_1.5R", 2.0, 0.60, 1.5),
    ]

    results = {name: {"is": [], "oos": []} for name, *_ in (mtf_configs + base_configs)}

    for sym, df5 in dfs.items():
        # Rolling 20-bar 5m avg volume and 15m avg volume
        df5 = df5.copy()
        df5["vol_ma20"] = df5["volume"].rolling(20, min_periods=10).mean()
        df5["rvol5"] = df5["volume"] / df5["vol_ma20"].replace(0, np.nan)
        df5["tr"] = np.maximum(
            df5["high"] - df5["low"],
            np.maximum(abs(df5["high"] - df5["close"].shift(1)), abs(df5["low"] - df5["close"].shift(1)))
        )
        df5["atr14"] = df5["tr"].rolling(14, min_periods=7).mean()

        # Resample to 1H (offset 15min so 09:15-10:15, 10:15-11:15, etc.)
        df1h = df5.resample("60min", offset="15min").agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }).dropna()
        df1h["date"] = df1h.index.strftime("%Y-%m-%d")
        df1h["time"] = df1h.index.strftime("%H:%M")

        # Identify confirmed 1H swing highs & lows (confirmed 1 bar later, so available at bar i+2)
        h1_hi = df1h["high"].values
        h1_lo = df1h["low"].values
        h1_idx = df1h.index
        swing_highs = []  # (available_ts, level)
        swing_lows = []   # (available_ts, level)
        for i in range(1, len(df1h) - 1):
            if h1_hi[i] > h1_hi[i - 1] and h1_hi[i] > h1_hi[i + 1]:
                avail_ts = h1_idx[i + 1] + pd.Timedelta(minutes=60)
                swing_highs.append((avail_ts, float(h1_hi[i])))
            if h1_lo[i] < h1_lo[i - 1] and h1_lo[i] < h1_lo[i + 1]:
                avail_ts = h1_idx[i + 1] + pd.Timedelta(minutes=60)
                swing_lows.append((avail_ts, float(h1_lo[i])))

        # Resample to 15m for Base comparison
        df15 = df5.resample("15min").agg({
            "open": "first",
            "high": "max",
            "low": "min",
            "close": "last",
            "volume": "sum",
        }).dropna()
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")
        df15["vol_ma20"] = df15["volume"].rolling(20, min_periods=10).mean()
        df15["rvol15"] = df15["volume"] / df15["vol_ma20"].replace(0, np.nan)
        df15["tr"] = np.maximum(
            df15["high"] - df15["low"],
            np.maximum(abs(df15["high"] - df15["close"].shift(1)), abs(df15["low"] - df15["close"].shift(1)))
        )
        df15["atr14"] = df15["tr"].rolling(14, min_periods=7).mean()

        # Daily PDH / PDL
        daily = df5.groupby("date").agg(high=("high", "max"), low=("low", "min"))
        dates_list = list(daily.index)
        day_groups_5 = dict(tuple(df5.groupby("date")))
        day_groups_15 = dict(tuple(df15.groupby("date")))

        sh_ptr = 0
        sl_ptr = 0
        active_sh = []
        active_sl = []

        for di in range(1, len(dates_list)):
            d = dates_list[di]
            prev_d = dates_list[di - 1]
            pdh = float(daily.loc[prev_d, "high"])
            pdl = float(daily.loc[prev_d, "low"])
            bucket = "oos" if d >= split_date else "is"

            # --- 1) 1H + 5m MTF Sweep ---
            d5 = day_groups_5.get(d)
            if d5 is not None and len(d5) > 10:
                taken_mtf = set()
                for row_i, (ts, b) in enumerate(d5.iterrows()):
                    t_str = b["time"]
                    if t_str < "09:30" or t_str > "14:45":
                        continue
                    while sh_ptr < len(swing_highs) and swing_highs[sh_ptr][0] <= ts:
                        active_sh.append(swing_highs[sh_ptr][1])
                        if len(active_sh) > 6:
                            active_sh.pop(0)
                        sh_ptr += 1
                    while sl_ptr < len(swing_lows) and swing_lows[sl_ptr][0] <= ts:
                        active_sl.append(swing_lows[sl_ptr][1])
                        if len(active_sl) > 6:
                            active_sl.pop(0)
                        sl_ptr += 1

                    hi = float(b["high"])
                    lo = float(b["low"])
                    op = float(b["open"])
                    cl = float(b["close"])
                    rng = hi - lo
                    if rng <= 1e-6:
                        continue
                    rvol = float(b["rvol5"]) if pd.notna(b["rvol5"]) else 1.0
                    atr = float(b["atr14"]) if pd.notna(b["atr14"]) else rng
                    up_wick = (hi - max(op, cl)) / rng
                    lo_wick = (min(op, cl) - lo) / rng

                    # Check BSL levels (PDH + recent 1H swing highs)
                    bsl_levels = [pdh] + active_sh[-3:]
                    ssl_levels = [pdl] + active_sl[-3:]

                    sig_side = None
                    sig_wick = 0.0
                    sig_sl = 0.0
                    for lvl in bsl_levels:
                        if hi > lvl and cl < lvl:
                            sig_side = "SHORT"
                            sig_wick = up_wick
                            sig_sl = hi + 0.5 * atr
                            break
                    if sig_side is None:
                        for lvl in ssl_levels:
                            if lo < lvl and cl > lvl:
                                sig_side = "LONG"
                                sig_wick = lo_wick
                                sig_sl = lo - 0.5 * atr
                                break

                    if sig_side is None:
                        continue

                    bars_after = d5.iloc[row_i + 1:]
                    risk = abs(cl - sig_sl)
                    if risk <= 1e-6 or risk / cl > 0.03:
                        continue

                    for cname, min_rvol, min_wick, rr in mtf_configs:
                        if cname in taken_mtf:
                            continue
                        if rvol < min_rvol or sig_wick < min_wick:
                            continue
                        tgt = cl + rr * risk if sig_side == "LONG" else cl - rr * risk
                        out = simulate_exit(bars_after, sig_side, cl, sig_sl, tgt)
                        if out:
                            results[cname][bucket].append(out)
                            taken_mtf.add(cname)

            # --- 2) 15m Base PDH/PDL Sweep ---
            d15 = day_groups_15.get(d)
            if d15 is not None and len(d15) > 5:
                taken_base = set()
                for row_i, (ts, b) in enumerate(d15.iterrows()):
                    t_str = b["time"]
                    if t_str < "09:30" or t_str > "14:45":
                        continue
                    hi = float(b["high"])
                    lo = float(b["low"])
                    op = float(b["open"])
                    cl = float(b["close"])
                    rng = hi - lo
                    if rng <= 1e-6:
                        continue
                    rvol = float(b["rvol15"]) if pd.notna(b["rvol15"]) else 1.0
                    atr = float(b["atr14"]) if pd.notna(b["atr14"]) else rng
                    up_wick = (hi - max(op, cl)) / rng
                    lo_wick = (min(op, cl) - lo) / rng

                    sig_side = None
                    sig_wick = 0.0
                    sig_sl = 0.0
                    if hi > pdh and cl < pdh:
                        sig_side = "SHORT"
                        sig_wick = up_wick
                        sig_sl = hi + 0.5 * atr
                    elif lo < pdl and cl > pdl:
                        sig_side = "LONG"
                        sig_wick = lo_wick
                        sig_sl = lo - 0.5 * atr

                    if sig_side is None:
                        continue

                    risk = abs(cl - sig_sl)
                    if risk <= 1e-6 or risk / cl > 0.03:
                        continue

                    # Exit on 5m bars after 15m bar closes (ts + 15m)
                    bar_end = ts + pd.Timedelta(minutes=15)
                    bars_after = d5[d5.index >= bar_end] if d5 is not None else None
                    if bars_after is None or len(bars_after) == 0:
                        continue

                    for cname, min_rvol, min_wick, rr in base_configs:
                        if cname in taken_base:
                            continue
                        if rvol < min_rvol or sig_wick < min_wick:
                            continue
                        tgt = cl + rr * risk if sig_side == "LONG" else cl - rr * risk
                        out = simulate_exit(bars_after, sig_side, cl, sig_sl, tgt)
                        if out:
                            results[cname][bucket].append(out)
                            taken_base.add(cname)

    summary = {
        "stocks_tested": len(dfs),
        "total_days": len(sorted_dates),
        "split_date_oos": split_date,
        "friction_pct": round(FRICTION_PCT * 100, 3),
        "strategies": {},
    }
    print("\n=== BACKTEST RESULTS (MIS 0.06% Friction) ===")
    for cname, buckets in results.items():
        s_is = summarize_trades(buckets["is"])
        s_oos = summarize_trades(buckets["oos"])
        summary["strategies"][cname] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{cname:30s} | IS: n={s_is.get('n',0):4d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} E(R)={s_is.get('e_r',0):+6.3f} EOD={s_is.get('eod_pct',0):4.1f}% "
            f"| OOS: n={s_oos.get('n',0):4d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} E(R)={s_oos.get('e_r',0):+6.3f} EOD={s_oos.get('eod_pct',0):4.1f}%"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    run()
