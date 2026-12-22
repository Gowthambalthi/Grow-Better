"""
scripts/ablate_5_ssrn_intraday_strategies.py
-------------------------------------------
575-day backtest on 205 F&O stocks testing all 5 SSRN intraday strategies:
  1. SSRN VWAP Mean Reversion (Chordia/Subrahmanyam)
  2. SSRN Tug-of-War Gap Reversal (Lou/Polk/Skouras)
  3. SSRN VWAP Trend Pullback (Institutional VWAP Execution)
  4. SSRN First-30m Intraday Momentum (Gao/Han/Li/Zhou)
  5. SSRN Gap + 5m ORB Stocks in Play (Zarattini/Aziz/Barbon)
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
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = sorted([s for s in fno_set if (d1m / f"{s}.json").exists()])
    print(f"Backtesting 5 SSRN Intraday Strategies across {len(syms)} F&O stocks...")

    buckets = {
        "1_SSRN_VWAP_MeanReversion": [],
        "2_SSRN_TugOfWar_GapReversal": [],
        "3_SSRN_VWAP_TrendPullback": [],
        "4_SSRN_First30m_Momentum": [],
        "5_SSRN_Gap_5mORB_StocksInPlay": [],
    }
    all_dates = set()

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

        daily = df1.resample("1D").agg({"close": "last"}).dropna()
        daily["pc"] = daily["close"].shift(1)
        pc_map = {idx.strftime("%Y-%m-%d"): float(r["pc"]) for idx, r in daily.iterrows() if math.isfinite(r["pc"]) and r["pc"] > 0}

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
        df15["atr14"] = tr15.rolling(14).mean()
        atr15_map = df15["atr14"].to_dict()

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
            if d_str not in pc_map or len(g) < 55:
                continue
            prev_close = pc_map[d_str]
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr15"].to_numpy(dtype=float)
            deltas = g["delta_pct"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)
            if times[0] != "09:15":
                continue
            day_open = opens[0]
            orb5_hi = highs[0]
            gap_pct = (day_open - prev_close) / prev_close

            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)

            # First 30m stats (bars 0..5 -> 09:15..09:40)
            m30_ret = (closes[5] - day_open) / day_open if n_bars > 6 and day_open > 0 else 0.0
            m30_vr = float(np.mean(vols[:6])) / max(float(np.nanmedian(vol20s[:6])), 1.0) if np.any(np.isfinite(vol20s[:6])) else 0.0

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                vwap = cum_pv[i] / cum_v[i] if cum_v[i] > 0 else closes[i]
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
                body_r = abs(closes[i] - opens[i]) / rng
                ep = opens[i + 1]

                def _book(bname, side, sl, tgt):
                    if bname in taken:
                        return
                    rp = abs(ep - sl) / ep
                    if not (0.003 <= rp <= 0.025):
                        return
                    if (side == "LONG" and (sl >= ep or tgt <= ep)) or (side == "SHORT" and (sl <= ep or tgt >= ep)):
                        return
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                # 1. SSRN VWAP Mean Reversion (09:30-11:30 or 13:30-14:45, >=1.5% from VWAP, RVOL>=1.5x, rejection + OF)
                if "1_SSRN_VWAP_MeanReversion" not in taken and (("09:30" <= t <= "11:30") or ("13:30" <= t <= "14:45")) and vr >= 1.5 and vwap > 0:
                    vw_dist = (closes[i] - vwap) / vwap
                    if vw_dist >= 0.015 and (hi_w >= 0.45 or closes[i] < opens[i]) and deltas[i] <= -10.0:
                        sl = highs[i] + 0.5 * (atr / 3.0)
                        _book("1_SSRN_VWAP_MeanReversion", "SHORT", sl, vwap)
                    elif vw_dist <= -0.015 and (lo_w >= 0.45 or closes[i] > opens[i]) and deltas[i] >= 10.0:
                        sl = lows[i] - 0.5 * (atr / 3.0)
                        _book("1_SSRN_VWAP_MeanReversion", "LONG", sl, vwap)

                # 2. SSRN Tug-of-War Gap Reversal (Gap +-1.5%..5.0%, 09:20-10:15, fades back across day_open)
                if "2_SSRN_TugOfWar_GapReversal" not in taken and "09:20" <= t <= "10:15" and vr >= 1.5:
                    if 0.015 <= gap_pct <= 0.050 and opens[i] >= day_open and closes[i] < day_open and deltas[i] <= -10.0:
                        sl = highs[i] + 0.5 * (atr / 3.0)
                        _book("2_SSRN_TugOfWar_GapReversal", "SHORT", sl, ep - 1.5 * (sl - ep))
                    elif -0.050 <= gap_pct <= -0.015 and opens[i] <= day_open and closes[i] > day_open and deltas[i] >= 10.0:
                        sl = lows[i] - 0.5 * (atr / 3.0)
                        _book("2_SSRN_TugOfWar_GapReversal", "LONG", sl, ep + 1.5 * (ep - sl))

                # 3. SSRN VWAP Trend Pullback (09:30-14:15, trend >=1.0% from prev_close, touches VWAP & rejects)
                if "3_SSRN_VWAP_TrendPullback" not in taken and "09:30" <= t <= "14:15" and vr >= 1.2 and vwap > 0:
                    day_chg = (closes[i] - prev_close) / prev_close
                    if day_chg >= 0.010 and lows[i] <= vwap * 1.002 and closes[i] > vwap and closes[i] > opens[i] and deltas[i] >= 10.0:
                        sl = min(lows[i], vwap) - 0.5 * (atr / 3.0)
                        _book("3_SSRN_VWAP_TrendPullback", "LONG", sl, ep + 1.5 * (ep - sl))
                    elif day_chg <= -0.010 and highs[i] >= vwap * 0.998 and closes[i] < vwap and closes[i] < opens[i] and deltas[i] <= -10.0:
                        sl = max(highs[i], vwap) + 0.5 * (atr / 3.0)
                        _book("3_SSRN_VWAP_TrendPullback", "SHORT", sl, ep - 1.5 * (sl - ep))

                # 4. SSRN First-30m Momentum (Gao et al. at 13:45 in direction of 09:15-09:45 move)
                if "4_SSRN_First30m_Momentum" not in taken and t == "13:45" and m30_vr >= 1.5:
                    if m30_ret >= 0.012 and closes[i] > vwap:
                        sl = ep - 1.0 * atr
                        _book("4_SSRN_First30m_Momentum", "LONG", sl, ep + 1.5 * atr)
                    elif m30_ret <= -0.012 and closes[i] < vwap:
                        sl = ep + 1.0 * atr
                        _book("4_SSRN_First30m_Momentum", "SHORT", sl, ep - 1.5 * atr)

                # 5. SSRN Gap + 5m ORB Stocks in Play (09:20-09:45)
                if ("5_SSRN_Gap_5mORB_StocksInPlay" not in taken and "09:20" <= t <= "09:45"
                        and 0.010 <= gap_pct <= 0.050 and vr >= 2.5
                        and closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25
                        and deltas[i] >= 10.0 and closes[i] > vwap
                        and opens[i] <= orb5_hi and closes[i] > orb5_hi):
                    sl = lows[i] - 0.5 * (atr / 3.0)
                    _book("5_SSRN_Gap_5mORB_StocksInPlay", "LONG", sl, ep + max(1.5 * (ep - sl), ep * 0.006))

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"F&O Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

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

    Path("data/ablate_5_ssrn_intraday_strategies.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
