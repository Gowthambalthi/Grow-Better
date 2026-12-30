"""
scripts/research_sweep_accuracy.py
----------------------------------
Accuracy research for the SHORT high-sweep family (Liquidity Sweep V1/V4/V5/V6/
V8/V9/V10, All-Highs, MTF 20D, EQH). One pooled event tape on 1-minute data,
then simple filters scored on TRAIN (< 2025-10-01) and OOS (>= 2025-10-01).

Event rule (close to the live code):
  * 15-minute bar, labels 09:30 .. 14:30 (bar end <= 14:45)
  * bar HIGH pierces a level and CLOSE comes back below it: PDH, 15m ORB high
    (09:15-09:29), 3-day high, 5-day high, 15-day high, 45-day high, 20-day high
  * upper wick >= 70% of the bar range
  * RVOL >= 1.5x the last-20-bar average volume (F&O names)
  * 1m confirm: the first 1m bar at the sweep bar close (label end or end+1)
    whose close < open and close < level -> entry = that 1m close
  * stop = sweep bar high + 0.5 * ATR14 (15m), risk 0.3% .. 3.0%
  * target = 2R (min 1.0%), exit on 1m bars, stop first, EOD 15:15
  * one event per symbol per day (the first sweep that passes)
  * cost 0.06% round trip

Features per event: time bucket, level, freshness, wick, RVOL, penetration in
ATR, stop risk %, gap %, prior-day return, prior-5-day return, day return so
far, previous close vs 20-day EMA, VWAP side, day of week, equal-weight market
return at the same time, market prior-day return, stock minus market prior day.

Run:  python -u scripts/research_sweep_accuracy.py [--limit N]
"""
import glob
import json
import math
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
D1M = ROOT / "data" / "ohlcv_1m_full"
OUT_JSON = ROOT / "data" / "sweep_accuracy_research.json"
OUT_EVENTS = ROOT / "scratch" / "sweep_accuracy_events.csv"

COST = 0.0006
TRAIN_CUTOFF = "2025-10-01"
MIN_RISK, MAX_RISK = 0.003, 0.030
MIN_WICK = 0.70
MIN_RVOL = 1.50
EOD_LAST = 15 * 60 + 14       # last 1m bar label used for exit (close = 15:15)
SWEEP_START, SWEEP_END = 9 * 60 + 30, 14 * 60 + 30
MORNING_END = 11 * 60 + 30
ORB_MIN = 9 * 60 + 45


def _shift(a, n=1):
    out = np.full(len(a), np.nan, dtype=float)
    if n < len(a):
        out[n:] = a[:-n]
    return out


def _rollmax_prev(a, k):
    out = np.full(len(a), np.nan, dtype=float)
    for i in range(k, len(a)):
        w = a[i - k:i]
        if not np.isnan(w).any():
            out[i] = float(np.max(w))
    return out


def _sim1m(H, L, C, start, eod, entry, stop, tgt):
    """Exit on 1m bars from `start`..`eod`; tgt may be None (hold to EOD)."""
    px, why = float(C[eod]), "EOD"
    for k in range(start, eod + 1):
        if H[k] >= stop:
            px, why = stop, "SL"
            break
        if tgt is not None and L[k] <= tgt:
            px, why = tgt, "TGT"
            break
    raw = (entry - px) / entry
    return raw - COST, why


