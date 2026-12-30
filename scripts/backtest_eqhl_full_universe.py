"""
scripts/backtest_eqhl_full_universe.py
--------------------------------------
Full-universe (995 NSE stocks, ~577 trading days) test of:
  - Equal Highs (SHORT) across D1-D2 (2D), 5D, 10D, 20D, 30D, 60D (tol 0.3% and 0.5%)
  - Equal Lows  (LONG, reverse!) across D1-D2 (2D), 5D, 10D, 20D, 30D, 60D (tol 0.3% and 0.5%)
  - Also compares SL buffer: 0.5 ATR vs 1.0 ATR (for the top D1-D2 setup)

All trades require:
  - Morning window 09:30-11:15 IST (15m bar)
  - Fresh level (ORB High < EQH / ORB Low > EQL)
  - True sweep (H > EQH & C < EQH for SHORT; L < EQL & C > EQL for LONG)
  - Wick >= 70%, RVOL >= 1.5x (F&O) / 2.0x (Cash), 5m Delta <= -10% / >= +10%
  - Sweep bar turnover >= Rs 5L, Target = 2.0R (min 1.0%), Exit 15:15 EOD
"""

import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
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


def best_eq_high(vals, tol=0.003):
    s = sorted([float(v) for v in vals if v > 0 and math.isfinite(v)], reverse=True)
    for i in range(len(s) - 1):
        hi, lo = s[i], s[i + 1]
        if (hi - lo) / hi <= tol:
            return hi
    return 0.0


def best_eq_low(vals, tol=0.003):
    s = sorted([float(v) for v in vals if v > 0 and math.isfinite(v)])
    for i in range(len(s) - 1):
        lo, hi = s[i], s[i + 1]
        if hi > 0 and (hi - lo) / hi <= tol:
            return lo
    return 0.0


