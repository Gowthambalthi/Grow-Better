"""
scripts/ablate_3d_eqh_sweep.py
------------------------------
Fast 577-day backtest on 205 F&O stocks testing the user's observation:
  - 3-Day High = max(PDH_1, PDH_2, PDH_3)
  - Equal Highs (EQH) = at least 2 of the last 3 daily highs within 0.5% (or 0.8%) of each other
  - Compares 3D High Sweep, EQH Cluster Sweep, and V8 Confluence (PDH + ORB High).
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Testing 3-Day High & Equal Highs (EQH) across {len(syms)} F&O stocks...")

    buckets = {
        "1_3D_High_W70_OF_2.0R": [],
        "2_EQH_0.5pct_W65_OF_1.5R": [],
        "3_EQH_0.5pct_W70_OF_2.0R": [],
        "4_EQH_0.8pct_W70_OF_2.0R": [],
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

        daily = df1.resample("1D").agg({"high": "max"}).dropna()
        daily["h1"] = daily["high"].shift(1)
        daily["h2"] = daily["high"].shift(2)
        daily["h3"] = daily["high"].shift(3)
        d3_map = {}
        for idx, r in daily.iterrows():
            h1, h2, h3 = float(r["h1"]), float(r["h2"]), float(r["h3"])
            if math.isfinite(h1) and math.isfinite(h2) and math.isfinite(h3):
                d3_map[idx.strftime("%Y-%m-%d")] = (h1, h2, h3)

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5_delta = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        # Shift -10min so lookup by 15m bar start gives the 3rd 5m bar's delta
        df5_delta.index = df5_delta.index - np.timedelta64(10, "m")
        df15["d5"] = df5_delta.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            if d_str not in d3_map or len(g) < 18:
                continue
            h1, h2, h3 = d3_map[d_str]
            all_dates.add(d_str)

            h3_max = max(h1, h2, h3)
            # Check Equal Highs (any pair among h1, h2, h3 within 0.5% or 0.8%)
            pairs = [(h1, h2), (h1, h3), (h2, h3)]
            eqh_05 = [max(a, b) for a, b in pairs if max(a, b) > 0 and abs(a - b) / max(a, b) <= 0.005]
            eqh_08 = [max(a, b) for a, b in pairs if max(a, b) > 0 and abs(a - b) / max(a, b) <= 0.008]
            lvl_eqh05 = max(eqh_05) if eqh_05 else None
            lvl_eqh08 = max(eqh_08) if eqh_08 else None

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5s[i] > -10.0:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.025):
                    continue

                def _try(bname, r_mult):
                    if bname in taken:
                        return
                    tgt = ep - max(r_mult * (sl - ep), ep * 0.008)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if hi_w >= 0.70 and highs[i] > h3_max and closes[i] < h3_max:
                    _try("1_3D_High_W70_OF_2.0R", 2.0)

                if lvl_eqh05 is not None and highs[i] > lvl_eqh05 and closes[i] < lvl_eqh05:
                    if hi_w >= 0.65:
                        _try("2_EQH_0.5pct_W65_OF_1.5R", 1.5)
                    if hi_w >= 0.70:
                        _try("3_EQH_0.5pct_W70_OF_2.0R", 2.0)

                if lvl_eqh08 is not None and hi_w >= 0.70 and highs[i] > lvl_eqh08 and closes[i] < lvl_eqh08:
                    _try("4_EQH_0.8pct_W70_OF_2.0R", 2.0)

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

    Path("data/ablate_3d_eqh_sweep.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
