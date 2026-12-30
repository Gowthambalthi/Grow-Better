"""
scripts/backtest_ict_advanced_full_universe.py
----------------------------------------------
Strict, anti-overfit full-universe (995 liquid NSE stocks) backtest of
advanced ICT / institutional price-delivery levels (15m, Train vs OOS):

  1. NWOG (New Week Opening Gap: Fri close -> Mon open) — Mean-reversion fade & fill
  2. NDOG (New Day Opening Gap: Prev close -> Today open) — Fade / fill (gap 0.5%..3.0%)
  3. ORG / RTH Opening Range (09:15-09:30) — Fade back inside vs Breakout
  4. Quadrant (25%/50%/75%) & Octant (12.5%) of Prior Day Range — Rejection fade
  5. StdDev Levels (Mean +/- 2.0 sigma of opening/rolling 20-bar range) — Mean reversion
  6. First Presented FVG (very first 15m FVG after open) — Retest continuation
  7. ATM Method (Liquidity purge -> MSB -> Retest of broken swing)
  8. BSL / SSL Sweep (PDH / PDL / PWH / PWL sweep & close back inside, wick >= 60%)

Strict statistical rigor:
  - Train (< 2025-10-01) vs OOS (>= 2025-10-01)
  - 95% Wilson CI on Win Rate, 95% CI on Expectancy E(R)
  - Leave-top-5-winners-out PF (noT5)
  - Realistic NSE intraday friction (MIS_COST = 0.0006 inside simulate_15m_trade)
"""

