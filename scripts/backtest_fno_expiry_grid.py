"""Wide NIFTY expiry-day (0DTE) option-strategy grid — model-priced.

Same data and caveats as scripts/backtest_fno_expiry_0dte.py: real NIFTY 1m path
(327 sessions, 64 expiry sessions: Tuesday from 2025-09-01, Thursday before that),
Black-Scholes premiums at IV = 20d realised vol x 1.15, full cost stack, lot 65.
Premiums are modelled, NOT real quotes.

Grid:
  1. Short straddle / strangle (OTM 0, 0.25%, 0.5%) at entry 09:21, 10:30, 12:00,
     13:30, 14:00; stop 0 (hold), 1.5x or 2.0x premium.
  2. Credit spreads at 09:45 (trend side = sell the side the morning move went away
     from; fade side = sell the side the move went toward), 0.5% short / 1.0% long.
  3. Long ATM option on a 15-minute opening-range break (first break before 12:00),
     stop 0.5x premium, target 1.5x premium, else 15:28.
  4. Last-30-minute momentum: body >= 0.5/0.6/0.7 of the 14:56-15:00 candle, direction
     candle, buy ATM option at 15:00, exit 15:28.

Output: data/fno_expiry_grid_results.json
"""

import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    ROOT / "data/ohlcv_1m_full/NIFTY.json",
    ROOT / "data/ohlcv_1m_tape14/NIFTY.json",
    ROOT / "data/ohlcv_1m_news/NIFTY.json",
]
OUT = ROOT / "data/fno_expiry_grid_results.json"
LOT = 65
R = 0.065
SLIP = 0.5
EXPIRY_CHANGE = "2025-09-01"
SPLIT = "2026-03-01"


def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs(S, K, T, sig, kind):
    if S <= 0 or K <= 0:
        return 0.0
    if T <= 0:
        return max(0.0, S - K) if kind == "C" else max(0.0, K - S)
    sig = max(sig, 1e-4)
    sq = math.sqrt(T)
    dp = (math.log(S / K) + (R + 0.5 * sig * sig) * T) / (sig * sq)
    dm = dp - sig * sq
    if kind == "C":
        return S * ncdf(dp) - K * math.exp(-R * T) * ncdf(dm)
    return K * math.exp(-R * T) * ncdf(-dm) - S * ncdf(-dp)


def mins(t):
    return int(t[:2]) * 60 + int(t[3:5])


def tenor(t):
    return max(1.0, 15 * 60 + 30 - mins(t)) / (365.0 * 24.0 * 60.0)


def is_expiry_day(d):
    import pandas as pd
    return (pd.Timestamp(d).weekday() == 1) if d >= EXPIRY_CHANGE else (pd.Timestamp(d).weekday() == 3)


def cost(buy_to, sell_to, orders, legs):
    br = 20.0 * orders
    stt = 0.0010 * sell_to
    txn = 0.0003503 * (buy_to + sell_to)
    gst = 0.18 * (br + txn)
    sebi = 0.0000010 * (buy_to + sell_to)
    stamp = 0.00003 * buy_to
    return br + stt + txn + gst + sebi + stamp + legs * 2 * SLIP * LOT


def load():
    data = {}
    for f in FILES:
        if not f.exists():
            continue
        for c in json.loads(f.read_text(encoding="utf-8")).get("candles", []):
            ts = str(c[0])
            d, t = ts[:10], ts[11:16]
            if "09:15" <= t <= "15:29":
                data.setdefault(d, {})[t] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
    return data


def rvol(days, day_closes, d, mult=1.15):
    cs = day_closes.get(d, [])
    if len(cs) < 21:
        return None
    r = np.diff(np.log(np.array(cs[-21:], dtype=float)))
    v = math.sqrt(float(np.var(r, ddof=1)) * 252.0) * mult
    return min(0.60, max(0.08, v))


