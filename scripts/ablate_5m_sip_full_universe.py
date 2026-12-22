"""
scripts/ablate_5m_sip_full_universe.py
--------------------------------------
Tests 5m Stocks-in-Play Real Breakout across ALL 995 liquid NSE stocks (577 days)
to get higher call frequency (~1.5 - 3.0 calls/day) while keeping WR >= 50% & PF >= 1.30.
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
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing 5m Stocks-in-Play Real Breakout across {len(syms)} NSE stocks...")

    buckets = {
        "A_All995_LONG_Gap1to5_RVOL2.5_0945": [],
        "B_All995_LONG_Gap0.5to6_RVOL2.0_1000": [],
        "C_All995_LONG_Gap0.8to6_RVOL2.5_1000": [],
        "D_All995_BOTH_Gap1to5_RVOL2.5_1000": [],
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
            if d_str not in pc_map or len(g) < 40:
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
            orb5_hi, orb5_lo = highs[0], lows[0]
            gap_pct = (opens[0] - prev_close) / prev_close

            tp = (highs + lows + closes) / 3.0
            cum_pv = np.cumsum(tp * vols)
            cum_v = np.cumsum(vols)

            taken = set()
            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:20" or t > "10:00":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 2.0:
                    continue
                rng = highs[i] - lows[i]
                if rng <= 0:
                    continue
                hi_w = (highs[i] - max(opens[i], closes[i])) / rng
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
                body_r = abs(closes[i] - opens[i]) / rng
                vwap = cum_pv[i] / cum_v[i] if cum_v[i] > 0 else closes[i]

                is_long_bar = (closes[i] > opens[i] and body_r >= 0.50 and hi_w <= 0.25 and deltas[i] >= 10.0 and closes[i] > vwap and opens[i] <= orb5_hi and closes[i] > orb5_hi)
                is_short_bar = (closes[i] < opens[i] and body_r >= 0.50 and lo_w <= 0.25 and deltas[i] <= -10.0 and closes[i] < vwap and opens[i] >= orb5_lo and closes[i] < orb5_lo)

                if not is_long_bar and not is_short_bar:
                    continue

                ep = opens[i + 1]

                def _try(bname, side):
                    if bname in taken:
                        return
                    sl = (lows[i] - 0.5 * (atr / 3.0)) if side == "LONG" else (highs[i] + 0.5 * (atr / 3.0))
                    rp = abs(ep - sl) / ep
                    if not (0.003 <= rp <= 0.025):
                        return
                    tgt = (ep + max(1.5 * abs(ep - sl), ep * 0.006)) if side == "LONG" else (ep - max(1.5 * abs(ep - sl), ep * 0.006))
                    ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, i + 1, side, ep, sl, tgt, rp)
                    buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                    taken.add(bname)

                if is_long_bar:
                    if t <= "09:45" and 0.010 <= gap_pct <= 0.050 and vr >= 2.5:
                        _try("A_All995_LONG_Gap1to5_RVOL2.5_0945", "LONG")
                    if 0.005 <= gap_pct <= 0.060 and vr >= 2.0:
                        _try("B_All995_LONG_Gap0.5to6_RVOL2.0_1000", "LONG")
                    if 0.008 <= gap_pct <= 0.060 and vr >= 2.5:
                        _try("C_All995_LONG_Gap0.8to6_RVOL2.5_1000", "LONG")
                    if 0.010 <= gap_pct <= 0.050 and vr >= 2.5:
                        _try("D_All995_BOTH_Gap1to5_RVOL2.5_1000", "LONG")
                if is_short_bar and -0.050 <= gap_pct <= -0.010 and vr >= 2.5:
                    _try("D_All995_BOTH_Gap1to5_RVOL2.5_1000", "SHORT")

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total Days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} ({st_tr['calls_per_day']:>4}/d) | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} ({st_os['calls_per_day']:>4}/d) | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} ({st_all['calls_per_day']:>4}/d) | WR={st_all['wr']:>5.1f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
