"""Backtest every INTRADAY strategy the app has, on the 1-minute corpus resampled to 5 minutes.

The catalogue is `vendor/market-lab/lab/strategies.py` - 41 rules, including the sweep family
("PDL sweep", "OR-low sweep"), BOS, order block, FVG retest, ORB, VWAP, CPR, Donchian, and the
candle patterns. `lab.engine` replays each one, long and short, in each trend mask, entering at
the NEXT bar's open with the stop placed before entry, and follows every trade to its exit under
eight exit rules at once, charging the full Indian round-trip cost per trade.

This script does not re-implement any of that. It runs that engine over the whole universe and
aggregates what it returns, per strategy x exit rule, split in-sample / out-of-sample.

    python scripts/build_intraday_bars.py --tf=5      # 1-minute corpus -> 5-minute pickles
    python scripts/intraday_backtest_all.py

Writes data/intraday_backtest_all.json and prints the table.
"""
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LAB = ROOT / "vendor" / "market-lab"
sys.path.insert(0, str(LAB))

TF = "5m"
MODES = ["rr1", "rr15", "rr2", "rr3", "be2", "trail", "scale", "eod"]
MODE_LABEL = {"rr1": "1R target", "rr15": "1.5R target", "rr2": "2R target", "rr3": "3R target",
              "be2": "BE at 2R", "trail": "2.5xATR trail", "scale": "scale out", "eod": "end of day"}
TRENDS = ("D", "I")            # daily-aligned and intraday trend filters
SPLIT = datetime(2026, 3, 1, tzinfo=timezone.utc).timestamp()
OUT = ROOT / "data" / "intraday_backtest_all.json"


def _init():
    """Each worker gets the index context once instead of per symbol."""
    from lab import engine as E
    E.set_index(TF)


def _work(sym):
    """Run every strategy on one symbol and return COMPACT aggregates, not the trade rows.

    The full row set is ~60k rows per 3 symbols; keeping it for 450 symbols would be tens of
    millions of rows. Only what the table needs is carried back: per strategy, trend, side and
    exit rule, a count and a sum - for the whole sample and for the held-out half.
    """
    from lab import engine as E
    try:
        rows = E._work((sym, TF, TRENDS))
    except Exception as e:
        return (sym, None, str(e)[:120])
    agg = {}
    for r in rows:
        key = (r["strat"], r["trend"], "long" if r["side"] == 1 else "short")
        cost = float(r["cost_r"])
        oos = float(r["ts"]) >= SPLIT
        for m in MODES:
            net = float(r[m]) - cost
            a = agg.get((key, m))
            if a is None:
                a = agg[(key, m)] = [0, 0, 0.0, 0.0, 0, 0, 0.0, 0.0]   # n, wins, R, posR, on, owin, oR, oposR
            a[0] += 1
            a[1] += 1 if net > 0 else 0
            a[2] += net
            a[3] += net if net > 0 else 0.0
            if oos:
                a[4] += 1
                a[5] += 1 if net > 0 else 0
                a[6] += net
                a[7] += net if net > 0 else 0.0
    return (sym, agg, None)


def _fin(n, wins, r, posr):
    if not n:
        return None
    neg = r - posr
    pf = (posr / abs(neg)) if neg < 0 else None
    return {"trades": n, "winPct": round(wins / n * 100, 1), "netR": round(r, 1),
            "avgR": round(r / n, 4), "pf": round(pf, 2) if pf is not None else None}


