"""Definitive test of EQL 30D & EQL 60D (LONG) with ALL live filters + Delta-Flip mirror + F&O split.

Compares across 998 NSE stocks (data/ohlcv_15m, 138 sessions, 0.06% MIS friction, +1.0R BE):
1. Raw unfiltered (baseline from Test 1)
2. Live filters: lo_wick >= 70% + ORB fresh + bar delta >= +10%
3. Live filters + min_pierce >= 0.25 * ATR
4. Live filters + LONG Delta-Flip mirror (prev_delta <= -20% -> cur_delta >= +15%)
Each broken down by ALL / F&O / Non-F&O and IS vs OOS.
"""

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "test_eql_30d_60d_filtered.json"
MIS_COST = 0.0006


def find_eql(vals: List[float], tol: float = 0.003) -> float:
    if len(vals) < 2:
        return 0.0
    last = vals[-1]
    best = 0.0
    for v in vals[:-1]:
        if v > 0 and last > 0 and abs(last - v) / max(last, v) <= tol:
            cand = min(last, v)
            if best == 0.0 or cand < best:
                best = cand
    return best


def sim_long_be(future: List[Tuple[str, float, float, float, float, float]], ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    risk = max(ep - sl, 1e-6)
    be_trig = ep + risk
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _ in future:
        if fl <= cur_sl:
            ex_px = cur_sl
            break
        if fh >= tgt:
            ex_px = tgt
            break
        if not hit_be and fh >= be_trig:
            hit_be = True
            cur_sl = ep
    net_ret = (ex_px - ep) / ep - MIS_COST
    return net_ret, (net_ret * ep) / risk


def summarize(trades: List[Tuple[float, float]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "avg_net": 0.0}
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "exp_r": round(float(np.mean(rvals)), 3),
        "avg_net": round(float(np.mean([r * 100.0 for r in rets])), 3),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    variants = [
        "1_RAW_unfiltered",
        "2_Wick70_Fresh_d5_ge10",
        "3_Wick70_Fresh_d5_ge10_Pierce025",
        "4_Wick70_Fresh_DeltaFlip_Mirror",
    ]
    buckets: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    for lb in (30, 60):
        for v in variants:
            for seg in ("ALL", "FNO", "NON_FNO"):
                for sp in ("IS", "OOS"):
                    buckets[f"EQL_{lb}D|{v}|{seg}|{sp}"] = []

    all_dates = set()
    sym_data = []
    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            candles = orjson.loads(fp.read_bytes()).get("candles") or []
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
        if len(days) < 15:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]
    print(f"Loaded {len(sym_data)} symbols, {len(sorted_dates)} sessions (split={split_date}).", flush=True)

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        seg = "FNO" if is_fno else "NON_FNO"
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_l: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dbars = sorted(days[d], key=lambda x: x[0])
            dl = min(x[3] for x in dbars)
            if i < 10:
                for _, o, h, l, c, v in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_l.append(dl)
                continue

            eql30 = find_eql(day_l[-30:], 0.003) if len(day_l) >= 10 else 0.0
            eql60 = find_eql(day_l[-60:], 0.003) if len(day_l) >= 20 else 0.0
            day_l.append(dl)
            orb_lo = dbars[0][3] if dbars[0][0] == "09:15" else 0.0
            split_k = "OOS" if d >= split_date else "IS"
            taken = set()
            prev_d = 0.0

            for j, (t, o, h, l, c, v) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                cur_d = ((c - o) / rng * 100.0) if rng > 0 else 0.0
                pd_bar = prev_d
                prev_d = cur_d
                if rng <= 0 or vol20 <= 0 or atr <= 0 or t < "09:30" or t > "11:30":
                    continue
                if v / vol20 < req_vr:
                    continue
                lo_w = (min(o, c) - l) / rng
                future = dbars[j + 1:]
                if not future:
                    continue
                sl = l - 0.5 * atr
                rp = (c - sl) / c if c > 0 else 0.0
                if not (0.003 <= rp <= 0.035):
                    continue
                tgt = c + max(2.0 * (c - sl), c * 0.010)

                for lb, lvl in ((30, eql30), (60, eql60)):
                    if lvl <= 0 or not (l < lvl and c > lvl):
                        continue
                    fresh = (orb_lo <= 0 or orb_lo > lvl)
                    checks = {
                        "1_RAW_unfiltered": True,
                        "2_Wick70_Fresh_d5_ge10": fresh and lo_w >= 0.70 and cur_d >= 10.0,
                        "3_Wick70_Fresh_d5_ge10_Pierce025": fresh and lo_w >= 0.70 and cur_d >= 10.0 and (lvl - l) >= 0.25 * atr,
                        "4_Wick70_Fresh_DeltaFlip_Mirror": fresh and lo_w >= 0.70 and pd_bar <= -20.0 and cur_d >= 15.0,
                    }
                    tr_res = None
                    for vname, ok in checks.items():
                        if ok and (lb, vname) not in taken:
                            if tr_res is None:
                                tr_res = sim_long_be(future, c, sl, tgt)
                            taken.add((lb, vname))
                            buckets[f"EQL_{lb}D|{vname}|ALL|{split_k}"].append(tr_res)
                            buckets[f"EQL_{lb}D|{vname}|{seg}|{split_k}"].append(tr_res)

    out = {"split_date": split_date, "sessions": len(sorted_dates), "results": {}}
    print("\n=== EQL 30D / 60D FILTERED + DELTA-FLIP + F&O SPLIT (0.06% MIS, +1.0R BE) ===")
    print(f"{'Level':<7} {'Variant':<34} {'Seg':<7} | {'IS N':>5} {'IS PF':>6} | {'OOS N':>5} {'WR%':>6} {'OOS PF':>6} {'E(R)':>7} {'AvgNet%':>8}")
    for lb in (30, 60):
        for v in variants:
            for seg in ("ALL", "FNO", "NON_FNO"):
                im = summarize(buckets[f"EQL_{lb}D|{v}|{seg}|IS"])
                om = summarize(buckets[f"EQL_{lb}D|{v}|{seg}|OOS"])
                out["results"][f"EQL_{lb}D|{v}|{seg}"] = {"IS": im, "OOS": om}
                print(f"EQL_{lb}D {v:<34} {seg:<7} | {im['n']:>5} {im['pf']:>6.2f} | {om['n']:>5} {om['wr']:>5.1f}% {om['pf']:>6.3f} {om['exp_r']:>+7.3f} {om['avg_net']:>+7.3f}%")

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
