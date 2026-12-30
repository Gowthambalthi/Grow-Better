"""
scripts/backtest_ssrn_top_strategies_995.py
-------------------------------------------
Strict, anti-overfit full-universe (995 liquid NSE stocks) bake-off of
the 4 strongest peer-reviewed / SSRN intraday equity strategies:

  1. Gao, Han, Li & Zhou (JFE 2018) — First 30m -> Last 30m/45m Intraday Momentum
  2. VWAP Z-Score Mean Reversion + Exhaustion Candle
  3. Zarattini & Aziz (2023) — Stocks-in-Play (RVOL>=2.0x) 15m ORB
  4. Akbas, Boehmer et al. — Tug-of-War Selective Gap Rejection (first 15m opposite close)

Tested across ALL 995 liquid NSE stocks (~577d), Train (<2025-10-01) vs OOS (>=2025-10-01),
95% Wilson CI, 95% E(R) CI, Leave-top-5-winners-out PF (noT5), realistic MIS_COST = 0.0006.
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

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, MIS_COST, calc_stats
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

    daily = df1.resample("1D").agg({"close": "last", "volume": "sum"}).dropna()
    daily["pdc"] = daily["close"].shift(1)
    daily["dvol20"] = daily["volume"].rolling(20).mean().shift(1)
    d_map = {
        idx.strftime("%Y-%m-%d"): (float(r["pdc"]), float(r["dvol20"]))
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
        if d_str not in d_map or len(g) < 22:
            continue
        local_dates.add(d_str)
        pdc, _ = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        opv20 = g["op_vol20"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n = len(opens)
        taken = set()

        def _sim_sl(bname, start_j, side, ep, sl, tgt):
            if bname in taken or start_j >= n:
                return
            rp = ((ep - sl) / ep) if side == "LONG" else ((sl - ep) / ep)
            if not (0.0025 <= rp <= 0.040):
                return
            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, side, ep, sl, tgt, rp)
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        def _sim_time(bname, entry_idx, exit_idx, side):
            if bname in taken or entry_idx >= n or exit_idx <= entry_idx or exit_idx >= n:
                return
            ep = opens[entry_idx]
            ex = closes[exit_idx]
            if ep <= 0:
                return
            ret = ((ex - ep) / ep if side == "LONG" else (ep - ex) / ep) - MIS_COST
            rp = 0.01  # normalized 1% risk unit for time-exit comparison
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        # --- 1. Gao, Han, Li & Zhou (2018) Market Intraday Momentum ---
        if times[0] == "09:15" and times[1] == "09:30":
            r_30m = (closes[1] - pdc) / pdc
            r_30m_open = (closes[1] - opens[0]) / opens[0] if opens[0] > 0 else 0.0
            idx_1430 = int(np.searchsorted(times, "14:30"))
            idx_1445 = int(np.searchsorted(times, "14:45"))
            idx_1515 = min(n - 1, int(np.searchsorted(times, "15:15")))
            if idx_1430 < idx_1515 and times[idx_1430] == "14:30":
                if r_30m >= 0.015:
                    _sim_time("1a_Gao_Last45m_Up1.5_L", idx_1430, idx_1515, "LONG")
                    if is_fno:
                        _sim_time("1b_Gao_FnO_Last45m_Up1.5_L", idx_1430, idx_1515, "LONG")
                elif r_30m <= -0.015:
                    _sim_time("1a_Gao_Last45m_Dn1.5_S", idx_1430, idx_1515, "SHORT")
                    if is_fno:
                        _sim_time("1b_Gao_FnO_Last45m_Dn1.5_S", idx_1430, idx_1515, "SHORT")
            if idx_1445 < idx_1515 and times[idx_1445] == "14:45":
                if r_30m >= 0.020:
                    _sim_time("1c_Gao_Last30m_Up2.0_L", idx_1445, idx_1515, "LONG")
                elif r_30m <= -0.020:
                    _sim_time("1c_Gao_Last30m_Dn2.0_S", idx_1445, idx_1515, "SHORT")
                if r_30m_open >= 0.015:
                    _sim_time("1d_Gao_Open30m_Last30m_L", idx_1445, idx_1515, "LONG")
                elif r_30m_open <= -0.015:
                    _sim_time("1d_Gao_Open30m_Last30m_S", idx_1445, idx_1515, "SHORT")

        # --- 4. Akbas, Boehmer et al. — Selective Gap Rejection ---
        if times[0] == "09:15" and pdc > 0:
            gap = (opens[0] - pdc) / pdc
            atr0 = atrs[0] if (math.isfinite(atrs[0]) and atrs[0] > 0) else opens[0] * 0.008
            if gap >= 0.015 and closes[0] < opens[0]:
                sl = highs[0] + 0.3 * atr0
                _sim_sl("4_Akbas_GapUp1.5_Red15_S", 1, "SHORT", closes[0], sl, closes[0] - 2.0 * (sl - closes[0]))
                if is_fno:
                    _sim_sl("4b_Akbas_FnO_GapUp1.5_Red15_S", 1, "SHORT", closes[0], sl, closes[0] - 2.0 * (sl - closes[0]))
            elif gap <= -0.015 and closes[0] > opens[0]:
                sl = lows[0] - 0.3 * atr0
                _sim_sl("4_Akbas_GapDn1.5_Grn15_L", 1, "LONG", closes[0], sl, closes[0] + 2.0 * (closes[0] - sl))
                if is_fno:
                    _sim_sl("4b_Akbas_FnO_GapDn1.5_Grn15_L", 1, "LONG", closes[0], sl, closes[0] + 2.0 * (closes[0] - sl))

        # --- 3. Zarattini & Aziz (2023) — Stocks-in-Play 15m ORB ---
        if times[0] == "09:15" and math.isfinite(opv20[0]) and opv20[0] > 0:
            rvol_op = vols[0] / opv20[0]
            if rvol_op >= 2.0:
                orb_hi, orb_lo = highs[0], lows[0]
                if n > 2 and closes[1] > orb_hi:
                    _sim_sl("3_Zarattini_SIP_ORB15_L", 2, "LONG", closes[1], orb_lo, closes[1] + 2.5 * (closes[1] - orb_lo))
                elif n > 2 and closes[1] < orb_lo:
                    _sim_sl("3_Zarattini_SIP_ORB15_S", 2, "SHORT", closes[1], orb_hi, closes[1] - 2.5 * (orb_hi - closes[1]))
            if rvol_op >= 3.0:
                orb_hi, orb_lo = highs[0], lows[0]
                if n > 2 and closes[1] > orb_hi:
                    _sim_sl("3b_Zarattini_RV3_ORB15_L", 2, "LONG", closes[1], orb_lo, closes[1] + 2.5 * (closes[1] - orb_lo))
                elif n > 2 and closes[1] < orb_lo:
                    _sim_sl("3b_Zarattini_RV3_ORB15_S", 2, "SHORT", closes[1], orb_hi, closes[1] - 2.5 * (orb_hi - closes[1]))

        # --- 2. VWAP Z-Score Mean Reversion + Exhaustion ---
        typ = (highs + lows + closes) / 3.0
        cum_pv = np.cumsum(typ * vols)
        cum_v = np.maximum(np.cumsum(vols), 1.0)
        vwap = cum_pv / cum_v
        diff = closes - vwap
        for i in range(6, n - 2):
            if times[i] < "10:15" or times[i] > "14:15":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            sd = float(np.std(diff[:i], ddof=1))
            if sd <= 1e-6:
                continue
            z = diff[i] / sd
            if z >= 2.0 and closes[i] < opens[i]:
                sl = highs[i] + 0.5 * atr
                _sim_sl("2_VWAP_Z2.0_Exh_S", i + 1, "SHORT", closes[i], sl, vwap[i])
            elif z <= -2.0 and closes[i] > opens[i]:
                sl = lows[i] - 0.5 * atr
                _sim_sl("2_VWAP_Z2.0_Exh_L", i + 1, "LONG", closes[i], sl, vwap[i])
            if z >= 2.5 and closes[i] < opens[i]:
                sl = highs[i] + 0.5 * atr
                _sim_sl("2b_VWAP_Z2.5_Exh_S", i + 1, "SHORT", closes[i], sl, vwap[i])
            elif z <= -2.5 and closes[i] > opens[i]:
                sl = lows[i] - 0.5 * atr
                _sim_sl("2b_VWAP_Z2.5_Exh_L", i + 1, "LONG", closes[i], sl, vwap[i])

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
    print(f"Running SSRN Top-4 Intraday Bake-Off across FULL NSE ({len(tasks)} stocks, 15m)...", flush=True)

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
        "1a_Gao_Last45m_Up1.5_L", "1a_Gao_Last45m_Dn1.5_S",
        "1b_Gao_FnO_Last45m_Up1.5_L", "1b_Gao_FnO_Last45m_Dn1.5_S",
        "1c_Gao_Last30m_Up2.0_L", "1c_Gao_Last30m_Dn2.0_S",
        "1d_Gao_Open30m_Last30m_L", "1d_Gao_Open30m_Last30m_S",
        "2_VWAP_Z2.0_Exh_S", "2_VWAP_Z2.0_Exh_L",
        "2b_VWAP_Z2.5_Exh_S", "2b_VWAP_Z2.5_Exh_L",
        "3_Zarattini_SIP_ORB15_L", "3_Zarattini_SIP_ORB15_S",
        "3b_Zarattini_RV3_ORB15_L", "3b_Zarattini_RV3_ORB15_S",
        "4_Akbas_GapUp1.5_Red15_S", "4_Akbas_GapDn1.5_Grn15_L",
        "4b_Akbas_FnO_GapUp1.5_Red15_S", "4b_Akbas_FnO_GapDn1.5_Grn15_L",
    ]
    print(f"\n=== SSRN TOP-4 INTRADAY STRATEGIES | FULL NSE ({len(tasks)} stocks | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
    print(f"{'Strategy':<32} | {'n (/d)':>12} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>12}")
    print("-" * 142)
    out_rows = []
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<32} |     0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        not5 = pf_drop_top5(trs)
        print(
            f"{k:<32} | {sa['trades']:5d} ({sa['calls_per_day']:5.2f}) | "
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

    Path("data/backtest_ssrn_top_strategies_995.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_ssrn_top_strategies_995.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
