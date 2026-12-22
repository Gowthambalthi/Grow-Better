"""Refined SSRN ORB 1.0R Edge Study (IS vs OOS, Top-1/day ~5 calls/wk)"""
import glob, json, math, os, statistics
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OHLCV_DIR = os.path.join(BASE_DIR, "data", "ohlcv_15m")
UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
MIS_COST = 0.0007


def summarize(trs, days):
    n = len(trs)
    if n == 0:
        return {"n": 0, "pw": 0, "wr": 0, "pf": 0, "exp": 0, "net": 0}
    rs = [t["r"] for t in trs]
    w = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0))
    pf = round(gw / gl, 2) if gl > 0 else 99.0
    m = sum(rs) / n
    se = statistics.stdev(rs) / math.sqrt(n) if n > 1 else 0.0
    return {"n": n, "pw": round(n / max(days / 5.0, 1.0), 2), "wr": round(w / n * 100, 2), "pf": pf, "exp": round(m, 4), "ci": [round(m - 1.96 * se, 4), round(m + 1.96 * se, 4)], "net": round(sum(rs), 2)}


def sim(bars, idx, side, ep, sl, tgt):
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return None
    ex = ep
    for j in range(idx, len(bars)):
        b = bars[j]
        if b["t"] >= "15:00":
            ex = b["c"]; break
        if side == "LONG":
            if b["l"] <= sl: ex = sl; break
            if b["h"] >= tgt: ex = tgt; break
        else:
            if b["h"] >= sl: ex = sl; break
            if b["l"] <= tgt: ex = tgt; break
        ex = b["c"]
    raw = ((ex - ep) / ep) if side == "LONG" else ((ep - ex) / ep)
    return round((raw - MIS_COST) / (risk / ep), 4)


def cap1(trs):
    by_d = defaultdict(list)
    for t in trs: by_d[t["d"]].append(t)
    return [sorted(by_d[d], key=lambda x: x["score"], reverse=True)[0] for d in sorted(by_d)]


def main():
    u_raw = json.load(open(UNIVERSE_PATH, "r", encoding="utf-8"))
    u_syms = {x["symbol"] if isinstance(x, dict) else x for x in (u_raw.get("stocks", u_raw) if isinstance(u_raw, dict) else u_raw)}
    all_dates, raw_trades = set(), []
    for fp in sorted(glob.glob(os.path.join(OHLCV_DIR, "*.json"))):
        sym = os.path.basename(fp).replace(".json", "")
        if sym not in u_syms: continue
        try: candles = json.load(open(fp, "r", encoding="utf-8")).get("candles", [])
        except Exception: continue
        if len(candles) < 100: continue
        by_day = defaultdict(list)
        for c in candles:
            if isinstance(c, (list, tuple)) and len(c) >= 6:
                ts = str(c[0]); d, t = ts[:10], ts[11:16]
                if "09:15" <= t <= "15:15":
                    by_day[d].append({"t": t, "o": float(c[1]), "h": float(c[2]), "l": float(c[3]), "c": float(c[4]), "v": float(c[5])})
        days = sorted(by_day)
        if len(days) < 30: continue
        d_vols = [sum(b["v"] for b in by_day[d]) for d in days]
        d_tovs = [sum(b["c"] * b["v"] for b in by_day[d]) / 1e7 for d in days]
        if statistics.mean(d_vols[-20:]) < 500_000 or statistics.mean(d_tovs[-20:]) < 25.0: continue
        d_cls = [by_day[d][-1]["c"] for d in days]
        ema20, d_ema = {}, None
        for di, d in enumerate(days):
            d_ema = d_cls[di] if d_ema is None else (d_cls[di] * (2/21) + d_ema * (19/21))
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
            if len(cb) < 10: continue
            all_dates.add(cd)
            or_hi, or_lo = cb[0]["h"], cb[0]["l"]
            htf_up = by_day[pd_d][-1]["c"] > ema20[pd_d]
            tpv, cv = 0.0, 0.0
            for b in cb:
                tpv += ((b["h"] + b["l"] + b["c"]) / 3.0) * b["v"]; cv += b["v"]
                b["vwap"] = tpv / cv if cv > 0 else b["c"]
            for i in range(1, len(cb)):
                b = cb[i]
                if not ("09:30" <= b["t"] <= "10:30"): continue
                atr, v20 = b["atr"], b["v20"]
                if atr <= 0 or v20 <= 0 or (b["c"] * b["v"]) < 10_000_000: continue
                vr = b["v"] / v20; rng = b["h"] - b["l"]
                if vr < 2.0 or rng <= 0 or abs(b["c"] - b["o"]) < 0.5 * rng: continue
                lg = (b["c"] > or_hi and b["c"] > b["vwap"] and b["c"] > b["o"])
                sh = (b["c"] < or_lo and b["c"] < b["vwap"] and b["c"] < b["o"])
                if not (lg or sh): continue
                side = "LONG" if lg else "SHORT"
                ep = b["c"]; sl = (b["l"] - 0.2 * atr) if lg else (b["h"] + 0.2 * atr)
                rp = abs(ep - sl) / ep
                if not (0.003 <= rp <= 0.025): continue
                tgt = (ep + 1.0 * (ep - sl)) if lg else (ep - 1.0 * (sl - ep))
                r = sim(cb, i + 1, side, ep, sl, tgt)
                if r is not None:
                    raw_trades.append({"d": cd, "t": b["t"], "side": side, "r": r, "vr": vr, "htf": (htf_up if lg else not htf_up), "score": vr})
                break

    ds = sorted(all_dates); sp = int(len(ds) * 0.55)
    is_d, oos_d = set(ds[:sp]), set(ds[sp:])
    slices = {
        "ALL_2X": raw_trades,
        "LONG_ONLY": [t for t in raw_trades if t["side"] == "LONG"],
        "SHORT_ONLY": [t for t in raw_trades if t["side"] == "SHORT"],
        "HTF_ALIGNED": [t for t in raw_trades if t["htf"]],
        "RVOL_3X": [t for t in raw_trades if t["vr"] >= 3.0],
        "TOP1_DAY_ALL": cap1(raw_trades),
        "TOP1_DAY_LONG": cap1([t for t in raw_trades if t["side"] == "LONG"]),
        "TOP1_DAY_HTF": cap1([t for t in raw_trades if t["htf"]]),
    }
    for nm, trs in slices.items():
        print(f"{nm:16s} | IS: {summarize([t for t in trs if t['d'] in is_d], len(is_d))} | OOS: {summarize([t for t in trs if t['d'] in oos_d], len(oos_d))}")


if __name__ == "__main__":
    main()
