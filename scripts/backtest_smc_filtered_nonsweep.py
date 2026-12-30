"""Deep research on NON-liquidity-sweep Smart Money Concepts (SMC) + Order-Flow filters:
  1. NS1_OB_Bear_CVDneg_VWAP_5mD20    (Bearish OB retest + CVD<0 + <VWAP + 5mD<=-20% + PDRVOL>=2.5)
  2. NS2_OB_Bear_Premium_CVDneg       (Bearish OB in upper 30% of day range + CVD<0 + <VWAP)
  3. NS3_FVG_Bear_CVDneg_5mD30_Vol3   (Bearish FVG fill + CVD<0 + <VWAP + 5mD<=-30% + VR>=2.5)
  4. NS4_CHoCH_Bear_CVDneg_5mD20      (Bearish CHoCH + CVD<0 + <VWAP + 5mD<=-20% + PDRVOL>=2.5)
  5. NS5_BOS_Bear_Displacement_CVDneg (Bearish BOS + body>=65% + CVD<0 + <VWAP + PDRVOL>=3.0)
  6. NS6_OB_Bull_CVDpos_Discount      (Bullish OB in lower 30% of day range + CVD>0 + >VWAP + 5mD>=20%)
across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full), 0.06% MIS cost, NO BE, 60/40 IS/OOS.
"""
import json, os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Tuple
import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_smc_filtered_nonsweep.json"
MIS_COST = 0.0006

