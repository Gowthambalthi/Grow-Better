"""
Pre-Open 40 (09:15-09:40) & 09:40 Next-5m/10m Direction Backtest
===================================================================
Across 995 liquid NSE stocks (337 trading days, 2025-05-28 to 2026-10-05, OOS >= 2026-03-18).
Deducts 0.06% Zerodha MIS round-trip friction.

Selects the Top 10 widest overnight gaps (2% <= |gap| <= 12%) each day, matching Pre-Open 40.

PART A — Pre-Open 40 (09:15 Entry):
  - Reversed (Fade) vs With-Gap (Go) at 09:20 (5m), 09:25 (10m), 09:30 (15m), 09:40 (25m)
  - With 2.0% SL, comparing |Gap| 2-6% vs >6%

PART B — At 09:40, Predicting Next 5m (09:40-09:45) & Next 10m (09:40-09:50):
  - P1_0940_MeanRev: Fade 09:15-09:40 move >= ±1.0%
  - P2_0940_Momentum: Follow 09:15-09:40 move >= ±1.0% aligned with VWAP
  - P3_0935_CandleFlow: Follow 09:35-09:40 5m candle impulse (|CLV| >= 0.40, RVOL >= 1.5x)
  - P4_0935_FadeSpike: Fade 09:35-09:40 exhaustion spike (|CLV| >= 0.50, |0915-0940| >= 2.0%)
"""

import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_pre40_0940.json"
FRICTION_PCT = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100, 2), round(min(1.0, center + half) * 100, 2))


