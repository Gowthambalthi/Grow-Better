"""
scripts/backtest_eqh_liquidity_sweep.py
---------------------------------------
Tests Equal Highs (EQH) Liquidity Sweep hypotheses across 205 F&O stocks (577 days:
Train < 2025-09-01 vs OOS >= 2025-09-01) with realistic NSE MIS_COST & 95% CIs:

  1. EQH_D1D2_0.3pct   : |H(D-1) - H(D-2)| <= 0.3% (tight consecutive double top)
  2. EQH_D1D2_0.5pct   : |H(D-1) - H(D-2)| <= 0.5%
  3. EQH_5D_0.3pct     : >= 2 distinct days in last 5D share high within 0.3%
  4. EQH_10D_0.3pct    : >= 2 distinct days in last 10D share high within 0.3%
  5. EQH_20D_0.3pct    : >= 2 distinct days in last 20D share high within 0.3%
  6. EQH_5D_0.3_Flip   : 5D Equal Highs + V3 Delta-Flip (prev 15mD >= +20% -> 5mD <= -15%)
  7. EQH_10D_0.3_Flip  : 10D Equal Highs + V3 Delta-Flip
  8. EQH_20D_0.3_Flip  : 20D Equal Highs + V3 Delta-Flip
  9. EQH_Intraday_15m  : Same-day two prior 15m highs (>=2 bars apart) within 0.2%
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


def find_eqh_levels(highs_list, tol=0.003):
    """Return list of equal-high shelf levels (max of matched pair) within tol."""
    n = len(highs_list)
    if n < 2:
        return []
    # Keep the highest equal-high cluster (major liquidity shelf)
    best = 0.0
    for a in range(n):
        ha = highs_list[a]
        if ha <= 0 or not math.isfinite(ha):
            continue
        for b in range(a + 1, n):
            hb = highs_list[b]
            if hb <= 0 or not math.isfinite(hb):
                continue
            hi_m = max(ha, hb)
            if abs(ha - hb) / hi_m <= tol:
                if hi_m > best:
                    best = hi_m
    return best


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Backtesting Equal Highs (EQH) Liquidity Sweeps across {len(syms)} F&O stocks...", flush=True)

    order = [
        "EQH_D1D2_0.3pct",
        "EQH_D1D2_0.5pct",
        "EQH_5D_0.3pct",
        "EQH_10D_0.3pct",
        "EQH_20D_0.3pct",
        "EQH_5D_0.3_Flip",
        "EQH_10D_0.3_Flip",
        "EQH_20D_0.3_Flip",
        "EQH_Intraday_15m",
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
        eqh_map = {}
        for k in range(2, len(d_dates)):
            h1, h2 = d_highs[k - 1], d_highs[k - 2]
            hi12 = max(h1, h2)
            eq12_03 = hi12 if (hi12 > 0 and abs(h1 - h2) / hi12 <= 0.003) else 0.0
            eq12_05 = hi12 if (hi12 > 0 and abs(h1 - h2) / hi12 <= 0.005) else 0.0
            eq5 = find_eqh_levels(d_highs[max(0, k - 5):k], 0.003)
            eq10 = find_eqh_levels(d_highs[max(0, k - 10):k], 0.003)
            eq20 = find_eqh_levels(d_highs[max(0, k - 20):k], 0.003)
            eqh_map[d_dates[k]] = (eq12_03, eq12_05, eq5, eq10, eq20)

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
        df5["d5"] = (((2.0 * (df5["close"] - df5["low"]) / rng5) - 1.0).fillna(0.0) * 100.0)
        d5s = df5["d5"].copy()
        d5s.index = d5s.index - np.timedelta64(10, "m")
        df15["d5"] = d5s.reindex(df15.index).fillna(0.0)

        for d_str, g in df15.groupby("date"):
            if d_str not in eqh_map or len(g) < 18:
                continue
            eq12_03, eq12_05, eq5, eq10, eq20 = eqh_map[d_str]
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            d15a = g["d15"].to_numpy(dtype=float)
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
                if rng <= 0 or (h - max(o, c)) / rng < 0.70:
                    continue
                is_morn = (t <= "11:15")
                is_flip = (d15a[i - 1] >= 20.0 and d5a[i] <= -15.0)
                ep = opens[i + 1]
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.030):
                    continue
                ret_c = None

                def _add(bname):
                    nonlocal ret_c
                    if bname in taken:
                        return
                    if ret_c is None:
                        tgt = ep - max(2.0 * (sl - ep), ep * 0.010)
                        ret_c, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret_c * CAP_PER_TRADE, "r": ret_c / rp})
                    taken.add(bname)

                if is_morn:
                    if eq12_03 > 0 and orb_hi < eq12_03 and h > eq12_03 and c < eq12_03:
                        _add("EQH_D1D2_0.3pct")
                    if eq12_05 > 0 and orb_hi < eq12_05 and h > eq12_05 and c < eq12_05:
                        _add("EQH_D1D2_0.5pct")
                    if eq5 > 0 and orb_hi < eq5 and h > eq5 and c < eq5:
                        _add("EQH_5D_0.3pct")
                        if is_flip:
                            _add("EQH_5D_0.3_Flip")
                    if eq10 > 0 and orb_hi < eq10 and h > eq10 and c < eq10:
                        _add("EQH_10D_0.3pct")
                        if is_flip:
                            _add("EQH_10D_0.3_Flip")
                    if eq20 > 0 and orb_hi < eq20 and h > eq20 and c < eq20:
                        _add("EQH_20D_0.3pct")
                        if is_flip:
                            _add("EQH_20D_0.3_Flip")

                # Same-day 15m EQH (2 prior bars >=2 apart within 0.2%)
                if i >= 4:
                    prior_h = highs[:i]
                    eq_intra = 0.0
                    for a in range(len(prior_h)):
                        for b in range(a + 2, len(prior_h)):
                            hm = max(prior_h[a], prior_h[b])
                            if hm > 0 and abs(prior_h[a] - prior_h[b]) / hm <= 0.002 and hm > eq_intra:
                                eq_intra = hm
                    if eq_intra > 0 and h > eq_intra and c < eq_intra:
                        _add("EQH_Intraday_15m")

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    print(f"\n=== EQUAL HIGHS (EQH) LIQUIDITY SWEEP ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<20} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 116)
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<20} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{k:<20} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
