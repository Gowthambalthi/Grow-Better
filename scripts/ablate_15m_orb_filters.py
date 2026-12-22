"""
scripts/ablate_15m_orb_filters.py
----------------------------------
Fast ablation on 224 F&O stocks (577 days) to isolate what makes 15m Sweep + 15m ORB profitable:
  - PDH SHORT vs PDL LONG
  - 15m ORB High SHORT vs 15m ORB Low LONG
  - 1.5R vs 2.0R target
  - Wick >= 60% vs 70%
  - 5m Delta aligned (<= -10% SHORT / >= +10% LONG)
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
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Ablating 15m Sweep + 15m ORB on {len(syms)} F&O stocks...")

    buckets = {
        "PDH_SHORT_1.5R_W60": [],
        "PDH_SHORT_2.0R_W60": [],
        "PDL_LONG_1.5R_W60": [],
        "ORB_HI_SHORT_1.5R_W60": [],
        "ORB_LO_LONG_1.5R_W60": [],
        "PDH_plus_ORB_HI_SHORT_1.5R_W65": [],
        "PDH_plus_ORB_HI_SHORT_1.5R_W65_OF": [],
        "PDH_plus_ORB_HI_SHORT_2.0R_W70_OF": [],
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

        daily = df1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        pd_map = {
            idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdh"]) and math.isfinite(r["pdl"])
        }

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc = df15["close"].shift(1)
        tr = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc).abs(), (df15["low"] - pc).abs()))
        df15["atr14"] = tr.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        df5["rng"] = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = ((2.0 * (df5["close"] - df5["low"]) / df5["rng"]) - 1.0).fillna(0.0) * 100.0
        df5_map = df5["delta_pct"].to_dict()

        for d_str, g in df15.groupby("date"):
            if d_str not in pd_map or len(g) < 18:
                continue
            pdh, pdl = pd_map[d_str]
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            idx_ts = g.index
            n_bars = len(g)
            orb_hi = highs[0] if times[0] == "09:15" else None
            orb_lo = lows[0] if times[0] == "09:15" else None

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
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
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
                ep = opens[i + 1]

                last_5m_ts = idx_ts[i] + pd.Timedelta(minutes=10)
                d5 = df5_map.get(last_5m_ts, 0.0)

                def _run(bname, side, r_mult):
                    if bname in taken:
                        return
                    sl = (highs[i] + 0.5 * atr) if side == "SHORT" else (lows[i] - 0.5 * atr)
                    rp = abs(sl - ep) / ep
                    if not (0.003 <= rp <= 0.025):
                        return
                    tgt = (ep - max(r_mult * abs(sl - ep), ep * 0.008)) if side == "SHORT" else (ep + max(r_mult * abs(sl - ep), ep * 0.008))
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if highs[i] > pdh and closes[i] < pdh and hi_w >= 0.60:
                    _run("PDH_SHORT_1.5R_W60", "SHORT", 1.5)
                    _run("PDH_SHORT_2.0R_W60", "SHORT", 2.0)
                if lows[i] < pdl and closes[i] > pdl and lo_w >= 0.60:
                    _run("PDL_LONG_1.5R_W60", "LONG", 1.5)
                if orb_hi is not None and highs[i] > orb_hi and closes[i] < orb_hi and hi_w >= 0.60:
                    _run("ORB_HI_SHORT_1.5R_W60", "SHORT", 1.5)
                if orb_lo is not None and lows[i] < orb_lo and closes[i] > orb_lo and lo_w >= 0.60:
                    _run("ORB_LO_LONG_1.5R_W60", "LONG", 1.5)

                is_hi_sweep = (highs[i] > pdh and closes[i] < pdh) or (orb_hi is not None and highs[i] > orb_hi and closes[i] < orb_hi)
                if is_hi_sweep and hi_w >= 0.65:
                    _run("PDH_plus_ORB_HI_SHORT_1.5R_W65", "SHORT", 1.5)
                    if d5 <= -10.0:
                        _run("PDH_plus_ORB_HI_SHORT_1.5R_W65_OF", "SHORT", 1.5)
                if is_hi_sweep and hi_w >= 0.70 and d5 <= -10.0:
                    _run("PDH_plus_ORB_HI_SHORT_2.0R_W70_OF", "SHORT", 2.0)

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"F&O Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} ({st_tr['calls_per_day']:>4}/d) | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+9,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} ({st_os['calls_per_day']:>4}/d) | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+9,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} ({st_all['calls_per_day']:>4}/d) | WR={st_all['wr']:>5.1f}% | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+9,.0f} | E(R)={st_all['exp_r']:+.3f}")

    Path("data/ablate_15m_orb_filters.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
