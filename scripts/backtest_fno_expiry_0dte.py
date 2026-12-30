"""NIFTY expiry-day (0DTE) options strategies, priced with Black-Scholes on real 1m tape.

WHAT IS REAL: the NIFTY 1-minute price path (298 sessions Jul-2025..Sep-2026 plus the
Oct-Dec 2026 tapes), expiry dates, transaction cost stack, lot size 65.

WHAT IS MODELLED, NOT REAL: option premiums. This repo has no historical option-chain
database. Each leg is priced with Black-Scholes at IV = 20-day realised vol x multiplier,
with time to the 15:30 close shrinking bar by bar. The equity is therefore a test of the
variance-risk-premium assumption (SSRN 7722539: on NIFTY expiry day implied variance runs
~1.37x realised, i.e. vol ~1.17x), not a replay of quoted option prices. Sensitivity to the
IV multiplier is reported beside every row.

Strategies (one per expiry session, expiry weekday = Tuesday from 2025-09-01, Thursday before):
  A. Short ATM straddle, entry 09:21, hold to 15:28 settlement.
  B. Short iron condor: sell +/-0.5%, buy +/-1.2% wings, entry 09:21, hold to settlement.
  C. Short ATM straddle at 13:30, hold to settlement (afternoon theta).
  D. Last-30-minute momentum: strong 14:56-15:00 candle (body >= 60% of range), buy the
     same-direction ATM option at 15:00, exit at 15:28 settlement (SSRN 7330098: hedge
     unwinding concentrates in the last 30 minutes).

Output: data/fno_expiry_0dte_results.json
"""

import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
FILES = [
    ROOT / "data/ohlcv_1m_full/NIFTY.json",
    ROOT / "data/ohlcv_1m_tape14/NIFTY.json",
    ROOT / "data/ohlcv_1m_news/NIFTY.json",
]
OUT = ROOT / "data/fno_expiry_0dte_results.json"
LOT = 65
R = 0.065
IV_MULT = 1.15
IV_FLOOR, IV_CAP = 0.08, 0.60
SLIP_PTS = 0.5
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


def tenor(minute_of_day):
    mins = max(1.0, 15 * 60 + 30 - minute_of_day)
    return mins / (365.0 * 24.0 * 60.0)


def mins(t):
    return int(t[:2]) * 60 + int(t[3:5])


def is_expiry_day(d: str) -> bool:
    wd = pd.Timestamp(d).weekday()
    return (wd == 1) if d >= EXPIRY_CHANGE else (wd == 3)


def wilson(wins, n):
    if n == 0:
        return [0.0, 0.0]
    z = 1.96
    p = wins / n
    den = 1 + z * z / n
    c = (p + z * z / (2 * n)) / den
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / den
    return [round(max(0, c - h) * 100, 2), round(min(1, c + h) * 100, 2)]


def costs_inr(buy_turnover, sell_turnover, orders, legs):
    brokerage = 20.0 * orders
    stt = 0.0010 * sell_turnover
    txn = 0.0003503 * (buy_turnover + sell_turnover)
    gst = 0.18 * (brokerage + txn)
    sebi = 0.0000010 * (buy_turnover + sell_turnover)
    stamp = 0.00003 * buy_turnover
    slip = legs * 2 * SLIP_PTS * LOT
    return brokerage + stt + txn + gst + sebi + stamp + slip