import json
import math
import os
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

    # Daily context (PDH, PDL, PDC, Monday detection, Prior Week High/Low)
    daily = df1.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    daily["pdh"] = daily["high"].shift(1)
    daily["pdl"] = daily["low"].shift(1)
    daily["pdc"] = daily["close"].shift(1)
    daily["dow"] = daily.index.dayofweek  # 0=Mon

    # Prior Week High / Low (shifted 1 full week, zero lookahead)
    wk = df1.resample("W-FRI").agg({"high": "max", "low": "min"}).dropna().shift(1)
    wk_map = {idx.isocalendar()[:2]: (float(r["high"]), float(r["low"])) for idx, r in wk.iterrows() if math.isfinite(r["high"])}
    d_map = {}
    for idx, r in daily.iterrows():
        if not (math.isfinite(r["pdh"]) and math.isfinite(r["pdl"]) and math.isfinite(r["pdc"])):
            continue
        # Map Monday..Friday to previous Friday's week key
        iso_prev = (idx - pd.Timedelta(days=idx.dayofweek + 3)).isocalendar()[:2]
        pwh, pwl = wk_map.get(iso_prev, (0.0, 0.0))
        d_map[idx.strftime("%Y-%m-%d")] = (
            float(r["pdh"]), float(r["pdl"]), float(r["pdc"]), int(r["dow"]), pwh, pwl
        )

    df = df1.resample("15min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["sma20"] = df["close"].rolling(20).mean().shift(1)
    df["std20"] = df["close"].rolling(20).std().shift(1)
    df["date"] = df.index.strftime("%Y-%m-%d")
    df["time"] = df.index.strftime("%H:%M")

    for d_str, g in df.groupby("date"):
        if d_str not in d_map or len(g) < 18:
            continue
        local_dates.add(d_str)
        pdh, pdl, pdc, dow, pwh, pwl = d_map[d_str]
        opens = g["open"].to_numpy(dtype=float)
        highs = g["high"].to_numpy(dtype=float)
        lows = g["low"].to_numpy(dtype=float)
        closes = g["close"].to_numpy(dtype=float)
        atrs = g["atr14"].to_numpy(dtype=float)
        smas = g["sma20"].to_numpy(dtype=float)
        stds = g["std20"].to_numpy(dtype=float)
        times = g["time"].to_numpy()
        n = len(opens)
        taken = set()

        def _sim(bname, start_j, side, ep, sl, tgt):
            if bname in taken or start_j >= n:
                return
            rp = ((ep - sl) / ep) if side == "LONG" else ((sl - ep) / ep)
            if not (0.0025 <= rp <= 0.035):
                return
            ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, side, ep, sl, tgt, rp)
            local_buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
            taken.add(bname)

        day_open = opens[0]
        gap_pct = (day_open - pdc) / pdc if pdc > 0 else 0.0
        atr0 = atrs[0] if (math.isfinite(atrs[0]) and atrs[0] > 0) else (day_open * 0.006)

        # --- 1. NWOG (Monday only: Fri close -> Mon open) & 2. NDOG (Every day: Prev close -> Today open) ---
        if 0.005 <= abs(gap_pct) <= 0.030 and times[0] == "09:15":
            # Enter at 09:30 open (bar 1) fading back toward PDC (gap fill)
            if gap_pct > 0:
                sl = max(highs[0], day_open) + 0.5 * atr0
                tgt = pdc
                _sim("2_NDOG_GapUp_Fade_S", 1, "SHORT", closes[0], sl, tgt)
                if dow == 0:
                    _sim("1_NWOG_Mon_GapUp_Fade_S", 1, "SHORT", closes[0], sl, tgt)
            else:
                sl = min(lows[0], day_open) - 0.5 * atr0
                tgt = pdc
                _sim("2_NDOG_GapDn_Fade_L", 1, "LONG", closes[0], sl, tgt)
                if dow == 0:
                    _sim("1_NWOG_Mon_GapDn_Fade_L", 1, "LONG", closes[0], sl, tgt)

        # --- 3. ORG (Opening Range 09:15-09:30) ---
        org_hi, org_lo = float(highs[0]), float(lows[0])

        # --- 4. Quadrant (25/50/75%) & Octant (12.5%) of Prior Day Range ---
        pd_rng = pdh - pdl
        q25, q50, q75 = (pdl + 0.25 * pd_rng, pdl + 0.50 * pd_rng, pdl + 0.75 * pd_rng) if pd_rng > 0 else (0, 0, 0)
        o125, o875 = (pdl + 0.125 * pd_rng, pdl + 0.875 * pd_rng) if pd_rng > 0 else (0, 0)

        first_fvg_done = False

        for i in range(1, n - 3):
            t = times[i]
            atr = atrs[i]
            if not math.isfinite(atr) or atr <= 0:
                continue
            rng_b = max(highs[i] - lows[i], 1e-9)
            hi_w = (highs[i] - max(opens[i], closes[i])) / rng_b
            lo_w = (min(opens[i], closes[i]) - lows[i]) / rng_b

            # 3. ORG Breakout (09:30 - 11:00)
            if "09:30" <= t <= "11:00" and times[0] == "09:15":
                if closes[i] > org_hi and opens[i] <= org_hi:
                    sl = org_lo
                    _sim("3_ORG_Breakout_L", i + 1, "LONG", closes[i], sl, closes[i] + 2.0 * (closes[i] - sl))
                elif closes[i] < org_lo and opens[i] >= org_lo:
                    sl = org_hi
                    _sim("3_ORG_Breakout_S", i + 1, "SHORT", closes[i], sl, closes[i] - 2.0 * (sl - closes[i]))

            # 6. First Presented FVG (first 15m FVG formed between 09:45 and 11:00)
            if not first_fvg_done and i >= 2 and "09:45" <= t <= "11:00":
                if lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1] and (lows[i] - highs[i - 2]) >= 0.20 * atr:
                    first_fvg_done = True
                    f_lo, f_hi = float(highs[i - 2]), float(lows[i])
                    for j in range(i + 1, min(n - 1, i + 7)):
                        if lows[j] <= f_hi:
                            ep = max(min(opens[j], f_hi), f_lo)
                            sl = f_lo - 0.3 * atr
                            _sim("6_FirstPresented_FVG_L", j + 1, "LONG", ep, sl, ep + 2.0 * (ep - sl))
                            break
                elif highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1] and (lows[i - 2] - highs[i]) >= 0.20 * atr:
                    first_fvg_done = True
                    f_lo, f_hi = float(highs[i]), float(lows[i - 2])
                    for j in range(i + 1, min(n - 1, i + 7)):
                        if highs[j] >= f_lo:
                            ep = min(max(opens[j], f_lo), f_hi)
                            sl = f_hi + 0.3 * atr
                            _sim("6_FirstPresented_FVG_S", j + 1, "SHORT", ep, sl, ep - 2.0 * (sl - ep))
                            break

            if not ("09:30" <= t <= "14:00"):
                continue

            # 4. Quadrants (75% res / 25% sup / 50% EQ) & Octants (87.5% / 12.5%)
            if pd_rng > 0:
                if highs[i] > q75 and closes[i] < q75 and hi_w >= 0.55:
                    sl = highs[i] + 0.3 * atr
                    _sim("4_Quadrant_Q75_Fade_S", i + 1, "SHORT", closes[i], sl, closes[i] - 2.0 * (sl - closes[i]))
                if lows[i] < q25 and closes[i] > q25 and lo_w >= 0.55:
                    sl = lows[i] - 0.3 * atr
                    _sim("4_Quadrant_Q25_Fade_L", i + 1, "LONG", closes[i], sl, closes[i] + 2.0 * (closes[i] - sl))
                if highs[i] > o875 and closes[i] < o875 and hi_w >= 0.55:
                    sl = highs[i] + 0.3 * atr
                    _sim("4_Octant_875_Fade_S", i + 1, "SHORT", closes[i], sl, closes[i] - 2.0 * (sl - closes[i]))
                if lows[i] < o125 and closes[i] > o125 and lo_w >= 0.55:
                    sl = lows[i] - 0.3 * atr
                    _sim("4_Octant_125_Fade_L", i + 1, "LONG", closes[i], sl, closes[i] + 2.0 * (closes[i] - sl))

            # 5. StdDev Levels (+/- 2.0 sigma from rolling 20-bar mean)
            mu, sd = smas[i], stds[i]
            if math.isfinite(mu) and math.isfinite(sd) and sd > 0:
                if highs[i] >= mu + 2.0 * sd and closes[i] < mu + 2.0 * sd and hi_w >= 0.50:
                    sl = highs[i] + 0.3 * atr
                    _sim("5_StdDev_2sig_Fade_S", i + 1, "SHORT", closes[i], sl, mu)
                if lows[i] <= mu - 2.0 * sd and closes[i] > mu - 2.0 * sd and lo_w >= 0.50:
                    sl = lows[i] - 0.3 * atr
                    _sim("5_StdDev_2sig_Fade_L", i + 1, "LONG", closes[i], sl, mu)

            # 7. ATM Method (sweep prior swing high/low -> break opposing swing -> retest)
            if i >= 8:
                sw_hi = float(np.max(highs[i - 5:i]))
                pr_hi = float(np.max(highs[i - 8:i - 5]))
                neck_lo = float(np.min(lows[i - 5:i]))
                if sw_hi > pr_hi and closes[i] < neck_lo:
                    for j in range(i + 1, min(n - 1, i + 6)):
                        if highs[j] >= neck_lo:
                            ep = min(max(opens[j], neck_lo), neck_lo + 0.2 * atr)
                            sl = sw_hi + 0.3 * atr
                            _sim("7_ATM_Retest_S", j + 1, "SHORT", ep, sl, ep - 2.0 * (sl - ep))
                            break
                sw_lo = float(np.min(lows[i - 5:i]))
                pr_lo = float(np.min(lows[i - 8:i - 5]))
                neck_hi = float(np.max(highs[i - 5:i]))
                if sw_lo < pr_lo and closes[i] > neck_hi:
                    for j in range(i + 1, min(n - 1, i + 6)):
                        if lows[j] <= neck_hi:
                            ep = max(min(opens[j], neck_hi), neck_hi - 0.2 * atr)
                            sl = sw_lo - 0.3 * atr
                            _sim("7_ATM_Retest_L", j + 1, "LONG", ep, sl, ep + 2.0 * (ep - sl))
                            break

            # 8. BSL / SSL Sweeps (PDH/PDL and PWH/PWL with >=60% rejection wick)
            if highs[i] > pdh and closes[i] < pdh and hi_w >= 0.60:
                sl = highs[i] + 0.3 * atr
                _sim("8_BSL_PDH_Sweep_S", i + 1, "SHORT", closes[i], sl, closes[i] - 2.0 * (sl - closes[i]))
            if lows[i] < pdl and closes[i] > pdl and lo_w >= 0.60:
                sl = lows[i] - 0.3 * atr
                _sim("8_SSL_PDL_Sweep_L", i + 1, "LONG", closes[i], sl, closes[i] + 2.0 * (closes[i] - sl))
            if pwh > 0 and highs[i] > pwh and closes[i] < pwh and hi_w >= 0.60:
                sl = highs[i] + 0.3 * atr
                _sim("8_BSL_PWH_Sweep_S", i + 1, "SHORT", closes[i], sl, closes[i] - 2.0 * (sl - closes[i]))
            if pwl > 0 and lows[i] < pwl and closes[i] > pwl and lo_w >= 0.60:
                sl = lows[i] - 0.3 * atr
                _sim("8_SSL_PWL_Sweep_L", i + 1, "LONG", closes[i], sl, closes[i] + 2.0 * (closes[i] - sl))

    return dict(local_buckets), local_dates


