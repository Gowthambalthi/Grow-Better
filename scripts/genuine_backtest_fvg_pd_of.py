"""Zero-Bias Genuine Backtest: FVG + Premium/Discount + Order Flow (995 NSE x 579 Sessions).

Tests exact institutional combinations of:
- **Fair Value Gap (FVG):** 3-bar gap (`bar[i].high < bar[i-2].low` bearish;
  `bar[i].low > bar[i-2].high` bullish), minimum gap >= 0.15% of price.
- **Premium / Discount (Dealing Range):** Prior-day `[PDL, PDH]` midpoint `EQ = (PDH + PDL)/2`.
  - Premium: `price > EQ` (upper half of prior day's range -> SHORT bearish FVGs).
  - Discount: `price < EQ` (lower half of prior day's range -> LONG bullish FVGs).
- **Order Flow (exact 1m signed-volume inside each 15m bar):**
  - `dfull`: full 15m bar volume delta %
  - `d5`: last 5 minutes delta % (absorption/displacement finish)
  - `cvd`: cumulative intraday signed volume delta
  - `RVOL`: relative volume vs strictly prior 20 bars (capped <= 20x)

Execution:
- Entry at **next 1-minute bar OPEN** after signal close (zero lookahead).
- Chronological **1-minute SL-first** exits through 15:15 EOD.
- Dual friction: `0.06%` (charges only) and `0.12%` (realistic charges + slippage).
- Train `< 2025-10-01` (329d) vs OOS Holdout `>= 2025-10-01` (250d).
"""

import json
import math
import os
import warnings
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import orjson

warnings.filterwarnings("ignore")

ROOT = Path(__file__).resolve().parent.parent
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "genuine_backtest_fvg_pd_of.json"

SPLIT_DATE = "2025-10-01"
TARGETS = (1.50, 2.00)
COST_LOW = 0.0006
COST_REAL = 0.0012

VARIANTS = [
    "FVG_S_Prem_Raw",
    "FVG_S_Prem_OF",
    "FVG_S_Prem_CVD_OF",
    "FVG_S_Prem_Retest_OF",
    "FVG_S_Prem_Sweep_OF",
    "FVG_L_Disc_Raw",
    "FVG_L_Disc_OF",
    "FVG_L_Disc_CVD_OF",
]


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return [round(max(0.0, c - h) * 100.0, 1), round(min(1.0, c + h) * 100.0, 1)]


def sim_1m(m1, start_idx, side, ep, sl, r_tgt, cost):
    risk = (sl - ep) if side == "SHORT" else (ep - sl)
    if risk <= 0 or ep <= 0 or start_idx >= len(m1):
        return None
    dist = max(r_tgt * risk, ep * 0.005)
    tgt = (ep - dist) if side == "SHORT" else (ep + dist)
    ex_px = m1[-1][4]
    out = "EOD"
    for j in range(start_idx, len(m1)):
        tm, _, h, l, c = m1[j]
        if side == "SHORT":
            if h >= sl: ex_px = sl; out = "SL"; break
            if l <= tgt: ex_px = tgt; out = "TP"; break
        else:
            if l <= sl: ex_px = sl; out = "SL"; break
            if h >= tgt: ex_px = tgt; out = "TP"; break
        if tm >= "15:15":
            ex_px = c; out = "EOD"; break
    raw = ((ep - ex_px) / ep) if side == "SHORT" else ((ex_px - ep) / ep)
    return out, ((raw - cost) * ep) / risk


