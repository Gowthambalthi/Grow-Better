"""Clean 09:30-11:30 backtest on today's (2026-12-24) live Angel One data.

Fixes the two backfill distortions:
- Uses each stock's OWN live 15m bar median volume today for RVOL (no stale 182x inflation)
- Separates CLOSED (SL_HIT / TARGET_HIT) from OPEN trades (does NOT count OPEN commission as a loss)
- Read-only: does NOT modify data/strategy_live_history.json or the 10-day forward test
"""

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend_py"))
from engine.strategy_live_tracker import _angel_ref_load, _load_fno_symbols

TODAY = "2026-12-24"
OUT_PATH = ROOT / "data" / "today_0930_1130_clean_report.json"


def _delta(xs):
    bv = sum(float(v_[4]) for _, v_ in xs if float(v_[3]) >= float(v_[0]))
    sv = sum(float(v_[4]) for _, v_ in xs if float(v_[3]) < float(v_[0]))
    return (100.0 * (bv - sv) / (bv + sv)) if (bv + sv) > 0 else 0.0


def main():
    ref = _angel_ref_load(TODAY).get("symbols") or {}
    fno = set(_load_fno_symbols())
    bars = json.loads((ROOT / "data" / "live_15m" / f"{TODAY}.json").read_text(encoding="utf-8"))
    m1_all = json.loads((ROOT / "data" / "live_15m" / f"{TODAY}_m1.json").read_text(encoding="utf-8"))

    # Use data/ohlcv_15m ONLY for ATR(14) scale (safe, price-relative); RVOL uses today's live bar median
    atr_map = {}
    for sym in bars:
        fp = ROOT / "data" / "ohlcv_15m" / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            sub = (json.loads(fp.read_text(encoding="utf-8")).get("candles") or [])[-14:]
            if len(sub) >= 10:
                atr_map[sym] = float(np.mean([float(x[2]) - float(x[3]) for x in sub]))
        except Exception:
            pass

    results = defaultdict(list)
    taken = set()

    for sym, rows in bars.items():
        r = ref.get(sym)
        if not r:
            continue
        pdh = float(r.get("pdh") or 0)
        h3 = float(r.get("h3_max") or pdh)
        h10 = float(r.get("h10_max") or h3)
        h20 = float(r.get("h20_max") or h3)
        v1l = r.get("v1_levels") or {}
        if pdh <= 0:
            continue
        sorted_t = sorted(rows.keys())
        vols_today = [float(rows[t][4]) for t in sorted_t if isinstance(rows[t], list) and len(rows[t]) >= 5 and float(rows[t][4]) > 0]
        if len(vols_today) < 3:
            continue
        vol_med_today = float(np.median(vols_today))
        # Fallback ATR from today's mean bar range if historical cache missing
        ranges_today = [float(rows[t][1]) - float(rows[t][2]) for t in sorted_t if isinstance(rows[t], list) and len(rows[t]) >= 5 and float(rows[t][1]) > float(rows[t][2])]
        atr = atr_map.get(sym) or (float(np.mean(ranges_today)) if ranges_today else 0.0)
        if atr <= 0 or vol_med_today <= 0:
            continue

        is_fno = sym in fno
        req_vr = 1.5 if is_fno else 2.0
        m1 = m1_all.get(sym) or {}
        orb_row = rows.get("09:15")
        orb_hi = float(orb_row[1]) if (isinstance(orb_row, list) and len(orb_row) >= 5 and float(orb_row[1]) > 0) else 0.0
        pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)

        # Prior day red from ohlcv_angel
        prior_red = False
        fpa = ROOT / "data" / "ohlcv_angel" / f"{sym}.json"
        if fpa.exists():
            try:
                ca = json.loads(fpa.read_text(encoding="utf-8")).get("candles") or []
                if ca:
                    prior_red = float(ca[-1][4]) < float(ca[-1][1])
            except Exception:
                pass

        cpv = cv = 0.0
        for idx_t, t in enumerate(sorted_t):
            q = rows[t]
            if not (isinstance(q, list) and len(q) >= 5):
                continue
            o, h, l, c, v = [float(x) for x in q[:5]]
            cpv += ((h + l + c) / 3.0) * v
            cv += v
            vw = cpv / cv if cv > 0 else c
            if t < "09:30" or t > "11:15":
                continue
            rng = h - l
            if rng <= 0:
                continue
            hi_w = (h - max(o, c)) / rng
            vr = v / vol_med_today
            if vr < req_vr:
                continue

            b0 = int(t[:2]) * 60 + int(t[3:5])
            end_v = b0 + 15
            m_cur = [(int(k[:2]) * 60 + int(k[3:5]), m1[k]) for k in m1 if isinstance(m1[k], list) and len(m1[k]) >= 5 and b0 <= int(k[:2]) * 60 + int(k[3:5]) < end_v]
            m_prev = [(int(k[:2]) * 60 + int(k[3:5]), m1[k]) for k in m1 if isinstance(m1[k], list) and len(m1[k]) >= 5 and b0 - 15 <= int(k[:2]) * 60 + int(k[3:5]) < b0]
            m_last5 = [x for x in m_cur if x[0] >= end_v - 5]
            d_prev = _delta(m_prev)
            d5 = _delta(m_last5)
            fut_ts = sorted_t[idx_t + 1:]

            def _sim(sid, rmult=2.0, min_tgt=0.010):
                if (sid, sym) in taken:
                    return
                ep = c
                sl = h + 0.5 * atr
                rp = (sl - ep) / ep if ep > 0 else 0.0
                if not (0.003 <= rp <= 0.030):
                    return
                tgt = ep - max(rmult * (sl - ep), ep * min_tgt)
                status = "OPEN"
                ex_px = float(rows[sorted_t[-1]][3])
                for ft in fut_ts:
                    fq = rows[ft]
                    if not (isinstance(fq, list) and len(fq) >= 5):
                        continue
                    fh, fl = float(fq[1]), float(fq[2])
                    if fh >= sl:
                        status, ex_px = "SL_HIT", sl
                        break
                    if fl <= tgt:
                        status, ex_px = "TARGET_HIT", tgt
                        break
                raw_ret = (ep - ex_px) / ep
                mtm_ret = (raw_ret - 0.0006) * 100.0
                taken.add((sid, sym))
                results[sid].append({"sym": sym, "t": t, "status": status, "ret_pct": round(mtm_ret, 3), "rvol": round(vr, 2)})

            orb_ok = t >= "09:45" and orb_hi > 0 and h > orb_hi and c < orb_hi
            if hi_w >= 0.70 and d5 <= -10.0:
                if (pdh > 0 and h > pdh and c < pdh) or orb_ok:
                    _sim("Sweep_V5_PDH_ORB", 2.0, 0.010)
                if (pdh_fresh and h > pdh and c < pdh) or orb_ok:
                    _sim("Sweep_V6_NF_1.5R", 1.5, 0.008)
                if t >= "09:45" and pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008:
                    z_lo = min(pdh, orb_hi)
                    if h > z_lo and c < z_lo:
                        _sim("Sweep_V8_Conf", 2.0, 0.010)
                if h3 > 0 and h > h3 and c < h3:
                    _sim("Sweep_V9_3D", 2.0, 0.010)
                if prior_red and h > pdh and c < pdh:
                    _sim("SSRN_V2_PDH_Red", 2.0, 0.010)
                for lb in (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60):
                    lv = float(v1l.get(lb) or 0)
                    if lv > 0 and (orb_hi <= 0 or orb_hi < lv) and h > lv and c < lv:
                        _sim(f"V1_{lb}D", 2.0, 0.010)
            if hi_w >= 0.70 and d_prev >= 20.0 and d5 <= -15.0 and h > pdh and c < pdh:
                _sim("SSRN_V3_DeltaFlip", 2.0, 0.010)
            if hi_w >= 0.70 and h10 > 0 and h > h10 and c < h10 and vw > 0 and c < vw:
                _sim("SSRN_S2_10D_VWAP", 2.0, 0.010)
            if hi_w >= 0.65 and d5 <= -10.0 and h20 > 0 and h > h20 and c < h20:
                _sim("Sweep_V1_20D_High", 2.0, 0.010)

    order = [
        "SSRN_V3_DeltaFlip", "SSRN_S2_10D_VWAP", "Sweep_V1_20D_High", "SSRN_V2_PDH_Red",
        "Sweep_V9_3D", "Sweep_V5_PDH_ORB", "Sweep_V6_NF_1.5R", "Sweep_V8_Conf",
        "V1_3D", "V1_5D", "V1_7D", "V1_10D", "V1_14D", "V1_15D", "V1_20D", "V1_22D", "V1_30D", "V1_45D", "V1_60D",
    ]
    summary = {}
    print(f"=== CLEAN 09:30-11:30 REPORT ({TODAY} | live RVOL median, READ-ONLY) ===")
    print(f"{'Strategy':<22} {'Calls':>5} {'Closed W/L':>10} {'Open':>5} {'Open + / -':>10} {'ClosedWR%':>9} {'MTM Sum%':>9}")
    for k in order:
        arr = results.get(k, [])
        if not arr:
            print(f"{k:<22} {0:>5} {'0/0':>10} {0:>5} {'0/0':>10} {'--':>9} {'+0.00%':>9}")
            summary[k] = {"calls": 0, "closed_w": 0, "closed_l": 0, "open": 0, "mtm_sum_pct": 0.0}
            continue
        cw = sum(1 for x in arr if x["status"] == "TARGET_HIT")
        cl = sum(1 for x in arr if x["status"] == "SL_HIT")
        op = [x for x in arr if x["status"] == "OPEN"]
        op_p = sum(1 for x in op if x["ret_pct"] > 0)
        op_n = sum(1 for x in op if x["ret_pct"] < 0)
        wr = f"{cw/(cw+cl)*100:.1f}%" if (cw + cl) > 0 else "--"
        mtm = sum(x["ret_pct"] for x in arr)
        print(f"{k:<22} {len(arr):>5} {f'{cw}/{cl}':>10} {len(op):>5} {f'{op_p}/{op_n}':>10} {wr:>9} {mtm:>+8.2f}%")
        summary[k] = {"calls": len(arr), "closed_w": cw, "closed_l": cl, "open": len(op), "open_pos": op_p, "open_neg": op_n, "mtm_sum_pct": round(mtm, 2), "trades": arr}

    OUT_PATH.write_text(json.dumps({"date": TODAY, "window": "09:30-11:30", "counted_as_day": False, "strategies": summary}, indent=2), encoding="utf-8")
    print(f"\nSaved read-only report to {OUT_PATH}")


if __name__ == "__main__":
    main()
