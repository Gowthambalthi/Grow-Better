"""
scripts/backtest_effective_long_reversals.py
--------------------------------------------
Why naive LONG PDL sweeps lose (PF 0.68) vs how to make LONG reversals
genuinely profitable on NSE (205 F&O stocks | ~577d, Train vs OOS):

  L0. BASELINE: Naive PDL sweep (wick>=70%, close>PDL)
  L1. PDL Sweep + 2nd-bar High Break Confirmation + RVOL>=1.5x
  L2. PDL Sweep + Uptrend Filter (Prior Day GREEN & PDC > Daily EMA50)
  L3. 20D Low Sweep (Morning 09:30-11:30, wick>=70%, RVOL>=1.5x) [All & Uptrend]
  L4. PDL Delta-Flip LONG (prev15mD <= -20% -> 5mD >= +15%) + wick>=60%
  L5. Deep Flush VWAP Reclaim (drops >=2.0% below open, then closes > VWAP on RVOL>=1.5x)

Train (<2025-10-01) vs OOS (>=2025-10-01), 95% Wilson CI, 95% E(R) CI,
Top-5-winners-removed PF (noT5), realistic NSE MIS_COST = 0.0006.
"""

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import CAP_PER_TRADE, TRAIN_CUTOFF, calc_stats
from backtest_15m_sweep_orb_upgrade import simulate_15m_trade


def wilson_ci(wins, n, z=1.96):
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, (center - half) * 100.0), min(100.0, (center + half) * 100.0)


def exp_r_ci(rs, z=1.96):
    n = len(rs)
    if n <= 1:
        m = rs[0] if n == 1 else 0.0
        return m, m, m
    arr = np.asarray(rs, dtype=float)
    m = float(np.mean(arr))
    se = float(np.std(arr, ddof=1) / math.sqrt(n))
    return m, m - z * se, m + z * se


