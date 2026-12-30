"""Expanded 340-session (2025-05-28 -> 2026-10-05) SSRN backtest using data/ohlcv_1m_full.

Resamples exact 1m candles -> 15m bars with EXACT 1m-sourced:
- prev_15m_delta: volume-weighted signed delta of previous 15m bar
- last_5m_delta:  volume-weighted signed delta of last 5 minutes of the sweep bar

Parallel ProcessPoolExecutor across all 1,006 NSE stocks.
60% IS / 40% OOS, 0.06% MIS round-trip friction, +1.0R auto break-even.
Target: N >= 300 trades total (PASS vs INSUFFICIENT_SAMPLE).
"""

import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_expanded_300trades.json"
MIS_COST = 0.0006
MIN_TRADES_PASS = 300


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / d
    return [round(max(0.0, (c - m) * 100), 1), round(min(100.0, (c + m) * 100), 1)]


def exp_ci(r_vals: List[float], z: float = 1.96) -> List[float]:
    n = len(r_vals)
    if n < 2:
        return [0.0, 0.0]
    arr = np.array(r_vals, dtype=float)
    mu = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return [round(mu - z * se, 3), round(mu + z * se, 3)]


def find_eq(vals: List[float], tol: float = 0.003, pick_max: bool = True) -> float:
    if len(vals) < 2:
        return 0.0
    last = vals[-1]
    best = 0.0
    for v in vals[:-1]:
        if v > 0 and last > 0 and abs(last - v) / max(last, v) <= tol:
            cand = max(last, v) if pick_max else min(last, v)
            if best == 0.0 or (cand > best if pick_max else cand < best):
                best = cand
    return best


