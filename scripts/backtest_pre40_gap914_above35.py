"""
Pre-Open Gap > 3.5% direction test (09:15 -> 09:30, 2% stop, 0.06% cost)
========================================================================
Same data and method as scripts/backtest_pre40_gap_bands_sl.py:
995 liquid NSE stocks, 337 days (2025-05-28..2026-10-05), OOS split 2026-03-18.
Pool: top-10 widest gaps each day with 2% <= |gap| <= 10% (the current rule's pool).
10-20% gaps are reported separately from all gaps (they are rare and fall outside
the top-10 pool used by the strategy).

For every band and side it tests BOTH directions:
  fade         = trade against the gap (gap up -> SHORT, gap down -> LONG)
  continuation = trade with the gap (gap up -> LONG, gap down -> SHORT)
with and without the Counter-MA20 filter (gap up: prev close < MA20; gap down: prev close > MA20).
"""
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_pre40_gap914_above35.json"
FRICTION_PCT = 0.0006
SPLIT = "2026-03-18"


def summarize(rets):
    n = len(rets)
    if n == 0:
        return {"n": 0}
    arr = np.array(rets, dtype=float)
    wins = int(np.sum(arr > 0))
    gw = float(np.sum(arr[arr > 0]))
    gl = float(np.abs(np.sum(arr[arr < 0])))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    # PF after removing the 5 best trades (checks tail dependence)
    if wins > 5:
        g = np.sort(arr[arr > 0])
        gw5 = float(np.sum(g[:-5]))
        pf5 = round(gw5 / gl, 3) if gl > 1e-9 else 0.0
    else:
        pf5 = 0.0
    return {
        "n": n,
        "wins": wins,
        "wr_pct": round(wins / n * 100, 2),
        "pf": pf,
        "pf_no_top5": pf5,
        "avg_ret_pct": round(float(arr.mean()) * 100, 3),
        "sum_ret_pct": round(float(arr.sum()) * 100, 1),
    }


