"""
scripts/backtest_fvg_plus_orb_995.py
------------------------------------
Full-universe (995 liquid NSE stocks | ~577d) anti-overfit backtest of
FVG + ORB (Opening Range Breakout) combined strategies:

  1. ORB15 Breakout + FVG Retest (no RVOL filter)          [SHORT & LONG]
  2. ORB15 Breakout + FVG Retest + RVOL>=2.0x (09:15 bar)  [SHORT & LONG]
  3. ORB15 Breakout + FVG Retest + RVOL>=3.0x (Zarattini)  [SHORT & LONG]
  4. ORB15 Breakout + FVG Retest + Gap>=1.0% aligned       [SHORT & LONG]
  5. ORB15 + FVG + RVOL>=2.0x + SL=ORB midpoint            [SHORT & LONG]
  6. ORB15 + FVG + RVOL>=3.0x + F&O only                   [SHORT & LONG]
  7. Baseline: Plain ORB15 RVOL>=3.0x (NO FVG)             [SHORT & LONG]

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
    sym, path_str, is_fno = args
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

    daily = df1.resample("1D").agg({"close": "last"}).dropna()
    daily["pdc"] = daily["close"].shift(1)
    d_map = {
        idx.strftime("%Y-%m-%d"): float(r["pdc"])
        for idx, r in daily.iterrows()
        if math.isfinite(r["pdc"]) and r["pdc"] > 0
    }

    df = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")

    # Opening-bar 20-day average volume (strictly shifted, zero lookahead)
    op_mask = (df["time"] == "09:15")
    df["op_vol20"] = np.nan
    df.loc[op_mask, "op_vol20"] = df.loc[op_mask, "volume"].rolling(20).mean().shift(1)

    for d_str, g in df.groupby("date"):
        if d_str not in d_map or len(g) < 20:
            continue
        local_dates.add(d_str)
        pdc = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        opv20 = g["op_vol20"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n = len(opens)
        if times[0] != "09:15":
            continue

        orb_hi, orb_lo = float(highs[0]), float(lows[0])
        orb_mid = 0.5 * (orb_hi + orb_lo)
        gap_pct = (opens[0] - pdc) / pdc
        rvol_op = (vols[0] / opv20[0]) if (math.isfinite(opv20[0]) and opv20[0] > 0) else 0.0
        taken = set()

        def _sim(bname, start_j, side, ep, sl, rm=2.5):
            if bname in taken or start_j >= n:
                return
            rp = ((ep - sl) / ep) if side == "LONG" else ((sl - ep) / ep)
            if not (0.0025 <= rp <= 0.040):
                return
            tgt = (ep + max(rm * (ep - sl), ep * 0.008)) if side == "LONG" else (ep - max(rm * (sl - ep), ep * 0.008))
            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, side, ep, sl, tgt, rp)
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        # Baseline: Plain ORB15 RVOL>=3.0x (NO FVG)
        if rvol_op >= 3.0 and n > 2:
            if closes[1] > orb_hi:
                _sim("7_BASE_ORB15_RV3_NoFVG_L", 2, "LONG", closes[1], orb_lo, 2.5)
            elif closes[1] < orb_lo:
                _sim("7_BASE_ORB15_RV3_NoFVG_S", 2, "SHORT", closes[1], orb_hi, 2.5)

        # FVG + ORB15 combined (09:45 - 11:30)
        for i in range(2, n - 3):
            t = times[i]
            if t < "09:45" or t > "11:30":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue

            # Bearish FVG breaking below ORB low
            if highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1] and closes[i] < orb_lo:
                f_lo, f_hi = float(highs[i]), float(lows[i - 2])
                if (f_hi - f_lo) >= 0.20 * atr:
                    for j in range(i + 1, min(n - 1, i + 7)):
                        if highs[j] >= f_lo:
                            ep = min(max(opens[j], f_lo), f_hi)
                            sl_fvg = f_hi + 0.3 * atr
                            sl_mid = max(orb_mid, f_hi + 0.1 * atr)
                            _sim("1_ORB15_FVG_S", j + 1, "SHORT", ep, sl_fvg, 2.0)
                            if rvol_op >= 2.0:
                                _sim("2_ORB15_FVG_RV2_S", j + 1, "SHORT", ep, sl_fvg, 2.0)
                                _sim("5_ORB15_FVG_RV2_MidSL_S", j + 1, "SHORT", ep, sl_mid, 2.0)
                            if rvol_op >= 3.0:
                                _sim("3_ORB15_FVG_RV3_S", j + 1, "SHORT", ep, sl_fvg, 2.0)
                                if is_fno:
                                    _sim("6_ORB15_FVG_RV3_FnO_S", j + 1, "SHORT", ep, sl_fvg, 2.0)
                            if gap_pct <= -0.01:
                                _sim("4_ORB15_FVG_GapDn1_S", j + 1, "SHORT", ep, sl_fvg, 2.0)
                            break

            # Bullish FVG breaking above ORB high
            if lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1] and closes[i] > orb_hi:
                f_lo, f_hi = float(highs[i - 2]), float(lows[i])
                if (f_hi - f_lo) >= 0.20 * atr:
                    for j in range(i + 1, min(n - 1, i + 7)):
                        if lows[j] <= f_hi:
                            ep = max(min(opens[j], f_hi), f_lo)
                            sl_fvg = f_lo - 0.3 * atr
                            sl_mid = min(orb_mid, f_lo - 0.1 * atr)
                            _sim("1_ORB15_FVG_L", j + 1, "LONG", ep, sl_fvg, 2.0)
                            if rvol_op >= 2.0:
                                _sim("2_ORB15_FVG_RV2_L", j + 1, "LONG", ep, sl_fvg, 2.0)
                                _sim("5_ORB15_FVG_RV2_MidSL_L", j + 1, "LONG", ep, sl_mid, 2.0)
                            if rvol_op >= 3.0:
                                _sim("3_ORB15_FVG_RV3_L", j + 1, "LONG", ep, sl_fvg, 2.0)
                                if is_fno:
                                    _sim("6_ORB15_FVG_RV3_FnO_L", j + 1, "LONG", ep, sl_fvg, 2.0)
                            if gap_pct >= 0.01:
                                _sim("4_ORB15_FVG_GapUp1_L", j + 1, "LONG", ep, sl_fvg, 2.0)
                            break

    return dict(local_buckets), local_dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    }
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, str(d1m / f"{s}.json"), s.upper() in fno_set) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing FVG + ORB15 combined across FULL NSE ({len(tasks)} stocks)...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    workers = min(4, max(1, (os.cpu_count() or 2) - 1))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for idx, (lb, ld) in enumerate(ex.map(process_symbol, tasks, chunksize=12), 1):
            for k, v in lb.items():
                buckets[k].extend(v)
            all_dates.update(ld)
            if idx % 200 == 0 or idx == len(tasks):
                print(f"  ...{idx}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "7_BASE_ORB15_RV3_NoFVG_S", "7_BASE_ORB15_RV3_NoFVG_L",
        "1_ORB15_FVG_S", "1_ORB15_FVG_L",
        "2_ORB15_FVG_RV2_S", "2_ORB15_FVG_RV2_L",
        "3_ORB15_FVG_RV3_S", "3_ORB15_FVG_RV3_L",
        "4_ORB15_FVG_GapDn1_S", "4_ORB15_FVG_GapUp1_L",
        "5_ORB15_FVG_RV2_MidSL_S", "5_ORB15_FVG_RV2_MidSL_L",
        "6_ORB15_FVG_RV3_FnO_S", "6_ORB15_FVG_RV3_FnO_L",
    ]
    print(f"\n=== FVG + ORB15 COMBINED | FULL NSE ({len(tasks)} stocks | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
    print(f"{'Strategy':<28} | {'n (/d)':>12} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>12}")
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

    Path("data/backtest_fvg_plus_orb_995.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_fvg_plus_orb_995.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
