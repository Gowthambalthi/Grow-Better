"""
scripts/backtest_wick_vs_full_red_995.py
----------------------------------------
Apples-to-apples full-universe (995 liquid NSE stocks | ~577d) test:
When price pierces PDH (or 20D High) and closes back below, WHICH candle
pattern actually has the best edge?

  1. Wick Only (hi_w >= 70%)
  2. Full Red Candle (close < open, body >= 50% of range, close < level)
  3. Bearish Engulfing (red body > prev body, close < prev open)
  4. Hybrid (hi_w >= 50% AND close < open)
  5. ANY Close Back Inside (no wick/body filter)
  6. 2-Bar Trap (bar i-1 closes ABOVE level green, bar i full red closes BELOW)

Tested on both PDH (all-day & morning 09:30-11:30) and 20D High,
Train (<2025-10-01) vs OOS (>=2025-10-01), 95% Wilson CI, 95% E(R) CI,
Top-5-winners-removed PF (noT5), realistic NSE MIS_COST = 0.0006.
"""

import json
import math
import os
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


def pf_drop_top5(trs):
    pnls = sorted((t["net_pnl"] for t in trs), reverse=True)
    if len(pnls) <= 10:
        return 0.0
    trimmed = pnls[5:]
    gw = sum(x for x in trimmed if x > 0)
    gl = abs(sum(x for x in trimmed if x < 0))
    return (gw / gl) if gl > 0 else 0.0


def process_symbol(args):
    sym, path_str = args
    p = Path(path_str)
    local_buckets = defaultdict(list)
    local_dates = set()
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
        if len(raw) < 10000:
            return local_buckets, local_dates
        df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
        df1["dt"] = pd.to_datetime(df1["ts"])
        df1 = df1.set_index("dt").sort_index()
    except Exception:
        return local_buckets, local_dates

    daily = df1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
    daily["pdh"] = daily["high"].shift(1)
    daily["h20"] = daily["high"].rolling(20).max().shift(1)
    d_map = {
        idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["h20"]) if math.isfinite(r["h20"]) else 0.0)
        for idx, r in daily.iterrows()
        if math.isfinite(r["pdh"])
    }

    df = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")

    for d_str, g in df.groupby("date"):
        if d_str not in d_map or len(g) < 18:
            continue
        local_dates.add(d_str)
        pdh, h20 = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n = len(opens)
        taken = set()

        def _sim(bname, start_j, ep, sl, rm=2.0):
            if bname in taken or start_j >= n:
                return
            rp = (sl - ep) / ep
            if not (0.0025 <= rp <= 0.035):
                return
            tgt = ep - max(rm * (sl - ep), ep * 0.008)
            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, "SHORT", ep, sl, tgt, rp)
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        for i in range(1, n - 3):
            t = times[i]
            if t < "09:30" or t > "14:00":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            rng = max(highs[i] - lows[i], 1e-9)
            body = abs(closes[i] - opens[i])
            body_r = body / rng
            hi_w = (highs[i] - max(opens[i], closes[i])) / rng
            is_red = closes[i] < opens[i]
            prev_body = abs(closes[i - 1] - opens[i - 1])
            is_engulf = is_red and (body > prev_body) and (closes[i] < opens[i - 1]) and (closes[i - 1] > opens[i - 1])
            in_morn = (t <= "11:30")

            for lvl_tag, lvl in (("PDH", pdh), ("20D", h20)):
                if lvl <= 0:
                    continue
                # Single-bar pierce & close back inside
                if highs[i] > lvl and closes[i] < lvl:
                    ep = closes[i]
                    sl = highs[i] + 0.3 * atr
                    if hi_w >= 0.70:
                        _sim(f"{lvl_tag}_1_Wick70", i + 1, ep, sl)
                        if in_morn:
                            _sim(f"{lvl_tag}_Morn_1_Wick70", i + 1, ep, sl)
                    if is_red and body_r >= 0.50:
                        _sim(f"{lvl_tag}_2_FullRed50", i + 1, ep, sl)
                        if in_morn:
                            _sim(f"{lvl_tag}_Morn_2_FullRed50", i + 1, ep, sl)
                    if is_engulf:
                        _sim(f"{lvl_tag}_3_BearEngulf", i + 1, ep, sl)
                    if hi_w >= 0.50 and is_red:
                        _sim(f"{lvl_tag}_4_Hybrid_W50_Red", i + 1, ep, sl)
                        if in_morn:
                            _sim(f"{lvl_tag}_Morn_4_Hybrid_W50_Red", i + 1, ep, sl)
                    _sim(f"{lvl_tag}_5_AnyCloseInside", i + 1, ep, sl)

                # 2-Bar Trap: prev bar closed ABOVE level (green), this bar full red closes BELOW level
                if closes[i - 1] > lvl and closes[i - 1] > opens[i - 1] and is_red and closes[i] < lvl:
                    ep = closes[i]
                    sl = max(highs[i - 1], highs[i]) + 0.3 * atr
                    _sim(f"{lvl_tag}_6_TwoBar_Trap", i + 1, ep, sl)

    return dict(local_buckets), local_dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Comparing Wick vs Full Red vs Engulfing vs 2-Bar Trap across {len(tasks)} NSE stocks...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    workers = 2
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for idx, (lb, ld) in enumerate(ex.map(process_symbol, tasks, chunksize=4), 1):
            for k, v in lb.items():
                buckets[k].extend(v)
            all_dates.update(ld)
            if idx % 100 == 0 or idx == len(tasks):
                print(f"  ...{idx}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "PDH_1_Wick70", "PDH_2_FullRed50", "PDH_3_BearEngulf", "PDH_4_Hybrid_W50_Red", "PDH_5_AnyCloseInside", "PDH_6_TwoBar_Trap",
        "PDH_Morn_1_Wick70", "PDH_Morn_2_FullRed50", "PDH_Morn_4_Hybrid_W50_Red",
        "20D_1_Wick70", "20D_2_FullRed50", "20D_3_BearEngulf", "20D_4_Hybrid_W50_Red", "20D_5_AnyCloseInside", "20D_6_TwoBar_Trap",
        "20D_Morn_1_Wick70", "20D_Morn_2_FullRed50", "20D_Morn_4_Hybrid_W50_Red",
    ]
    print(f"\n=== WICK vs FULL RED vs ENGULFING vs 2-BAR TRAP | FULL NSE ({len(tasks)} stocks | {n_days}d) ===")
    print(f"{'Pattern':<28} | {'n (/d)':>12} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>12}")
    print("-" * 138)
    out_rows = []
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<28} |     0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        not5 = pf_drop_top5(trs)
        print(
            f"{k:<28} | {sa['trades']:5d} ({sa['calls_per_day']:5.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | {not5:5.2f} | "
            f"{er:+6.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | ₹{sa['total_pnl']:>11,.0f}"
        )
        out_rows.append({
            "strategy": k, "trades": sa["trades"], "calls_per_day": sa["calls_per_day"],
            "wr": sa["wr"], "wr_ci": [round(wl, 2), round(wh, 2)],
            "pf": sa["pf"], "no_top5_pf": round(not5, 3),
            "exp_r": round(er, 4), "exp_r_ci": [round(el, 4), round(eh, 4)],
            "train_pf": st["pf"], "oos_pf": so["pf"], "net_pnl": sa["total_pnl"],
        })

    Path("data/backtest_wick_vs_full_red_995.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_wick_vs_full_red_995.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
