"""
scripts/backtest_long_nday_low_995.py
-------------------------------------
Large-sample (n >= 300+) FULL-UNIVERSE (995 liquid NSE stocks | ~577d) test
of N-Day Low Morning Sweep LONG reversals to verify whether
L3_20D_Low_Morn_W70_RV1.5 (PF 1.72 on n=50 F&O) holds up at scale or
collapses under small-sample reversion.

Tests:
  - 10D, 15D, 20D, 30D Low Morning (09:30-11:30), Wick>=70%, RVOL>=1.5x
  - 15D & 20D Low Morning, Wick>=60%, RVOL>=1.5x (higher n)
  - 20D Low Morning, Wick>=70%, RVOL>=1.0x (no RVOL gate)
  - 20D Low All-Day (09:30-14:00), Wick>=70%, RVOL>=1.5x
  - Deep Flush >=2% -> VWAP Reclaim (Morning, RVOL>=1.5x)

Train (<2025-10-01) vs OOS (>=2025-10-01), 95% Wilson CI, 95% E(R) CI,
Top-5-winners-removed PF (noT5), realistic NSE MIS_COST = 0.0006.
"""

import json
import math
import sys
import time
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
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


def process_symbol(args):
    sym, path_str = args
    p = Path(path_str)
    local_buckets = defaultdict(list)
    local_dates = set()
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
        if len(raw) < 10000:
            return local_buckets, local_dates
        df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
        df1["dt"] = pd.to_datetime(df1["ts"])
        df1 = df1.set_index("dt").sort_index()
    except Exception:
        return local_buckets, local_dates

    daily = df1.resample("1D").agg({"low": "min"}).dropna()
    daily["l10"] = daily["low"].rolling(10).min().shift(1)
    daily["l15"] = daily["low"].rolling(15).min().shift(1)
    daily["l20"] = daily["low"].rolling(20).min().shift(1)
    daily["l30"] = daily["low"].rolling(30).min().shift(1)
    d_map = {}
    for idx, r in daily.iterrows():
        if math.isfinite(r["l10"]):
            d_map[idx.strftime("%Y-%m-%d")] = (
                float(r["l10"]),
                float(r["l15"]) if math.isfinite(r["l15"]) else 0.0,
                float(r["l20"]) if math.isfinite(r["l20"]) else 0.0,
                float(r["l30"]) if math.isfinite(r["l30"]) else 0.0,
            )

    df = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["vol20"] = df["volume"].rolling(20).mean().shift(1)
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")

    for d_str, g in df.groupby("date"):
        if d_str not in d_map or len(g) < 18:
            continue
        local_dates.add(d_str)
        l10, l15, l20, l30 = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        vols = g["volume"].to_numpy(dtype=float)
        vol20s = g["vol20"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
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
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        for i in range(1, n - 3):
            t = times[i]
            min_so_far = min(min_so_far, lows[i])
            if t < "09:30" or t > "14:00":
                continue
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            rng = max(highs[i] - lows[i], 1e-9)
            lo_w = (min(opens[i], closes[i]) - lows[i]) / rng
            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
            in_morn = (t <= "11:30")
            sl = lows[i] - 0.5 * atr
            ep = closes[i]

            if in_morn:
                for tag, lvl in (("10D", l10), ("15D", l15), ("20D", l20), ("30D", l30)):
                    if lvl > 0 and lows[i] < lvl and closes[i] > lvl:
                        if lo_w >= 0.70 and vr >= 1.5:
                            _sim(f"{tag}_Low_Morn_W70_RV1.5", i + 1, ep, sl)
                        if tag in ("15D", "20D") and lo_w >= 0.60 and vr >= 1.5:
                            _sim(f"{tag}_Low_Morn_W60_RV1.5", i + 1, ep, sl)
                        if tag == "20D" and lo_w >= 0.70:
                            _sim("20D_Low_Morn_W70_NoRV", i + 1, ep, sl)

                # Deep Flush >=2% -> VWAP Reclaim
                if day_open > 0 and (min_so_far - day_open) / day_open <= -0.020:
                    if closes[i] > vwap[i] and closes[i - 1] <= vwap[i - 1] and vr >= 1.5:
                        sl_v = max(min_so_far, closes[i] - 1.5 * atr) - 0.2 * atr
                        _sim("DeepFlush2_VWAP_Reclaim_L", i + 1, ep, sl_v)

            if l20 > 0 and lows[i] < l20 and closes[i] > l20 and lo_w >= 0.70 and vr >= 1.5:
                _sim("20D_Low_AllDay_W70_RV1.5", i + 1, ep, sl)

    return dict(local_buckets), local_dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing N-Day Low LONG reversals at scale across {len(tasks)} NSE stocks...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    with ProcessPoolExecutor(max_workers=2) as ex:
        for idx, (lb, ld) in enumerate(ex.map(process_symbol, tasks, chunksize=4), 1):
            for k, v in lb.items():
                buckets[k].extend(v)
            all_dates.update(ld)
            if idx % 100 == 0 or idx == len(tasks):
                print(f"  ...{idx}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "10D_Low_Morn_W70_RV1.5",
        "15D_Low_Morn_W70_RV1.5",
        "20D_Low_Morn_W70_RV1.5",
        "30D_Low_Morn_W70_RV1.5",
        "15D_Low_Morn_W60_RV1.5",
        "20D_Low_Morn_W60_RV1.5",
        "20D_Low_Morn_W70_NoRV",
        "20D_Low_AllDay_W70_RV1.5",
        "DeepFlush2_VWAP_Reclaim_L",
    ]
    print(f"\n=== N-DAY LOW LONG REVERSALS | FULL NSE ({len(tasks)} stocks | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
    print(f"{'Strategy':<28} | {'n (/d)':>12} | {'WR [95% CI]':>19} | {'PF':>5} | {'noT5':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>12}")
    print("-" * 138)
    out_rows = []
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<28} |     0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        not5 = pf_drop_top5(trs)
        print(
            f"{k:<28} | {sa['trades']:5d} ({sa['calls_per_day']:5.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | {not5:5.2f} | "
            f"{er:+6.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | ₹{sa['total_pnl']:>11,.0f}"
        )
        out_rows.append({
            "strategy": k, "trades": sa["trades"], "calls_per_day": sa["calls_per_day"],
            "wr": sa["wr"], "wr_ci": [round(wl, 2), round(wh, 2)],
            "pf": sa["pf"], "no_top5_pf": round(not5, 3),
            "exp_r": round(er, 4), "exp_r_ci": [round(el, 4), round(eh, 4)],
            "train_pf": st["pf"], "oos_pf": so["pf"], "net_pnl": sa["total_pnl"],
        })

    Path("data/backtest_long_nday_low_995.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_long_nday_low_995.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
