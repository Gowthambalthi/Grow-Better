"""
scripts/backtest_ict_fvg_breakout_of.py
---------------------------------------
Second ICT test (opposite premise to the sweep fade):
LIQUIDITY VOID BREAKOUT + FVG + ORDER FLOW.

Research basis (SSRN):
  * Barot (2026), SSRN 7148099: FVG alone has no tradeable edge; test FVG with
    another condition (here: a level breakout).
  * Cont, Kukanov, Stoikov (2014), SSRN 1712822: order flow imbalance drives
    short-horizon price change -> test FOLLOW the aligned delta.
  * Barot 2026 / repo prior tests: continuation FVG without a sweep is weak;
    here the FVG must come right after a PDH/PDL, 3-day or opening-range breakout.

Rules (15m signal, 1m exit, 205 F&O stocks, 577 sessions):
  1. BREAKOUT: 15m bar 09:30-14:00 closes above PDH / 3-day high / ORB high
     (LONG) or below PDL / 3-day low / ORB low (SHORT).
  2. FVG: within the next 3 bars a 15m FVG forms in the breakout direction
     (gap >= 0.15 ATR14, middle candle in direction).
  3. RETEST: within the next 8 bars price touches the FVG and closes back in
     the breakout direction (beyond gap mid). Entry next 15m open. Stop = gap
     far edge -/+ 0.3 ATR. Targets 1.5R / 2.0R, forced exit 15:25 IST.
  4. ORDER FLOW: breakout-bar RVOL >= 1.5, breakout delta aligned >= 15,
     trigger delta aligned >= 15, VWAP side, morning, 10:00-11:00.

Cost 0.06% round trip (NSE MIS). Train < 2025-10-01, OOS >= 2025-10-01.
Output: data/ict_fvg_breakout_of_results.json
"""

import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, TRAIN_CUTOFF  # noqa: E402
from backtest_ict_fvg_liq_of import (  # noqa: E402
    D1M, ROOT, MIN_RISK, MAX_RISK, M1510, M0915, _load_json, simulate, load_symbol, stats,
)

OUT = ROOT / "data/ict_fvg_breakout_of_results.json"


