"""Smart Money Concepts (SMC) Full Backtest across 995 NSE stocks / 340 sessions:
  1. SMC1_BOS_Bear_SHORT            (Bearish Break of Structure <20-bar low, <VWAP, PD_RVOL>=2)
  2. SMC2_CHoCH_Bear_SHORT          (Bearish Change of Character after higher high, <VWAP, 5mD<=-10%)
  3. SMC3_OrderBlock_Bear_SHORT     (Retest of bearish Order Block zone, red reject, <VWAP)
  4. SMC4_FVG_Bear_Fill_SHORT       (Retest of bearish FVG, red reject, <VWAP, 5mD<=-10%)
  5. SMC5_Sweep_PDH_CVD_Neg_1.5R    (SMC A+: Fresh PDH sweep + CVD<0 + <VWAP + 5mD<=-10%, 1.5R)
  6. SMC6_BOS_Bull_LONG             (Bullish Break of Structure >20-bar high, >VWAP, PD_RVOL>=2)
0.06% MIS cost, NO BE, 60/40 IS/OOS split (2026-03-15).
Reports exact N, /day, TP count & %, SL count & %, EOD count & %, WR%, ALL/IS/OOS PF, Avg%.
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
OUT_PATH = ROOT / "data" / "backtest_smc_full.json"
MIS_COST = 0.0006

STRATS = (
    "SMC1_BOS_Bear_SHORT",
    "SMC2_CHoCH_Bear_SHORT",
    "SMC3_OrderBlock_Bear_SHORT",
    "SMC4_FVG_Bear_Fill_SHORT",
    "SMC5_Sweep_PDH_CVD_Neg_1.5R",
    "SMC6_BOS_Bull_LONG",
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

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist, hi_hist, lo_hist = [], [], [], []
        pdh = 0.0
        prev_day_avg_v = 0.0
        prev_close = None
        last_bear_ob = None   # (lo, hi)
        last_bear_fvg = None  # (lo, hi)

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5: continue
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv = cv = cvd_sess = 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
            last_bear_ob = None
            last_bear_fvg = None

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, sd_all, d5 = b
                cpv += ((h + l + cl) / 3.0) * v; cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                cvd_sess += sd_all
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                sw_hi20 = max(hi_hist[-20:]) if len(hi_hist) >= 20 else 0.0
                sw_lo20 = min(lo_hist[-20:]) if len(lo_hist) >= 20 else 0.0
                prev_hi10 = max(hi_hist[-10:]) if len(hi_hist) >= 10 else 0.0
                prev_hi20 = max(hi_hist[-20:-10]) if len(hi_hist) >= 20 else 0.0

                tr_hist.append(tr); vol_hist.append(v); hi_hist.append(h); lo_hist.append(l)
                prev_close = cl

                if idx >= 2:
                    # Bearish FVG: low[i-2] > high[i]
                    if bars[idx - 2][3] > h and (bars[idx - 2][3] - h) >= 0.002 * cl:
                        last_bear_fvg = (h, bars[idx - 2][3])
                    # Bearish Order Block: green candle followed by strong red impulse
                    if bars[idx - 1][4] > bars[idx - 1][1] and cl < o and (o - cl) >= 0.6 * atr and atr > 0:
                        last_bear_ob = (bars[idx - 1][3], bars[idx - 1][2])

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"): continue
                vr = v / v20
                rng = h - l
                if rng <= 0: continue
                hi_w = (h - max(o, cl)) / rng
                future = fut_ohlc[idx + 1:]

                def _fire(sname, side, sl_px, rmult):
                    if sname in taken: return
                    rp = abs(sl_px - cl) / cl if cl > 0 else 0.0
                    if not (0.003 <= rp <= 0.035): return
                    dist = max(rmult * abs(sl_px - cl), cl * 0.005)
                    tgt = (cl - dist) if side == "SHORT" else (cl + dist)
                    taken.add(sname)
                    out[sname][split_k].append(sim_nobe(future, side, cl, sl_px, tgt))

                # SMC1: Bearish BOS (< 20-bar low) + < VWAP + PD_RVOL >= 2.0
                if sw_lo20 > 0 and cl < sw_lo20 and o >= sw_lo20 and vw > 0 and cl < vw and pd_vr >= 2.0:
                    _fire("SMC1_BOS_Bear_SHORT", "SHORT", h + 0.5 * atr, 1.5)

                # SMC2: Bearish CHoCH (after making HH in last 10 bars vs prior 10, breaks below 20-bar low)
                if prev_hi10 > prev_hi20 > 0 and sw_lo20 > 0 and cl < sw_lo20 and vw > 0 and cl < vw and d5 <= -10.0:
                    _fire("SMC2_CHoCH_Bear_SHORT", "SHORT", h + 0.5 * atr, 1.5)

                # SMC3: Bearish Order Block retest + red rejection + < VWAP
                if last_bear_ob is not None:
                    ob_lo, ob_hi = last_bear_ob
                    if h >= ob_lo and cl <= ob_hi and cl < o and vw > 0 and cl < vw and pd_vr >= 2.0:
                        _fire("SMC3_OrderBlock_Bear_SHORT", "SHORT", ob_hi + 0.3 * atr, 1.5)

                # SMC4: Bearish FVG fill + red rejection + < VWAP + 5mD <= -10%
                if last_bear_fvg is not None:
                    f_lo, f_hi = last_bear_fvg
                    if h >= f_lo and cl <= f_hi and cl < o and vw > 0 and cl < vw and d5 <= -10.0:
                        _fire("SMC4_FVG_Bear_Fill_SHORT", "SHORT", f_hi + 0.3 * atr, 1.5)

                # SMC5: A+ Liquidity Sweep + CVD < 0 + < VWAP + 5mD <= -10% (1.5R)
                if pdh > 0 and (orb_hi <= 0 or orb_hi < pdh) and h > pdh and cl < pdh and (h - pdh) >= 0.15 * atr:
                    if hi_w >= 0.70 and vr >= req_vr and pd_vr >= 2.0 and cvd_sess < 0 and vw > 0 and cl < vw and d5 <= -10.0:
                        _fire("SMC5_Sweep_PDH_CVD_Neg_1.5R", "SHORT", h + 0.5 * atr, 1.5)

                # SMC6: Bullish BOS (> 20-bar high) + > VWAP + PD_RVOL >= 2.0
                if sw_hi20 > 0 and cl > sw_hi20 and o <= sw_hi20 and vw > 0 and cl > vw and pd_vr >= 2.0:
                    _fire("SMC6_BOS_Bull_LONG", "LONG", l - 0.5 * atr, 1.5)

            pdh = max(x[2] for x in bars)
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
        "tp": round(tp_n / n * 100.0, 1),
        "sl": round(sl_n / n * 100.0, 1),
        "eod": round(eod_n / n * 100.0, 1),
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
    print(f"Running full SMC backtest across {len(items)} symbols (340 sessions)...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'SMC Strategy':<28} {'N':>5} {'/d':>4} | {'TP':>12} | {'SL':>12} | {'EOD':>12} | {'WR%':>5} | {'PF':>5} {'IS':>5} {'OOS':>5} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<28} {am['n']:>5} {am['n']/340:>4.1f} | {am['tp_n']:>4} ({am['tp']:>4.1f}%) | {am['sl_n']:>4} ({am['sl']:>4.1f}%) | {am['eod_n']:>4} ({am['eod']:>4.1f}%) | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {im['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
