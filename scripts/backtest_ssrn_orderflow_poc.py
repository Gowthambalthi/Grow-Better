"""SSRN Order-Flow & Volume-Profile (POC / VAH / VAL / CVD Divergence / Absorption)
Backtest across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full), 0.06% MIS cost,
NO BE, 60/40 IS/OOS split (2026-03-15).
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
OUT_PATH = ROOT / "data" / "backtest_ssrn_orderflow_poc.json"
MIS_COST = 0.0006

STRATS = (
    "OF1_VAH_Reject_to_POC_SHORT",
    "OF2_PDH_gt_VAH_VWAP_SHORT_1R",
    "OF3_CVD_Diverg_High_SHORT_1R",
    "OF4_Absorption_Trap_SHORT_1R",
    "OF5_VAL_Reclaim_to_POC_LONG",
)


def compute_volume_profile(bars_1m: List[Tuple[float, float, float, float, float]], bins: int = 24) -> Tuple[float, float, float]:
    """Approximate prior-day Volume Profile (POC, VAH, VAL covering 70% of volume)."""
    lo = min(b[2] for b in bars_1m)
    hi = max(b[1] for b in bars_1m)
    if hi <= lo or not bars_1m:
        return 0.0, 0.0, 0.0
    step = (hi - lo) / bins
    hist = np.zeros(bins, dtype=float)
    for o, h, l, cl, v in bars_1m:
        if v <= 0:
            continue
        tp = (h + l + cl) / 3.0
        idx = int((tp - lo) / step)
        if idx >= bins:
            idx = bins - 1
        elif idx < 0:
            idx = 0
        hist[idx] += v
    tot = float(hist.sum())
    if tot <= 0:
        return 0.0, 0.0, 0.0
    poc_i = int(np.argmax(hist))
    poc = lo + (poc_i + 0.5) * step
    # Expand outward from POC until >= 70% volume captured
    acc = hist[poc_i]
    l_i = r_i = poc_i
    while acc < 0.70 * tot and (l_i > 0 or r_i < bins - 1):
        lv = hist[l_i - 1] if l_i > 0 else -1.0
        rv = hist[r_i + 1] if r_i < bins - 1 else -1.0
        if rv >= lv and r_i < bins - 1:
            r_i += 1
            acc += hist[r_i]
        elif l_i > 0:
            l_i -= 1
            acc += hist[l_i]
        else:
            break
    val = lo + l_i * step
    vah = lo + (r_i + 1) * step
    return poc, vah, val


def sim_nobe(future, side: str, ep: float, sl: float, tgt: float) -> Tuple[float, str]:
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if side == "SHORT":
            if fh >= sl: ex_px = sl; reason = "SL"; break
            if fl <= tgt: ex_px = tgt; reason = "TP"; break
        else:
            if fl <= sl: ex_px = sl; reason = "SL"; break
            if fh >= tgt: ex_px = tgt; reason = "TP"; break
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    return raw - MIS_COST, reason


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

        day_1m: Dict[str, List[Tuple[float, float, float, float, float]]] = {}
        buckets = {}
        for c in candles:
            ts = str(c[0])
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            day_1m.setdefault(d, []).append((o, h, l, cl, v))
            hh, mm = int(tm[:2]), int(tm[3:5])
            m0 = hh * 60 + mm
            b0 = m0 - ((m0 - 555) % 15)
            off = m0 - b0
            key = (d, b0)
            sd = v if cl > o else (-v if cl < o else 0.0)
            st = buckets.get(key)
            if st is None:
                buckets[key] = [d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v, sd, sd if off >= 10 else 0.0, v if off >= 10 else 0.0]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                st[7] += sd
                if off >= 10:
                    st[8] += sd; st[9] += v

        by_day = {}
        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd_all, sd5, v5 = buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, sd_all, d5))

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist = [], []
        prev_day_avg_v = 0.0
        prev_close = None
        pdh = pdl = p_poc = p_vah = p_val = 0.0

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv, cv = 0.0, 0.0
            cvd = 0.0
            sess_hi = 0.0
            cvd_at_sess_hi = 0.0

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, sd_all, d5 = b
                cpv += ((h + l + cl) / 3.0) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                cvd += sd_all
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                tr_hist.append(tr); vol_hist.append(v); prev_close = cl

                is_new_hi = (sess_hi > 0 and h > sess_hi)
                cvd_div = (is_new_hi and cvd < cvd_at_sess_hi)
                if h > sess_hi:
                    sess_hi = h
                    cvd_at_sess_hi = cvd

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

                def _fire(sname, side, sl_px, tgt_px):
                    if sname in taken:
                        return
                    rp = abs(sl_px - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    if (side == "SHORT" and tgt_px >= cl) or (side == "LONG" and tgt_px <= cl):
                        return
                    taken.add(sname)
                    out[sname][split_k].append(sim_nobe(future, side, cl, sl_px, tgt_px))

                # OF1: VAH Rejection -> Target = Prior-Day POC
                if p_vah > 0 and p_poc > 0 and h > p_vah and cl < p_vah and hi_w >= 0.50 and d5 <= -10.0 and p_poc < cl:
                    _fire("OF1_VAH_Reject_to_POC_SHORT", "SHORT", h + 0.5 * atr, p_poc)

                # OF2: PDH (> VAH) sweep + close < VWAP + 5mD <= -10%
                if pdh > 0 and p_vah > 0 and pdh >= p_vah and h > pdh and cl < pdh and vw > 0 and cl < vw and hi_w >= 0.70 and d5 <= -10.0:
                    sl_px = h + 0.5 * atr
                    _fire("OF2_PDH_gt_VAH_VWAP_SHORT_1R", "SHORT", sl_px, cl - max(1.0 * (sl_px - cl), cl * 0.005))

                # OF3: CVD Bearish Divergence at new session high + 5mD <= -15%
                if cvd_div and d5 <= -15.0 and cl < o:
                    sl_px = h + 0.5 * atr
                    _fire("OF3_CVD_Diverg_High_SHORT_1R", "SHORT", sl_px, cl - max(1.0 * (sl_px - cl), cl * 0.005))

                # OF4: Absorption Trap (high vol >= 2.5x, tiny body <= 25% near day high, 5mD <= -20%)
                if vr >= 2.5 and body_r <= 0.25 and h >= sess_hi * 0.999 and d5 <= -20.0:
                    sl_px = h + 0.5 * atr
                    _fire("OF4_Absorption_Trap_SHORT_1R", "SHORT", sl_px, cl - max(1.0 * (sl_px - cl), cl * 0.005))

                # OF5: VAL Reclaim -> Target = Prior-Day POC (LONG)
                if p_val > 0 and p_poc > 0 and l < p_val and cl > p_val and lo_w >= 0.50 and d5 >= 10.0 and p_poc > cl:
                    _fire("OF5_VAL_Reclaim_to_POC_LONG", "LONG", l - 0.5 * atr, p_poc)

            # End-of-day updates
            pdh = max(x[2] for x in bars)
            pdl = min(x[3] for x in bars)
            p_poc, p_vah, p_val = compute_volume_profile(day_1m.get(d, []))
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = float(np.mean(bars_pre315))
    return out


def summarize(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "tp": 0.0, "sl": 0.0, "eod": 0.0, "pf": 0.0, "avg_net": 0.0}
    rets = [x[0] for x in rows]
    rs = [x[1] for x in rows]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    return {
        "n": n, "wr": round(wins / n * 100.0, 1),
        "tp": round(rs.count("TP") / n * 100.0, 1),
        "sl": round(rs.count("SL") / n * 100.0, 1),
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
    print(f"Testing 5 SSRN Order-Flow & Volume-Profile strategies across {len(items)} symbols...", flush=True)

    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    res = {}
    print(f"\n{'Strategy':<30} {'N':>5} {'/d':>4} | {'TP%':>5} {'SL%':>5} {'EOD%':>5} | {'WR%':>5} | {'ALL PF':>6} {'IS PF':>5} {'OOS PF':>6} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<30} {am['n']:>5} {am['n']/340:>4.1f} | {am['tp']:>4.1f}% {am['sl']:>4.1f}% {am['eod']:>4.1f}% | {am['wr']:>4.1f}% | {am['pf']:>6.3f} {im['pf']:>5.2f} {om['pf']:>6.3f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