def summarize(rets):
    n = len(rets)
    if n == 0:
        return {"n": 0}
    arr = np.array(rets, dtype=float)
    wins = int(np.sum(arr > 0))
    gw = float(np.sum(arr[arr > 0]))
    gl = float(np.abs(np.sum(arr[arr < 0])))
    pf = round(gw / gl, 3) if gl > 1e-9 else (99.0 if gw > 0 else 0.0)
    wr = round(wins / n * 100, 2)
    w_lo, w_hi = wilson_ci(wins, n)
    avg_pct = round(float(arr.mean()) * 100, 3)
    return {"n": n, "wins": wins, "wr_pct": wr, "wr_ci95": [w_lo, w_hi], "pf": pf, "avg_ret_pct": avg_pct}


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    sample_dates = set()
    for _, fp in avail_files[:5]:
        d = orjson.loads(fp.read_bytes())
        for row in d.get("candles", []):
            sample_dates.add(row[0][:10])
    sorted_dates = sorted(sample_dates)
    split_date = sorted_dates[int(len(sorted_dates) * 0.60)]
    print(f"Dates: {sorted_dates[0]} to {sorted_dates[-1]} ({len(sorted_dates)} days) | OOS >= {split_date}", flush=True)

    # Collect candidate gap events per date so we can pick Top 10 widest gaps per day
    by_date = defaultdict(list)

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        n = len(candles)
        # Fast single-pass extraction of prev_close and 09:15..09:50 bars
        cur_date = None
        prev_close = 0.0
        last_close_of_day = 0.0
        day_bars = {}  # minute -> (o, h, l, c, v)

        def flush_day(dt, p_c, bars):
            if not dt or p_c <= 0 or 555 not in bars or 580 not in bars:
                return
            o915 = bars[555][0]
            gap = (o915 - p_c) / p_c
            if not (0.02 <= abs(gap) <= 0.12):
                return
            # Compute 09:15..09:50 trajectory
            # Check 2% SL hit from 09:15 to t_exit
            def sim_from_915(side, exit_min):
                ep = o915
                sl = ep * (1.02 if side == -1 else 0.98)
                ex = bars[exit_min][3] if exit_min in bars else ep
                for m in range(555, exit_min + 1):
                    if m not in bars:
                        continue
                    _, h, l, c, _ = bars[m]
                    if side == -1 and h >= sl:
                        ex = sl
                        break
                    if side == 1 and l <= sl:
                        ex = sl
                        break
                    ex = c
                ret = ((ep - ex) / ep if side == -1 else (ex - ep) / ep) - FRICTION_PCT
                return ret

            # Compute VWAP and 09:35-09:40 5m candle
            pv = 0.0; tv = 0.0
            for m in range(555, 580):
                if m in bars:
                    _, h, l, c, v = bars[m]
                    pv += ((h + l + c) / 3.0) * v
                    tv += v
            last_m_pre40 = max((m for m in bars if m < 580), default=555)
            vw940 = pv / tv if tv > 0 else bars[last_m_pre40][3]
            c940 = bars[last_m_pre40][3]
            mv_915_940 = (c940 - o915) / o915

            # 09:35-09:39 5m bar & avg 5m vol (09:15-09:34)
            b35 = [bars[m] for m in range(575, 580) if m in bars]
            if not b35:
                return
            o35 = b35[0][0]; h35 = max(x[1] for x in b35); l35 = min(x[2] for x in b35); c35 = b35[-1][3]; v35 = sum(x[4] for x in b35)
            rng35 = max(h35 - l35, 1e-6)
            clv35 = (2.0 * c35 - h35 - l35) / rng35
            prev_vols = [sum(bars[m][4] for m in range(s, s + 5) if m in bars) for s in (555, 560, 565, 570)]
            avg_v5 = max(np.mean(prev_vols), 1.0)
            rvol35 = v35 / avg_v5

            # Next 5m (09:40-09:44 -> bar 584) and Next 10m (09:40-09:49 -> bar 589)
            c945 = bars[584][3] if 584 in bars else (bars[583][3] if 583 in bars else c940)
            c950 = bars[589][3] if 589 in bars else (bars[588][3] if 588 in bars else c945)

            by_date[dt].append({
                "abs_gap": abs(gap),
                "gap": gap,
                "fade_side": -1 if gap > 0 else 1,
                "go_side": 1 if gap > 0 else -1,
                "fade_920": sim_from_915(-1 if gap > 0 else 1, 559),
                "fade_925": sim_from_915(-1 if gap > 0 else 1, 564),
                "fade_930": sim_from_915(-1 if gap > 0 else 1, 569),
                "fade_940": sim_from_915(-1 if gap > 0 else 1, 579),
                "go_920": sim_from_915(1 if gap > 0 else -1, 559),
                "go_925": sim_from_915(1 if gap > 0 else -1, 564),
                "go_930": sim_from_915(1 if gap > 0 else -1, 569),
                "go_940": sim_from_915(1 if gap > 0 else -1, 579),
                "mv_915_940": mv_915_940,
                "above_vwap": c940 > vw940,
                "clv35": clv35,
                "rvol35": rvol35,
                "ret_5m_up": (c945 - c940) / c940 - FRICTION_PCT,
                "ret_5m_dn": (c940 - c945) / c940 - FRICTION_PCT,
                "ret_10m_up": (c950 - c940) / c940 - FRICTION_PCT,
                "ret_10m_dn": (c940 - c950) / c940 - FRICTION_PCT,
            })

        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    flush_day(cur_date, prev_close, day_bars)
                    prev_close = last_close_of_day
                cur_date = dt
                day_bars = {}
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 590:
                day_bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]))
            last_close_of_day = float(c[4])
        if cur_date is not None:
            flush_day(cur_date, prev_close, day_bars)

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    # Pick Top 10 widest gaps per day
    res = defaultdict(lambda: {"is": [], "oos": []})
    for dt, items in by_date.items():
        bucket = "oos" if dt >= split_date else "is"
        top10 = sorted(items, key=lambda x: -x["abs_gap"])[:10]
        for it in top10:
            for k in ("fade_920", "fade_925", "fade_930", "fade_940", "go_920", "go_925", "go_930", "go_940"):
                res[f"Pre40_{k}"][bucket].append(it[k])
            if it["abs_gap"] <= 0.06:
                res["Pre40_fade_940_Gap2to6"][bucket].append(it["fade_940"])
            else:
                res["Pre40_fade_940_GapGt6"][bucket].append(it["fade_940"])

            # Part B: At 09:40 -> Next 5m and Next 10m
            mv = it["mv_915_940"]
            if mv >= 0.01:
                res["P1_0940_MeanRev_5m"][bucket].append(it["ret_5m_dn"])
                res["P1_0940_MeanRev_10m"][bucket].append(it["ret_10m_dn"])
                if it["above_vwap"]:
                    res["P2_0940_Momentum_5m"][bucket].append(it["ret_5m_up"])
                    res["P2_0940_Momentum_10m"][bucket].append(it["ret_10m_up"])
            elif mv <= -0.01:
                res["P1_0940_MeanRev_5m"][bucket].append(it["ret_5m_up"])
                res["P1_0940_MeanRev_10m"][bucket].append(it["ret_10m_up"])
                if not it["above_vwap"]:
                    res["P2_0940_Momentum_5m"][bucket].append(it["ret_5m_dn"])
                    res["P2_0940_Momentum_10m"][bucket].append(it["ret_10m_dn"])

            if it["rvol35"] >= 1.5 and it["clv35"] >= 0.40:
                res["P3_0935_CandleFlow_5m"][bucket].append(it["ret_5m_up"])
                res["P3_0935_CandleFlow_10m"][bucket].append(it["ret_10m_up"])
            elif it["rvol35"] >= 1.5 and it["clv35"] <= -0.40:
                res["P3_0935_CandleFlow_5m"][bucket].append(it["ret_5m_dn"])
                res["P3_0935_CandleFlow_10m"][bucket].append(it["ret_10m_dn"])

            if abs(mv) >= 0.02 and abs(it["clv35"]) >= 0.50:
                if mv >= 0.02 and it["clv35"] >= 0.50:
                    res["P4_0935_FadeSpike_5m"][bucket].append(it["ret_5m_dn"])
                    res["P4_0935_FadeSpike_10m"][bucket].append(it["ret_10m_dn"])
                elif mv <= -0.02 and it["clv35"] <= -0.50:
                    res["P4_0935_FadeSpike_5m"][bucket].append(it["ret_5m_up"])
                    res["P4_0935_FadeSpike_10m"][bucket].append(it["ret_10m_up"])

    summary = {"stocks_tested": len(avail_files), "total_days": len(sorted_dates), "split_date_oos": split_date, "strategies": {}}
    print("\n=== PRE-OPEN 40 & 09:40 NEXT 5-10m BACKTEST (MIS 0.06% Friction) ===")
    for k in sorted(res.keys()):
        s_is = summarize(res[k]["is"])
        s_oos = summarize(res[k]["oos"])
        summary["strategies"][k] = {"in_sample": s_is, "out_of_sample": s_oos}
        print(
            f"{k:26s} | IS: n={s_is.get('n',0):4d} WR={s_is.get('wr_pct',0):5.1f}% PF={s_is.get('pf',0):5.2f} Avg={s_is.get('avg_ret_pct',0):+6.3f}% "
            f"| OOS: n={s_oos.get('n',0):4d} WR={s_oos.get('wr_pct',0):5.1f}% PF={s_oos.get('pf',0):5.2f} Avg={s_oos.get('avg_ret_pct',0):+6.3f}%"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
