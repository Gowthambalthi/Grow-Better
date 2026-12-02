"""
scripts/backtest_pdh_short_1000stocks.py
----------------------------------------
Tests StockInPlay_PDH_Short_15m_RVOL1.5 across ALL ~1,000 NSE stocks
(data/universe_filtered.json + data/ohlcv_1m_full/*.json, 2024-06 to 2026-10):
  - Entry: 15m candle in 09:15-11:30 Killzone sweeps above Prior Day High (PDH),
           Upper Wick >= 50% of range, closes back < PDH, with RVOL >= 1.5x.
           Enter Short at Next-Bar Open.
  - Stop Loss: Sweep High + 0.5 * ATR(14) (with real gap-through Open exit).
  - Compares 4 Exit Time Horizons side-by-side (plus 2.0R Target vs EOD-only):
      1. Scalp_1H (4 bars = 60 min, 2.0R target)
      2. Scalp_2H (8 bars = 120 min, 2.0R target)
      3. Intraday_3H (12 bars = 180 min, 2.0R target)
      4. Intraday_1515_EOD (Hold to 15:15 close, 2.0R target)
      5. Intraday_1515_NoTarget (Hold to 15:15 close, SL only - no fixed target)
  - Strict Train (< 2025-10-01) vs Out-of-Sample (>= 2025-10-01), 0.06% MIS friction.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

from backtest_scalping_5m_100stocks import (
    MIS_COST,
    CAP_PER_TRADE,
    TRAIN_CUTOFF,
    calc_stats,
)


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing StockInPlay_PDH_Short_15m_RVOL1.5 across {len(syms)} / {len(universe)} NSE stocks...")

    modes = [
        ("1_Scalp_1H_4bars_2R", 4, True),
        ("2_Scalp_2H_8bars_2R", 8, True),
        ("3_Intraday_3H_12bars_2R", 12, True),
        ("4_Intraday_1515_EOD_2R", 99, True),
        ("5_Intraday_1515_NoTarget", 99, False),
    ]
    buckets = {m[0]: [] for m in modes}
    all_dates = set()
    processed = 0

    for sym in syms:
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        processed += 1
        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])

        daily = df15.resample("1D").agg({"high": "max"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(r["pdh"]) for idx, r in daily.iterrows() if math.isfinite(r["pdh"])}

        pc = df15["close"].shift(1)
        tr = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc).abs(), (df15["low"] - pc).abs()))
        df15["atr14"] = tr.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        for d_str, g in df15.groupby("date"):
            pdh = pdh_map.get(d_str)
            if pdh is None or len(g) < 20:
                continue
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)

            # Find all entry signals first (same entry across all 5 exit modes!)
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:15" or t > "11:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_wick = (highs[i] - max(opens[i], closes[i])) / rng
                if highs[i] > pdh and closes[i] < pdh and hi_wick >= 0.50:
                    ep = opens[i + 1]
                    sl = highs[i] + 0.5 * atr
                    risk_pct = (sl - ep) / ep
                    if not (0.003 <= risk_pct <= 0.025):
                        continue
                    tgt = ep - 2.0 * (sl - ep)

                    # Simulate all 5 exit modes from i+1 forward
                    for m_name, max_h, use_tgt in modes:
                        ex = None
                        for j in range(i + 1, n_bars):
                            hold = j - i
                            if opens[j] >= sl:
                                ex = opens[j]; break
                            if highs[j] >= sl:
                                ex = sl; break
                            if use_tgt and opens[j] <= tgt:
                                ex = opens[j]; break
                            if use_tgt and lows[j] <= tgt:
                                ex = tgt; break
                            if hold >= max_h or times[j] >= "15:15":
                                ex = closes[j]; break
                        if ex is None:
                            ex = closes[-1]
                        ret = ((ep - ex) / ep) - MIS_COST
                        net = ret * CAP_PER_TRADE
                        buckets[m_name].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / risk_pct})
                    break  # max 1 trade per stock per day

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Processed {processed} stocks across {len(all_dates)} days (Train: {trn_days}, OOS: {oos_days})")

    out = {"stocks_processed": processed, "total_days": len(all_dates), "modes": {}}
    for m_name, _, _ in modes:
        tr = buckets[m_name]
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out["modes"][m_name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {m_name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+10,.0f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/pdh_short_1000stocks_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
