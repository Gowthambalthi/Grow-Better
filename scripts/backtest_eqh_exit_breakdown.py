"""Exact exit breakdown (TP / SL / BE / EOD counts & %) for unbroken EQH 2D, 3D, 15D
with 5mD <= -10% + PD_RVOL >= 2.0x across 995 NSE stocks / 340 sessions.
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
OUT_PATH = ROOT / "data" / "backtest_eqh_exit_breakdown.json"
MIS_COST = 0.0006
STRATS = ("EQH_2D", "EQH_3D", "EQH_15D")
R_MULTS = (1.0, 1.25, 1.5, 2.0)


def find_eq_unbroken(vals: List[float], tol: float = 0.003) -> float:
    pos = [x for x in vals if x > 0]
    if len(pos) < 2:
        return 0.0
    wm = max(pos)
    grp = [x for x in pos if (wm - x) / wm <= tol]
    return wm if len(grp) >= 2 else 0.0


def sim_be_reason(future, ep: float, sl: float, tgt: float) -> Tuple[float, str]:
    risk = max(abs(sl - ep), 1e-6)
    be_trig = ep - risk
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if fh >= cur_sl:
            ex_px = cur_sl
            reason = "BE" if hit_be else "SL"
            break
        if fl <= tgt:
            ex_px = tgt
            reason = "TP"
            break
        if not hit_be and fl <= be_trig:
            hit_be = True
            cur_sl = ep
    raw = (ep - ex_px) / ep
    return raw - MIS_COST, reason


def _proc_chunk(args):
    chunk, split_date = args
    keys = [f"{s}_{r:.2f}R" for s in STRATS for r in R_MULTS]
    out = {k: {"IS": [], "OOS": []} for k in keys}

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
        vol_hist, tr_hist, day_highs = [], [], []
        prev_day_avg_v = 0.0
        prev_close = None

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            eq2 = find_eq_unbroken(day_highs[-2:], 0.003) if len(day_highs) >= 2 else 0.0
            eq3 = find_eq_unbroken(day_highs[-3:], 0.003) if len(day_highs) >= 3 else 0.0
            eq15 = find_eq_unbroken(day_highs[-15:], 0.003) if len(day_highs) >= 15 else 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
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
                if d5 > -10.0 or pd_vr < 2.0:
                    continue
                vr = v / v20
                rng = h - l
                if rng <= 0 or vr < req_vr:
                    continue
                if (h - max(o, cl)) / rng < 0.70:
                    continue
                future = fut_ohlc[idx + 1:]

                for sname, lvl in (("EQH_2D", eq2), ("EQH_3D", eq3), ("EQH_15D", eq15)):
                    if lvl <= 0 or (orb_hi > 0 and orb_hi >= lvl):
                        continue
                    if h <= lvl or cl >= lvl or (h - lvl) < 0.25 * atr:
                        continue
                    sl = h + 0.75 * atr
                    rp = (sl - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        continue
                    for rm in R_MULTS:
                        k = f"{sname}_{rm:.2f}R"
                        if k in taken:
                            continue
                        dist = max(rm * (sl - cl), cl * 0.005)
                        tgt = cl - dist
                        taken.add(k)
                        out[k][split_k].append(sim_be_reason(future, cl, sl, tgt))

            day_highs.append(max(x[2] for x in bars))
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = float(np.mean(bars_pre315))
    return out


def summarize(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "tp_n": 0, "sl_n": 0, "be_n": 0, "eod_n": 0, "tp": 0.0, "sl": 0.0, "be": 0.0, "eod": 0.0, "pf": 0.0, "avg_net": 0.0}
    rets = [x[0] for x in rows]
    rs = [x[1] for x in rows]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    tp_n, sl_n, be_n, eod_n = rs.count("TP"), rs.count("SL"), rs.count("BE"), rs.count("EOD")
    return {
        "n": n, "wr": round(wins / n * 100.0, 1),
        "tp_n": tp_n, "sl_n": sl_n, "be_n": be_n, "eod_n": eod_n,
        "tp": round(tp_n / n * 100.0, 1), "sl": round(sl_n / n * 100.0, 1),
        "be": round(be_n / n * 100.0, 1), "eod": round(eod_n / n * 100.0, 1),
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
    print(f"EQH 2D/3D/15D exact exit breakdown across {len(items)} symbols...", flush=True)

    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    res = {}
    print(f"\n{'Strategy':<16} {'N':>4} | {'TP':>11} | {'SL':>11} | {'BE':>10} | {'EOD':>11} | {'WR%':>5} | {'PF':>5} {'OOS':>5} | {'Avg%':>6}")
    for s in STRATS:
        for rm in R_MULTS:
            k = f"{s}_{rm:.2f}R"
            am = summarize(merged[k]["IS"] + merged[k]["OOS"])
            im = summarize(merged[k]["IS"])
            om = summarize(merged[k]["OOS"])
            res[k] = {"ALL": am, "IS": im, "OOS": om}
            print(f"{k:<16} {am['n']:>4} | {am['tp_n']:>3} ({am['tp']:>4.1f}%) | {am['sl_n']:>3} ({am['sl']:>4.1f}%) | {am['be_n']:>2} ({am['be']:>4.1f}%) | {am['eod_n']:>3} ({am['eod']:>4.1f}%) | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
        print("-" * 100)
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
