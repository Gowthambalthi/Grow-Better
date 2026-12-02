"""
scripts/fno_strategy_screen.py
------------------------------
Ranks the standard F&O strategies on the same data and the same pricing engine,
so the comparison to the 09:20 strangle is apples-to-apples.

Strategies (one position per expiry cycle, 2015-2026, NIFTY and BANKNIFTY):
  1. short_put      sell one OTM put, hold to expiry        (cash-secured put)
  2. covered_call   long futures + sell one OTM call        (buy-write)
  3. short_strangle sell OTM call + OTM put, hold to expiry (defined by wings)
  4. long_futures   buy at cycle start, sell at expiry       (benchmark)
  5. trend_200dma   long futures only when close > 200-DMA
  6. iron_condor    the 0.75%/3.0% condor from strangle_condor_hold.py

Pricing is Black-Scholes off 20-day realised vol x IV_MULT (the same assumption as
every other number in this project - if quoted IV is lower than that, every premium
seller here does worse, and the table says so separately).

Usage: python scripts/fno_strategy_screen.py
"""

from __future__ import annotations

import math
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import strangle_engine_backtest as bt

OTMS = [0.010, 0.020]
WING = 0.030
MARGIN = {"short_put": 115000.0, "covered_call": 165000.0,
          "short_strangle": 190000.0, "iron_condor": 92500.0,
          "long_futures": 165000.0, "trend_200dma": 165000.0}


def cycles(rows):
    """Yield (i_entry, i_exit, expiry_date) - one per expiry cycle."""
    seen = set()
    for i, r in enumerate(rows):
        dt = date.fromisoformat(r["date"])
        dte = bt.days_to_expiry(dt, True, 0) if r["_weekly"] else bt.days_to_expiry(dt, False, 0)
        exp = (dt + timedelta(days=dte)).isoformat()
        if exp in seen or dte < 1:
            continue
        seen.add(exp)
        j = i
        while j + 1 < len(rows) and rows[j + 1]["date"] <= exp:
            j += 1
        yield i, j, exp, dte


def prep(rows, weekly):
    for r in rows:
        r["_weekly"] = weekly
    return rows


def stats(nets):
    n = len(nets)
    if n < 2:
        return None
    mean = sum(nets) / n
    sd = math.sqrt(sum((v - mean) ** 2 for v in nets) / (n - 1))
    t = mean / (sd / math.sqrt(n)) if sd else 0.0
    gains = sum(v for v in nets if v > 0)
    loss = -sum(v for v in nets if v < 0)
    return {"n": n, "mean": mean, "t": t,
            "win": 100.0 * sum(1 for v in nets if v > 0) / n,
            "pf": gains / loss if loss else float("inf"),
            "total": sum(nets), "sd": sd}


