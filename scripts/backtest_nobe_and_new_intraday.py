"""Intraday-only research:
1. WITH +1.0R BE vs NO BE (pure SL / TP / EOD) on core sweeps
2. 5 NEW Intraday Strategies (LONG PDL mirrors, ORB-Fail, VWAP-Reject PDH, Breakdown)
across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full), 0.06% MIS cost, 60/40 IS/OOS.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import List, Tuple
import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_nobe_and_new_intraday.json"
MIS_COST = 0.0006


def sim(future, side: str, ep: float, sl: float, tgt: float, use_be: bool) -> Tuple[float, str]:
    risk = max(abs(sl - ep), 1e-6)
    be_trig = (ep - risk) if side == "SHORT" else (ep + risk)
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if side == "SHORT":
            if fh >= cur_sl:
                ex_px = cur_sl; reason = "BE" if hit_be else "SL"; break
            if fl <= tgt:
                ex_px = tgt; reason = "TP"; break
            if use_be and not hit_be and fl <= be_trig:
                hit_be = True; cur_sl = ep
        else:
            if fl <= cur_sl:
                ex_px = cur_sl; reason = "BE" if hit_be else "SL"; break
            if fh >= tgt:
                ex_px = tgt; reason = "TP"; break
            if use_be and not hit_be and fh >= be_trig:
                hit_be = True; cur_sl = ep
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    return raw - MIS_COST, reason


def find_eq_unbroken(vals: List[float], tol: float = 0.003) -> float:
    pos = [x for x in vals if x > 0]
    if len(pos) < 2:
        return 0.0
    wm = max(pos)
    grp = [x for x in pos if (wm - x) / wm <= tol]
    return wm if len(grp) >= 2 else 0.0


def _proc_chunk(args):
    chunk, split_date = args
    names = [
        "V5_PDH_2R_BE", "V5_PDH_2R_NOBE",
        "V2b_Red_2R_BE", "V2b_Red_2R_NOBE",
        "V9_3D_2R_BE", "V9_3D_2R_NOBE",
        "EQH_3D_15R_BE", "EQH_3D_15R_NOBE",
        "N1_PDL_Reclaim_LONG_15R",
        "N2_PDL_Green_LONG_15R",
        "N3_ORB15_Fail_SHORT_15R",
        "N4_PDH_BelowVWAP_SHORT_15R",
        "N5_Midday_Breakdn_SHORT_15R",
    ]
    out = {k: {"IS": [], "OOS": []} for k in names}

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
                    st[7] += sd; st[8] += v

        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5 = buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, d5))

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist, day_highs, day_lows = [], [], [], []
        prev_day_avg_v = 0.0
        prev_close = None
        prior_red = False
        prior_green = False

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            pdh = day_highs[-1] if day_highs else 0.0
            pdl = day_lows[-1] if day_lows else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            eq3 = find_eq_unbroken(day_highs[-3:], 0.003) if len(day_highs) >= 3 else 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv, cv = 0.0, 0.0
            am_low = 0.0

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, d5 = b
                cpv += ((h + l + cl) / 3.0) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                tr_hist.append(tr); vol_hist.append(v); prev_close = cl

                if t < "10:30":
                    am_low = l if am_low == 0.0 else min(am_low, l)

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"):
                    continue
                vr = v / v20
                rng = h - l
                if rng <= 0 or vr < req_vr or pd_vr < 2.0:
                    continue
                hi_w = (h - max(o, cl)) / rng
                lo_w = (min(o, cl) - l) / rng
                body_r = abs(cl - o) / rng
                future = fut_ohlc[idx + 1:]

                def _fire(sname, side, sl_px, rmult, use_be):
                    if sname in taken:
                        return
                    rp = abs(sl_px - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    dist = max(rmult * abs(sl_px - cl), cl * 0.005)
                    tgt = (cl - dist) if side == "SHORT" else (cl + dist)
                    taken.add(sname)
                    out[sname][split_k].append(sim(future, side, cl, sl_px, tgt, use_be))

                # --- Core SHORT sweeps: BE vs NO-BE ---
                if hi_w >= 0.70 and d5 <= -10.0:
                    if pdh > 0 and h > pdh and cl < pdh:
                        if (h - pdh) >= 0.15 * atr:
                            _fire("V5_PDH_2R_BE", "SHORT", h + 0.5 * atr, 2.0, True)
                            _fire("V5_PDH_2R_NOBE", "SHORT", h + 0.5 * atr, 2.0, False)
                        if prior_red and (h - pdh) >= 0.25 * atr and d5 <= -15.0:
                            _fire("V2b_Red_2R_BE", "SHORT", h + 0.5 * atr, 2.0, True)
                            _fire("V2b_Red_2R_NOBE", "SHORT", h + 0.5 * atr, 2.0, False)
                        if vw > 0 and cl < vw and (h - pdh) >= 0.15 * atr:
                            _fire("N4_PDH_BelowVWAP_SHORT_15R", "SHORT", h + 0.5 * atr, 1.5, False)
                    if h3 > 0 and h > h3 and cl < h3 and (h - h3) >= 0.25 * atr and d5 <= -30.0:
                        _fire("V9_3D_2R_BE", "SHORT", h + 0.5 * atr, 2.0, True)
                        _fire("V9_3D_2R_NOBE", "SHORT", h + 0.5 * atr, 2.0, False)
                    if eq3 > 0 and (orb_hi <= 0 or orb_hi < eq3) and h > eq3 and cl < eq3 and (h - eq3) >= 0.25 * atr:
                        _fire("EQH_3D_15R_BE", "SHORT", h + 0.75 * atr, 1.5, True)
                        _fire("EQH_3D_15R_NOBE", "SHORT", h + 0.75 * atr, 1.5, False)
                    if t >= "09:45" and orb_hi > 0 and h > orb_hi and cl < orb_hi and (h - orb_hi) >= 0.15 * atr:
                        _fire("N3_ORB15_Fail_SHORT_15R", "SHORT", h + 0.5 * atr, 1.5, False)

                # --- NEW LONG PDL mirrors (NO BE) ---
                if lo_w >= 0.70 and d5 >= 10.0 and pdl > 0 and l < pdl and cl > pdl and (pdl - l) >= 0.15 * atr:
                    _fire("N1_PDL_Reclaim_LONG_15R", "LONG", l - 0.5 * atr, 1.5, False)
                    if prior_green and (pdl - l) >= 0.25 * atr:
                        _fire("N2_PDL_Green_LONG_15R", "LONG", l - 0.5 * atr, 1.5, False)

                # --- NEW Midday Momentum Breakdown SHORT (NO BE) ---
                if t >= "10:30" and am_low > 0 and o >= am_low and cl < am_low and vw > 0 and cl < vw and body_r >= 0.50 and d5 <= -20.0:
                    _fire("N5_Midday_Breakdn_SHORT_15R", "SHORT", h + 0.3 * atr, 1.5, False)

            day_highs.append(max(x[2] for x in bars))
            day_lows.append(min(x[3] for x in bars))
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = float(np.mean(bars_pre315))
            prior_red = bars[-1][4] < bars[0][1]
            prior_green = bars[-1][4] > bars[0][1]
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
        "n": n, "wr": round(wins / n * 100.0, 1),
        "tp": round(rs.count("TP") / n * 100.0, 1), "sl": round(rs.count("SL") / n * 100.0, 1),
        "be": round(rs.count("BE") / n * 100.0, 1), "eod": round(rs.count("EOD") / n * 100.0, 1),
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
    print(f"Testing BE vs NO-BE + 5 NEW Intraday Strategies across {len(items)} symbols...", flush=True)

    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    res = {}
    print(f"\n{'Strategy':<28} {'N':>4} {'/d':>4} | {'WR%':>5} | {'TP%':>4} {'SL%':>4} {'BE%':>4} {'EOD%':>4} | {'ALL PF':>6} {'IS PF':>5} {'OOS PF':>6} | {'Avg%':>6}")
    for k in sorted(merged.keys()):
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<28} {am['n']:>4} {am['n']/340:>4.1f} | {am['wr']:>4.1f}% | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['be']:>4.1f} {am['eod']:>4.1f} | {am['pf']:>6.3f} {im['pf']:>5.2f} {om['pf']:>6.3f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
