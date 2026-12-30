"""Filter test for the best NIFTY expiry-day row: 15m ORB break -> buy ATM option.

Base rule (from scripts/backtest_fno_expiry_grid.py): opening range = 09:15-09:29;
first 1m close outside the range before the entry cutoff; buy ATM CE/PE at the next
minute open. Same data and caveats: 64 expiry sessions out of 327 NIFTY 1m sessions,
Black-Scholes premiums at IV = 20d realised vol x 1.15, full cost stack, lot 65.

Filters tested (IV x1.15):
  - minimum opening range size: 0, 0.15, 0.25, 0.35, 0.5, 0.75 % of 09:15 open
  - time exit: 11:00, 12:00, 13:00, 14:00, 15:28 (mark at that minute close)
  - entry cutoff: 10:30, 11:00, 12:00 (skip valid combos where cutoff >= exit time)
  - stop/target: hold, or stop 0.5x / target 1.5x premium

Each row shows n, WR, PF, avg net, PF and avg AFTER removing the 5 best trades,
top-5 share of net, and IS/OOS PF (split 2026-03-01). The top 10 rows by avg without
the top 5 are re-run at IV x1.0 and x1.30.

Output: data/orb_expiry_filter_results.json
"""

import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import backtest_fno_expiry_grid as g  # noqa: E402

OUT = ROOT / "data/orb_expiry_filter_results.json"
SPLIT = "2026-03-01"


def run(sessions, day_closes, expiry, min_range_pct, cutoff, exit_t, stops, mult,
        intrabar=False):
    trs = []
    for d in expiry:
        bars = sessions[d]
        times = sorted(bars)
        iv = g.rvol(None, day_closes, d, mult)
        if iv is None or len(bars) < 250:
            continue
        orb = [bars[t] for t in times if "09:15" <= t <= "09:29"]
        if len(orb) < 5:
            continue
        ohi = max(b[1] for b in orb)
        olo = min(b[2] for b in orb)
        open0 = bars["09:15"][0]
        rng_pct = (ohi - olo) / open0 * 100.0
        if rng_pct < min_range_pct:
            continue
        entered = None
        for i, t in enumerate(times):
            if not ("09:30" <= t <= cutoff):
                continue
            c = bars[t][3]
            if c > ohi or c < olo:
                if i + 1 < len(times):
                    te = times[i + 1]
                    if te > exit_t:
                        break
                    kind = "C" if c > ohi else "P"
                    entered = (te, kind, bars[te][0])
                break
        if not entered:
            continue
        te, kind, S0 = entered
        k = round(S0 / 50.0) * 50.0
        prem = g.bs(S0, k, g.tenor(te), iv, kind)
        if prem <= 1.0:
            continue
        exit_prem = None
        for t in times:
            if t < te:
                continue
            if t > exit_t:
                break
            b = bars[t]
            S = b[3]
            Tt = g.tenor(t)
            if stops and intrabar:
                worst_S = b[2] if kind == "C" else b[1]
                best_S = b[1] if kind == "C" else b[2]
                if g.bs(worst_S, k, Tt, iv, kind) <= 0.5 * prem:
                    exit_prem = 0.5 * prem
                    break
                if g.bs(best_S, k, Tt, iv, kind) >= 1.5 * prem:
                    exit_prem = 1.5 * prem
                    break
                exit_prem = g.bs(S, k, Tt, iv, kind)
                continue
            mark = g.bs(S, k, Tt, iv, kind)
            if stops and mark <= 0.5 * prem:
                exit_prem = mark
                break
            if stops and mark >= 1.5 * prem:
                exit_prem = mark
                break
            exit_prem = mark
        if exit_prem is None:
            continue
        gross = (exit_prem - prem) * g.LOT
        cc = g.cost(prem * g.LOT, exit_prem * g.LOT, 2, 1)
        trs.append({"date": d, "net": gross - cc})
    return trs


def pf(vals):
    w = sum(v for v in vals if v > 0)
    l = abs(sum(v for v in vals if v < 0))
    return round(w / l, 2) if l > 1e-9 else (99.0 if w > 0 else 0.0)


def stats(trs):
    n = len(trs)
    if n == 0:
        return {"n": 0}
    nets = [t["net"] for t in trs]
    tot = sum(nets)
    desc = sorted(nets, reverse=True)
    top5 = sum(desc[:5])
    rest = desc[5:]
    is_ = [t["net"] for t in trs if t["date"] < SPLIT]
    oos = [t["net"] for t in trs if t["date"] >= SPLIT]
    return {
        "n": n,
        "wr": round(sum(1 for x in nets if x > 0) / n * 100, 1),
        "pf": pf(nets),
        "avg": round(tot / n),
        "total": round(tot),
        "median": round(statistics.median(nets)),
        "top5": round(top5),
        "top5_share_pct": round(top5 / tot * 100, 1) if tot > 0 else None,
        "pf_no_top5": pf(rest),
        "avg_no_top5": round(sum(rest) / len(rest)) if rest else 0,
        "is_n": len(is_), "is_pf": pf(is_) if is_ else 0,
        "oos_n": len(oos), "oos_pf": pf(oos) if oos else 0,
        "oos_avg": round(sum(oos) / len(oos)) if oos else 0,
    }


