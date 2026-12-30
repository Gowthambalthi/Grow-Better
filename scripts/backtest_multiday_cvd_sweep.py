"""Test 6 Multi-Day CVD (Cumulative Volume Delta) + PDH Liquidity Sweep strategies:
  1. CVD1_PDH_NegSessionCVD         (today sweeps PDH while session CVD < 0)
  2. CVD2_PDH_BelowPrevDayCVD       (today sweeps PDH while CVD < prior-day final CVD)
  3. CVD3_PDH_Below2DayMaxCVD       (today sweeps PDH while CVD < max(CVD_d-1, CVD_d-2))
  4. CVD4_PDH_NegCVD_BelowVWAP      (today sweeps PDH + CVD < 0 + c < VWAP + 5mD<=-10%)
  5. CVD5_PDH_PrevDayNegCVD         (yesterday closed with CVD < 0 -> sweep PDH today)
  6. CVD6_PDH_Prev2DaysNegCVD       (BOTH d-1 and d-2 closed with CVD < 0 -> sweep PDH)
across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full), 0.06% MIS cost, NO BE, 60/40 IS/OOS.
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
OUT_PATH = ROOT / "data" / "backtest_multiday_cvd_sweep.json"
MIS_COST = 0.0006

STRATS = (
    "CVD1_PDH_NegSessionCVD_1R",
    "CVD2_PDH_BelowPrevDayCVD_1R",
    "CVD3_PDH_Below2DayMaxCVD_1R",
    "CVD4_PDH_NegCVD_BelowVWAP_1R",
    "CVD5_PDH_PrevDayNegCVD_1R",
    "CVD6_PDH_Prev2DaysNegCVD_1R",
)


def sim_nobe(future, ep: float, sl: float, tgt: float) -> Tuple[float, str]:
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if fh >= sl: ex_px = sl; reason = "SL"; break
        if fl <= tgt: ex_px = tgt; reason = "TP"; break
    return ((ep - ex_px) / ep) - MIS_COST, reason


def _proc_chunk(args):
    chunk, split_date = args
    out = {s: {"IS": [], "OOS": []} for s in STRATS}
    for sym, is_fno in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists(): continue
        try:
            candles = (orjson.loads(fp.read_bytes()).get("candles")) or []
        except Exception: continue
        if len(candles) < 500: continue

        buckets = {}
        for c in candles:
            ts = str(c[0])
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"): continue
            hh, mm = int(tm[:2]), int(tm[3:5])
            m0 = hh * 60 + mm
            bk = m0 - ((m0 - 555) % 15)
            off = m0 - bk
            key = (d, bk)
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            sd = v if cl > o else (-v if cl < o else 0.0)
            st = buckets.get(key)
            if st is None:
                buckets[key] = [d, f"{bk // 60:02d}:{bk % 60:02d}", o, h, l, cl, v, sd, sd if off >= 10 else 0.0, v if off >= 10 else 0.0]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl; st[6] += v; st[7] += sd
                if off >= 10: st[8] += sd; st[9] += v

        by_day = {}
        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd_all, sd5, v5 = buckets[key]
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, sd_all, (sd5 / v5 * 100.0) if v5 > 0 else 0.0))

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist = [], []
        cvd_days: List[float] = []
        pdh = 0.0
        prev_day_avg_v = 0.0
        prev_close = None

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5: continue
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv = cv = cvd_sess = 0.0
            cvd_d1 = cvd_days[-1] if len(cvd_days) >= 1 else None
            cvd_d2 = cvd_days[-2] if len(cvd_days) >= 2 else None
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, sd_all, d5 = b
                cpv += ((h + l + cl) / 3.0) * v; cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                cvd_sess += sd_all
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                tr_hist.append(tr); vol_hist.append(v); prev_close = cl

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"): continue
                if pdh <= 0 or (orb_hi > 0 and orb_hi >= pdh): continue
                if h <= pdh or cl >= pdh or (h - pdh) < 0.15 * atr: continue
                rng = h - l
                if rng <= 0 or (h - max(o, cl)) / rng < 0.70: continue
                if (v / v20) < req_vr or pd_vr < 2.0: continue

                sl = h + 0.5 * atr
                rp = (sl - cl) / cl if cl > 0 else 0.0
                if not (0.003 <= rp <= 0.035): continue
                tgt = cl - max(1.0 * (sl - cl), cl * 0.005)
                future = fut_ohlc[idx + 1:]

                def _fire(sname):
                    if sname in taken: return
                    taken.add(sname)
                    out[sname][split_k].append(sim_nobe(future, cl, sl, tgt))

                if cvd_sess < 0:
                    _fire("CVD1_PDH_NegSessionCVD_1R")
                    if vw > 0 and cl < vw and d5 <= -10.0:
                        _fire("CVD4_PDH_NegCVD_BelowVWAP_1R")
                if cvd_d1 is not None and cvd_sess < cvd_d1:
                    _fire("CVD2_PDH_BelowPrevDayCVD_1R")
                if cvd_d1 is not None and cvd_d2 is not None and cvd_sess < max(cvd_d1, cvd_d2):
                    _fire("CVD3_PDH_Below2DayMaxCVD_1R")
                if cvd_d1 is not None and cvd_d1 < 0 and d5 <= -10.0:
                    _fire("CVD5_PDH_PrevDayNegCVD_1R")
                    if cvd_d2 is not None and cvd_d2 < 0:
                        _fire("CVD6_PDH_Prev2DaysNegCVD_1R")

            pdh = max(x[2] for x in bars)
            cvd_days.append(cvd_sess)
            b315 = [x[5] for x in bars if x[0] < "15:15"]
            if b315: prev_day_avg_v = float(np.mean(b315))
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
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in (uni_raw.get("stocks") or uni_raw)]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)
    items = [(s, s in fno_set) for s in symbols if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, (os.cpu_count() or 4)))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Testing 6 Multi-Day CVD + PDH Sweep strategies across {len(items)} symbols...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'Strategy':<32} {'N':>4} {'/d':>4} | {'TP%':>4} {'SL%':>4} {'EOD%':>4} | {'WR%':>5} | {'PF':>5} {'IS':>5} {'OOS':>5} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<32} {am['n']:>4} {am['n']/340:>4.1f} | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['eod']:>4.1f} | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {im['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
