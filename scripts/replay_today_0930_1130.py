import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend_py"))
from engine.strategy_live_tracker import _angel_ref_load, _load_fno_symbols

today = "2026-12-24"
ref = _angel_ref_load(today).get("symbols") or {}
fno = set(_load_fno_symbols())
bars = json.loads((ROOT / "data" / "live_15m" / f"{today}.json").read_text(encoding="utf-8"))
m1_all = json.loads((ROOT / "data" / "live_15m" / f"{today}_m1.json").read_text(encoding="utf-8"))

atr_map, vol_map = {}, {}
for sym in bars:
    fp = ROOT / "data" / "ohlcv_15m" / f"{sym}.json"
    if not fp.exists():
        continue
    try:
        cands = json.loads(fp.read_text(encoding="utf-8")).get("candles") or []
        sub = cands[-30:]
        if len(sub) >= 15:
            trs = [float(x[2]) - float(x[3]) for x in sub[-14:]]
            vs = [float(x[5] or 0) for x in sub[-20:]]
            pos_v = [v for v in vs if v > 0]
            atr_map[sym] = float(np.mean(trs))
            vol_map[sym] = float(np.median(pos_v)) if pos_v else 0.0
    except Exception:
        pass

funnel = Counter()
calls = []
for sym, rows in bars.items():
    r = ref.get(sym)
    if not r:
        continue
    pdh = float(r.get("pdh") or 0)
    h3 = float(r.get("h3_max") or pdh)
    h10 = float(r.get("h10_max") or h3)
    h20 = float(r.get("h20_max") or h3)
    v1l = r.get("v1_levels") or {}
    atr = atr_map.get(sym, 0.0)
    v20 = vol_map.get(sym, 0.0)
    if atr <= 0 or v20 <= 0 or pdh <= 0:
        continue
    is_fno = sym in fno
    req_vr = 1.5 if is_fno else 2.0
    m1 = m1_all.get(sym) or {}
    cpv = cv = 0.0
    for t in sorted(rows):
        q = rows[t]
        if not (isinstance(q, list) and len(q) >= 5):
            continue
        o, h, l, c, v = [float(x) for x in q[:5]]
        cpv += ((h + l + c) / 3.0) * v
        cv += v
        vw = cpv / cv if cv > 0 else c
        if t < "09:30" or t >= "11:15":
            continue
        rng = h - l
        if rng <= 0:
            continue
        hi_w = (h - max(o, c)) / rng
        vr = v / v20 if v20 > 0 else 0.0
        b0 = int(t[:2]) * 60 + int(t[3:5])
        end_v = b0 + 15
        m_cur = [
            (int(k[:2]) * 60 + int(k[3:5]), m1[k])
            for k in m1
            if isinstance(m1[k], list) and len(m1[k]) >= 5 and b0 <= int(k[:2]) * 60 + int(k[3:5]) < end_v
        ]
        m_last5 = [x for x in m_cur if x[0] >= end_v - 5]

        def _d(xs):
            bv = sum(float(v_[4]) for _, v_ in xs if float(v_[3]) >= float(v_[0]))
            sv = sum(float(v_[4]) for _, v_ in xs if float(v_[3]) < float(v_[0]))
            return (100.0 * (bv - sv) / (bv + sv)) if (bv + sv) > 0 else 0.0

        d5 = _d(m_last5)

        def _chk(sid, lvl, min_w, need_d5, need_vw, rmult):
            if lvl <= 0 or not (h > lvl and c < lvl):
                return
            funnel[f"{sid}:pierce"] += 1
            if hi_w < min_w:
                return
            funnel[f"{sid}:wick"] += 1
            if vr < req_vr:
                return
            funnel[f"{sid}:rvol"] += 1
            if need_d5 and d5 > -10.0:
                return
            if need_vw and not (vw > 0 and c < vw):
                return
            funnel[f"{sid}:PASS"] += 1
            sl = round(h + 0.5 * atr, 2)
            rp = (sl - c) / c if c > 0 else 0.0
            if 0.003 <= rp <= 0.030:
                tgt = round(c - max(rmult * (sl - c), c * 0.010), 2)
                calls.append((t, sid, sym, "FNO" if is_fno else "EQ ", round(c, 2), sl, tgt, round(hi_w * 100), round(vr, 1), round(d5)))

        _chk("Sweep_V5_PDH", pdh, 0.70, True, False, 2.0)
        _chk("Sweep_V9_3D", h3, 0.70, True, False, 2.0)
        _chk("S2_MTF10_VWAP", h10, 0.70, False, True, 2.0)
        _chk("Sweep_V1_20D", h20, 0.65, True, False, 2.0)
        for lb in (3, 5, 7, 10, 14, 15, 20, 22, 30, 45, 60):
            lv = float(v1l.get(lb) or 0)
            if lv > 0:
                _chk(f"V1_{lb}D", lv, 0.70, True, False, 2.0)

print(f"=== FUNNEL ({today}, 09:30-11:15, {len(bars)} live stocks) ===")
for k in sorted(funnel):
    if k.startswith(("Sweep_V5", "Sweep_V9", "S2_MTF10", "Sweep_V1_20D", "V1_3D", "V1_10D", "V1_20D", "V1_30D", "V1_60D")):
        print(f"  {k:<26}: {funnel[k]}")

print(f"\n=== QUALIFYING CALLS TODAY (09:30-11:15): {len(calls)} ===")
for t, sid, sym, seg, ep, sl, tgt, wk, vr, d5 in sorted(calls):
    print(f"  {t} | {sid:<15} | {sym:<12} | {seg} | E={ep:<8} SL={sl:<8} T={tgt:<8} | W={wk}% RVOL={vr}x 5mD={d5:+}%")