def main():
    sessions = g.load()
    days = sorted(sessions)
    day_closes = {}
    seq = []
    for d in days:
        day_closes[d] = list(seq)
        seq.append(sessions[d][max(sessions[d])][3])
    expiry = [d for d in days if g.is_expiry_day(d)]

    rows = []
    for min_rng in (0.0, 0.15, 0.25, 0.35, 0.5, 0.75):
        for exit_t in ("11:00", "12:00", "13:00", "14:00", "15:28"):
            for cutoff in ("10:30", "11:00", "12:00"):
                if cutoff >= exit_t:
                    continue
                for stops in (False, True):
                    trs = run(sessions, day_closes, expiry, min_rng, cutoff, exit_t, stops, 1.15)
                    if not trs:
                        continue
                    rows.append({"min_range_pct": min_rng, "cutoff": cutoff, "exit": exit_t,
                                 "stops": "0.5x/1.5x" if stops else "hold", "iv_mult": 1.15,
                                 **stats(trs)})

    tested = len(rows)
    base = [r for r in rows if r["min_range_pct"] == 0.0 and r["cutoff"] == "12:00"
            and r["exit"] == "15:28" and r["stops"] == "hold"][0]

    ranked = sorted(rows, key=lambda r: r["avg_no_top5"], reverse=True)
    # re-run the top 10 by avg_no_top5 at IV x1.0 and x1.30
    iv_rows = []
    for r in ranked[:10]:
        for mult in (1.0, 1.30):
            trs = run(sessions, day_closes, expiry, r["min_range_pct"], r["cutoff"],
                      r["exit"], r["stops"] == "0.5x/1.5x", mult)
            iv_rows.append({"min_range_pct": r["min_range_pct"], "cutoff": r["cutoff"],
                            "exit": r["exit"], "stops": r["stops"], "iv_mult": mult,
                            **stats(trs)})

    # stricter stop path: stops triggered on minute high/low, stop checked first
    intrabar_rows = []
    for min_rng in (0.0, 0.25, 0.35, 0.5):
        for exit_t in ("12:00", "15:28"):
            for mult in (1.0, 1.15, 1.30):
                trs = run(sessions, day_closes, expiry, min_rng, "11:00", exit_t, True, mult, True)
                intrabar_rows.append({"min_range_pct": min_rng, "cutoff": "11:00", "exit": exit_t,
                                      "stops": "0.5x/1.5x intrabar", "iv_mult": mult, **stats(trs)})

    survivors = [r for r in rows if r["pf_no_top5"] > 1.0 and r["avg_no_top5"] > 0]
    both_halves = [r for r in survivors if r["is_pf"] > 1.0 and r["oos_pf"] > 1.0]
    payload = {"expiry_sessions": len(expiry), "rows_tested": tested,
               "baseline": base, "rows_positive_without_top5": len(survivors),
               "rows_positive_without_top5_and_both_halves": len(both_halves),
               "rows": rows, "iv_sensitivity_top10": iv_rows,
               "intrabar_stop_rows": intrabar_rows}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def line(r):
        sh = r["top5_share_pct"]
        return (f"rng>={r['min_range_pct']:4.2f}% cut={r['cutoff']} exit={r['exit']} "
                f"{r['stops']:9s} iv={r.get('iv_mult')} n={r['n']:2d} WR={r['wr']:4.1f} "
                f"PF={r['pf']:5.2f} avg={r['avg']:+6d} noTop5: PF={r['pf_no_top5']:5.2f} "
                f"avg={r['avg_no_top5']:+6d} top5share={str(sh):>6s}% "
                f"IS_PF={r['is_pf']:5.2f} OOS_PF={r['oos_pf']:5.2f}")

    print(f"expiry sessions={len(expiry)} rows tested={tested} "
          f"positive without top5={len(survivors)} (both halves {len(both_halves)})")
    print("\nBaseline (no filter, hold to 15:28, IV 1.15):")
    print("  " + line(base))
    print("\nTop 20 by avg WITHOUT top 5 trades:")
    for r in ranked[:20]:
        print("  " + line(r))
    print("\nTop 10 re-run at IV x1.0 / x1.30:")
    for r in iv_rows:
        print("  " + line(r))
    print("\nIntrabar stop check (stop/target on minute high/low, stop first):")
    for r in intrabar_rows:
        print("  " + line(r))
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
