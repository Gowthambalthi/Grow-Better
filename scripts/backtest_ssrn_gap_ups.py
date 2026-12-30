"""SSRN Gap-Up Strategies Backtest (Lou-Polk-Skouras JFE, Baniya SSRN 4834097,
Bhandari-Chakravorty SSRN 3342508, Directional Disagreement).

Tests 6 SSRN-backed intraday Gap-Up strategies (both FADE SHORT and CONT LONG)
across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full), 0.06% MIS cost,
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
OUT_PATH = ROOT / "data" / "backtest_ssrn_gap_ups.json"
MIS_COST = 0.0006

STRATS = (
    "GAP1_LargeGapUp_0930Red_SHORT_EOD",
    "GAP2_Disagree_PrevRed_GapUp_SHORT_EOD",
    "GAP3_GapUp_0930Red_VWAP_SHORT_15R",
    "GAP4_GapUp_Vol2_Green_LONG_15R",
    "GAP5_GapUp_0930_BelowVWAP_5mD10_SHORT_1R",
    "GAP6_GapUp_FNO_Fade_0930_SHORT_EOD",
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
                st[5] = cl; st[6] += v
                if off >= 10: st[7] += sd; st[8] += v

        by_day = {}
        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5 = buckets[key]
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, (sd5 / v5 * 100.0) if v5 > 0 else 0.0))

        prev_close = 0.0
        prev_day_avg_v = 0.0
        prior_red = False

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 6 or bars[0][0] != "09:15":
                if bars:
                    prev_close = bars[-1][4]
                    prior_red = bars[-1][4] < bars[0][1]
                    b315 = [x[5] for x in bars if x[0] < "15:15"]
                    if b315: prev_day_avg_v = float(np.mean(b315))
                continue

            if prev_close > 0:
                o0, h0, l0, c0, v0, d5_0 = bars[0][1:]
                gap = (o0 - prev_close) / prev_close
                pd_vr = (v0 / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                # Intraday VWAP after bar 0 (09:15-09:30)
                vw0 = (h0 + l0 + c0) / 3.0
                fut = [(b[0], b[1], b[2], b[3], b[4]) for b in bars[1:]]
                split_k = "IS" if d < split_date else "OOS"
                ep = c0

                if 0.025 <= gap <= 0.080 and c0 < o0:
                    out["GAP1_LargeGapUp_0930Red_SHORT_EOD"][split_k].append(sim_nobe(fut, "SHORT", ep, ep * 1.025, 0.0))
                if prior_red and 0.015 <= gap <= 0.070 and c0 < o0:
                    out["GAP2_Disagree_PrevRed_GapUp_SHORT_EOD"][split_k].append(sim_nobe(fut, "SHORT", ep, ep * 1.025, 0.0))
                if 0.015 <= gap <= 0.060 and c0 < o0 and c0 < vw0:
                    sl = h0 * 1.002
                    if 0.004 <= (sl - ep) / ep <= 0.035:
                        out["GAP3_GapUp_0930Red_VWAP_SHORT_15R"][split_k].append(sim_nobe(fut, "SHORT", ep, sl, ep - 1.5 * (sl - ep)))
                if 0.015 <= gap <= 0.050 and c0 > o0 and pd_vr >= 2.0 and c0 > vw0:
                    sl = l0 * 0.998
                    if 0.004 <= (ep - sl) / ep <= 0.035:
                        out["GAP4_GapUp_Vol2_Green_LONG_15R"][split_k].append(sim_nobe(fut, "LONG", ep, sl, ep + 1.5 * (ep - sl)))
                if 0.015 <= gap <= 0.060 and c0 < vw0 and d5_0 <= -10.0 and pd_vr >= 2.0:
                    sl = h0 * 1.002
                    if 0.004 <= (sl - ep) / ep <= 0.035:
                        out["GAP5_GapUp_0930_BelowVWAP_5mD10_SHORT_1R"][split_k].append(sim_nobe(fut, "SHORT", ep, sl, ep - 1.0 * (sl - ep)))
                if is_fno and 0.020 <= gap <= 0.080 and c0 < o0:
                    out["GAP6_GapUp_FNO_Fade_0930_SHORT_EOD"][split_k].append(sim_nobe(fut, "SHORT", ep, ep * 1.020, 0.0))

            prev_close = bars[-1][4]
            prior_red = bars[-1][4] < bars[0][1]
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
    print(f"Testing 6 SSRN Gap-Up strategies across {len(items)} symbols...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'Strategy':<42} {'N':>5} {'/d':>4} | {'TP%':>4} {'SL%':>4} {'EOD%':>4} | {'WR%':>5} | {'PF':>5} {'IS':>5} {'OOS':>5} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<42} {am['n']:>5} {am['n']/340:>4.1f} | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['eod']:>4.1f} | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {im['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
