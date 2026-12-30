"""A/B backtest across all 1,006 NSE stocks (data/ohlcv_15m, 138 sessions, 0.06% MIS cost):

Test 1: Min Sweep Depth Filter (pierce >= k * ATR_15m): k in {0.0, 0.10, 0.15, 0.25}
Test 2: ATR SL Buffer beyond wick extreme: m in {0.30, 0.50, 0.75, 1.00, 1.50}
        Includes +1.0R auto break-even hit rate tracking.

Strategies tested:
- V5_PDH (SHORT, 2.0R)
- V9_3D (SHORT, 2.0R)
- S2_10D_VWAP (SHORT, 2.0R)
- V1_20D (SHORT, 2.0R)
- EQH_2D (SHORT, 2.0R, 2D equal highs within 0.3%)
- EQL_30D (LONG, 2.0R, 30D equal low cluster within 0.3%)
- EQL_60D (LONG, 2.0R, 60D equal low cluster within 0.3%)

R = Net PnL / Initial Cash Risk.
"""

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "backtest_sweep_depth_and_sl_buffer.json"
MIS_COST = 0.0006


def find_eq_level(vals: List[float], tol: float = 0.003, pick_max: bool = True) -> float:
    """Return equal high/low cluster if >= 2 days in vals are within tol, else 0.0."""
    n = len(vals)
    if n < 2:
        return 0.0
    best = 0.0
    # Compare most recent day or any pair in window
    last = vals[-1]
    for v in vals[:-1]:
        if v > 0 and last > 0 and abs(last - v) / max(last, v) <= tol:
            cand = max(last, v) if pick_max else min(last, v)
            if best == 0.0 or (cand > best if pick_max else cand < best):
                best = cand
    return best


def sim_trade_be(future: List[Tuple[str, float, float, float, float, float, float]], side: str, ep: float, sl: float, tgt: float) -> Tuple[float, float, bool]:
    """Simulate trade with +1.0R auto break-even. Returns (net_ret, r_mult, hit_be)."""
    risk = max(abs(sl - ep), 1e-6)
    be_trigger = (ep - risk) if side == "SHORT" else (ep + risk)
    cur_sl = sl
    hit_be = False
    ex_px = future[-1][4]
    for _, _, fh, fl, _, _, _ in future:
        if side == "SHORT":
            if fh >= cur_sl:
                ex_px = cur_sl
                break
            if fl <= tgt:
                ex_px = tgt
                break
            if not hit_be and fl <= be_trigger:
                hit_be = True
                cur_sl = ep
        else:
            if fl <= cur_sl:
                ex_px = cur_sl
                break
            if fh >= tgt:
                ex_px = tgt
                break
            if not hit_be and fh >= be_trigger:
                hit_be = True
                cur_sl = ep
    raw_ret = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net_ret = raw_ret - MIS_COST
    return net_ret, (net_ret * ep) / risk, hit_be