def main():
    t0 = time.time()
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    d1m = Path("data/ohlcv_1m_full")
    tasks = [(s, str(d1m / f"{s}.json")) for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing 8 advanced ICT concepts across FULL NSE ({len(tasks)} stocks, 15m)...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()
    workers = min(4, max(1, (os.cpu_count() or 2) - 1))
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for idx, (lb, ld) in enumerate(ex.map(process_symbol, tasks, chunksize=12), 1):
            for k, v in lb.items():
                buckets[k].extend(v)
            all_dates.update(ld)
            if idx % 200 == 0 or idx == len(tasks):
                print(f"  ...{idx}/{len(tasks)} stocks ({time.time() - t0:.1f}s)", flush=True)

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "1_NWOG_Mon_GapUp_Fade_S", "1_NWOG_Mon_GapDn_Fade_L",
        "2_NDOG_GapUp_Fade_S", "2_NDOG_GapDn_Fade_L",
        "3_ORG_Breakout_L", "3_ORG_Breakout_S",
        "4_Quadrant_Q75_Fade_S", "4_Quadrant_Q25_Fade_L",
        "4_Octant_875_Fade_S", "4_Octant_125_Fade_L",
        "5_StdDev_2sig_Fade_S", "5_StdDev_2sig_Fade_L",
        "6_FirstPresented_FVG_L", "6_FirstPresented_FVG_S",
        "7_ATM_Retest_S", "7_ATM_Retest_L",
        "8_BSL_PDH_Sweep_S", "8_SSL_PDL_Sweep_L",
        "8_BSL_PWH_Sweep_S", "8_SSL_PWL_Sweep_L",
    ]
    print(f"\n=== ADVANCED ICT CONCEPTS | FULL NSE ({len(tasks)} stocks | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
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

    Path("data/backtest_ict_advanced_full_universe.json").write_text(json.dumps({
        "universe_size": len(tasks),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_ict_advanced_full_universe.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
