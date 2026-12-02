"""
scripts/test_two_intraday_1515.py
---------------------------------
Tests the #1 Intraday Sweep (PDH Short to 15:15 EOD) across:
  1. PDH_Short_All_1515 (baseline 791 stocks, RVOL >= 1.5x)
  2. PDH_Short_FnO_Only_1515 (224 official NSE F&O stocks - actually shortable in MIS/Futures!)
  3. PDH_Short_RVOL2x_1515 (stricter Stock-in-Play RVOL >= 2.0x across 791 stocks)
AND compares against the #2 Intraday Setup (1H Breakout + Volume Delta >= +15% to 15:15 EOD):
  4. Intraday2_1H_Breakout_OF15_1515 (10-bar 1H Breakout + RVOL >= 1.6x + 1m Delta >= +15%, SL 1.2%, Target 2.2%, 15:15 EOD)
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


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing Intraday #1 (PDH Sweep Short) & Intraday #2 (1H Breakout + 1m Delta) across {len(syms)} stocks...")

    buckets = {
        "1_PDH_Short_All_RVOL1.5_1515": [],
        "2_PDH_Short_FnO_Only_RVOL1.5_1515": [],
        "3_PDH_Short_All_RVOL2.0_1515": [],
        "4_Intraday2_1H_Breakout_OF15_1515": [],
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
            rng1 = (df1["high"] - df1["low"]).replace(0, np.nan)
            buy_frac = ((df1["close"] - df1["low"]) / rng1).fillna(0.5).clip(0.0, 1.0)
            df1["delta_vol"] = df1["volume"] * (2.0 * buy_frac - 1.0)
        except Exception:
            continue

        # 15m for Setup #1 (PDH Short)
        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        daily = df15.resample("1D").agg({"high": "max"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(r["pdh"]) for idx, r in daily.iterrows() if math.isfinite(r["pdh"])}

        pc = df15["close"].shift(1)
        tr = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc).abs(), (df15["low"] - pc).abs()))
        df15["atr14"] = tr.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        for d_str, g in df15.groupby("date"):
            pdh = pdh_map.get(d_str)
            if pdh is None or len(g) < 20:
                continue
            all_dates.add(d_str)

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
                    buckets["1_PDH_Short_All_RVOL1.5_1515"].append(rec)
                    if is_fno:
                        buckets["2_PDH_Short_FnO_Only_RVOL1.5_1515"].append(rec)
                    if vr >= 2.0:
                        buckets["3_PDH_Short_All_RVOL2.0_1515"].append(rec)
                    break

        # 1H for Setup #2 (1H 10-Bar Breakout + RVOL >= 1.6x + 1m Delta >= +15%)
        df60 = df1.resample("60min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "delta_vol": "sum"
        }).dropna(subset=["open", "close"])
        df60["hi10"] = df60["high"].rolling(10).max().shift(1)
        df60["ema20"] = df60["close"].ewm(span=20, adjust=False).mean()
        df60["vol20"] = df60["volume"].rolling(20).mean().shift(1)
        df60["dp"] = (df60["delta_vol"] / df60["volume"].replace(0, np.nan)) * 100.0
        df60["date"] = df60.index.strftime("%Y-%m-%d")
        df60["time"] = df60.index.strftime("%H:%M")

        for d_str, g in df60.groupby("date"):
            if len(g) < 5:
                continue
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            hi10s = g["hi10"].to_numpy(dtype=float)
            ema20s = g["ema20"].to_numpy(dtype=float)
            dps = g["dp"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)

            for i in range(n_bars - 1):
                t = times[i]
                if t > "13:15":
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                dp = dps[i] if math.isfinite(dps[i]) else 0.0
                if math.isfinite(hi10s[i]) and closes[i] > hi10s[i] and closes[i] > ema20s[i] and vr >= 1.6 and dp >= 15.0:
                    ep = opens[i + 1]
                    sl = ep * 0.988  # 1.2% SL
                    tgt = ep * 1.022 # 2.2% Target
                    ex = None
                    for j in range(i + 1, n_bars):
                        if opens[j] <= sl: ex = opens[j]; break
                        if lows[j] <= sl: ex = sl; break
                        if opens[j] >= tgt: ex = opens[j]; break
                        if highs[j] >= tgt: ex = tgt; break
                    if ex is None:
                        ex = closes[-1]
                    ret = ((ex - ep) / ep) - MIS_COST
                    buckets["4_Intraday2_1H_Breakout_OF15_1515"].append({
                        "date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / 0.012
                    })
                    break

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

    Path("data/two_intraday_1515_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
