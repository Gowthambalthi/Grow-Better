"""NIFTY expiry-day option rules that trade once on every usable expiry session.

Question: are there expiry-day option rules with at least one trade per expiry day
and an honest PF above 1?

Data and model: same as scripts/backtest_fno_expiry_grid.py. 64 NIFTY expiry sessions
(Tuesday from 2025-09-01, Thursday before), of which the usable set has 20 prior daily
closes for the IV estimate and >= 250 one-minute bars (57 sessions). Premiums are
Black-Scholes at IV = 20d realised vol x 1.15, full Indian cost stack, lot 65.
Premiums are modelled, NOT real quotes.

Rule families (all enter at the fixed time te, one trade on every usable session):
  A. Long single ATM option, 11 entry times x 4 directions x 3 exits.
     Directions: always call, always put, momentum (call if spot at te >= 09:15 open,
     else put), fade (the opposite).
     Exits: hold to 15:28; stop 0.5x / target 1.5x; stop 0.5x only (else 15:28).
  B. Long ATM straddle, 11 entry times x 4 exits:
     hold; stop 0.5x / target 1.25x; stop 0.5x / target 1.5x; stop 0.5x only.
  C. Short ATM straddle, 6 entry times x 6 exits:
     hold; stop 1.5x; stop 2.0x; stop 1.5x / take-profit at 0.5x premium;
     stop 2.0x / take-profit 0.5x; stop 2.0x / take-profit 0.25x.
  D. Short 0.25% and 0.5% strangles, 6 entry times x 3 exits:
     hold; stop 2.0x; stop 2.0x / take-profit 0.5x.

Stops and targets use minute high/low; the stop is checked first. Combined straddle
marks are tested at both spot extremes of the minute.

Pass = trades on every usable expiry session (n == 57, 1.00 per usable expiry day)
AND PF > 1 overall AND PF > 1 in-sample AND PF > 1 out-of-sample AND PF > 1 after
removing the 5 best trades.

Output: data/nifty_expiry_daily_results.json
"""

import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import backtest_fno_expiry_grid as g  # noqa: E402

OUT = ROOT / "data/nifty_expiry_daily_results.json"
SPLIT = "2026-03-01"
EXIT_T = "15:28"
ENTRY_TIMES = ("09:21", "09:30", "09:45", "10:00", "10:30", "11:00",
               "12:00", "13:00", "13:30", "14:00", "14:30")
SHORT_TIMES = ("09:21", "09:30", "11:00", "12:00", "13:30", "14:00")
LOT = g.LOT


def pf(vals):
    w = sum(v for v in vals if v > 0)
    l = abs(sum(v for v in vals if v < 0))
    return round(w / l, 2) if l > 1e-9 else (99.0 if w > 0 else 0.0)


def stats(trs, usable_n, fires):
    n = len(trs)
    if n == 0:
        return {"n": 0}
    nets = [t["net"] for t in trs]
    tot = sum(nets)
    desc = sorted(nets, reverse=True)
    rest = desc[5:]
    is_ = [t["net"] for t in trs if t["date"] < SPLIT]
    oos = [t["net"] for t in trs if t["date"] >= SPLIT]
    return {
        "n": n, "fires": fires, "usable_sessions": usable_n,
        "per_usable_day": round(n / usable_n, 2),
        "per_all_expiry_day": round(n / 64, 2),
        "wr": round(sum(1 for x in nets if x > 0) / n * 100, 1),
        "pf": pf(nets), "avg": round(tot / n), "total": round(tot),
        "top5_share_pct": round(sum(desc[:5]) / tot * 100, 1) if tot > 0 else None,
        "pf_no_top5": pf(rest),
        "avg_no_top5": round(sum(rest) / len(rest)) if rest else 0,
        "is_n": len(is_), "is_pf": pf(is_) if is_ else 0,
        "oos_n": len(oos), "oos_pf": pf(oos) if oos else 0,
    }