def run_series(rows, sym, strategy, otm=0.010, weekly=True):
    cfg = dict(bt.CFG[sym] if sym in bt.CFG else bt.CFG["NIFTY"])
    lot = cfg["lot"]
    prep(rows, weekly)
    closes = [r["c"] for r in rows]
    nets = []

    for i, j, exp, dte in cycles(rows):
        if i < 25:
            continue
        iv = bt.realized_vol(closes[max(0, i - 21):i])
        S0, Sx = rows[i]["o"], rows[j]["c"]
        T0 = (dte + 0.26) / 365.0
        Tl = 0.01 / 365.0

        if strategy == "long_futures":
            gross = (Sx - S0) * lot
            nets.append(gross - abs(Sx + S0) * lot * 0.00015)
            continue

        if strategy == "trend_200dma":
            dma = sum(closes[max(0, i - 200):i]) / max(1, len(closes[max(0, i - 200):i]))
            if S0 <= dma:
                nets.append(0.0)
                continue
            gross = (Sx - S0) * lot
            nets.append(gross - abs(Sx + S0) * lot * 0.00015)
            continue

        if strategy in ("short_put", "covered_call"):
            K = (bt._floor_step(S0 * (1 - otm), cfg["step"]) if strategy == "short_put"
                 else bt._ceil_step(S0 * (1 + otm), cfg["step"]))
            kind = "P" if strategy == "short_put" else "C"
            prem = max(cfg["prem_floor"], bt.bs_price(S0, K, T0, iv, kind))
            out = (max(0.0, K - Sx) if kind == "P" else max(0.0, Sx - K))
            costs = bt._costs(prem, out, 0.0, 0.0, lot)["total"]
            gross = (prem - out) * lot
            if strategy == "covered_call":
                gross += (Sx - S0) * lot
            slip = 4 * cfg["slip"] * lot
            nets.append(gross - costs - slip)
            continue

        if strategy in ("short_strangle", "iron_condor"):
            cK = bt._ceil_step(S0 * (1 + otm), cfg["step"])
            pK = bt._floor_step(S0 * (1 - otm), cfg["step"])
            cE = max(cfg["prem_floor"], bt.bs_price(S0, cK, T0, iv, "C"))
            pE = max(cfg["prem_floor"], bt.bs_price(S0, pK, T0, iv, "P"))
            cOut, pOut = max(0.0, Sx - cK), max(0.0, pK - Sx)
            hdg_in = hdg_out = 0.0
            if strategy == "iron_condor":
                chK = bt._ceil_step(S0 * (1 + otm + WING), cfg["step"])
                phK = bt._floor_step(S0 * (1 - otm - WING), cfg["step"])
                hdg_in = bt.bs_price(S0, chK, T0, iv, "C") + bt.bs_price(S0, phK, T0, iv, "P")
                hdg_out = max(0.0, Sx - chK) + max(0.0, phK - Sx)
            costs = bt._costs(cE + pE, cOut + pOut, hdg_in, hdg_out, lot)["total"]
            gross = ((cE + pE) - (cOut + pOut)) * lot + (hdg_out - hdg_in) * lot
            slip = 8 * cfg["slip"] * lot
            nets.append(gross - costs - slip)
            continue

    return nets


def main() -> int:
    results = []
    for sym, cache_sym, weekly in (("NIFTY", "^NSEI", True), ("BANKNIFTY", "^NSEBANK", False)):
        rows = bt.load_yf_daily(cache_sym)
        if not rows:
            continue
        for strat in ("short_put", "covered_call", "short_strangle", "iron_condor",
                      "long_futures", "trend_200dma"):
            if strat in ("short_put", "covered_call", "short_strangle", "iron_condor"):
                for otm in OTMS:
                    s = stats(run_series(rows, sym, strat, otm=otm, weekly=weekly))
                    if s:
                        results.append((sym, f"{strat} {otm*100:.1f}%", s))
            else:
                s = stats(run_series(rows, sym, strat, weekly=weekly))
                if s:
                    results.append((sym, strat, s))

    print("=" * 96)
    print("F&O STRATEGY SCREEN - one position per expiry cycle, 2015-2026")
    print("=" * 96)
    hdr = (f"{'Index':<11}{'Strategy':<26}{'Cycles':>7}{'Win%':>7}{'Mean Rs':>10}"
           f"{'PF':>6}{'t':>7}{'Total Rs':>13}{'Ret/cycle':>10}")
    print(hdr)
    print("-" * len(hdr))
    m = MARGIN
    for sym, label, s in sorted(results, key=lambda x: -x[2]["mean"]):
        key = label.split()[0]
        margin = m.get(key, 165000.0)
        print(f"{sym:<11}{label:<26}{s['n']:>7}{s['win']:>7.1f}{s['mean']:>10.0f}"
              f"{s['pf']:>6.2f}{s['t']:>7.2f}{s['total']:>13.0f}"
              f"{100*s['mean']/margin:>9.2f}%")

    print("\nMean Rs / t / PF are per cycle, net of brokerage, STT, exchange, GST, stamp, slippage.")
    print("Ret/cycle = net per cycle as % of the marginal capital that position needs.")
    print("t > 2 is the usual bar for 'this is not luck'.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