def summarize(trs):
    n = len(trs)
    if n == 0:
        return {"n": 0}
    p = np.array([t["net"] for t in trs], dtype=float)
    w = p[p > 0]
    l = p[p <= 0]
    gw = float(w.sum())
    gl = float(abs(l.sum())) or 1e-9
    m = float(p.mean())
    se = float(p.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    return {"n": n, "win_pct": round(len(w) / n * 100, 1), "pf": round(gw / gl, 2),
            "avg": round(m, 0), "ci": [round(m - 1.96 * se, 0), round(m + 1.96 * se, 0)],
            "total": round(float(p.sum()), 0)}


def scan_short_vol(sessions, day_closes, expiry_days, te, otm, sl_mult, mult=1.15):
    trs = []
    for d in expiry_days:
        bars = sessions[d]
        times = sorted(bars)
        iv = rvol(None, day_closes, d, mult)
        if iv is None or len(bars) < 250 or te not in bars:
            continue
        S0 = bars[te][0]
        T0 = tenor(te)
        kc = math.ceil(S0 * (1 + otm) / 50.0) * 50.0
        kp = math.floor(S0 * (1 - otm) / 50.0) * 50.0
        prem = bs(S0, kc, T0, iv, "C") + bs(S0, kp, T0, iv, "P")
        if prem <= 0.5:
            continue
        exit_prem = None
        for t in times:
            if t <= te:
                continue
            S = bars[t][3]
            Tt = tenor(t)
            mark = bs(S, kc, Tt, iv, "C") + bs(S, kp, Tt, iv, "P")
            if sl_mult and mark >= prem * sl_mult:
                exit_prem = mark
                break
            exit_prem = mark
        if exit_prem is None:
            continue
        gross = (prem - exit_prem) * LOT
        c = cost(exit_prem * LOT, prem * LOT, 4, 2)
        trs.append({"date": d, "net": gross - c})
    return trs


def scan_last30(sessions, day_closes, expiry_days, body_min, mult=1.15):
    trs = []
    for d in expiry_days:
        bars = sessions[d]
        times = sorted(bars)
        iv = rvol(None, day_closes, d, mult)
        if iv is None or len(bars) < 250:
            continue
        win = [bars[t] for t in times if "14:56" <= t <= "15:00"]
        if len(win) < 4:
            continue
        o, c = win[0][0], win[-1][3]
        h = max(x[1] for x in win)
        l = min(x[2] for x in win)
        rng = h - l
        if rng <= 0 or abs(c - o) < body_min * rng:
            continue
        if "15:01" not in bars:
            continue
        kind = "C" if c > o else "P"
        S0 = bars["15:01"][0]
        k = round(S0 / 50.0) * 50.0
        prem = bs(S0, k, tenor("15:01"), iv, kind)
        Sx = bars[times[-1]][3]
        pay = max(0.0, Sx - k) if kind == "C" else max(0.0, k - Sx)
        cc = cost(prem * LOT, pay * LOT, 2, 1)
        trs.append({"date": d, "net": (pay - prem) * LOT - cc})
    return trs


def scan_orb_long(sessions, day_closes, expiry_days, mult=1.15, use_stops=True):
    """15m opening range (09:15-09:29); first 1m close outside before 12:00;
    buy ATM option at the NEXT minute open. Exit at 15:28, or at 0.5x / 1.5x
    premium when use_stops is true."""
    trs = []
    for d in expiry_days:
        bars = sessions[d]
        times = sorted(bars)
        iv = rvol(None, day_closes, d, mult)
        if iv is None or len(bars) < 250:
            continue
        orb = [bars[t] for t in times if "09:15" <= t <= "09:29"]
        if len(orb) < 5:
            continue
        ohi = max(b[1] for b in orb)
        olo = min(b[2] for b in orb)
        entered = None
        for i, t in enumerate(times):
            if not ("09:30" <= t <= "12:00"):
                continue
            c = bars[t][3]
            if c > ohi or c < olo:
                if i + 1 < len(times):
                    te = times[i + 1]
                    kind = "C" if c > ohi else "P"
                    entered = (te, kind, bars[te][0])
                break
        if not entered:
            continue
        te, kind, S0 = entered
        k = round(S0 / 50.0) * 50.0
        T0 = tenor(te)
        prem = bs(S0, k, T0, iv, kind)
        if prem <= 1.0:
            continue
        exit_prem = None
        for t in times:
            if t < te:
                continue
            S = bars[t][3]
            mark = bs(S, k, tenor(t), iv, kind)
            if use_stops and mark <= 0.5 * prem:
                exit_prem = mark
                break
            if use_stops and mark >= 1.5 * prem:
                exit_prem = mark
                break
            exit_prem = mark
        if exit_prem is None:
            continue
        gross = (exit_prem - prem) * LOT
        cc = cost(prem * LOT, exit_prem * LOT, 2, 1)
        trs.append({"date": d, "net": gross - cc})
    return trs


def credit_spread(sessions, day_closes, d, iv, te, mode, mult=1.15):
    bars = sessions[d]
    times = sorted(bars)
    S0 = bars[te][0]
    op = bars["09:15"][0]
    up = S0 > op
    use_call = (up and mode == "trend") or ((not up) and mode == "fade")
    side = "C" if use_call else "P"
    sgn = 1 if side == "C" else -1
    sk = round(S0 * (1 + sgn * 0.005) / 50.0) * 50.0
    lk = round(S0 * (1 + sgn * 0.010) / 50.0) * 50.0
    T0 = tenor(te)
    se = bs(S0, sk, T0, iv, side)
    le = bs(S0, lk, T0, iv, side)
    credit = se - le
    if credit <= 0.2:
        return None
    exit_prem = None
    for t in times:
        if t <= te:
            continue
        S = bars[t][3]
        Tt = tenor(t)
        mark = bs(S, sk, Tt, iv, side) - bs(S, lk, Tt, iv, side)
        if mark >= 2.0 * credit:
            exit_prem = mark
            break
        exit_prem = mark
    if exit_prem is None:
        return None
    gross = (credit - exit_prem) * LOT
    buy_to = (le + exit_prem) * LOT
    sell_to = (se + 0.0) * LOT
    cc = cost(buy_to, sell_to, 4, 2)
    return {"date": d, "net": gross - cc}


def main():
    sessions = load()
    days = sorted(sessions)
    day_closes = {}
    seq = []
    for d in days:
        day_closes[d] = list(seq)
        seq.append(sessions[d][max(sessions[d])][3])
    expiry = [d for d in days if is_expiry_day(d)]

    rows = []
    for mult in (1.0, 1.15, 1.30):
        for te in ("09:21", "10:30", "12:00", "13:30", "14:00"):
            for otm in (0.0, 0.0025, 0.005):
                for sl in (0.0, 1.5, 2.0):
                    trs = scan_short_vol(sessions, day_closes, expiry, te, otm, sl, mult)
                    rows.append({"family": "short_vol", "iv_mult": mult, "entry": te,
                                 "otm_pct": round(otm * 100, 2), "sl_x": sl, **summarize(trs),
                                 "is": summarize([t for t in trs if t["date"] < SPLIT]),
                                 "oos": summarize([t for t in trs if t["date"] >= SPLIT])})

    # credit spreads at 09:45
    for mult in (1.0, 1.15, 1.30):
        for mode in ("trend", "fade"):
            trs = []
            for d in expiry:
                iv = rvol(None, day_closes, d, mult)
                if iv is None or "09:45" not in sessions[d] or len(sessions[d]) < 250:
                    continue
                r = credit_spread(sessions, day_closes, d, iv, "09:45", mode)
                if r:
                    trs.append(r)
            rows.append({"family": "credit_spread_0945", "iv_mult": mult, "mode": mode,
                         **summarize(trs), "is": summarize([t for t in trs if t["date"] < SPLIT]),
                         "oos": summarize([t for t in trs if t["date"] >= SPLIT])})

    for bm in (0.5, 0.6, 0.7):
        trs = scan_last30(sessions, day_closes, expiry, bm, 1.15)
        rows.append({"family": "last30_momentum", "body_min": bm, **summarize(trs),
                     "is": summarize([t for t in trs if t["date"] < SPLIT]),
                     "oos": summarize([t for t in trs if t["date"] >= SPLIT])})

    for mult in (1.0, 1.15, 1.30):
        for use_stops in (False, True):
            trs = scan_orb_long(sessions, day_closes, expiry, mult, use_stops)
            rows.append({"family": "orb_15m_long_option", "iv_mult": mult,
                         "stops": "0.5x/1.5x" if use_stops else "hold", **summarize(trs),
                         "is": summarize([t for t in trs if t["date"] < SPLIT]),
                         "oos": summarize([t for t in trs if t["date"] >= SPLIT])})

    good = [r for r in rows if r.get("n", 0) > 0]
    positive_all = [r for r in good if r["avg"] > 0]
    positive_oos = [r for r in good if r.get("oos", {}).get("avg", 0) > 0]
    payload = {"expiry_sessions": len(expiry), "sessions_total": len(days),
               "split": SPLIT, "rows_total": len(rows),
               "rows_tested": len(good), "rows_positive_all": len(positive_all),
               "rows_positive_oos": len(positive_oos), "rows": rows}
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"expiry sessions={len(expiry)} grid rows={len(rows)} tested={len(good)} "
          f"positive all={len(positive_all)} positive OOS={len(positive_oos)}")
    print("\nTop 12 by full-sample avg (IS/OOS shown; read the OOS next to it):")
    for r in sorted(good, key=lambda x: x["avg"], reverse=True)[:12]:
        print(f"  {r['family']:20s} {json.dumps({k: v for k, v in r.items() if k in ('entry','otm_pct','sl_x','mode','body_min','iv_mult','stops')})} "
              f"n={r['n']:3d} WR={r['win_pct']:5.1f} PF={r['pf']:5.2f} avg={r['avg']:+7.0f} "
              f"CI={r['ci']} IS_avg={r['is'].get('avg',0):+7.0f} OOS_avg={r['oos'].get('avg',0):+7.0f} "
              f"OOS_PF={r['oos'].get('pf',0)}")
    print("\nPositive OOS rows:")
    for r in positive_oos:
        print(f"  {r['family']:20s} {json.dumps({k: v for k, v in r.items() if k in ('entry','otm_pct','sl_x','mode','body_min','iv_mult','stops')})} "
              f"n={r['n']:3d} avg={r['avg']:+7.0f} OOS n={r['oos'].get('n')} OOS_avg={r['oos'].get('avg',0):+7.0f} "
              f"OOS_CI={r['oos'].get('ci')}")
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