STRATS = (
    "NS1_OB_Bear_CVDneg_VWAP_5mD20",
    "NS2_OB_Bear_Premium_CVDneg",
    "NS3_FVG_Bear_CVDneg_5mD30_Vol3",
    "NS4_CHoCH_Bear_CVDneg_5mD20",
    "NS5_BOS_Bear_Disp_CVDneg_V3",
    "NS6_OB_Bull_CVDpos_Discount",
)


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

        vol_hist, tr_hist, hi_hist, lo_hist = [], [], [], []
        prev_day_avg_v = 0.0
        prev_close = None

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 6: continue
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv = cv = cvd_sess = 0.0
            day_hi = day_lo = 0.0
            bear_ob = bull_ob = bear_fvg = None

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, sd_all, d5 = b
                cpv += ((h + l + cl) / 3.0) * v; cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                cvd_sess += sd_all
                day_hi = h if day_hi == 0.0 else max(day_hi, h)
                day_lo = l if day_lo == 0.0 else min(day_lo, l)
                day_rng = day_hi - day_lo
                pos_in_day = ((cl - day_lo) / day_rng) if day_rng > 0 else 0.5

                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                sw_lo20 = min(lo_hist[-20:]) if len(lo_hist) >= 20 else 0.0
                p_hi10 = max(hi_hist[-10:]) if len(hi_hist) >= 10 else 0.0
                p_hi20 = max(hi_hist[-20:-10]) if len(hi_hist) >= 20 else 0.0
                tr_hist.append(tr); vol_hist.append(v); hi_hist.append(h); lo_hist.append(l); prev_close = cl

                if idx >= 2 and atr > 0:
                    if bars[idx - 2][3] > h and (bars[idx - 2][3] - h) >= 0.002 * cl:
                        bear_fvg = (h, bars[idx - 2][3])
                    if bars[idx - 1][4] > bars[idx - 1][1] and cl < o and (o - cl) >= 0.7 * atr:
                        bear_ob = (bars[idx - 1][3], bars[idx - 1][2])
                    if bars[idx - 1][4] < bars[idx - 1][1] and cl > o and (cl - o) >= 0.7 * atr:
                        bull_ob = (bars[idx - 1][3], bars[idx - 1][2])

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:45" <= t <= "14:45"): continue
                vr = v / v20
                rng = h - l
                if rng <= 0: continue
                body_r = abs(cl - o) / rng
                future = fut_ohlc[idx + 1:]

                def _fire(sname, side, sl_px, rmult=1.5):
                    if sname in taken: return
                    rp = abs(sl_px - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035): return
                    dist = max(rmult * abs(sl_px - cl), cl * 0.005)
                    tgt = (cl - dist) if side == "SHORT" else (cl + dist)
                    taken.add(sname)
                    out[sname][split_k].append(sim_nobe(future, side, cl, sl_px, tgt))

                if bear_ob is not None:
                    obl, obh = bear_ob
                    if h >= obl and cl <= obh and cl < o and cvd_sess < 0 and vw > 0 and cl < vw:
                        if d5 <= -20.0 and pd_vr >= 2.5:
                            _fire("NS1_OB_Bear_CVDneg_VWAP_5mD20", "SHORT", obh + 0.3 * atr, 1.5)
                        if pos_in_day >= 0.70 and d5 <= -15.0:
                            _fire("NS2_OB_Bear_Premium_CVDneg", "SHORT", obh + 0.3 * atr, 1.5)

                if bear_fvg is not None:
                    fl, fh = bear_fvg
                    if h >= fl and cl <= fh and cl < o and cvd_sess < 0 and vw > 0 and cl < vw and d5 <= -30.0 and vr >= 2.5:
                        _fire("NS3_FVG_Bear_CVDneg_5mD30_Vol3", "SHORT", fh + 0.3 * atr, 1.5)

                if p_hi10 > p_hi20 > 0 and sw_lo20 > 0 and cl < sw_lo20 and cvd_sess < 0 and vw > 0 and cl < vw and d5 <= -20.0 and pd_vr >= 2.5:
                    _fire("NS4_CHoCH_Bear_CVDneg_5mD20", "SHORT", h + 0.5 * atr, 1.5)

                if sw_lo20 > 0 and cl < sw_lo20 and o >= sw_lo20 and body_r >= 0.65 and cvd_sess < 0 and vw > 0 and cl < vw and pd_vr >= 3.0:
                    _fire("NS5_BOS_Bear_Disp_CVDneg_V3", "SHORT", h + 0.5 * atr, 1.5)

                if bull_ob is not None:
                    obl, obh = bull_ob
                    if l <= obh and cl >= obl and cl > o and cvd_sess > 0 and vw > 0 and cl > vw and pos_in_day <= 0.30 and d5 >= 20.0:
                        _fire("NS6_OB_Bull_CVDpos_Discount", "LONG", obl - 0.3 * atr, 1.5)

            b315 = [x[5] for x in bars if x[0] < "15:15"]
            if b315: prev_day_avg_v = float(np.mean(b315))
    return out


def summarize(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "tp_n": 0, "sl_n": 0, "eod_n": 0, "tp": 0.0, "sl": 0.0, "eod": 0.0, "pf": 0.0, "avg_net": 0.0}
    rets = [x[0] for x in rows]
    rs = [x[1] for x in rows]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    tp_n, sl_n, eod_n = rs.count("TP"), rs.count("SL"), rs.count("EOD")
    return {
        "n": n, "wr": round(wins / n * 100.0, 1),
        "tp_n": tp_n, "sl_n": sl_n, "eod_n": eod_n,
        "tp": round(tp_n / n * 100.0, 1), "sl": round(sl_n / n * 100.0, 1), "eod": round(eod_n / n * 100.0, 1),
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
    print(f"Testing 6 filtered NON-sweep SMC + CVD strategies across {len(items)} symbols...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'Strategy':<32} {'N':>5} {'/d':>4} | {'TP':>12} | {'SL':>12} | {'EOD':>12} | {'WR%':>5} | {'PF':>5} {'IS':>5} {'OOS':>5} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<32} {am['n']:>5} {am['n']/340:>4.1f} | {am['tp_n']:>4} ({am['tp']:>4.1f}%) | {am['sl_n']:>4} ({am['sl']:>4.1f}%) | {am['eod_n']:>4} ({am['eod']:>4.1f}%) | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {im['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