def _worker(args):
    chunk, split_date = args
    results = {f"{v}_{rt:.2f}R": [] for v in VARIANTS for rt in TARGETS}
    dates_seen = set()
    syms_ok = 0

    for sym in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        if len(candles) < 500:
            continue

        day_1m = {}
        buckets = {}
        for c in candles:
            ts = str(c[0])
            if len(ts) < 16:
                continue
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
            o, h, l, cl = float(c[1]), float(c[2]), float(c[3]), float(c[4])
            v = float(c[5] or 0.0)
            arr = day_1m.setdefault(d, [])
            m_idx = len(arr)
            arr.append((tm, o, h, l, cl))

            hh, mm = int(tm[:2]), int(tm[3:5])
            m0 = hh * 60 + mm
            b0 = m0 - ((m0 - 555) % 15)
            off = m0 - b0
            key = (d, b0)
            sd = v if cl > o else (-v if cl < o else 0.0)
            st = buckets.get(key)
            if st is None:
                buckets[key] = [d, f"{b0 // 60:02d}:{b0 % 60:02d}", o, h, l, cl, v, sd if off >= 10 else 0.0, v if off >= 10 else 0.0, sd, m_idx]
            else:
                if h > st[3]: st[3] = h
                if l < st[4]: st[4] = l
                st[5] = cl
                st[6] += v
                if off >= 10:
                    st[7] += sd; st[8] += v
                st[9] += sd
                st[10] = m_idx

        if not day_1m:
            continue
        syms_ok += 1

        day_15m = {}
        for key in sorted(buckets.keys()):
            d, t, o, h, l, cl, v, sd5, v5, sd_full, end_idx = buckets[key]
            d5 = (sd5 / v5 * 100.0) if v5 > 0 else 0.0
            dfull = (sd_full / v * 100.0) if v > 0 else 0.0
            day_15m.setdefault(d, []).append((t, o, h, l, cl, v, d5, dfull, sd_full, end_idx))

        s_dates = sorted(day_15m.keys())
        for d in s_dates:
            dates_seen.add(d)

        vol_buf, tr_buf = [], []
        atr15 = None
        prev_c = None
        prev_pdh = prev_pdl = 0.0

        for d in s_dates:
            bars = day_15m[d]
            m1 = day_1m[d]
            if len(bars) < 6:
                continue
            pdh, pdl = prev_pdh, prev_pdl
            eq = (pdh + pdl) * 0.5 if (pdh > 0 and pdl > 0) else 0.0
            is_oos = (d >= split_date)
            taken = set()
            cpv = cv = cvd = 0.0
            pdh_swept = False
            pending_bear_fvg = None  # (lo, hi, mid, sl, c_idx)

            for idx, (t, o, h, l, cl, v, d5, dfull, sd_full, end_m1) in enumerate(bars):
                cpv += ((h + l + cl) / 3.0) * v
                cv += v
                vw = (cpv / cv) if cv > 0 else 0.0
                cvd += sd_full

                tr = (h - l) if prev_c is None else max(h - l, abs(h - prev_c), abs(l - prev_c))
                if atr15 is None:
                    tr_buf.append(tr)
                    if len(tr_buf) == 14: atr15 = sum(tr_buf) / 14.0
                else:
                    atr15 = (atr15 * 13.0 + tr) / 14.0
                prev_c = cl

                v20 = (sum(vol_buf[-20:]) / 20.0) if len(vol_buf) >= 20 else 0.0
                vol_buf.append(v)
                vr = (v / v20) if v20 > 0 else 0.0

                if pdh > 0 and h > pdh:
                    pdh_swept = True

                next_m1 = end_m1 + 1
                if (eq <= 0 or atr15 is None or atr15 <= 0 or next_m1 >= len(m1)
                        or idx < 2 or not ("09:30" <= t <= "13:45") or vr <= 0 or vr > 20.0):
                    continue
                ep = m1[next_m1][1]
                if ep <= 0:
                    continue

                def emit(vid, side, sl_px):
                    if vid in taken:
                        return
                    rp = ((sl_px - ep) / ep) if side == "SHORT" else ((ep - sl_px) / ep)
                    if not (0.004 <= rp <= 0.035):
                        return
                    taken.add(vid)
                    for rt in TARGETS:
                        rl = sim_1m(m1, next_m1, side, ep, sl_px, rt, COST_LOW)
                        rr = sim_1m(m1, next_m1, side, ep, sl_px, rt, COST_REAL)
                        if rl and rr:
                            results[f"{vid}_{rt:.2f}R"].append((d, is_oos, rl[0], rl[1], rr[0], rr[1]))

                h2, l2 = bars[idx - 2][2], bars[idx - 2][3]
                is_bear_fvg = (h < l2 and (l2 - h) / cl >= 0.0015 and cl < o)
                is_bull_fvg = (l > h2 and (l - h2) / cl >= 0.0015 and cl > o)
                in_premium = (cl > eq)
                in_discount = (cl < eq)

                if is_bear_fvg and in_premium:
                    sl_s = max(h, bars[idx - 1][2], bars[idx - 2][2]) + 0.25 * atr15
                    emit("FVG_S_Prem_Raw", "SHORT", sl_s)
                    if vr >= 2.0 and dfull <= -15.0:
                        emit("FVG_S_Prem_OF", "SHORT", sl_s)
                        if cvd < 0 and vw > 0 and cl < vw:
                            emit("FVG_S_Prem_CVD_OF", "SHORT", sl_s)
                        if pdh_swept:
                            emit("FVG_S_Prem_Sweep_OF", "SHORT", sl_s)
                    if pending_bear_fvg is None:
                        pending_bear_fvg = (h, l2, (h + l2) * 0.5, sl_s, idx)

                if pending_bear_fvg is not None:
                    f_lo, f_hi, f_mid, sl_s, c_idx = pending_bear_fvg
                    if idx > c_idx and idx - c_idx <= 6 and h >= f_mid and cl < f_mid and cl < o and d5 <= -15.0 and in_premium:
                        emit("FVG_S_Prem_Retest_OF", "SHORT", sl_s)

                if is_bull_fvg and in_discount:
                    sl_l = min(l, bars[idx - 1][3], bars[idx - 2][3]) - 0.25 * atr15
                    emit("FVG_L_Disc_Raw", "LONG", sl_l)
                    if vr >= 2.0 and dfull >= 15.0:
                        emit("FVG_L_Disc_OF", "LONG", sl_l)
                        if cvd > 0 and vw > 0 and cl > vw:
                            emit("FVG_L_Disc_CVD_OF", "LONG", sl_l)

            prev_pdh = max(x[2] for x in bars)
            prev_pdl = min(x[3] for x in bars)

    return syms_ok, sorted(dates_seen), results