def process_symbol(args):
    sym, is_fno, path_str = args
    req_vr = 1.5 if is_fno else 2.0
    res = defaultdict(list)
    dates = set()
    try:
        raw = json.loads(Path(path_str).read_text(encoding="utf-8")).get("candles", [])
        if len(raw) < 10000:
            return res, dates
        df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
        df1["dt"] = pd.to_datetime(df1["ts"])
        df1 = df1.set_index("dt").sort_index()
    except Exception:
        return res, dates

    daily = df1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
    dh = daily["high"].to_numpy(dtype=float)
    dl = daily["low"].to_numpy(dtype=float)
    dd = [idx.strftime("%Y-%m-%d") for idx in daily.index]
    eq_map = {}
    for k in range(2, len(dd)):
        # Highs
        h1, h2 = dh[k - 1], dh[k - 2]
        hm = max(h1, h2)
        eqh_2d_03 = hm if (hm > 0 and abs(h1 - h2) / hm <= 0.003) else 0.0
        eqh_2d_05 = hm if (hm > 0 and abs(h1 - h2) / hm <= 0.005) else 0.0
        # Lows
        l1, l2 = dl[k - 1], dl[k - 2]
        lm = min(l1, l2)
        eql_2d_03 = lm if (max(l1, l2) > 0 and abs(l1 - l2) / max(l1, l2) <= 0.003) else 0.0
        eql_2d_05 = lm if (max(l1, l2) > 0 and abs(l1 - l2) / max(l1, l2) <= 0.005) else 0.0

        h_lvls = {
            "2D_03": eqh_2d_03,
            "2D_05": eqh_2d_05,
            "5D_03": best_eq_high(dh[max(0, k - 5):k], 0.003),
            "10D_03": best_eq_high(dh[max(0, k - 10):k], 0.003),
            "20D_03": best_eq_high(dh[max(0, k - 20):k], 0.003),
            "30D_03": best_eq_high(dh[max(0, k - 30):k], 0.003),
            "60D_03": best_eq_high(dh[max(0, k - 60):k], 0.003),
        }
        l_lvls = {
            "2D_03": eql_2d_03,
            "2D_05": eql_2d_05,
            "5D_03": best_eq_low(dl[max(0, k - 5):k], 0.003),
            "10D_03": best_eq_low(dl[max(0, k - 10):k], 0.003),
            "20D_03": best_eq_low(dl[max(0, k - 20):k], 0.003),
            "30D_03": best_eq_low(dl[max(0, k - 30):k], 0.003),
            "60D_03": best_eq_low(dl[max(0, k - 60):k], 0.003),
        }
        eq_map[dd[k]] = (h_lvls, l_lvls)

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
        if d_str not in eq_map or len(g) < 18:
            continue
        h_lvls, l_lvls = eq_map[d_str]
        dates.add(d_str)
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
            if t < "09:30" or t > "11:15":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
            if vr < req_vr:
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

            # SHORT (Equal Highs)
            if uw >= 0.70 and d5a[i] <= -10.0:
                sl05 = h + 0.5 * atr
                rp05 = (sl05 - ep) / ep if ep > 0 else 0.0
                sl10 = h + 1.0 * atr
                rp10 = (sl10 - ep) / ep if ep > 0 else 0.0
                rc05 = rc10 = None
                for tag, lv in h_lvls.items():
                    if lv <= 0 or orb_hi >= lv or not (h > lv and c < lv):
                        continue
                    bname = f"EQH_{tag}_SHORT"
                    if bname not in taken and (0.003 <= rp05 <= 0.030):
                        if rc05 is None:
                            tgt = ep - max(2.0 * (sl05 - ep), ep * 0.010)
                            rc05, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl05, tgt, rp05)
                        res[bname].append({"date": d_str, "sym": sym, "net_pnl": rc05 * CAP_PER_TRADE, "r": rc05 / rp05})
                        taken.add(bname)
                    if tag == "2D_03" and "EQH_2D_03_SL1.0" not in taken and (0.003 <= rp10 <= 0.035):
                        if rc10 is None:
                            tgt = ep - max(2.0 * (sl10 - ep), ep * 0.010)
                            rc10, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl10, tgt, rp10)
                        res["EQH_2D_03_SL1.0"].append({"date": d_str, "sym": sym, "net_pnl": rc10 * CAP_PER_TRADE, "r": rc10 / rp10})
                        taken.add("EQH_2D_03_SL1.0")

            # LONG (Equal Lows — Reverse!)
            if lw >= 0.70 and d5a[i] >= 10.0:
                sl05 = l - 0.5 * atr
                rp05 = (ep - sl05) / ep if ep > 0 else 0.0
                rc05 = None
                for tag, lv in l_lvls.items():
                    if lv <= 0 or orb_lo <= lv or not (l < lv and c > lv):
                        continue
                    bname = f"EQL_{tag}_LONG"
                    if bname not in taken and (0.003 <= rp05 <= 0.030):
                        if rc05 is None:
                            tgt = ep + max(2.0 * (ep - sl05), ep * 0.010)
                            rc05, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "LONG", ep, sl05, tgt, rp05)
                        res[bname].append({"date": d_str, "sym": sym, "net_pnl": rc05 * CAP_PER_TRADE, "r": rc05 / rp05})
                        taken.add(bname)

    return dict(res), dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, s.upper() in fno_set, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing Equal Highs (SHORT) & Equal Lows (LONG) across {len(tasks)} NSE stocks (4 workers)...", flush=True)

    merged = defaultdict(list)
    all_dates = set()
    done = 0
    with ProcessPoolExecutor(max_workers=4) as ex:
        for res, dates in ex.map(process_symbol, tasks, chunksize=8):
            done += 1
            all_dates.update(dates)
            for k, v in res.items():
                merged[k].extend(v)
            if done % 200 == 0:
                print(f"  ...{done}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "EQH_2D_03_SHORT", "EQH_2D_03_SL1.0", "EQH_2D_05_SHORT",
        "EQH_5D_03_SHORT", "EQH_10D_03_SHORT", "EQH_20D_03_SHORT", "EQH_30D_03_SHORT", "EQH_60D_03_SHORT",
        "EQL_2D_03_LONG", "EQL_2D_05_LONG",
        "EQL_5D_03_LONG", "EQL_10D_03_LONG", "EQL_20D_03_LONG", "EQL_30D_03_LONG", "EQL_60D_03_LONG",
    ]
    print(f"\n=== EQUAL HIGHS (SHORT) & EQUAL LOWS (LONG) — {len(tasks)} NSE STOCKS | {n_days}d (Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<20} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 116)
    for k in order:
        trs = merged.get(k, [])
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
