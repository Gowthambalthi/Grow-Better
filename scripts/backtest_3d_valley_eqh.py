"""
scripts/backtest_3d_valley_eqh.py
---------------------------------
Exact test of the user's 3-Day Valley Double-Top (M-shape) pattern:
  - D-3 High = Peak 1
  - D-2 High = STRICTLY BELOW both Peak 1 & Peak 2 (valley between touches)
  - D-1 High = Peak 2 (within 0.3% or 0.5% of Peak 1)
  - Today: spikes above max(Peak 1, Peak 2) (also tests <= 0.3% / 0.5% poke cap!)
    and closes back below with Wick >= 70%, RVOL >= 1.5x, 5m Delta <= -10%.
Also tests the exact reverse (3-Day Peak Double-Bottom W-shape, LONG).
"""

import json
import math
import sys
import time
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
    print(f"Backtesting 3-Day Valley Double-Top (SHORT) & Double-Bottom (LONG) across {len(syms)} F&O stocks...", flush=True)

    order = [
        "1_Valley_EQH0.3_Morn_2.0R",
        "2_Valley_EQH0.3_AllDay_2.0R",
        "3_Valley_EQH0.5_Morn_2.0R",
        "4_Valley_EQH0.5_AllDay_2.0R",
        "5_Valley_EQH0.5_Poke0.5_AllDay",
        "6_Valley_EQH0.5_SL1.0_AllDay",
        "7_Peak_EQL0.3_Morn_LONG",
        "8_Peak_EQL0.5_AllDay_LONG",
    ]
    buckets = {k: [] for k in order}
    all_dates = set()

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...{idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)", flush=True)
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
        dh = daily["high"].to_numpy(dtype=float)
        dl = daily["low"].to_numpy(dtype=float)
        dd = [idx.strftime("%Y-%m-%d") for idx in daily.index]
        pat_map = {}
        for k in range(3, len(dd)):
            h1, h2, h3 = dh[k - 1], dh[k - 2], dh[k - 3]
            l1, l2, l3 = dl[k - 1], dl[k - 2], dl[k - 3]
            hm = max(h1, h3)
            lm = min(l1, l3)
            v_hi_03 = hm if (hm > 0 and h2 < min(h1, h3) and abs(h1 - h3) / hm <= 0.003) else 0.0
            v_hi_05 = hm if (hm > 0 and h2 < min(h1, h3) and abs(h1 - h3) / hm <= 0.005) else 0.0
            v_lo_03 = lm if (max(l1, l3) > 0 and l2 > max(l1, l3) and abs(l1 - l3) / max(l1, l3) <= 0.003) else 0.0
            v_lo_05 = lm if (max(l1, l3) > 0 and l2 > max(l1, l3) and abs(l1 - l3) / max(l1, l3) <= 0.005) else 0.0
            if v_hi_05 > 0 or v_lo_05 > 0:
                pat_map[dd[k]] = (v_hi_03, v_hi_05, v_lo_03, v_lo_05)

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
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            all_dates.add(d_str)
            if d_str not in pat_map or len(g) < 18:
                continue
            v_hi_03, v_hi_05, v_lo_03, v_lo_05 = pat_map[d_str]
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d5a = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            if times[0] != "09:15":
                continue
            orb_hi, orb_lo = highs[0], lows[0]
            taken = set()

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "14:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
                if (c * v) < 500_000.0:
                    continue
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                lw = (min(o, c) - l) / rng
                ep = opens[i + 1]
                is_morn = (t <= "11:15")

                def _add(bname, side, sl_mult=0.5):
                    if bname in taken:
                        return
                    sl = (h + sl_mult * atr) if side == "SHORT" else (l - sl_mult * atr)
                    rp = ((sl - ep) / ep) if side == "SHORT" else ((ep - sl) / ep)
                    if not (0.003 <= rp <= 0.035):
                        return
                    tgt = (ep - max(2.0 * (sl - ep), ep * 0.010)) if side == "SHORT" else (ep + max(2.0 * (ep - sl), ep * 0.010))
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if uw >= 0.70 and d5a[i] <= -10.0:
                    if v_hi_03 > 0 and orb_hi < v_hi_03 and h > v_hi_03 and c < v_hi_03:
                        _add("2_Valley_EQH0.3_AllDay_2.0R", "SHORT")
                        if is_morn:
                            _add("1_Valley_EQH0.3_Morn_2.0R", "SHORT")
                    if v_hi_05 > 0 and orb_hi < v_hi_05 and h > v_hi_05 and c < v_hi_05:
                        _add("4_Valley_EQH0.5_AllDay_2.0R", "SHORT")
                        _add("6_Valley_EQH0.5_SL1.0_AllDay", "SHORT", sl_mult=1.0)
                        if is_morn:
                            _add("3_Valley_EQH0.5_Morn_2.0R", "SHORT")
                        if h <= v_hi_05 * 1.005:
                            _add("5_Valley_EQH0.5_Poke0.5_AllDay", "SHORT")

                if lw >= 0.70 and d5a[i] >= 10.0:
                    if v_lo_03 > 0 and orb_lo > v_lo_03 and l < v_lo_03 and c > v_lo_03 and is_morn:
                        _add("7_Peak_EQL0.3_Morn_LONG", "LONG")
                    if v_lo_05 > 0 and orb_lo > v_lo_05 and l < v_lo_05 and c > v_lo_05:
                        _add("8_Peak_EQL0.5_AllDay_LONG", "LONG")

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))
    print(f"\n=== 3-DAY VALLEY DOUBLE-TOP (M) & DOUBLE-BOTTOM (W) — {len(syms)} F&O | {n_days}d (Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<32} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 128)
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<32} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{k:<32} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
