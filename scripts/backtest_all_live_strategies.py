"""Backtest all active intraday live strategies across the full 1,006-stock universe.

- 15m strategies (data/ohlcv_15m, 138 sessions):
  V1, Base (V3), V4 (NF), V5, V6 (NF), V8 (Confluence), V9 (3D), V9 (3D NF), Old Fake Breakout V2
- 5m/1m strategies (data/ohlcv_1m_full >= 2026-03-27):
  V7 (5m NF), V10 (5m), V10 (5m NF), V11 (1m NF), New Breakout V2, Gap

Separates In-Sample (first 60% of dates) vs Out-of-Sample (last 40% of dates),
deducts 0.06% MIS round-trip friction, and computes 95% Wilson CI + E(R) 95% CI.
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
FNO_PATH = ROOT / "data" / "fno_underlyings.json"
DIR_15M = ROOT / "data" / "ohlcv_15m"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_all_live_strategies.json"
MIS_COST = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    m = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / d
    return [round(max(0.0, (c - m) * 100), 2), round(min(100.0, (c + m) * 100), 2)]


def exp_ci(r_vals: List[float], z: float = 1.96):
    n = len(r_vals)
    if n < 2:
        return [0.0, 0.0]
    arr = np.array(r_vals, dtype=float)
    mu = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return [round(mu - z * se, 3), round(mu + z * se, 3)]


def summarize(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "wr": 0.0, "wr_ci95": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_r_ci95": [0.0, 0.0], "avg_net_pct": 0.0}
    wins = sum(1 for t in trades if t["net_ret"] > 0)
    gw = sum(t["net_ret"] for t in trades if t["net_ret"] > 0)
    gl = abs(sum(t["net_ret"] for t in trades if t["net_ret"] < 0))
    pf = round(gw / gl, 3) if gl > 0 else 99.0
    r_vals = [t["r_mult"] for t in trades]
    return {
        "n": n,
        "wr": round(wins / n * 100.0, 2),
        "wr_ci95": wilson_ci(wins, n),
        "pf": pf,
        "exp_r": round(float(np.mean(r_vals)), 3),
        "exp_r_ci95": exp_ci(r_vals),
        "avg_net_pct": round(float(np.mean([t["net_ret"] * 100.0 for t in trades])), 3),
    }


def _is_top_sweep_or_doji(o: float, h: float, l: float, c: float, lvl: float, min_wick: float, near_pct: float = 0.0020) -> bool:
    if lvl <= 0:
        return False
    rng = h - l
    if rng <= 0:
        return False
    hi_w = (h - max(o, c)) / rng
    body_r = abs(c - o) / rng
    at_or_near_top = h >= lvl * (1.0 - near_pct) and c <= lvl
    return at_or_near_top and (hi_w >= min_wick or (body_r <= 0.25 and hi_w >= 0.35))


def sim_exit(future: List[Dict[str, Any]], side: str, ep: float, sl: float, tgt: float) -> Dict[str, Any]:
    ex_px = future[-1]["c"]
    for fb in future:
        if side == "SHORT":
            if fb["h"] >= sl:
                ex_px = sl
                break
            if fb["l"] <= tgt:
                ex_px = tgt
                break
        else:
            if fb["l"] <= sl:
                ex_px = sl
                break
            if fb["h"] >= tgt:
                ex_px = tgt
                break
    raw_ret = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    net_ret = raw_ret - MIS_COST
    risk = max(abs(sl - ep), 1e-6)
    r_mult = (net_ret * ep) / risk
    return {"net_ret": net_ret, "r_mult": r_mult}


def run_15m_strategies(symbols: List[str], fno_set: set):
    strats = [
        "V1_Old_Sweep",
        "Base_V3_Sweep",
        "V4_NF_15m",
        "V5_Unfilt_15m",
        "V6_NF_15m",
        "V8_Confluence_15m",
        "V9_3D_15m",
        "V9_NF_3D_15m",
        "Old_Fake_Breakout_V2",
    ]
    res = {s: {"IS": [], "OOS": []} for s in strats}
    all_dates = set()
    sym_data = []

    for sym in symbols:
        fp = DIR_15M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or []
        except Exception:
            continue
        days: Dict[str, List[Dict[str, Any]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if len(ts) < 16:
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days.setdefault(d, []).append({
                    "t": hhmm, "o": float(b[1]), "h": float(b[2]),
                    "l": float(b[3]), "c": float(b[4]), "v": float(b[5] or 0.0),
                })
        if len(days) < 5:
            continue
        s_days = sorted(days.keys())
        all_dates.update(s_days)
        sym_data.append((sym, sym in fno_set, s_days, days))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]

    for sym, is_fno, s_days, days in sym_data:
        req_vr = 1.5 if is_fno else 2.0
        hist_vols: List[float] = []
        hist_trs: List[float] = []
        day_highs: List[float] = []
        day_lows: List[float] = []
        prev_c = 0.0

        for i, d in enumerate(s_days):
            dbars = sorted(days[d], key=lambda x: x["t"])
            dh = max(b["h"] for b in dbars)
            dl = min(b["l"] for b in dbars)
            if i == 0:
                for b in dbars:
                    hist_vols.append(b["v"])
                    tr = (b["h"] - b["l"]) if prev_c <= 0 else max(b["h"] - b["l"], abs(b["h"] - prev_c), abs(b["l"] - prev_c))
                    hist_trs.append(tr)
                    prev_c = b["c"]
                day_highs.append(dh)
                day_lows.append(dl)
                continue

            pdh = day_highs[-1]
            pdl = day_lows[-1]
            h3_max = max(day_highs[-3:])
            day_highs.append(dh)
            day_lows.append(dl)

            orb_hi = dbars[0]["h"] if dbars[0]["t"] == "09:15" else 0.0
            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)
            split_k = "OOS" if d >= split_date else "IS"
            taken_today = set()

            for j, b in enumerate(dbars):
                o, h, l, c, v = b["o"], b["h"], b["l"], b["c"], b["v"]
                tr = (h - l) if prev_c <= 0 else max(h - l, abs(h - prev_c), abs(l - prev_c))
                vol20 = float(np.median(hist_vols[-20:])) if len(hist_vols) >= 10 else 0.0
                atr14 = float(np.mean(hist_trs[-14:])) if len(hist_trs) >= 5 else 0.0
                hist_vols.append(v)
                hist_trs.append(tr)
                prev_c = c

                t = b["t"]
                rng = h - l
                if rng <= 0 or vol20 <= 0 or atr14 <= 0 or t < "09:30" or t > "14:45":
                    continue
                hi_w = (h - max(o, c)) / rng
                lo_w = (min(o, c) - l) / rng
                vr = v / vol20
                future = [fb for fb in dbars[j + 1:] if fb["t"] <= "15:25"]
                if not future:
                    continue

                def _try_add(sname: str, side: str, rmult: float, min_tgt_pct: float = 0.010):
                    if sname in taken_today:
                        return
                    ep = c
                    sl = (h + 0.5 * atr14) if side == "SHORT" else (l - 0.5 * atr14)
                    rp = abs(sl - ep) / ep if ep > 0 else 0.0
                    if not (0.003 <= rp <= 0.025):
                        return
                    dist = max(rmult * abs(sl - ep), ep * min_tgt_pct)
                    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
                    taken_today.add(sname)
                    res[sname][split_k].append(sim_exit(future, side, ep, sl, tgt))

                if vr >= req_vr:
                    if h > pdh and c < pdh and c < o and hi_w >= 0.70:
                        _try_add("V1_Old_Sweep", "SHORT", 2.0)
                    elif pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.70:
                        _try_add("V1_Old_Sweep", "LONG", 2.0)

                    if h > pdh and c < pdh and c < o and hi_w >= 0.50:
                        _try_add("Base_V3_Sweep", "SHORT", 2.0)
                    elif pdl > 0 and l < pdl and c > pdl and c > o and lo_w >= 0.50:
                        _try_add("Base_V3_Sweep", "LONG", 2.0)

                if vr >= 2.5 and c * v >= 10_000_000:
                    if h > pdh and c < pdh and hi_w >= 0.70:
                        _try_add("Old_Fake_Breakout_V2", "SHORT", 2.0)
                    elif pdl > 0 and l < pdl and c > pdl and lo_w >= 0.70:
                        _try_add("Old_Fake_Breakout_V2", "LONG", 2.0)

                if "09:30" <= t <= "14:45" and vr >= req_vr:
                    # V4 (NF, 65%, 1.5R), V5 (Unfiltered, 70%, 2.0R), V6 (NF, 70%, 1.5R) — sweeps & near-PDH/ORB Doji-at-top
                    if (pdh_fresh and _is_top_sweep_or_doji(o, h, l, c, pdh, 0.65)) or (orb_hi > 0 and _is_top_sweep_or_doji(o, h, l, c, orb_hi, 0.65)):
                        _try_add("V4_NF_15m", "SHORT", 1.5, 0.008)
                    if (pdh > 0 and _is_top_sweep_or_doji(o, h, l, c, pdh, 0.70)) or (orb_hi > 0 and _is_top_sweep_or_doji(o, h, l, c, orb_hi, 0.70)):
                        _try_add("V5_Unfilt_15m", "SHORT", 2.0, 0.010)
                    if (pdh_fresh and _is_top_sweep_or_doji(o, h, l, c, pdh, 0.70)) or (orb_hi > 0 and _is_top_sweep_or_doji(o, h, l, c, orb_hi, 0.70)):
                        _try_add("V6_NF_15m", "SHORT", 1.5, 0.008)

                    # V8 Confluence
                    if pdh > 0 and orb_hi > 0 and abs(pdh - orb_hi) / pdh <= 0.008:
                        z_lo = min(pdh, orb_hi)
                        if _is_top_sweep_or_doji(o, h, l, c, z_lo, 0.70):
                            _try_add("V8_Confluence_15m", "SHORT", 2.0, 0.010)

                    # V9 (3D) & V9 (3D NF)
                    if h3_max > 0 and _is_top_sweep_or_doji(o, h, l, c, h3_max, 0.70):
                        _try_add("V9_3D_15m", "SHORT", 2.0, 0.010)
                    if h3_fresh and _is_top_sweep_or_doji(o, h, l, c, h3_max, 0.70):
                        _try_add("V9_NF_3D_15m", "SHORT", 2.0, 0.010)

    return split_date, {k: {"IS": summarize(v["IS"]), "OOS": summarize(v["OOS"])} for k, v in res.items()}


def run_5m_1m_strategies(symbols: List[str], fno_set: set):
    strats = [
        "V7_NF_5m",
        "V10_Unfilt_5m",
        "V10_NF_5m",
        "V11_NF_1m",
        "New_Breakout_V2_5m",
        "Gap_Go_Aligned",
    ]
    res = {s: {"IS": [], "OOS": []} for s in strats}
    all_dates = set()
    sym_days_map = []

    for sym in symbols:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        days_1m: Dict[str, List[Dict[str, Any]]] = {}
        for b in candles:
            if not isinstance(b, (list, tuple)) or len(b) < 6:
                continue
            ts = str(b[0])
            if ts < "2026-03-27":
                continue
            d, hhmm = ts[:10], ts[11:16]
            if "09:15" <= hhmm <= "15:25":
                days_1m.setdefault(d, []).append({
                    "t": hhmm, "o": float(b[1]), "h": float(b[2]),
                    "l": float(b[3]), "c": float(b[4]), "v": float(b[5] or 0.0),
                })
        if len(days_1m) < 5:
            continue
        s_days = sorted(days_1m.keys())
        all_dates.update(s_days)
        sym_days_map.append((sym, sym in fno_set, s_days, days_1m))

    sorted_dates = sorted(all_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.6)]

    for sym, is_fno, s_days, days_1m in sym_days_map:
        req_vr = 1.5 if is_fno else 2.0
        daily_closes: List[float] = []
        hist_v5: List[float] = []
        hist_tr5: List[float] = []
        day_highs: List[float] = []
        day_lows: List[float] = []
        prev_c5 = 0.0

        for i, d in enumerate(s_days):
            bars1 = sorted(days_1m[d], key=lambda x: x["t"])
            # aggregate 1m -> 5m
            b5_dict: Dict[str, Dict[str, Any]] = {}
            for b1 in bars1:
                hh, mm = int(b1["t"][:2]), int(b1["t"][3:5])
                k5 = f"{hh:02d}:{(mm // 5) * 5:02d}"
                cur = b5_dict.get(k5)
                if cur is None:
                    b5_dict[k5] = {"t": k5, "o": b1["o"], "h": b1["h"], "l": b1["l"], "c": b1["c"], "v": b1["v"]}
                else:
                    cur["h"] = max(cur["h"], b1["h"])
                    cur["l"] = min(cur["l"], b1["l"])
                    cur["c"] = b1["c"]
                    cur["v"] += b1["v"]
            bars5 = [b5_dict[k] for k in sorted(b5_dict.keys())]
            dh = max(b["h"] for b in bars5)
            dl = min(b["l"] for b in bars5)
            dc = bars5[-1]["c"]

            if i == 0:
                for b5 in bars5:
                    hist_v5.append(b5["v"])
                    tr5 = (b5["h"] - b5["l"]) if prev_c5 <= 0 else max(b5["h"] - b5["l"], abs(b5["h"] - prev_c5), abs(b5["l"] - prev_c5))
                    hist_tr5.append(tr5)
                    prev_c5 = b5["c"]
                day_highs.append(dh)
                day_lows.append(dl)
                daily_closes.append(dc)
                continue

            pdh = day_highs[-1]
            pdl = day_lows[-1]
            h3_max = max(day_highs[-3:])
            prev_dc = daily_closes[-1]
            ma20 = float(np.mean(daily_closes[-20:])) if len(daily_closes) >= 20 else 0.0
            day_highs.append(dh)
            day_lows.append(dl)
            daily_closes.append(dc)

            orb_bars = [b for b in bars5 if "09:15" <= b["t"] <= "09:25"]
            orb_hi = max(b["h"] for b in orb_bars) if orb_bars else 0.0
            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)
            split_k = "OOS" if d >= split_date else "IS"
            taken_today = set()

            # Gap_Go_Aligned (09:20-09:45 break of 09:15-09:20 H/L)
            b0_5 = b5_dict.get("09:15")
            if b0_5 and ma20 > 0 and prev_dc > 0:
                gap = (b0_5["o"] - prev_dc) / prev_dc
                if 0.015 <= abs(gap) <= 0.055:
                    h0, l0 = b0_5["h"], b0_5["l"]
                    for j5, b5 in enumerate(bars5):
                        if not ("09:20" <= b5["t"] <= "09:45"):
                            continue
                        atr_g = max((h0 - l0) * 1.2, b5["c"] * 0.005)
                        side_g = None
                        if gap >= 0.015 and prev_dc > ma20 and b5["h"] > h0:
                            side_g, ep_g = "LONG", max(h0, b5["o"])
                            sl_g = l0 - 0.3 * atr_g
                        elif gap <= -0.015 and prev_dc < ma20 and b5["l"] < l0:
                            side_g, ep_g = "SHORT", min(l0, b5["o"])
                            sl_g = h0 + 0.3 * atr_g
                        if side_g:
                            rk_g = abs(ep_g - sl_g)
                            if 0 < rk_g / ep_g <= 0.03:
                                tgt_g = (ep_g + 1.5 * rk_g) if side_g == "LONG" else (ep_g - 1.5 * rk_g)
                                fut5 = [fb for fb in bars5[j5 + 1:] if fb["t"] <= "15:25"]
                                if fut5:
                                    res["Gap_Go_Aligned"][split_k].append(sim_exit(fut5, side_g, ep_g, sl_g, tgt_g))
                            break

            # 5m strategies: V7, V10, V10_NF, New_Breakout_V2
            for j5, b5 in enumerate(bars5):
                o5, h5, l5, c5, v5 = b5["o"], b5["h"], b5["l"], b5["c"], b5["v"]
                tr5 = (h5 - l5) if prev_c5 <= 0 else max(h5 - l5, abs(h5 - prev_c5), abs(l5 - prev_c5))
                vol20_5 = float(np.median(hist_v5[-20:])) if len(hist_v5) >= 10 else 0.0
                atr5 = float(np.mean(hist_tr5[-14:])) if len(hist_tr5) >= 5 else 0.0
                hist_v5.append(v5)
                hist_tr5.append(tr5)
                prev_c5 = c5

                t5 = b5["t"]
                rng5 = h5 - l5
                if rng5 <= 0 or vol20_5 <= 0 or atr5 <= 0 or t5 < "09:30" or t5 > "14:45":
                    continue
                hiw5 = (h5 - max(o5, c5)) / rng5
                low5 = (min(o5, c5) - l5) / rng5
                body5 = abs(c5 - o5) / rng5
                vr5 = v5 / vol20_5
                fut5 = [fb for fb in bars5[j5 + 1:] if fb["t"] <= "15:25"]
                if not fut5:
                    continue

                def _try_5m(sname: str, side: str, rmult: float, min_tgt: float = 0.008, atr_mult: float = 0.5):
                    if sname in taken_today:
                        return
                    ep = c5
                    sl = (h5 + atr_mult * atr5 * 3.0) if side == "SHORT" else (l5 - atr_mult * atr5 * 3.0)
                    rp = abs(sl - ep) / ep if ep > 0 else 0.0
                    if not (0.003 <= rp <= 0.030):
                        return
                    dist = max(rmult * abs(sl - ep), ep * min_tgt)
                    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
                    taken_today.add(sname)
                    res[sname][split_k].append(sim_exit(fut5, side, ep, sl, tgt))

                if t5 <= "14:45" and vr5 >= req_vr:
                    if (pdh_fresh and _is_top_sweep_or_doji(o5, h5, l5, c5, pdh, 0.70)) or (orb_hi > 0 and _is_top_sweep_or_doji(o5, h5, l5, c5, orb_hi, 0.70)):
                        _try_5m("V7_NF_5m", "SHORT", 1.5, 0.008)
                    if hiw5 >= 0.60 and ((pdh > 0 and h5 > pdh and c5 < pdh) or (h3_max > 0 and h5 > h3_max and c5 < h3_max) or (orb_hi > 0 and h5 > orb_hi and c5 < orb_hi)):
                        _try_5m("V10_Unfilt_5m", "SHORT", 1.5, 0.008)
                    if hiw5 >= 0.60 and ((pdh_fresh and h5 > pdh and c5 < pdh) or (h3_fresh and h5 > h3_max and c5 < h3_max) or (orb_hi > 0 and h5 > orb_hi and c5 < orb_hi)):
                        _try_5m("V10_NF_5m", "SHORT", 1.5, 0.008)

                if vr5 >= 1.5 and (c5 * v5) >= 2_000_000:
                    if pdh > 0 and o5 <= pdh and c5 > pdh and c5 > o5 and hiw5 < 0.30 and body5 >= 0.50:
                        _try_5m("New_Breakout_V2_5m", "LONG", 2.0, 0.010, atr_mult=0.5 / 3.0)
                    elif pdl > 0 and o5 >= pdl and c5 < pdl and c5 < o5 and low5 < 0.30 and body5 >= 0.50:
                        _try_5m("New_Breakout_V2_5m", "SHORT", 2.0, 0.010, atr_mult=0.5 / 3.0)

            # 1m V11 (NF)
            v1_hist = [b["v"] for b in bars1[:15]]
            for j1, b1 in enumerate(bars1):
                if j1 < 15:
                    continue
                v20_1 = float(np.median(v1_hist[-20:])) if len(v1_hist) >= 10 else 0.0
                v1_hist.append(b1["v"])
                t1 = b1["t"]
                if not ("09:30" <= t1 <= "11:30") or v20_1 <= 0 or "V11_NF_1m" in taken_today:
                    continue
                rng1 = b1["h"] - b1["l"]
                if rng1 <= 0:
                    continue
                hiw1 = (b1["h"] - max(b1["o"], b1["c"])) / rng1
                vr1 = b1["v"] / v20_1
                if vr1 >= req_vr and hiw1 >= 0.65 and ((pdh_fresh and b1["h"] > pdh and b1["c"] < pdh) or (h3_fresh and b1["h"] > h3_max and b1["c"] < h3_max) or (orb_hi > 0 and b1["h"] > orb_hi and b1["c"] < orb_hi)):
                    ep1 = b1["c"]
                    atr_est = max(rng1 * 3.0, ep1 * 0.004)
                    sl1 = b1["h"] + 0.5 * atr_est
                    rp1 = (sl1 - ep1) / ep1
                    if 0.003 <= rp1 <= 0.025:
                        tgt1 = ep1 - max(1.5 * (sl1 - ep1), ep1 * 0.008)
                        fut1 = [fb for fb in bars1[j1 + 1:] if fb["t"] <= "15:15"]
                        if fut1:
                            taken_today.add("V11_NF_1m")
                            res["V11_NF_1m"][split_k].append(sim_exit(fut1, "SHORT", ep1, sl1, tgt1))

    return split_date, {k: {"IS": summarize(v["IS"]), "OOS": summarize(v["OOS"])} for k, v in res.items()}


def main():
    uni_raw = orjson.loads(UNIVERSE_PATH.read_bytes())
    uni = uni_raw.get("stocks") or [] if isinstance(uni_raw, dict) else uni_raw
    symbols = [u["symbol"] if isinstance(u, dict) else str(u) for u in uni]
    fno_raw = orjson.loads(FNO_PATH.read_bytes()) if FNO_PATH.exists() else []
    fno_set = set(fno_raw.get("symbols") or fno_raw if isinstance(fno_raw, dict) else fno_raw)

    print(f"Running 15m backtest across {len(symbols)} symbols...")
    s15, r15 = run_15m_strategies(symbols, fno_set)
    print(f"Running 5m/1m backtest across {len(symbols)} symbols...")
    s5, r5 = run_5m_1m_strategies(symbols, fno_set)

    all_res = {}
    all_res.update(r15)
    all_res.update(r5)
    payload = {"split_15m": s15, "split_5m_1m": s5, "friction_pct": 0.06, "strategies": all_res}
    OUT_PATH.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print("\n=== ALL STRATEGIES BACKTEST (OUT-OF-SAMPLE HOLDOUT) ===")
    print(f"{'Strategy':<24} {'IS N':>6} {'IS PF':>6} | {'OOS N':>6} {'WR%':>7} {'WR 95% CI':>15} {'PF':>7} {'E(R)':>7} {'AvgNet%':>8}")
    for k, v in all_res.items():
        is_m, oos_m = v["IS"], v["OOS"]
        ci_s = f"[{oos_m['wr_ci95'][0]:.1f},{oos_m['wr_ci95'][1]:.1f}]"
        print(f"{k:<24} {is_m['n']:>6} {is_m['pf']:>6.2f} | {oos_m['n']:>6} {oos_m['wr']:>6.2f}% {ci_s:>15} {oos_m['pf']:>7.3f} {oos_m['exp_r']:>+7.3f} {oos_m['avg_net_pct']:>+7.3f}%")
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
