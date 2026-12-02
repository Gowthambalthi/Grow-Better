"""
scripts/backtest_577d_1230_and_v2a.py
-------------------------------------
577-day (2.5-year) Train vs OOS validation on local 1m data (data/ohlcv_1m_full)
comparing:
  1. 09:15-11:30 (EOD 15:15)
  2. 09:30-11:30 (EOD 15:00)
  3. 09:30-12:30 (EOD 15:00)
  4. 09:30-13:30 (EOD 15:00)
  5. V1_OF (09:30-12:30, EOD 15:00, Prev1>0 & -42<=1mDelta<=0)
  6. V2A_5mConfirm (V1_OF + next 5m bearish confirmation)
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from backtest_scalping_5m_100stocks import MIS_COST, CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats


def calc_1m_of(bv_arr, sv_arr, s_idx, e_idx):
    bv = float(bv_arr[s_idx:e_idx].sum())
    sv = float(sv_arr[s_idx:e_idx].sum())
    tv = bv + sv
    return ((bv - sv) / tv * 100.0) if tv > 0 else 0.0


def sim_trade_15m(opens, highs, lows, closes, times, idx, ep, sl, tgt, eod_t):
    n = len(closes)
    ex_p = closes[-1]
    for k in range(idx + 1, n):
        if times[k] > eod_t:
            ex_p = closes[k - 1]
            break
        if highs[k] >= sl:
            ex_p = sl
            break
        if lows[k] <= tgt:
            ex_p = tgt
            break
    else:
        ex_p = closes[-1]
    raw = (ep - ex_p) / ep
    net = raw - MIS_COST
    risk_pct = (sl - ep) / ep
    return {
        "net_pnl": net * CAP_PER_TRADE,
        "r": net / risk_pct if risk_pct > 0 else 0.0,
    }


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing 577d 1m data across {len(syms)} NSE stocks...")

    buckets = {
        "1_Old_0915_1130_EOD1515": [],
        "2_Clean_0930_1130_EOD1500": [],
        "3_Clean_0930_1230_EOD1500": [],
        "4_Clean_0930_1330_EOD1500": [],
        "5_V1_OF_0930_1230_EOD1500": [],
        "6_V2A_5m_0930_1230_EOD1500": [],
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
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(r["pdh"]) for idx, r in daily.iterrows() if math.isfinite(r["pdh"])}

        # Precompute 1m buy/sell volume series and resample to 15m & 5m
        df1["bvol"] = np.where(df1["close"] >= df1["open"], df1["volume"], 0.0)
        df1["svol"] = np.where(df1["close"] < df1["open"], df1["volume"], 0.0)

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last",
            "volume": "sum", "bvol": "sum", "svol": "sum"
        }).dropna(subset=["open", "close"])

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        df5_map = {ts: (float(r["open"]), float(r["close"])) for ts, r in df5.iterrows()}

        pc = df15["close"].shift(1)
        tr = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc).abs(), (df15["low"] - pc).abs()))
        df15["atr14"] = tr.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        tot_v = df15["bvol"] + df15["svol"]
        df15["delta1m"] = np.where(tot_v > 0, (df15["bvol"] - df15["svol"]) / tot_v * 100.0, 0.0)
        df15["prev_delta1m"] = df15["delta1m"].shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        td15 = pd.to_timedelta(15, unit="m")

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
            atrs = g["atr14"].to_numpy(dtype=float)
            v20s = g["vol20"].to_numpy(dtype=float)
            d1ms = g["delta1m"].to_numpy(dtype=float)
            pd1ms = g["prev_delta1m"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            tss = g.index

            done = {k: False for k in buckets}
            for i in range(len(g) - 1):
                t_str = times[i]
                if t_str < "09:15" or t_str > "13:30":
                    continue
                atr = atrs[i]
                v20 = v20s[i]
                if not (math.isfinite(atr) and atr > 0 and math.isfinite(v20) and v20 > 0):
                    continue
                vr = vols[i] / v20
                rng = highs[i] - lows[i]
                if vr < req_vr or rng <= 0:
                    continue
                hi_wick = (highs[i] - max(opens[i], closes[i])) / rng
                if highs[i] > pdh and closes[i] < pdh and hi_wick >= 0.50:
                    ep = opens[i + 1]
                    if ep <= 0:
                        continue
                    sl = highs[i] + 0.5 * atr
                    rp = (sl - ep) / ep
                    if not (0.003 <= rp <= 0.025):
                        continue
                    tgt = ep - 2.0 * (sl - ep)

                    if not done["1_Old_0915_1130_EOD1515"] and t_str <= "11:30":
                        tr_r = sim_trade_15m(opens, highs, lows, closes, times, i, ep, sl, tgt, "15:15")
                        tr_r["date"] = d_str
                        buckets["1_Old_0915_1130_EOD1515"].append(tr_r)
                        done["1_Old_0915_1130_EOD1515"] = True

                    if t_str >= "09:30":
                        if not done["2_Clean_0930_1130_EOD1500"] and t_str <= "11:30":
                            tr_r = sim_trade_15m(opens, highs, lows, closes, times, i, ep, sl, tgt, "15:00")
                            tr_r["date"] = d_str
                            buckets["2_Clean_0930_1130_EOD1500"].append(tr_r)
                            done["2_Clean_0930_1130_EOD1500"] = True

                        if not done["3_Clean_0930_1230_EOD1500"] and t_str <= "12:30":
                            tr_r = sim_trade_15m(opens, highs, lows, closes, times, i, ep, sl, tgt, "15:00")
                            tr_r["date"] = d_str
                            buckets["3_Clean_0930_1230_EOD1500"].append(tr_r)
                            done["3_Clean_0930_1230_EOD1500"] = True

                        if not done["4_Clean_0930_1330_EOD1500"] and t_str <= "13:30":
                            tr_r = sim_trade_15m(opens, highs, lows, closes, times, i, ep, sl, tgt, "15:00")
                            tr_r["date"] = d_str
                            buckets["4_Clean_0930_1330_EOD1500"].append(tr_r)
                            done["4_Clean_0930_1330_EOD1500"] = True

                        # V1_OF & V2A_5m over 09:30-12:30
                        if t_str <= "12:30" and math.isfinite(pd1ms[i]) and pd1ms[i] > 0 and -42.0 <= d1ms[i] <= 0.0:
                            if not done["5_V1_OF_0930_1230_EOD1500"]:
                                tr_r = sim_trade_15m(opens, highs, lows, closes, times, i, ep, sl, tgt, "15:00")
                                tr_r["date"] = d_str
                                buckets["5_V1_OF_0930_1230_EOD1500"].append(tr_r)
                                done["5_V1_OF_0930_1230_EOD1500"] = True
                            if not done["6_V2A_5m_0930_1230_EOD1500"]:
                                n5 = df5_map.get(tss[i] + td15)
                                if n5 is not None:
                                    o5, c5 = n5
                                    if c5 < o5 and c5 < closes[i] and sl > c5:
                                        tgt5 = c5 - 2.0 * (sl - c5)
                                        tr_r = sim_trade_15m(opens, highs, lows, closes, times, i, c5, sl, tgt5, "15:00")
                                        tr_r["date"] = d_str
                                        buckets["6_V2A_5m_0930_1230_EOD1500"].append(tr_r)
                                        done["6_V2A_5m_0930_1230_EOD1500"] = True

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        s_tr = calc_stats(trn, trn_days, "TRAIN")
        s_os = calc_stats(oos, oos_days, "OOS")
        s_al = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={s_tr['trades']:<5} ({s_tr['calls_per_day']:>5}/day) | WR={s_tr['wr']:>5.2f}% | PF={s_tr['pf']:>4.2f} | Net=₹{s_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={s_os['trades']:<5} ({s_os['calls_per_day']:>5}/day) | WR={s_os['wr']:>5.2f}% | PF={s_os['pf']:>4.2f} | Net=₹{s_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={s_al['trades']:<5} ({s_al['calls_per_day']:>5}/day) | WR={s_al['wr']:>5.2f}% {s_al['wr_ci']} | PF={s_al['pf']:>4.2f} | Net=₹{s_al['total_pnl']:>+10,.0f} | DD=₹{s_al['max_dd']:>,.0f}")


if __name__ == "__main__":
    main()
