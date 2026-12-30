"""Final Deep Research: Top 10 Gainers Intraday Fade Variants (995 NSE x 578 Sessions).

Explores the strongest Top-Gainer intraday fade signals found today with strict
zero-bias execution (next 1m bar OPEN entry, 1m SL-first scan, 15:15 EOD exit,
realistic 0.12% round-trip cost, Train < 2025-10-01 vs OOS >= 2025-10-01):

Variants:
1. `T10_0945_RedBar_SL20`    (Top 10 gainers, 09:30-09:45 bar RED, SL 2.0%)
2. `T10_0945_RedBar_SL25`    (Top 10 gainers, 09:30-09:45 bar RED, SL 2.5% — verified WINNER)
3. `T10_0945_RedBar_SL30`    (Top 10 gainers, 09:30-09:45 bar RED, SL 3.0%)
4. `T10_0930_RedBar_SL25`    (Top 10 gainers, 09:15-09:30 bar RED, SL 2.5%)
5. `T10_1000_RedBar_SL25`    (Top 10 gainers, 09:45-10:00 bar RED, SL 2.5%)
6. `T10_0945_BelowVWAP_SL25` (Top 10 gainers, 09:45 close < VWAP, SL 2.5%)
7. `T10_0945_Red_Wick40`     (Top 10 gainers, RED + upper wick >= 40%, SL 2.5%)
8. `T10_0945_Red_RVOL2`      (Top 10 gainers, RED + 09:30-09:45 RVOL >= 2.0x, SL 2.5%)
9. `T5_0930_Fade_SL25`       (Top 5 gainers raw fade at 09:30, SL 2.5% — verified WINNER)
10. `T5_0945_RedBar_SL25`    (Top 5 gainers, 09:30-09:45 bar RED, SL 2.5%)
11. `T15_0945_RedBar_SL25`   (Top 15 gainers, 09:30-09:45 bar RED, SL 2.5%)
12. `T10_1000_Fade_SL25`     (Top 10 gainers raw fade at 10:00, SL 2.5%)
"""

import json
import math
import os
import warnings
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import orjson

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
UNI_PATH = ROOT / "data" / "universe_filtered.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "final_top10_gainers_deep.json"

SPLIT_DATE = "2025-10-01"
COST_REAL = 0.0012
CHECK_TIMES = ("09:30", "09:45", "10:00")


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return [round(max(0.0, c - h) * 100.0, 1), round(min(1.0, c + h) * 100.0, 1)]


def _sim_short(path, ep, sl_pct, cost):
    sl = ep * (1.0 + sl_pct)
    ex = path[-1][2]
    for h, l, c in path:
        if h >= sl:
            ex = sl
            break
    return (ep - ex) / ep - cost


def _worker(syms):
    snaps = defaultdict(list)
    dates_seen = set()
    syms_ok = 0

    for sym in syms:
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

        day = {}
        for c in candles:
            ts = str(c[0])
            if len(ts) < 16:
                continue
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:15"):
                continue
            day.setdefault(d, []).append((tm, float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)))

        s_dates = sorted(day.keys())
        if len(s_dates) < 15:
            continue
        syms_ok += 1
        prev_c = 0.0
        v15_hist = []

        for d in s_dates:
            m = day[d]
            if len(m) < 90:
                continue
            dates_seen.add(d)
            if prev_c > 0:
                idx_map = {m[i][0]: i for i in range(len(m))}
                cpv = cv = 0.0
                vw_at = {}
                for i in range(len(m)):
                    tp = (m[i][2] + m[i][3] + m[i][4]) / 3.0
                    cpv += tp * m[i][5]
                    cv += m[i][5]
                    if m[i][0] in ("09:29", "09:44", "09:59") and cv > 0:
                        vw_at[m[i][0]] = cpv / cv

                for ct, prev_end in (("09:30", "09:29"), ("09:45", "09:44"), ("10:00", "09:59")):
                    i = idx_map.get(ct)
                    if i is None or i < 15 or i + 5 >= len(m):
                        continue
                    pb = m[i - 15:i]
                    bo, bc = pb[0][1], pb[-1][4]
                    bh, bl = max(x[2] for x in pb), min(x[3] for x in pb)
                    bv = sum(x[5] for x in pb)
                    rng = bh - bl
                    hi_w = ((bh - max(bo, bc)) / rng) if rng > 0 else 0.0
                    is_red = (bc < bo)
                    pct = (bc - prev_c) / prev_c * 100.0
                    if abs(pct) > 18.0:
                        continue
                    avg_v15 = (sum(v15_hist[-20:]) / 20.0) if len(v15_hist) >= 20 else 0.0
                    vr = (bv / avg_v15) if avg_v15 > 0 else 0.0
                    if ct == "09:45":
                        v15_hist.append(bv)
                    vw = vw_at.get(prev_end, 0.0)
                    blw_vw = (vw > 0 and bc < vw)
                    ep = m[i][1]
                    if ep <= 0:
                        continue
                    path = [(x[2], x[3], x[4]) for x in m[i:]]
                    r20 = _sim_short(path, ep, 0.020, COST_REAL)
                    r25 = _sim_short(path, ep, 0.025, COST_REAL)
                    r30 = _sim_short(path, ep, 0.030, COST_REAL)
                    snaps[(d, ct)].append((pct, is_red, hi_w, blw_vw, vr, r20, r25, r30))
            prev_c = m[-1][4]

    return syms_ok, sorted(dates_seen), dict(snaps)


