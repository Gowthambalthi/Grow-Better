"""Test REAL structural Swing Highs (Daily 5-bar fractal pivot & 4H fractal pivot)
vs PDH / 20D High, AND measure exact exit breakdown (% TP, % SL, % BE, % EOD)
across targets 1.0R, 1.25R, 1.5R, 2.0R on 995 NSE stocks / 340 sessions.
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
OUT_PATH = ROOT / "data" / "backtest_swing_pivot_and_exits.json"
MIS_COST = 0.0006
R_MULTS = (1.0, 1.25, 1.5, 2.0)
STRATS = ("PDH_PDRVOL2", "V1_20D_PDRVOL2", "SWING_PIVOT_DAILY_k2", "SWING_PIVOT_DAILY_k3", "SWING_PIVOT_4H_k2")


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
        h4_highs: List[float] = []
        active_piv_k2: List[float] = []
        active_piv_k3: List[float] = []
        active_piv_4h: List[float] = []
        prev_day_avg_v = 0.0
        prev_close = None

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            pdh = day_highs[-1] if day_highs else 0.0
            h20 = max(day_highs[-20:]) if len(day_highs) >= 20 else 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0

            # Most recent unbroken Daily Swing Pivot High (k=2 -> 5-day fractal; k=3 -> 7-day fractal)
            piv_d2 = max([p for p in active_piv_k2], default=0.0)
            piv_d3 = max([p for p in active_piv_k3], default=0.0)
            piv_4h = max([p for p in active_piv_4h], default=0.0)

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

                def _fire(sname, lvl, sl_m=0.5, check_orb=False):
                    if lvl <= 0 or h <= lvl or cl >= lvl or (h - lvl) < 0.25 * atr:
                        return
                    if check_orb and orb_hi > 0 and orb_hi >= lvl:
                        return
                    sl = h + sl_m * atr
                    rp = (sl - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    for rm in R_MULTS:
                        k = f"{sname}_{rm:.2f}R"
                        if k in taken:
                            continue
                        dist = max(rm * (sl - cl), cl * 0.005)
                        tgt = cl - dist
                        taken.add(k)
                        out[k][split_k].append(sim_be_reason(future, cl, sl, tgt))

                _fire("PDH_PDRVOL2", pdh, 0.5, False)
                _fire("V1_20D_PDRVOL2", h20, 1.0, True)
                _fire("SWING_PIVOT_DAILY_k2", piv_d2, 0.5, True)
                _fire("SWING_PIVOT_DAILY_k3", piv_d3, 0.5, True)
                _fire("SWING_PIVOT_4H_k2", piv_4h, 0.5, True)

            # End-of-day updates: highs, pivots (unbroken only!), 4H bars
            dh = max(x[2] for x in bars)
            # Remove any previously unbroken pivot that today broke & closed above
            d_close = bars[-1][4]
            active_piv_k2 = [p for p in active_piv_k2 if dh <= p]
            active_piv_k3 = [p for p in active_piv_k3 if dh <= p]
            active_piv_4h = [p for p in active_piv_4h if dh <= p]
            day_highs.append(dh)
            n_d = len(day_highs)
            if n_d >= 5:
                mid = n_d - 3
                mv = day_highs[mid]
                if all(mv > day_highs[j] for j in (mid - 2, mid - 1, mid + 1, mid + 2)):
                    if max(day_highs[mid + 1:]) <= mv:
                        active_piv_k2.append(mv)
            if n_d >= 7:
                mid = n_d - 4
                mv = day_highs[mid]
                if all(mv > day_highs[j] for j in (mid - 3, mid - 2, mid - 1, mid + 1, mid + 2, mid + 3)):
                    if max(day_highs[mid + 1:]) <= mv:
                        active_piv_k3.append(mv)
            # Two 4H blocks per session: 09:15-13:15 and 13:15-15:30
            b_am = [x[2] for x in bars if x[0] < "13:15"]
            b_pm = [x[2] for x in bars if x[0] >= "13:15"]
            for hv in (max(b_am) if b_am else 0.0, max(b_pm) if b_pm else 0.0):
                if hv > 0:
                    h4_highs.append(hv)
                    n4 = len(h4_highs)
                    if n4 >= 5:
                        m4 = n4 - 3
                        mv4 = h4_highs[m4]
                        if all(mv4 > h4_highs[j] for j in (m4 - 2, m4 - 1, m4 + 1, m4 + 2)):
                            if max(h4_highs[m4 + 1:]) <= mv4:
                                active_piv_4h.append(mv4)

            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = float(np.mean(bars_pre315))
            prev_close = d_close
    return out


def summarize(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "tp": 0.0, "sl": 0.0, "be": 0.0, "eod": 0.0, "pf": 0.0, "avg_net": 0.0}
    rets = [x[0] for x in rows]
    rs = [x[1] for x in rows]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 1),
        "tp": round(rs.count("TP") / n * 100.0, 1),
        "sl": round(rs.count("SL") / n * 100.0, 1),
        "be": round(rs.count("BE") / n * 100.0, 1),
        "eod": round(rs.count("EOD") / n * 100.0, 1),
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
    print(f"Testing Swing Pivot Highs (Daily k=2/3, 4H k=2) & exit breakdown across {len(items)} symbols...", flush=True)

    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    res_json = {}
    print(f"\n{'Strategy + Target':<28} {'N':>4} | {'WR%':>5} | {'TP%':>4} {'SL%':>4} {'BE%':>4} {'EOD%':>4} | {'ALL PF':>6} {'OOS PF':>6} | {'Avg%':>6}")
    for s in STRATS:
        for rm in R_MULTS:
            k = f"{s}_{rm:.2f}R"
            am = summarize(merged[k]["IS"] + merged[k]["OOS"])
            im = summarize(merged[k]["IS"])
            om = summarize(merged[k]["OOS"])
            res_json[k] = {"ALL": am, "IS": im, "OOS": om}
            print(f"{k:<28} {am['n']:>4} | {am['wr']:>4.1f}% | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['be']:>4.1f} {am['eod']:>4.1f} | {am['pf']:>6.3f} {om['pf']:>6.3f} | {am['avg_net']:>+5.3f}%")
        print("-" * 92)

    OUT_PATH.write_text(json.dumps(res_json, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
