"""
scripts/deep_stress_test_v1_v2_v3.py
------------------------------------
Deep overfitting & statistical robustness audit for:
  - V1: Major Anchor Liquidity Sweep (20-Day High)
  - V2: HTF Supply Trap Sweep (3-Day High OR Prior-Day Red PDH)
  - V3: Institutional Delta-Flip Bull Trap (PDH, prev 15mD >= +20% -> last 5mD <= -15%)

Checks:
  1. 95% Wilson CI on Win Rate & 95% CI on Expectancy E(R) (R = Net PnL / Initial Cash Risk)
  2. Strict Train (<2025-09-01) vs OOS (>=2025-09-01) + Half-Year breakdown
  3. Parameter sensitivity plateau (Wick 65/70/75%, Target 1.5/2.0/2.5R, RVOL 1.2/1.5/2.0x)
  4. Max Drawdown & Top-5 stock profit concentration
  5. Leave-One-Out check: does profit collapse if we remove the single best stock?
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


def max_drawdown(trades):
    if not trades:
        return 0.0
    st = sorted(trades, key=lambda x: x["date"])
    eq = 0.0
    peak = 0.0
    mdd = 0.0
    for t in st:
        eq += t["net_pnl"]
        if eq > peak:
            peak = eq
        dd = peak - eq
        if dd > mdd:
            mdd = dd
    return mdd


def print_full_report(name, trades, n_days, n_train, n_oos):
    s_all = calc_stats(trades, n_days, "ALL")
    tr = [t for t in trades if t["date"] < TRAIN_CUTOFF]
    oo = [t for t in trades if t["date"] >= TRAIN_CUTOFF]
    s_tr = calc_stats(tr, n_train, "TRAIN")
    s_oo = calc_stats(oo, n_oos, "OOS")

    n = len(trades)
    wins = sum(1 for t in trades if t["net_pnl"] > 0)
    w_lo, w_hi = wilson_ci(wins, n)
    er, er_lo, er_hi = exp_r_ci([t["r"] for t in trades])
    mdd = max_drawdown(trades)

    by_sym = defaultdict(float)
    for t in trades:
        by_sym[t["sym"]] += t["net_pnl"]
    top_syms = sorted(by_sym.items(), key=lambda x: x[1], reverse=True)
    tot_pnl = s_all["total_pnl"]
    best_sym = top_syms[0] if top_syms else ("-", 0.0)
    top5_pnl = sum(v for _, v in top_syms[:5])
    loo_pnl = tot_pnl - best_sym[1]

    print(f"\n=== {name} ===")
    print(f"  ALL   : n={n:3d} ({s_all['calls_per_day']:.2f}/d) | WR={s_all['wr']:.1f}% [95% CI: {w_lo:.1f}%..{w_hi:.1f}%] | PF={s_all['pf']:.2f} | Net=₹{tot_pnl:+,.0f} | MaxDD=₹{mdd:,.0f}")
    print(f"  E(R)  : {er:+.3f}R [95% CI: {er_lo:+.3f}R..{er_hi:+.3f}R]  (R = Net PnL / Initial Cash Risk)")
    print(f"  TRAIN : n={s_tr['trades']:3d} | WR={s_tr['wr']:.1f}% | PF={s_tr['pf']:.2f} | Net=₹{s_tr['total_pnl']:+,.0f}")
    print(f"  OOS   : n={s_oo['trades']:3d} | WR={s_oo['wr']:.1f}% | PF={s_oo['pf']:.2f} | Net=₹{s_oo['total_pnl']:+,.0f}")
    print(f"  CONC  : Best={best_sym[0]} (₹{best_sym[1]:+,.0f}) | Excl Best=₹{loo_pnl:+,.0f} | Top5=₹{top5_pnl:+,.0f} | UniqueSyms={len(by_sym)}")

    # Half-year breakdown
    hy = defaultdict(list)
    for t in trades:
        y = t["date"][:4]
        m = int(t["date"][5:7])
        hy[f"{y}-H{1 if m <= 6 else 2}"].append(t)
    parts = []
    for k in sorted(hy):
        sh = calc_stats(hy[k], 1, k)
        parts.append(f"{k}: n={sh['trades']} WR={sh['wr']:.0f}% PF={sh['pf']:.2f} ₹{sh['total_pnl']:+,.0f}")
    print("  PERIOD: " + " | ".join(parts))


def main():
    t0 = time.time()
    fno_set = sorted({str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])})
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Deep stress-testing V1, V2, V3 across {len(syms)} F&O stocks...")

    # Core + sensitivity buckets
    buckets = defaultdict(list)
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

        daily = df1.resample("1D").agg({"open": "first", "high": "max", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdo"] = daily["open"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        daily["h3"] = daily["high"].rolling(3).max().shift(1)
        daily["h20"] = daily["high"].rolling(20).max().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            pdh, pdo, pdc = float(r["pdh"]), float(r["pdo"]), float(r["pdc"])
            h3, h20 = float(r["h3"]), float(r["h20"])
            if math.isfinite(pdh) and pdh > 0:
                d_map[idx.strftime("%Y-%m-%d")] = (pdh, pdo, pdc, h3, h20)

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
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
            pdh, pdo, pdc, h3, h20 = d_map[d_str]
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
            pdh_fresh = pdh > 0 and orb_hi < pdh
            h3_fresh = math.isfinite(h3) and h3 > 0 and orb_hi < h3
            h20_fresh = math.isfinite(h20) and h20 > 0 and orb_hi < h20
            prior_red = math.isfinite(pdo) and pdc < pdo

            taken = set()

            def _sim(bname, i_bar, ep, sw_hi, atr, r_mult):
                if bname in taken:
                    return
                sl = sw_hi + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030):
                    return
                tgt = ep - max(r_mult * (sl - ep), ep * 0.010)
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i_bar + 1, "SHORT", ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            for i in range(1, len(g) - 1):
                t = times[i]
                if t < "09:30" or t > "11:15":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                o, h, l, c = opens[i], highs[i], lows[i], closes[i]
                rng = h - l
                if rng <= 0:
                    continue
                uw = (h - max(o, c)) / rng
                d5 = d5s[i]
                d15_prev = d15s[i - 1]
                ep = opens[i + 1]

                sw_h20 = h20_fresh and h > h20 and c < h20
                sw_h3 = h3_fresh and h > h3 and c < h3
                sw_pdh_red = pdh_fresh and prior_red and h > pdh and c < pdh
                sw_pdh = pdh_fresh and h > pdh and c < pdh

                # V1 CORE & SENSITIVITY (20D High)
                if sw_h20 and d5 <= -10.0:
                    if vr >= 1.5 and uw >= 0.70:
                        _sim("V1_CORE_20D_W70_RV1.5_2.0R", i, ep, h, atr, 2.0)
                        _sim("V1_S_TGT_1.5R", i, ep, h, atr, 1.5)
                        _sim("V1_S_TGT_2.5R", i, ep, h, atr, 2.5)
                    if vr >= 1.5 and uw >= 0.65:
                        _sim("V1_S_WICK_65", i, ep, h, atr, 2.0)
                    if vr >= 1.5 and uw >= 0.75:
                        _sim("V1_S_WICK_75", i, ep, h, atr, 2.0)
                    if vr >= 1.2 and uw >= 0.70:
                        _sim("V1_S_RVOL_1.2", i, ep, h, atr, 2.0)
                    if vr >= 2.0 and uw >= 0.70:
                        _sim("V1_S_RVOL_2.0", i, ep, h, atr, 2.0)

                # V2 CORE & SENSITIVITY (3D High NF OR Prior-Day Red PDH)
                if (sw_h3 or sw_pdh_red) and d5 <= -10.0:
                    if vr >= 1.5 and uw >= 0.70:
                        _sim("V2_CORE_COMBINED_2.0R", i, ep, h, atr, 2.0)
                        _sim("V2_S_TGT_1.5R", i, ep, h, atr, 1.5)
                        _sim("V2_S_TGT_2.5R", i, ep, h, atr, 2.5)
                    if vr >= 1.5 and uw >= 0.65:
                        _sim("V2_S_WICK_65", i, ep, h, atr, 2.0)
                    if vr >= 1.5 and uw >= 0.75:
                        _sim("V2_S_WICK_75", i, ep, h, atr, 2.0)
                    if vr >= 1.2 and uw >= 0.70:
                        _sim("V2_S_RVOL_1.2", i, ep, h, atr, 2.0)
                    if vr >= 2.0 and uw >= 0.70:
                        _sim("V2_S_RVOL_2.0", i, ep, h, atr, 2.0)

                if sw_h3 and vr >= 1.5 and uw >= 0.70 and d5 <= -10.0:
                    _sim("V2a_3DHigh_NF_Only_2.0R", i, ep, h, atr, 2.0)
                if sw_pdh_red and vr >= 1.5 and uw >= 0.70 and d5 <= -10.0:
                    _sim("V2b_PriorDayRed_PDH_Only_2.0R", i, ep, h, atr, 2.0)

                # V3 CORE & SENSITIVITY (Delta-Flip PDH)
                if sw_pdh and d15_prev >= 20.0 and d5 <= -15.0:
                    if vr >= 1.5 and uw >= 0.70:
                        _sim("V3_CORE_DELTAFLIP_PDH_2.0R", i, ep, h, atr, 2.0)
                        _sim("V3_S_TGT_1.5R", i, ep, h, atr, 1.5)
                        _sim("V3_S_TGT_2.5R", i, ep, h, atr, 2.5)
                    if vr >= 1.5 and uw >= 0.65:
                        _sim("V3_S_WICK_65", i, ep, h, atr, 2.0)
                    if vr >= 1.5 and uw >= 0.75:
                        _sim("V3_S_WICK_75", i, ep, h, atr, 2.0)
                    if vr >= 1.2 and uw >= 0.70:
                        _sim("V3_S_RVOL_1.2", i, ep, h, atr, 2.0)
                    if vr >= 2.0 and uw >= 0.70:
                        _sim("V3_S_RVOL_2.0", i, ep, h, atr, 2.0)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    print("\n" + "=" * 95)
    print("CORE ROBUSTNESS REPORTS (WITH 95% CI, MAX DD, LEAVE-ONE-OUT & HALF-YEAR BREAKDOWN)")
    print("=" * 95)
    for k in [
        "V1_CORE_20D_W70_RV1.5_2.0R",
        "V2_CORE_COMBINED_2.0R",
        "V2a_3DHigh_NF_Only_2.0R",
        "V2b_PriorDayRed_PDH_Only_2.0R",
        "V3_CORE_DELTAFLIP_PDH_2.0R",
    ]:
        print_full_report(k, buckets[k], n_days, n_train, n_oos)

    print("\n" + "=" * 95)
    print("PARAMETER SENSITIVITY PLATEAU (OVERFIT CHECK — NEIGHBORS MUST STAY PROFITABLE!)")
    print("=" * 95)
    print(f"{'Variant':<32} | {'n':>4} | {'WR':>5} | {'PF':>5} | {'Net PnL':>10} | {'Train PF':>8} | {'OOS PF':>6}")
    print("-" * 88)
    for k in [
        "V1_S_WICK_65", "V1_CORE_20D_W70_RV1.5_2.0R", "V1_S_WICK_75",
        "V1_S_RVOL_1.2", "V1_S_RVOL_2.0", "V1_S_TGT_1.5R", "V1_S_TGT_2.5R",
        "V2_S_WICK_65", "V2_CORE_COMBINED_2.0R", "V2_S_WICK_75",
        "V2_S_RVOL_1.2", "V2_S_RVOL_2.0", "V2_S_TGT_1.5R", "V2_S_TGT_2.5R",
        "V3_S_WICK_65", "V3_CORE_DELTAFLIP_PDH_2.0R", "V3_S_WICK_75",
        "V3_S_RVOL_1.2", "V3_S_RVOL_2.0", "V3_S_TGT_1.5R", "V3_S_TGT_2.5R",
    ]:
        sa = calc_stats(buckets[k], n_days, "ALL")
        st = calc_stats([t for t in buckets[k] if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in buckets[k] if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        print(f"{k:<32} | {sa['trades']:4d} | {sa['wr']:4.1f}% | {sa['pf']:5.2f} | ₹{sa['total_pnl']:+9,.0f} | {st['pf']:8.2f} | {so['pf']:6.2f}")


if __name__ == "__main__":
    main()
