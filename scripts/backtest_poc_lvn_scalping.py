"""
scripts/backtest_poc_lvn_scalping.py
------------------------------------
Tests 4 Volume Profile (POC, VAL, Low Volume Node / LVN) + 1m Order Flow setups
using REAL 1-minute volume profiles computed from data/ohlcv_1m_full/*.json
across Top-80 liquid NSE stocks (576 trading days: 2024-06 to 2026-10):
  - Realistic NSE MIS intraday friction: 0.06% round-trip
  - Next-bar Open entry + gap-through Stop Loss
  - Strict Train (< 2025-10-01) vs Out-of-Sample (>= 2025-10-01)
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

from backtest_scalping_5m_100stocks import (
    MIS_COST,
    CAP_PER_TRADE,
    TRAIN_CUTOFF,
    calc_stats,
    get_top100_symbols,
)


def compute_day_vp(closes: np.ndarray, vols: np.ndarray, bins: int = 24):
    """Computes exact POC, VAL (70% Value Area Low), and LVN (lowest-volume bin below POC)."""
    if len(closes) < 20:
        return None
    lo, hi = float(np.min(closes)), float(np.max(closes))
    if hi <= lo:
        return None
    hist, edges = np.histogram(closes, bins=bins, range=(lo, hi), weights=vols)
    tot = float(np.sum(hist))
    if tot <= 0:
        return None
    poc_idx = int(np.argmax(hist))
    poc = 0.5 * (edges[poc_idx] + edges[poc_idx + 1])

    # Expand 70% Value Area around POC
    va_vol = float(hist[poc_idx])
    l_idx, r_idx = poc_idx, poc_idx
    while va_vol < 0.70 * tot and (l_idx > 0 or r_idx < bins - 1):
        lv = float(hist[l_idx - 1]) if l_idx > 0 else -1.0
        rv = float(hist[r_idx + 1]) if r_idx < bins - 1 else -1.0
        if lv >= rv:
            l_idx -= 1
            va_vol += lv
        else:
            r_idx += 1
            va_vol += rv
    val = float(edges[l_idx])

    # LVN below POC (ignore empty edge bins if possible)
    sub = hist[:max(poc_idx, 1)]
    nonzero = np.where(sub > 0)[0]
    if len(nonzero) > 0:
        lvn_idx = int(nonzero[np.argmin(sub[nonzero])])
        lvn = 0.5 * (edges[lvn_idx] + edges[lvn_idx + 1])
    else:
        lvn = val
    return poc, val, lvn


def main():
    syms = get_top100_symbols()
    print(f"Testing POC & Low-Volume-Node (LVN) + 1m Order Flow across Top-{len(syms)} stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "1_5m_PriorPOC_Bounce_Trend": [],
        "2_5m_PriorVAL_Reclaim_Trend": [],
        "3_5m_PriorLVN_Reject_Trend": [],
        "4_15m_PriorPOC_Bounce_Trend": [],
    }

    all_dates = set()
    for sym in syms:
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
            df1["date"] = df1.index.strftime("%Y-%m-%d")
            rng1 = (df1["high"] - df1["low"]).replace(0, np.nan)
            buy_frac = ((df1["close"] - df1["low"]) / rng1).fillna(0.5).clip(0.0, 1.0)
            df1["delta_vol"] = df1["volume"] * (2.0 * buy_frac - 1.0)
        except Exception:
            continue

        # Compute prior-day POC, VAL, LVN + daily EMA50 proxy (50-day SMA on daily close)
        vp_by_date = {}
        daily_rows = []
        for d_str, dg in df1.groupby("date"):
            c_arr = dg["close"].to_numpy(dtype=float)
            v_arr = dg["volume"].to_numpy(dtype=float)
            vp = compute_day_vp(c_arr, v_arr)
            daily_rows.append((d_str, float(c_arr[-1]), vp))

        daily_df = pd.DataFrame(daily_rows, columns=["date", "close", "vp"]).sort_values("date").reset_index(drop=True)
        daily_df["ema50"] = daily_df["close"].ewm(span=50, adjust=False).mean()
        prior_map = {}
        for idx in range(50, len(daily_df)):
            prev_vp = daily_df.loc[idx - 1, "vp"]
            if prev_vp is not None:
                prior_map[daily_df.loc[idx, "date"]] = (
                    prev_vp[0], prev_vp[1], prev_vp[2],
                    float(daily_df.loc[idx - 1, "close"]) > float(daily_df.loc[idx - 1, "ema50"])
                )

        for tf_label, rule, mode_list in [
            ("5m", "5min", ["1_5m_PriorPOC_Bounce_Trend", "2_5m_PriorVAL_Reclaim_Trend", "3_5m_PriorLVN_Reject_Trend"]),
            ("15m", "15min", ["4_15m_PriorPOC_Bounce_Trend"]),
        ]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last",
                "volume": "sum", "delta_vol": "sum"
            }).dropna(subset=["open", "close"])
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")
            dft["vol20"] = dft["volume"].rolling(20).mean().shift(1)
            dft["delta_pct"] = (dft["delta_vol"] / dft["volume"].replace(0, np.nan)) * 100.0

            for d_str, g in dft.groupby("date"):
                info = prior_map.get(d_str)
                if info is None or not info[3] or len(g) < (20 if tf_label == "15m" else 60):
                    continue
                poc, val, lvn, _ = info
                all_dates.add(d_str)

                opens = g["open"].to_numpy(dtype=float)
                highs = g["high"].to_numpy(dtype=float)
                lows = g["low"].to_numpy(dtype=float)
                closes = g["close"].to_numpy(dtype=float)
                vols = g["volume"].to_numpy(dtype=float)
                vol20s = g["vol20"].to_numpy(dtype=float)
                dpcts = g["delta_pct"].to_numpy(dtype=float)
                times = g["time"].to_numpy()
                n_bars = len(g)

                for mode in mode_list:
                    in_pos = False
                    ep = sl = tgt = risk_pct = 0.0
                    hold = 0
                    max_hold = 24 if tf_label == "5m" else 12
                    traded_today = False

                    for i in range(1, n_bars - 1):
                        t = times[i]
                        if not in_pos:
                            if traded_today or t < "09:30" or t > "14:15":
                                continue
                            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                            dp = dpcts[i] if math.isfinite(dpcts[i]) else 0.0
                            sig = False

                            if mode in ("1_5m_PriorPOC_Bounce_Trend", "4_15m_PriorPOC_Bounce_Trend"):
                                if lows[i] <= poc * 1.0015 and closes[i] > poc and closes[i] > opens[i] and dp >= 15.0 and vr >= 1.3:
                                    ep = opens[i + 1]; sl = ep * 0.992; tgt = ep * 1.014; risk_pct = 0.008; sig = True
                            elif mode == "2_5m_PriorVAL_Reclaim_Trend":
                                if lows[i] < val and closes[i] > val and closes[i] > opens[i] and dp >= 15.0 and vr >= 1.3:
                                    ep = opens[i + 1]; sl = ep * 0.992; tgt = ep * 1.014; risk_pct = 0.008; sig = True
                            elif mode == "3_5m_PriorLVN_Reject_Trend":
                                if lows[i] <= lvn * 1.002 and closes[i] > lvn and closes[i] > opens[i] and dp >= 15.0 and vr >= 1.3:
                                    ep = opens[i + 1]; sl = ep * 0.992; tgt = ep * 1.014; risk_pct = 0.008; sig = True

                            if sig and ep > 0:
                                in_pos = True
                                traded_today = True
                                hold = 0
                            continue

                        hold += 1
                        ex = None
                        if opens[i] <= sl:
                            ex = opens[i]
                        elif lows[i] <= sl:
                            ex = sl
                        elif opens[i] >= tgt:
                            ex = opens[i]
                        elif highs[i] >= tgt:
                            ex = tgt
                        elif hold >= max_hold or t >= "15:10":
                            ex = closes[i]

                        if ex is not None:
                            ret = (ex - ep) / ep - MIS_COST
                            net = ret * CAP_PER_TRADE
                            buckets[mode].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / risk_pct})
                            in_pos = False

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total trading days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {"total_days": len(all_dates), "train_days": trn_days, "oos_days": oos_days, "strategies": {}}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out["strategies"][name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f} | E(R)={st_tr['exp_r']:>+.3f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f} | E(R)={st_os['exp_r']:>+.3f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/scalping_poc_lvn_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
