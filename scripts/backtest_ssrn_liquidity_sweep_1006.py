"""Backtest: SSRN Liquidity Sweep / Stop-Loss Cascade / Turtle Soup Reversal Research
Literature basis:
  1. Osler (2005) Stop-Loss Clustering & Cascade Snapback (PDH/PDL Sweep + Wick Rejection -> VWAP/1R)
  2. Raschke / ICT Turtle Soup ORB Trap (ORH/ORL False Breakout Reversal on 5m & 15m)
  3. Brogaard / Zarattini Intraday Residual Reversal (VWAP-Stretched Swing Sweep + Volume Absorption)
Universe: Full 1,006 liquid NSE stocks (data/universe_filtered.json + data/ohlcv_1m_full/*.json)
Cost: MIS_COST = 0.0007 (0.07% round-trip NSE intraday)
Split: In-Sample (first 55% dates) vs Out-of-Sample (last 45% dates)
"""
import concurrent.futures
import glob
import json
import math
import os
import statistics
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHLCV_1M_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_full")
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn_liquidity_sweep_1006.json")
MIS_COST = 0.0007


def wilson_ci(wins, n, z=1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def summarize(trs, days):
    n = len(trs)
    if n == 0:
        return {"n": 0, "pw": 0.0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "exp": 0.0, "exp_ci": [0.0, 0.0], "net": 0.0}
    rs = [t["r"] for t in trs]
    w = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = round(gw / gl, 2) if gl > 0 else 99.0
    m = sum(rs) / n
    se = statistics.stdev(rs) / math.sqrt(n) if n > 1 else 0.0
    return {
        "n": n,
        "pw": round(n / max(days / 5.0, 1.0), 2),
        "wr": round(w / n * 100.0, 2),
        "wr_ci": wilson_ci(w, n),
        "pf": pf,
        "exp": round(m, 4),
        "exp_ci": [round(m - 1.96 * se, 4), round(m + 1.96 * se, 4)],
        "net": round(sum(rs), 2),
    }


def sim_bars(bars, start_idx, side, ep, sl, tgt, exit_time="15:00"):
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return None
    ex = ep
    for j in range(start_idx, len(bars)):
        b = bars[j]
        if b["t"] >= exit_time:
            ex = b["c"]
            break
        if side == "LONG":
            if b["l"] <= sl:
                ex = sl
                break
            if tgt is not None and b["h"] >= tgt:
                ex = tgt
                break
        else:
            if b["h"] >= sl:
                ex = sl
                break
            if tgt is not None and b["l"] <= tgt:
                ex = tgt
                break
        ex = b["c"]
    raw = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    return round((raw - MIS_COST) / (risk / ep), 4)


def resample_day(bars_1m, step_min):
    buckets = {}
    for b in bars_1m:
        hh, mm = int(b["t"][:2]), int(b["t"][3:5])
        off = (hh * 60 + mm) - (9 * 60 + 15)
        if off < 0:
            continue
        k = (off // step_min) * step_min + (9 * 60 + 15)
        t_lbl = f"{k // 60:02d}:{k % 60:02d}"
        if t_lbl not in buckets:
            buckets[t_lbl] = {"t": t_lbl, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"]}
        else:
            cur = buckets[t_lbl]
            if b["h"] > cur["h"]:
                cur["h"] = b["h"]
            if b["l"] < cur["l"]:
                cur["l"] = b["l"]
            cur["c"] = b["c"]
            cur["v"] += b["v"]
    return [buckets[k] for k in sorted(buckets)]


def add_indicators(days, by_day):
    flat = [b for d in days for b in by_day[d]]
    trs, vols = [], []
    for idx, b in enumerate(flat):
        pc = flat[idx - 1]["c"] if idx > 0 else b["o"]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
        vols.append(b["v"])
        b["atr"] = sum(trs[max(0, idx - 13):idx + 1]) / min(len(trs), 14)
        b["v20"] = sum(vols[max(0, idx - 20):idx]) / max(min(idx, 20), 1) if idx > 0 else b["v"]
    for d in days:
        tpv, cv = 0.0, 0.0
        for b in by_day[d]:
            tpv += ((b["h"] + b["l"] + b["c"]) / 3.0) * b["v"]
            cv += b["v"]
            b["vwap"] = tpv / cv if cv > 0 else b["c"]


def process_symbol(args):
    fp, sym = args
    try:
        raw = json.load(open(fp, "r", encoding="utf-8"))
        candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
    except Exception:
        return None
    if not candles or len(candles) < 5000:
        return None

    by_day_1m = defaultdict(list)
    for c in candles:
        if isinstance(c, (list, tuple)) and len(c) >= 6:
            ts = str(c[0])
            d, t = ts[:10], ts[11:16]
            if "09:15" <= t <= "15:15":
                by_day_1m[d].append({
                    "t": t, "o": float(c[1]), "h": float(c[2]),
                    "l": float(c[3]), "c": float(c[4]), "v": float(c[5])
                })

    days = sorted(by_day_1m)
    if len(days) < 60:
        return None

    d_vols = [sum(b["v"] for b in by_day_1m[d]) for d in days[-20:]]
    d_tovs = [sum(b["c"] * b["v"] for b in by_day_1m[d]) / 1e7 for d in days[-20:]]
    if statistics.mean(d_vols) < 500_000 or statistics.mean(d_tovs) < 25.0:
        return None

    by_day_5m = {d: resample_day(by_day_1m[d], 5) for d in days}
    by_day_15m = {d: resample_day(by_day_1m[d], 15) for d in days}

    add_indicators(days, by_day_5m)
    add_indicators(days, by_day_15m)

    # Daily EMA20 for HTF trend context
    d_cls = [by_day_1m[d][-1]["c"] for d in days]
    ema20, d_ema = {}, None
    for di, d in enumerate(days):
        d_ema = d_cls[di] if d_ema is None else (d_cls[di] * (2 / 21) + d_ema * (19 / 21))
        ema20[d] = d_ema

    out = defaultdict(list)
    valid_dates = []

    for di in range(5, len(days)):
        pd_d, cd = days[di - 1], days[di]
        b5 = by_day_5m[cd]
        b15 = by_day_15m[cd]
        pb15 = by_day_15m[pd_d]
        if len(b5) < 30 or len(b15) < 12 or len(pb15) < 5:
            continue
        valid_dates.append(cd)

        pdh = max(b["h"] for b in pb15)
        pdl = min(b["l"] for b in pb15)
        htf_up = by_day_1m[pd_d][-1]["c"] > ema20[pd_d]

        # 1) Osler PDH/PDL Stop-Cascade Sweep on 15m (RVOL >= 1.5x, Wick >= 60%, snapback inside)
        done_osler_15 = False
        for i in range(1, len(b15) - 2):
            if done_osler_15:
                break
            b = b15[i]
            if not ("09:30" <= b["t"] <= "13:30"):
                continue
            rng = b["h"] - b["l"]
            if rng <= 0 or b["atr"] <= 0 or b["v20"] <= 0:
                continue
            rvol = b["v"] / b["v20"]
            if rvol < 1.5:
                continue
            # Bullish sweep of PDL
            if b["l"] < pdl and b["c"] > pdl:
                l_wick = (min(b["o"], b["c"]) - b["l"]) / rng
                if l_wick >= 0.60:
                    ep = b["c"]
                    sl = b["l"] - 0.15 * b["atr"]
                    rp = (ep - sl) / ep
                    if 0.003 <= rp <= 0.025:
                        r1 = sim_bars(b15, i + 1, "LONG", ep, sl, ep + (ep - sl))
                        r_vw = sim_bars(b15, i + 1, "LONG", ep, sl, b["vwap"] if b["vwap"] > ep + 0.5 * (ep - sl) else ep + (ep - sl))
                        sc = l_wick * rvol
                        if r1 is not None:
                            out["OSLER_15M_PDL_1.0R"].append({"d": cd, "sym": sym, "side": "LONG", "r": r1, "score": sc, "htf": htf_up})
                        if r_vw is not None:
                            out["OSLER_15M_PD_VWAP"].append({"d": cd, "sym": sym, "side": "LONG", "r": r_vw, "score": sc, "htf": htf_up})
                        done_osler_15 = True
            # Bearish sweep of PDH
            elif b["h"] > pdh and b["c"] < pdh:
                u_wick = (b["h"] - max(b["o"], b["c"])) / rng
                if u_wick >= 0.60:
                    ep = b["c"]
                    sl = b["h"] + 0.15 * b["atr"]
                    rp = (sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        r1 = sim_bars(b15, i + 1, "SHORT", ep, sl, ep - (sl - ep))
                        r_vw = sim_bars(b15, i + 1, "SHORT", ep, sl, b["vwap"] if b["vwap"] < ep - 0.5 * (sl - ep) else ep - (sl - ep))
                        sc = u_wick * rvol
                        if r1 is not None:
                            out["OSLER_15M_PDH_1.0R"].append({"d": cd, "sym": sym, "side": "SHORT", "r": r1, "score": sc, "htf": not htf_up})
                        if r_vw is not None:
                            out["OSLER_15M_PD_VWAP"].append({"d": cd, "sym": sym, "side": "SHORT", "r": r_vw, "score": sc, "htf": not htf_up})
                        done_osler_15 = True

        # 2) Turtle Soup ORB Trap on 5m (First 15m ORH/ORL = b5[0..2], trap between 09:30 and 12:00)
        if len(b5) >= 10:
            orh = max(b5[0]["h"], b5[1]["h"], b5[2]["h"])
            orl = min(b5[0]["l"], b5[1]["l"], b5[2]["l"])
            for i in range(3, len(b5) - 6):
                b = b5[i]
                if not ("09:30" <= b["t"] <= "12:00"):
                    continue
                rng = b["h"] - b["l"]
                if rng <= 0 or b["atr"] <= 0 or b["v20"] <= 0:
                    continue
                rvol = b["v"] / b["v20"]
                if rvol < 1.5:
                    continue
                if b["l"] < orl and b["c"] > orl:
                    l_wick = (min(b["o"], b["c"]) - b["l"]) / rng
                    if l_wick >= 0.55:
                        ep = b["c"]
                        sl = b["l"] - 0.2 * b["atr"]
                        rp = (ep - sl) / ep
                        if 0.003 <= rp <= 0.02:
                            r1 = sim_bars(b5, i + 1, "LONG", ep, sl, ep + (ep - sl))
                            if r1 is not None:
                                out["TURTLE_5M_ORB_1.0R"].append({"d": cd, "sym": sym, "side": "LONG", "r": r1, "score": l_wick * rvol, "htf": htf_up})
                        break
                elif b["h"] > orh and b["c"] < orh:
                    u_wick = (b["h"] - max(b["o"], b["c"])) / rng
                    if u_wick >= 0.55:
                        ep = b["c"]
                        sl = b["h"] + 0.2 * b["atr"]
                        rp = (sl - ep) / ep
                        if 0.003 <= rp <= 0.02:
                            r1 = sim_bars(b5, i + 1, "SHORT", ep, sl, ep - (sl - ep))
                            if r1 is not None:
                                out["TURTLE_5M_ORB_1.0R"].append({"d": cd, "sym": sym, "side": "SHORT", "r": r1, "score": u_wick * rvol, "htf": not htf_up})
                        break

        # 3) Brogaard / Zarattini Residual Reversal: 5m Swing Sweep stretched >= 1.5*ATR from VWAP
        for i in range(12, len(b5) - 6):
            b = b5[i]
            if not ("09:45" <= b["t"] <= "13:30"):
                continue
            rng = b["h"] - b["l"]
            if rng <= 0 or b["atr"] <= 0 or b["v20"] <= 0:
                continue
            rvol = b["v"] / b["v20"]
            if rvol < 2.0:
                continue
            sw_lo = min(b5[k]["l"] for k in range(i - 12, i))
            sw_hi = max(b5[k]["h"] for k in range(i - 12, i))
            if b["l"] < sw_lo and b["c"] > sw_lo and (b["vwap"] - b["c"]) >= 1.5 * b["atr"]:
                l_wick = (min(b["o"], b["c"]) - b["l"]) / rng
                if l_wick >= 0.60:
                    ep = b["c"]
                    sl = b["l"] - 0.2 * b["atr"]
                    rp = (ep - sl) / ep
                    if 0.003 <= rp <= 0.02:
                        r1 = sim_bars(b5, i + 1, "LONG", ep, sl, ep + (ep - sl))
                        if r1 is not None:
                            out["RESIDUAL_5M_VWAP_1.0R"].append({"d": cd, "sym": sym, "side": "LONG", "r": r1, "score": l_wick * rvol, "htf": htf_up})
                    break
            elif b["h"] > sw_hi and b["c"] < sw_hi and (b["c"] - b["vwap"]) >= 1.5 * b["atr"]:
                u_wick = (b["h"] - max(b["o"], b["c"])) / rng
                if u_wick >= 0.60:
                    ep = b["c"]
                    sl = b["h"] + 0.2 * b["atr"]
                    rp = (sl - ep) / ep
                    if 0.003 <= rp <= 0.02:
                        r1 = sim_bars(b5, i + 1, "SHORT", ep, sl, ep - (sl - ep))
                        if r1 is not None:
                            out["RESIDUAL_5M_VWAP_1.0R"].append({"d": cd, "sym": sym, "side": "SHORT", "r": r1, "score": u_wick * rvol, "htf": not htf_up})
                    break

    return valid_dates, dict(out)


def cap_top_k(trs, k=1):
    by_d = defaultdict(list)
    for t in trs:
        by_d[t["d"]].append(t)
    out = []
    for d in sorted(by_d):
        out.extend(sorted(by_d[d], key=lambda x: x["score"], reverse=True)[:k])
    return out


def main():
    u_raw = json.load(open(UNIVERSE_PATH, "r", encoding="utf-8"))
    u_syms = {x["symbol"] if isinstance(x, dict) else x for x in (u_raw.get("stocks", u_raw) if isinstance(u_raw, dict) else u_raw)}
    tasks = []
    for fp in sorted(glob.glob(os.path.join(OHLCV_1M_DIR, "*.json"))):
        sym = os.path.basename(fp).replace(".json", "")
        if sym in u_syms:
            tasks.append((fp, sym))

    all_dates = set()
    buckets = defaultdict(list)
    with concurrent.futures.ProcessPoolExecutor(max_workers=8) as ex:
        for res in ex.map(process_symbol, tasks, chunksize=8):
            if res is None:
                continue
            vd, sym_out = res
            all_dates.update(vd)
            for k, v in sym_out.items():
                buckets[k].extend(v)

    # Combine OSLER_15M_PDL + PDH
    buckets["OSLER_15M_PD_1.0R"] = buckets["OSLER_15M_PDL_1.0R"] + buckets["OSLER_15M_PDH_1.0R"]

    ds = sorted(all_dates)
    sp = int(len(ds) * 0.55)
    is_d, oos_d = set(ds[:sp]), set(ds[sp:])

    keys = [
        "OSLER_15M_PD_1.0R",
        "OSLER_15M_PD_VWAP",
        "TURTLE_5M_ORB_1.0R",
        "RESIDUAL_5M_VWAP_1.0R",
    ]
    report = {}
    print(f"Dates: {len(ds)} total ({len(is_d)} IS, {len(oos_d)} OOS)")
    for k in keys:
        trs = buckets[k]
        for label, sub in [
            (k, trs),
            (f"{k}_TOP1", cap_top_k(trs, 1)),
            (f"{k}_HTF_TOP1", cap_top_k([t for t in trs if t["htf"]], 1)),
            (f"{k}_LONG_TOP1", cap_top_k([t for t in trs if t["side"] == "LONG"], 1)),
        ]:
            all_s = summarize(sub, len(ds))
            is_s = summarize([t for t in sub if t["d"] in is_d], len(is_d))
            oos_s = summarize([t for t in sub if t["d"] in oos_d], len(oos_d))
            report[label] = {"all": all_s, "is": is_s, "oos": oos_s}
            print(
                f"{label:28s} | ALL N={all_s['n']:5d} ({all_s['pw']:5.2f}/wk) WR={all_s['wr']:5.2f}% PF={all_s['pf']:4.2f} E(R)={all_s['exp']:+.4f}"
                f" | IS PF={is_s['pf']:4.2f} | OOS N={oos_s['n']:4d} WR={oos_s['wr']:5.2f}% PF={oos_s['pf']:4.2f} E(R)={oos_s['exp']:+.4f}"
            )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": len(ds), "is_dates": len(is_d), "oos_dates": len(oos_d), "variants": report}, f, indent=2)


if __name__ == "__main__":
    main()