def scan_symbol_bk(sym, trades, dates_seen):
    df1 = load_symbol(sym)
    if df1 is None:
        return False
    O1 = df1["open"].to_numpy(dtype=float)
    H1 = df1["high"].to_numpy(dtype=float)
    L1 = df1["low"].to_numpy(dtype=float)
    C1 = df1["close"].to_numpy(dtype=float)
    V1 = df1["volume"].to_numpy(dtype=float)
    rng1 = np.maximum(H1 - L1, 1e-9)
    bf = np.clip((C1 - L1) / rng1, 0.0, 1.0)
    delta1 = V1 * (bf - 0.5)
    idx1_ns = df1.index.asi8
    ts1_to_idx = {int(t): i for i, t in enumerate(idx1_ns)}
    min1 = df1.index.hour * 60 + df1.index.minute
    date1 = df1.index.strftime("%Y-%m-%d").to_numpy()
    eod_ok = min1 <= M1510
    eod_idx_map = pd.DataFrame({"d": date1[eod_ok], "i": np.nonzero(eod_ok)[0]}).groupby("d")["i"].max().to_dict()

    day1 = pd.DataFrame({"o": O1, "h": H1, "l": L1, "c": C1}, index=df1.index).groupby(date1).agg(
        {"o": "first", "h": "max", "l": "min", "c": "last"})
    day1["pdh"] = day1["h"].shift(1)
    day1["pdl"] = day1["l"].shift(1)
    day1["pdc"] = day1["c"].shift(1)
    day1["d3h"] = day1["h"].rolling(3).max().shift(1)
    day1["d3l"] = day1["l"].rolling(3).min().shift(1)
    day_map = day1.to_dict("index")

    df15 = pd.DataFrame({"open": O1, "high": H1, "low": L1, "close": C1, "volume": V1,
                         "delta": delta1}, index=df1.index)
    g15 = df15.resample("15min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last",
         "volume": "sum", "delta": "sum"}).dropna(subset=["open", "close"])
    min15 = g15.index.hour * 60 + g15.index.minute
    g15 = g15[(min15 >= M0915) & (min15 <= 15 * 60 + 15)]
    if len(g15) < 400:
        return False
    O = g15["open"].to_numpy(dtype=float)
    H = g15["high"].to_numpy(dtype=float)
    L = g15["low"].to_numpy(dtype=float)
    C = g15["close"].to_numpy(dtype=float)
    V = g15["volume"].to_numpy(dtype=float)
    DEL = g15["delta"].to_numpy(dtype=float)
    dates = g15.index.strftime("%Y-%m-%d").to_numpy()
    mins = (g15.index.hour * 60 + g15.index.minute).to_numpy()
    ts15 = g15.index.asi8
    pc = np.empty_like(C)
    pc[0] = C[0]
    pc[1:] = C[:-1]
    tr = np.maximum(H - L, np.maximum(np.abs(H - pc), np.abs(L - pc)))
    ATR = pd.Series(tr).rolling(14).mean().to_numpy()
    VOL20 = pd.Series(V).rolling(20).mean().shift(1).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        RVOL = np.where(VOL20 > 0, V / VOL20, np.nan)
        DPCT = np.where(V > 0, DEL / V * 100.0, 0.0)
    s15 = pd.Series(dates, index=g15.index)
    vwap = (pd.Series((H + L + C) / 3.0 * V, index=g15.index).groupby(s15).cumsum().to_numpy()
            / pd.Series(V, index=g15.index).groupby(s15).cumsum().replace(0, np.nan).to_numpy())

    for d_str in pd.unique(dates):
        di = np.nonzero(dates == d_str)[0]
        if len(di) < 14:
            continue
        dd = day_map.get(d_str)
        if not dd or not math.isfinite(dd["pdh"]) or not math.isfinite(dd["pdl"]):
            continue
        if d_str not in eod_idx_map:
            continue
        dates_seen.add(d_str)
        first, last = int(di[0]), int(di[-1])
        eod1 = int(eod_idx_map[d_str])
        pdh, pdl = float(dd["pdh"]), float(dd["pdl"])
        pdc = float(dd["pdc"]) if math.isfinite(dd["pdc"]) else 0.0
        d3h = float(dd["d3h"]) if math.isfinite(dd["d3h"]) else 0.0
        d3l = float(dd["d3l"]) if math.isfinite(dd["d3l"]) else 0.0
        orb_h, orb_l = float(H[first]), float(L[first])
        day_open = float(O[first])

        breaks = []
        for j in range(first + 1, last + 1):
            t_j = int(mins[j])
            if t_j < 570 or t_j > 840:
                continue
            bh, bl = [], []
            if pdh > 0 and C[j] > pdh and O[j] < pdh * 1.003:
                bh.append("pdh")
            if d3h > 0 and C[j] > d3h and O[j] < d3h * 1.003:
                bh.append("d3h")
            if orb_h > 0 and j == first + 1 and C[j] > orb_h:
                bh.append("orbh")
            if bh:
                breaks.append((j, 1, bh))
            bl2 = []
            if pdl > 0 and C[j] < pdl and O[j] > pdl * 0.997:
                bl2.append("pdl")
            if d3l > 0 and C[j] < d3l and O[j] > d3l * 0.997:
                bl2.append("d3l")
            if orb_l > 0 and j == first + 1 and C[j] < orb_l:
                bl2.append("orbl")
            if bl2:
                breaks.append((j, -1, bl2))

        for (b, side, hits) in breaks:
            atr_b = ATR[b]
            if not (math.isfinite(atr_b) and atr_b > 0):
                continue
            f_found = None
            for f in range(b + 1, min(last, b + 3) + 1):
                if f - 2 < first:
                    continue
                atr_f = ATR[f]
                if not (math.isfinite(atr_f) and atr_f > 0):
                    continue
                if side == 1:
                    if L[f] > H[f - 2] and C[f - 1] > O[f - 1]:
                        zlo, zhi = float(H[f - 2]), float(L[f])
                        if (zhi - zlo) >= 0.15 * atr_f:
                            f_found = (f, zlo, zhi, atr_f)
                            break
                else:
                    if H[f] < L[f - 2] and C[f - 1] < O[f - 1]:
                        zlo, zhi = float(H[f]), float(L[f - 2])
                        if (zhi - zlo) >= 0.15 * atr_f:
                            f_found = (f, zlo, zhi, atr_f)
                            break
            if f_found is None:
                continue
            f, zlo, zhi, atr_f = f_found
            zmid = 0.5 * (zlo + zhi)
            for r in range(f + 1, min(last, f + 8) + 1):
                if int(mins[r]) > 14 * 60 + 15:
                    break
                if side == 1:
                    if C[r] < zlo:
                        break
                    if L[r] > zhi:
                        continue
                    confirm = (C[r] > O[r]) and (C[r] > zmid)
                else:
                    if C[r] > zhi:
                        break
                    if H[r] < zlo:
                        continue
                    confirm = (C[r] < O[r]) and (C[r] < zmid)
                if not confirm:
                    continue
                ent_i = r + 1
                if ent_i > last:
                    break
                ts_ent = int(ts15[ent_i])
                i1 = ts1_to_idx.get(ts_ent)
                if i1 is None or i1 >= eod1:
                    break
                entry = float(O[ent_i])
                atr_r = ATR[r]
                if entry <= 0 or not (math.isfinite(atr_r) and atr_r > 0):
                    break
                if side == 1:
                    stop = zlo - 0.3 * atr_r
                    if stop >= entry:
                        break
                else:
                    stop = zhi + 0.3 * atr_r
                    if stop <= entry:
                        break
                risk_pct = abs(entry - stop) / entry
                if not (MIN_RISK <= risk_pct <= MAX_RISK):
                    break
                se = simulate(H1, L1, C1, i1, eod1, side, entry, stop)
                if se is None:
                    break
                t_r = int(mins[r])
                d_break = float(DPCT[b]) * side
                d_trig = float(DPCT[r]) * side
                vwap_ok = math.isfinite(vwap[r]) and ((C[r] > vwap[r]) if side == 1 else (C[r] < vwap[r]))
                flags = {
                    "any": 1,
                    "n2lvl": int(len(hits) >= 2),
                    "rvol_b": int(np.isfinite(RVOL[b]) and RVOL[b] >= 1.5),
                    "rvol_t": int(np.isfinite(RVOL[r]) and RVOL[r] >= 1.5),
                    "d_break": int(d_break >= 15.0),
                    "d_trig": int(d_trig >= 15.0),
                    "vwap": int(vwap_ok),
                    "morning": int(570 <= t_r <= 690),
                    "h1011": int(600 <= t_r < 660),
                }
                flags["rvol_dbreak"] = int(flags["rvol_b"] and flags["d_break"])
                flags["rvol_dtrig"] = int(flags["rvol_b"] and flags["d_trig"])
                flags["vw_dtrig"] = int(flags["vwap"] and flags["d_trig"])
                flags["morning_vwap"] = int(flags["morning"] and flags["vwap"])
                rec = {
                    "date": str(d_str), "sym": sym, "side": int(side),
                    "entry_ts": ts_ent, "t_sig": t_r,
                    "risk_pct": round(float(risk_pct) * 100.0, 3),
                    "gap_atr": round(float((zhi - zlo) / atr_f), 3),
                    "gap_pct": round(float((day_open - pdc) / pdc * 100.0), 2) if pdc > 0 else 0.0,
                    "day_ret": round(float((C[r] - day_open) / day_open * 100.0), 2),
                    "net_e1.5": round(float(se[1.5][0]), 5), "why_e1.5": se[1.5][1],
                    "net_e2": round(float(se[2.0][0]), 5), "why_e2": se[2.0][1],
                    "levels": "+".join(hits),
                }
                rec.update(flags)
                trades.append(rec)
                break
    return True


