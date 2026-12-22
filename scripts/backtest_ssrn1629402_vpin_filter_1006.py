"""Backtest: SSRN 1629402 VPIN Toxicity & 5m Order Imbalance Filter
Applied to:
  1. SSRN ORB Stocks-in-Play (15m ORB, 09:30-10:30, RVOL>=2x, VWAP aligned, 1.0R, Top-1/day)
  2. Liquidity Sweep V1 (15m PDH/PDL Sweep, Wick>=70%, 1.0R, Top-2/candle)
Math from McInish, Upson & Wood (SSRN 1629402, pp. 13-14 & Table 3):
  - Bulk Volume Classification: V_B = V * Phi((P_t - P_{t-1}) / sigma_dP), V_S = V - V_B
  - VPIN = sum(|V_B - V_S|) / sum(V) over trailing 25 1m bars (or volume window)
  - 5m Order Imbalance (Ibal) = (BuyVol_5m - SellVol_5m) / (BuyVol_5m + SellVol_5m)
Universe: Full 1,006 liquid NSE stocks (data/ohlcv_1m_full/*.json), 573 days, MIS_COST=0.07%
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
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn1629402_vpin_filter_1006.json")
MIS_COST = 0.0007


def norm_cdf(z):
    if z > 6.0:
        return 1.0
    if z < -6.0:
        return 0.0
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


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


def resample_15m_with_vpin(bars_1m, sigma_dp):
    # Compute 1m bulk buy/sell volume per SSRN 1629402 Eq. (2)
    b1_bvol, b1_svol, b1_tot = [], [], []
    prev_c = bars_1m[0]["o"]
    for b in bars_1m:
        dp = b["c"] - prev_c
        prev_c = b["c"]
        prob = norm_cdf(dp / sigma_dp) if sigma_dp > 0 else 0.5
        vb = b["v"] * prob
        vs = b["v"] - vb
        b1_bvol.append(vb)
        b1_svol.append(vs)
        b1_tot.append(b["v"])

    buckets = {}
    for idx, b in enumerate(bars_1m):
        hh, mm = int(b["t"][:2]), int(b["t"][3:5])
        off = (hh * 60 + mm) - (9 * 60 + 15)
        if off < 0:
            continue
        k = (off // 15) * 15 + (9 * 60 + 15)
        t_lbl = f"{k // 60:02d}:{k % 60:02d}"
        if t_lbl not in buckets:
            buckets[t_lbl] = {"t": t_lbl, "o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "v": b["v"], "end_idx": idx}
        else:
            cur = buckets[t_lbl]
            if b["h"] > cur["h"]:
                cur["h"] = b["h"]
            if b["l"] < cur["l"]:
                cur["l"] = b["l"]
            cur["c"] = b["c"]
            cur["v"] += b["v"]
            cur["end_idx"] = idx

    out = []
    for t_lbl in sorted(buckets):
        cur = buckets[t_lbl]
        ei = cur["end_idx"]
        # VPIN over trailing 30 1m bars, 5m Ibal over trailing 5 1m bars
        s_vp = max(0, ei - 29)
        tot_vp = sum(b1_tot[s_vp:ei + 1])
        vpin = (sum(abs(b1_bvol[j] - b1_svol[j]) for j in range(s_vp, ei + 1)) / tot_vp) if tot_vp > 0 else 0.5
        s_ib = max(0, ei - 4)
        tot_ib = sum(b1_tot[s_ib:ei + 1])
        ibal = (sum(b1_bvol[j] - b1_svol[j] for j in range(s_ib, ei + 1)) / tot_ib) if tot_ib > 0 else 0.0
        cur["vpin"] = round(vpin, 4)
        cur["ibal"] = round(ibal, 4)
        out.append(cur)
    return out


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

    # Estimate sigma_dP over 1m price changes (sample first 5000 bars for speed)
    diffs = []
    sample_bars = [b for d in days[:20] for b in by_day_1m[d]]
    for i in range(1, len(sample_bars)):
        diffs.append(sample_bars[i]["c"] - sample_bars[i - 1]["c"])
    sigma_dp = statistics.stdev(diffs) if len(diffs) > 10 else 1.0
    if sigma_dp <= 0:
        sigma_dp = 1.0

    by_day_15m = {d: resample_15m_with_vpin(by_day_1m[d], sigma_dp) for d in days}

    # Add 15m ATR14, v20, VWAP
    flat = [b for d in days for b in by_day_15m[d]]
    trs, vols = [], []
    for idx, b in enumerate(flat):
        pc = flat[idx - 1]["c"] if idx > 0 else b["o"]
        trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
        vols.append(b["v"])
        b["atr"] = sum(trs[max(0, idx - 13):idx + 1]) / min(len(trs), 14)
        b["v20"] = sum(vols[max(0, idx - 20):idx]) / max(min(idx, 20), 1) if idx > 0 else b["v"]
    for d in days:
        tpv, cv = 0.0, 0.0
        for b in by_day_15m[d]:
            tpv += ((b["h"] + b["l"] + b["c"]) / 3.0) * b["v"]
            cv += b["v"]
            b["vwap"] = tpv / cv if cv > 0 else b["c"]

    orb_trades = []
    sweep_trades = []
    valid_dates = []

    for di in range(5, len(days)):
        pd_d, cd = days[di - 1], days[di]
        cb = by_day_15m[cd]
        pb = by_day_15m[pd_d]
        if len(cb) < 12 or len(pb) < 5:
            continue
        valid_dates.append(cd)
        or_hi, or_lo = cb[0]["h"], cb[0]["l"]
        pdh = max(b["h"] for b in pb)
        pdl = min(b["l"] for b in pb)

        # 1) SSRN ORB Stocks-in-Play
        for i in range(1, len(cb)):
            b = cb[i]
            if not ("09:30" <= b["t"] <= "10:30"):
                continue
            atr, v20 = b["atr"], b["v20"]
            if atr <= 0 or v20 <= 0 or (b["c"] * b["v"]) < 10_000_000:
                continue
            vr = b["v"] / v20
            rng = b["h"] - b["l"]
            if vr < 2.0 or rng <= 0 or abs(b["c"] - b["o"]) < 0.5 * rng:
                continue
            lg = (b["c"] > or_hi and b["c"] > b["vwap"] and b["c"] > b["o"])
            sh = (b["c"] < or_lo and b["c"] < b["vwap"] and b["c"] < b["o"])
            if not (lg or sh):
                continue
            side = "LONG" if lg else "SHORT"
            ep = b["c"]
            sl = (b["l"] - 0.2 * atr) if lg else (b["h"] + 0.2 * atr)
            rp = abs(ep - sl) / ep
            if 0.003 <= rp <= 0.025:
                tgt = (ep + (ep - sl)) if lg else (ep - (sl - ep))
                r = sim_bars(cb, i + 1, side, ep, sl, tgt)
                if r is not None:
                    ibal_ok = (b["ibal"] >= 0.15) if lg else (b["ibal"] <= -0.15)
                    orb_trades.append({
                        "d": cd, "t": b["t"], "side": side, "r": r, "score": vr,
                        "vpin": b["vpin"], "ibal_ok": ibal_ok
                    })
            break

        # 2) Liquidity Sweep V1 (Base Wick >= 70% + 1.0R)
        for i in range(1, len(cb) - 1):
            b = cb[i]
            if not ("09:30" <= b["t"] <= "11:30"):
                continue
            atr, v20 = b["atr"], b["v20"]
            rng = b["h"] - b["l"]
            if atr <= 0 or v20 <= 0 or rng <= 0:
                continue
            vr = b["v"] / v20
            if vr < 1.2:
                continue
            if b["l"] < pdl and b["c"] > pdl:
                lw = (min(b["o"], b["c"]) - b["l"]) / rng
                if lw >= 0.70:
                    ep = b["c"]
                    sl = b["l"] - 0.15 * atr
                    rp = (ep - sl) / ep
                    if 0.003 <= rp <= 0.025:
                        r = sim_bars(cb, i + 1, "LONG", ep, sl, ep + (ep - sl))
                        if r is not None:
                            sweep_trades.append({
                                "d": cd, "t": b["t"], "side": "LONG", "r": r, "score": lw * vr,
                                "vpin": b["vpin"], "ibal_ok": b["ibal"] >= 0.10
                            })
                    break
            elif b["h"] > pdh and b["c"] < pdh:
                uw = (b["h"] - max(b["o"], b["c"])) / rng
                if uw >= 0.70:
                    ep = b["c"]
                    sl = b["h"] + 0.15 * atr
                    rp = (sl - ep) / ep
                    if 0.003 <= rp <= 0.025:
                        r = sim_bars(cb, i + 1, "SHORT", ep, sl, ep - (sl - ep))
                        if r is not None:
                            sweep_trades.append({
                                "d": cd, "t": b["t"], "side": "SHORT", "r": r, "score": uw * vr,
                                "vpin": b["vpin"], "ibal_ok": b["ibal"] <= -0.10
                            })
                    break

    return valid_dates, orb_trades, sweep_trades


def cap_top_k_day(trs, k=1):
    by_d = defaultdict(list)
    for t in trs:
        by_d[t["d"]].append(t)
    out = []
    for d in sorted(by_d):
        out.extend(sorted(by_d[d], key=lambda x: x["score"], reverse=True)[:k])
    return out


def cap_top_k_candle(trs, k=2):
    by_dt = defaultdict(list)
    for t in trs:
        by_dt[(t["d"], t["t"])].append(t)
    out = []
    for key in sorted(by_dt):
        out.extend(sorted(by_dt[key], key=lambda x: x["score"], reverse=True)[:k])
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
    orb_all, sweep_all = [], []
    with concurrent.futures.ProcessPoolExecutor(max_workers=8) as ex:
        for res in ex.map(process_symbol, tasks, chunksize=8):
            if res is None:
                continue
            vd, ot, st = res
            all_dates.update(vd)
            orb_all.extend(ot)
            sweep_all.extend(st)

    ds = sorted(all_dates)
    sp = int(len(ds) * 0.55)
    is_d, oos_d = set(ds[:sp]), set(ds[sp:])

    variants = {
        "ORB_BASE_TOP1": cap_top_k_day(orb_all, 1),
        "ORB_VPIN_LOW_LT50_TOP1": cap_top_k_day([t for t in orb_all if t["vpin"] < 0.50], 1),
        "ORB_VPIN_HIGH_GE45_TOP1": cap_top_k_day([t for t in orb_all if t["vpin"] >= 0.45], 1),
        "ORB_IBAL_ALIGNED_TOP1": cap_top_k_day([t for t in orb_all if t["ibal_ok"]], 1),
        "ORB_VPIN_LT50_IBAL_TOP1": cap_top_k_day([t for t in orb_all if t["vpin"] < 0.50 and t["ibal_ok"]], 1),
        "SWEEP_V1_BASE": cap_top_k_candle(sweep_all, 2),
        "SWEEP_V1_VPIN_LT50": cap_top_k_candle([t for t in sweep_all if t["vpin"] < 0.50], 2),
        "SWEEP_V1_IBAL_ALIGNED": cap_top_k_candle([t for t in sweep_all if t["ibal_ok"]], 2),
        "SWEEP_V1_VPIN_LT50_IBAL": cap_top_k_candle([t for t in sweep_all if t["vpin"] < 0.50 and t["ibal_ok"]], 2),
    }

    report = {}
    print(f"Dates: {len(ds)} total ({len(is_d)} IS, {len(oos_d)} OOS)")
    for name, trs in variants.items():
        all_s = summarize(trs, len(ds))
        is_s = summarize([t for t in trs if t["d"] in is_d], len(is_d))
        oos_s = summarize([t for t in trs if t["d"] in oos_d], len(oos_d))
        report[name] = {"all": all_s, "is": is_s, "oos": oos_s}
        print(
            f"{name:26s} | ALL N={all_s['n']:4d} ({all_s['pw']:5.2f}/wk) WR={all_s['wr']:5.2f}% PF={all_s['pf']:4.2f} E(R)={all_s['exp']:+.4f}"
            f" | IS PF={is_s['pf']:4.2f} | OOS N={oos_s['n']:4d} WR={oos_s['wr']:5.2f}% PF={oos_s['pf']:4.2f} E(R)={oos_s['exp']:+.4f}"
        )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": len(ds), "is_dates": len(is_d), "oos_dates": len(oos_d), "variants": report}, f, indent=2)


if __name__ == "__main__":
    main()