def metrics(trades, label):
    n = len(trades)
    if n == 0:
        return {"label": label, "trades": 0}
    pnls = np.array([t["net"] for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]
    gw = float(wins.sum())
    gl = float(abs(losses.sum())) or 1e-9
    mean = float(pnls.mean())
    se = float(pnls.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    cum = np.cumsum(pnls)
    dd = float(np.max(np.maximum.accumulate(cum) - cum))
    return {
        "label": label,
        "trades": n,
        "win_rate_pct": round(len(wins) / n * 100, 1),
        "win_rate_ci95": wilson(len(wins), n),
        "profit_factor": round(gw / gl, 2),
        "avg_net_inr": round(mean, 1),
        "avg_net_ci95_inr": [round(mean - 1.96 * se, 1), round(mean + 1.96 * se, 1)],
        "total_net_inr": round(float(pnls.sum()), 1),
        "max_drawdown_inr": round(dd, 1),
    }


def load_sessions():
    data = {}
    for f in FILES:
        if not f.exists():
            continue
        candles = json.loads(f.read_text(encoding="utf-8")).get("candles", [])
        for c in candles:
            ts = str(c[0])
            d, t = ts[:10], ts[11:16]
            if not ("09:15" <= t <= "15:29"):
                continue
            data.setdefault(d, {})[t] = (
                float(c[1]), float(c[2]), float(c[3]), float(c[4]))
    return data


def realized_vol(closes, mult):
    if len(closes) < 21:
        return None
    arr = np.log(np.array(closes[-21:], dtype=float))
    r = np.diff(arr)
    var = float(np.var(r, ddof=1))
    return min(IV_CAP, max(IV_FLOOR, math.sqrt(var * 252.0) * mult))


def run_strategy(sessions, day_closes, expiry_days, iv_mult):
    out = {"A_straddle_0921": [], "B_condor_0921": [], "C_straddle_1330": [],
           "D_last30_momentum": []}
    for d in expiry_days:
        bars1 = sessions[d]
        if len(bars1) < 300:
            continue
        times = sorted(bars1.keys())
        closes = day_closes.get(d, [])
        iv = realized_vol(closes, iv_mult)
        if iv is None:
            continue
        # 1m -> 5m closes for entry reference
        c0921 = bars1.get("09:21", bars1[times[0]])[3]
        c1330 = bars1.get("13:30", c0921)[3]
        c1528 = bars1[times[-1]][3]
        c1500 = bars1.get("15:00", bars1[times[-1]])[3]

        # --- A: short ATM straddle at 09:21 ---
        k = round(c0921 / 50.0) * 50.0
        T0 = tenor(mins("09:21"))
        ce = bs(c0921, k, T0, iv, "C")
        pe = bs(c0921, k, T0, iv, "P")
        prem = ce + pe
        settle = abs(c1528 - k)
        gross = (prem - settle) * LOT
        cost = costs_inr(settle * LOT, prem * LOT, 4, 2)
        out["A_straddle_0921"].append({"date": d, "net": round(gross - cost, 1),
                                       "iv": round(iv * 100, 1), "spot": c0921})

        # --- B: iron condor +/-0.5% short, +/-1.2% long ---
        sc = math.ceil(c0921 * 1.005 / 50.0) * 50.0
        sp = math.floor(c0921 * 0.995 / 50.0) * 50.0
        lc = math.ceil(c0921 * 1.012 / 50.0) * 50.0
        lp = math.floor(c0921 * 0.988 / 50.0) * 50.0
        sce = bs(c0921, sc, T0, iv, "C")
        spe = bs(c0921, sp, T0, iv, "P")
        lce = bs(c0921, lc, T0, iv, "C")
        lpe = bs(c0921, lp, T0, iv, "P")
        credit = (sce + spe) - (lce + lpe)
        short_pay = max(0.0, c1528 - sc) + max(0.0, sp - c1528)
        long_pay = max(0.0, c1528 - lc) + max(0.0, lp - c1528)
        net_pts = credit - (short_pay - long_pay)
        buy_turn = (lce + lpe + short_pay) * LOT
        sell_turn = (sce + spe + long_pay) * LOT
        cost = costs_inr(buy_turn, sell_turn, 8, 4)
        out["B_condor_0921"].append({"date": d, "net": round(net_pts * LOT - cost, 1)})

        # --- C: short ATM straddle at 13:30 ---
        k2 = round(c1330 / 50.0) * 50.0
        T1 = tenor(mins("13:30"))
        prem2 = bs(c1330, k2, T1, iv, "C") + bs(c1330, k2, T1, iv, "P")
        settle2 = abs(c1528 - k2)
        cost = costs_inr(settle2 * LOT, prem2 * LOT, 4, 2)
        out["C_straddle_1330"].append({"date": d, "net": round((prem2 - settle2) * LOT - cost, 1)})

        # --- D: last-30-minute momentum on the 14:56-15:00 5m candle ---
        window = [bars1[t] for t in times if "14:56" <= t <= "15:00"]
        if len(window) >= 4:
            o5 = window[0][0]
            h5 = max(x[1] for x in window)
            l5 = min(x[2] for x in window)
            c5 = window[-1][3]
            rng = h5 - l5
            if rng > 0 and abs(c5 - o5) >= 0.60 * rng:
                kind = "C" if c5 > o5 else "P"
                k3 = round(c5 / 50.0) * 50.0
                T2 = tenor(mins("15:00"))
                prem3 = bs(c5, k3, T2, iv, kind)
                pay = max(0.0, c1528 - k3) if kind == "C" else max(0.0, k3 - c1528)
                cost = costs_inr(prem3 * LOT, pay * LOT, 2, 1)
                out["D_last30_momentum"].append({"date": d, "net": round((pay - prem3) * LOT - cost, 1)})
    return out


def main():
    sessions = load_sessions()
    days = sorted(sessions.keys())
    day_closes = {}
    seq = []
    for d in days:
        day_closes[d] = list(seq)
        last = sessions[d][max(sessions[d].keys())][3]
        seq.append(last)

    expiry_days = [d for d in days if is_expiry_day(d)]
    res = run_strategy(sessions, day_closes, expiry_days, IV_MULT)
    sens = {}
    for mult in (1.0, 1.15, 1.30):
        s = run_strategy(sessions, day_closes, expiry_days, mult)
        sens[str(mult)] = {k: metrics(v, f"{k} iv={mult}") for k, v in s.items()}

    payload = {
        "universe": "NIFTY index",
        "sessions_total": len(days),
        "expiry_sessions": len(expiry_days),
        "date_range": [days[0], days[-1]],
        "expiry_rule": "Tuesday from 2025-09-01, Thursday before",
        "lot": LOT,
        "split": SPLIT,
        "cost_bps_note": "per-leg brokerage+STT+txn+GST+SEBI+stamp + 0.5 pt slippage per leg side",
        "iv_model": f"Black-Scholes, IV = 20d realised vol x {IV_MULT}",
        "results": {},
        "sensitivity": sens,
    }
    for name, trs in res.items():
        payload["results"][name] = {
            "all": metrics(trs, name),
            "in_sample_before_split": metrics([t for t in trs if t["date"] < SPLIT], name + "_IS"),
            "out_of_sample_after_split": metrics([t for t in trs if t["date"] >= SPLIT], name + "_OOS"),
        }
    OUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    print(f"NIFTY expiry-day study: {len(days)} sessions, {len(expiry_days)} expiry sessions "
          f"({days[0]} -> {days[-1]})")
    for name, v in payload["results"].items():
        a, o = v["all"], v["out_of_sample_after_split"]
        print(f"\n{name}")
        print(f"  all n={a['trades']:3d} WR={a['win_rate_pct']:5.1f}% PF={a['profit_factor']:5.2f} "
              f"avg=Rs{a['avg_net_inr']:+.0f} CI={a['avg_net_ci95_inr']} total=Rs{a['total_net_inr']:+.0f} "
              f"DD=Rs{a['max_drawdown_inr']:+.0f}")
        if o['trades']:
            print(f"  OOS n={o['trades']:3d} WR={o['win_rate_pct']:5.1f}% PF={o['profit_factor']:5.2f} "
                  f"avg=Rs{o['avg_net_inr']:+.0f} total=Rs{o['total_net_inr']:+.0f}")
    print("\nIV sensitivity (avg net Rs / expiry session, all):")
    for mult, d in sens.items():
        row = " | ".join(f"{k.split('_')[0]} {d[k].get('avg_net_inr', 0):+.0f}" for k in d)
        print(f"  IV x{mult}: {row}")
    print(f"\nwritten: {OUT}")


if __name__ == "__main__":
    main()
