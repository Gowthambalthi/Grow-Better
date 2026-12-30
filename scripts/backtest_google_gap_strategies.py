"""Test 6 popular Google/quant Gap-Up & Gap-Down filtered strategies:
  1. G1_GapAndGo_ORB15_EMA20_LONG   (Gap +1..4%, >20EMA, PD_RVOL>=2, break ORB15 High)
  2. G2_GapPullback_VWAP_LONG       (Gap +1..3.5%, open>PDH, dip to VWAP dry vol, green bounce)
  3. G3_SmallGapFill_RSI65_SHORT    (Gap +0.5..1.5%, RSI>=65, fail ORB High -> prior close)
  4. G4_GapUp_5m_Green_EMA20_LONG   (Gap +1.5..4%, 5m green >VWAP & >20EMA, PD_RVOL>=2)
  5. G5_GapDown_Reclaim_LONG        (Gap -2.5..-6%, 15m green reclaim >VWAP)
  6. G6_SmallGapDown_RSI35_LONG     (Gap -0.5..-2%, RSI<=35 -> prior close)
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
OUT_PATH = ROOT / "data" / "backtest_google_gap_strategies.json"
MIS_COST = 0.0006

STRATS = (
    "G1_GapAndGo_ORB15_EMA20_LONG",
    "G2_GapPullback_VWAP_LONG",
    "G3_SmallGapFill_RSI65_SHORT",
    "G4_GapUp_5m_Green_EMA20_LONG",
    "G5_GapDown_Reclaim_LONG",
    "G6_SmallGapDown_RSI35_LONG",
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


def rsi14(closes: List[float]) -> float:
    if len(closes) < 15:
        return 50.0
    diffs = np.diff(closes[-15:])
    up = float(np.mean(np.where(diffs > 0, diffs, 0.0)))
    dn = float(np.mean(np.where(diffs < 0, -diffs, 0.0)))
    if dn <= 0:
        return 100.0
    return 100.0 - (100.0 / (1.0 + up / dn))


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

        b15, b5 = {}, {}
        for c in candles:
            ts = str(c[0])
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"): continue
            hh, mm = int(tm[:2]), int(tm[3:5])
            m0 = hh * 60 + mm
            o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5] or 0.0)
            for bmap, step in ((b15, 15), (b5, 5)):
                bk = m0 - ((m0 - 555) % step)
                key = (d, bk)
                st = bmap.get(key)
                if st is None:
                    bmap[key] = [d, f"{bk // 60:02d}:{bk % 60:02d}", o, h, l, cl, v]
                else:
                    if h > st[3]: st[3] = h
                    if l < st[4]: st[4] = l
                    st[5] = cl; st[6] += v

        by_day15, by_day5 = {}, {}
        for key in sorted(b15.keys()):
            d, t, o, h, l, cl, v = b15[key]
            by_day15.setdefault(d, []).append((t, o, h, l, cl, v))
        for key in sorted(b5.keys()):
            d, t, o, h, l, cl, v = b5[key]
            by_day5.setdefault(d, []).append((t, o, h, l, cl, v))

        prev_close = 0.0
        pdh = 0.0
        prev_day_avg_v = 0.0
        closes_15 = []
        vol_hist = []
        ema20 = 0.0
        k20 = 2.0 / 21.0

        for d in sorted(by_day15.keys()):
            bars = by_day15[d]
            if len(bars) < 6 or bars[0][0] != "09:15":
                if bars:
                    prev_close = bars[-1][4]
                    pdh = max(x[2] for x in bars)
                continue
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            o0, h0, l0, c0, v0 = bars[0][1:]
            gap = ((o0 - prev_close) / prev_close) if prev_close > 0 else 0.0
            cpv = cv = 0.0

            # G4: 5m green continuation (first 5m bar)
            bars5 = by_day5.get(d) or []
            if prev_close > 0 and bars5 and bars5[0][0] == "09:15" and len(bars5) >= 3:
                _, o5, h5, l5, c5, v5 = bars5[0]
                vw5 = (h5 + l5 + c5) / 3.0
                pd_vr5 = (v5 / (prev_day_avg_v / 3.0)) if prev_day_avg_v > 0 else 0.0
                if 0.015 <= gap <= 0.040 and c5 > o5 and c5 > vw5 and ema20 > 0 and c5 > ema20 and pd_vr5 >= 2.0:
                    sl = l5 * 0.998
                    if 0.004 <= (c5 - sl) / c5 <= 0.035:
                        fut5 = [(b[0], b[1], b[2], b[3], b[4]) for b in bars5[1:]]
                        out["G4_GapUp_5m_Green_EMA20_LONG"][split_k].append(sim_nobe(fut5, "LONG", c5, sl, c5 + 2.0 * (c5 - sl)))

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v = b
                cpv += ((h + l + cl) / 3.0) * v; cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                prev_ema20 = ema20
                ema20 = cl if ema20 == 0.0 else (cl * k20 + ema20 * (1.0 - k20))
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                cur_rsi = rsi14(closes_15 + [cl])
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                closes_15.append(cl); vol_hist.append(v)

                if idx + 1 >= len(bars) or prev_close <= 0: continue
                future = fut_ohlc[idx + 1:]

                # G5: Gap-Down green reclaim > VWAP at 09:30
                if idx == 0 and -0.060 <= gap <= -0.025 and cl > o and cl > vw:
                    sl = l * 0.997
                    if 0.004 <= (cl - sl) / cl <= 0.035:
                        out["G5_GapDown_Reclaim_LONG"][split_k].append(sim_nobe(future, "LONG", cl, sl, cl + 1.5 * (cl - sl)))

                if not ("09:30" <= t <= "11:00"): continue

                # G1: Gap & Go ORB15 break + rising EMA20 + PD_RVOL >= 2.0x
                if "G1" not in taken and 0.010 <= gap <= 0.040 and cl > h0 and o <= h0 and ema20 > prev_ema20 and cl > ema20 and pd_vr >= 2.0:
                    sl = max(l, h0 * 0.995)
                    if 0.004 <= (cl - sl) / cl <= 0.030:
                        taken.add("G1")
                        out["G1_GapAndGo_ORB15_EMA20_LONG"][split_k].append(sim_nobe(future, "LONG", cl, sl, cl + 1.5 * (cl - sl)))

                # G2: Gap pullback to VWAP with drying vol + green bounce
                if "G2" not in taken and 0.010 <= gap <= 0.035 and o0 > pdh > 0 and vw > 0 and l <= vw * 1.002 and cl > vw and cl > o and v20 > 0 and v < v20:
                    sl = l * 0.997
                    if 0.004 <= (cl - sl) / cl <= 0.030:
                        taken.add("G2")
                        out["G2_GapPullback_VWAP_LONG"][split_k].append(sim_nobe(future, "LONG", cl, sl, cl + 1.5 * (cl - sl)))

                # G3: Small Gap Fill SHORT (RSI >= 65, fail ORB High -> prior close)
                if "G3" not in taken and 0.005 <= gap <= 0.015 and cur_rsi >= 65.0 and h > h0 and cl < h0 and prev_close < cl:
                    sl = h * 1.003
                    if 0.003 <= (sl - cl) / cl <= 0.030:
                        taken.add("G3")
                        out["G3_SmallGapFill_RSI65_SHORT"][split_k].append(sim_nobe(future, "SHORT", cl, sl, prev_close))

                # G6: Small Gap Down Fill LONG (RSI <= 35, reclaim ORB Low -> prior close)
                if "G6" not in taken and -0.020 <= gap <= -0.005 and cur_rsi <= 35.0 and l < l0 and cl > l0 and prev_close > cl:
                    sl = l * 0.997
                    if 0.003 <= (cl - sl) / cl <= 0.030:
                        taken.add("G6")
                        out["G6_SmallGapDown_RSI35_LONG"][split_k].append(sim_nobe(future, "LONG", cl, sl, prev_close))

            prev_close = bars[-1][4]
            pdh = max(x[2] for x in bars)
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
    print(f"Testing 6 Google/quant Gap-Up & Gap-Down strategies across {len(items)} symbols...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'Strategy':<32} {'N':>5} {'/d':>4} | {'TP%':>4} {'SL%':>4} {'EOD%':>4} | {'WR%':>5} | {'PF':>5} {'IS':>5} {'OOS':>5} | {'Avg%':>6}")
    for k in STRATS:
        am = summarize(merged[k]["IS"] + merged[k]["OOS"])
        im = summarize(merged[k]["IS"])
        om = summarize(merged[k]["OOS"])
        res[k] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{k:<32} {am['n']:>5} {am['n']/340:>4.1f} | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['eod']:>4.1f} | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {im['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
