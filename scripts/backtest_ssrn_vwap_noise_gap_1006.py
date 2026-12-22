"""Backtest: 3 SSRN Intraday Equity Papers on 995 Liquid NSE Stocks (572 Days)
1. SSRN 4631351 (Zarattini & Aziz): VWAP Trend-Following / Reclaim + Dynamic VWAP Exit
2. SSRN 4824172 (Zarattini, Aziz & Barbon 2024): Intraday Noise Area Breakout + VWAP Trail
3. SSRN Gap-and-Go (Zarattini & Stamatoudis): High-RVOL Opening Gap + 15m Hold / 5m Pullback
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
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn_vwap_noise_gap_1006.json")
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


def sim_vwap_trail(bars, start_idx, side, ep, sl, exit_time="15:10"):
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
            if b["c"] < b["vwap"]:
                ex = b["c"]
                break
        else:
            if b["h"] >= sl:
                ex = sl
                break
            if b["c"] > b["vwap"]:
                ex = b["c"]
                break
        ex = b["c"]
    raw = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    return round((raw - MIS_COST) / (risk / ep), 4)


def sim_rr(bars, start_idx, side, ep, sl, rr=1.0, exit_time="15:00"):
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return None
    tgt = (ep + rr * risk) if side == "LONG" else (ep - rr * risk)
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
            if b["h"] >= tgt:
                ex = tgt
                break
        else:
            if b["h"] >= sl:
                ex = sl
                break
            if b["l"] <= tgt:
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

    by_day_15m = {d: resample_day(by_day_1m[d], 15) for d in days}
    add_indicators(days, by_day_15m)

    # Daily stats: close, EMA20, Daily ATR14
    d_cls = [by_day_1m[d][-1]["c"] for d in days]
    d_his = [max(b["h"] for b in by_day_1m[d]) for d in days]
    d_los = [min(b["l"] for b in by_day_1m[d]) for d in days]
    ema20, d_ema = {}, None
    datr = {}
    d_trs = []
    for di, d in enumerate(days):
        d_ema = d_cls[di] if d_ema is None else (d_cls[di] * (2 / 21) + d_ema * (19 / 21))
        ema20[d] = d_ema
        pc = d_cls[di - 1] if di > 0 else d_cls[di]
        d_trs.append(max(d_his[di] - d_los[di], abs(d_his[di] - pc), abs(d_los[di] - pc)))
        datr[d] = sum(d_trs[max(0, di - 13):di + 1]) / min(len(d_trs), 14)

    out = defaultdict(list)
    valid_dates = []

    for di in range(15, len(days)):
        pd_d, cd = days[di - 1], days[di]
        b15 = by_day_15m[cd]
        if len(b15) < 12:
            continue
        valid_dates.append(cd)
        prev_c = d_cls[di - 1]
        prev_atr = datr[pd_d]
        htf_up = prev_c > ema20[pd_d]

        # 1) SSRN 4631351: VWAP Reclaim / Trend-Follow on 15m (09:45-13:30)
        for i in range(2, len(b15) - 2):
            b, pb = b15[i], b15[i - 1]
            if not ("09:45" <= b["t"] <= "13:30"):
                continue
            if b["atr"] <= 0 or b["v20"] <= 0:
                continue
            rvol = b["v"] / b["v20"]
            rng = b["h"] - b["l"]
            if rvol < 1.5 or rng <= 0 or abs(b["c"] - b["o"]) < 0.55 * rng:
                continue
            lg = (pb["c"] <= pb["vwap"] and b["c"] > b["vwap"] and b["c"] > b["o"])
            sh = (pb["c"] >= pb["vwap"] and b["c"] < b["vwap"] and b["c"] < b["o"])
            if not (lg or sh):
                continue
            side = "LONG" if lg else "SHORT"
            ep = b["c"]
            sl = (b["l"] - 0.2 * b["atr"]) if lg else (b["h"] + 0.2 * b["atr"])
            rp = abs(ep - sl) / ep
            if 0.003 <= rp <= 0.025:
                r_vt = sim_vwap_trail(b15, i + 1, side, ep, sl)
                r_1r = sim_rr(b15, i + 1, side, ep, sl, 1.0)
                htf_ok = htf_up if lg else (not htf_up)
                if r_vt is not None:
                    out["SSRN4631351_VWAP_TRAIL"].append({"d": cd, "sym": sym, "side": side, "r": r_vt, "score": rvol, "htf": htf_ok})
                if r_1r is not None:
                    out["SSRN4631351_VWAP_1.0R"].append({"d": cd, "sym": sym, "side": side, "r": r_1r, "score": rvol, "htf": htf_ok})
            break

        # 2) SSRN 4824172: Noise Area Breakout (open +/- 0.5*prev_Daily_ATR) + VWAP aligned
        op0 = b15[0]["o"]
        if op0 > 0 and prev_atr > 0:
            up_noise = op0 + 0.5 * prev_atr
            dn_noise = op0 - 0.5 * prev_atr
            for i in range(1, len(b15) - 2):
                b = b15[i]
                if not ("09:30" <= b["t"] <= "12:30"):
                    continue
                if b["atr"] <= 0 or b["v20"] <= 0:
                    continue
                rvol = b["v"] / b["v20"]
                if rvol < 1.5:
                    continue
                lg = (b["c"] > up_noise and b["c"] > b["vwap"] and b["c"] > b["o"])
                sh = (b["c"] < dn_noise and b["c"] < b["vwap"] and b["c"] < b["o"])
                if not (lg or sh):
                    continue
                side = "LONG" if lg else "SHORT"
                ep = b["c"]
                sl = (b["l"] - 0.2 * b["atr"]) if lg else (b["h"] + 0.2 * b["atr"])
                rp = abs(ep - sl) / ep
                if 0.003 <= rp <= 0.025:
                    r_vt = sim_vwap_trail(b15, i + 1, side, ep, sl)
                    r_1r = sim_rr(b15, i + 1, side, ep, sl, 1.0)
                    htf_ok = htf_up if lg else (not htf_up)
                    if r_vt is not None:
                        out["SSRN4824172_NOISE_TRAIL"].append({"d": cd, "sym": sym, "side": side, "r": r_vt, "score": rvol, "htf": htf_ok})
                    if r_1r is not None:
                        out["SSRN4824172_NOISE_1.0R"].append({"d": cd, "sym": sym, "side": side, "r": r_1r, "score": rvol, "htf": htf_ok})
                break

        # 3) SSRN Gap-and-Go (Zarattini & Stamatoudis): |Gap| >= 1.5% + RVOL >= 2.0x on 15m open bar
        if prev_c > 0 and op0 > 0:
            gap = (op0 - prev_c) / prev_c
            f0 = b15[0]
            if abs(gap) >= 0.015 and f0["atr"] > 0 and f0["v20"] > 0:
                rvol0 = f0["v"] / f0["v20"]
                lg = (gap > 0 and f0["c"] > f0["o"] and f0["c"] > f0["vwap"])
                sh = (gap < 0 and f0["c"] < f0["o"] and f0["c"] < f0["vwap"])
                if rvol0 >= 2.0 and (lg or sh):
                    side = "LONG" if lg else "SHORT"
                    ep = f0["c"]
                    sl = (f0["l"] - 0.2 * f0["atr"]) if lg else (f0["h"] + 0.2 * f0["atr"])
                    rp = abs(ep - sl) / ep
                    if 0.003 <= rp <= 0.03:
                        r_1r = sim_rr(b15, 1, side, ep, sl, 1.0)
                        r_vt = sim_vwap_trail(b15, 1, side, ep, sl)
                        htf_ok = htf_up if lg else (not htf_up)
                        if r_1r is not None:
                            out["SSRN_GAP_GO_1.0R"].append({"d": cd, "sym": sym, "side": side, "r": r_1r, "score": abs(gap) * rvol0, "htf": htf_ok})
                        if r_vt is not None:
                            out["SSRN_GAP_GO_TRAIL"].append({"d": cd, "sym": sym, "side": side, "r": r_vt, "score": abs(gap) * rvol0, "htf": htf_ok})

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
        "SSRN4631351_VWAP_TRAIL",
        "SSRN4631351_VWAP_1.0R",
        "SSRN4824172_NOISE_TRAIL",
        "SSRN4824172_NOISE_1.0R",
        "SSRN_GAP_GO_1.0R",
        "SSRN_GAP_GO_TRAIL",
    ]
    report = {}
    print(f"Dates: {len(ds)} total ({len(is_d)} IS, {len(oos_d)} OOS)")
    for k in keys:
        trs = buckets[k]
        for label, sub in [
            (k, trs),
            (f"{k}_TOP1", cap_top_k(trs, 1)),
            (f"{k}_HTF_TOP1", cap_top_k([t for t in trs if t["htf"]], 1)),
        ]:
            all_s = summarize(sub, len(ds))
            is_s = summarize([t for t in sub if t["d"] in is_d], len(is_d))
            oos_s = summarize([t for t in sub if t["d"] in oos_d], len(oos_d))
            report[label] = {"all": all_s, "is": is_s, "oos": oos_s}
            print(
                f"{label:32s} | ALL N={all_s['n']:5d} ({all_s['pw']:5.2f}/wk) WR={all_s['wr']:5.2f}% PF={all_s['pf']:4.2f} E(R)={all_s['exp']:+.4f}"
                f" | IS PF={is_s['pf']:4.2f} | OOS N={oos_s['n']:4d} WR={oos_s['wr']:5.2f}% PF={oos_s['pf']:4.2f} E(R)={oos_s['exp']:+.4f}"
            )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": len(ds), "is_dates": len(is_d), "oos_dates": len(oos_d), "variants": report}, f, indent=2)


if __name__ == "__main__":
    main()