def sim_single(bars, times, te, iv, kind, stop, target):
    S0 = bars[te][0]
    k = round(S0 / 50.0) * 50.0
    prem = g.bs(S0, k, g.tenor(te), iv, kind)
    if prem <= 1.0:
        return None
    exit_prem = None
    for t in times:
        if t < te:
            continue
        if t > EXIT_T:
            break
        b = bars[t]
        Tt = g.tenor(t)
        worst_S = b[2] if kind == "C" else b[1]
        best_S = b[1] if kind == "C" else b[2]
        if stop and g.bs(worst_S, k, Tt, iv, kind) <= stop * prem:
            exit_prem = stop * prem
            break
        if target and g.bs(best_S, k, Tt, iv, kind) >= target * prem:
            exit_prem = target * prem
            break
        if t == EXIT_T:
            exit_prem = g.bs(b[3], k, Tt, iv, kind)
            break
    if exit_prem is None:
        return None
    gross = (exit_prem - prem) * LOT
    return gross - g.cost(prem * LOT, exit_prem * LOT, 2, 1)


def sim_straddle_long(bars, times, te, iv, stop, target):
    S0 = bars[te][0]
    k = round(S0 / 50.0) * 50.0
    T0 = g.tenor(te)
    prem = g.bs(S0, k, T0, iv, "C") + g.bs(S0, k, T0, iv, "P")
    if prem <= 1.0:
        return None
    exit_prem = None
    for t in times:
        if t < te:
            continue
        if t > EXIT_T:
            break
        b = bars[t]
        Tt = g.tenor(t)
        m_lo = g.bs(b[2], k, Tt, iv, "C") + g.bs(b[2], k, Tt, iv, "P")
        m_hi = g.bs(b[1], k, Tt, iv, "C") + g.bs(b[1], k, Tt, iv, "P")
        worst, best = min(m_lo, m_hi), max(m_lo, m_hi)
        if stop and worst <= stop * prem:
            exit_prem = stop * prem
            break
        if target and best >= target * prem:
            exit_prem = target * prem
            break
        if t == EXIT_T:
            exit_prem = g.bs(b[3], k, Tt, iv, "C") + g.bs(b[3], k, Tt, iv, "P")
            break
    if exit_prem is None:
        return None
    gross = (exit_prem - prem) * LOT
    return gross - g.cost(prem * LOT, exit_prem * LOT, 4, 2)


def sim_straddle_short(bars, times, te, iv, otm, stop, tp):
    S0 = bars[te][0]
    T0 = g.tenor(te)
    kc = math.ceil(S0 * (1 + otm) / 50.0) * 50.0
    kp = math.floor(S0 * (1 - otm) / 50.0) * 50.0
    prem = g.bs(S0, kc, T0, iv, "C") + g.bs(S0, kp, T0, iv, "P")
    if prem <= 0.5:
        return None
    exit_prem = None
    for t in times:
        if t < te:
            continue
        if t > EXIT_T:
            break
        b = bars[t]
        Tt = g.tenor(t)
        m_lo = g.bs(b[2], kc, Tt, iv, "C") + g.bs(b[2], kp, Tt, iv, "P")
        m_hi = g.bs(b[1], kc, Tt, iv, "C") + g.bs(b[1], kp, Tt, iv, "P")
        worst, best = max(m_lo, m_hi), min(m_lo, m_hi)
        if stop and worst >= stop * prem:
            exit_prem = stop * prem
            break
        if tp and best <= tp * prem:
            exit_prem = tp * prem
            break
        if t == EXIT_T:
            exit_prem = g.bs(b[3], kc, Tt, iv, "C") + g.bs(b[3], kp, Tt, iv, "P")
            break
    if exit_prem is None:
        return None
    gross = (prem - exit_prem) * LOT
    return gross - g.cost(exit_prem * LOT, prem * LOT, 4, 2)