def sim_be(future: List[Tuple[str, float, float, float, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float) -> Tuple[float, float]:
    risk = max(abs(sl - ep), 1e-6)
    be_trig = (ep - risk) if side == "SHORT" else (ep + risk)
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _, _, _ in future:
        if side == "SHORT":
            if fh >= cur_sl:
                ex_px = cur_sl
                break
            if fl <= tgt:
                ex_px = tgt
                break
            if not hit_be and fl <= be_trig:
                hit_be = True
                cur_sl = ep
        else:
            if fl <= cur_sl:
                ex_px = cur_sl
                break
            if fh >= tgt:
                ex_px = tgt
                break
            if not hit_be and fh >= be_trig:
                hit_be = True
                cur_sl = ep
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net = raw - MIS_COST
    return net, (net * ep) / risk


def _proc_chunk(args: Tuple[List[Tuple[str, bool]], str]) -> Dict[str, Dict[str, List[Tuple[float, float]]]]:
    chunk, split_date = args
    names = [
        "EQL_30D_LONG_DeltaFlip",
        "EQL_60D_LONG_DeltaFlip",
        "EQL_30D_LONG_d5ge10",
        "EQL_60D_LONG_Pierce025",
        "EQH_2D_SL075_P025",
        "V1_20D_SL10_Pierce025",
        "S2_10D_VWAP_Pierce025",
        "V3_PDH_DeltaFlip_P025",
        "V2b_PDH_Red_P025",
        "V5_PDH_P015",
        "V9_3D_P025",
    ]
    res: Dict[str, Dict[str, List[Tuple[float, float]]]] = {k: {"IS": [], "OOS": []} for k in names}

    for sym, is_fno in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue

        # Aggregate 1m -> 15m with exact 15m delta & last-5m delta
        days: Dict[str, Dict[str, List[float]]] = {}
        # slot: [o, h, l, c, v, bv_all, sv_all, bv_last5, sv_last5]
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            hhmm = ts[11:16]
            if hhmm < "09:15" or hhmm > "15:29":
                continue
            d = ts[:10]
            hh = int(hhmm[:2])
            mm = int(hhmm[3:5])
            m_off = mm % 15
            k15 = f"{hh:02d}:{mm - m_off:02d}"
            bo, bh, bl, bc, bv = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)
            is_buy = bc >= bo
            dd = days.setdefault(d, {})
            cur = dd.get(k15)
            if cur is None:
                cur = [bo, bh, bl, bc, bv, bv if is_buy else 0.0, 0.0 if is_buy else bv, 0.0, 0.0]
                dd[k15] = cur
            else:
                if bh > cur[1]:
                    cur[1] = bh
                if bl < cur[2]:
                    cur[2] = bl
                cur[3] = bc
                cur[4] += bv
                if is_buy:
                    cur[5] += bv
                else:
                    cur[6] += bv
            if m_off >= 10:
                if is_buy:
                    cur[7] += bv
                else:
                    cur[8] += bv

        if len(days) < 25:
            continue

        req_vr = 1.5 if is_fno else 2.0
        s_days = sorted(days.keys())
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        day_l: List[float] = []
        day_o: List[float] = []
        day_c: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dd = days[d]
            keys = sorted(dd.keys())
            cum_pv = cum_v = 0.0
            dbars: List[Tuple[str, float, float, float, float, float, float, float, float]] = []
            for k in keys:
                o, h, l, c, v, bva, sva, bv5, sv5 = dd[k]
                cum_pv += ((h + l + c) / 3.0) * v
                cum_v += v
                vw = (cum_pv / cum_v) if cum_v > 0 else c
                d_all = (100.0 * (bva - sva) / (bva + sva)) if (bva + sva) > 0 else 0.0
                d_5 = (100.0 * (bv5 - sv5) / (bv5 + sv5)) if (bv5 + sv5) > 0 else 0.0
                dbars.append((k, o, h, l, c, v, vw, d_all, d_5))

            dh = max(x[2] for x in dbars)
            dl = min(x[3] for x in dbars)
            do = dbars[0][1]
            dc = dbars[-1][4]
            if i < 15:
                for _, o, h, l, c, v, _, _, _ in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh); day_l.append(dl); day_o.append(do); day_c.append(dc)
                continue

            pdh = day_h[-1]
            prior_red = day_c[-1] < day_o[-1]
            h3 = max(day_h[-3:])
            h10 = max(day_h[-10:])
            h20 = max(day_h[-20:]) if len(day_h) >= 20 else h10
            eqh2 = find_eq(day_h[-2:], 0.003, True)
            eql30 = find_eq(day_l[-30:], 0.003, False) if len(day_l) >= 15 else 0.0
            eql60 = find_eq(day_l[-60:], 0.003, False) if len(day_l) >= 30 else 0.0
            day_h.append(dh); day_l.append(dl); day_o.append(do); day_c.append(dc)

            orb_hi = dbars[0][2] if dbars[0][0] == "09:15" else 0.0
            orb_lo = dbars[0][3] if dbars[0][0] == "09:15" else 0.0
            split_k = "OOS" if d >= split_date else "IS"
            taken = set()
            prev_15d = 0.0

            for j, (t, o, h, l, c, v, vw, d_all, d_5) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v); hist_tr.append(tr); prev_c = c

                p15d = prev_15d
                prev_15d = d_all
                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr <= 0 or t < "09:30" or t > "14:45":
                    continue
                if v / vol20 < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                lo_w = (min(o, c) - l) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                def _add(sname: str, side: str, sl_m: float):
                    if sname in taken:
                        return
                    sl = (h + sl_m * atr) if side == "SHORT" else (l - sl_m * atr)
                    rp = abs(sl - c) / c if c > 0 else 0.0
                    if not (0.003 <= rp <= 0.035):
                        return
                    dist = max(2.0 * abs(sl - c), c * 0.010)
                    tgt = (c - dist) if side == "SHORT" else (c + dist)
                    taken.add(sname)
                    res[sname][split_k].append(sim_be(future, side, c, sl, tgt))

                if hi_w >= 0.70:
                    if pdh > 0 and h > pdh and c < pdh:
                        if (h - pdh) >= 0.15 * atr and d_5 <= -10.0:
                            _add("V5_PDH_P015", "SHORT", 0.5)
                        if (h - pdh) >= 0.25 * atr:
                            if prior_red and d_5 <= -10.0:
                                _add("V2b_PDH_Red_P025", "SHORT", 0.5)
                            if p15d >= 20.0 and d_5 <= -15.0:
                                _add("V3_PDH_DeltaFlip_P025", "SHORT", 0.5)
                    if h3 > 0 and h > h3 and c < h3 and (h - h3) >= 0.25 * atr and d_5 <= -10.0:
                        _add("V9_3D_P025", "SHORT", 0.5)
                    if t <= "11:30":
                        if h10 > 0 and h > h10 and c < h10 and vw > 0 and c < vw and (h - h10) >= 0.25 * atr:
                            _add("S2_10D_VWAP_Pierce025", "SHORT", 0.5)
                        if h20 > 0 and (orb_hi <= 0 or orb_hi < h20) and h > h20 and c < h20 and (h - h20) >= 0.25 * atr and d_5 <= -10.0:
                            _add("V1_20D_SL10_Pierce025", "SHORT", 1.0)
                        if eqh2 > 0 and (orb_hi <= 0 or orb_hi < eqh2) and h > eqh2 and c < eqh2 and (h - eqh2) >= 0.25 * atr and d_5 <= -10.0:
                            _add("EQH_2D_SL075_P025", "SHORT", 0.75)

                if t <= "11:30" and lo_w >= 0.70:
                    if eql30 > 0 and (orb_lo <= 0 or orb_lo > eql30) and l < eql30 and c > eql30:
                        if d_5 >= 10.0:
                            _add("EQL_30D_LONG_d5ge10", "LONG", 0.5)
                        if p15d <= -20.0 and d_5 >= 15.0:
                            _add("EQL_30D_LONG_DeltaFlip", "LONG", 0.5)
                    if eql60 > 0 and (orb_lo <= 0 or orb_lo > eql60) and l < eql60 and c > eql60:
                        if d_5 >= 10.0 and (eql60 - l) >= 0.25 * atr:
                            _add("EQL_60D_LONG_Pierce025", "LONG", 0.5)
                        if p15d <= -20.0 and d_5 >= 15.0:
                            _add("EQL_60D_LONG_DeltaFlip", "LONG", 0.5)

    return res