def summarize(trades: List[Tuple[float, float, bool]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "be_pct": 0.0, "avg_net": 0.0, "dd": 0.0}
    rets = [t[0] for t in trades]
    rvals = [t[1] for t in trades]
    be_cnt = sum(1 for t in trades if t[2])
    wins = sum(1 for r in rets if r > 0)
    gw = sum(r for r in rets if r > 0)
    gl = abs(sum(r for r in rets if r < 0))
    pf = round(gw / gl, 3) if gl > 0 else 99.0
    eq = pk = dd = 0.0
    for r in rets:
        eq += r * 100.0
        if eq > pk:
            pk = eq
        if pk - eq > dd:
            dd = pk - eq
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "pf": pf,
        "exp_r": round(float(np.mean(rvals)), 3),
        "be_pct": round(be_cnt / n * 100.0, 1),
        "avg_net": round(float(np.mean([r * 100.0 for r in rets])), 3),
        "dd": round(dd, 1),
    }


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    depths = [0.0, 0.10, 0.15, 0.25]
    buffers = [0.30, 0.50, 0.75, 1.00, 1.50]
    strats = ["V5_PDH", "V9_3D", "S2_10D_VWAP", "V1_20D", "EQH_2D", "EQL_30D", "EQL_60D"]

    depth_res: Dict[str, Dict[float, Dict[str, List[Tuple[float, float, bool]]]]] = {
        s: {k: {"IS": [], "OOS": []} for k in depths} for s in strats
    }
    buf_res: Dict[str, Dict[float, Dict[str, List[Tuple[float, float, bool]]]]] = {
        s: {m: {"IS": [], "OOS": []} for m in buffers} for s in strats
    }

    all_dates = set()
    sym_data = []
    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            candles = orjson.loads(fp.read_bytes()).get("candles") or []
        except Exception:
            continue
        days: Dict[str, List[Tuple[str, float, float, float, float, float]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days.setdefault(d, []).append((hhmm, float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)))
        if len(days) < 10:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]
    print(f"Loaded {len(sym_data)} symbols, {len(sorted_dates)} sessions (split={split_date}).", flush=True)

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        hist_v: List[float] = []
        hist_tr: List[float] = []
        day_h: List[float] = []
        day_l: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            raw_bars = sorted(days[d], key=lambda x: x[0])
            cum_pv = cum_v = 0.0
            dbars: List[Tuple[str, float, float, float, float, float, float]] = []
            for t, o, h, l, c, v in raw_bars:
                cum_pv += ((h + l + c) / 3.0) * v
                cum_v += v
                dbars.append((t, o, h, l, c, v, (cum_pv / cum_v) if cum_v > 0 else c))
            dh = max(x[2] for x in dbars)
            dl = min(x[3] for x in dbars)
            if i < 3:
                for _, o, h, l, c, v, _ in dbars:
                    hist_v.append(v)
                    tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                    hist_tr.append(tr)
                    prev_c = c
                day_h.append(dh)
                day_l.append(dl)
                continue

            pdh = day_h[-1]
            h3 = max(day_h[-3:])
            h10 = max(day_h[-10:]) if len(day_h) >= 5 else h3
            h20 = max(day_h[-20:]) if len(day_h) >= 10 else h3
            eqh_2d = find_eq_level(day_h[-2:], 0.003, True)
            eql_30d = find_eq_level(day_l[-30:], 0.003, False) if len(day_l) >= 10 else 0.0
            eql_60d = find_eq_level(day_l[-60:], 0.003, False) if len(day_l) >= 20 else 0.0

            day_h.append(dh)
            day_l.append(dl)
            orb_hi = dbars[0][2] if dbars[0][0] == "09:15" else 0.0
            split_k = "OOS" if d >= split_date else "IS"
            taken_d = set()
            taken_b = set()

            for j, (t, o, h, l, c, v, vw) in enumerate(dbars):
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_v[-20:])) if len(hist_v) >= 10 else 0.0
                atr = float(np.mean(hist_tr[-14:])) if len(hist_tr) >= 5 else 0.0
                hist_v.append(v)
                hist_tr.append(tr)
                prev_c = c

                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr <= 0 or t < "09:30" or t > "14:45":
                    continue
                if v / vol20 < req_vr:
                    continue
                hi_w = (h - max(o, c)) / rng
                future = dbars[j + 1:]
                if not future:
                    continue

                def _eval(sname: str, side: str, lvl: float, base_buf: float):
                    if lvl <= 0:
                        return
                    pierce = (h - lvl) if side == "SHORT" else (lvl - l)
                    if pierce <= 0:
                        return
                    ep = c
                    # Test 1: Depth sweep (at baseline buffer)
                    for k in depths:
                        if (sname, k) in taken_d:
                            continue
                        if pierce < k * atr:
                            continue
                        sl = (h + base_buf * atr) if side == "SHORT" else (l - base_buf * atr)
                        rp = abs(sl - ep) / ep if ep > 0 else 0.0
                        if 0.003 <= rp <= 0.035:
                            dist = max(2.0 * abs(sl - ep), ep * 0.010)
                            tgt = (ep - dist) if side == "SHORT" else (ep + dist)
                            taken_d.add((sname, k))
                            depth_res[sname][k][split_k].append(sim_trade_be(future, side, ep, sl, tgt))
                    # Test 2: SL buffer sweep (at depth=0.0 baseline)
                    for m in buffers:
                        if (sname, m) in taken_b:
                            continue
                        sl = (h + m * atr) if side == "SHORT" else (l - m * atr)
                        rp = abs(sl - ep) / ep if ep > 0 else 0.0
                        if 0.003 <= rp <= 0.035:
                            dist = max(2.0 * abs(sl - ep), ep * 0.010)
                            tgt = (ep - dist) if side == "SHORT" else (ep + dist)
                            taken_b.add((sname, m))
                            buf_res[sname][m][split_k].append(sim_trade_be(future, side, ep, sl, tgt))

                if hi_w >= 0.70:
                    if pdh > 0 and h > pdh and c < pdh:
                        _eval("V5_PDH", "SHORT", pdh, 0.5)
                    if h3 > 0 and h > h3 and c < h3:
                        _eval("V9_3D", "SHORT", h3, 0.5)
                    if t <= "11:30" and h10 > 0 and h > h10 and c < h10 and vw > 0 and c < vw:
                        _eval("S2_10D_VWAP", "SHORT", h10, 0.5)
                    if t <= "11:30" and h20 > 0 and (orb_hi <= 0 or orb_hi < h20) and h > h20 and c < h20:
                        _eval("V1_20D", "SHORT", h20, 0.5)
                if t <= "11:30":
                    if eqh_2d > 0 and h > eqh_2d and c < eqh_2d:
                        _eval("EQH_2D", "SHORT", eqh_2d, 1.0)
                    if eql_30d > 0 and l < eql_30d and c > eql_30d:
                        _eval("EQL_30D", "LONG", eql_30d, 0.5)
                    if eql_60d > 0 and l < eql_60d and c > eql_60d:
                        _eval("EQL_60D", "LONG", eql_60d, 0.5)

    out = {"split_date": split_date, "sessions": len(sorted_dates), "depth_test": {}, "sl_buffer_test": {}}
    print("\n=== TEST 1: MIN SWEEP DEPTH FILTER (OOS | k * ATR_15m) ===")
    print(f"{'Strategy':<13} {'k*ATR':>6} | {'N':>5} {'WR%':>6} {'PF':>6} {'IS PF':>6} {'E(R)':>7} {'BE%':>5} {'MaxDD':>6}")
    for s in strats:
        out["depth_test"][s] = {}
        for k in depths:
            im = summarize(depth_res[s][k]["IS"])
            om = summarize(depth_res[s][k]["OOS"])
            out["depth_test"][s][str(k)] = {"IS": im, "OOS": om}
            print(f"{s:<13} {k:>5.2f}x | {om['n']:>5} {om['wr']:>5.1f}% {om['pf']:>6.3f} {im['pf']:>6.3f} {om['exp_r']:>+7.3f} {om['be_pct']:>4.1f}% {om['dd']:>5.1f}%")

    print("\n=== TEST 2: ATR SL BUFFER SWEEP (OOS | m * ATR_15m beyond wick) ===")
    print(f"{'Strategy':<13} {'m*ATR':>6} | {'N':>5} {'WR%':>6} {'PF':>6} {'IS PF':>6} {'E(R)':>7} {'BE%':>5} {'MaxDD':>6}")
    for s in strats:
        out["sl_buffer_test"][s] = {}
        for m in buffers:
            im = summarize(buf_res[s][m]["IS"])
            om = summarize(buf_res[s][m]["OOS"])
            out["sl_buffer_test"][s][str(m)] = {"IS": im, "OOS": om}
            print(f"{s:<13} {m:>5.2f}x | {om['n']:>5} {om['wr']:>5.1f}% {om['pf']:>6.3f} {im['pf']:>6.3f} {om['exp_r']:>+7.3f} {om['be_pct']:>4.1f}% {om['dd']:>5.1f}%")

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved to {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
