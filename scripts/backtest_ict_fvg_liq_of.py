"""
scripts/backtest_ict_fvg_liq_of.py
----------------------------------
New ICT family: FVG + liquidity sweep + order flow.

Research basis (SSRN):
  * Barot (2026), SSRN 7148099 "Fair Value Gaps Work - Until You Try to Trade Them":
    an FVG react as a level, but FVG alone has no tradeable edge after costs.
    So a FVG must be combined with another condition; we test a liquidity sweep
    and order flow, both separately and together.
  * Chaudhari (2026), SSRN 7542098 (NSE F&O, tick order book): order flow imbalance
    mean-reverts at 10-60s, strongest 10:00-11:00 IST. So aggressive flow INTO a
    swept level (exhaustion delta) is a fade signal, not a follow signal.
  * Cont, Kukanov, Stoikov (2014), SSRN 1712822: order flow imbalance drives
    short-horizon price change. We test both the fade and the follow filter.

Setup tested (15-minute signals, 1-minute exits, 205 F&O stocks, 577 sessions):
  1. LIQUIDITY SWEEP: a 15m bar wicks through PDH/PDL, 3-day high/low or the
     09:15-09:30 opening range high/low, then closes back inside (wick >= 40%).
  2. FVG: within the next 3 bars a 15m Fair Value Gap forms in the reversal
     direction (gap >= 0.15 ATR14, middle candle in direction).
  3. RETEST: within the next 8 bars price touches the FVG and the bar closes
     back in the reversal direction (close beyond the gap mid). Entry = next
     15m open. Stop = far edge of FVG + 0.3 ATR (also a wider stop beyond the
     sweep wick + 0.3 ATR). Targets 1.5R and 2.0R; forced exit 15:25 IST.
  4. ORDER FLOW (1m close-position delta proxy, 0.5 shrink, same as the repo):
     sweep-bar exhaustion delta, trigger-bar aligned delta, RVOL on sweep /
     displacement / trigger bar, VWAP side, time of day.

Cost 0.06% round trip (NSE MIS). Train < 2025-10-01, OOS >= 2025-10-01.
Every variant is reported (no picking on OOS).

    python -u scripts/backtest_ict_fvg_liq_of.py
"""

import json
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import MIS_COST, TRAIN_CUTOFF  # noqa: E402

try:
    import orjson

    def _load_json(path):
        return orjson.loads(Path(path).read_bytes())
except Exception:  # pragma: no cover
    def _load_json(path):
        return json.loads(Path(path).read_text(encoding="utf-8"))

ROOT = Path(__file__).resolve().parent.parent
D1M = ROOT / "data/ohlcv_1m_full"
OUT = ROOT / "data/ict_fvg_liq_of_results.json"

MIN_RISK = 0.0025
MAX_RISK = 0.030
M1510 = 15 * 60 + 25
M0915 = 9 * 60 + 15

ENTRY_FLAGS = [
    "any", "n2lvl", "ms", "rvol_s", "rvol_d", "rvol_t", "d_ext", "d_trig15",
    "d_trig10", "vwap", "morning", "h1011",
    "rv_d_ext", "rv_d_trig", "ext_trig", "vw_d_trig", "morning_vwap",
    "h1011_vwap", "all3", "all4",
]


