"""
scripts/backtest_v3_upgrades.py
-------------------------------
Tests V3 (Institutional Delta-Flip Bull Trap) upgrades across 205 F&O stocks (575 days):
  1. Bigger anchors: PDH, 3D, 5D, 10D, 15D, 20D High (fresh: ORB High < Level)
  2. Window check: Morning (09:30-11:15) vs All-Day (09:30-14:30, current live window)
  3. Flip strength: Standard (+20 -> -15), Strong (+30 -> -30), and Prior-Day Red filter
"""

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def wilson_ci(wins, n, z=1.96):
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def exp_r_ci(rs, z=1.96):
    n = len(rs)
    if n <= 1:
        m = rs[0] if n == 1 else 0.0
        return m, m, m
    arr = np.asarray(rs, dtype=float)
    m = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return m, m - z * se, m + z * se


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Backtesting V3 Delta-Flip upgrades across {len(syms)} F&O stocks...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    lbs = [1, 3, 5, 10, 15, 20]  # 1 = PDH

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...processed {idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)", flush=True)
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"open": "first", "high": "max", "close": "last"}).dropna()
        daily["pdo"] = daily["open"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        for lb in lbs:
            daily[f"h{lb}"] = daily["high"].rolling(lb).max().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            vals = {}
            pdo, pdc = float(r["pdo"]), float(r["pdc"])
            for lb in lbs:
                v = float(r[f"h{lb}"])
                if math.isfinite(v) and v > 0:
                    vals[lb] = v
            if vals:
                d_map[idx.strftime("%Y-%m-%d")] = (vals, math.isfinite(pdo) and pdc < pdo)

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(
            df15["high"] - df15["low"],
            np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs())
        )
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")
        rng15 = (df15["high"] - df15["low"]).replace(0, np.nan)
        df15["d15"] = (((2.0 * (df15["close"] - df15["low"]) / rng15) - 1.0).fillna(0.0) * 100.0)

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5_s = df5["delta"].copy()
        df5_s.index = df5_s.index - np.timedelta64(10, "m")
        df15["d5"] = df5_s.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            lvls, prior_red = d_map[d_str]
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d15s = g["d15"].to_numpy(dtype=float)
            d5s = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue

            orb_hi = highs[0]
            taken = set()

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "14:30":
                    continue
                is_morn = ("09:30" <= t <= "11:15")
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                if uw < 0.70:
                    continue
                std_flip = (d15s[i - 1] >= 20.0 and d5s[i] <= -15.0)
                if not std_flip:
                    continue
                str_flip = (d15s[i - 1] >= 30.0 and d5s[i] <= -30.0)
                ep = opens[i + 1]
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    continue
                tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                ret_c = None

                def _add(bname):
                    nonlocal ret_c
                    if bname in taken:
                        return
                    if ret_c is None:
                        ret_c, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret_c * CAP_PER_TRADE, "r": ret_c / rp})
                    taken.add(bname)

                for lb in lbs:
                    lvl = lvls.get(lb, 0.0)
                    if lvl <= 0 or orb_hi >= lvl or not (h > lvl and c < lvl):
                        continue
                    tag = "PDH" if lb == 1 else f"{lb}D"
                    _add(f"V3_{tag}_AllDay_StdFlip")
                    if is_morn:
                        _add(f"V3_{tag}_Morn_StdFlip")
                        if str_flip:
                            _add(f"V3_{tag}_Morn_StrongFlip30")
                        if prior_red:
                            _add(f"V3_{tag}_Morn_StdFlip_PriorRed")

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "V3_PDH_AllDay_StdFlip",
        "V3_PDH_Morn_StdFlip",
        "V3_PDH_Morn_StrongFlip30",
        "V3_PDH_Morn_StdFlip_PriorRed",
        "V3_3D_Morn_StdFlip",
        "V3_5D_Morn_StdFlip",
        "V3_10D_Morn_StdFlip",
        "V3_15D_Morn_StdFlip",
        "V3_20D_Morn_StdFlip",
        "V3_3D_AllDay_StdFlip",
        "V3_10D_AllDay_StdFlip",
        "V3_20D_AllDay_StdFlip",
    ]
    print(f"\n=== V3 DELTA-FLIP UPGRADES ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Variant':<30} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'Train PF':>8} | {'OOS PF':>6} | {'Net PnL':>10}")
    print("-" * 130)
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<30} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{k:<30} | {sa['trades']:4d} ({sa['calls_per_day']:.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:8.2f} | {so['pf']:6.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
