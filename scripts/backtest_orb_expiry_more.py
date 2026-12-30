"""ORB expiry row: more trades per day and an extra index sample.

Part A (NIFTY 1m, 64 expiry sessions, IV x1.15, modelled premiums):
  ORB = 09:15-09:29 range; first 1m close outside before 11:00 -> buy ATM option at the
  next minute open; intrabar stop 0.5x / target 1.5x (stop first), exit time 12:00 or
  15:28. After a trade closes, allow a new breakout entry outside the same range
  (max entries 1, 2 or 3 per day). Minimum range 0, 0.25% or 0.35% of the open.

Part B (NIFTY and BANKNIFTY, 28 Thursday 5m sessions each, May-Nov 2026):
  Same ORB idea on 5m bars: ORB = 09:15-09:29 (3 bars); first 5m close outside before
  11:00; buy ATM option at next 5m open; intrabar stop 0.5x / target 1.5x; exit 15:25.
  IV = prior 3 sessions' 5m realised vol annualised x1.15 (fallback 14% / 16%).
  NOTE: these sessions are Thursdays. Under the Tuesday expiry rule (Sep 2025 onward)
  they are not expiry days. They are an extra index sample, not expiry-day proof.

Output: data/orb_expiry_more_results.json
"""

import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import backtest_fno_expiry_grid as g  # noqa: E402

OUT = ROOT / "data/orb_expiry_more_results.json"
SPLIT = "2026-03-01"
CACHE = {
    "NIFTY": (ROOT / "data/options/thursdays_5m_cache.json", 50.0, 65, 0.14),
    "BANKNIFTY": (ROOT / "data/options/banknifty_thursdays_5m_cache.json", 100.0, 35, 0.16),
}


def pf(vals):
    w = sum(v for v in vals if v > 0)
    l = abs(sum(v for v in vals if v < 0))
    return round(w / l, 2) if l > 1e-9 else (99.0 if w > 0 else 0.0)


def stats(trs, sessions_count):
    n = len(trs)
    if n == 0:
        return {"n": 0, "per_day": 0}
    nets = [t["net"] for t in trs]
    tot = sum(nets)
    desc = sorted(nets, reverse=True)
    rest = desc[5:]
    is_ = [t["net"] for t in trs if t["date"] < SPLIT]
    oos = [t["net"] for t in trs if t["date"] >= SPLIT]
    active = len({t["date"] for t in trs})
    return {"n": n, "traded_days": active,
            "per_day": round(n / sessions_count, 2),
            "per_traded_day": round(n / active, 2),
            "wr": round(sum(1 for x in nets if x > 0) / n * 100, 1),
            "pf": pf(nets), "avg": round(tot / n), "total": round(tot),
            "top5_share_pct": round(sum(desc[:5]) / tot * 100, 1) if tot > 0 else None,
            "pf_no_top5": pf(rest),
            "avg_no_top5": round(sum(rest) / len(rest)) if rest else 0,
            "is_n": len(is_), "is_pf": pf(is_) if is_ else 0,
            "oos_n": len(oos), "oos_pf": pf(oos) if oos else 0}


def day_multi(bars, times, iv, min_rng_pct, max_entries, cutoff, exit_t, stops, step=50.0, lot=65):
    orb = [bars[t] for t in times if "09:15" <= t <= "09:29"]
    if len(orb) < 3:
        return []
    ohi = max(b[1] for b in orb)
    olo = min(b[2] for b in orb)
    if (ohi - olo) / bars["09:15"][0] * 100.0 < min_rng_pct:
        return []
    trs = []
    pos = None
    prev_exit = -1
    i = 0
    n = len(times)
    while i < n:
        t = times[i]
        b = bars[t]
        if pos is None:
            if (i > prev_exit + 1 and len(trs) < max_entries
                    and "09:30" <= t <= cutoff and i + 1 < n and times[i + 1] <= exit_t
                    and bars[times[i + 1]][0] > 0):
                c = b[3]
                if c > ohi or c < olo:
                    te = times[i + 1]
                    S0 = bars[te][0]
                    kind = "C" if c > ohi else "P"
                    k = round(S0 / step) * step
                    prem = g.bs(S0, k, g.tenor(te), iv, kind)
                    if prem > 1.0:
                        pos = {"te": te, "kind": kind, "k": k, "prem": prem, "S0": S0}
                        i += 1
                        pte = te
                        # manage from the entry bar itself
                        t2 = times[i]
                        if t2 == pte:
                            b2 = bars[t2]
                            hit = None
                            if stops:
                                worst = b2[2] if kind == "C" else b2[1]
                                best = b2[1] if kind == "C" else b2[2]
                                if g.bs(worst, k, g.tenor(t2), iv, kind) <= 0.5 * prem:
                                    hit = 0.5 * prem
                                elif g.bs(best, k, g.tenor(t2), iv, kind) >= 1.5 * prem:
                                    hit = 1.5 * prem
                            if hit is not None:
                                gross = (hit - prem) * lot
                                cc = g.cost(prem * lot, hit * lot, 2, 1)
                                trs.append({"date": None, "net": gross - cc})
                                pos = None
                                prev_exit = i
            i += 1
            continue
        # manage open position at bar i
        t = times[i]
        if t > exit_t:
            S = b[3]
            exit_prem = g.bs(S, pos["k"], g.tenor(t), iv, pos["kind"])
            gross = (exit_prem - pos["prem"]) * lot
            trs.append({"date": None, "net": gross - g.cost(pos["prem"] * lot, exit_prem * lot, 2, 1)})
            pos = None
            prev_exit = i
            i += 1
            continue
        kind, k, prem = pos["kind"], pos["k"], pos["prem"]
        exit_prem = None
        if stops:
            worst = b[2] if kind == "C" else b[1]
            best = b[1] if kind == "C" else b[2]
            if g.bs(worst, k, g.tenor(t), iv, kind) <= 0.5 * prem:
                exit_prem = 0.5 * prem
            elif g.bs(best, k, g.tenor(t), iv, kind) >= 1.5 * prem:
                exit_prem = 1.5 * prem
        if exit_prem is None:
            if t >= exit_t:
                exit_prem = g.bs(b[3], k, g.tenor(t), iv, kind)
        if exit_prem is not None:
            gross = (exit_prem - prem) * lot
            trs.append({"date": None, "net": gross - g.cost(prem * lot, exit_prem * lot, 2, 1)})
            pos = None
            prev_exit = i
        i += 1
    return trs