def simulate(H1, L1, C1, entry_idx, eod_idx, side, entry, stop, rrs=(1.5, 2.0)):
    """Resolve targets on 1m bars, stop checked first, EOD at 15:25."""
    risk = abs(entry - stop)
    if risk <= 1e-9 or entry_idx >= eod_idx:
        return None
    active = {rr: entry + side * rr * risk for rr in rrs}
    done = {}
    for k in range(entry_idx, eod_idx + 1):
        hi, lo = float(H1[k]), float(L1[k])
        if side == 1:
            if lo <= stop:
                for rr in list(active):
                    done[rr] = (stop, "SL")
                active.clear()
                break
            for rr in list(active):
                if hi >= active[rr]:
                    done[rr] = (active[rr], "TGT")
                    del active[rr]
        else:
            if hi >= stop:
                for rr in list(active):
                    done[rr] = (stop, "SL")
                active.clear()
                break
            for rr in list(active):
                if lo <= active[rr]:
                    done[rr] = (active[rr], "TGT")
                    del active[rr]
        if not active:
            break
    for rr in list(active):
        done[rr] = (float(C1[eod_idx]), "EOD")
    out = {}
    for rr, (px, why) in done.items():
        raw = (px - entry) / entry if side == 1 else (entry - px) / entry
        out[rr] = (raw - MIS_COST, why)
    return out


def load_symbol(sym):
    try:
        raw = _load_json(D1M / f"{sym}.json").get("candles", [])
    except Exception:
        return None
    if len(raw) < 10000:
        return None
    df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][: len(raw[0])])
    df1["dt"] = pd.to_datetime(df1["ts"])
    df1 = df1.set_index("dt").sort_index()
    df1 = df1[~df1.index.duplicated(keep="last")]
    mins = df1.index.hour * 60 + df1.index.minute
    df1 = df1[(mins >= M0915) & (mins <= 15 * 60 + 29)]
    if len(df1) < 10000:
        return None
    return df1