def summarize(trades: List[Tuple[float, float]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "r_ci": [0.0, 0.0], "avg_net": 0.0, "dd": 0.0}
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    eq = pk = dd = 0.0
    for r in rets:
        eq += r * 100.0
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 1),
        "wr_ci": wilson_ci(wins, n),
        "pf": round(gw / gl, 3) if gl > 0 else 99.0,
        "exp_r": round(float(np.mean(rvals)), 3),
        "r_ci": exp_ci(rvals),
        "avg_net": round(float(np.mean([r * 100.0 for r in rets])), 3),
        "dd": round(dd, 1),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    items = [(s, s in fno_set) for s in symbols if (DIR_1M / f"{s}.json").exists()]
    # Chronological 60/40 split date for 2025-05-28 -> 2026-10-05 (~335 sessions)
    split_date = "2026-03-15"
    nw = max(2, min(8, (os.cpu_count() or 4)))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running expanded 1m->15m audit across {len(items)} symbols ({nw} workers, split={split_date})...", flush=True)

    merged: Dict[str, Dict[str, List[Tuple[float, float]]]] = {}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(_proc_chunk, [(ch, split_date) for ch in chunks]):
            for k, v in part.items():
                slot = merged.setdefault(k, {"IS": [], "OOS": []})
                slot["IS"].extend(v["IS"])
                slot["OOS"].extend(v["OOS"])

    print(f"\n=== EXPANDED 340-SESSION SSRN AUDIT (MIN {MIN_TRADES_PASS} TRADES TO PASS | EXACT 1M DELTA) ===")
    print(f"{'Strategy':<24} {'TotN':>5} {'N>=300':>6} | {'IS N':>4} {'IS PF':>5} | {'OOS N':>5} {'WR%':>5} {'OOS PF':>6} {'E(R)':>6} {'E(R) 95% CI':>14} {'DD%':>5} {'Status'}")
    rows = []
    for k, v in merged.items():
        all_t = v["IS"] + v["OOS"]
        tot_n = len(all_t)
        im = summarize(v["IS"])
        om = summarize(v["OOS"])
        am = summarize(all_t)
        n_ok = "YES" if tot_n >= MIN_TRADES_PASS else "NO "
        if tot_n >= MIN_TRADES_PASS and im["pf"] > 1.0 and om["pf"] > 1.0:
            st = "PASS (IS+OOS+)"
        elif tot_n >= MIN_TRADES_PASS and om["pf"] > 1.0:
            st = "OOS+ ONLY"
        elif tot_n < MIN_TRADES_PASS:
            st = f"LOW_N ({tot_n})"
        else:
            st = "FAIL"
        rci = f"[{om['r_ci'][0]:+.2f},{om['r_ci'][1]:+.2f}]"
        rows.append((om["pf"], st, k, tot_n, n_ok, im, om, am, rci))

    rows.sort(key=lambda x: (x[1] == "PASS (IS+OOS+)", x[3] >= MIN_TRADES_PASS, x[0]), reverse=True)
    out = {"split_date": split_date, "min_trades_pass": MIN_TRADES_PASS, "results": {}}
    for _, st, k, tot_n, n_ok, im, om, am, rci in rows:
        print(f"{k:<24} {tot_n:>5} {n_ok:>6} | {im['n']:>4} {im['pf']:>5.2f} | {om['n']:>5} {om['wr']:>4.1f}% {om['pf']:>6.3f} {om['exp_r']:>+6.3f} {rci:>14} {om['dd']:>4.1f}% {st}")
        out["results"][k] = {"total_n": tot_n, "n_ge_300": tot_n >= MIN_TRADES_PASS, "status": st, "IS": im, "OOS": om, "ALL": am}

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
