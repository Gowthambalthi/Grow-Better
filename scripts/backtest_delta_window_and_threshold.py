"""Sweep Delta Window (1mD, 2mD, 5mD) x Threshold (<= 0, -5, -10, -15, -20, -30)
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
OUT_PATH = ROOT / "data" / "backtest_delta_window_and_threshold.json"
MIS_COST = 0.0006

WINDOWS = (1, 2, 5)
THRESHOLDS = (0.0, -5.0, -10.0, -15.0, -20.0, -30.0)
STRATS = ("V5_PDH_P015", "V2b_PDH_Red_P025", "V9_3D_P025")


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
    # Store raw trades once per (strat, split) with their (d1, d2, d5, net, r)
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
            off = m0 - b0  # 0..14
            key = (d, b0)
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            sd = v if cl > o else (-v if cl < o else 0.0)
            st = buckets.get(key)
            if st is None:
                buckets[key] = [
                    d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v,
                    sd if off >= 14 else 0.0, v if off >= 14 else 0.0,
                    sd if off >= 13 else 0.0, v if off >= 13 else 0.0,
                    sd if off >= 10 else 0.0, v if off >= 10 else 0.0,
                ]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                if off >= 14: st[7] += sd; st[8] += v
                if off >= 13: st[9] += sd; st[10] += v
                if off >= 10: st[11] += sd; st[12] += v

        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd1, v1, sd2, v2, sd5, v5 = buckets[key]
            d1 = (sd1 / v1 * 100.0) if v1 > 0 else 0.0
            d2 = (sd2 / v2 * 100.0) if v2 > 0 else 0.0
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, d1, d2, d5))

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist, day_highs = [], [], []
        prev_close = None
        prior_red = False

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            pdh = day_highs[-1] if day_highs else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, d1, d2, d5 = b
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
                if (h - max(o, cl)) / rng < 0.70:
                    continue
                future = fut_ohlc[idx + 1:]

                def _add(sname):
                    if sname in taken:
                        return
                    sl = h + 0.5 * atr
                    rp = (sl - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    dist = max(2.0 * (sl - cl), cl * 0.010)
                    tgt = cl - dist
                    net, rval = sim_be(future, cl, sl, tgt)
                    taken.add(sname)
                    out[sname][split_k].append((d1, d2, d5, net, rval))

                if pdh > 0 and h > pdh and cl < pdh:
                    if (h - pdh) >= 0.15 * atr:
                        _add("V5_PDH_P015")
                    if prior_red and (h - pdh) >= 0.25 * atr:
                        _add("V2b_PDH_Red_P025")
                if h3 > 0 and h > h3 and cl < h3 and (h - h3) >= 0.25 * atr:
                    _add("V9_3D_P025")

            day_highs.append(max(x[2] for x in bars))
            prior_red = bars[-1][4] < bars[0][1]
    return out


def metrics(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "avg_net": 0.0, "exp_r": 0.0}
    rets = [x[3] for x in rows]
    rvs = [x[4] for x in rows]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 1),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "avg_net": round(float(np.mean(rets) * 100.0), 3),
        "exp_r": round(float(np.mean(rvs)), 3),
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
    print(f"Sweeping (1mD, 2mD, 5mD) x thresholds across {len(items)} symbols ({nw} workers)...", flush=True)

    merged = {s: {"IS": [], "OOS": []} for s in STRATS}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for s in STRATS:
                merged[s]["IS"].extend(part[s]["IS"])
                merged[s]["OOS"].extend(part[s]["OOS"])

    w_idx = {1: 0, 2: 1, 5: 2}
    res_json = {}
    for s in STRATS:
        print(f"\n=== {s} (BASE NO-FILTER: N={len(merged[s]['IS'])+len(merged[s]['OOS'])}) ===")
        print(f"{'Gate':<14} {'N':>5} | {'WR%':>5} | {'ALL PF':>6} | {'IS PF':>5} | {'OOS PF':>6} | {'E(R)':>6} | {'Avg%':>6}")
        res_json[s] = {}
        for w in WINDOWS:
            wi = w_idx[w]
            for thr in THRESHOLDS:
                fi = [x for x in merged[s]["IS"] if x[wi] <= thr]
                fo = [x for x in merged[s]["OOS"] if x[wi] <= thr]
                am, im, om = metrics(fi + fo), metrics(fi), metrics(fo)
                key = f"{w}mD<={thr:.0f}%"
                res_json[s][key] = {"ALL": am, "IS": im, "OOS": om}
                print(f"{key:<14} {am['n']:>5} | {am['wr']:>4.1f}% | {am['pf']:>6.3f} | {im['pf']:>5.2f} | {om['pf']:>6.3f} | {am['exp_r']:>+6.3f} | {am['avg_net']:>+5.3f}%")

    OUT_PATH.write_text(json.dumps(res_json, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
