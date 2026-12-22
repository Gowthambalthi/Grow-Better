"""
VWAP Distance % -> Subsequent UP vs DOWN Move Analysis
======================================================
Across 995 liquid NSE stocks (337 days, 2025-05-28 to 2026-10-05).
Checks at intraday bars (10:00-14:00, once per bucket per stock-day):
when price is at X% above or below VWAP, what % of the time does it move
UP vs DOWN over the next 30 minutes and by 15:15 EOD?
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_vwap_distance.json"
FRICTION_PCT = 0.0006


def summarize(items):
    n = len(items)
    if n == 0:
        return {"n": 0}
    m30 = np.array([x[0] for x in items], dtype=float)
    meod = np.array([x[1] for x in items], dtype=float)
    return {
        "n": n,
        "next30m_up_pct": round(float(np.mean(m30 > 0)) * 100, 1),
        "next30m_dn_pct": round(float(np.mean(m30 < 0)) * 100, 1),
        "next30m_avg_pct": round(float(m30.mean()) * 100, 3),
        "eod_up_pct": round(float(np.mean(meod > 0)) * 100, 1),
        "eod_dn_pct": round(float(np.mean(meod < 0)) * 100, 1),
        "eod_avg_pct": round(float(meod.mean()) * 100, 3),
    }


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    buckets = defaultdict(list)

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        # Aggregate 1m -> 5m bars
        dates, b_mins, b_hi, b_lo, b_cl, b_vol = [], [], [], [], [], []
        cur_key = None
        for c in candles:
            ts = c[0]; d_str = ts[:10]
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if m < 555 or m > 915:
                continue
            bm = m - (m % 5)
            key = (d_str, bm)
            if key != cur_key:
                if cur_key is not None:
                    dates.append(cur_key[0]); b_mins.append(cur_key[1])
                    b_hi.append(ch); b_lo.append(cl_); b_cl.append(cc); b_vol.append(cv)
                cur_key = key
                ch, cl_, cc, cv = float(c[2]), float(c[3]), float(c[4]), float(c[5])
            else:
                if c[2] > ch: ch = float(c[2])
                if c[3] < cl_: cl_ = float(c[3])
                cc = float(c[4]); cv += float(c[5])
        if cur_key is not None:
            dates.append(cur_key[0]); b_mins.append(cur_key[1])
            b_hi.append(ch); b_lo.append(cl_); b_cl.append(cc); b_vol.append(cv)

        n5 = len(dates)
        if n5 < 500:
            continue
        mins = np.array(b_mins, dtype=np.int32)
        hi = np.array(b_hi, dtype=np.float64)
        lo = np.array(b_lo, dtype=np.float64)
        cl = np.array(b_cl, dtype=np.float64)
        vol = np.array(b_vol, dtype=np.float64)

        day_starts = [0]
        for i in range(1, n5):
            if dates[i] != dates[i - 1]:
                day_starts.append(i)
        day_starts.append(n5)

        for di in range(len(day_starts) - 1):
            ds, de = day_starts[di], day_starts[di + 1]
            if de - ds < 25:
                continue
            s_hi = hi[ds:de]; s_lo = lo[ds:de]; s_cl = cl[ds:de]; s_vol = vol[ds:de]; s_mins = mins[ds:de]
            tp = (s_hi + s_lo + s_cl) / 3.0
            cv = np.cumsum(s_vol)
            vwap = np.divide(np.cumsum(tp * s_vol), cv, out=s_cl.copy(), where=cv > 0)
            ceod = float(s_cl[-1])
            s_len = de - ds

            taken = set()
            for j in range(9, s_len - 7):  # 10:00 to ~14:40
                m = int(s_mins[j])
                if m < 600 or m > 840:
                    continue
                vw = float(vwap[j])
                c5 = float(s_cl[j])
                if vw <= 0 or c5 <= 0:
                    continue
                dist = (c5 - vw) / vw
                bk = None
                if 0.005 <= dist < 0.015: bk = "Above_+0.5_to_+1.5%"
                elif 0.015 <= dist < 0.030: bk = "Above_+1.5_to_+3.0%"
                elif 0.030 <= dist < 0.050: bk = "Above_+3.0_to_+5.0%"
                elif dist >= 0.050: bk = "Above_gt_+5.0%"
                elif -0.015 < dist <= -0.005: bk = "Below_-0.5_to_-1.5%"
                elif -0.030 < dist <= -0.015: bk = "Below_-1.5_to_-3.0%"
                elif -0.050 < dist <= -0.030: bk = "Below_-3.0_to_-5.0%"
                elif dist <= -0.050: bk = "Below_lt_-5.0%"

                if bk is None or bk in taken:
                    continue
                taken.add(bk)
                c30 = float(s_cl[min(s_len - 1, j + 6)])  # +30 min
                buckets[bk].append(((c30 - c5) / c5, (ceod - c5) / c5))

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    order = [
        "Above_+0.5_to_+1.5%", "Above_+1.5_to_+3.0%", "Above_+3.0_to_+5.0%", "Above_gt_+5.0%",
        "Below_-0.5_to_-1.5%", "Below_-1.5_to_-3.0%", "Below_-3.0_to_-5.0%", "Below_lt_-5.0%",
    ]
    out = {}
    print("\n=== VWAP DISTANCE % -> NEXT 30m & EOD MOVE ===")
    for k in order:
        s = summarize(buckets[k])
        out[k] = s
        print(
            f"{k:22s} | n={s.get('n',0):5d} | "
            f"Next30m: UP={s.get('next30m_up_pct',0):4.1f}% DN={s.get('next30m_dn_pct',0):4.1f}% Avg={s.get('next30m_avg_pct',0):+6.3f}% | "
            f"EOD: UP={s.get('eod_up_pct',0):4.1f}% DN={s.get('eod_dn_pct',0):4.1f}% Avg={s.get('eod_avg_pct',0):+6.3f}%"
        )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
