"""Expiry-day stock-futures strategies on the 204 F&O names (15-minute real tape).

Universe: 204 F&O symbols in data/ohlcv_15m, 128 sessions, 2026-03-27 -> 2026-10-01,
expiry days = the 25 Tuesdays in that window (NSE weekly expiry weekday since Sep 2025).
All exits are futures-level (no option pricing): stop first, 2R target, 15:15 exit,
0.06% round-trip cost charged in R, one trade per symbol per day per strategy.

Five strategies, each reported on ALL days and on EXPIRY days only:
  S1 ORB15       break of the 09:15-09:30 range, entry at next 15m bar open; stop other side.
  S2 SWEEP_PDH   bar high > yesterday high, close back below, upper wick >= 50%; short.
  S3 GAP_GO      open gap >= 1% vs yesterday close; break of first 15m high/low; 2R.
  S4 MOM_1H      09:15-10:15 close in top/bottom 25% of that hour's range -> follow.
  S5 ORB30       09:15-09:45 range break, entry next bar; stop other side.

Output: data/fno_stock_expiry_results.json
"""

import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIR15 = ROOT / "data/ohlcv_15m"
FNO = ROOT / "data/fno_underlyings.json"
OUT = ROOT / "data/fno_stock_expiry_results.json"
COST = 0.0006
SPLIT = "2026-07-01"
EXPIRY_CHANGE = "2025-09-01"


def is_expiry(d):
    import datetime
    wd = datetime.date.fromisoformat(d).weekday()
    return (wd == 1) if d >= EXPIRY_CHANGE else (wd == 3)


def wilson(w, n):
    if n == 0:
        return [0.0, 0.0]
    z = 1.96
    p = w / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return [round(max(0, c - h) * 100, 2), round(min(1, c + h) * 100, 2)]


def summarize(trs):
    n = len(trs)
    if n == 0:
        return {"n": 0}
    rs = [t["r"] for t in trs]
    wins = sum(1 for r in rs if r > 0)
    gw = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r < 0)) or 1e-9
    m = statistics.mean(rs)
    se = (statistics.stdev(rs) / math.sqrt(n)) if n > 1 else 0.0
    return {"n": n, "wr": round(wins / n * 100, 1), "wr_ci": wilson(wins, n),
            "pf": round(gw / gl, 2), "er": round(m, 4),
            "er_ci": [round(m - 1.96 * se, 4), round(m + 1.96 * se, 4)],
            "net_r": round(sum(rs), 2)}


def sim(bars, start, side, ep, sl, rp):
    if rp <= 0 or start >= len(bars):
        return None
    dist = max(2.0 * rp * ep, ep * 0.006)
    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
    exit_px = bars[-1][4]
    for b in bars[start:]:
        t, o, h, l, c = b
        if side == "SHORT":
            if h >= sl:
                exit_px = sl
                break
            if l <= tgt:
                exit_px = tgt
                break
        else:
            if l <= sl:
                exit_px = sl
                break
            if h >= tgt:
                exit_px = tgt
                break
        exit_px = c
    raw = ((ep - exit_px) / ep) if side == "SHORT" else ((exit_px - ep) / ep)
    return (raw - COST) / rp


