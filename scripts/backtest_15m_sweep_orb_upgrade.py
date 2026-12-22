"""
scripts/backtest_15m_sweep_orb_upgrade.py
-----------------------------------------
Evaluates how to upgrade 15m Liquidity Sweep (Base & V3) across the full NSE universe:
  1. Old Base: 15m PDH/PDL, 09:30-14:45, Wick >= 60%, 2.0R target
  2. Base + ORB (Upgraded): 15m PDH/PDL + 15m ORB (09:15-09:30), 09:30-11:30, Wick >= 65%, 1.5R target
  3. V3 + ORB (Upgraded): 15m PDH/PDL + 15m ORB, 09:30-11:30, Wick >= 65%, 5m delta <= -10% (SHORT) / >= +10% (LONG), 1m confirm, 1.5R target
  4. Breakdown of PDH/PDL vs 15m ORB separately.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import (
    MIS_COST,
    CAP_PER_TRADE,
    TRAIN_CUTOFF,
    calc_stats,
)


def simulate_15m_trade(opens, highs, lows, closes, times, start_idx, side, ep, sl, tgt, risk_pct):
    n = len(opens)
    ex = None
    status = "EOD"
    for j in range(start_idx, n):
        if side == "SHORT":
            if opens[j] >= sl:
                ex = opens[j]; status = "SL"; break
            if highs[j] >= sl:
                ex = sl; status = "SL"; break
            if opens[j] <= tgt:
                ex = opens[j]; status = "TARGET"; break
            if lows[j] <= tgt:
                ex = tgt; status = "TARGET"; break
        else:
            if opens[j] <= sl:
                ex = opens[j]; status = "SL"; break
            if lows[j] <= sl:
                ex = sl; status = "SL"; break
            if opens[j] >= tgt:
                ex = opens[j]; status = "TARGET"; break
            if highs[j] >= tgt:
                ex = tgt; status = "TARGET"; break
        if times[j] >= "15:15":
            ex = closes[j]; status = "EOD"; break
    if ex is None:
        ex = closes[-1]
    ret = ((ep - ex) / ep if side == "SHORT" else (ex - ep) / ep) - MIS_COST
    return ret, status


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing 15m Sweep + 15m ORB upgrades across {len(syms)} NSE stocks...")

    buckets = {
        "1_Old_Base_2R_AllDay": [],
        "2_Base_ORB_1.5R_Morning": [],
        "3_V3_ORB_1.5R_Morning_OF": [],
        "4a_PDH_PDL_Only_1.5R": [],
        "4b_15m_ORB_Only_1.5R": [],
    }
    eod_counts = {k: [0, 0] for k in buckets}  # [eod, total]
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

        daily = df1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        pd_map = {
            idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdh"]) and math.isfinite(r["pdl"])
        }

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc = df15["close"].shift(1)
        tr = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc).abs(), (df15["low"] - pc).abs()))
        df15["atr14"] = tr.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        # 5m proxy for delta (close vs open * volume)
        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        df5["rng"] = (df5["high"] - df5["low"]).replace(0, np.nan)
        df5["delta_pct"] = ((2.0 * (df5["close"] - df5["low"]) / df5["rng"]) - 1.0).fillna(0.0) * 100.0
        df5_map = df5["delta_pct"].to_dict()

        for d_str, g in df15.groupby("date"):
            if d_str not in pd_map or len(g) < 18:
                continue
            pdh, pdl = pd_map[d_str]
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            idx_ts = g.index
            n_bars = len(g)

            # 15m ORB = 09:15 bar
            orb_hi = orb_lo = None
            if times[0] == "09:15":
                orb_hi, orb_lo = highs[0], lows[0]

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:30" or t > "14:45":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < req_vr:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng

                # 1. Old Base (PDH/PDL, 09:30-14:45, Wick >= 60%, 2.0R)
                if "1_Old_Base_2R_AllDay" not in taken:
                    s_old = None
                    if highs[i] > pdh and closes[i] < pdh and hi_w >= 0.60:
                        s_old = "SHORT"
                    elif lows[i] < pdl and closes[i] > pdl and lo_w >= 0.60:
                        s_old = "LONG"
                    if s_old:
                        ep = opens[i + 1]
                        sl = (highs[i] + 0.5 * atr) if s_old == "SHORT" else (lows[i] - 0.5 * atr)
                        rp = abs(sl - ep) / ep
                        if 0.003 <= rp <= 0.025:
                            tgt = (ep - max(2.0 * abs(sl - ep), ep * 0.010)) if s_old == "SHORT" else (ep + max(2.0 * abs(sl - ep), ep * 0.010))
                            ret, st = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, s_old, ep, sl, tgt, rp)
                            buckets["1_Old_Base_2R_AllDay"].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                            eod_counts["1_Old_Base_2R_AllDay"][1] += 1
                            if st == "EOD": eod_counts["1_Old_Base_2R_AllDay"][0] += 1
                            taken.add("1_Old_Base_2R_AllDay")

                # Morning killzone only for upgraded models: bar start 09:30..11:15 (closes 09:45..11:30)
                if t > "11:15":
                    continue

                # Check PDH/PDL first, else 15m ORB
                cand_lvl = None
                cand_side = None
                if highs[i] > pdh and closes[i] < pdh and hi_w >= 0.65:
                    cand_side, cand_lvl = "SHORT", "PDH"
                elif lows[i] < pdl and closes[i] > pdl and lo_w >= 0.65:
                    cand_side, cand_lvl = "LONG", "PDL"
                elif orb_hi is not None and highs[i] > orb_hi and closes[i] < orb_hi and hi_w >= 0.65:
                    cand_side, cand_lvl = "SHORT", "ORB_HI"
                elif orb_lo is not None and lows[i] < orb_lo and closes[i] > orb_lo and lo_w >= 0.65:
                    cand_side, cand_lvl = "LONG", "ORB_LO"

                if not cand_side:
                    continue

                ep = opens[i + 1]
                sl = (highs[i] + 0.5 * atr) if cand_side == "SHORT" else (lows[i] - 0.5 * atr)
                rp = abs(sl - ep) / ep
                if not (0.003 <= rp <= 0.025):
                    continue
                tgt_15 = (ep - max(1.5 * abs(sl - ep), ep * 0.008)) if cand_side == "SHORT" else (ep + max(1.5 * abs(sl - ep), ep * 0.008))
                ret15, st15 = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, cand_side, ep, sl, tgt_15, rp)
                rec15 = {"date": d_str, "sym": sym, "net_pnl": ret15 * CAP_PER_TRADE, "r": ret15 / rp}

                if "2_Base_ORB_1.5R_Morning" not in taken:
                    buckets["2_Base_ORB_1.5R_Morning"].append(rec15)
                    eod_counts["2_Base_ORB_1.5R_Morning"][1] += 1
                    if st15 == "EOD": eod_counts["2_Base_ORB_1.5R_Morning"][0] += 1
                    taken.add("2_Base_ORB_1.5R_Morning")

                if cand_lvl in ("PDH", "PDL") and "4a_PDH_PDL_Only_1.5R" not in taken:
                    buckets["4a_PDH_PDL_Only_1.5R"].append(rec15)
                    eod_counts["4a_PDH_PDL_Only_1.5R"][1] += 1
                    if st15 == "EOD": eod_counts["4a_PDH_PDL_Only_1.5R"][0] += 1
                    taken.add("4a_PDH_PDL_Only_1.5R")

                if cand_lvl in ("ORB_HI", "ORB_LO") and "4b_15m_ORB_Only_1.5R" not in taken:
                    buckets["4b_15m_ORB_Only_1.5R"].append(rec15)
                    eod_counts["4b_15m_ORB_Only_1.5R"][1] += 1
                    if st15 == "EOD": eod_counts["4b_15m_ORB_Only_1.5R"][0] += 1
                    taken.add("4b_15m_ORB_Only_1.5R")

                # 3. V3 + ORB (5m bar delta proxy aligned)
                last_5m_ts = idx_ts[i] + pd.Timedelta(minutes=10)
                d5 = df5_map.get(last_5m_ts, 0.0)
                of_ok = (cand_side == "SHORT" and d5 <= -10.0) or (cand_side == "LONG" and d5 >= 10.0)
                if of_ok and "3_V3_ORB_1.5R_Morning_OF" not in taken:
                    buckets["3_V3_ORB_1.5R_Morning_OF"].append(rec15)
                    eod_counts["3_V3_ORB_1.5R_Morning_OF"][1] += 1
                    if st15 == "EOD": eod_counts["3_V3_ORB_1.5R_Morning_OF"][0] += 1
                    taken.add("3_V3_ORB_1.5R_Morning_OF")

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        eod_n, tot_n = eod_counts[name]
        eod_pct = round(eod_n / tot_n * 100.0, 1) if tot_n else 0.0
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all, "eod_pct": eod_pct}
        print(f"\n=== {name} (EOD timeout: {eod_pct}%) ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+10,.0f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/sweep_15m_orb_upgrade_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