def sim(db, entry_m, entry_px, side, sl_pct=0.020):
    sl = entry_px * (1.0 + sl_pct if side == -1 else 1.0 - sl_pct)
    ex = entry_px
    for m in range(entry_m, 570):  # 09:15 .. 09:30 (570 = 09:30 close)
        if m not in db:
            continue
        _, h, l_, c_ = db[m]
        if side == -1 and h >= sl:
            ex = sl
            break
        if side == 1 and l_ <= sl:
            ex = sl
            break
        ex = c_
    return ((entry_px - ex) / entry_px if side == -1 else (ex - entry_px) / entry_px) - FRICTION_PCT


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail = [(s, OHLCV_1M_DIR / f"{s}.json") for s in symbols if (OHLCV_1M_DIR / f"{s}.json").exists()]
    print(f"Available files: {len(avail)}", flush=True)

    by_date = defaultdict(list)
    big_gaps = []  # 10% < |gap| <= 20%, all names (outside the top-10 pool)

    for idx_f, (sym, fp) in enumerate(avail):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        days = []
        cur = None
        bars = {}
        last_c = 0.0
        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur:
                if cur is not None:
                    days.append((cur, last_c, bars))
                cur = dt
                bars = {}
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 569:
                bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
            last_c = float(c[4])
        if cur is not None:
            days.append((cur, last_c, bars))
        if len(days) < 25:
            continue

        closes = np.array([x[1] for x in days], dtype=np.float64)
        for di in range(21, len(days)):
            dt, _, db = days[di]
            if 555 not in db:
                continue
            p_c = float(closes[di - 1])
            if p_c <= 0:
                continue
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            ag = abs(gap)
            if not (0.02 <= ag <= 0.20):
                continue
            ma20 = float(np.mean(closes[di - 20:di]))
            c_ma20 = (gap > 0 and p_c < ma20) or (gap < 0 and p_c > ma20)
            up = gap > 0
            fade = sim(db, 555, o915, -1 if up else 1)
            cont = sim(db, 555, o915, 1 if up else -1)
            item = {"abs_gap": ag, "up": up, "c_ma20": c_ma20, "fade": fade, "cont": cont}
            if 0.02 <= ag <= 0.10:
                by_date[dt].append(item)
            else:
                big_gaps.append((dt, item))

        if (idx_f + 1) % 200 == 0:
            print(f"Processed {idx_f + 1}/{len(avail)} stocks...", flush=True)

    res = defaultdict(lambda: {"is": [], "oos": []})

    def add(name, dt, ret):
        res[name]["oos" if dt >= SPLIT else "is"].append(ret)

    def add_item(prefix, dt, it):
        side_up = "UP" if it["up"] else "DN"
        for mode in ("fade", "cont"):
            add(f"{prefix}|{mode}|both", dt, it[mode])
            if it["c_ma20"]:
                add(f"{prefix}|{mode}|MA20", dt, it[mode])
            add(f"{prefix}|{side_up}|{mode}", dt, it[mode])
            if it["c_ma20"]:
                add(f"{prefix}|{side_up}|{mode}|MA20", dt, it[mode])

    for dt, items in by_date.items():
        top10 = sorted(items, key=lambda x: -x["abs_gap"])[:10]
        for it in top10:
            ag = it["abs_gap"]
            band = ("2.0-3.5" if ag < 0.035 else "3.5-5.0" if ag < 0.05
                    else "5.0-7.0" if ag < 0.07 else "7.0-10.0")
            add_item(band, dt, it)
            if ag >= 0.035:
                add_item("3.5-10.0", dt, it)
    for dt, it in big_gaps:
        ag = it["abs_gap"]
        band = "10.0-15.0" if ag < 0.15 else "15.0-20.0"
        add_item(band + "|ALLGAPS", dt, it)
        add_item("10.0-20.0|ALLGAPS", dt, it)

    out = {"stocks_tested": len(avail), "split_date_oos": SPLIT, "cost_pct": 0.06,
           "rule": "top-10 widest gaps per day (2-10%), 09:15 open entry, 2% SL, 09:30 exit", "results": {}}
    for k in sorted(res.keys()):
        s_is = summarize(res[k]["is"])
        s_oos = summarize(res[k]["oos"])
        out["results"][k] = {"in_sample": s_is, "out_of_sample": s_oos}
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT_PATH}", flush=True)

    # Print the key table: fade vs continuation by band and side, with/without MA20
    print("\n=== GAP > 3.5% DIRECTION TEST (top-10 gaps; 2% SL; 09:30 exit; 0.06% cost) ===")
    for band in ("2.0-3.5", "3.5-5.0", "5.0-7.0", "7.0-10.0", "3.5-10.0"):
        for mode in ("fade", "cont"):
            for filt in ("both", "MA20"):
                for side in ("UP", "DN"):
                    k = f"{band}|{side}|{mode}" + (f"|{filt}" if filt == "MA20" else "")
                    r = res.get(k)
                    if not r:
                        continue
                    a, b = summarize(r["is"]), summarize(r["oos"])
                    print(f"{k:26s} IS n={a.get('n',0):4d} WR={a.get('wr_pct',0):5.1f}% PF={a.get('pf',0):5.2f} avg={a.get('avg_ret_pct',0):+.3f}% "
                          f"| OOS n={b.get('n',0):4d} WR={b.get('wr_pct',0):5.1f}% PF={b.get('pf',0):5.2f} avg={b.get('avg_ret_pct',0):+.3f}%", flush=True)
        for mode in ("fade", "cont"):
            for filt in ("both", "MA20"):
                k = f"{band}|{mode}|{filt}"
                r = res.get(k)
                if not r:
                    continue
                a, b = summarize(r["is"]), summarize(r["oos"])
                print(f"{k:26s} IS n={a.get('n',0):4d} WR={a.get('wr_pct',0):5.1f}% PF={a.get('pf',0):5.2f} avg={a.get('avg_ret_pct',0):+.3f}% "
                      f"| OOS n={b.get('n',0):4d} WR={b.get('wr_pct',0):5.1f}% PF={b.get('pf',0):5.2f} avg={b.get('avg_ret_pct',0):+.3f}% pf_no_top5={b.get('pf_no_top5')}", flush=True)
    for k in ("10.0-20.0|ALLGAPS|fade|both", "10.0-15.0|ALLGAPS|fade|both", "15.0-20.0|ALLGAPS|fade|both",
              "10.0-20.0|ALLGAPS|fade|MA20", "10.0-20.0|ALLGAPS|cont|both"):
        r = res.get(k)
        if not r:
            continue
        a, b = summarize(r["is"]), summarize(r["oos"])
        print(f"{k:34s} IS n={a.get('n',0):4d} WR={a.get('wr_pct',0):5.1f}% PF={a.get('pf',0):5.2f} avg={a.get('avg_ret_pct',0):+.3f}% "
              f"| OOS n={b.get('n',0):4d} WR={b.get('wr_pct',0):5.1f}% PF={b.get('pf',0):5.2f} avg={b.get('avg_ret_pct',0):+.3f}%", flush=True)


if __name__ == "__main__":
    main()