def scan_symbol(sym, trades, dates_seen):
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
    RVOL = np.where(VOL20 > 0, V / VOL20, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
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

        # sweep events for this day
        sweeps = []
        for j in range(first + 1, last + 1):
            t_j = int(mins[j])
            if t_j < 570 or t_j > 840:
                continue
            rng = H[j] - L[j]
            if rng <= 0:
                continue
            up_wick = (H[j] - max(O[j], C[j])) / rng
            dn_wick = (min(O[j], C[j]) - L[j]) / rng
            s_hits = []
            if pdh > 0 and H[j] > pdh and C[j] < pdh:
                s_hits.append("pdh")
            if d3h > 0 and H[j] > d3h and C[j] < d3h:
                s_hits.append("d3h")
            if orb_h > 0 and H[j] > orb_h and C[j] < orb_h:
                s_hits.append("orbh")
            if s_hits and up_wick >= 0.40:
                sweeps.append((j, -1, s_hits, up_wick))
            l_hits = []
            if pdl > 0 and L[j] < pdl and C[j] > pdl:
                l_hits.append("pdl")
            if d3l > 0 and L[j] < d3l and C[j] > d3l:
                l_hits.append("d3l")
            if orb_l > 0 and L[j] < orb_l and C[j] > orb_l:
                l_hits.append("orbl")
            if l_hits and dn_wick >= 0.40:
                sweeps.append((j, 1, l_hits, dn_wick))

        for (s, side, hits, sw_wick) in sweeps:
            atr_s = ATR[s]
            if not (math.isfinite(atr_s) and atr_s > 0):
                continue
            # 1) FVG within next 3 bars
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
            # 2) retest + close confirmation within 8 bars
            for r in range(f + 1, min(last, f + 8) + 1):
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
                ts_ent = int(ts15[ent_i])
                i1 = ts1_to_idx.get(ts_ent)
                if i1 is None or i1 >= eod1:
                    break
                entry = float(O[ent_i])
                if entry <= 0:
                    break
                atr_r = ATR[r]
                if not (math.isfinite(atr_r) and atr_r > 0):
                    break
                if side == -1:
                    stop_e = zhi + 0.3 * atr_r
                    stop_w = float(np.max(H[s:f + 1])) + 0.3 * atr_r
                    if stop_e <= entry or stop_w <= entry:
                        break
                else:
                    stop_e = zlo - 0.3 * atr_r
                    stop_w = float(np.min(L[s:f + 1])) - 0.3 * atr_r
                    if stop_e >= entry or stop_w >= entry:
                        break
                risk_e = abs(entry - stop_e) / entry
                if not (MIN_RISK <= risk_e <= MAX_RISK):
                    break
                se = simulate(H1, L1, C1, i1, eod1, side, entry, stop_e)
                if se is None:
                    break
                sw = simulate(H1, L1, C1, i1, eod1, side, entry, stop_w)
                if sw is None:
                    break
                t_r = int(mins[r])
                d_sweep = float(DPCT[s])
                d_trig = float(DPCT[r])
                if side == 1:
                    d_ext = d_sweep <= -15.0
                    d_t15 = d_trig >= 15.0
                    d_t10 = d_trig >= 10.0
                    vwap_ok = math.isfinite(vwap[r]) and C[r] > vwap[r]
                    ms_ok = bool(s - first >= 5 and C[f] > float(np.max(H[max(first, s - 5):s])))
                else:
                    d_ext = d_sweep >= 15.0
                    d_t15 = d_trig <= -15.0
                    d_t10 = d_trig <= -10.0
                    vwap_ok = math.isfinite(vwap[r]) and C[r] < vwap[r]
                    ms_ok = bool(s - first >= 5 and C[f] < float(np.min(L[max(first, s - 5):s])))
                flags = {
                    "n2lvl": int(len(hits) >= 2),
                    "ms": int(ms_ok),
                    "rvol_s": int(np.isfinite(RVOL[s]) and RVOL[s] >= 1.5),
                    "rvol_d": int(np.isfinite(RVOL[f - 1]) and RVOL[f - 1] >= 1.5),
                    "rvol_t": int(np.isfinite(RVOL[r]) and RVOL[r] >= 1.5),
                    "d_ext": int(d_ext),
                    "d_trig15": int(d_t15),
                    "d_trig10": int(d_t10),
                    "vwap": int(vwap_ok),
                    "morning": int(570 <= t_r <= 690),
                    "h1011": int(600 <= t_r < 660),
                }
                flags["rv_d_ext"] = int(flags["rvol_s"] and flags["d_ext"])
                flags["rv_d_trig"] = int(flags["rvol_s"] and flags["d_trig15"])
                flags["ext_trig"] = int(flags["d_ext"] and flags["d_trig15"])
                flags["vw_d_trig"] = int(flags["vwap"] and flags["d_trig15"])
                flags["morning_vwap"] = int(flags["morning"] and flags["vwap"])
                flags["h1011_vwap"] = int(flags["h1011"] and flags["vwap"])
                flags["all3"] = int(flags["morning"] and flags["vwap"] and flags["d_trig15"])
                flags["all4"] = int(flags["morning"] and flags["vwap"] and flags["rv_d_ext"] and flags["d_trig15"])
                flags["any"] = 1
                rec = {
                    "date": str(d_str), "sym": sym, "side": int(side),
                    "entry_ts": ts_ent, "t_sig": t_r,
                    "risk_pct": round(float(risk_e) * 100.0, 3),
                    "gap_atr": round(float((zhi - zlo) / atr_f), 3),
                    "sw_wick": round(float(sw_wick), 2),
                    "d_sweep": round(float(d_sweep), 1), "d_trig": round(float(d_trig), 1),
                    "gap_pct": round(float((day_open - pdc) / pdc * 100.0), 2) if pdc > 0 else 0.0,
                    "day_ret": round(float((C[r] - day_open) / day_open * 100.0), 2),
                    "net_e1.5": round(float(se[1.5][0]), 5), "why_e1.5": se[1.5][1],
                    "net_e2": round(float(se[2.0][0]), 5), "why_e2": se[2.0][1],
                    "net_w2": round(float(sw[2.0][0]), 5), "why_w2": sw[2.0][1],
                    "levels": "+".join(hits),
                }
                rec.update(flags)
                trades.append(rec)
                break  # one trade per sweep event

    return True


def stats(recs, days, rr_key="net_e2"):
    n = len(recs)
    if n == 0:
        return {"n": 0, "wr": 0.0, "pf": 0.0, "exp_r": 0.0, "calls_per_day": 0.0}
    pnls = np.array([t[rr_key] for t in recs], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]
    pf = float(wins.sum() / abs(losses.sum())) if len(losses) and losses.sum() != 0 else 999.0
    risk = np.array([t["risk_pct"] / 100.0 for t in recs], dtype=float)
    r = pnls / np.maximum(risk, 1e-9)
    order = np.argsort(-pnls)
    keep = np.ones(n, dtype=bool)
    keep[order[:5]] = False
    p_nt = pnls[keep]
    w2 = p_nt[p_nt > 0]
    l2 = p_nt[p_nt <= 0]
    nt_pf = float(w2.sum() / abs(l2.sum())) if len(l2) and l2.sum() != 0 else 999.0
    return {
        "n": n,
        "calls_per_day": round(n / max(days, 1), 2),
        "wr": round(float((pnls > 0).mean() * 100.0), 2),
        "pf": round(pf, 2),
        "no_top5_pf": round(nt_pf, 2),
        "exp_r": round(float(r.mean()), 3),
        "avg_net_pct": round(float(pnls.mean() * 100.0), 3),
    }


def year_pf(recs, rr_key="net_e2"):
    out = {}
    for y in ("2024", "2025", "2026"):
        sub = [t for t in recs if t["date"][:4] == y]
        out[y] = {"n": len(sub), "pf": stats(sub, 250, rr_key)["pf"]}
    return out


def main():
    t0 = time.time()
    fno = sorted({str(s).upper() for s in _load_json(ROOT / "data/fno_underlyings.json").get("symbols", [])})
    syms = [s for s in fno if (D1M / f"{s}.json").exists()]
    print(f"FVG + liquidity sweep + order flow | {len(syms)} F&O stocks | 15m signal, 1m exit", flush=True)

    trades = []
    dates_seen = set()
    used = 0
    for i, sym in enumerate(syms):
        if (i + 1) % 25 == 0:
            print(f"  ...{i + 1}/{len(syms)} stocks  {time.time() - t0:.0f}s  trades={len(trades)}", flush=True)
        try:
            if scan_symbol(sym, trades, dates_seen):
                used += 1
        except Exception as exc:
            print(f"  {sym}: {exc}", flush=True)

    all_days = len(dates_seen)
    tr_days = sum(1 for d in dates_seen if d < TRAIN_CUTOFF)
    oo_days = sum(1 for d in dates_seen if d >= TRAIN_CUTOFF)
    print(f"\nused={used} stocks days={all_days} train={tr_days} oos={oo_days} raw trades={len(trades)} ({time.time() - t0:.0f}s)", flush=True)

    variants = [
        ("V0_SWEEP_FVG_ALL", "any", "net_e2"),
        ("V0_SWEEP_FVG_1.5R", "any", "net_e1.5"),
        ("V0_SWEEP_FVG_WIDE_STOP", "any", "net_w2"),
        ("V1_2LEVELS", "n2lvl", "net_e2"),
        ("V2_MSS", "ms", "net_e2"),
        ("V3_RVOL_SWEEP", "rvol_s", "net_e2"),
        ("V4_RVOL_DISP", "rvol_d", "net_e2"),
        ("V5_RVOL_TRIG", "rvol_t", "net_e2"),
        ("V6_DELTA_EXHAUST", "d_ext", "net_e2"),
        ("V7_DELTA_TRIG15", "d_trig15", "net_e2"),
        ("V8_DELTA_TRIG10", "d_trig10", "net_e2"),
        ("V9_VWAP", "vwap", "net_e2"),
        ("V10_MORNING", "morning", "net_e2"),
        ("V11_FLOW_1000_1100", "h1011", "net_e2"),
        ("C1_RVOL_SWEEP+DELTA_EXH", "rv_d_ext", "net_e2"),
        ("C2_RVOL_SWEEP+DELTA_TRIG", "rv_d_trig", "net_e2"),
        ("C3_DELTA_EXH+TRIG", "ext_trig", "net_e2"),
        ("C4_VWAP+DELTA_TRIG", "vw_d_trig", "net_e2"),
        ("C5_MORNING+VWAP", "morning_vwap", "net_e2"),
        ("C6_1000_1100+VWAP", "h1011_vwap", "net_e2"),
        ("C7_MORNING+VWAP+TRIG", "all3", "net_e2"),
        ("C8_ALL4", "all4", "net_e2"),
        ("C9_DELTA_EXH+TRIG 1.5R", "ext_trig", "net_e1.5"),
        ("C10_VWAP+DELTA_TRIG WIDE", "vw_d_trig", "net_w2"),
        ("C11_ALL3 WIDE", "all3", "net_w2"),
        ("C12_2LEVELS+VWAP", "n2lvl", "net_e2"),
    ]

    results = []
    for name, flag, rr_key in variants:
        # one trade per (date, sym): first entry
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
        tr = [t for t in recs if t["date"] < TRAIN_CUTOFF]
        oo = [t for t in recs if t["date"] >= TRAIN_CUTOFF]
        a = stats(recs, all_days, rr_key)
        b = stats(tr, tr_days, rr_key)
        c = stats(oo, oo_days, rr_key)
        for side_name, sd in (("LONG", 1), ("SHORT", -1)):
            pass
        row = {
            "variant": name, "flag": flag, "exit": rr_key,
            "all": a, "train": b, "oos": c,
            "year_pf": year_pf(recs, rr_key),
            "by_side": {
                "LONG": stats([t for t in recs if t["side"] == 1], all_days, rr_key),
                "SHORT": stats([t for t in recs if t["side"] == -1], all_days, rr_key),
            },
        }
        results.append(row)
        pf_txt = f"PF={a['pf']:5.2f}"
        print(f"{name:28s} n={a['n']:5d} ({a['calls_per_day']:4.2f}/d) WR={a['wr']:5.2f} {pf_txt} "
              f"noTop5={a['no_top5_pf']:4.2f} expR={a['exp_r']:+.3f} | TR n={b['n']:4d} PF={b['pf']:5.2f} "
              f"| OOS n={c['n']:4d} PF={c['pf']:5.2f}", flush=True)

    out = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "universe": "F&O stocks (data/fno_underlyings.json), data/ohlcv_1m_full",
        "symbols_requested": len(syms), "symbols_used": used,
        "days_all": all_days, "train_days": tr_days, "oos_days": oo_days,
        "train_cutoff": TRAIN_CUTOFF,
        "cost_round_trip_pct": MIS_COST * 100,
        "timeframe": "15m signal, 1m exit (stop first), EOD 15:25",
        "orderflow_proxy": "1m close-position delta (0.5 shrink); delta_pct in [-50,+50]",
        "ssrn_basis": {
            "7148099": "Barot 2026 - FVG alone has no tradeable edge after costs (needs a second condition)",
            "7542098": "Chaudhari 2026 - NSE F&O order flow imbalance mean-reverts at 10-60s, strongest 10:00-11:00",
            "1712822": "Cont, Kukanov, Stoikov 2014 - order flow imbalance drives short-horizon price change",
        },
        "raw_trades": len(trades),
        "results": results,
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    try:
        import pickle
        with open(ROOT / "scratch/ict_fvg_liq_of_trades.pkl", "wb") as fh:
            pickle.dump({"trades": trades, "days_all": all_days, "train_days": tr_days,
                         "oos_days": oo_days}, fh)
        print("raw trades saved to scratch/ict_fvg_liq_of_trades.pkl", flush=True)
    except Exception as exc:
        print("pickle save failed:", exc, flush=True)
    print(f"\nWrote {OUT} ({time.time() - t0:.0f}s)", flush=True)


if __name__ == "__main__":
    main()
