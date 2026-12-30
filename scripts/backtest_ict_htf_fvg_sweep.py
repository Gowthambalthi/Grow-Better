"""
scripts/backtest_ict_htf_fvg_sweep.py
-------------------------------------
Round 2, second idea: HTF POI (1-hour FVG) + LTF liquidity sweep (5-minute)
+ order flow. Not tested in round 1 or in the earlier repo ICT tests.

Idea (ICT multi-timeframe model):
  1. On the 1-HOUR chart (NSE 60m bars starting 09:15), a Fair Value Gap forms
     (gap >= 0.25 ATR14 of 1H bars, middle candle in direction). It stays
     valid until price closes fully through it, max 3 sessions.
  2. Price comes back into the 1H FVG zone (the "point of interest").
  3. On the 5-MINUTE chart, while price is inside the 1H FVG, a 5m bar sweeps
     the prior 12-bar (1 hour) high (SHORT) or low (LONG) against the FVG
     direction and closes back inside (wick >= 40%). That is the LTF liquidity
     sweep into the HTF zone.
  4. Entry = next 5m open. Stop = sweep wick +/- 0.4 ATR5. Target 2R.
     1-minute exits, stop first, EOD 15:25, cost 0.06%.
  5. Order-flow filters (same 1m close-position delta proxy): sweep-bar RVOL
     >= 1.5, trigger delta aligned >= 15, VWAP side, time window.

Train < 2025-10-01, OOS >= 2025-10-01. 160 F&O stocks, 577 sessions.
Output: data/ict_htf_fvg_sweep_results.json

    python -u scripts/backtest_ict_htf_fvg_sweep.py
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
from backtest_ict_fvg_liq_of import D1M, ROOT, MIN_RISK, MAX_RISK, M1510, M0915, _load_json, load_symbol, simulate, stats  # noqa: E402

OUT = ROOT / "data/ict_htf_fvg_sweep_results.json"


def scan_symbol_htf(sym, trades, dates_seen):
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

    base = pd.DataFrame({"open": O1, "high": H1, "low": L1, "close": C1, "volume": V1,
                         "delta": delta1}, index=df1.index)

    # ---------------- 5m bars
    g5 = base.resample("5min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last",
         "volume": "sum", "delta": "sum"}).dropna(subset=["open", "close"])
    m5 = g5.index.hour * 60 + g5.index.minute
    g5 = g5[(m5 >= M0915) & (m5 <= 925)]
    if len(g5) < 400:
        return False
    O = g5["open"].to_numpy(dtype=float)
    H = g5["high"].to_numpy(dtype=float)
    L = g5["low"].to_numpy(dtype=float)
    C = g5["close"].to_numpy(dtype=float)
    V = g5["volume"].to_numpy(dtype=float)
    DEL = g5["delta"].to_numpy(dtype=float)
    dates = g5.index.strftime("%Y-%m-%d").to_numpy()
    mins = (g5.index.hour * 60 + g5.index.minute).to_numpy()
    ts5 = g5.index.asi8
    pc = np.empty_like(C)
    pc[0] = C[0]
    pc[1:] = C[:-1]
    tr = np.maximum(H - L, np.maximum(np.abs(H - pc), np.abs(L - pc)))
    ATR5 = pd.Series(tr).rolling(14).mean().to_numpy()
    VOL20 = pd.Series(V).rolling(20).mean().shift(1).to_numpy()
    with np.errstate(divide="ignore", invalid="ignore"):
        RVOL = np.where(VOL20 > 0, V / VOL20, np.nan)
        DPCT = np.where(V > 0, DEL / V * 100.0, 0.0)
    s5 = pd.Series(dates, index=g5.index)
    vwap = (pd.Series((H + L + C) / 3.0 * V, index=g5.index).groupby(s5).cumsum().to_numpy()
            / pd.Series(V, index=g5.index).groupby(s5).cumsum().replace(0, np.nan).to_numpy())

    # ---------------- 1H bars (NSE session starts 09:15 -> 60-min buckets from 09:15)
    hour_key = ((min1 - M0915) // 60)
    hkey = pd.Series(date1 + "|" + hour_key.astype(str), index=df1.index)
    gh = base.groupby(hkey).agg({"open": "first", "high": "max", "low": "min",
                                 "close": "last", "volume": "sum"})
    gh = gh.dropna(subset=["open", "close"])
    if len(gh) < 60:
        return False
    Hh = gh["high"].to_numpy(dtype=float)
    Lh = gh["low"].to_numpy(dtype=float)
    Ch = gh["close"].to_numpy(dtype=float)
    Oh = gh["open"].to_numpy(dtype=float)
    pch = np.empty_like(Ch)
    pch[0] = Ch[0]
    pch[1:] = Ch[:-1]
    trh = np.maximum(Hh - Lh, np.maximum(np.abs(Hh - pch), np.abs(Lh - pch)))
    ATRH = pd.Series(trh).rolling(14).mean().to_numpy()
    # 1H bar completion time: start of that hour + 60 min (nearest 5m bar after it)
    h_start_min = np.array([int(k.split("|")[1]) * 60 + M0915 for k in gh.index])
    h_date = np.array([k.split("|")[0] for k in gh.index])
    # map 5m ts -> end ts of the 1H bar (start + 60 min); last partial bar ends 15:30
    h_end_ns = np.empty(len(gh), dtype=np.int64)
    for k in range(len(gh)):
        start_dt = pd.Timestamp(str(h_date[k])) + pd.Timedelta(minutes=int(h_start_min[k]))
        end_dt = start_dt + pd.Timedelta(minutes=60)
        h_end_ns[k] = int(end_dt.value) - 1  # last ns before next hour

    # ---------------- all 1H FVG zones once per symbol
    all_zones = []  # side, lo, hi, t (end ns of forming bar)
    for k in range(3, len(gh)):
        atr_k = ATRH[k]
        if not (math.isfinite(atr_k) and atr_k > 0):
            continue
        if Lh[k] > Hh[k - 2] and Ch[k - 1] > Oh[k - 1]:
            zlo, zhi = float(Hh[k - 2]), float(Lh[k])
            if (zhi - zlo) >= 0.25 * atr_k:
                all_zones.append({"side": 1, "lo": zlo, "hi": zhi, "t": int(h_end_ns[k])})
        if Hh[k] < Lh[k - 2] and Ch[k - 1] < Oh[k - 1]:
            zlo, zhi = float(Hh[k]), float(Lh[k - 2])
            if (zhi - zlo) >= 0.25 * atr_k:
                all_zones.append({"side": -1, "lo": zlo, "hi": zhi, "t": int(h_end_ns[k])})

    # ---------------- per day scan
    for d_str in pd.unique(dates):
        di = np.nonzero(dates == d_str)[0]
        if len(di) < 20:
            continue
        if d_str not in eod_idx_map:
            continue
        dates_seen.add(d_str)
        first, last = int(di[0]), int(di[-1])
        eod1 = int(eod_idx_map[d_str])
        day_open = float(O[first])

        # 1H FVGs formed in the previous 3 sessions, completed before today
        day_start_ns = int(ts5[first])
        zones = [z for z in all_zones
                 if z["t"] < day_start_ns and z["t"] >= day_start_ns - 3 * 86400 * 10**9][-6:]

        # validate zones on each 5m bar: kill a zone when a 5m close is fully through it
        alive = {i: True for i in range(len(zones))}
        for j in range(first, last + 1):
            for zi, z in enumerate(zones):
                if not alive.get(zi, False):
                    continue
                if z["side"] == 1 and C[j] < z["lo"]:
                    alive[zi] = False
                elif z["side"] == -1 and C[j] > z["hi"]:
                    alive[zi] = False
            t_j = int(mins[j])
            if t_j < 570 or t_j > 840:
                continue
            for zi, z in enumerate(zones):
                if not alive.get(zi, False):
                    continue
                if j - first < 12:
                    continue
                in_zone = (L[j] <= z["hi"] and H[j] >= z["lo"])
                if not in_zone:
                    continue
                rng = H[j] - L[j]
                if rng <= 0:
                    continue
                side = z["side"]
                up_wick = (H[j] - max(O[j], C[j])) / rng
                dn_wick = (min(O[j], C[j]) - L[j]) / rng
                sw_hi = float(np.max(H[j - 12:j]))
                sw_lo = float(np.min(L[j - 12:j]))
                if side == -1:
                    if not (H[j] > sw_hi and C[j] < sw_hi and up_wick >= 0.40):
                        continue
                else:
                    if not (L[j] < sw_lo and C[j] > sw_lo and dn_wick >= 0.40):
                        continue
                ent_i = j + 1
                if ent_i > last:
                    continue
                ts_ent = int(ts5[ent_i])
                i1 = ts1_to_idx.get(ts_ent)
                if i1 is None or i1 >= eod1:
                    continue
                entry = float(O[ent_i])
                atr_j = ATR5[j]
                if entry <= 0 or not (math.isfinite(atr_j) and atr_j > 0):
                    continue
                if side == -1:
                    stop = float(H[j]) + 0.4 * atr_j
                    if stop <= entry:
                        continue
                    d_ok = DPCT[j] >= 15.0
                    vw_ok = math.isfinite(vwap[j]) and C[j] < vwap[j]
                else:
                    stop = float(L[j]) - 0.4 * atr_j
                    if stop >= entry:
                        continue
                    d_ok = DPCT[j] <= -15.0
                    vw_ok = math.isfinite(vwap[j]) and C[j] > vwap[j]
                risk_pct = abs(entry - stop) / entry
                if not (MIN_RISK <= risk_pct <= MAX_RISK):
                    continue
                se = simulate(H1, L1, C1, i1, eod1, side, entry, stop)
                if se is None:
                    continue
                flags = {
                    "any": 1,
                    "long": int(side == 1),
                    "short": int(side == -1),
                    "rvol": int(np.isfinite(RVOL[j]) and RVOL[j] >= 1.5),
                    "d_sweep": int(d_ok),
                    "vwap": int(vw_ok),
                    "morning": int(570 <= t_j <= 690),
                    "h1011": int(600 <= t_j < 660),
                }
                flags["rvol_d"] = int(flags["rvol"] and flags["d_sweep"])
                flags["vw_d"] = int(flags["vwap"] and flags["d_sweep"])
                rec = {
                    "date": str(d_str), "sym": sym, "side": int(side),
                    "entry_ts": ts_ent, "t_sig": t_j,
                    "risk_pct": round(float(risk_pct) * 100.0, 3),
                    "gap_atr": round(float((z["hi"] - z["lo"]) / atr_j), 3),
                    "net_e1.5": round(float(se[1.5][0]), 5),
                    "net_e2": round(float(se[2.0][0]), 5),
                }
                rec.update(flags)
                trades.append(rec)
                alive[zi] = False  # one trade per zone
                break
    return True


def main():
    t0 = time.time()
    fno = sorted({str(s).upper() for s in _load_json(ROOT / "data/fno_underlyings.json").get("symbols", [])})
    syms = [s for s in fno if (D1M / f"{s}.json").exists()]
    print(f"1H FVG + 5m liquidity sweep + OF | {len(syms)} F&O stocks", flush=True)
    trades, dates_seen, used = [], set(), 0
    for i, sym in enumerate(syms):
        if (i + 1) % 25 == 0:
            print(f"  ...{i + 1}/{len(syms)}  {time.time() - t0:.0f}s  trades={len(trades)}", flush=True)
        try:
            if scan_symbol_htf(sym, trades, dates_seen):
                used += 1
        except Exception as exc:
            print(f"  {sym}: {exc}", flush=True)
    days = len(dates_seen)
    tr_days = sum(1 for d in dates_seen if d < TRAIN_CUTOFF)
    oo_days = sum(1 for d in dates_seen if d >= TRAIN_CUTOFF)
    print(f"used={used} days={days} train={tr_days} oos={oo_days} raw trades={len(trades)} ({time.time() - t0:.0f}s)", flush=True)

    variants = [
        ("H0_HTF_FVG_LTF_SWEEP_2R", "any", "net_e2"),
        ("H0_HTF_FVG_LTF_SWEEP_1.5R", "any", "net_e1.5"),
        ("H1_LONG", "long", "net_e2"),
        ("H2_SHORT", "short", "net_e2"),
        ("H3_RVOL", "rvol", "net_e2"),
        ("H4_DELTA_SWEEP", "d_sweep", "net_e2"),
        ("H5_VWAP", "vwap", "net_e2"),
        ("H6_MORNING", "morning", "net_e2"),
        ("H7_10_11", "h1011", "net_e2"),
        ("H8_RVOL+DELTA", "rvol_d", "net_e2"),
        ("H9_VWAP+DELTA", "vw_d", "net_e2"),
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
        results.append({"variant": name, "flag": flag, "exit": rr_key, "all": a, "train": b, "oos": c})
        print(f"{name:28s} n={a['n']:5d} ({a['calls_per_day']:4.2f}/d) WR={a['wr']:5.2f} PF={a['pf']:5.2f} "
              f"noTop5={a['no_top5_pf']:5.2f} | TR n={b['n']:4d} PF={b['pf']:5.2f} | OOS n={c['n']:4d} PF={c['pf']:5.2f}", flush=True)

    out = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "universe": "F&O stocks (data/fno_underlyings.json), data/ohlcv_1m_full",
        "symbols_requested": len(syms), "symbols_used": used,
        "days_all": days, "train_days": tr_days, "oos_days": oo_days,
        "train_cutoff": TRAIN_CUTOFF,
        "cost_round_trip_pct": MIS_COST * 100,
        "timeframe": "1H FVG zone + 5m sweep entry, 1m exit (stop first), EOD 15:25",
        "raw_trades": len(trades),
        "results": results,
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nWrote {OUT} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
