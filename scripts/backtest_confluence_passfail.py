"""Strict PASS/FAIL Multi-Strategy Intraday Confluence Backtester.

Goal gates (user spec):
  - TP%  >= 40.0%
  - SL%  <= 15.0%
  - WR%  >= 65.0% (overall net > 0 after 0.06% MIS round-trip cost)
  - OOS PF > 1.0 (60/40 chronological split: 2026-03-15)

Tests multi-signal confluence combinations (2, 3, 4, 5+ signals firing simultaneously
on the same stock & 15m bar) across 995 NSE stocks / 340 sessions (data/ohlcv_1m_full).
NO BE (pure SL / TP / EOD).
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
OUT_PATH = ROOT / "data" / "backtest_confluence_passfail.json"
MIS_COST = 0.0006

R_MULTS = (0.75, 1.0, 1.25, 1.5)
COMBOS = [
    ("C1_PDH_Only", 1),
    ("C2_PDH+BelowVWAP", 2),
    ("C3_PDH+BelowVWAP+5mD10", 3),
    ("C4_PDH+BelowVWAP+5mD10+PDRVOL2", 4),
    ("C5_PDH+Red+BelowVWAP+5mD10+PDRVOL2", 5),
    ("C6_PDH+EMA50dn+BelowVWAP+5mD10+PDRVOL2", 5),
    ("C7_PDH+H3+BelowVWAP+5mD10+PDRVOL2", 5),
    ("C8_PDH+Red+EMA50dn+BelowVWAP+5mD20+PDRVOL2", 6),
    ("C9_H3+EQH3_OR_H20+BelowVWAP+5mD10+PDRVOL2", 4),
    ("C10_SCORE>=4_of_6", 4),
    ("C11_SCORE>=5_of_6", 5),
    ("C12_SCORE==6_of_6", 6),
]


def find_eq_unbroken(vals: List[float], tol: float = 0.003) -> float:
    pos = [x for x in vals if x > 0]
    if len(pos) < 2:
        return 0.0
    wm = max(pos)
    grp = [x for x in pos if (wm - x) / wm <= tol]
    return wm if len(grp) >= 2 else 0.0


def sim_nobe(future, ep: float, sl: float, tgt: float) -> Tuple[float, str]:
    ex_px = future[-1][4]
    reason = "EOD"
    for _, _, fh, fl, _ in future:
        if fh >= sl:
            ex_px = sl
            reason = "SL"
            break
        if fl <= tgt:
            ex_px = tgt
            reason = "TP"
            break
    raw = (ep - ex_px) / ep
    return raw - MIS_COST, reason


def _proc_chunk(args):
    chunk, split_date = args
    keys = [f"{name}_{r:.2f}R" for name, _ in COMBOS for r in R_MULTS]
    out = {k: {"IS": [], "OOS": []} for k in keys}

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

        by_day = {}
        buckets = {}
        for c in candles:
            ts = str(c[0])
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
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
                st[5] = cl
                st[6] += v
                if off >= 10:
                    st[7] += sd; st[8] += v

        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5 = buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            by_day.setdefault(d, []).append((t, o, h, l, cl, v, d5))

        req_vr = 1.5 if is_fno else 2.0
        vol_hist, tr_hist, day_highs = [], [], []
        prev_day_avg_v = 0.0
        prev_close = None
        prior_red = False
        ema50 = 0.0
        k50 = 2.0 / 51.0

        for d in sorted(by_day.keys()):
            bars = by_day[d]
            if len(bars) < 5:
                continue
            pdh = day_highs[-1] if day_highs else 0.0
            h3 = max(day_highs[-3:]) if len(day_highs) >= 3 else 0.0
            h20 = max(day_highs[-20:]) if len(day_highs) >= 20 else 0.0
            eq3 = find_eq_unbroken(day_highs[-3:], 0.003) if len(day_highs) >= 3 else 0.0
            orb_hi = bars[0][2] if bars[0][0] == "09:15" else 0.0
            split_k = "IS" if d < split_date else "OOS"
            taken = set()
            fut_ohlc = [(b[0], b[1], b[2], b[3], b[4]) for b in bars]
            cpv, cv = 0.0, 0.0

            for idx, b in enumerate(bars):
                t, o, h, l, cl, v, d5 = b
                cpv += ((h + l + cl) / 3.0) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                ema50 = cl if ema50 == 0.0 else (cl * k50 + ema50 * (1.0 - k50))
                tr = (h - l) if prev_close is None else max(h - l, abs(h - prev_close), abs(l - prev_close))
                atr = float(np.mean(tr_hist[-14:])) if len(tr_hist) >= 14 else 0.0
                v20 = float(np.mean(vol_hist[-20:])) if len(vol_hist) >= 20 else 0.0
                pd_vr = (v / prev_day_avg_v) if prev_day_avg_v > 0 else 0.0
                tr_hist.append(tr); vol_hist.append(v); prev_close = cl

                if idx + 1 >= len(bars) or atr <= 0 or v20 <= 0 or not ("09:30" <= t <= "14:45"):
                    continue
                vr = v / v20
                rng = h - l
                if rng <= 0 or vr < req_vr:
                    continue
                hi_w = (h - max(o, cl)) / rng
                if hi_w < 0.70:
                    continue
                if pdh <= 0 or h <= pdh or cl >= pdh or (h - pdh) < 0.15 * atr:
                    continue
                if orb_hi > 0 and orb_hi >= pdh:
                    continue

                f_vwap = (vw > 0 and cl < vw)
                f_d10 = (d5 <= -10.0)
                f_d20 = (d5 <= -20.0)
                f_pdr = (pd_vr >= 2.0)
                f_red = prior_red
                f_ema = (cl < ema50)
                f_h3 = (h3 > 0 and h > h3 and cl < h3)
                f_multi = ((eq3 > 0 and h > eq3 and cl < eq3) or (h20 > 0 and h > h20 and cl < h20))
                # 6-factor confluence score: Red + BelowVWAP + BelowEMA50 + 5mD10 + PDRVOL2 + H3
                score = int(f_red) + int(f_vwap) + int(f_ema) + int(f_d10) + int(f_pdr) + int(f_h3)

                active = {
                    "C1_PDH_Only": True,
                    "C2_PDH+BelowVWAP": f_vwap,
                    "C3_PDH+BelowVWAP+5mD10": f_vwap and f_d10,
                    "C4_PDH+BelowVWAP+5mD10+PDRVOL2": f_vwap and f_d10 and f_pdr,
                    "C5_PDH+Red+BelowVWAP+5mD10+PDRVOL2": f_red and f_vwap and f_d10 and f_pdr,
                    "C6_PDH+EMA50dn+BelowVWAP+5mD10+PDRVOL2": f_ema and f_vwap and f_d10 and f_pdr,
                    "C7_PDH+H3+BelowVWAP+5mD10+PDRVOL2": f_h3 and f_vwap and f_d10 and f_pdr,
                    "C8_PDH+Red+EMA50dn+BelowVWAP+5mD20+PDRVOL2": f_red and f_ema and f_vwap and f_d20 and f_pdr,
                    "C9_H3+EQH3_OR_H20+BelowVWAP+5mD10+PDRVOL2": f_multi and f_vwap and f_d10 and f_pdr,
                    "C10_SCORE>=4_of_6": score >= 4,
                    "C11_SCORE>=5_of_6": score >= 5,
                    "C12_SCORE==6_of_6": score == 6,
                }
                sl = h + 0.5 * atr
                rp = (sl - cl) / cl if cl > 0 else 0.0
                if not (0.003 <= rp <= 0.035):
                    continue
                future = fut_ohlc[idx + 1:]
                for cname, _ in COMBOS:
                    if not active[cname]:
                        continue
                    for rm in R_MULTS:
                        k = f"{cname}_{rm:.2f}R"
                        if k in taken:
                            continue
                        dist = max(rm * (sl - cl), cl * 0.005)
                        tgt = cl - dist
                        taken.add(k)
                        out[k][split_k].append(sim_nobe(future, cl, sl, tgt))

            day_highs.append(max(x[2] for x in bars))
            bars_pre315 = [x[5] for x in bars if x[0] < "15:15"]
            if bars_pre315:
                prev_day_avg_v = float(np.mean(bars_pre315))
            prior_red = bars[-1][4] < bars[0][1]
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
        "n": n,
        "wr": round(wins / n * 100.0, 1),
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
    print(f"Testing 12 multi-strategy confluence combos x 4 targets across {len(items)} symbols...", flush=True)

    merged = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    res = {}
    ranked = []
    for cname, _ in COMBOS:
        for rm in R_MULTS:
            k = f"{cname}_{rm:.2f}R"
            am = summarize(merged[k]["IS"] + merged[k]["OOS"])
            im = summarize(merged[k]["IS"])
            om = summarize(merged[k]["OOS"])
            strict_pass = (am["tp"] >= 40.0 and am["sl"] <= 15.0 and am["wr"] >= 65.0 and om["pf"] > 1.0)
            res[k] = {"ALL": am, "IS": im, "OOS": om, "strict_pass": strict_pass}
            ranked.append((strict_pass, am["wr"], am["pf"], om["pf"], k, am, om))

    # Show best target (1.00R & 0.75R) for each combo cleanly
    print(f"\n{'Combo (1.00R / 0.75R)':<48} {'N':>4} | {'TP%':>5} {'SL%':>5} {'EOD%':>5} | {'WR%':>5} | {'PF':>5} {'OOS':>5} | {'Avg%':>6} | PASS?")
    for cname, _ in COMBOS:
        for rm in (0.75, 1.00, 1.50):
            k = f"{cname}_{rm:.2f}R"
            am, om = res[k]["ALL"], res[k]["OOS"]
            if am["n"] == 0:
                continue
            tag = "PASS" if res[k]["strict_pass"] else "FAIL"
            print(f"{k:<48} {am['n']:>4} | {am['tp']:>4.1f}% {am['sl']:>4.1f}% {am['eod']:>4.1f}% | {am['wr']:>4.1f}% | {am['pf']:>5.2f} {om['pf']:>5.2f} | {am['avg_net']:>+5.3f}% | {tag}")
        print("-" * 112)

    OUT_PATH.write_text(json.dumps(res, indent=2), encoding="utf-8")
    print(f"Saved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
