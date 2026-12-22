"""Backtest: SSRN Intraday Time-Series Momentum (Gao et al. 2018 / Li-Sakkas-Urquhart / Zarattini)
Universe: Full 1,006 liquid NSE stocks (data/universe_filtered.json + data/ohlcv_15m/*.json)
Cost: MIS_COST = 0.0007 (0.07% round-trip NSE intraday brokerage+STT+exchange+stamp+slippage)
Split: In-Sample (first 55% dates) vs Out-of-Sample (last 45% dates)
"""
import glob
import json
import math
import os
import statistics
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHLCV_DIR = os.path.join(BASE_DIR, "data", "ohlcv_15m")
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn_intraday_tsmom_1006.json")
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


def sim_sl_tgt(bars, start_idx, side, ep, sl, tgt, exit_time="15:00"):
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


def sim_window(bars, entry_t, exit_t, side, atr_ref):
    ep = None
    ex = None
    for b in bars:
        if b["t"] == entry_t and ep is None:
            ep = b["o"]
        if b["t"] >= exit_t and ep is not None:
            ex = b["c"]
            break
    if ep is None or ex is None or ep <= 0 or atr_ref <= 0:
        return None
    raw = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    risk_pct = atr_ref / ep
    if risk_pct <= 0:
        return None
    return round((raw - MIS_COST) / risk_pct, 4)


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
    all_dates = set()
    buckets = defaultdict(list)

    for fp in sorted(glob.glob(os.path.join(OHLCV_DIR, "*.json"))):
        sym = os.path.basename(fp).replace(".json", "")
        if sym not in u_syms:
            continue
        try:
            candles = json.load(open(fp, "r", encoding="utf-8")).get("candles", [])
        except Exception:
            continue
        if len(candles) < 100:
            continue

        by_day = defaultdict(list)
        for c in candles:
            if isinstance(c, (list, tuple)) and len(c) >= 6:
                ts = str(c[0])
                d, t = ts[:10], ts[11:16]
                if "09:15" <= t <= "15:15":
                    by_day[d].append({
                        "t": t, "o": float(c[1]), "h": float(c[2]),
                        "l": float(c[3]), "c": float(c[4]), "v": float(c[5])
                    })
        days = sorted(by_day)
        if len(days) < 30:
            continue
        d_vols = [sum(b["v"] for b in by_day[d]) for d in days]
        d_tovs = [sum(b["c"] * b["v"] for b in by_day[d]) / 1e7 for d in days]
        if statistics.mean(d_vols[-20:]) < 500_000 or statistics.mean(d_tovs[-20:]) < 25.0:
            continue

        d_cls = [by_day[d][-1]["c"] for d in days]
        ema20, d_ema = {}, None
        for di, d in enumerate(days):
            d_ema = d_cls[di] if d_ema is None else (d_cls[di] * (2 / 21) + d_ema * (19 / 21))
            ema20[d] = d_ema

        flat = [(d, b) for d in days for b in by_day[d]]
        trs, vols = [], []
        for idx, (d, b) in enumerate(flat):
            pc = flat[idx - 1][1]["c"] if idx > 0 else b["o"]
            trs.append(max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)))
            vols.append(b["v"])
            b["atr"] = sum(trs[max(0, idx - 13):idx + 1]) / min(len(trs), 14)
            b["v20"] = sum(vols[max(0, idx - 20):idx]) / max(min(idx, 20), 1) if idx > 0 else b["v"]

        for di in range(1, len(days)):
            pd_d, cd = days[di - 1], days[di]
            cb = by_day[cd]
            if len(cb) < 16:
                continue
            all_dates.add(cd)
            htf_up = by_day[pd_d][-1]["c"] > ema20[pd_d]
            tpv, cv = 0.0, 0.0
            for b in cb:
                tpv += ((b["h"] + b["l"] + b["c"]) / 3.0) * b["v"]
                cv += b["v"]
                b["vwap"] = tpv / cv if cv > 0 else b["c"]

            # 1) Gao et al. (2018) Classic: First 30m (09:15-09:45) return -> Last 45m (14:30-15:15)
            b_open = cb[0]
            b_0930 = cb[1] if len(cb) > 1 and cb[1]["t"] == "09:30" else None
            if b_0930 and b_open["o"] > 0 and b_0930["atr"] > 0:
                r_30m = (b_0930["c"] - b_open["o"]) / b_open["o"]
                if abs(r_30m) >= 0.01:
                    side = "LONG" if r_30m > 0 else "SHORT"
                    r_late = sim_window(cb, "14:30", "15:15", side, b_0930["atr"])
                    if r_late is not None:
                        buckets["GAO_30M_TO_LAST45"].append({"d": cd, "sym": sym, "side": side, "r": r_late, "score": abs(r_30m)})

            # 2) First 60m (09:15-10:15) return -> Last 45m (14:30-15:15)
            idx_1000 = next((idx for idx, b in enumerate(cb) if b["t"] == "10:00"), None)
            if idx_1000 is not None and b_open["o"] > 0:
                b_10 = cb[idx_1000]
                r_60m = (b_10["c"] - b_open["o"]) / b_open["o"]
                if abs(r_60m) >= 0.012 and b_10["atr"] > 0:
                    side = "LONG" if r_60m > 0 else "SHORT"
                    r_late = sim_window(cb, "14:30", "15:15", side, b_10["atr"])
                    if r_late is not None:
                        buckets["GAO_60M_TO_LAST45"].append({"d": cd, "sym": sym, "side": side, "r": r_late, "score": abs(r_60m)})

                    # 3) Zarattini / Intraday TSMOM Continuation: 10:15 -> 15:00 with VWAP + RVOL >= 1.5x + SL/Target
                    morn_vol = sum(cb[k]["v"] for k in range(idx_1000 + 1))
                    avg_morn_v20 = sum(cb[k]["v20"] for k in range(idx_1000 + 1))
                    rvol_morn = (morn_vol / avg_morn_v20) if avg_morn_v20 > 0 else 0.0
                    vwap_ok = (b_10["c"] > b_10["vwap"]) if side == "LONG" else (b_10["c"] < b_10["vwap"])
                    htf_ok = htf_up if side == "LONG" else (not htf_up)
                    if rvol_morn >= 1.5 and vwap_ok and idx_1000 + 1 < len(cb):
                        ep = b_10["c"]
                        atr = b_10["atr"]
                        sl = (ep - 1.5 * atr) if side == "LONG" else (ep + 1.5 * atr)
                        rp = abs(ep - sl) / ep
                        if 0.004 <= rp <= 0.03:
                            score = abs(r_60m) * rvol_morn
                            r_1r = sim_sl_tgt(cb, idx_1000 + 1, side, ep, sl, ep + (ep - sl) if side == "LONG" else ep - (sl - ep))
                            r_15r = sim_sl_tgt(cb, idx_1000 + 1, side, ep, sl, ep + 1.5 * (ep - sl) if side == "LONG" else ep - 1.5 * (sl - ep))
                            r_eod = sim_sl_tgt(cb, idx_1000 + 1, side, ep, sl, None)
                            if r_1r is not None:
                                buckets["TSMOM_1H_VWAP_1.0R"].append({"d": cd, "sym": sym, "side": side, "r": r_1r, "score": score, "htf": htf_ok})
                            if r_15r is not None:
                                buckets["TSMOM_1H_VWAP_1.5R"].append({"d": cd, "sym": sym, "side": side, "r": r_15r, "score": score, "htf": htf_ok})
                            if r_eod is not None:
                                buckets["TSMOM_1H_VWAP_EOD"].append({"d": cd, "sym": sym, "side": side, "r": r_eod, "score": score, "htf": htf_ok})

            # 4) First 30m (09:45) Continuation -> 15:00 with RVOL >= 1.5x + VWAP
            if b_0930 and b_open["o"] > 0 and b_0930["atr"] > 0:
                r_30m = (b_0930["c"] - b_open["o"]) / b_open["o"]
                rvol_30 = ((b_open["v"] + b_0930["v"]) / max(b_open["v20"] + b_0930["v20"], 1.0))
                side = "LONG" if r_30m > 0 else "SHORT"
                vwap_ok = (b_0930["c"] > b_0930["vwap"]) if side == "LONG" else (b_0930["c"] < b_0930["vwap"])
                htf_ok = htf_up if side == "LONG" else (not htf_up)
                if abs(r_30m) >= 0.01 and rvol_30 >= 1.5 and vwap_ok and len(cb) > 2:
                    ep = b_0930["c"]
                    atr = b_0930["atr"]
                    sl = (ep - 1.5 * atr) if side == "LONG" else (ep + 1.5 * atr)
                    rp = abs(ep - sl) / ep
                    if 0.004 <= rp <= 0.03:
                        score = abs(r_30m) * rvol_30
                        r_1r = sim_sl_tgt(cb, 2, side, ep, sl, ep + (ep - sl) if side == "LONG" else ep - (sl - ep))
                        r_eod = sim_sl_tgt(cb, 2, side, ep, sl, None)
                        if r_1r is not None:
                            buckets["TSMOM_30M_VWAP_1.0R"].append({"d": cd, "sym": sym, "side": side, "r": r_1r, "score": score, "htf": htf_ok})
                        if r_eod is not None:
                            buckets["TSMOM_30M_VWAP_EOD"].append({"d": cd, "sym": sym, "side": side, "r": r_eod, "score": score, "htf": htf_ok})

    ds = sorted(all_dates)
    sp = int(len(ds) * 0.55)
    is_d, oos_d = set(ds[:sp]), set(ds[sp:])

    report_variants = {}
    ordered_keys = [
        ("GAO_30M_TO_LAST45", buckets["GAO_30M_TO_LAST45"]),
        ("GAO_30M_LAST45_TOP1", cap_top_k(buckets["GAO_30M_TO_LAST45"], 1)),
        ("GAO_60M_TO_LAST45", buckets["GAO_60M_TO_LAST45"]),
        ("GAO_60M_LAST45_TOP1", cap_top_k(buckets["GAO_60M_TO_LAST45"], 1)),
        ("TSMOM_1H_VWAP_1.0R", buckets["TSMOM_1H_VWAP_1.0R"]),
        ("TSMOM_1H_VWAP_1.0R_TOP1", cap_top_k(buckets["TSMOM_1H_VWAP_1.0R"], 1)),
        ("TSMOM_1H_VWAP_1.0R_HTF_TOP1", cap_top_k([t for t in buckets["TSMOM_1H_VWAP_1.0R"] if t["htf"]], 1)),
        ("TSMOM_1H_VWAP_1.5R_TOP1", cap_top_k(buckets["TSMOM_1H_VWAP_1.5R"], 1)),
        ("TSMOM_1H_VWAP_EOD_TOP1", cap_top_k(buckets["TSMOM_1H_VWAP_EOD"], 1)),
        ("TSMOM_30M_VWAP_1.0R_TOP1", cap_top_k(buckets["TSMOM_30M_VWAP_1.0R"], 1)),
        ("TSMOM_30M_VWAP_EOD_TOP1", cap_top_k(buckets["TSMOM_30M_VWAP_EOD"], 1)),
    ]

    print(f"Dates: {len(ds)} total ({len(is_d)} IS, {len(oos_d)} OOS)")
    for name, trs in ordered_keys:
        is_s = summarize([t for t in trs if t["d"] in is_d], len(is_d))
        oos_s = summarize([t for t in trs if t["d"] in oos_d], len(oos_d))
        all_s = summarize(trs, len(ds))
        report_variants[name] = {"all": all_s, "is": is_s, "oos": oos_s}
        print(
            f"{name:28s} | ALL N={all_s['n']:5d} ({all_s['pw']:5.2f}/wk) WR={all_s['wr']:5.2f}% PF={all_s['pf']:4.2f} E(R)={all_s['exp']:+.4f}"
            f" | OOS N={oos_s['n']:4d} WR={oos_s['wr']:5.2f}% PF={oos_s['pf']:4.2f} E(R)={oos_s['exp']:+.4f}"
        )

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"dates": len(ds), "is_dates": len(is_d), "oos_dates": len(oos_d), "variants": report_variants}, f, indent=2)


if __name__ == "__main__":
    main()
