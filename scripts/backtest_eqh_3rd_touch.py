"""
scripts/backtest_eqh_3rd_touch.py
---------------------------------
Exact test of the user's hypothesis:
  "Two equal highs form at the same price (shelf of two resting SLs).
   Then on the 3rd push, price spikes ABOVE both equal highs to hit both SLs
   at the same time, rejects with an upper wick, and reverses back below."

Compares across 205 F&O stocks (576 days: Train < 2025-09-01 vs OOS >= 2025-09-01):
  1. 5m  Intraday EQH -> 3rd-Push Sweep (0.2% tol, wick>=60% / 70%, 1.5R & 2.0R)
  2. 15m Intraday EQH -> 3rd-Push Sweep (0.2% & 0.3% tol, wick>=65% / 70%, 1.5R & 2.0R)
  3. Daily EQH (D-1 & D-2 equal within 0.3% / 0.5%) -> Today's 3rd-Push 15m Sweep
  4. Daily EQH (any 2 days in last 5D equal within 0.2%) -> Today's 3rd-Push 15m Sweep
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


def find_prior_eqh_pair(highs, tol, min_gap=2):
    """Find highest pair of distinct prior swing highs (gap >= min_gap bars) within tol."""
    n = len(highs)
    best = 0.0
    for a in range(n):
        ha = highs[a]
        if ha <= 0:
            continue
        for b in range(a + min_gap, n):
            hb = highs[b]
            if hb <= 0:
                continue
            hm = max(ha, hb)
            if abs(ha - hb) / hm <= tol and hm > best:
                best = hm
    return best


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Testing 2-Equal-Highs -> 3rd-Push Sweep across {len(syms)} F&O stocks...", flush=True)

    order = [
        "1_5m_EQH0.2_W60_1.5R",
        "2_5m_EQH0.2_W70_1.5R",
        "3_5m_EQH0.2_W70_2.0R",
        "4_15m_EQH0.2_W65_1.5R",
        "5_15m_EQH0.2_W70_2.0R",
        "6_15m_EQH0.3_W70_2.0R",
        "7_15m_EQH0.2_Morn_W70_2.0R",
        "8_Daily_D1D2_0.3_Morn_2.0R",
        "9_Daily_D1D2_0.5_Morn_2.0R",
        "10_Daily_5D_0.2_Morn_2.0R",
    ]
    buckets = {k: [] for k in order}
    all_dates = set()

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

        daily = df1.resample("1D").agg({"high": "max"}).dropna()
        d_highs = daily["high"].to_numpy(dtype=float)
        d_dates = [idx.strftime("%Y-%m-%d") for idx in daily.index]
        eqh_d_map = {}
        for k in range(2, len(d_dates)):
            h1, h2 = d_highs[k - 1], d_highs[k - 2]
            hm = max(h1, h2)
            eq12_03 = hm if (hm > 0 and abs(h1 - h2) / hm <= 0.003) else 0.0
            eq12_05 = hm if (hm > 0 and abs(h1 - h2) / hm <= 0.005) else 0.0
            eq5_02 = find_prior_eqh_pair(d_highs[max(0, k - 5):k], 0.002, min_gap=1)
            eqh_d_map[d_dates[k]] = (eq12_03, eq12_05, eq5_02)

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
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc5 = df5["close"].shift(1)
        tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
        df5["atr14"] = tr5.rolling(14).mean()
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        rng5 = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")

        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        # 5m Intraday EQH -> 3rd Push Sweep
        for d_str, g in df5.groupby("date"):
            if len(g) < 30:
                continue
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d5a = g["d5"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            taken = set()

            for i in range(6, len(g) - 1):
                t = times[i]
                if t < "09:45" or t > "14:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5a[i] > -10.0:
                    continue
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                if uw < 0.60:
                    continue
                # Find 2 prior equal highs in last 30 5m bars (at least 3 bars apart)
                lo_i = max(0, i - 30)
                eq_lvl = find_prior_eqh_pair(highs[lo_i:i], 0.002, min_gap=3)
                if eq_lvl <= 0 or not (h > eq_lvl and c < eq_lvl):
                    continue
                ep = opens[i + 1]
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.002 <= rp <= 0.030):
                    continue
                for bname, mw, rm in (
                    ("1_5m_EQH0.2_W60_1.5R", 0.60, 1.5),
                    ("2_5m_EQH0.2_W70_1.5R", 0.70, 1.5),
                    ("3_5m_EQH0.2_W70_2.0R", 0.70, 2.0),
                ):
                    if bname not in taken and uw >= mw:
                        tgt = ep - max(rm * (sl - ep), ep * 0.008)
                        ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                        buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                        taken.add(bname)

        # 15m Intraday & Daily EQH -> 3rd Push Sweep
        for d_str, g in df15.groupby("date"):
            if d_str not in eqh_d_map or len(g) < 18:
                continue
            eq12_03, eq12_05, eq5_02 = eqh_d_map[d_str]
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
            orb_hi = highs[0]
            taken = set()

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "14:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5 or d5a[i] > -10.0:
                    continue
                o, h, l, c, v = opens[i], highs[i], lows[i], closes[i], vols[i]
                if (c * v) < 500_000.0:
                    continue
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                if uw < 0.65:
                    continue
                ep = opens[i + 1]
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.030):
                    continue
                is_morn = (t <= "11:15")

                def _add(bname, rm, min_t=0.010):
                    if bname in taken:
                        return
                    tgt = ep - max(rm * (sl - ep), ep * min_t)
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if is_morn and uw >= 0.70:
                    if eq12_03 > 0 and orb_hi < eq12_03 and h > eq12_03 and c < eq12_03:
                        _add("8_Daily_D1D2_0.3_Morn_2.0R", 2.0)
                    if eq12_05 > 0 and orb_hi < eq12_05 and h > eq12_05 and c < eq12_05:
                        _add("9_Daily_D1D2_0.5_Morn_2.0R", 2.0)
                    if eq5_02 > 0 and orb_hi < eq5_02 and h > eq5_02 and c < eq5_02:
                        _add("10_Daily_5D_0.2_Morn_2.0R", 2.0)

                if i >= 4:
                    eq02 = find_prior_eqh_pair(highs[:i], 0.002, min_gap=2)
                    if eq02 > 0 and h > eq02 and c < eq02:
                        _add("4_15m_EQH0.2_W65_1.5R", 1.5, 0.008)
                        if uw >= 0.70:
                            _add("5_15m_EQH0.2_W70_2.0R", 2.0)
                            if is_morn:
                                _add("7_15m_EQH0.2_Morn_W70_2.0R", 2.0)
                    if uw >= 0.70:
                        eq03 = find_prior_eqh_pair(highs[:i], 0.003, min_gap=2)
                        if eq03 > 0 and h > eq03 and c < eq03:
                            _add("6_15m_EQH0.3_W70_2.0R", 2.0)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    print(f"\n=== 2-EQUAL-HIGHS -> 3RD-PUSH SWEEP ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<28} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 124)
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<28} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{k:<28} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
