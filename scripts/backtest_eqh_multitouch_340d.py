"""Test the user's exact Equal-High (EQH) multi-touch SL-hunt SHORT strategy across 995 NSE stocks (~340 sessions).

Exact data: data/ohlcv_1m_full (2025-05-28 -> 2026-10-05) resampled to 15m with exact 1m last-5m delta.
60% IS (< 2026-03-15) / 40% OOS (>= 2026-03-15), 0.06% MIS friction, +1.0R auto break-even.
"""

import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_eqh_multitouch_340d.json"
MIS_COST = 0.0006


def find_eqh_cluster(highs: List[float], tol: float, min_touches: int) -> float:
    """Find highest cluster of >= min_touches daily highs within tol (relative) of each other."""
    n = len(highs)
    if n < min_touches:
        return 0.0
    best = 0.0
    for i in range(n):
        anchor = highs[i]
        if anchor <= 0:
            continue
        grp = [h for h in highs if h > 0 and abs(h - anchor) / max(h, anchor) <= tol]
        if len(grp) >= min_touches:
            lvl = max(grp)
            if lvl > best:
                best = lvl
    return best


def sim_short_be(future: List[Tuple[str, float, float, float, float, float, float, float]], ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    risk = max(sl - ep, 1e-6)
    be_trig = ep - risk
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _, _ in future:
        if fh >= cur_sl:
            ex_px = cur_sl
            break
        if fl <= tgt:
            ex_px = tgt
            break
        if not hit_be and fl <= be_trig:
            hit_be = True
            cur_sl = ep
    net = (ep - ex_px) / ep - MIS_COST
    return net, (net * ep) / risk


def _proc(args: Tuple[List[Tuple[str, bool]], str]) -> Dict[str, Dict[str, List[Tuple[float, float]]]]:
    chunk, split_date = args
    specs = [
        ("EQH_2D_2t_030", 2, 2, 0.003, 0.70),
        ("EQH_3D_2t_030", 3, 2, 0.003, 0.70),
        ("EQH_5D_2t_030", 5, 2, 0.003, 0.70),
        ("EQH_5D_2t_050", 5, 2, 0.005, 0.70),
        ("EQH_5D_3t_050", 5, 3, 0.005, 0.70),
        ("EQH_10D_2t_030", 10, 2, 0.003, 0.70),
        ("EQH_10D_3t_050", 10, 3, 0.005, 0.70),
        ("EQH_10D_2t_030_W60", 10, 2, 0.003, 0.60),
        ("EQH_15D_2t_030", 15, 2, 0.003, 0.70),
        ("EQH_15D_3t_050", 15, 3, 0.005, 0.70),
        ("EQH_20D_2t_030", 20, 2, 0.003, 0.70),
        ("EQH_20D_3t_050", 20, 3, 0.005, 0.70),
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {s[0]: {"IS": [], "OOS": []} for s in specs}

    for sym, is_fno in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            candles = orjson.loads(fp.read_bytes())
            if isinstance(candles, dict):
                candles = candles.get("candles") or []
        except Exception:
            continue

        days: Dict[str, Dict[str, List[float]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            hhmm = ts[11:16]
            if hhmm < "09:15" or hhmm > "15:29":
                continue
            d = ts[:10]
            hh = int(hhmm[:2])
            mm = int(hhmm[3:5])
            m_off = mm % 15
            k15 = f"{hh:02d}:{mm - m_off:02d}"
            bo, bh, bl, bc, bv = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)
            is_buy = bc >= bo
            dd = days.setdefault(d, {})
            cur = dd.get(k15)
            if cur is None:
                cur = [bo, bh, bl, bc, bv, 0.0, 0.0]
                dd[k15] = cur
            else:
                if bh > cur[1]: cur[1] = bh
                if bl < cur[2]: cur[2] = bl
                cur[3] = bc
                cur[4] += bv
            if m_off >= 10:
                if is_buy: cur[5] += bv
                else: cur[6] += bv

        if len(days) < 25:
            continue
        req_vr = 1.5 if is_fno else 2.0
        s_days = sorted(days.keys())
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dd = days[d]
            keys = sorted(dd.keys())
            dbars: List[Tuple[str, float, float, float, float, float, float, float]] = []
            for k in keys:
                o, h, l, c, v, bv5, sv5 = dd[k]
                d5 = (100.0 * (bv5 - sv5) / (bv5 + sv5)) if (bv5 + sv5) > 0 else 0.0
                dbars.append((k, o, h, l, c, v, d5, 0.0))
            dh = max(x[2] for x in dbars)
            if i < 20:
                for _, o, h, l, c, v, _, _ in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh)
                continue

            lvls = {name: find_eqh_cluster(day_h[-lb:], tol, mt) for name, lb, mt, tol, _ in specs}
            day_h.append(dh)
            orb_hi = dbars[0][2] if dbars[0][0] == "09:15" else 0.0
            split_k = "OOS" if d >= split_date else "IS"
            taken = set()

            for j, (t, o, h, l, c, v, d5, _) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v); hist_tr.append(tr); prev_c = c

                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr <= 0 or t < "09:30" or t > "11:30":
                    continue
                if v / vol20 < req_vr or d5 > -10.0:
                    continue
                hi_w = (h - max(o, c)) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                for name, _, _, _, min_w in specs:
                    if name in taken or hi_w < min_w:
                        continue
                    lvl = lvls[name]
                    if lvl <= 0 or (orb_hi > 0 and orb_hi >= lvl):
                        continue
                    if not (h > lvl and c < lvl and (h - lvl) >= 0.25 * atr):
                        continue
                    sl = h + 0.75 * atr
                    rp = (sl - c) / c if c > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        continue
                    tgt = c - max(2.0 * (sl - c), c * 0.010)
                    taken.add(name)
                    res[name][split_k].append(sim_short_be(future, c, sl, tgt))

    return res


def summarize(trades: List[Tuple[float, float]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "avg_net": 0.0, "dd": 0.0}
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    eq = pk = dd = 0.0
    for r in rets:
        eq += r * 100.0
        if eq > pk: pk = eq
        if pk - eq > dd: dd = pk - eq
    return {
        "n": n, "wr": round(wins / n * 100.0, 1),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "exp_r": round(float(np.mean(rvals)), 3),
        "avg_net": round(float(np.mean([r * 100.0 for r in rets])), 3),
        "dd": round(dd, 1),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    items = [(s, s in fno_set) for s in symbols if (DIR_1M / f"{s}.json").exists()]
    split_date = "2026-03-15"
    nw = max(2, min(8, (os.cpu_count() or 4)))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Testing multi-touch EQH SHORT across {len(items)} symbols (~340 sessions, {nw} workers)...", flush=True)

    merged: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    rows = []
    for k, v in merged.items():
        tot_n = len(v["IS"]) + len(v["OOS"])
        im, om = summarize(v["IS"]), summarize(v["OOS"])
        ok = tot_n >= 300 and im["pf"] > 1.0 and om["pf"] > 1.0
        st = "PASS (IS+OOS+)" if ok else (f"LOW_N ({tot_n})" if tot_n < 300 else ("OOS+ ONLY" if om["pf"] > 1.0 else "FAIL"))
        rows.append((om["pf"], im["pf"], st, k, tot_n, im, om))
    rows.sort(key=lambda x: (x[2] == "PASS (IS+OOS+)", x[0]), reverse=True)

    print("\n=== MULTI-TOUCH EQH SHORT (340 SESSIONS, EXACT 1M DELTA, 0.75x ATR SL, 0.25x PIERCE) ===")
    print(f"{'Strategy':<20} {'TotN':>5} | {'IS N':>4} {'IS PF':>5} | {'OOS N':>5} {'WR%':>5} {'OOS PF':>6} {'E(R)':>6} {'DD%':>5} {'Status'}")
    out = {"split_date": split_date, "results": {}}
    for _, _, st, k, tot_n, im, om in rows:
        print(f"{k:<20} {tot_n:>5} | {im['n']:>4} {im['pf']:>5.2f} | {om['n']:>5} {om['wr']:>4.1f}% {om['pf']:>6.3f} {om['exp_r']:>+6.3f} {om['dd']:>4.1f}% {st}")
        out["results"][k] = {"total_n": tot_n, "status": st, "IS": im, "OOS": om}
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