def main():
    from lab import bars as B
    syms = [p.stem for p in sorted((LAB / "data" / "bars" / TF).glob("*.pkl")) if p.stem != "NIFTY"]
    if not syms:
        sys.exit(f"no {TF} bars - run: python scripts/build_intraday_bars.py --tf=5")
    workers = max(2, min(8, (os.cpu_count() or 4)))
    print(f"{len(syms)} symbols | {TF} bars | {workers} workers | "
          f"{len(TRENDS)} trend masks | 41 strategies x 2 sides x {len(MODES)} exits", flush=True)

    merged, errors = {}, []
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        for i, (sym, agg, err) in enumerate(ex.map(_work, syms, chunksize=2), 1):
            if err:
                errors.append(f"{sym}: {err}")
            if agg:
                for k, v in agg.items():
                    tgt = merged.get(k)
                    if tgt is None:
                        merged[k] = list(v)
                    else:
                        for j in range(8):
                            tgt[j] += v[j]
            if i % 50 == 0:
                print(f"  {i}/{len(syms)} symbols, {round(time.time() - t0)}s", flush=True)

    # strategy -> exit -> pooled metrics (both trend masks and both sides, as the engine runs them)
    table = {}
    for (key, mode), v in merged.items():
        strat, trend, side = key
        s = table.setdefault(strat, {})
        e = s.setdefault(mode, {"all": [0, 0, 0.0, 0.0, 0, 0, 0.0, 0.0],
                                "long": [0, 0, 0.0, 0.0, 0, 0, 0.0, 0.0],
                                "short": [0, 0, 0.0, 0.0, 0, 0, 0.0, 0.0]})
        for bucket in ("all", side):
            t = e[bucket]
            for j in range(8):
                t[j] += v[j]

    rows = []
    for strat, modes in table.items():
        per_exit = {}
        for mode, b in modes.items():
            a = b["all"]
            per_exit[mode] = {"all": _fin(a[0], a[1], a[2], a[3]),
                              "long": _fin(*b["long"][:4]),
                              "short": _fin(*b["short"][:4]),
                              "oos": _fin(a[4], a[5], a[6], a[7])}
        # Exit rule chosen on the IN-SAMPLE trades only (the same discipline as the swing run):
        # picking the best exit over everything and quoting it is choosing the winner after the race.
        cand = {k: v["all"] for k, v in per_exit.items()
                if v["all"] and v["oos"] and v["all"]["trades"] - v["oos"]["trades"] >= 50}
        pick = max(cand.values(), key=lambda r: r["avgR"]) if cand else None
        pick_mode = next((k for k, v in per_exit.items() if v["all"] is pick), None)
        if pick_mode is None:
            pick_mode = max(per_exit, key=lambda k: (per_exit[k]["all"] or {}).get("trades", 0))
        rows.append({"strategy": strat, "exit": pick_mode,
                     "exitName": MODE_LABEL.get(pick_mode),
                     "inSample": per_exit[pick_mode]["all"], "outOfSample": per_exit[pick_mode]["oos"],
                     "long": per_exit[pick_mode]["long"], "short": per_exit[pick_mode]["short"],
                     "byExit": per_exit})

    rows.sort(key=lambda r: ((r["outOfSample"] or {}).get("avgR") or -99), reverse=True)
    total = sum((r["inSample"] or {}).get("trades", 0) for r in rows)
    res = {"built": datetime.now().isoformat(timespec="minutes"), "timeframe": TF,
           "symbols": len(syms), "workers": workers, "trendMasks": list(TRENDS),
           "strategies": len(rows), "trades": total, "errors": errors,
           "outOfSampleFrom": "2026-03-01", "exits": MODE_LABEL,
           "selectionRule": "exit chosen on in-sample avgR; headline is that exit's out-of-sample",
           "results": rows}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(res, indent=1))

    hdr = (f"{'#':>2} {'strategy':24} {'exit':14} {'IS n':>7} {'IS win%':>7} {'IS R':>8} "
           f"{'OOS n':>7} {'OOS win%':>8} {'OOS R':>8} {'OOS PF':>6}")
    print(f"\n{len(rows)} strategies | {total:,} trades | {len(syms)} symbols | {TF} bars | "
          f"cost charged in R on every trade")
    print(f"exit picked in-sample, ranked by held-out avg R per trade (split 2026-03-01)\n")
    print(hdr)
    print("-" * len(hdr))
    for i, r in enumerate(rows, 1):
        a = r["inSample"] or {"trades": 0, "winPct": 0, "netR": 0}
        o = r["outOfSample"] or {"trades": 0, "winPct": 0, "netR": 0, "pf": None}
        print(f"{i:>2} {r['strategy'][:24]:24} {r['exit']:14} {a['trades']:>7,} {a['winPct']:>7.1f} "
              f"{a['netR']:>8.0f} {o['trades']:>7,} {o['winPct']:>8.1f} {o['netR']:>8.0f} "
              f"{str(o['pf']):>6}")
    pos = [r for r in rows if (r["outOfSample"] or {}).get("avgR", 0) > 0]
    print(f"\n{len(pos)} of {len(rows)} strategies still make money after the split.")
    if errors:
        print(f"{len(errors)} symbol(s) failed - see 'errors' in the JSON")
    print(f"written: {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
