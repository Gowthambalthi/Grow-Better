"""
scripts/backtest_2day_vp_poc_lvn.py
-----------------------------------
Tests Last-2-Days Composite Volume Profile (2D POC, 2D VAL, 2D LVN) + 1m Order Flow
across Top-80 liquid NSE stocks (503 trading days: 2024-06 to 2026-10):
  - Realistic 0.06% MIS friction, Next-Bar Open entry + gap-through SL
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
from backtest_poc_lvn_scalping import compute_day_vp


def main():
    syms = get_top100_symbols()
    print(f"Testing Last-2-Days Composite Volume Profile (POC / VAL / LVN) across Top-{len(syms)} stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "1_5m_2Day_POC_Bounce": [],
        "2_5m_2Day_LVN_Reject": [],
        "3_15m_2Day_POC_Bounce": [],
        "4_15m_2Day_LVN_Reject": [],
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

        day_arrays = []
        for d_str, dg in df1.groupby("date"):
            c_arr = dg["close"].to_numpy(dtype=float)
            v_arr = dg["volume"].to_numpy(dtype=float)
            day_arrays.append((d_str, c_arr, v_arr, float(c_arr[-1])))

        day_arrays.sort(key=lambda x: x[0])
        closes_d = pd.Series([x[3] for x in day_arrays])
        ema50_d = closes_d.ewm(span=50, adjust=False).mean().to_numpy()

        vp2_map = {}
        for idx in range(50, len(day_arrays)):
            c2 = np.concatenate([day_arrays[idx - 2][1], day_arrays[idx - 1][1]])
            v2 = np.concatenate([day_arrays[idx - 2][2], day_arrays[idx - 1][2]])
            vp = compute_day_vp(c2, v2, bins=30)
            if vp is not None:
                vp2_map[day_arrays[idx][0]] = (vp[0], vp[1], vp[2], day_arrays[idx - 1][3] > float(ema50_d[idx - 1]))

        for tf_label, rule, mode_list in [
            ("5m", "5min", ["1_5m_2Day_POC_Bounce", "2_5m_2Day_LVN_Reject"]),
            ("15m", "15min", ["3_15m_2Day_POC_Bounce", "4_15m_2Day_LVN_Reject"]),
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
                info = vp2_map.get(d_str)
                if info is None or not info[3] or len(g) < (20 if tf_label == "15m" else 60):
                    continue
                poc2, val2, lvn2, _ = info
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

                            if "POC" in mode:
                                if lows[i] <= poc2 * 1.0015 and closes[i] > poc2 and closes[i] > opens[i] and dp >= 15.0 and vr >= 1.3:
                                    ep = opens[i + 1]; sl = ep * 0.992; tgt = ep * 1.014; risk_pct = 0.008; sig = True
                            else:
                                if lows[i] <= lvn2 * 1.002 and closes[i] > lvn2 and closes[i] > opens[i] and dp >= 15.0 and vr >= 1.3:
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

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% | PF={st_all['pf']:>4.2f}")

    Path("data/scalping_2day_vp_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
