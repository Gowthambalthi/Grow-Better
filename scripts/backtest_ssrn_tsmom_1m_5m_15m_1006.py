"""Backtest: SSRN Intraday Time-Series Momentum on 1m, 5m, and 15m Timeframes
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
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn_tsmom_1m_5m_15m_1006.json")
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
        tot = hh * 60 + mm
        # Align to 09:15 market open
        off = tot - (9 * 60 + 15)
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

    # Liquidity filter on recent 20 days
    d_vols = [sum(b["v"] for b in by_day_1m[d]) for d in days[-20:]]
    d_tovs = [sum(b["c"] * b["v"] for b in by_day_1m[d]) / 1e7 for d in days[-20:]]
    if statistics.mean(d_vols) < 500_000 or statistics.mean(d_tovs) < 25.0:
        return None

    by_day_5m = {d: resample_day(by_day_1m[d], 5) for d in days}
    by_day_15m = {d: resample_day(by_day_1m[d], 15) for d in days}

    add_indicators(days, by_day_1m)
    add_indicators(days, by_day_5m)
    add_indicators(days, by_day_15m)

    out = defaultdict(list)
    valid_dates = []

    for d in days[5:]:
        b1 = by_day_1m[d]
        b5 = by_day_5m[d]
        b15 = by_day_15m[d]
        if len(b1) < 100 or len(b5) < 30 or len(b15) < 12:
            continue
        valid_dates.append(d)

        # --- 1M: First 5m impulse (09:15-09:19) -> enter at 09:20 ---
        if len(b1) >= 6 and b1[0]["o"] > 0 and b1[4]["atr"] > 0:
            r5 = (b1[4]["c"] - b1[0]["o"]) / b1[0]["o"]
            vol_sum = sum(b1[k]["v"] for k in range(5))
            v20_sum = sum(b1[k]["v20"] for k in range(5))
            rvol = vol_sum / v20_sum if v20_sum > 0 else 0.0
            side = "LONG" if r5 > 0 else "SHORT"
            vwap_ok = (b1[4]["c"] > b1[4]["vwap"]) if side == "LONG" else (b1[4]["c"] < b1[4]["vwap"])
            if abs(r5) >= 0.008 and rvol >= 2.0 and vwap_ok:
                ep = b1[4]["c"]
                sl = (ep - 2.0 * b1[4]["atr"]) if side == "LONG" else (ep + 2.0 * b1[4]["atr"])
                rp = abs(ep - sl) / ep
                if 0.002 <= rp <= 0.02:
                    tgt1 = (ep + (ep - sl)) if side == "LONG" else (ep - (sl - ep))
                    tgt15 = (ep + 1.5 * (ep - sl)) if side == "LONG" else (ep - 1.5 * (sl - ep))
                    r1 = sim_bars(b1, 5, side, ep, sl, tgt1)
                    r15 = sim_bars(b1, 5, side, ep, sl, tgt15)
                    if r1 is not None:
                        out["1M_OPEN5_1.0R"].append({"d": d, "sym": sym, "side": side, "r": r1, "score": abs(r5) * rvol})
                    if r15 is not None:
                        out["1M_OPEN5_1.5R"].append({"d": d, "sym": sym, "side": side, "r": r15, "score": abs(r5) * rvol})

        # --- 1M: Rolling 5-bar momentum burst (09:20-14:00) ---
        for i in range(5, len(b1) - 30):
            cur = b1[i]
            if not ("09:20" <= cur["t"] <= "14:00"):
                continue
            prev = b1[i - 5]
            if prev["c"] <= 0 or cur["atr"] <= 0 or cur["v20"] <= 0:
                continue
            ret5 = (cur["c"] - prev["c"]) / prev["c"]
            rvol = cur["v"] / cur["v20"]
            rng = cur["h"] - cur["l"]
            if rng <= 0 or abs(cur["c"] - cur["o"]) < 0.6 * rng:
                continue
            side = "LONG" if ret5 > 0 else "SHORT"
            vwap_ok = (cur["c"] > cur["vwap"]) if side == "LONG" else (cur["c"] < cur["vwap"])
            if abs(ret5) >= 0.01 and rvol >= 3.0 and vwap_ok:
                ep = cur["c"]
                sl = (ep - 2.0 * cur["atr"]) if side == "LONG" else (ep + 2.0 * cur["atr"])
                rp = abs(ep - sl) / ep
                if 0.002 <= rp <= 0.02:
                    tgt1 = (ep + (ep - sl)) if side == "LONG" else (ep - (sl - ep))
                    r1 = sim_bars(b1, i + 1, side, ep, sl, tgt1)
                    if r1 is not None:
                        out["1M_BURST_1.0R"].append({"d": d, "sym": sym, "side": side, "r": r1, "score": abs(ret5) * rvol})
                break

        # --- 5M: First 5m bar TSMOM (09:15) ---
        c0 = b5[0]
        if c0["o"] > 0 and c0["atr"] > 0 and c0["v20"] > 0:
            r5m = (c0["c"] - c0["o"]) / c0["o"]
            rvol = c0["v"] / c0["v20"]
            rng = c0["h"] - c0["l"]
            side = "LONG" if r5m > 0 else "SHORT"
            vwap_ok = (c0["c"] > c0["vwap"]) if side == "LONG" else (c0["c"] < c0["vwap"])
            if rng > 0 and abs(c0["c"] - c0["o"]) >= 0.6 * rng and abs(r5m) >= 0.008 and rvol >= 2.0 and vwap_ok:
                ep = c0["c"]
                sl = (c0["l"] - 0.2 * c0["atr"]) if side == "LONG" else (c0["h"] + 0.2 * c0["atr"])
                rp = abs(ep - sl) / ep
                if 0.003 <= rp <= 0.025:
                    tgt1 = (ep + (ep - sl)) if side == "LONG" else (ep - (sl - ep))
                    tgt15 = (ep + 1.5 * (ep - sl)) if side == "LONG" else (ep - 1.5 * (sl - ep))
                    r1 = sim_bars(b5, 1, side, ep, sl, tgt1)
                    r15 = sim_bars(b5, 1, side, ep, sl, tgt15)
                    if r1 is not None:
                        out["5M_OPEN1_1.0R"].append({"d": d, "sym": sym, "side": side, "r": r1, "score": abs(r5m) * rvol})
                    if r15 is not None:
                        out["5M_OPEN1_1.5R"].append({"d": d, "sym": sym, "side": side, "r": r15, "score": abs(r5m) * rvol})

        # --- 5M: Rolling 3-bar (15m) TSMOM (09:30-14:00) ---
        for i in range(3, len(b5) - 6):
            cur = b5[i]
            if not ("09:30" <= cur["t"] <= "14:00"):
                continue
            prev = b5[i - 3]
            if prev["c"] <= 0 or cur["atr"] <= 0 or cur["v20"] <= 0:
                continue
            ret3 = (cur["c"] - prev["c"]) / prev["c"]
            rvol = cur["v"] / cur["v20"]
            rng = cur["h"] - cur["l"]
            side = "LONG" if ret3 > 0 else "SHORT"
            vwap_ok = (cur["c"] > cur["vwap"]) if side == "LONG" else (cur["c"] < cur["vwap"])
            if rng > 0 and abs(cur["c"] - cur["o"]) >= 0.55 * rng and abs(ret3) >= 0.012 and rvol >= 2.5 and vwap_ok:
                ep = cur["c"]
                sl = (ep - 1.5 * cur["atr"]) if side == "LONG" else (ep + 1.5 * cur["atr"])
                rp = abs(ep - sl) / ep
                if 0.003 <= rp <= 0.025:
                    tgt1 = (ep + (ep - sl)) if side == "LONG" else (ep - (sl - ep))
                    r1 = sim_bars(b5, i + 1, side, ep, sl, tgt1)
                    if r1 is not None:
                        out["5M_ROLL3_1.0R"].append({"d": d, "sym": sym, "side": side, "r": r1, "score": abs(ret3) * rvol})
                break

        # --- 15M: First 15m bar TSMOM (09:15) ---
        f0 = b15[0]
        if f0["o"] > 0 and f0["atr"] > 0 and f0["v20"] > 0:
            r15m = (f0["c"] - f0["o"]) / f0["o"]
            rvol = f0["v"] / f0["v20"]
            rng = f0["h"] - f0["l"]
            side = "LONG" if r15m > 0 else "SHORT"
            vwap_ok = (f0["c"] > f0["vwap"]) if side == "LONG" else (f0["c"] < f0["vwap"])
            if rng > 0 and abs(f0["c"] - f0["o"]) >= 0.6 * rng and abs(r15m) >= 0.01 and rvol >= 2.0 and vwap_ok:
                ep = f0["c"]
                sl = (f0["l"] - 0.2 * f0["atr"]) if side == "LONG" else (f0["h"] + 0.2 * f0["atr"])
                rp = abs(ep - sl) / ep
                if 0.003 <= rp <= 0.025:
                    tgt1 = (ep + (ep - sl)) if side == "LONG" else (ep - (sl - ep))
                    tgt15 = (ep + 1.5 * (ep - sl)) if side == "LONG" else (ep - 1.5 * (sl - ep))
                    r1 = sim_bars(b15, 1, side, ep, sl, tgt1)
                    r15 = sim_bars(b15, 1, side, ep, sl, tgt15)
                    if r1 is not None:
                        out["15M_OPEN1_1.0R"].append({"d": d, "sym": sym, "side": side, "r": r1, "score": abs(r15m) * rvol})
                    if r15 is not None:
                        out["15M_OPEN1_1.5R"].append({"d": d, "sym": sym, "side": side, "r": r15, "score": abs(r15m) * rvol})

        # --- 15M: Rolling 2-bar (30m) TSMOM (09:45-13:30) ---
        for i in range(2, len(b15) - 2):
            cur = b15[i]
            if not ("09:45" <= cur["t"] <= "13:30"):
                continue
            prev = b15[i - 2]
            if prev["c"] <= 0 or cur["atr"] <= 0 or cur["v20"] <= 0:
                continue
            ret2 = (cur["c"] - prev["c"]) / prev["c"]
            rvol = cur["v"] / cur["v20"]
            rng = cur["h"] - cur["l"]
            side = "LONG" if ret2 > 0 else "SHORT"
            vwap_ok = (cur["c"] > cur["vwap"]) if side == "LONG" else (cur["c"] < cur["vwap"])
            if rng > 0 and abs(cur["c"] - cur["o"]) >= 0.55 * rng and abs(ret2) >= 0.015 and rvol >= 2.0 and vwap_ok:
                ep = cur["c"]
                sl = (ep - 1.5 * cur["atr"]) if side == "LONG" else (ep + 1.5 * cur["atr"])
                rp = abs(ep - sl) / ep
                if 0.003 <= rp <= 0.025:
                    tgt1 = (ep + (ep - sl)) if side == "LONG" else (ep - (sl - ep))
                    r1 = sim_bars(b15, i + 1, side, ep, sl, tgt1)
                    if r1 is not None:
                        out["15M_ROLL2_1.0R"].append({"d": d, "sym": sym, "side": side, "r": r1, "score": abs(ret2) * rvol})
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

    ds = sorted(all_dates)
    sp = int(len(ds) * 0.55)
    is_d, oos_d = set(ds[:sp]), set(ds[sp:])

    keys = [
        "1M_OPEN5_1.0R", "1M_OPEN5_1.5R", "1M_BURST_1.0R",
        "5M_OPEN1_1.0R", "5M_OPEN1_1.5R", "5M_ROLL3_1.0R",
        "15M_OPEN1_1.0R", "15M_OPEN1_1.5R", "15M_ROLL2_1.0R",
    ]
    report = {}
    print(f"Dates: {len(ds)} total ({len(is_d)} IS, {len(oos_d)} OOS) | Stocks processed: {len(tasks)}")
    for k in keys:
        for label, trs in [(k, buckets[k]), (f"{k}_TOP1", cap_top_k(buckets[k], 1))]:
            all_s = summarize(trs, len(ds))
            is_s = summarize([t for t in trs if t["d"] in is_d], len(is_d))
            oos_s = summarize([t for t in trs if t["d"] in oos_d], len(oos_d))
            report[label] = {"all": all_s, "is": is_s, "oos": oos_s}
            print(
                f"{label:22s} | ALL N={all_s['n']:5d} ({all_s['pw']:5.2f}/wk) WR={all_s['wr']:5.2f}% PF={all_s['pf']:4.2f} E(R)={all_s['exp']:+.4f}"
                f" | OOS N={oos_s['n']:5d} WR={oos_s['wr']:5.2f}% PF={oos_s['pf']:4.2f} E(R)={oos_s['exp']:+.4f}"
            )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": len(ds), "is_dates": len(is_d), "oos_dates": len(oos_d), "variants": report}, f, indent=2)


if __name__ == "__main__":
    main()
