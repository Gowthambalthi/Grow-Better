"""
scripts/backtest_v10_5m_full.py
-------------------------------
Exact 577-day backtest of Liquidity Sweep V10 (5m Full):
  - Without Filter vs With New Filter (skip PDH/3D-High if 09:15-09:30 ORB already touched it)
  - Tested on both 205 F&O stocks and Full 995 liquid NSE stocks
  - Rules: 09:30-11:30, Wick >= 60%, RVOL >= 1.5x (F&O) / 2.0x (Cash), 5m Delta <= 0%,
           0.5 * ATR15 SL, 1.5R Target (min 0.8%), 15:15 EOD.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Backtesting V10 (5m Full) Unfiltered vs New Filter across {len(syms)} NSE stocks (577 days)...")

    buckets = {
        "V10_Unfiltered_FnO": [],
        "V10_NewFilter_FnO": [],
        "V10_Unfiltered_All995": [],
        "V10_NewFilter_All995": [],
    }
    all_dates = set()

    for sym in syms:
        is_fno = sym.upper() in fno_set
        req_vr = 1.5 if is_fno else 2.0
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max"}).dropna()
        daily["h1"] = daily["high"].shift(1)
        daily["h2"] = daily["high"].shift(2)
        daily["h3"] = daily["high"].shift(3)
        d_map = {}
        for idx, r in daily.iterrows():
            h1, h2, h3 = float(r["h1"]), float(r["h2"]), float(r["h3"])
            if math.isfinite(h1) and math.isfinite(h2) and math.isfinite(h3):
                d_map[idx.strftime("%Y-%m-%d")] = (h1, max(h1, h2, h3))

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        atr15_map = df15["atr14"].to_dict()
        orb_map = {
            idx.strftime("%Y-%m-%d"): float(v)
            for idx, v in df15[df15.index.strftime("%H:%M") == "09:15"]["high"].items()
            if math.isfinite(v)
        }

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        df5["rng"] = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = ((2.0 * (df5["close"] - df5["low"]) / df5["rng"]) - 1.0).fillna(0.0) * 100.0
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")
        df5["atr15"] = df5.index.floor("15min").map(atr15_map)

        for d_str, g in df5.groupby("date"):
            if d_str not in d_map or len(g) < 40:
                continue
            pdh, h3_max = d_map[d_str]
            orb_hi = orb_map.get(d_str, 0.0)
            all_dates.add(d_str)

            pdh_fresh = pdh > 0 and (orb_hi <= 0 or orb_hi < pdh)
            h3_fresh = h3_max > 0 and (orb_hi <= 0 or orb_hi < h3_max)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr15"].to_numpy(dtype=float)
            deltas = g["delta_pct"].to_numpy(dtype=float)
            times = g["time"].to_numpy()

            taken_unf = False
            taken_nf = False
            for i in range(3, len(g) - 1):
                t = times[i]
                if t < "09:25" or t > "11:25":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < req_vr or deltas[i] > 0.0:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                if hi_w < 0.60:
                    continue

                ep = opens[i + 1]
                sl = highs[i] + 0.5 * atr
                rp = (sl - ep) / ep
                if not (0.003 <= rp <= 0.030) or sl <= ep:
                    continue
                tgt = ep - max(1.5 * (sl - ep), ep * 0.008)

                if not taken_unf:
                    hit_unf = (
                        (pdh > 0 and highs[i] > pdh and closes[i] < pdh)
                        or (h3_max > 0 and highs[i] > h3_max and closes[i] < h3_max)
                        or (t >= "09:30" and orb_hi > 0 and highs[i] > orb_hi and closes[i] < orb_hi)
                    )
                    if hit_unf:
                        ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                        rec = {"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp}
                        buckets["V10_Unfiltered_All995"].append(rec)
                        if is_fno:
                            buckets["V10_Unfiltered_FnO"].append(rec)
                        taken_unf = True

                if not taken_nf:
                    hit_nf = (
                        (pdh_fresh and highs[i] > pdh and closes[i] < pdh)
                        or (h3_fresh and highs[i] > h3_max and closes[i] < h3_max)
                        or (t >= "09:30" and orb_hi > 0 and highs[i] > orb_hi and closes[i] < orb_hi)
                    )
                    if hit_nf:
                        ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, "SHORT", ep, sl, tgt, rp)
                        rec = {"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp}
                        buckets["V10_NewFilter_All995"].append(rec)
                        if is_fno:
                            buckets["V10_NewFilter_FnO"].append(rec)
                        taken_nf = True

                if taken_unf and taken_nf:
                    break

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} ({st_tr['calls_per_day']:>4}/d) | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} ({st_os['calls_per_day']:>4}/d) | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} ({st_all['calls_per_day']:>4}/d) | WR={st_all['wr']:>5.1f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")

    Path("data/backtest_v10_5m_full.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
