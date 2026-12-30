"""Fix OF1 (VAH Rejection -> Target = Prior-Day POC) by enforcing minimum R:R
and minimum % distance to POC across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full).
Also compares fixed R:R vs targeting VAL (bottom of Value Area) instead of POC!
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
OUT_PATH = ROOT / "data" / "backtest_of1_vah_poc_fix.json"
MIS_COST = 0.0006

CONFIGS = [
    ("OF1_BASE_ANY_POC", 0.0, 0.0, "POC", False),
    ("OF1_DIST>=0.5%", 0.0, 0.005, "POC", False),
    ("OF1_DIST>=0.8%", 0.0, 0.008, "POC", False),
    ("OF1_DIST>=1.0%", 0.0, 0.010, "POC", False),
    ("OF1_RR>=0.8", 0.8, 0.0, "POC", False),
    ("OF1_RR>=1.0", 1.0, 0.0, "POC", False),
    ("OF1_RR>=1.25", 1.25, 0.0, "POC", False),
    ("OF1_RR>=1.5", 1.5, 0.0, "POC", False),
    ("OF1_RR>=1.0+BELOW_VWAP", 1.0, 0.0, "POC", True),
    ("OF1_RR>=1.0+DIST>=0.8%", 1.0, 0.008, "POC", False),
    ("OF1_TGT_VAL_RR>=1.0", 1.0, 0.0, "VAL", False),
    ("OF1_TGT_VAL_RR>=1.0+<VWAP", 1.0, 0.0, "VAL", True),
]


def compute_volume_profile(bars_1m, bins: int = 24):
    lo = min(b[2] for b in bars_1m)
    hi = max(b[1] for b in bars_1m)
    if hi <= lo or not bars_1m:
        return 0.0, 0.0, 0.0
    step = (hi - lo) / bins
    hist = np.zeros(bins, dtype=float)
    for o, h, l, cl, v in bars_1m:
        if v <= 0: continue
        tp = (h + l + cl) / 3.0
        idx = max(0, min(bins - 1, int((tp - lo) / step)))
        hist[idx] += v
    tot = float(hist.sum())
    if tot <= 0: return 0.0, 0.0, 0.0
    poc_i = int(np.argmax(hist))
    poc = lo + (poc_i + 0.5) * step
    acc = hist[poc_i]
    l_i = r_i = poc_i
    while acc < 0.70 * tot and (l_i > 0 or r_i < bins - 1):
        lv = hist[l_i - 1] if l_i > 0 else -1.0
        rv = hist[r_i + 1] if r_i < bins - 1 else -1.0
        if rv >= lv and r_i < bins - 1: r_i += 1; acc += hist[r_i]
        elif l_i > 0: l_i -= 1; acc += hist[l_i]
        else: break
    return poc, lo + (r_i + 1) * step, lo + l_i * step


def sim_nobe(future, ep: float, sl: float, tgt: float):
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if fh >= sl: ex_px = sl; reason = "SL"; break
        if fl <= tgt: ex_px = tgt; reason = "TP"; break
    return ((ep - ex_px) / ep) - MIS_COST, reason


def _proc_chunk(args):
    chunk, split_date = args
    out = {c[0]: {"IS": [], "OOS": []} for c in CONFIGS}
    for sym, is_fno in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists(): continue
        try:
            candles = (orjson.loads(fp.read_bytes()).get("candles")) or []
        except Exception: continue
        if len(candles) < 500: continue

        day_1m, buckets = {}, {}
        for c in candles:
            ts = str(c[0])
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"): continue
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

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist = [], []
        prev_day_avg_v = 0.0
        prev_close = None
        p_poc = p_vah = p_val = 0.0

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5: continue
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv = cv = 0.0

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, d5 = b
                cpv += ((h + l + cl) / 3.0) * v; cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                tr_hist.append(tr); vol_hist.append(v); prev_close = cl

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"): continue
                if p_vah <= 0 or p_poc <= 0 or d5 > -10.0 or pd_vr < 2.0: continue
                rng = h - l
                if rng <= 0 or (v / v20) < req_vr: continue
                if h <= p_vah or cl >= p_vah or (h - max(o, cl)) / rng < 0.50: continue

                sl = h + 0.5 * atr
                risk = sl - cl
                rp = risk / cl if cl > 0 else 0.0
                if not (0.003 <= rp <= 0.035) or risk <= 0: continue
                future = fut_ohlc[idx + 1:]

                for cname, min_rr, min_dist_pct, tgt_kind, req_vwap in CONFIGS:
                    if cname in taken: continue
                    if req_vwap and not (vw > 0 and cl < vw): continue
                    tgt = p_poc if tgt_kind == "POC" else p_val
                    if tgt <= 0 or tgt >= cl: continue
                    reward = cl - tgt
                    if reward / cl < min_dist_pct: continue
                    if reward / risk < min_rr: continue
                    taken.add(cname)
                    out[cname][split_k].append(sim_nobe(future, cl, sl, tgt))

            p_poc, p_vah, p_val = compute_volume_profile(day_1m.get(d, []))
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315: prev_day_avg_v = float(np.mean(bars_pre315))
    return out


def summarize(rows):
    n = len(rows)
    if n == 0:
        return {"n": 0, "wr": 0.0, "tp": 0.0, "sl": 0.0, "eod": 0.0, "pf": 0.0, "avg_w": 0.0, "avg_l": 0.0, "avg_net": 0.0}
    rets = [x[0] for x in rows]
    rs = [x[1] for x in rows]
    wins = [r for r in rets if r > 0]
    losses = [r for r in rets if r <= 0]
    gw = sum(wins); gl = abs(sum(losses))
    return {
        "n": n, "wr": round(len(wins) / n * 100.0, 1),
        "tp": round(rs.count("TP") / n * 100.0, 1),
        "sl": round(rs.count("SL") / n * 100.0, 1),
        "eod": round(rs.count("EOD") / n * 100.0, 1),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "avg_w": round(float(np.mean(wins) * 100.0), 2) if wins else 0.0,
        "avg_l": round(float(np.mean(losses) * 100.0), 2) if losses else 0.0,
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
    print(f"Testing OF1 VAH->POC R:R & Distance fixes across {len(items)} symbols...", flush=True)
    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, "2026-03-15") for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"]); slot["OOS"].extend(v["OOS"])
    res = {}
    print(f"\n{'Config':<28} {'N':>4} | {'TP%':>4} {'SL%':>4} {'EOD%':>4} | {'WR%':>5} | {'AvgW':>6} {'AvgL':>6} | {'PF':>5} {'OOS':>5} | {'Avg%':>6}")
    for cname, *_ in CONFIGS:
        am = summarize(merged[cname]["IS"] + merged[cname]["OOS"])
        im = summarize(merged[cname]["IS"])
        om = summarize(merged[cname]["OOS"])
        res[cname] = {"ALL": am, "IS": im, "OOS": om}
        print(f"{cname:<28} {am['n']:>4} | {am['tp']:>4.1f} {am['sl']:>4.1f} {am['eod']:>4.1f} | {am['wr']:>4.1f}% | {am['avg_w']:>+5.2f}% {am['avg_l']:>+5.2f}% | {am['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}%")
    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