def main():
    syms = json.loads(FNO.read_text(encoding="utf-8")).get("symbols", [])
    files = [p for p in sorted(DIR15.glob("*.json")) if p.stem in set(syms)]
    buckets = defaultdict(list)  # (name, scope) -> trades
    all_dates = set()

    for fp in files:
        try:
            raw = json.loads(fp.read_text(encoding="utf-8"))
            candles = raw.get("candles", raw)
        except Exception:
            continue
        if not candles or len(candles) < 200:
            continue
        by_day = defaultdict(list)
        for c in candles:
            ts = str(c[0])
            d, t = ts[:10], ts[11:16]
            if "09:15" <= t <= "15:15":
                by_day[d].append((t, float(c[1]), float(c[2]), float(c[3]), float(c[4])))
        days = sorted(by_day)
        if len(days) < 25:
            continue
        for d in days:
            by_day[d].sort()
        # ATR14 on daily-ish 15m series, previous 14 bars of same day only is too thin -> use prior day ATR estimate
        # Instead use the day's first bars and the prior day's 15m range mean as ATR proxy.
        for di in range(1, len(days)):
            d = days[di]
            prev = days[di - 1]
            bars = by_day[d]
            pb = by_day[prev]
            if len(bars) < 8 or len(pb) < 8:
                continue
            all_dates.add(d)
            pdh = max(b[2] for b in pb)
            pdl = min(b[3] for b in pb)
            pdc = pb[-1][4]
            atr = max(1e-9, statistics.mean(max(b[2] - b[3], 0.0) for b in pb[-8:]))
            exp = is_expiry(d)
            taken = set()
            times = [b[0] for b in bars]

            def add(name, start, side, ep, sl, rp):
                if name in taken:
                    return
                r = sim(bars, start, side, ep, sl, rp)
                if r is None:
                    return
                rec = {"date": d, "sym": fp.stem, "r": r}
                buckets[(name, "all")].append(rec)
                if exp:
                    buckets[(name, "expiry")].append(rec)
                taken.add(name)

            # S1 ORB15: range of first bar (09:15), break on close by 12:00, entry next bar open
            b0 = bars[0]
            if b0[0] == "09:15":
                ohi, olo = b0[2], b0[3]
                for i in range(1, min(len(bars) - 1, 36)):
                    t, o, h, l, c = bars[i]
                    if t > "12:00":
                        break
                    ep = bars[i + 1][1]
                    if c > ohi and ep > ohi:
                        sl = olo
                        add("S1_ORB15", i + 1, "LONG", ep, sl, (ep - sl) / ep)
                        break
                    if c < olo and ep < olo:
                        sl = ohi
                        add("S1_ORB15", i + 1, "SHORT", ep, sl, (sl - ep) / ep)
                        break

            # S2 SWEEP_PDH short / SWEEP_PDL long
            for i in range(1, len(bars) - 1):
                t, o, h, l, c = bars[i]
                if not ("09:30" <= t <= "14:00"):
                    continue
                rng = h - l
                if rng <= 0:
                    continue
                if h > pdh and c < pdh:
                    upw = (h - max(o, c)) / rng
                    if upw >= 0.50:
                        ep = bars[i + 1][1]
                        sl = h + 0.2 * atr
                        if sl > ep:
                            add("S2_SWEEP_PDH", i + 1, "SHORT", ep, sl, (sl - ep) / ep)
                            break
                if pdl and l < pdl and c > pdl:
                    low = (min(o, c) - l) / rng
                    if low >= 0.50:
                        ep = bars[i + 1][1]
                        sl = l - 0.2 * atr
                        if ep > sl:
                            add("S2_SWEEP_PDL", i + 1, "LONG", ep, sl, (ep - sl) / ep)
                            break

            # S3 GAP_GO: gap >= 1% vs prev close; break of first 15m bar high/low
            if pdc > 0 and b0[0] == "09:15":
                gap = (b0[1] - pdc) / pdc
                if gap >= 0.01:
                    for i in range(1, min(len(bars) - 1, 16)):
                        if bars[i][4] > b0[2]:
                            ep = bars[i + 1][1]
                            sl = b0[3]
                            if ep > sl:
                                add("S3_GAP_GO", i + 1, "LONG", ep, sl, (ep - sl) / ep)
                            break
                elif gap <= -0.01:
                    for i in range(1, min(len(bars) - 1, 16)):
                        if bars[i][4] < b0[3]:
                            ep = bars[i + 1][1]
                            sl = b0[2]
                            if sl > ep:
                                add("S3_GAP_GO", i + 1, "SHORT", ep, sl, (sl - ep) / ep)
                            break

            # S4 MOM_1H: 09:15-10:15 (4 bars) closes near high -> long at 10:15 close
            if len(bars) >= 6 and bars[0][0] == "09:15":
                hour = bars[:4]
                hh = max(b[2] for b in hour)
                ll = min(b[3] for b in hour)
                rng = hh - ll
                if rng > 0:
                    c4 = hour[-1][4]
                    loc = (c4 - ll) / rng
                    if loc >= 0.75:
                        ep = bars[4][1]
                        sl = ll
                        if ep > sl:
                            add("S4_MOM_1H", 4, "LONG", ep, sl, (ep - sl) / ep)
                    elif loc <= 0.25:
                        ep = bars[4][1]
                        sl = hh
                        if sl > ep:
                            add("S4_MOM_1H", 4, "SHORT", ep, sl, (sl - ep) / ep)

            # S5 ORB30: range of first two 15m bars
            if len(bars) >= 5 and bars[0][0] == "09:15":
                hi2 = max(bars[0][2], bars[1][2])
                lo2 = min(bars[0][3], bars[1][3])
                for i in range(2, min(len(bars) - 1, 36)):
                    t, o, h, l, c = bars[i]
                    if t > "12:00":
                        break
                    ep = bars[i + 1][1]
                    if c > hi2 and ep > hi2:
                        add("S5_ORB30", i + 1, "LONG", ep, lo2, (ep - lo2) / ep)
                        break
                    if c < lo2 and ep < lo2:
                        add("S5_ORB30", i + 1, "SHORT", ep, hi2, (hi2 - ep) / ep)
                        break

    exp_days = {d for d in all_dates if is_expiry(d)}
    res = {}
    for name in ("S1_ORB15", "S2_SWEEP_PDH", "S2_SWEEP_PDL", "S3_GAP_GO", "S4_MOM_1H", "S5_ORB30"):
        row = {}
        for scope in ("all", "expiry"):
            trs = buckets[(name, scope)]
            row[scope] = summarize(trs)
            row[scope]["in_sample"] = summarize([t for t in trs if t["date"] < SPLIT])
            row[scope]["out_of_sample"] = summarize([t for t in trs if t["date"] >= SPLIT])
            row[scope]["trades_per_day"] = round(len(trs) / max(1, len(all_dates if scope == "all" else exp_days)), 2)
        res[name] = row

    payload = {"symbols": len(files), "sessions": len(all_dates), "expiry_sessions": len(exp_days),
               "date_range": [min(all_dates), max(all_dates)], "split": SPLIT,
               "cost_bps": 6.0, "results": res}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"F&O stocks={len(files)} sessions={len(all_dates)} expiry_sessions={len(exp_days)} "
          f"range={min(all_dates)}..{max(all_dates)}")
    for name, row in res.items():
        for scope in ("all", "expiry"):
            m, o = row[scope], row[scope]["out_of_sample"]
            print(f"{name:14s} {scope:6s} n={m['n']:5d} ({m['trades_per_day']:.2f}/d) WR={m['wr']:5.1f}% "
                  f"PF={m['pf']:5.2f} ER={m['er']:+.4f} CI={m['er_ci']} | OOS n={o['n']:4d} "
                  f"PF={o['pf']:5.2f} ER={o['er']:+.4f}")
    print(f"written: {OUT}")


if __name__ == "__main__":
    main()