def process_symbol(sym):
    fp = D1M / f"{sym}.json"
    if not fp.exists():
        return None
    try:
        raw = orjson.loads(fp.read_bytes()).get("candles") or []
    except Exception:
        return None
    if len(raw) < 20000:
        return None
    ts = [r[0] for r in raw]
    nums = np.asarray([r[1:6] for r in raw], dtype=np.float64)
    O, H, L, C, V = nums.T
    dates = np.asarray([s[:10] for s in ts])
    mins = np.asarray([int(s[11:13]) * 60 + int(s[14:16]) for s in ts])
    keep = (mins >= 555) & (mins <= 929)
    O, H, L, C, V = O[keep], H[keep], L[keep], C[keep], V[keep]
    dates, mins = dates[keep], mins[keep]
    if len(O) < 5000:
        return None

    # ---- 1m bars per day ---------------------------------------------------
    uq_d, ds = np.unique(dates, return_index=True)
    de = np.r_[ds[1:], len(dates)] - 1
    n_days = len(uq_d)
    if n_days < 60:
        return None
    day_o = O[ds]
    day_h = np.maximum.reduceat(H, ds)
    day_l = np.minimum.reduceat(L, ds)
    day_c = C[de]
    day_v = np.add.reduceat(V, ds)

    pdc = _shift(day_c)
    pdh = _shift(day_h)
    pdl = _shift(day_l)
    pdc2 = _shift(day_c, 2)
    pdc6 = _shift(day_c, 6)
    d3h = _rollmax_prev(day_h, 3)
    d5h = _rollmax_prev(day_h, 5)
    d15h = _rollmax_prev(day_h, 15)
    d20h = _rollmax_prev(day_h, 20)
    d45h = _rollmax_prev(day_h, 45)
    ema20 = pd.Series(day_c).ewm(span=20, adjust=False).mean().to_numpy()
    ema20p = _shift(ema20)
    prev_ret = np.where((pdc > 0) & (pdc2 > 0), pdc / pdc2 - 1.0, np.nan)
    prior5_ret = np.where((pdc > 0) & (pdc6 > 0), pdc / pdc6 - 1.0, np.nan)
    gap_pct = np.where(pdc > 0, day_o / pdc - 1.0, np.nan)

    # ---- 15m bars ----------------------------------------------------------
    slot = (mins - 555) // 15
    dcode = np.searchsorted(uq_d, dates)
    bar_id = dcode * 100 + slot
    buq, bs = np.unique(bar_id, return_index=True)
    be = np.r_[bs[1:], len(dates)] - 1
    bO = O[bs]
    bH = np.maximum.reduceat(H, bs)
    bL = np.minimum.reduceat(L, bs)
    bC = C[be]
    bV = np.add.reduceat(V, bs)
    bslot = buq % 100
    bday = buq // 100
    bmin = 555 + bslot * 15

    # ATR14 on 15m bars
    bpc = np.r_[bC[0], bC[:-1]]
    btr = np.maximum(bH - bL, np.maximum(np.abs(bH - bpc), np.abs(bL - bpc)))
    atr = pd.Series(btr).rolling(14).mean().to_numpy()
    vol20 = pd.Series(bV).rolling(20).mean().shift(1).to_numpy()
    # bar day-open and day-VWAP
    bday_open = day_o[bday]
    tpv = (bH + bL + bC) / 3.0 * bV
    bvwap = (pd.Series(tpv).groupby(bday).cumsum().to_numpy()
             / np.maximum(pd.Series(bV).groupby(bday).cumsum().to_numpy(), 1e-9))

    # market intraday return matrix per (day, 15m slot); aggregated in main
    mat = np.full((n_days, 25), np.nan, dtype=np.float32)
    mat[bday, bslot] = np.where(bday_open > 0, bC / bday_open - 1.0, np.nan)

    # bar ranges of each day in the 15m array
    day_bar_start = np.searchsorted(bday, np.arange(n_days), side="left")
    day_bar_end = np.searchsorted(bday, np.arange(n_days), side="right")

    events = []
    for i in range(1, n_days):          # need a previous day
        d = str(uq_d[i])
        j0, j1 = int(day_bar_start[i]), int(day_bar_end[i]) - 1
        if j1 - j0 < 8:
            continue
        orb_h = float(bH[j0]) if int(bmin[j0]) == 555 else 0.0
        lvl_defs = [
            ("PDH", float(pdh[i]) if np.isfinite(pdh[i]) else 0.0),
            ("ORB", orb_h),
            ("3D", float(d3h[i]) if np.isfinite(d3h[i]) else 0.0),
            ("5D", float(d5h[i]) if np.isfinite(d5h[i]) else 0.0),
            ("15D", float(d15h[i]) if np.isfinite(d15h[i]) else 0.0),
            ("45D", float(d45h[i]) if np.isfinite(d45h[i]) else 0.0),
            ("20D", float(d20h[i]) if np.isfinite(d20h[i]) else 0.0),
        ]
        # EOD index inside this day
        day_last = int(de[i])
        eod_idx = day_last
        while eod_idx > int(ds[i]) and mins[eod_idx] > EOD_LAST:
            eod_idx -= 1
        if eod_idx <= int(ds[i]) or mins[eod_idx] > EOD_LAST:
            continue

        taken = False
        for j in range(j0 + 1, j1 + 1):
            t_min = int(bmin[j])
            if t_min < SWEEP_START or t_min > SWEEP_END:
                continue
            rng = bH[j] - bL[j]
            if rng <= 0 or not np.isfinite(atr[j]) or atr[j] <= 0 or not np.isfinite(vol20[j]) or vol20[j] <= 0:
                continue
            hiw = (bH[j] - max(bO[j], bC[j])) / rng
            rvol = bV[j] / vol20[j]
            if hiw < MIN_WICK or rvol < MIN_RVOL:
                continue
            hits = []
            for name, lvl in lvl_defs:
                if lvl <= 0 or np.isnan(lvl):
                    continue
                if name == "ORB" and t_min < ORB_MIN:
                    continue
                if bH[j] > lvl and bC[j] < lvl:
                    hits.append((name, lvl))
            if not hits:
                continue
            primary_name, primary_lvl = hits[0]
            fresh = bool(orb_h > 0 and primary_lvl > 0 and orb_h < primary_lvl)

            # 1m confirm in the two bars right after the 15m bar close
            end_min = t_min + 15
            k_confirm = -1
            for k in (int(be[j]) + 1, int(be[j]) + 2):
                if k > eod_idx:
                    break
                if mins[k] < end_min or mins[k] > end_min + 1:
                    continue
                if C[k] < O[k] and C[k] < primary_lvl:
                    k_confirm = k
                    break
            if k_confirm < 0:
                continue
            entry = float(C[k_confirm])
            stop = float(bH[j] + 0.5 * atr[j])
            risk_pct = (stop - entry) / entry if entry > 0 else 0.0
            if not (MIN_RISK <= risk_pct <= MAX_RISK):
                continue
            tgt = entry - max(2.0 * (stop - entry), entry * 0.010)
            sim_start = k_confirm + 1
            if sim_start > eod_idx:
                continue
            net_ret, why2 = _sim1m(H, L, C, sim_start, eod_idx, entry, stop, tgt)
            r_mult = (net_ret * entry) / (stop - entry)
            # secondary exit variants (same entry)
            def _rvar(tgt_mult, eod_last, use_target=True):
                t2 = entry - max(tgt_mult * (stop - entry), entry * 0.010) if use_target else None
                e2 = eod_idx
                while e2 > int(ds[i]) and mins[e2] > eod_last:
                    e2 -= 1
                if e2 < sim_start:
                    e2 = eod_idx
                nr, _ = _sim1m(H, L, C, sim_start, e2, entry, stop, t2)
                return round((nr * entry) / (stop - entry), 4)

            ev = {
                "symbol": sym, "date": d,
                "split": "OOS" if d >= TRAIN_CUTOFF else "TRAIN",
                "year": d[:4],
                "bar_min": t_min, "t_label": f"{t_min // 60:02d}:{t_min % 60:02d}",
                "bucket": ("A_0930_1030" if t_min < 630 else
                           "B_1030_1130" if t_min < 690 else
                           "C_1130_1300" if t_min < 780 else "D_1300_1430"),
                "morning": int(t_min < MORNING_END),
                "level": primary_name,
                "levels": "+".join(h[0] for h in hits),
                "n_levels": len(hits),
                "fresh": int(fresh),
                "wick": round(float(hiw), 4),
                "rvol": round(float(rvol), 3),
                "atr_pct": round(float(atr[j] / entry * 100.0), 3),
                "pen_atr": round(float((bH[j] - primary_lvl) / atr[j]), 3),
                "risk_pct": round(float(risk_pct * 100.0), 3),
                "gap_pct": round(float(gap_pct[i] * 100.0), 3) if np.isfinite(gap_pct[i]) else None,
                "prev_ret": round(float(prev_ret[i] * 100.0), 3) if np.isfinite(prev_ret[i]) else None,
                "prior5_ret": round(float(prior5_ret[i] * 100.0), 3) if np.isfinite(prior5_ret[i]) else None,
                "day_ret": round(float((entry / day_o[i] - 1.0) * 100.0), 3),
                "ema20_above": int(np.isfinite(ema20p[i]) and pdc[i] > ema20p[i]),
                "vwap_above": int(entry > float(bvwap[j])),
                "dow": int(pd.Timestamp(d).weekday()),
                "entry": round(entry, 3),
                "stop": round(stop, 3),
                "target": round(tgt, 3),
                "why": why2,
                "net_ret_pct": round(net_ret * 100.0, 4),
                "r_mult": round(float(r_mult), 4),
                "r_15R": _rvar(1.5, EOD_LAST),
                "r_20R": round(float(r_mult), 4),
                "r_25R": _rvar(2.5, EOD_LAST),
                "r_notgt_1515": _rvar(0.0, EOD_LAST, use_target=False),
                "r_20R_1525": _rvar(2.0, 15 * 60 + 24),
                "_mkt_key": f"{d}_{t_min}",
            }
            events.append(ev)
            taken = True
            break
        if taken:
            pass
    return events, [str(x) for x in uq_d], mat, np.where(np.isfinite(prev_ret), prev_ret, np.nan).astype(np.float32)