def part_a(sessions, day_closes, expiry):
    rows = []
    for min_rng in (0.0, 0.25, 0.35):
        for max_e in (1, 2, 3):
            for stops in (True, False):
                for exit_t in ("12:00", "15:28"):
                    trs = []
                    for d in expiry:
                        bars = sessions[d]
                        times = sorted(bars)
                        iv = g.rvol(None, day_closes, d, 1.15)
                        if iv is None or len(bars) < 250:
                            continue
                        got = day_multi(bars, times, iv, min_rng, max_e, "11:00", exit_t, stops)
                        for x in got:
                            x["date"] = d
                        trs.extend(got)
                    rows.append({"min_range_pct": min_rng, "max_entries": max_e,
                                 "stops": "0.5x/1.5x" if stops else "hold", "exit": exit_t,
                                 **stats(trs, len(expiry))})
    return rows


def load_5m(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    out = {}
    for d, bars in raw.items():
        m = {}
        for b in bars:
            ts = str(b[0])
            t = ts[11:16]
            if "09:15" <= t <= "15:25":
                m[t] = (float(b[1]), float(b[2]), float(b[3]), float(b[4]))
        out[d] = m
    return out


def iv5m(sessions, d):
    days = sorted(sessions)
    i = days.index(d)
    rets = []
    for p in days[max(0, i - 3):i]:
        times = sorted(sessions[p])
        cs = [sessions[p][t][3] for t in times]
        rets.extend(math.log(cs[j] / cs[j - 1]) for j in range(1, len(cs)) if cs[j - 1] > 0)
    if len(rets) < 20:
        return None
    v = statistics.stdev(rets) * math.sqrt(75 * 252) * 1.15
    return min(0.60, max(0.08, v))


def part_b():
    out = {}
    combined = []
    for name, (path, step, lot, fallback) in CACHE.items():
        sess = load_5m(path)
        days = sorted(sess)
        rows = []
        for min_rng in (0.0, 0.35):
            for stops in (True, False):
                trs = []
                for d in days:
                    iv = iv5m(sess, d) or fallback
                    got = day_multi(sess[d], sorted(sess[d]), iv, min_rng, 1, "11:00", "15:25", stops, step, lot)
                    for x in got:
                        x["date"] = d
                    trs.extend(got)
                rows.append({"min_range_pct": min_rng, "stops": "0.5x/1.5x" if stops else "hold",
                             **stats(trs, len(days))})
                if min_rng == 0.35 and stops:
                    combined.extend(trs)
        out[name] = {"sessions": len(days), "date_range": [days[0], days[-1]], "rows": rows}
    out["COMBINED_rng0.35_stops"] = stats(combined, 56)
    return out


def line(r):
    return (f"rng>={r['min_range_pct']:4.2f}% entries<={r['max_entries']} {r['stops']:9s} exit={r['exit']} "
            f"n={r['n']:3d} ({r['per_day']:.2f}/d, {r['per_traded_day']:.2f}/traded day) WR={r['wr']:4.1f} "
            f"PF={r['pf']:5.2f} avg={r['avg']:+6d} noTop5 PF={r['pf_no_top5']:5.2f} avg={r['avg_no_top5']:+6d} "
            f"IS_PF={r['is_pf']:5.2f} OOS_PF={r['oos_pf']:5.2f}")


def main():
    sessions = g.load()
    days = sorted(sessions)
    day_closes = {}
    seq = []
    for d in days:
        day_closes[d] = list(seq)
        seq.append(sessions[d][max(sessions[d])][3])
    expiry = [d for d in days if g.is_expiry_day(d)]

    a = part_a(sessions, day_closes, expiry)
    b = part_b()
    payload = {"part_a_expiry_sessions": len(expiry), "part_a_rows": a, "part_b": b}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"PART A: NIFTY 1m expiry sessions={len(expiry)}, {len(a)} rows "
          f"(cutoff 11:00, IV x1.15, intrabar stop, modelled premiums)")
    for r in a:
        print("  " + line(r))
    print("\nPART B: 5m Thursday sessions, single entry, cutoff 11:00, intrabar stop")
    for name in ("NIFTY", "BANKNIFTY"):
        blk = b[name]
        print(f"  {name}: {blk['sessions']} sessions {blk['date_range']}")
        for r in blk["rows"]:
            r2 = dict(r, max_entries=1, exit="15:25")
            print("    " + line(r2))
    c = b["COMBINED_rng0.35_stops"]
    print(f"  COMBINED rng>=0.35% stops: n={c['n']} ({c['per_day']:.2f}/d) WR={c['wr']} PF={c['pf']} "
          f"avg={c['avg']:+d} noTop5 PF={c['pf_no_top5']} avg={c['avg_no_top5']:+d} "
          f"IS_PF={c['is_pf']} OOS_PF={c['oos_pf']}")
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
