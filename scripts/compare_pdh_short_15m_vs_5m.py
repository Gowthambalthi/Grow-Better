"""
scripts/compare_pdh_short_15m_vs_5m.py
--------------------------------------
Side-by-side 577-day comparison of PDH Sweep Short (09:15-11:30 Killzone,
Upper Wick >= 50%, Next-Bar Open, SL = Sweep High + 0.5*ATR, Target = 2.0R or 15:15 EOD):
  - 15m vs 5m across All 995 NSE stocks (RVOL >= 2.0x)
  - 15m vs 5m across 224 F&O stocks (RVOL >= 1.5x)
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
)


def eval_tf(df_tf: pd.DataFrame, pdh_map: dict, is_fno: bool, sym: str, buckets: dict, tf_label: str):
    pc = df_tf["close"].shift(1)
    tr = np.maximum(df_tf["high"] - df_tf["low"], np.maximum((df_tf["high"] - pc).abs(), (df_tf["low"] - pc).abs()))
    df_tf["atr14"] = tr.rolling(14).mean()
    df_tf["vol20"] = df_tf["volume"].rolling(20).mean().shift(1)
    df_tf["date"] = df_tf.index.strftime("%Y-%m-%d")
    df_tf["time"] = df_tf.index.strftime("%H:%M")

    dates_seen = []
    min_bars = 20 if tf_label == "15m" else 60
    for d_str, g in df_tf.groupby("date"):
        pdh = pdh_map.get(d_str)
        if pdh is None or len(g) < min_bars:
            continue
        dates_seen.append(d_str)

        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        vol20s = g["vol20"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n_bars = len(g)

        for i in range(1, n_bars - 1):
            t = times[i]
            if t < "09:15" or t > "11:30":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
            if vr < 1.5:
                continue
            rng = highs[i] - lows[i]
            if rng <= 0:
                continue
            hi_wick = (highs[i] - max(opens[i], closes[i])) / rng
            if highs[i] > pdh and closes[i] < pdh and hi_wick >= 0.50:
                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                risk_pct = (sl - ep) / ep
                if not (0.003 <= risk_pct <= 0.025):
                    continue
                tgt = ep - 2.0 * (sl - ep)
                ex = None
                for j in range(i + 1, n_bars):
                    if opens[j] >= sl: ex = opens[j]; break
                    if highs[j] >= sl: ex = sl; break
                    if opens[j] <= tgt: ex = opens[j]; break
                    if lows[j] <= tgt: ex = tgt; break
                    if times[j] >= "15:15": ex = closes[j]; break
                if ex is None:
                    ex = closes[-1]
                ret = ((ep - ex) / ep) - MIS_COST
                rec = {"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / risk_pct}
                if vr >= 2.0:
                    buckets[f"{tf_label}_All_RVOL2.0"].append(rec)
                if is_fno:
                    buckets[f"{tf_label}_FnO_RVOL1.5"].append(rec)
                break
    return dates_seen


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Comparing 15m vs 5m PDH Sweep Short across {len(syms)} NSE stocks...")

    buckets = {
        "15m_All_RVOL2.0": [],
        "5m_All_RVOL2.0": [],
        "15m_FnO_RVOL1.5": [],
        "5m_FnO_RVOL1.5": [],
    }
    all_dates = set()

    for sym in syms:
        is_fno = sym.upper() in fno_set
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(r["pdh"]) for idx, r in daily.iterrows() if math.isfinite(r["pdh"])}

        for rule, tf_lbl in [("15min", "15m"), ("5min", "5m")]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            ds = eval_tf(dft, pdh_map, is_fno, sym, buckets, tf_lbl)
            all_dates.update(ds)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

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
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+10,.0f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/pdh_short_15m_vs_5m_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
