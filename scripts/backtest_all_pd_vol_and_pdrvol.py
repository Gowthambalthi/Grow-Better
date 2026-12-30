"""Test ALL 10 active 15m liquidity sweep strategies with:
1. BASE: 5mD <= -10%
2. + PD_RVOL >= 2.0x (sweep bar vol >= 2x yesterday's avg 15m bar vol, 09:15-15:15)
3. + PD_DAY_VOL >= 1.5x (yesterday's 09:15-15:15 total vol >= 1.5x its 20-day avg)
4. + BOTH (PD_RVOL >= 2.0x AND PD_DAY_VOL >= 1.2x)
5. + PD_RVOL >= 2.5x
across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full), 0.06% MIS cost, +1.0R BE,
60/40 IS/OOS split (2026-03-15).
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Dict, List, Tuple
import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_all_pd_vol_and_pdrvol.json"
MIS_COST = 0.0006

STRATS = (
    "V5_PDH_P015",
    "V2b_PDH_Red_P025",
    "V9_3D_P025",
    "V1_5D_P025",
    "V1_15D_P025",
    "V1_20D_SL10_P025",
    "V1_45D_P025",
    "EQH_2D_Unbroken",
    "EQH_3D_Unbroken",
    "EQH_15D_Unbroken",
)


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
    for _, _, fh, fl, _ in future:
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
    out = {s: {"IS": [], "OOS": []} for s in STRATS}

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
            off = m0 - b0
            key = (d, b0)
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            sd = v if cl > o else (-v if cl < o else 0.0)
            st = buckets.get(key)
            if st is None:
                buckets[key] = [d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v, sd if off >= 10 else 0.0, v if off >= 10 else 0.0]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                if off >= 10:
                    st[7] += sd
                    st[8] += v

        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5 = buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, d5))

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist, day_highs, day_vols_0915_1515 = [], [], [], []
        prev_day_avg_v = 0.0
        prev_close = None
        prior_red = False

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            pdh = day_highs[-1] if day_highs else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            h5 = max(day_highs[-5:]) if len(day_highs) >= 5 else 0.0
            h15 = max(day_highs[-15:]) if len(day_highs) >= 15 else 0.0
            h20 = max(day_highs[-20:]) if len(day_highs) >= 20 else 0.0
            h45 = max(day_highs[-45:]) if len(day_highs) >= 45 else 0.0
            eq2 = find_eq_unbroken(day_highs[-2:], 0.003) if len(day_highs) >= 2 else 0.0
            eq3 = find_eq_unbroken(day_highs[-3:], 0.003) if len(day_highs) >= 3 else 0.0
            eq15 = find_eq_unbroken(day_highs[-15:], 0.003) if len(day_highs) >= 15 else 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0

            # Yesterday's 09:15-15:15 volume relative to its 20-day avg (excludes 15:15 closing auction)
            pd_day_vol_ratio = 0.0
            if len(day_vols_0915_1515) >= 6:
                pd_v = day_vols_0915_1515[-1]
                avg_v20 = float(np.mean(day_vols_0915_1515[-21:-1]))
                if avg_v20 > 0:
                    pd_day_vol_ratio = pd_v / avg_v20

            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, d5 = b
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0

                tr_hist.append(tr)
                vol_hist.append(v)
                prev_close = cl

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"):
                    continue
                if d5 > -10.0:
                    continue
                vr = v / v20
                rng = h - l
                if rng <= 0 or vr < req_vr:
                    continue
                if (h - max(o, cl)) / rng < 0.70:
                    continue
                future = fut_ohlc[idx + 1:]

                def _add(sname, sl_m):
                    if sname in taken:
                        return
                    sl = h + sl_m * atr
                    rp = (sl - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    dist = max(2.0 * (sl - cl), cl * 0.010)
                    tgt = cl - dist
                    net, rval = sim_be(future, cl, sl, tgt)
                    taken.add(sname)
                    out[sname][split_k].append((pd_vr, pd_day_vol_ratio, net, rval))

                if pdh > 0 and h > pdh and cl < pdh:
                    if (h - pdh) >= 0.15 * atr:
                        _add("V5_PDH_P015", 0.5)
                    if prior_red and (h - pdh) >= 0.25 * atr:
                        _add("V2b_PDH_Red_P025", 0.5)
                if h3 > 0 and h > h3 and cl < h3 and (h - h3) >= 0.25 * atr:
                    _add("V9_3D_P025", 0.5)
                if h5 > 0 and (orb_hi <= 0 or orb_hi < h5) and h > h5 and cl < h5 and (h - h5) >= 0.25 * atr:
                    _add("V1_5D_P025", 1.0)
                if h15 > 0 and (orb_hi <= 0 or orb_hi < h15) and h > h15 and cl < h15 and (h - h15) >= 0.25 * atr:
                    _add("V1_15D_P025", 1.0)
                if h20 > 0 and (orb_hi <= 0 or orb_hi < h20) and h > h20 and cl < h20 and (h - h20) >= 0.25 * atr:
                    _add("V1_20D_SL10_P025", 1.0)
                if h45 > 0 and (orb_hi <= 0 or orb_hi < h45) and h > h45 and cl < h45 and (h - h45) >= 0.25 * atr:
                    _add("V1_45D_P025", 1.0)
                if eq2 > 0 and (orb_hi <= 0 or orb_hi < eq2) and h > eq2 and cl < eq2 and (h - eq2) >= 0.25 * atr:
                    _add("EQH_2D_Unbroken", 0.75)
                if eq3 > 0 and (orb_hi <= 0 or orb_hi < eq3) and h > eq3 and cl < eq3 and (h - eq3) >= 0.25 * atr:
                    _add("EQH_3D_Unbroken", 0.75)
                if eq15 > 0 and (orb_hi <= 0 or orb_hi < eq15) and h > eq15 and cl < eq15 and (h - eq15) >= 0.25 * atr:
                    _add("EQH_15D_Unbroken", 0.75)

            day_highs.append(max(x[2] for x in bars))
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = float(np.mean(bars_pre315))
                day_vols_0915_1515.append(float(np.sum(bars_pre315)))
            prior_red = bars[-1][4] < bars[0][1]
    return out


def metrics(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "avg_net": 0.0}
    rets = [x[2] for x in rows]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 1),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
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
    print(f"Testing ALL 10 strategies with PD_RVOL & PD_DAY_VOL(09:15-15:15) across {len(items)} symbols...", flush=True)

    merged = {s: {"IS": [], "OOS": []} for s in STRATS}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for s in STRATS:
                merged[s]["IS"].extend(part[s]["IS"])
                merged[s]["OOS"].extend(part[s]["OOS"])

    rules = [
        ("BASE_5mD10", lambda x: True),
        ("PD_RVOL>=2.0", lambda x: x[0] >= 2.0),
        ("PD_RVOL>=2.5", lambda x: x[0] >= 2.5),
        ("PD_DAY>=1.5x", lambda x: x[1] >= 1.5),
        ("PD_RVOL2+DAY1.2", lambda x: x[0] >= 2.0 and x[1] >= 1.2),
    ]

    res_json = {}
    print(f"\n{'Strategy':<18} {'Filter':<16} {'N':>5} | {'WR%':>5} | {'ALL PF':>6} | {'IS PF':>5} | {'OOS PF':>6} | {'Avg%':>7}")
    for s in STRATS:
        res_json[s] = {}
        for rname, fn in rules:
            fi = [x for x in merged[s]["IS"] if fn(x)]
            fo = [x for x in merged[s]["OOS"] if fn(x)]
            am, im, om = metrics(fi + fo), metrics(fi), metrics(fo)
            res_json[s][rname] = {"ALL": am, "IS": im, "OOS": om}
            print(f"{s:<18} {rname:<16} {am['n']:>5} | {am['wr']:>4.1f}% | {am['pf']:>6.3f} | {im['pf']:>5.2f} | {om['pf']:>6.3f} | {am['avg_net']:>+6.3f}%")
        print("-" * 82)

    OUT_PATH.write_text(json.dumps(res_json, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