def main():
    t0 = time.time()
    fno = sorted({str(s).upper() for s in _load_json(ROOT / "data/fno_underlyings.json").get("symbols", [])})
    syms = [s for s in fno if (D1M / f"{s}.json").exists()]
    print(f"FVG breakout + liquidity void + order flow | {len(syms)} F&O stocks", flush=True)
    trades, dates_seen, used = [], set(), 0
    for i, sym in enumerate(syms):
        if (i + 1) % 25 == 0:
            print(f"  ...{i + 1}/{len(syms)}  {time.time() - t0:.0f}s  trades={len(trades)}", flush=True)
        try:
            if scan_symbol_bk(sym, trades, dates_seen):
                used += 1
        except Exception as exc:
            print(f"  {sym}: {exc}", flush=True)
    days = len(dates_seen)
    tr_days = sum(1 for d in dates_seen if d < TRAIN_CUTOFF)
    oo_days = sum(1 for d in dates_seen if d >= TRAIN_CUTOFF)
    print(f"used={used} days={days} train={tr_days} oos={oo_days} raw trades={len(trades)}", flush=True)

    variants = [
        ("B0_BREAK_FVG_ALL", "any", "net_e2"),
        ("B0_BREAK_FVG_1.5R", "any", "net_e1.5"),
        ("B1_2LEVELS", "n2lvl", "net_e2"),
        ("B2_RVOL_BREAK", "rvol_b", "net_e2"),
        ("B3_RVOL_TRIG", "rvol_t", "net_e2"),
        ("B4_DELTA_BREAK", "d_break", "net_e2"),
        ("B5_DELTA_TRIG", "d_trig", "net_e2"),
        ("B6_VWAP", "vwap", "net_e2"),
        ("B7_MORNING", "morning", "net_e2"),
        ("B8_1000_1100", "h1011", "net_e2"),
        ("B9_RVOL+D_BREAK", "rvol_dbreak", "net_e2"),
        ("B10_RVOL+D_TRIG", "rvol_dtrig", "net_e2"),
        ("B11_VWAP+D_TRIG", "vw_dtrig", "net_e2"),
        ("B12_MORNING+VWAP", "morning_vwap", "net_e2"),
    ]
    results = []
    for name, flag, rr_key in variants:
        seen = set()
        recs = []
        for t in sorted(trades, key=lambda x: x["entry_ts"]):
            if t[flag] != 1:
                continue
            k = (t["date"], t["sym"])
            if k in seen:
                continue
            seen.add(k)
            recs.append(t)
        if not recs:
            continue
        a = stats(recs, days, rr_key)
        b = stats([t for t in recs if t["date"] < TRAIN_CUTOFF], tr_days, rr_key)
        c = stats([t for t in recs if t["date"] >= TRAIN_CUTOFF], oo_days, rr_key)
        results.append({
            "variant": name, "flag": flag, "exit": rr_key,
            "all": a, "train": b, "oos": c,
            "by_side": {
                "LONG": stats([t for t in recs if t["side"] == 1], days, rr_key),
                "SHORT": stats([t for t in recs if t["side"] == -1], days, rr_key),
            },
        })
        print(f"{name:24s} n={a['n']:5d} ({a['calls_per_day']:4.2f}/d) WR={a['wr']:5.2f} PF={a['pf']:5.2f} "
              f"noTop5={a['no_top5_pf']:5.2f} | TR n={b['n']:4d} PF={b['pf']:5.2f} | OOS n={c['n']:4d} PF={c['pf']:5.2f}", flush=True)

    out = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "universe": "F&O stocks (data/fno_underlyings.json), data/ohlcv_1m_full",
        "symbols_requested": len(syms), "symbols_used": used,
        "days_all": days, "train_days": tr_days, "oos_days": oo_days,
        "train_cutoff": TRAIN_CUTOFF,
        "cost_round_trip_pct": MIS_COST * 100,
        "timeframe": "15m signal, 1m exit (stop first), EOD 15:25",
        "orderflow_proxy": "1m close-position delta (0.5 shrink); delta_pct in [-50,+50]",
        "raw_trades": len(trades),
        "results": results,
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