def _stats(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "avg_net": 0.0}
    rr = np.array([r["r_mult"] for r in rows], dtype=float)
    nr = np.array([r["net_ret_pct"] for r in rows], dtype=float)
    wins = nr > 0
    gw = float(nr[wins].sum())
    gl = float(abs(nr[~wins].sum())) or 1e-9
    return {"n": n, "wr": round(float(wins.mean()) * 100.0, 2),
            "pf": round(gw / gl, 3), "exp_r": round(float(rr.mean()), 4),
            "avg_net": round(float(nr.mean()), 4)}


def _both(rows, pred):
    tr = [r for r in rows if r["split"] == "TRAIN" and pred(r)]
    oo = [r for r in rows if r["split"] == "OOS" and pred(r)]
    return _stats(tr), _stats(oo)


def main():
    limit = None
    for i, a in enumerate(sys.argv):
        if a == "--limit" and i + 1 < len(sys.argv):
            limit = int(sys.argv[i + 1])
    fno = json.loads((ROOT / "data" / "fno_underlyings.json").read_text())["symbols"]
    syms = [s for s in sorted(set(fno)) if (D1M / f"{s}.json").exists()]
    if limit:
        syms = syms[:limit]
    print(f"symbols: {len(syms)} (F&O with 1m_full file)", flush=True)

    import multiprocessing as mp
    ctx = mp.get_context("fork") if hasattr(os, "fork") else mp.get_context("spawn")
    all_events = []
    t0 = time.time()
    coverage = []
    prev_lists = defaultdict(list)
    mat_sum = defaultdict(float)
    mat_cnt = defaultdict(int)

    def _acc_market(res):
        _evs, dates_l, mat, prev_l = res
        for i, d in enumerate(dates_l):
            if np.isfinite(prev_l[i]):
                prev_lists[d].append(float(prev_l[i]))
            row = mat[i]
            for sl in range(25):
                v = float(row[sl])
                if np.isfinite(v):
                    key = f"{d}_{555 + sl * 15}"
                    mat_sum[key] += v
                    mat_cnt[key] += 1

    n_workers = min(6, os.cpu_count() or 1)
    print(f"workers: {n_workers}", flush=True)
    if limit:
        for n, sym in enumerate(syms, 1):
            try:
                res = process_symbol(sym)
            except Exception as exc:
                print(f"  ERR {sym}: {exc}", flush=True)
                continue
            if res:
                _acc_market(res)
                all_events.extend(res[0])
                coverage.append((sym, len(res[0])))
            if n % 10 == 0 or n == len(syms):
                print(f"  [{n}/{len(syms)}] events={len(all_events)} elapsed={time.time() - t0:.0f}s", flush=True)
    else:
        with ctx.Pool(processes=n_workers) as pool:
            for n, res in enumerate(pool.imap_unordered(process_symbol, syms, chunksize=1), 1):
                if res:
                    _acc_market(res)
                    all_events.extend(res[0])
                    coverage.append((n, len(res[0])))
                if n % 10 == 0 or n == len(syms):
                    print(f"  [{n}/{len(syms)}] events={len(all_events)} elapsed={time.time() - t0:.0f}s", flush=True)

    # attach market features
    mkt_prev = {d: float(np.mean(v)) for d, v in prev_lists.items() if v}
    mkt_intra = {k: (mat_sum[k] / mat_cnt[k]) for k in mat_sum if mat_cnt[k]}
    for e in all_events:
        e["mkt_ret"] = round(mkt_intra.get(e["_mkt_key"], float("nan")) * 100.0, 3) if e["_mkt_key"] in mkt_intra else None
        mp = mkt_prev.get(e["date"])
        e["mkt_prev"] = round(mp * 100.0, 3) if mp is not None else None
        e["rs_prev"] = (round(e["prev_ret"] - e["mkt_prev"], 3)
                        if e["prev_ret"] is not None and e["mkt_prev"] is not None else None)
        e.pop("_mkt_key", None)

    if not all_events:
        print("NO EVENTS")
        return
    df = pd.DataFrame(all_events)
    df.to_csv(OUT_EVENTS, index=False)
    print(f"\nevents={len(df)} symbols_with_events={len(coverage)} -> {OUT_EVENTS}", flush=True)

    res = {"meta": {"symbols": len(syms), "symbols_with_events": len(coverage),
                    "events": len(all_events), "cost_pct": 0.06,
                    "train_cutoff": TRAIN_CUTOFF,
                    "rule": "15m SHORT high sweep wick>=70% rvol>=1.5 1m-confirm stop=high+0.5ATR 2R 15:15 EOD"},
           "base": {"TRAIN": _stats([r for r in all_events if r["split"] == "TRAIN"]),
                    "OOS": _stats([r for r in all_events if r["split"] == "OOS"]),
                    "ALL": _stats(all_events)}}
    print("\nBASE", json.dumps(res["base"]))

    def _rng(v, lo, hi):
        return v is not None and (lo is None or v >= lo) and (hi is None or v <= hi)

    filters = {
        "morning_0930_1130": lambda r: r["morning"] == 1,
        "bucket_A_0930_1030": lambda r: r["bucket"] == "A_0930_1030",
        "bucket_B_1030_1130": lambda r: r["bucket"] == "B_1030_1130",
        "bucket_C_1130_1300": lambda r: r["bucket"] == "C_1130_1300",
        "bucket_D_1300_1430": lambda r: r["bucket"] == "D_1300_1430",
        "fresh_orb_below_level": lambda r: r["fresh"] == 1,
        "not_fresh": lambda r: r["fresh"] == 0,
        "wick_ge_80": lambda r: r["wick"] >= 0.80,
        "wick_ge_85": lambda r: r["wick"] >= 0.85,
        "rvol_ge_2": lambda r: r["rvol"] >= 2.0,
        "rvol_ge_2_5": lambda r: r["rvol"] >= 2.5,
        "rvol_ge_3": lambda r: r["rvol"] >= 3.0,
        "pen_atr_ge_0_25": lambda r: r["pen_atr"] >= 0.25,
        "pen_atr_ge_0_50": lambda r: r["pen_atr"] >= 0.50,
        "pen_atr_lt_0_25": lambda r: r["pen_atr"] < 0.25,
        "risk_lt_1pct": lambda r: r["risk_pct"] < 1.0,
        "risk_ge_1pct": lambda r: r["risk_pct"] >= 1.0,
        "gap_up_gt_0_5": lambda r: _rng(r["gap_pct"], 0.5, None),
        "gap_down_lt_-0_5": lambda r: _rng(r["gap_pct"], None, -0.5),
        "gap_flat": lambda r: _rng(r["gap_pct"], -0.5, 0.5),
        "prev_day_red": lambda r: _rng(r["prev_ret"], None, 0.0),
        "prev_day_green": lambda r: _rng(r["prev_ret"], 0.0, None),
        "prior5_down": lambda r: _rng(r["prior5_ret"], None, 0.0),
        "prior5_up": lambda r: _rng(r["prior5_ret"], 0.0, None),
        "below_ema20": lambda r: r["ema20_above"] == 0,
        "above_ema20": lambda r: r["ema20_above"] == 1,
        "below_vwap": lambda r: r["vwap_above"] == 0,
        "above_vwap": lambda r: r["vwap_above"] == 1,
        "day_red_at_entry": lambda r: r["day_ret"] < 0,
        "day_green_at_entry": lambda r: r["day_ret"] > 0,
        "day_red_gt_1pct": lambda r: r["day_ret"] < -1.0,
        "day_green_gt_1pct": lambda r: r["day_ret"] > 1.0,
        "mkt_weak_at_entry": lambda r: _rng(r["mkt_ret"], None, 0.0),
        "mkt_strong_at_entry": lambda r: _rng(r["mkt_ret"], 0.0, None),
        "mkt_prev_red": lambda r: _rng(r["mkt_prev"], None, 0.0),
        "mkt_prev_green": lambda r: _rng(r["mkt_prev"], 0.0, None),
        "stock_underperform_prev": lambda r: _rng(r["rs_prev"], None, 0.0),
        "stock_outperform_prev": lambda r: _rng(r["rs_prev"], 0.0, None),
        "dow_mon": lambda r: r["dow"] == 0,
        "dow_tue": lambda r: r["dow"] == 1,
        "dow_wed": lambda r: r["dow"] == 2,
        "dow_thu": lambda r: r["dow"] == 3,
        "dow_fri": lambda r: r["dow"] == 4,
    }
    for lvl in ("PDH", "ORB", "3D", "5D", "15D", "45D", "20D"):
        filters[f"level_{lvl}"] = (lambda L: (lambda r: r["level"] == L))(lvl)
    filters["multi_level"] = lambda r: r["n_levels"] >= 2
    filters["atr_pct_ge_1"] = lambda r: r["atr_pct"] >= 1.0
    filters["atr_pct_lt_1"] = lambda r: r["atr_pct"] < 1.0

    frows = []
    for name, fn in filters.items():
        tr, oo = _both(all_events, fn)
        frows.append({"filter": name, "TRAIN": tr, "OOS": oo,
                      "min_pf": round(min(tr["pf"], oo["pf"]), 3) if tr["n"] and oo["n"] else 0.0})
    frows.sort(key=lambda x: (-(x["min_pf"]), -x["OOS"]["n"]))
    res["filters"] = frows
    print("\n== SINGLE FILTERS (sorted by min TRAIN/OOS PF) ==")
    for f in frows:
        tr, oo = f["TRAIN"], f["OOS"]
        print(f"{f['filter']:<26} TR n={tr['n']:5d} wr={tr['wr']:5.1f} pf={tr['pf']:5.2f} | OOS n={oo['n']:5d} wr={oo['wr']:5.1f} pf={oo['pf']:5.2f} er={oo['exp_r']:+.3f}")

    # combos of the main candidate ideas (binary ideas only)
    combos = {
        "morning+below_ema20": lambda r: r["morning"] == 1 and r["ema20_above"] == 0,
        "morning+mkt_weak": lambda r: r["morning"] == 1 and _rng(r["mkt_ret"], None, 0.0),
        "morning+gap_up": lambda r: r["morning"] == 1 and _rng(r["gap_pct"], 0.5, None),
        "morning+day_green": lambda r: r["morning"] == 1 and r["day_ret"] > 0,
        "morning+above_vwap": lambda r: r["morning"] == 1 and r["vwap_above"] == 1,
        "morning+below_vwap": lambda r: r["morning"] == 1 and r["vwap_above"] == 0,
        "morning+fresh": lambda r: r["morning"] == 1 and r["fresh"] == 1,
        "morning+rvol_ge_2": lambda r: r["morning"] == 1 and r["rvol"] >= 2.0,
        "morning+wick_ge_80": lambda r: r["morning"] == 1 and r["wick"] >= 0.80,
        "morning+pen_ge_0_25": lambda r: r["morning"] == 1 and r["pen_atr"] >= 0.25,
        "morning+mkt_weak+gap_up": lambda r: r["morning"] == 1 and _rng(r["mkt_ret"], None, 0.0) and _rng(r["gap_pct"], 0.5, None),
        "morning+mkt_weak+below_ema20": lambda r: r["morning"] == 1 and _rng(r["mkt_ret"], None, 0.0) and r["ema20_above"] == 0,
        "morning+above_vwap+gap_up": lambda r: r["morning"] == 1 and r["vwap_above"] == 1 and _rng(r["gap_pct"], 0.5, None),
        "morning+above_vwap+day_green": lambda r: r["morning"] == 1 and r["vwap_above"] == 1 and r["day_ret"] > 0,
        "morning+above_vwap+prev_green": lambda r: r["morning"] == 1 and r["vwap_above"] == 1 and _rng(r["prev_ret"], 0.0, None),
        "morning+above_vwap+mkt_weak": lambda r: r["morning"] == 1 and r["vwap_above"] == 1 and _rng(r["mkt_ret"], None, 0.0),
        "morning+follow_through_below_level": lambda r: r["morning"] == 1 and r["vwap_above"] == 0 and r["day_ret"] < 0,
        "morning+wf_rvol": lambda r: r["morning"] == 1 and r["rvol"] >= 2.0 and r["wick"] >= 0.80,
        "morning+level_PDH+above_vwap": lambda r: r["morning"] == 1 and r["level"] == "PDH" and r["vwap_above"] == 1,
        "morning+level_3D_15D_45D_20D": lambda r: r["morning"] == 1 and r["level"] in ("3D", "15D", "45D", "20D"),
    }
    crows = []
    for name, fn in combos.items():
        tr, oo = _both(all_events, fn)
        crows.append({"combo": name, "TRAIN": tr, "OOS": oo,
                      "min_pf": round(min(tr["pf"], oo["pf"]), 3) if tr["n"] and oo["n"] else 0.0})
    crows.sort(key=lambda x: (-(x["min_pf"]), -x["OOS"]["n"]))
    res["combos"] = crows
    print("\n== COMBOS ==")
    for f in crows:
        tr, oo = f["TRAIN"], f["OOS"]
        print(f"{f['combo']:<40} TR n={tr['n']:5d} wr={tr['wr']:5.1f} pf={tr['pf']:5.2f} | OOS n={oo['n']:5d} wr={oo['wr']:5.1f} pf={oo['pf']:5.2f} er={oo['exp_r']:+.3f}")

    # exit variants on the base and on the morning slice
    ex = {}
    for label, sel in (("ALL", lambda r: True), ("morning", lambda r: r["morning"] == 1)):
        rows = [r for r in all_events if sel(r)]
        ex[label] = {}
        for col in ("r_15R", "r_20R", "r_25R", "r_notgt_1515", "r_20R_1525"):
            ex[label][col] = {}
            for sp in ("TRAIN", "OOS"):
                sub = [r for r in rows if r["split"] == sp]
                if not sub:
                    continue
                rr = np.array([r[col] for r in sub], dtype=float)
                nr = np.array([r["net_ret_pct"] for r in sub], dtype=float)
                # r_col already includes the round-trip cost; risk_pct is in percent
                rp = np.array([r["risk_pct"] for r in sub], dtype=float)
                net = rr * rp
                wins = net > 0
                gw = float(net[wins].sum()); gl = float(abs(net[~wins].sum())) or 1e-9
                ex[label][col][sp] = {"n": len(sub), "wr": round(float(wins.mean()) * 100, 2),
                                      "pf": round(gw / gl, 3), "exp_r": round(float(rr.mean()), 4)}
    res["exits"] = ex
    print("\n== EXIT VARIANTS ==")
    for label, d in ex.items():
        for col, sp in d.items():
            print(f"{label:<8} {col:<14} TR {sp.get('TRAIN')} OOS {sp.get('OOS')}")

    # by year
    yr = {}
    for y in sorted(set(r["year"] for r in all_events)):
        s = _stats([r for r in all_events if r["year"] == y])
        yr[y] = s
    res["by_year"] = yr
    print("\n== BY YEAR ==")
    for y, s in yr.items():
        print(y, s)

    # by level
    lv = {}
    for L in ("PDH", "ORB", "3D", "5D", "15D", "45D", "20D"):
        tr, oo = _both(all_events, (lambda LL: (lambda r: r["level"] == LL))(L))
        lv[L] = {"TRAIN": tr, "OOS": oo}
    res["by_level"] = lv

    OUT_JSON.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT_JSON}")


if __name__ == "__main__":
    main()