def calc_stats(rows, sessions, sl_pct):
    n = len(rows)
    if n == 0:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "pf": 0.0, "avg_pct": 0.0, "tot_r": 0.0, "dd_r": 0.0}
    w = sum(1 for _, r in rows if r > 0)
    gp = sum(r for _, r in rows if r > 0)
    gl = abs(sum(r for _, r in rows if r <= 0))
    eq = peak = dd = 0.0
    for _, r in sorted(rows, key=lambda x: x[0]):
        eq += r / sl_pct
        if eq > peak: peak = eq
        if peak - eq > dd: dd = peak - eq
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(w / n * 100.0, 1),
        "wr_ci": wilson_ci(w, n),
        "pf": round(gp / gl, 2) if gl > 0 else 99.0,
        "avg_pct": round(sum(r for _, r in rows) / n * 100.0, 3),
        "tot_r": round(sum(r for _, r in rows) / sl_pct, 1),
        "dd_r": round(dd, 1),
    }


def main():
    uni = orjson.loads(UNI_PATH.read_bytes())
    syms = [u["symbol"] if isinstance(u, dict) else str(u) for u in (uni.get("stocks") or uni if isinstance(uni, dict) else uni)]
    items = [s for s in syms if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running FINAL Top-10 Gainers deep research on {len(items)} NSE symbols...", flush=True)

    all_snaps = defaultdict(list)
    all_dates = set()
    total_syms = 0
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for ok, dl, part in ex.map(_worker, chunks):
            total_syms += ok
            all_dates.update(dl)
            for k, v in part.items():
                all_snaps[k].extend(v)

    dates = sorted(all_dates)
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    print(f"Done! {total_syms} symbols | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_d}d | OOS={oo_d}d\n", flush=True)

    buckets = defaultdict(list)
    sl_map = {}

    def add(name, d, subset, idx, sl):
        sl_map[name] = sl
        for x in subset:
            buckets[name].append((d, x[idx]))

    for d in dates:
        a30 = sorted(all_snaps.get((d, "09:30"), []), key=lambda x: -x[0])
        a45 = sorted(all_snaps.get((d, "09:45"), []), key=lambda x: -x[0])
        a00 = sorted(all_snaps.get((d, "10:00"), []), key=lambda x: -x[0])
        if len(a30) >= 100:
            add("T5_0930_Fade_SL25", d, a30[:5], 6, 0.025)
            add("T10_0930_RedBar_SL25", d, [x for x in a30[:10] if x[1]], 6, 0.025)
        if len(a45) >= 100:
            t10 = a45[:10]
            add("T10_0945_RedBar_SL20", d, [x for x in t10 if x[1]], 5, 0.020)
            add("T10_0945_RedBar_SL25", d, [x for x in t10 if x[1]], 6, 0.025)
            add("T10_0945_RedBar_SL30", d, [x for x in t10 if x[1]], 7, 0.030)
            add("T10_0945_BelowVWAP_SL25", d, [x for x in t10 if x[3]], 6, 0.025)
            add("T10_0945_Red_Wick40", d, [x for x in t10 if x[1] and x[2] >= 0.40], 6, 0.025)
            add("T10_0945_Red_RVOL2", d, [x for x in t10 if x[1] and x[4] >= 2.0], 6, 0.025)
            add("T5_0945_RedBar_SL25", d, [x for x in a45[:5] if x[1]], 6, 0.025)
            add("T15_0945_RedBar_SL25", d, [x for x in a45[:15] if x[1]], 6, 0.025)
        if len(a00) >= 100:
            add("T10_1000_Fade_SL25", d, a00[:10], 6, 0.025)
            add("T10_1000_RedBar_SL25", d, [x for x in a00[:10] if x[1]], 6, 0.025)

    out = {"symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "results": {}}
    order = []
    for name, rows in buckets.items():
        sl = sl_map[name]
        a = calc_stats(rows, len(dates), sl)
        t = calc_stats([x for x in rows if x[0] < SPLIT_DATE], tr_d, sl)
        o = calc_stats([x for x in rows if x[0] >= SPLIT_DATE], oo_d, sl)
        ok = (a["n"] >= 200 and t["pf"] >= 1.15 and o["pf"] >= 1.15)
        verd = "BOOM" if ok else ("GOOD" if (a["n"] >= 200 and t["pf"] >= 1.05 and o["pf"] >= 1.05) else "WEAK")
        out["results"][name] = {"verdict": verd, "all": a, "train": t, "oos": o}
        order.append((0 if verd == "BOOM" else (1 if verd == "GOOD" else 2), -o["pf"], verd, name, a, t, o))

    order.sort()
    print(f"{'VERDICT':<7} {'Variant':<26} | {'N':>5} {'/d':>5} | {'WR%':>5} | {'PF':>5} {'TR':>5} {'OOS':>5} | {'Avg%':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 106)
    for _, _, verd, name, a, t, o in order:
        print(
            f"{verd:<7} {name:<26} | {a['n']:>5} {a['per_d']:>5.2f} | {a['wr']:>4.1f}% | "
            f"{a['pf']:>5.2f} {t['pf']:>5.2f} {o['pf']:>5.2f} | "
            f"{a['avg_pct']:>+7.3f}% {a['tot_r']:>+7.1f} {a['dd_r']:>5.1f}R"
        )
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
