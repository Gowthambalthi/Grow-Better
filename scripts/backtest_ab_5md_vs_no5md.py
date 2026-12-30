"""A/B Backtest: WITH 5mD <= -10% vs WITHOUT 5mD (1m confirm / sweep close only)
across the exact 340-session 1m panel (data/ohlcv_1m_full), 0.06% MIS round-trip cost,
+1.0R auto break-even, 60% IS / 40% OOS (split=2026-03-15).
"""
import json, math, os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple
import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_ab_5md_vs_no5md.json"
MIS_COST = 0.0006


def find_eq_unbroken(vals: List[float], tol: float = 0.003) -> float:
    pos = [x for x in vals if x > 0]
    if len(pos) < 2:
        return 0.0
    wm = max(pos)
    grp = [x for x in pos if (wm - x) / wm <= tol]
    return wm if len(grp) >= 2 else 0.0


def sim_be(future, ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    risk = max(abs(sl - ep), 1e-6)
    be_trig = ep - risk
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _, _, _ in future:
        if fh >= cur_sl:
            ex_px = cur_sl
            break
        if fl <= tgt:
            ex_px = tgt
            break
        if not hit_be and fl <= be_trig:
            hit_be = True
            cur_sl = ep
    raw = (ep - ex_px) / ep
    net = raw - MIS_COST
    return net, (net * ep) / risk


def _proc_chunk(args):
    chunk, split_date = args
    bases = ["V5_PDH_P015", "V2b_PDH_Red_P025", "V9_3D_P025", "V1_20D_SL10_P025", "EQH_2D_Unbroken", "EQH_3D_Unbroken"]
    names = []
    for b in bases:
        names.append(f"{b}_WITH5mD")
        names.append(f"{b}_NO5mD")
    res = {k: {"IS": [], "OOS": []} for k in names}

    for sym, is_fno in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        if len(candles) < 500:
            continue
        # Build 15m bars with exact last-5m signed delta from 1m candles
        by_day = {}
        buckets = {}
        for c in candles:
            ts = str(c[0])
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
            hh, mm = int(tm[:2]), int(tm[3:5])
            m0 = hh * 60 + mm
            b0 = m0 - ((m0 - 555) % 15)
            key = (d, b0)
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            in_l5 = (m0 >= b0 + 10)
            sd = (v if cl > o else (-v if cl < o else 0.0))
            st = buckets.get(key)
            if st is None:
                buckets[key] = [d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v, sd if in_l5 else 0.0, v if in_l5 else 0.0]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                if in_l5:
                    st[7] += sd
                    st[8] += v
        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5 = buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, d5, 0.0, 0.0))

        days_sorted = sorted(by_day.keys())
        req_vr = 1.5 if is_fno else 2.0
        vol_hist = []
        tr_hist = []
        day_highs = []
        prev_close = None
        prev_open = None
        prior_red = False

        for d in days_sorted:
            bars = by_day[d]
            if len(bars) < 5:
                continue
            pdh = day_highs[-1] if day_highs else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            h20 = max(day_highs[-20:]) if len(day_highs) >= 20 else 0.0
            eqh2 = find_eq_unbroken(day_highs[-2:], 0.003) if len(day_highs) >= 2 else 0.0
            eqh3 = find_eq_unbroken(day_highs[-3:], 0.003) if len(day_highs) >= 3 else 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
            split_k = "IS" if d < split_date else "OOS"
            taken = set()

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, d5, _, _ = b
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                tr_hist.append(tr)
                vol_hist.append(v)
                prev_close = cl
                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"):
                    continue
                vr = v / v20
                rng = h - l
                if rng <= 0 or vr < req_vr:
                    continue
                hi_w = (h - max(o, cl)) / rng
                if hi_w < 0.70:
                    continue
                future = bars[idx + 1:]

                def _fire(sname, sl_m):
                    if sname in taken:
                        return
                    sl = h + sl_m * atr
                    rp = (sl - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    dist = max(2.0 * (sl - cl), cl * 0.010)
                    tgt = cl - dist
                    taken.add(sname)
                    res[sname][split_k].append(sim_be(future, cl, sl, tgt))

                def _both(base, sl_m):
                    _fire(f"{base}_NO5mD", sl_m)
                    if d5 <= -10.0:
                        _fire(f"{base}_WITH5mD", sl_m)

                if pdh > 0 and h > pdh and cl < pdh:
                    if (h - pdh) >= 0.15 * atr:
                        _both("V5_PDH_P015", 0.5)
                    if prior_red and (h - pdh) >= 0.25 * atr:
                        _both("V2b_PDH_Red_P025", 0.5)
                if h3 > 0 and h > h3 and cl < h3 and (h - h3) >= 0.25 * atr:
                    _both("V9_3D_P025", 0.5)
                if h20 > 0 and (orb_hi <= 0 or orb_hi < h20) and h > h20 and cl < h20 and (h - h20) >= 0.25 * atr:
                    _both("V1_20D_SL10_P025", 1.0)
                if eqh2 > 0 and (orb_hi <= 0 or orb_hi < eqh2) and h > eqh2 and cl < eqh2 and (h - eqh2) >= 0.25 * atr:
                    _both("EQH_2D_Unbroken", 0.75)
                if eqh3 > 0 and (orb_hi <= 0 or orb_hi < eqh3) and h > eqh3 and cl < eqh3 and (h - eqh3) >= 0.25 * atr:
                    _both("EQH_3D_Unbroken", 0.75)

            day_highs.append(max(x[2] for x in bars))
            prior_red = bars[-1][4] < bars[0][1]
    return res


def summarize(trades):
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "avg_net": 0.0}
    rets = [t[0] for t in trades]
    rv = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 1),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "exp_r": round(float(np.mean(rv)), 3),
        "avg_net": round(float(np.mean(rets) * 100.0), 3),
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
    print(f"A/B 5mD vs NO-5mD across {len(items)} symbols ({nw} workers, split={split_date})...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])
    print(f"\n{'Strategy':<28} {'N':>5} | {'WR%':>5} | {'ALL PF':>6} | {'IS PF':>5} | {'OOS PF':>6} | {'E(R)':>6} | {'Avg%':>6}")
    out = {}
    for k in sorted(merged.keys()):
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        print(f"{k:<28} {am['n']:>5} | {am['wr']:>4.1f}% | {am['pf']:>6.3f} | {im['pf']:>5.2f} | {om['pf']:>6.3f} | {am['exp_r']:>+6.3f} | {am['avg_net']:>+5.3f}%")
        out[k] = {"ALL": am, "IS": im, "OOS": om}
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