def pf_drop_top5(trs):
    pnls = sorted((t["net_pnl"] for t in trs), reverse=True)
    if len(pnls) <= 10:
        return 0.0
    trimmed = pnls[5:]
    gw = sum(x for x in trimmed if x > 0)
    gl = abs(sum(x for x in trimmed if x < 0))
    return (gw / gl) if gl > 0 else 0.0


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Testing effective LONG reversal architectures across {len(syms)} F&O stocks...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...{idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)", flush=True)
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        daily = df1.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
        daily["pdl"] = daily["low"].shift(1)
        daily["l20"] = daily["low"].rolling(20).min().shift(1)
        daily["pdc"] = daily["close"].shift(1)
        daily["pdo"] = daily["open"].shift(1)
        daily["ema50"] = daily["close"].ewm(span=50, adjust=False).mean().shift(1)
        d_map = {}
        for idx, r in daily.iterrows():
            if math.isfinite(r["pdl"]) and math.isfinite(r["ema50"]):
                d_map[idx.strftime("%Y-%m-%d")] = (
                    float(r["pdl"]),
                    float(r["l20"]) if math.isfinite(r["l20"]) else 0.0,
                    float(r["pdc"]),
                    float(r["pdo"]),
                    float(r["ema50"]),
                )

        df = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc = df["close"].shift(1)
        tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
        df["atr14"] = tr.rolling(14).mean()
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
        rng_d = (df["high"] - df["low"]).replace(0, np.nan)
        df["delta"] = (((2.0 * (df["close"] - df["low"]) / rng_d) - 1.0).fillna(0.0) * 100.0)
        df["date"] = df.index.strftime("%Y-%m-%d")
        df["time"] = df.index.strftime("%H:%M")

        for d_str, g in df.groupby("date"):
            if d_str not in d_map or len(g) < 18:
                continue
            all_dates.add(d_str)
            pdl, l20, pdc, pdo, ema50 = d_map[d_str]
            uptrend = (pdc > ema50)
            prior_green = (pdc > pdo)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            deltas = g["delta"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n = len(opens)
            taken = set()

            typ = (highs + lows + closes) / 3.0
            vwap = np.cumsum(typ * vols) / np.maximum(np.cumsum(vols), 1.0)
            day_open = opens[0]
            min_so_far = day_open

            def _sim(bname, start_j, ep, sl, rm=2.0):
                if bname in taken or start_j >= n:
                    return
                rp = (ep - sl) / ep
                if not (0.0025 <= rp <= 0.035):
                    return
                tgt = ep + max(rm * (ep - sl), ep * 0.008)
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, "LONG", ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            for i in range(1, n - 3):
                t = times[i]
                min_so_far = min(min_so_far, lows[i])
                if t < "09:30" or t > "13:30":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                rng = max(highs[i] - lows[i], 1e-9)
                lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                in_morn = (t <= "11:30")

                # L0: Naive PDL sweep
                if lows[i] < pdl and closes[i] > pdl and lo_w >= 0.70:
                    ep = closes[i]
                    sl = lows[i] - 0.5 * atr
                    _sim("L0_BASE_PDL_Naive_W70", i + 1, ep, sl)

                    # L2: Uptrend + Prior Day Green
                    if uptrend and prior_green:
                        _sim("L2_PDL_W70_Uptrend_PGrn", i + 1, ep, sl)
                    if uptrend and vr >= 1.5 and in_morn:
                        _sim("L2b_PDL_W70_Up_RV1.5_Morn", i + 1, ep, sl)

                    # L1: Next-bar High break confirmation + RVOL>=1.5x
                    if vr >= 1.5 and i + 2 < n and highs[i + 1] > highs[i]:
                        ep_c = max(opens[i + 1], highs[i])
                        _sim("L1_PDL_W70_RV1.5_BreakHi", i + 2, ep_c, sl)

                # L4: PDL Delta-Flip LONG
                if lows[i] < pdl and closes[i] > pdl and lo_w >= 0.60 and vr >= 1.5 and in_morn:
                    if deltas[i - 1] <= -20.0 and deltas[i] >= 15.0:
                        _sim("L4_PDL_DeltaFlip_LONG", i + 1, closes[i], lows[i] - 0.5 * atr)

                # L3: 20D Low Sweep (Morning)
                if l20 > 0 and in_morn and lows[i] < l20 and closes[i] > l20 and lo_w >= 0.70 and vr >= 1.5:
                    sl20 = lows[i] - 0.5 * atr
                    _sim("L3_20D_Low_Morn_W70_RV1.5", i + 1, closes[i], sl20)
                    if uptrend:
                        _sim("L3b_20D_Low_Morn_Uptrend", i + 1, closes[i], sl20)

                # L5: Deep Flush (>=2% below open) -> VWAP Reclaim
                if in_morn and day_open > 0 and (min_so_far - day_open) / day_open <= -0.020:
                    if closes[i] > vwap[i] and closes[i - 1] <= vwap[i - 1] and vr >= 1.5:
                        sl_v = max(min_so_far, closes[i] - 1.5 * atr) - 0.2 * atr
                        _sim("L5_DeepFlush2_VWAP_Reclaim", i + 1, closes[i], sl_v)
                        if uptrend:
                            _sim("L5b_DeepFlush2_VWAP_Uptrend", i + 1, closes[i], sl_v)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "L0_BASE_PDL_Naive_W70",
        "L1_PDL_W70_RV1.5_BreakHi",
        "L2_PDL_W70_Uptrend_PGrn",
        "L2b_PDL_W70_Up_RV1.5_Morn",
        "L3_20D_Low_Morn_W70_RV1.5",
        "L3b_20D_Low_Morn_Uptrend",
        "L4_PDL_DeltaFlip_LONG",
        "L5_DeepFlush2_VWAP_Reclaim",
        "L5b_DeepFlush2_VWAP_Uptrend",
    ]
    print(f"\n=== EFFECTIVE LONG REVERSALS ({len(syms)} F&O | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
    print(f"{'Strategy':<30} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>11}")
    print("-" * 134)
    out_rows = []
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<30} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        not5 = pf_drop_top5(trs)
        print(
            f"{k:<30} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | {not5:5.2f} | "
            f"{er:+6.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | ₹{sa['total_pnl']:>10,.0f}"
        )
        out_rows.append({
            "strategy": k, "trades": sa["trades"], "calls_per_day": sa["calls_per_day"],
            "wr": sa["wr"], "wr_ci": [round(wl, 2), round(wh, 2)],
            "pf": sa["pf"], "no_top5_pf": round(not5, 3),
            "exp_r": round(er, 4), "exp_r_ci": [round(el, 4), round(eh, 4)],
            "train_pf": st["pf"], "oos_pf": so["pf"], "net_pnl": sa["total_pnl"],
        })

    Path("data/backtest_effective_long_reversals.json").write_text(json.dumps({
        "universe_size": len(syms),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_effective_long_reversals.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
