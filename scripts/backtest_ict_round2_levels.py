"""
scripts/backtest_ict_round2_levels.py
-------------------------------------
Round 2 of the FVG + liquidity + order flow ICT search. New angles not tested
in round 1:

  * 5-minute AND 15-minute signals (round 1 was 15m only)
  * 20-day high/low sweeps (turtle soup level), besides PDH/PDL, 3-day, ORB
  * CVD divergence: price makes the session extreme while session cumulative
    delta does not confirm (absorption / order-flow divergence)
  * time-of-day buckets: open 09:30-10:30, upper morning 10:30-11:30,
    lunch 11:30-13:30, afternoon 13:30-14:30
  * daily trend alignment: previous close vs 20-day EMA
  * target = opposing session liquidity (PDL for shorts, PDH for longs)
    instead of a fixed 2R

Setup (same engine as round 1): a bar wicks through a level and closes back
inside (wick >= 40%). Within the next 3 bars an FVG forms in the reversal
direction (>= 0.15 ATR). Within the next 8 bars (15m) / 24 bars (5m) price
retests the gap and closes past the gap mid. Entry next bar open. Stop = gap
far edge -/+ 0.3 ATR. 1-minute exits, stop first, EOD 15:25, cost 0.06%.

Train < 2025-10-01, OOS >= 2025-10-01. 160 F&O stocks with full 1m data,
577 sessions. Every variant is reported.

    python -u scripts/backtest_ict_round2_levels.py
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
from backtest_ict_fvg_liq_of import D1M, ROOT, MIN_RISK, MAX_RISK, M1510, M0915, _load_json, load_symbol, stats  # noqa: E402

OUT = ROOT / "data/ict_round2_results.json"
TFS = (("5m", "5min", 925, 24), ("15m", "15min", 915, 8))  # tf, rule, last bar minute, retest bars


def sim_multi(H1, L1, C1, i1, eod1, side, entry, stop, targets):
    risk = abs(entry - stop)
    if risk <= 1e-9 or i1 >= eod1:
        return None
    active = dict(targets)
    done = {}
    for k in range(i1, eod1 + 1):
        hi, lo = float(H1[k]), float(L1[k])
        if side == 1:
            if lo <= stop:
                for nm in list(active):
                    done[nm] = (stop, "SL")
                active.clear()
                break
            for nm in list(active):
                if hi >= active[nm]:
                    done[nm] = (active[nm], "TGT")
                    del active[nm]
        else:
            if hi >= stop:
                for nm in list(active):
                    done[nm] = (stop, "SL")
                active.clear()
                break
            for nm in list(active):
                if lo <= active[nm]:
                    done[nm] = (active[nm], "TGT")
                    del active[nm]
        if not active:
            break
    for nm in list(active):
        done[nm] = (float(C1[eod1]), "EOD")
    out = {}
    for nm, (px, why) in done.items():
        raw = (px - entry) / entry if side == 1 else (entry - px) / entry
        out[nm] = (raw - MIS_COST, why)
    return out


def scan_symbol_r2(sym, trades, dates_seen):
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

    day1 = pd.DataFrame({"o": O1, "h": H1, "l": L1, "c": C1, "v": V1, "d": delta1},
                        index=df1.index).groupby(date1).agg(
        {"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum", "d": "sum"})
    day1["pdh"] = day1["h"].shift(1)
    day1["pdl"] = day1["l"].shift(1)
    day1["pdc"] = day1["c"].shift(1)
    day1["d3h"] = day1["h"].rolling(3).max().shift(1)
    day1["d3l"] = day1["l"].rolling(3).min().shift(1)
    day1["d20h"] = day1["h"].rolling(20).max().shift(1)
    day1["d20l"] = day1["l"].rolling(20).min().shift(1)
    ema20 = day1["c"].ewm(span=20, adjust=False).mean()
    day1["ema20p"] = ema20.shift(1)
    day_map = day1.to_dict("index")

    base = pd.DataFrame({"open": O1, "high": H1, "low": L1, "close": C1, "volume": V1,
                         "delta": delta1}, index=df1.index)

    for tf_tag, rule, last_min, retest_n in TFS:
        g = base.resample(rule, label="left", closed="left").agg(
            {"open": "first", "high": "max", "low": "min", "close": "last",
             "volume": "sum", "delta": "sum"}).dropna(subset=["open", "close"])
        m = g.index.hour * 60 + g.index.minute
        g = g[(m >= M0915) & (m <= last_min)]
        if len(g) < 400:
            continue
        O = g["open"].to_numpy(dtype=float)
        H = g["high"].to_numpy(dtype=float)
        L = g["low"].to_numpy(dtype=float)
        C = g["close"].to_numpy(dtype=float)
        V = g["volume"].to_numpy(dtype=float)
        DEL = g["delta"].to_numpy(dtype=float)
        dates = g.index.strftime("%Y-%m-%d").to_numpy()
        mins = (g.index.hour * 60 + g.index.minute).to_numpy()
        ts_tf = g.index.asi8
        pc = np.empty_like(C)
        pc[0] = C[0]
        pc[1:] = C[:-1]
        tr = np.maximum(H - L, np.maximum(np.abs(H - pc), np.abs(L - pc)))
        ATR = pd.Series(tr).rolling(14).mean().to_numpy()
        VOL20 = pd.Series(V).rolling(20).mean().shift(1).to_numpy()
        with np.errstate(divide="ignore", invalid="ignore"):
            RVOL = np.where(VOL20 > 0, V / VOL20, np.nan)
            DPCT = np.where(V > 0, DEL / V * 100.0, 0.0)
        stf = pd.Series(dates, index=g.index)
        vwap = (pd.Series((H + L + C) / 3.0 * V, index=g.index).groupby(stf).cumsum().to_numpy()
                / pd.Series(V, index=g.index).groupby(stf).cumsum().replace(0, np.nan).to_numpy())
        cvd = pd.Series(DEL, index=g.index).groupby(stf).cumsum().to_numpy()
        orb_bars = 3 if tf_tag == "5m" else 1  # bars in 09:15-09:30

        for d_str in pd.unique(dates):
            di = np.nonzero(dates == d_str)[0]
            if len(di) < 16:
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
            d20h = float(dd["d20h"]) if math.isfinite(dd["d20h"]) else 0.0
            d20l = float(dd["d20l"]) if math.isfinite(dd["d20l"]) else 0.0
            ema20p = float(dd["ema20p"]) if math.isfinite(dd["ema20p"]) else 0.0
            orb_h = float(np.max(H[first:first + orb_bars]))
            orb_l = float(np.min(L[first:first + orb_bars]))
            day_open = float(O[first])
            trend_up = bool(ema20p > 0 and pdc > ema20p)

            sweeps = []
            for j in range(first + orb_bars, last + 1):
                t_j = int(mins[j])
                if t_j < 570 or t_j > 840:
                    continue
                rng = H[j] - L[j]
                if rng <= 0:
                    continue
                up_wick = (H[j] - max(O[j], C[j])) / rng
                dn_wick = (min(O[j], C[j]) - L[j]) / rng
                sh = []
                if pdh > 0 and H[j] > pdh and C[j] < pdh:
                    sh.append("pdh")
                if d3h > 0 and H[j] > d3h and C[j] < d3h:
                    sh.append("d3h")
                if orb_h > 0 and j >= first + orb_bars and H[j] > orb_h and C[j] < orb_h:
                    sh.append("orbh")
                if d20h > 0 and H[j] > d20h and C[j] < d20h:
                    sh.append("d20h")
                if sh and up_wick >= 0.40:
                    sweeps.append((j, -1, sh))
                lh = []
                if pdl > 0 and L[j] < pdl and C[j] > pdl:
                    lh.append("pdl")
                if d3l > 0 and L[j] < d3l and C[j] > d3l:
                    lh.append("d3l")
                if orb_l > 0 and j >= first + orb_bars and L[j] < orb_l and C[j] > orb_l:
                    lh.append("orbl")
                if d20l > 0 and L[j] < d20l and C[j] > d20l:
                    lh.append("d20l")
                if lh and dn_wick >= 0.40:
                    sweeps.append((j, 1, lh))

            for (s, side, hits) in sweeps:
                atr_s = ATR[s]
                if not (math.isfinite(atr_s) and atr_s > 0):
                    continue
                f_found = None
                for f in range(s + 1, min(last, s + 3) + 1):
                    if f - 2 < first:
                        continue
                    atr_f = ATR[f]
                    if not (math.isfinite(atr_f) and atr_f > 0):
                        continue
                    if side == -1:
                        if H[f] < L[f - 2] and C[f - 1] < O[f - 1]:
                            zlo, zhi = float(H[f]), float(L[f - 2])
                            if (zhi - zlo) >= 0.15 * atr_f:
                                f_found = (f, zlo, zhi, atr_f)
                                break
                    else:
                        if L[f] > H[f - 2] and C[f - 1] > O[f - 1]:
                            zlo, zhi = float(H[f - 2]), float(L[f])
                            if (zhi - zlo) >= 0.15 * atr_f:
                                f_found = (f, zlo, zhi, atr_f)
                                break
                if f_found is None:
                    continue
                f, zlo, zhi, atr_f = f_found
                zmid = 0.5 * (zlo + zhi)
                for r in range(f + 1, min(last, f + retest_n) + 1):
                    if int(mins[r]) > 14 * 60 + 15:
                        break
                    if side == -1:
                        if C[r] > zhi:
                            break
                        if H[r] < zlo:
                            continue
                        confirm = (C[r] < O[r]) and (C[r] < zmid)
                    else:
                        if C[r] < zlo:
                            break
                        if L[r] > zhi:
                            continue
                        confirm = (C[r] > O[r]) and (C[r] > zmid)
                    if not confirm:
                        continue
                    ent_i = r + 1
                    if ent_i > last:
                        break
                    ts_ent = int(ts_tf[ent_i])
                    i1 = ts1_to_idx.get(ts_ent)
                    if i1 is None or i1 >= eod1:
                        break
                    entry = float(O[ent_i])
                    atr_r = ATR[r]
                    if entry <= 0 or not (math.isfinite(atr_r) and atr_r > 0):
                        break
                    if side == -1:
                        stop = zhi + 0.3 * atr_r
                        if stop <= entry:
                            break
                    else:
                        stop = zlo - 0.3 * atr_r
                        if stop >= entry:
                            break
                    risk_pct = abs(entry - stop) / entry
                    if not (MIN_RISK <= risk_pct <= MAX_RISK):
                        break
                    risk = abs(entry - stop)
                    liq_t = entry + side * 2.0 * risk
                    if side == -1 and pdl > 0 and pdl < entry - 0.6 * risk:
                        liq_t = pdl
                    if side == 1 and pdh > 0 and pdh > entry + 0.6 * risk:
                        liq_t = pdh
                    targets = {"t15": entry + side * 1.5 * risk, "t20": entry + side * 2.0 * risk, "tliq": liq_t}
                    so = sim_multi(H1, L1, C1, i1, eod1, side, entry, stop, targets)
                    if so is None:
                        break
                    # CVD divergence: new session price extreme without new session CVD extreme
                    if side == -1:
                        prior_hi = float(np.max(H[first:s])) if s > first else 0.0
                        prior_cvd = float(np.max(cvd[first:s])) if s > first else 0.0
                        div_ok = bool(H[s] > prior_hi and cvd[s] < prior_cvd)
                    else:
                        prior_lo = float(np.min(L[first:s])) if s > first else 0.0
                        prior_cvd = float(np.min(cvd[first:s])) if s > first else 0.0
                        div_ok = bool(L[s] < prior_lo and cvd[s] > prior_cvd)
                    t_r = int(mins[r])
                    d_sweep = float(DPCT[s])
                    d_trig = float(DPCT[r])
                    if side == 1:
                        d_ext = d_sweep <= -15.0
                        d_trig_ok = d_trig >= 15.0
                        vwap_ok = math.isfinite(vwap[r]) and C[r] > vwap[r]
                        trend_ok = trend_up
                    else:
                        d_ext = d_sweep >= 15.0
                        d_trig_ok = d_trig <= -15.0
                        vwap_ok = math.isfinite(vwap[r]) and C[r] < vwap[r]
                        trend_ok = not trend_up
                    lv = set(hits)
                    flags = {
                        "any": 1,
                        "lvl_pdh_pdl": int(("pdh" in lv) if side == -1 else ("pdl" in lv)),
                        "lvl_d3": int(("d3h" in lv) if side == -1 else ("d3l" in lv)),
                        "lvl_orb": int(("orbh" in lv) if side == -1 else ("orbl" in lv)),
                        "lvl_d20": int(("d20h" in lv) if side == -1 else ("d20l" in lv)),
                        "n2lvl": int(len(hits) >= 2),
                        "div": int(div_ok),
                        "trend": int(trend_ok),
                        "rvol_s": int(np.isfinite(RVOL[s]) and RVOL[s] >= 1.5),
                        "rvol_d": int(np.isfinite(RVOL[f - 1]) and RVOL[f - 1] >= 1.5),
                        "rvol_t": int(np.isfinite(RVOL[r]) and RVOL[r] >= 1.5),
                        "d_ext": int(d_ext),
                        "d_trig": int(d_trig_ok),
                        "vwap": int(vwap_ok),
                        "open": int(570 <= t_r <= 630),
                        "um": int(630 < t_r <= 690),
                        "lunch": int(690 < t_r <= 810),
                        "pm": int(810 < t_r <= 870),
                        "short": int(side == -1),
                        "long": int(side == 1),
                    }
                    flags["vw_dtrig"] = int(flags["vwap"] and flags["d_trig"])
                    flags["rvol_dtrig"] = int(flags["rvol_s"] and flags["d_trig"])
                    flags["div_rvol"] = int(flags["div"] and flags["rvol_s"])
                    flags["trend_dtrig"] = int(flags["trend"] and flags["d_trig"])
                    flags["d20_vw_dtrig"] = int(flags["lvl_d20"] and flags["vwap"] and flags["d_trig"])
                    rec = {
                        "tf": tf_tag, "date": str(d_str), "sym": sym, "side": int(side),
                        "entry_ts": ts_ent,
                        "risk_pct": round(float(risk_pct) * 100.0, 3),
                        "gap_atr": round(float((zhi - zlo) / atr_f), 3),
                        "gap_pct": round(float((day_open - pdc) / pdc * 100.0), 2) if pdc > 0 else 0.0,
                        "day_ret": round(float((C[r] - day_open) / day_open * 100.0), 2),
                        "levels": "+".join(hits),
                        "net_t15": round(float(so["t15"][0]), 5),
                        "net_t20": round(float(so["t20"][0]), 5),
                        "net_tliq": round(float(so["tliq"][0]), 5),
                    }
                    rec.update(flags)
                    trades.append(rec)
                    break
    return True


def main():
    t0 = time.time()
    fno = sorted({str(s).upper() for s in _load_json(ROOT / "data/fno_underlyings.json").get("symbols", [])})
    syms = [s for s in fno if (D1M / f"{s}.json").exists()]
    print(f"ICT round 2 | 5m + 15m | {len(syms)} F&O stocks", flush=True)
    trades, dates_seen, used = [], set(), 0
    for i, sym in enumerate(syms):
        if (i + 1) % 25 == 0:
            print(f"  ...{i + 1}/{len(syms)}  {time.time() - t0:.0f}s  trades={len(trades)}", flush=True)
        try:
            if scan_symbol_r2(sym, trades, dates_seen):
                used += 1
        except Exception as exc:
            print(f"  {sym}: {exc}", flush=True)

    days = len(dates_seen)
    tr_days = sum(1 for d in dates_seen if d < TRAIN_CUTOFF)
    oo_days = sum(1 for d in dates_seen if d >= TRAIN_CUTOFF)
    print(f"used={used} days={days} train={tr_days} oos={oo_days} raw trades={len(trades)} ({time.time() - t0:.0f}s)", flush=True)

    variants = [
        ("R0_BASE_2R", "any", "t20"),
        ("R0_BASE_1.5R", "any", "t15"),
        ("R0_BASE_LIQ_TARGET", "any", "tliq"),
        ("R1_LONG", "long", "t20"),
        ("R1_SHORT", "short", "t20"),
        ("R2_LVL_PDH_PDL", "lvl_pdh_pdl", "t20"),
        ("R3_LVL_3DAY", "lvl_d3", "t20"),
        ("R4_LVL_ORB", "lvl_orb", "t20"),
        ("R5_LVL_20DAY", "lvl_d20", "t20"),
        ("R6_2LEVELS", "n2lvl", "t20"),
        ("R7_CVD_DIVERGENCE", "div", "t20"),
        ("R8_DAILY_TREND", "trend", "t20"),
        ("R9_RVOL_SWEEP", "rvol_s", "t20"),
        ("R10_RVOL_DISP", "rvol_d", "t20"),
        ("R11_RVOL_TRIG", "rvol_t", "t20"),
        ("R12_DELTA_EXH", "d_ext", "t20"),
        ("R13_DELTA_TRIG", "d_trig", "t20"),
        ("R14_VWAP", "vwap", "t20"),
        ("R15_OPEN_930_1030", "open", "t20"),
        ("R16_UPPER_MORNING", "um", "t20"),
        ("R17_LUNCH", "lunch", "t20"),
        ("R18_AFTERNOON", "pm", "t20"),
        ("R19_VWAP+DELTA", "vw_dtrig", "t20"),
        ("R20_RVOL+DELTA", "rvol_dtrig", "t20"),
        ("R21_DIV+RVOL", "div_rvol", "t20"),
        ("R22_TREND+DELTA", "trend_dtrig", "t20"),
        ("R23_20D+VWAP+DELTA", "d20_vw_dtrig", "t20"),
        ("R24_SHORT_LIQ_TARGET", "short", "tliq"),
    ]

    results = []
    for tf_tag in ("5m", "15m"):
        tf_trades = [t for t in trades if t["tf"] == tf_tag]
        print(f"\n=== {tf_tag.upper()} | {len(tf_trades)} raw trades ===", flush=True)
        for name, flag, rr_key in variants:
            seen = set()
            recs = []
            for t in sorted(tf_trades, key=lambda x: x["entry_ts"]):
                if flag is not None and t[flag] != 1:
                    continue
                k = (t["date"], t["sym"])
                if k in seen:
                    continue
                seen.add(k)
                recs.append(t)
            if not recs:
                continue
            a = stats(recs, days, "net_" + rr_key)
            b = stats([t for t in recs if t["date"] < TRAIN_CUTOFF], tr_days, "net_" + rr_key)
            c = stats([t for t in recs if t["date"] >= TRAIN_CUTOFF], oo_days, "net_" + rr_key)
            results.append({
                "tf": tf_tag, "variant": name, "flag": flag, "exit": rr_key,
                "all": a, "train": b, "oos": c,
            })
            print(f"{name:22s} n={a['n']:5d} ({a['calls_per_day']:4.2f}/d) WR={a['wr']:5.2f} PF={a['pf']:5.2f} "
                  f"noTop5={a['no_top5_pf']:5.2f} | TR n={b['n']:4d} PF={b['pf']:5.2f} | OOS n={c['n']:4d} PF={c['pf']:5.2f}",
                  flush=True)

    out = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "universe": "F&O stocks (data/fno_underlyings.json), data/ohlcv_1m_full",
        "symbols_requested": len(syms), "symbols_used": used,
        "days_all": days, "train_days": tr_days, "oos_days": oo_days,
        "train_cutoff": TRAIN_CUTOFF,
        "cost_round_trip_pct": MIS_COST * 100,
        "timeframe": "5m and 15m signal, 1m exit (stop first), EOD 15:25",
        "orderflow_proxy": "1m close-position delta (0.5 shrink); delta_pct in [-50,+50]",
        "raw_trades": len(trades),
        "results": results,
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    try:
        import pickle
        with open(ROOT / "scratch/ict_round2_trades.pkl", "wb") as fh:
            pickle.dump({"trades": trades, "days_all": days, "train_days": tr_days, "oos_days": oo_days}, fh)
    except Exception as exc:
        print("pickle failed:", exc, flush=True)
    print(f"\nWrote {OUT} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
