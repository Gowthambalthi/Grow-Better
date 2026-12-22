"""
Pre-Open 40 Reversal vs. Continuation Rate by Gap % and Stock Price (09:15 -> 09:30)
====================================================================================
Across 995 liquid NSE stocks (337 trading days, 2025-05-28 to 2026-10-05).
Shows exact % of stocks that REVERSED vs CONTINUED between 09:15 and 09:30
broken down by:
  1. Gap % bucket (1.5-3%, 3-5%, 5-7%, 7-10%, 10-15%)
  2. Stock Price bucket (< Rs 100, Rs 100-300, Rs 300-800, > Rs 800)
"""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np
import orjson

ROOT = Path(__file__).resolve().parents[1]
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OHLCV_1M_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "backtest_pre40_price_gap.json"
FRICTION_PCT = 0.0006


def summarize_dir(items):
    n = len(items)
    if n == 0:
        return {"n": 0}
    rev_cnt = sum(1 for x in items if x["rev_raw"] > 0)
    cont_cnt = sum(1 for x in items if x["rev_raw"] < 0)
    rev_rets = np.array([x["fade_ret"] for x in items], dtype=float)
    gw = float(np.sum(rev_rets[rev_rets > 0]))
    gl = float(np.abs(np.sum(rev_rets[rev_rets < 0])))
    pf_fade = round(gw / gl, 3) if gl > 1e-9 else 0.0
    return {
        "n": n,
        "reversed_pct": round(rev_cnt / n * 100, 1),
        "continued_pct": round(cont_cnt / n * 100, 1),
        "fade_pf_2sl": pf_fade,
        "fade_avg_pct": round(float(rev_rets.mean()) * 100, 3),
    }


def main():
    uni = orjson.loads(UNIVERSE_PATH.read_bytes())
    symbols = [s["symbol"] if isinstance(s, dict) else str(s) for s in uni["stocks"]]
    avail_files = [(sym, OHLCV_1M_DIR / f"{sym}.json") for sym in symbols if (OHLCV_1M_DIR / f"{sym}.json").exists()]
    print(f"Available files: {len(avail_files)}", flush=True)

    by_gap = defaultdict(list)
    by_price = defaultdict(list)
    by_gap_dir = defaultdict(list)

    for idx_f, (sym, fp) in enumerate(avail_files):
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles", [])
            if len(candles) < 5000:
                continue
        except Exception:
            continue

        cur_date = None
        prev_c = 0.0
        last_c = 0.0
        bars = {}

        def flush(p_c, db):
            if p_c <= 0 or 555 not in db:
                return
            o915 = db[555][0]
            gap = (o915 - p_c) / p_c
            ag = abs(gap)
            if not (0.015 <= ag <= 0.15):
                return
            last_m = max(db.keys())
            c930 = db[last_m][3]
            # Raw 09:15 -> 09:30 reversal move
            rev_raw = (o915 - c930) / o915 if gap > 0 else (c930 - o915) / o915
            # Simulated 2% SL fade return
            side = -1 if gap > 0 else 1
            sl = o915 * (1.02 if side == -1 else 0.98)
            ex = o915
            for m in sorted(db.keys()):
                _, h, l_, c_ = db[m]
                if side == -1 and h >= sl:
                    ex = sl; break
                if side == 1 and l_ <= sl:
                    ex = sl; break
                ex = c_
            fade_ret = ((o915 - ex) / o915 if side == -1 else (ex - o915) / o915) - FRICTION_PCT

            rec = {"rev_raw": rev_raw, "fade_ret": fade_ret}
            if ag < 0.03:
                gk = "Gap_1.5_to_3.0%"
            elif ag < 0.05:
                gk = "Gap_3.0_to_5.0%"
            elif ag < 0.07:
                gk = "Gap_5.0_to_7.0%"
            elif ag < 0.10:
                gk = "Gap_7.0_to_10.0%"
            else:
                gk = "Gap_10.0_to_15.0%"
            by_gap[gk].append(rec)
            by_gap_dir[("GapUp_" if gap > 0 else "GapDn_") + gk].append(rec)

            if o915 < 100:
                pk = "Price_lt_100"
            elif o915 < 300:
                pk = "Price_100_to_300"
            elif o915 < 800:
                pk = "Price_300_to_800"
            else:
                pk = "Price_gt_800"
            by_price[pk].append(rec)

        for c in candles:
            ts = c[0]
            dt = ts[:10]
            if dt != cur_date:
                if cur_date is not None:
                    flush(prev_c, bars)
                    prev_c = last_c
                cur_date = dt
                bars = {}
            m = int(ts[11:13]) * 60 + int(ts[14:16])
            if 555 <= m <= 569:
                bars[m] = (float(c[1]), float(c[2]), float(c[3]), float(c[4]))
            last_c = float(c[4])
        if cur_date is not None:
            flush(prev_c, bars)

        if (idx_f + 1) % 250 == 0:
            print(f"Processed {idx_f + 1}/{len(avail_files)} stocks...", flush=True)

    out = {"by_gap": {}, "by_gap_direction": {}, "by_price": {}}
    print("\n=== BY GAP % (09:15 -> 09:30) ===")
    for k in ["Gap_1.5_to_3.0%", "Gap_3.0_to_5.0%", "Gap_5.0_to_7.0%", "Gap_7.0_to_10.0%", "Gap_10.0_to_15.0%"]:
        s = summarize_dir(by_gap[k])
        out["by_gap"][k] = s
        print(f"{k:18s} | n={s.get('n',0):5d} | Reversed={s.get('reversed_pct',0):5.1f}% | Continued={s.get('continued_pct',0):5.1f}% | FadePF={s.get('fade_pf_2sl',0):5.2f} Avg={s.get('fade_avg_pct',0):+6.3f}%")

    print("\n=== BY GAP UP vs GAP DOWN (09:15 -> 09:30) ===")
    for k in sorted(by_gap_dir.keys()):
        s = summarize_dir(by_gap_dir[k])
        out["by_gap_direction"][k] = s
        print(f"{k:24s} | n={s.get('n',0):5d} | Reversed={s.get('reversed_pct',0):5.1f}% | Continued={s.get('continued_pct',0):5.1f}% | FadePF={s.get('fade_pf_2sl',0):5.2f} Avg={s.get('fade_avg_pct',0):+6.3f}%")

    print("\n=== BY STOCK PRICE (09:15 -> 09:30) ===")
    for k in ["Price_lt_100", "Price_100_to_300", "Price_300_to_800", "Price_gt_800"]:
        s = summarize_dir(by_price[k])
        out["by_price"][k] = s
        print(f"{k:18s} | n={s.get('n',0):5d} | Reversed={s.get('reversed_pct',0):5.1f}% | Continued={s.get('continued_pct',0):5.1f}% | FadePF={s.get('fade_pf_2sl',0):5.2f} Avg={s.get('fade_avg_pct',0):+6.3f}%")

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
