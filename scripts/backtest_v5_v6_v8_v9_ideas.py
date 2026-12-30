"""Backtest the user's exact V5, V6, V8, and V9 ideas across all 1,006 NSE stocks.

- 15m pass (data/ohlcv_15m): fast single-process scan over all ~138 sessions
- 5m pass (data/ohlcv_1m_full): parallel ProcessPoolExecutor scan over 1m -> 5m bars

R-multiple definition: R = Net PnL / Initial Cash Risk (after 0.06% MIS round-trip cost).
"""

import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_v5_v6_v8_v9_ideas.json"
MIS_COST = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / d
    return [round(max(0.0, (c - m) * 100), 2), round(min(100.0, (c + m) * 100), 2)]


def exp_ci(r_vals: List[float], z: float = 1.96) -> List[float]:
    n = len(r_vals)
    if n < 2:
        return [0.0, 0.0]
    arr = np.array(r_vals, dtype=float)
    mu = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return [round(mu - z * se, 3), round(mu + z * se, 3)]


def summarize(trades: List[Tuple[float, float]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {
            "n": 0, "wr": 0.0, "wr_ci95": [0.0, 0.0],
            "pf": 0.0, "exp_r": 0.0, "exp_r_ci95": [0.0, 0.0], "avg_net_pct": 0.0,
        }
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    pf = round(gw / gl, 3) if gl > 0 else 99.0
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "wr_ci95": wilson_ci(wins, n),
        "pf": pf,
        "exp_r": round(float(np.mean(rvals)), 3),
        "exp_r_ci95": exp_ci(rvals),
        "avg_net_pct": round(float(np.mean([r * 100.0 for r in rets])), 3),
    }


def is_top_sweep_or_doji(o: float, h: float, l: float, c: float, lvl: float, min_wick: float, near_pct: float = 0.0020) -> bool:
    if lvl <= 0:
        return False
    rng = h - l
    if rng <= 0:
        return False
    hi_w = (h - max(o, c)) / rng
    body_r = abs(c - o) / rng
    return h >= lvl * (1.0 - near_pct) and c <= lvl and (hi_w >= min_wick or (body_r <= 0.25 and hi_w >= 0.35))


def is_bot_sweep_or_doji(o: float, h: float, l: float, c: float, lvl: float, min_wick: float, near_pct: float = 0.0020) -> bool:
    if lvl <= 0:
        return False
    rng = h - l
    if rng <= 0:
        return False
    lo_w = (min(o, c) - l) / rng
    body_r = abs(c - o) / rng
    return l <= lvl * (1.0 + near_pct) and c >= lvl and (lo_w >= min_wick or (body_r <= 0.25 and lo_w >= 0.35))


def find_equal_level(vals: List[float], tol: float, pick_max: bool = True) -> float:
    """Return equal/clustered level if at least 2 of the last 3 days are within tol, else 0.0."""
    n = len(vals)
    if n < 2:
        return 0.0
    best = 0.0
    for a in range(n):
        va = vals[a]
        if va <= 0:
            continue
        for b in range(a + 1, n):
            vb = vals[b]
            if vb <= 0:
                continue
            ref = max(va, vb)
            if abs(va - vb) / ref <= tol:
                cand = max(va, vb) if pick_max else min(va, vb)
                if best == 0.0 or (cand > best if pick_max else cand < best):
                    best = cand
    return best


def sim_exit(future: List[Tuple[str, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    """Return (net_ret, r_mult)."""
    ex_px = future[-1][4]  # close of last bar <= 15:25
    for _, _, fh, fl, _, _ in future:
        if side == "SHORT":
            if fh >= sl:
                ex_px = sl
                break
            if fl <= tgt:
                ex_px = tgt
                break
        else:
            if fl <= sl:
                ex_px = sl
                break
            if fh >= tgt:
                ex_px = tgt
                break
    raw_ret = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net_ret = raw_ret - MIS_COST
    risk = max(abs(sl - ep), 1e-6)
    return (net_ret, (net_ret * ep) / risk)


def run_15m(symbols: List[str], fno_set: set) -> Tuple[str, int, Dict[str, Any]]:
    names = [
        "V5_Strict70_AnyClose_2R",
        "V5_Strict70_RedConf_2R",
        "V5_Strict70_RedConf_1.5R",
        "V6_Current_NearDoji_1.5R",
        "V6_StrictWick70_NF_1.5R",
        "V8_PDH_ORB_0.8pct_2R",
        "V8_PDH_H2_0.8pct_2R",
        "V8_PDH_H2_or_ORB_2R",
        "V8_All3_Stacked_2R",
        "V9_EqualHigh_0.5pct_15m",
        "V9_EqualHigh_0.3pct_15m",
        "V9_PrevPrevHigh_Only_15m",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in names}
    all_dates = set()
    sym_data = []

    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or []
        except Exception:
            continue
        days: Dict[str, List[Tuple[str, float, float, float, float, float]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days.setdefault(d, []).append((hhmm, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)))
        if len(days) < 5:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dbars = sorted(days[d], key=lambda x: x[0])
            dh = max(x[2] for x in dbars)
            if i < 2:
                for _, o, h, l, c, v in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh)
                continue

            pdh = day_h[-1]
            h2 = day_h[-2]
            last3 = day_h[-3:]
            eq_h_05 = find_equal_level(last3, 0.005, True)
            eq_h_03 = find_equal_level(last3, 0.003, True)
            day_h.append(dh)

            orb_hi = dbars[0][2] if dbars[0][0] == "09:15" else 0.0
            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            split_k = "OOS" if d >= split_date else "IS"
            taken = set()

            # V8 confluence zones
            z_pdh_orb = min(pdh, orb_hi) if (pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / max(pdh, orb_hi) <= 0.008) else 0.0
            z_pdh_h2 = min(pdh, h2) if (pdh > 0 and h2 > 0 and abs(pdh - h2) / max(pdh, h2) <= 0.008) else 0.0
            z_all3 = min(pdh, orb_hi, h2) if (pdh > 0 and orb_hi > 0 and h2 > 0 and (max(pdh, orb_hi, h2) - min(pdh, orb_hi, h2)) / max(pdh, orb_hi, h2) <= 0.010) else 0.0

            for j, (t, o, h, l, c, v) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr14 = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0 or t < "09:30" or t > "14:45":
                    continue
                vr = v / vol20
                if vr < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                def _add(sname: str, rmult: float, min_tgt: float = 0.010):
                    if sname in taken:
                        return
                    ep = c
                    sl = h + 0.5 * atr14
                    rp = (sl - ep) / ep if ep > 0 else 0.0
                    if not (0.003 <= rp <= 0.030):
                        return
                    tgt = ep - max(rmult * (sl - ep), ep * min_tgt)
                    taken.add(sname)
                    res[sname][split_k].append(sim_exit(future, "SHORT", ep, sl, tgt))

                # V5: Strict long wick >= 70% sweep above PDH or ORB High
                strict_pdh_or_orb = (pdh > 0 and h > pdh and c < pdh and hi_w >= 0.70) or (orb_hi > 0 and h > orb_hi and c < orb_hi and hi_w >= 0.70)
                if strict_pdh_or_orb:
                    _add("V5_Strict70_AnyClose_2R", 2.0, 0.010)
                    if c < o:
                        _add("V5_Strict70_RedConf_2R", 2.0, 0.010)
                        _add("V5_Strict70_RedConf_1.5R", 1.5, 0.008)

                # V6: Fresh PDH or ORB High, 1.5R
                if (pdh_fresh and is_top_sweep_or_doji(o, h, l, c, pdh, 0.70)) or (orb_hi > 0 and is_top_sweep_or_doji(o, h, l, c, orb_hi, 0.70)):
                    _add("V6_Current_NearDoji_1.5R", 1.5, 0.008)
                if (pdh_fresh and h > pdh and c < pdh and hi_w >= 0.70) or (orb_hi > 0 and h > orb_hi and c < orb_hi and hi_w >= 0.70):
                    _add("V6_StrictWick70_NF_1.5R", 1.5, 0.008)

                # V8: Stacked Confluence
                if z_pdh_orb > 0 and is_top_sweep_or_doji(o, h, l, c, z_pdh_orb, 0.70):
                    _add("V8_PDH_ORB_0.8pct_2R", 2.0, 0.010)
                if z_pdh_h2 > 0 and is_top_sweep_or_doji(o, h, l, c, z_pdh_h2, 0.70):
                    _add("V8_PDH_H2_0.8pct_2R", 2.0, 0.010)
                if (z_pdh_orb > 0 and is_top_sweep_or_doji(o, h, l, c, z_pdh_orb, 0.70)) or (z_pdh_h2 > 0 and is_top_sweep_or_doji(o, h, l, c, z_pdh_h2, 0.70)):
                    _add("V8_PDH_H2_or_ORB_2R", 2.0, 0.010)
                if z_all3 > 0 and is_top_sweep_or_doji(o, h, l, c, z_all3, 0.70):
                    _add("V8_All3_Stacked_2R", 2.0, 0.010)

                # V9: Equal Highs (2 of 3 days) or Prev-Prev High (H_{t-2})
                if eq_h_05 > 0 and is_top_sweep_or_doji(o, h, l, c, eq_h_05, 0.70):
                    _add("V9_EqualHigh_0.5pct_15m", 2.0, 0.010)
                if eq_h_03 > 0 and is_top_sweep_or_doji(o, h, l, c, eq_h_03, 0.70):
                    _add("V9_EqualHigh_0.3pct_15m", 2.0, 0.010)
                if h2 > 0 and is_top_sweep_or_doji(o, h, l, c, h2, 0.70):
                    _add("V9_PrevPrevHigh_Only_15m", 2.0, 0.010)

    out = {}
    for k in names:
        out[k] = {"IS": summarize(res[k]["IS"]), "OOS": summarize(res[k]["OOS"])}
    return split_date, len(sorted_dates), out


def _process_5m_chunk(args: Tuple[List[Tuple[str, bool]], str]) -> Dict[str, Dict[str, List[Tuple[float, float]]]]:
    chunk, split_date = args
    names = [
        "V9_EqualHigh_0.5pct_5m_2R",
        "V9_EqualHigh_0.5pct_5m_1.5R",
        "V9_EqualHigh_0.3pct_5m_2R",
        "V9_EqualLow_0.5pct_5m_LONG",
        "V9_PrevPrevHigh_Only_5m_2R",
        "V8_PDH_H2_or_ORB_5m_2R",
        "V5_Strict70_RedConf_5m_2R",
        "V6_Current_NearDoji_5m_1.5R",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in names}

    for sym, is_fno in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        days5: Dict[str, Dict[str, List[float]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if ts < "2026-03-27" or len(ts) < 16:
                continue
            hhmm = ts[11:16]
            if hhmm < "09:15" or hhmm > "15:25":
                continue
            d = ts[:10]
            hh = int(hhmm[:2])
            mm = int(hhmm[3:5])
            k5 = f"{hh:02d}:{(mm // 5) * 5:02d}"
            dd = days5.setdefault(d, {})
            cur = dd.get(k5)
            bo, bh, bl, bc, bv = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)
            if cur is None:
                dd[k5] = [bo, bh, bl, bc, bv]
            else:
                if bh > cur[1]:
                    cur[1] = bh
                if bl < cur[2]:
                    cur[2] = bl
                cur[3] = bc
                cur[4] += bv
        if len(days5) < 5:
            continue

        req_vr = 1.5 if is_fno else 2.0
        s_days = sorted(days5.keys())
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        day_l: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dd = days5[d]
            keys = sorted(dd.keys())
            dbars = [(k, dd[k][0], dd[k][1], dd[k][2], dd[k][3], dd[k][4]) for k in keys]
            dh = max(x[2] for x in dbars)
            dl = min(x[3] for x in dbars)
            if i < 2:
                for _, o, h, l, c, v in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh)
                day_l.append(dl)
                continue

            pdh = day_h[-1]
            h2 = day_h[-2]
            last3_h = day_h[-3:]
            last3_l = day_l[-3:]
            eq_h_05 = find_equal_level(last3_h, 0.005, True)
            eq_h_03 = find_equal_level(last3_h, 0.003, True)
            eq_l_05 = find_equal_level(last3_l, 0.005, False)
            day_h.append(dh)
            day_l.append(dl)

            orb_bars = [x for x in dbars if x[0] <= "09:25"]
            orb_hi = max(x[2] for x in orb_bars) if orb_bars else 0.0
            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            z_pdh_orb = min(pdh, orb_hi) if (pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / max(pdh, orb_hi) <= 0.008) else 0.0
            z_pdh_h2 = min(pdh, h2) if (pdh > 0 and h2 > 0 and abs(pdh - h2) / max(pdh, h2) <= 0.008) else 0.0

            split_k = "OOS" if d >= split_date else "IS"
            taken = set()

            for j, (t, o, h, l, c, v) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr5 = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr5 <= 0 or t < "09:30" or t > "14:45":
                    continue
                if v / vol20 < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                future = dbars[j + 1:]
                if not future:
                    continue
                atr15_eq = atr5 * 3.0

                def _add5(sname: str, side: str, rmult: float, min_tgt: float = 0.008):
                    if sname in taken:
                        return
                    ep = c
                    sl = (h + 0.5 * atr15_eq) if side == "SHORT" else (l - 0.5 * atr15_eq)
                    rp = abs(sl - ep) / ep if ep > 0 else 0.0
                    if not (0.003 <= rp <= 0.030):
                        return
                    dist = max(rmult * abs(sl - ep), ep * min_tgt)
                    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
                    taken.add(sname)
                    res[sname][split_k].append(sim_exit(future, side, ep, sl, tgt))

                if eq_h_05 > 0 and is_top_sweep_or_doji(o, h, l, c, eq_h_05, 0.70):
                    _add5("V9_EqualHigh_0.5pct_5m_2R", "SHORT", 2.0, 0.010)
                    _add5("V9_EqualHigh_0.5pct_5m_1.5R", "SHORT", 1.5, 0.008)
                if eq_h_03 > 0 and is_top_sweep_or_doji(o, h, l, c, eq_h_03, 0.70):
                    _add5("V9_EqualHigh_0.3pct_5m_2R", "SHORT", 2.0, 0.010)
                if eq_l_05 > 0 and is_bot_sweep_or_doji(o, h, l, c, eq_l_05, 0.70):
                    _add5("V9_EqualLow_0.5pct_5m_LONG", "LONG", 2.0, 0.010)
                if h2 > 0 and is_top_sweep_or_doji(o, h, l, c, h2, 0.70):
                    _add5("V9_PrevPrevHigh_Only_5m_2R", "SHORT", 2.0, 0.010)
                if (z_pdh_orb > 0 and is_top_sweep_or_doji(o, h, l, c, z_pdh_orb, 0.70)) or (z_pdh_h2 > 0 and is_top_sweep_or_doji(o, h, l, c, z_pdh_h2, 0.70)):
                    _add5("V8_PDH_H2_or_ORB_5m_2R", "SHORT", 2.0, 0.010)
                if c < o and hi_w >= 0.70 and ((pdh > 0 and h > pdh and c < pdh) or (orb_hi > 0 and h > orb_hi and c < orb_hi)):
                    _add5("V5_Strict70_RedConf_5m_2R", "SHORT", 2.0, 0.010)
                if (pdh_fresh and is_top_sweep_or_doji(o, h, l, c, pdh, 0.70)) or (orb_hi > 0 and is_top_sweep_or_doji(o, h, l, c, orb_hi, 0.70)):
                    _add5("V6_Current_NearDoji_5m_1.5R", "SHORT", 1.5, 0.008)

    return res


def run_5m_parallel(symbols: List[str], fno_set: set, split_date: str) -> Dict[str, Any]:
    items = [(s, s in fno_set) for s in symbols if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, (os.cpu_count() or 4)))
    chunks = [items[i::nw] for i in range(nw)]
    merged: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_process_5m_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])
    return {k: {"IS": summarize(v["IS"]), "OOS": summarize(v["OOS"])} for k, v in merged.items()}


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    print(f"Running 15m V5/V6/V8/V9 backtest across {len(symbols)} symbols...", flush=True)
    split15, n_days15, r15 = run_15m(symbols, fno_set)
    print(f"15m done ({n_days15} sessions, split={split15}).", flush=True)

    # Use same chronological split date for 5m comparison
    print(f"Running parallel 5m V5/V6/V8/V9 backtest across {len(symbols)} symbols...", flush=True)
    r5 = run_5m_parallel(symbols, fno_set, split15)
    print("5m done.", flush=True)

    all_res = {}
    all_res.update(r15)
    all_res.update(r5)
    payload = {"split_date": split15, "sessions_15m": n_days15, "friction_pct": 0.06, "strategies": all_res}
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== V5 / V6 / V8 / V9 IDEAS BACKTEST (OUT-OF-SAMPLE HOLDOUT) ===", flush=True)
    print(f"{'Strategy':<28} {'IS N':>6} {'IS PF':>6} | {'OOS N':>6} {'WR%':>7} {'WR 95% CI':>14} {'PF':>7} {'E(R)':>7} {'E(R) 95% CI':>16} {'AvgNet%':>8}", flush=True)
    for k, v in all_res.items():
        im, om = v["IS"], v["OOS"]
        wci = f"[{om['wr_ci95'][0]:.1f},{om['wr_ci95'][1]:.1f}]"
        rci = f"[{om['exp_r_ci95'][0]:+.3f},{om['exp_r_ci95'][1]:+.3f}]"
        print(f"{k:<28} {im['n']:>6} {im['pf']:>6.2f} | {om['n']:>6} {om['wr']:>6.2f}% {wci:>14} {om['pf']:>7.3f} {om['exp_r']:>+7.3f} {rci:>16} {om['avg_net_pct']:>+7.3f}%", flush=True)
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
