"""
scripts/backtest_ssrn_downday_shorts_995.py
-------------------------------------------
Full-universe (995 liquid NSE stocks | ~568d) SSRN test of
DOWN-DAY BREAKDOWN CONTINUATION & RELATIVE WEAKNESS SHORT strategies
(built specifically for red mornings like 2026-12-28 where 72% break PDL):

  1. ORB30 Breakdown SHORT + RVOL >= 2.0x / 3.0x (Zarattini / Gao et al.)
  2. Relative Weakness vs NIFTY + Below VWAP + ORB30 Break + RVOL >= 2.0x
  3. Below-VWAP Bounce Rejection SHORT (red candle off VWAP, RVOL >= 1.5x)
  4. PDL Breakdown + Below VWAP + RVOL >= 2.0x + Red NIFTY day
  5. Early Time-Exit (14:30 IST) vs EOD (15:15 IST) to check short-squeeze risk

Uses synchronized NIFTY.json (zero lookahead), Train (<2025-10-01) vs OOS (>=2025-10-01),
95% Wilson CI, 95% E(R) CI, Top-5-winners-removed PF (noT5), realistic MIS_COST = 0.0006.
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

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, MIS_COST, calc_stats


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


def sim_short_exit(opens, highs, lows, closes, times, start_j, ep, sl, tgt, exit_hhmm="15:15"):
    n = len(opens)
    ex = None
    for j in range(start_j, n):
        if opens[j] >= sl:
            ex = opens[j]; break
        if highs[j] >= sl:
            ex = sl; break
        if opens[j] <= tgt:
            ex = opens[j]; break
        if lows[j] <= tgt:
            ex = tgt; break
        if times[j] >= exit_hhmm:
            ex = closes[j]; break
    if ex is None:
        ex = closes[-1]
    return ((ep - ex) / ep) - MIS_COST


_NIFTY_MAP = {}


def init_worker(nifty_map):
    global _NIFTY_MAP
    _NIFTY_MAP = nifty_map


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

    daily = df1.resample("1D").agg({"low": "min"}).dropna()
    daily["pdl"] = daily["low"].shift(1)
    d_map = {idx.strftime("%Y-%m-%d"): float(r["pdl"]) for idx, r in daily.iterrows() if math.isfinite(r["pdl"])}

    df = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["vol20"] = df["volume"].rolling(20).mean().shift(1)
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")

    # Opening-30m 20-day avg volume (09:15 bar + 09:30 bar)
    op_mask = (df["time"] == "09:15")
    df["op_vol20"] = np.nan
    df.loc[op_mask, "op_vol20"] = df.loc[op_mask, "volume"].rolling(20).mean().shift(1)

    for d_str, g in df.groupby("date"):
        if d_str not in d_map or len(g) < 20:
            continue
        local_dates.add(d_str)
        pdl = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        vol20s = g["vol20"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        opv20 = g["op_vol20"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n = len(opens)
        if times[0] != "09:15" or times[1] != "09:30":
            continue

        orb30_hi = float(max(highs[0], highs[1]))
        orb30_lo = float(min(lows[0], lows[1]))
        orb30_mid = 0.5 * (orb30_hi + orb30_lo)
        rvol_op = (vols[0] / opv20[0]) if (math.isfinite(opv20[0]) and opv20[0] > 0) else 0.0
        n_ret30 = _NIFTY_MAP.get(d_str)
        s_ret30 = (closes[1] - opens[0]) / opens[0] if opens[0] > 0 else 0.0
        rel_weak = (n_ret30 is not None and s_ret30 < n_ret30 - 0.010)
        red_nifty = (n_ret30 is not None and n_ret30 < -0.002)

        typ = (highs + lows + closes) / 3.0
        vwap = np.cumsum(typ * vols) / np.maximum(np.cumsum(vols), 1.0)
        taken = set()

        def _sim(bname, start_j, ep, sl, rm=2.0, ex_t="15:15"):
            if bname in taken or start_j >= n:
                return
            rp = (sl - ep) / ep
            if not (0.0025 <= rp <= 0.035):
                return
            tgt = ep - max(rm * (sl - ep), ep * 0.008)
            ret = sim_short_exit(opens, highs, lows, closes, times, start_j, ep, sl, tgt, ex_t)
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        for i in range(2, n - 3):
            t = times[i]
            if t < "09:45" or t > "12:30":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0

            # 1. ORB30 Breakdown SHORT (morning 09:45-11:30)
            if t <= "11:30" and closes[i] < orb30_lo and closes[i - 1] >= orb30_lo:
                ep = closes[i]
                sl = max(orb30_mid, ep + 0.8 * atr)
                if rvol_op >= 2.0:
                    _sim("1a_ORB30_RV2_S_1515", i + 1, ep, sl, 2.0, "15:15")
                    _sim("1a_ORB30_RV2_S_1430", i + 1, ep, sl, 2.0, "14:30")
                if rvol_op >= 3.0:
                    _sim("1b_ORB30_RV3_S_1515", i + 1, ep, sl, 2.0, "15:15")
                    _sim("1b_ORB30_RV3_S_1430", i + 1, ep, sl, 2.0, "14:30")
                # 2. Relative Weakness vs NIFTY + Below VWAP
                if rel_weak and ep < vwap[i] and rvol_op >= 1.5:
                    _sim("2_RelWeak_ORB30_S_1515", i + 1, ep, sl, 2.0, "15:15")
                    _sim("2_RelWeak_ORB30_S_1430", i + 1, ep, sl, 2.0, "14:30")
                if red_nifty and rel_weak and ep < vwap[i] and rvol_op >= 2.0:
                    _sim("2b_RedNifty_RW_RV2_S", i + 1, ep, sl, 2.0, "15:15")

            # 3. Below-VWAP Bounce Rejection SHORT
            if closes[i] < vwap[i] and highs[i] >= vwap[i] and closes[i] < opens[i] and vr >= 1.5:
                sl_v = highs[i] + 0.4 * atr
                _sim("3_VWAP_Reject_RV1.5_S", i + 1, closes[i], sl_v, 2.0, "15:15")
                if red_nifty:
                    _sim("3b_VWAP_Reject_RedNifty_S", i + 1, closes[i], sl_v, 2.0, "15:15")

            # 4. PDL Breakdown + Below VWAP + RVOL>=2.0 + Red NIFTY
            if t <= "11:30" and closes[i] < pdl and closes[i - 1] >= pdl and closes[i] < vwap[i] and vr >= 2.0:
                sl_p = highs[i] + 0.5 * atr
                _sim("4_PDL_Break_VWAP_RV2_S", i + 1, closes[i], sl_p, 2.0, "15:15")
                if red_nifty:
                    _sim("4b_PDL_Break_RedNifty_S", i + 1, closes[i], sl_p, 2.0, "15:15")

    return dict(local_buckets), local_dates


def main():
    t0 = time.time()
    d1m = Path("data/ohlcv_1m_full")
    raw_n = json.loads((d1m / "NIFTY.json").read_text(encoding="utf-8")).get("candles", [])
    dfn = pd.DataFrame(raw_n, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw_n[0])])
    dfn["dt"] = pd.to_datetime(dfn["ts"])
    dfn = dfn.set_index("dt").sort_index()
    dfn15 = dfn.resample("15min", label="left", closed="left").agg({"open": "first", "close": "last"}).dropna()
    dfn15["date"] = dfn15.index.strftime("%Y-%m-%d")
    dfn15["time"] = dfn15.index.strftime("%H:%M")
    nifty_map = {}
    for d_str, g in dfn15.groupby("date"):
        if len(g) >= 2 and g["time"].iloc[0] == "09:15" and g["time"].iloc[1] == "09:30":
            op0 = float(g["open"].iloc[0])
            if op0 > 0:
                nifty_map[d_str] = (float(g["close"].iloc[1]) - op0) / op0
    print(f"Loaded NIFTY 30m returns for {len(nifty_map)} sessions.", flush=True)

    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    tasks = [(s, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing SSRN Down-Day Continuation SHORTs across {len(tasks)} NSE stocks...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    with ProcessPoolExecutor(max_workers=2, initializer=init_worker, initargs=(nifty_map,)) as ex:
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
        "1a_ORB30_RV2_S_1515", "1a_ORB30_RV2_S_1430",
        "1b_ORB30_RV3_S_1515", "1b_ORB30_RV3_S_1430",
        "2_RelWeak_ORB30_S_1515", "2_RelWeak_ORB30_S_1430",
        "2b_RedNifty_RW_RV2_S",
        "3_VWAP_Reject_RV1.5_S", "3b_VWAP_Reject_RedNifty_S",
        "4_PDL_Break_VWAP_RV2_S", "4b_PDL_Break_RedNifty_S",
    ]
    print(f"\n=== SSRN DOWN-DAY BREAKDOWN SHORTS | FULL NSE ({len(tasks)} stocks | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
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

    Path("data/backtest_ssrn_downday_shorts_995.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_ssrn_downday_shorts_995.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
