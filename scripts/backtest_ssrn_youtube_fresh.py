"""Test 6 fresh SSRN + YouTube intraday strategies across 995 NSE stocks / 340 sessions:
  1. Y1_Gao_First30_Last30_LONG    (Gao et al. JFE: 09:15-09:45 >= +1%, buy 14:45 -> exit 15:25)
  2. Y2_Gao_First30_Last30_SHORT   (Gao et al. JFE: 09:15-09:45 <= -1%, short 14:45 -> exit 15:25)
  3. Y3_InsideBar_VWAP_LONG        (Mother 09:15 + Inside 09:30 -> break high > VWAP + PD_RVOL>=2)
  4. Y4_InsideBar_VWAP_SHORT       (Mother 09:15 + Inside 09:30 -> break low < VWAP + PD_RVOL>=2)
  5. Y5_NR7_Breakout_LONG          (Prior day NR7 -> break PDH > VWAP + PD_RVOL>=2, 2.0R)
  6. Y6_NR7_Breakdown_SHORT        (Prior day NR7 -> break PDL < VWAP + PD_RVOL>=2, 2.0R)
0.06% MIS round-trip cost, NO BE, 60/40 IS/OOS split (2026-03-15).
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
OUT_PATH = ROOT / "data" / "backtest_ssrn_youtube_fresh.json"
MIS_COST = 0.0006

STRATS = (
    "Y1_Gao_First30_Last30_LONG",
    "Y2_Gao_First30_Last30_SHORT",
    "Y3_InsideBar_VWAP_LONG",
    "Y4_InsideBar_VWAP_SHORT",
    "Y5_NR7_Breakout_LONG",
    "Y6_NR7_Breakdown_SHORT",
)


def sim_nobe(future, side: str, ep: float, sl: float, tgt: float) -> Tuple[float, str]:
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if side == "SHORT":
            if sl > 0 and fh >= sl: ex_px = sl; reason = "SL"; break
            if tgt > 0 and fl <= tgt: ex_px = tgt; reason = "TP"; break
        else:
            if sl > 0 and fl <= sl: ex_px = sl; reason = "SL"; break
            if tgt > 0 and fh >= tgt: ex_px = tgt; reason = "TP"; break
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    return raw - MIS_COST, reason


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
            key = (d, bk)
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            st = buckets.get(key)
            if st is None:
                buckets[key] = [d, f"{bk // 60:02d}:{bk % 60:02d}", o, h, l, cl, v]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl; st[6] += v

        by_day = {}
        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v = buckets[key]
            by_day.setdefault(d, []).append((t, o, h, l, cl, v))

        prev_day_avg_v = 0.0
        day_ranges: List[float] = []
        pdh = pdl = prev_close = 0.0

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 10 or bars[0][0] != "09:15":
                if bars:
                    dh, dl = max(x[2] for x in bars), min(x[3] for x in bars)
                    day_ranges.append(dh - dl)
                    pdh, pdl, prev_close = dh, dl, bars[-1][4]
                continue

            split_k = "IS" if d < split_date else "OOS"
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            is_nr7 = (len(day_ranges) >= 7 and day_ranges[-1] <= min(day_ranges[-7:]))
            by_t = {b[0]: i for i, b in enumerate(bars)}

            # Y1 & Y2: Gao et al. (2018 JFE) First 30m -> Last 30m Intraday Momentum
            if "09:30" in by_t and "14:45" in by_t and prev_close > 0:
                i30 = by_t["09:30"]
                i1445 = by_t["14:45"]
                if i1445 + 1 < len(bars):
                    r30 = (bars[i30][4] - prev_close) / prev_close
                    v30 = (bars[0][5] + bars[i30][5]) / 2.0
                    vr30 = (v30 / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                    ep_l = bars[i1445][1]
                    ex_l = bars[-1][4]
                    if r30 >= 0.015 and vr30 >= 1.5 and ep_l > 0:
                        out["Y1_Gao_First30_Last30_LONG"][split_k].append((((ex_l - ep_l) / ep_l) - MIS_COST, "EOD"))
                    elif r30 <= -0.015 and vr30 >= 1.5 and ep_l > 0:
                        out["Y2_Gao_First30_Last30_SHORT"][split_k].append((((ep_l - ex_l) / ep_l) - MIS_COST, "EOD"))

            # Y3 & Y4: Mother 09:15 + Inside Bar 09:30 -> Break with VWAP & PD_RVOL>=2
            m_o, m_h, m_l, m_c = bars[0][1:5]
            in_h, in_l = bars[1][2], bars[1][3]
            has_ib = (bars[1][0] == "09:30" and in_h <= m_h and in_l >= m_l)
            taken = set()
            cpv = cv = 0.0

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v = b
                cpv += ((h + l + cl) / 3.0) * v; cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                if idx + 1 >= len(bars): continue
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                if pd_vr < 2.0 or not ("09:45" <= t <= "12:00"): continue
                future = fut_ohlc[idx + 1:]

                if has_ib:
                    if "Y3" not in taken and cl > m_h and o <= m_h and cl > vw:
                        sl = in_l * 0.998
                        if 0.003 <= (cl - sl) / cl <= 0.030:
                            taken.add("Y3")
                            out["Y3_InsideBar_VWAP_LONG"][split_k].append(sim_nobe(future, "LONG", cl, sl, cl + 1.5 * (cl - sl)))
                    if "Y4" not in taken and cl < m_l and o >= m_l and cl < vw:
                        sl = in_h * 1.002
                        if 0.003 <= (sl - cl) / cl <= 0.030:
                            taken.add("Y4")
                            out["Y4_InsideBar_VWAP_SHORT"][split_k].append(sim_nobe(future, "SHORT", cl, sl, cl - 1.5 * (sl - cl)))

                if is_nr7 and pdh > 0 and pdl > 0:
                    if "Y5" not in taken and cl > pdh and o <= pdh and cl > vw:
                        sl = max(l, pdh * 0.995)
                        if 0.003 <= (cl - sl) / cl <= 0.030:
                            taken.add("Y5")
                            out["Y5_NR7_Breakout_LONG"][split_k].append(sim_nobe(future, "LONG", cl, sl, cl + 2.0 * (cl - sl)))
                    if "Y6" not in taken and cl < pdl and o >= pdl and cl < vw:
                        sl = min(h, pdl * 1.005)
                        if 0.003 <= (sl - cl) / cl <= 0.030:
                            taken.add("Y6")
                            out["Y6_NR7_Breakdown_SHORT"][split_k].append(sim_nobe(future, "SHORT", cl, sl, cl - 2.0 * (sl - cl)))

            dh, dl = max(x[2] for x in bars), min(x[3] for x in bars)
            day_ranges.append(dh - dl)
            pdh, pdl, prev_close = dh, dl, bars[-1][4]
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
    print(f"Testing 6 fresh SSRN + YouTube strategies across {len(items)} symbols...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'Strategy':<30} {'N':>5} {'/d':>4} | {'TP%':>4} {'SL%':>4} {'EOD%':>4} | {'WR%':>5} | {'PF':>5} {'IS':>5} {'OOS':>5} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<30} {am['n']:>5} {am['n']/340:>4.1f} | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['eod']:>4.1f} | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {im['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