def stats(rows, sessions, r_idx, out_idx):
    n = len(rows)
    if not n:
        return {"n": 0, "per_d": 0.0, "wr": 0.0, "wr_ci": [0, 0], "pf": 0.0, "er": 0.0, "tot_r": 0.0, "dd_r": 0.0}
    rs = [x[r_idx] for x in rows]
    w = sum(1 for r in rs if r > 0)
    gp = sum(r for r in rs if r > 0)
    gl = abs(sum(r for r in rs if r <= 0))
    eq = peak = dd = 0.0
    for x in sorted(rows, key=lambda z: z[0]):
        eq += x[r_idx]
        if eq > peak: peak = eq
        if peak - eq > dd: dd = peak - eq
    return {
        "n": n,
        "per_d": round(n / max(1, sessions), 2),
        "wr": round(w / n * 100.0, 1),
        "wr_ci": wilson_ci(w, n),
        "pf": round(gp / gl, 2) if gl > 0 else 99.0,
        "er": round(sum(rs) / n, 4),
        "tot_r": round(sum(rs), 2),
        "dd_r": round(dd, 2),
    }


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    syms = [u["symbol"] if isinstance(u, dict) else str(u) for u in (uni.get("stocks") or uni if isinstance(uni, dict) else uni)]
    items = [s for s in syms if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    print(f"Running FVG + Premium/Discount + Order Flow backtest on {len(items)} NSE symbols...", flush=True)

    merged = {f"{v}_{rt:.2f}R": [] for v in VARIANTS for rt in TARGETS}
    all_dates = set()
    total_syms = 0
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for ok, dl, part in ex.map(_worker, [(ch, SPLIT_DATE) for ch in chunks]):
            total_syms += ok
            all_dates.update(dl)
            for k, v in part.items():
                merged[k].extend(v)

    dates = sorted(all_dates)
    tr_d = sum(1 for d in dates if d < SPLIT_DATE)
    oo_d = sum(1 for d in dates if d >= SPLIT_DATE)
    print(f"Done! {total_syms} symbols | {len(dates)} sessions ({dates[0]} -> {dates[-1]}) | Train={tr_d}d | OOS={oo_d}d\n", flush=True)

    out = {"symbols": total_syms, "sessions": len(dates), "from": dates[0], "to": dates[-1], "split_date": SPLIT_DATE, "results": {}}
    print(f"{'VERDICT':<8} {'Variant':<24} {'Tgt':>5} | {'N':>5} {'/d':>5} | {'WR%':>5} | {'PF.06':>5} {'PF.12':>5} | {'TR.12':>5} {'OOS.12':>6} | {'E(R).12':>8} {'TotR':>7} {'DD':>6}")
    print("=" * 118)
    for v in VARIANTS:
        out["results"][v] = {}
        for rt in TARGETS:
            k = f"{v}_{rt:.2f}R"
            rows = merged[k]
            tr_r = [x for x in rows if not x[1]]
            oo_r = [x for x in rows if x[1]]
            a06 = stats(rows, len(dates), 3, 2)
            a12 = stats(rows, len(dates), 5, 4)
            tr12 = stats(tr_r, tr_d, 5, 4)
            oo12 = stats(oo_r, oo_d, 5, 4)
            ok = (a12["n"] >= 80 and tr12["pf"] >= 1.10 and oo12["pf"] >= 1.10)
            verd = "WINNER" if ok else "FAIL"
            out["results"][v][f"{rt:.2f}R"] = {"verdict": verd, "all_006": a06, "all_012": a12, "train_012": tr12, "oos_012": oo12}
            print(
                f"{verd:<8} {v:<24} {rt:>4.2f}R | {a12['n']:>5} {a12['per_d']:>5.2f} | {a12['wr']:>4.1f}% | "
                f"{a06['pf']:>5.2f} {a12['pf']:>5.2f} | {tr12['pf']:>5.2f} {oo12['pf']:>6.2f} | "
                f"{a12['er']:>+8.4f} {a12['tot_r']:>+7.1f} {a12['dd_r']:>5.1f}R"
            )
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved -> {OUT_PATH}", flush=True)


if __name__ == "__main__":
    main()
