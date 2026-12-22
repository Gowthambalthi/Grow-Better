"""
scripts/test_gapdn_bounce_wr60_pf2.py
-------------------------------------
Tests Extreme Gap-Down Bounce (LONG at 09:15 open, 2% SL, 09:30/09:40/09:45 exit)
across 205 F&O stocks (577 days) to verify WR >= 60% and PF >= 2.0 in BOTH Train & OOS.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Testing Extreme Gap-Down Bounce across {len(syms)} F&O stocks...")

    buckets = {
        "GapDn_lt3.0_0930_SL2": [],
        "GapDn_lt3.0_0940_SL2": [],
        "GapDn_lt3.0_0945_SL2": [],
        "GapDn_lt3.5_0940_SL2": [],
        "GapDn_lt3.0_0940_SL2.5": [],
        "GapDn_lt3.0_to_8.0_0940_SL2": [],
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
        except Exception:
            continue

        daily = df1.resample("1D").agg({"close": "last"}).dropna()
        daily["pc"] = daily["close"].shift(1)
        pc_map = {idx.strftime("%Y-%m-%d"): float(r["pc"]) for idx, r in daily.iterrows() if math.isfinite(r["pc"]) and r["pc"] > 0}

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")

        for d_str, g5 in df5.groupby("date"):
            if d_str not in pc_map or len(g5) < 10:
                continue
            pc_day = pc_map[d_str]
            all_dates.add(d_str)
            opens = g5["open"].to_numpy(dtype=float)
            highs = g5["high"].to_numpy(dtype=float)
            lows = g5["low"].to_numpy(dtype=float)
            closes = g5["close"].to_numpy(dtype=float)
            times = g5["time"].to_numpy()
            if times[0] != "09:15":
                continue
            gap_pct = (opens[0] - pc_day) / pc_day
            if gap_pct > -0.030:
                continue

            ep = opens[0]

            def _sim(bname, end_bar_idx, sl_pct):
                sl = ep * (1.0 - sl_pct)
                ex = closes[end_bar_idx]
                for j in range(0, end_bar_idx + 1):
                    if opens[j] <= sl: ex = opens[j]; break
                    if lows[j] <= sl: ex = sl; break
                ret = ((ex - ep) / ep) - MIS_COST
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / sl_pct})

            _sim("GapDn_lt3.0_0930_SL2", 2, 0.020)
            _sim("GapDn_lt3.0_0940_SL2", 4, 0.020)
            _sim("GapDn_lt3.0_0945_SL2", 5, 0.020)
            _sim("GapDn_lt3.0_0940_SL2.5", 4, 0.025)
            if gap_pct <= -0.035:
                _sim("GapDn_lt3.5_0940_SL2", 4, 0.020)
            if -0.080 <= gap_pct <= -0.030:
                _sim("GapDn_lt3.0_to_8.0_0940_SL2", 4, 0.020)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} | WR={st_all['wr']:>5.1f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