def main():
    sessions = g.load()
    days = sorted(sessions)
    day_closes = {}
    seq = []
    for d in days:
        day_closes[d] = list(seq)
        seq.append(sessions[d][max(sessions[d])][3])
    expiry = [d for d in days if g.is_expiry_day(d)]
    usable = []
    for d in expiry:
        if g.rvol(None, day_closes, d, 1.15) is None or len(sessions[d]) < 250:
            continue
        if max(sessions[d]) < EXIT_T:
            continue
        usable.append(d)
    UN = len(usable)
    ivs = {d: g.rvol(None, day_closes, d, 1.15) for d in usable}

    rows = []

    def add_row(family, params, fn):
        trs = []
        fires = 0
        for d in usable:
            bars = sessions[d]
            te = params["entry"]
            if te not in bars:
                continue
            fires += 1
            net = fn(bars, sorted(bars), ivs[d])
            if net is not None:
                trs.append({"date": d, "net": net})
        rows.append({"family": family, **params, **stats(trs, UN, fires)})

    # A. long single ATM option
    for te in ENTRY_TIMES:
        for mode in ("call", "put", "momentum", "fade"):
            for ex_name, stop, target in (("hold", 0.0, 0.0),
                                          ("stop0.5_target1.5", 0.5, 1.5),
                                          ("stop0.5_only", 0.5, 0.0)):
                def fn(bars, times, iv, te=te, mode=mode, stop=stop, target=target):
                    op = bars["09:15"][0]
                    S0 = bars[te][0]
                    if mode == "call":
                        kind = "C"
                    elif mode == "put":
                        kind = "P"
                    elif mode == "momentum":
                        kind = "C" if S0 >= op else "P"
                    else:
                        kind = "P" if S0 >= op else "C"
                    return sim_single(bars, times, te, iv, kind, stop, target)
                add_row("long_single", {"entry": te, "direction": mode, "exit": ex_name,
                                       "stop_x": stop, "target_x": target}, fn)

    # B. long ATM straddle
    for te in ENTRY_TIMES:
        for ex_name, stop, target in (("hold", 0.0, 0.0),
                                      ("stop0.5_target1.25", 0.5, 1.25),
                                      ("stop0.5_target1.5", 0.5, 1.5),
                                      ("stop0.5_only", 0.5, 0.0)):
            def fn(bars, times, iv, te=te, stop=stop, target=target):
                return sim_straddle_long(bars, times, te, iv, stop, target)
            add_row("long_straddle", {"entry": te, "direction": "both", "exit": ex_name,
                                      "stop_x": stop, "target_x": target}, fn)

    # C. short ATM straddle with stops
    for te in SHORT_TIMES:
        for ex_name, stop, tp in (("hold", 0.0, 0.0), ("stop1.5", 1.5, 0.0),
                                  ("stop2.0", 2.0, 0.0), ("stop1.5_tp0.5", 1.5, 0.5),
                                  ("stop2.0_tp0.5", 2.0, 0.5), ("stop2.0_tp0.25", 2.0, 0.25)):
            def fn(bars, times, iv, te=te, stop=stop, tp=tp):
                return sim_straddle_short(bars, times, te, iv, 0.0, stop, tp)
            add_row("short_straddle", {"entry": te, "otm_pct": 0.0, "exit": ex_name,
                                       "stop_x": stop, "tp_x": tp}, fn)

    # D. short strangles with stops
    for te in SHORT_TIMES:
        for otm in (0.0025, 0.005):
            for ex_name, stop, tp in (("hold", 0.0, 0.0), ("stop2.0", 2.0, 0.0),
                                      ("stop2.0_tp0.5", 2.0, 0.5)):
                def fn(bars, times, iv, te=te, otm=otm, stop=stop, tp=tp):
                    return sim_straddle_short(bars, times, te, iv, otm, stop, tp)
                add_row("short_strangle", {"entry": te, "otm_pct": round(otm * 100, 2),
                                           "exit": ex_name, "stop_x": stop, "tp_x": tp}, fn)

    tested = len(rows)
    full_fire = [r for r in rows if r.get("n") == UN and r.get("fires") == UN]
    pf_all = [r for r in full_fire if r["pf"] > 1.0]
    both = [r for r in pf_all if r["is_pf"] > 1.0 and r["oos_pf"] > 1.0]
    passed = [r for r in both if r["pf_no_top5"] > 1.0]

    def line(r):
        return (f"{r['family']:15s} entry={r['entry']} dir={str(r.get('direction','-')):8s} "
                f"otm={r.get('otm_pct',0):4} exit={r['exit']:18s} "
                f"n={r['n']:2d} ({r['per_usable_day']:.2f}/usable day, {r['per_all_expiry_day']:.2f}/all) "
                f"WR={r['wr']:4.1f} PF={r['pf']:5.2f} avg={r['avg']:+6d} "
                f"noTop5 PF={r['pf_no_top5']:5.2f} IS_PF={r['is_pf']:5.2f} OOS_PF={r['oos_pf']:5.2f}")

    # IV sensitivity for every passing row (and top 5 by PF if none pass)
    focus = passed if passed else sorted(full_fire, key=lambda x: x["pf"], reverse=True)[:5]
    sens = []
    for r in focus:
        for mult in (1.0, 1.30):
            d_ivs = {d: g.rvol(None, day_closes, d, mult) for d in usable}
            trs = []
            for d in usable:
                bars = sessions[d]
                te = r["entry"]
                if te not in bars:
                    continue
                iv = d_ivs[d]
                if r["family"] == "long_single":
                    op = bars["09:15"][0]
                    S0 = bars[te][0]
                    mode = r["direction"]
                    kind = ("C" if mode == "call" else "P" if mode == "put"
                            else ("C" if S0 >= op else "P") if mode == "momentum"
                            else ("P" if S0 >= op else "C"))
                    net = sim_single(bars, sorted(bars), te, iv, kind, r["stop_x"], r["target_x"])
                elif r["family"] == "long_straddle":
                    net = sim_straddle_long(bars, sorted(bars), te, iv, r["stop_x"], r["target_x"])
                else:
                    net = sim_straddle_short(bars, sorted(bars), te, iv,
                                             r["otm_pct"] / 100.0, r["stop_x"], r["tp_x"])
                if net is not None:
                    trs.append({"date": d, "net": net})
            sens.append({**{k: r[k] for k in ("family", "entry", "exit")},
                         "direction": r.get("direction"), "iv_mult": mult,
                         **stats(trs, UN, len(trs))})

    payload = {"expiry_sessions": len(expiry), "usable_sessions": UN,
               "rows_tested": tested, "rows_trade_every_session": len(full_fire),
               "rows_pf_gt_1": len(pf_all), "rows_both_halves_gt_1": len(both),
               "rows_pass_all_checks": len(passed),
               "pass_definition": "n==usable sessions AND PF>1 AND IS PF>1 AND OOS PF>1 AND PF without top 5 >1",
               "passed": passed, "rows": rows, "iv_sensitivity": sens}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"expiry sessions={len(expiry)} usable={UN} rows tested={tested} "
          f"trade every session={len(full_fire)} PF>1={len(pf_all)} "
          f"both halves>1={len(both)} PASS ALL={len(passed)}")
    print("\nTop 25 by PF (all rows on the 57 usable sessions):")
    for r in sorted(full_fire, key=lambda x: x["pf"], reverse=True)[:25]:
        print("  " + line(r))
    if passed:
        print(f"\nROWS THAT PASS ALL CHECKS ({len(passed)}):")
        for r in passed:
            print("  " + line(r))
    print("\nPassing rows re-run at IV x1.0 / x1.30:" if passed else "\nTop 5 re-run at IV x1.0 / x1.30:")
    for r in sens:
        print(f"  {r['family']:15s} entry={r['entry']} dir={str(r.get('direction')):8s} exit={r['exit']:18s} "
              f"iv={r['iv_mult']} n={r['n']} PF={r['pf']} avg={r['avg']:+d} noTop5 PF={r['pf_no_top5']} "
              f"IS_PF={r['is_pf']} OOS_PF={r['oos_pf']}")
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
