"""
scripts/backtest_6_ict_combos.py
--------------------------------
Backtests 6 ICT/SMC combinations across 205 F&O stocks (~577 trading days)
with synchronized NIFTY 50 data for exact SMT divergence (zero lookahead):

  1. Liquidity Sweep + MSS + FVG
  2. Liquidity Sweep + BPR (Balanced Price Range)
  3. SMT (vs NIFTY) + MSS + IFVG (Inverse FVG)
  4. SMT (vs NIFTY) + MSS + BB (Breaker Block)
  5. Sweep + MSS + BB + FVG
  6. CISD (Change in State of Delivery) + IFVG

Tested on both 15m and 5m timeframes, SHORT & LONG separately,
Train (< 2025-09-01) vs OOS (>= 2025-09-01), realistic NSE MIS_COST.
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


def run_day_combos(opens, highs, lows, closes, atrs, times,
                   n_highs, n_lows, pdh, pdl,
                   d_str, sym, tf_tag, buckets):
    n = len(opens)
    taken = set()

    def _sim(bname, start_j, side, ep, sl, rm=2.0):
        if bname in taken or start_j >= n:
            return
        rp = ((ep - sl) / ep) if side == "LONG" else ((sl - ep) / ep)
        if not (0.0025 <= rp <= 0.030):
            return
        tgt = (ep + max(rm * (ep - sl), ep * 0.008)) if side == "LONG" else (ep - max(rm * (sl - ep), ep * 0.008))
        ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, side, ep, sl, tgt, rp)
        buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
        taken.add(bname)

    # Track recent unmitigated/unbroken FVGs for BPR & IFVG
    bull_fvgs = []  # (idx, lo, hi, inverted_down_idx)
    bear_fvgs = []  # (idx, lo, hi, inverted_up_idx)

    for i in range(4, n - 3):
        t = times[i]
        atr = atrs[i]
        if not math.isfinite(atr) or atr <= 0:
            continue

        # Record any new FVGs at bar i
        new_bull = None
        new_bear = None
        if lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1]:
            lo_f, hi_f = float(highs[i - 2]), float(lows[i])
            if (hi_f - lo_f) >= 0.15 * atr:
                new_bull = (i, lo_f, hi_f)
                bull_fvgs.append([i, lo_f, hi_f, -1])
        if highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1]:
            lo_f, hi_f = float(highs[i]), float(lows[i - 2])
            if (hi_f - lo_f) >= 0.15 * atr:
                new_bear = (i, lo_f, hi_f)
                bear_fvgs.append([i, lo_f, hi_f, -1])

        # Mark newly inverted FVGs (price closes through entire opposing FVG)
        for bf in bull_fvgs:
            if bf[3] == -1 and bf[0] < i and closes[i] < bf[1]:
                bf[3] = i
        for sf in bear_fvgs:
            if sf[3] == -1 and sf[0] < i and closes[i] > sf[2]:
                sf[3] = i

        # Prune stale FVGs older than 20 bars
        bull_fvgs = [x for x in bull_fvgs if i - x[0] <= 20]
        bear_fvgs = [x for x in bear_fvgs if i - x[0] <= 20]

        if t < "09:30" or t > "14:30" or i < 10:
            continue

        # Common swing windows (no lookahead)
        lo_w = max(0, i - 8)
        prev_start = max(0, lo_w - 6)
        has_prev = (lo_w - prev_start >= 4)

        sw_hi = float(np.max(highs[lo_w:i]))
        sw_lo = float(np.min(lows[lo_w:i]))
        prior_hi = float(np.max(highs[prev_start:lo_w])) if has_prev else 0.0
        prior_lo = float(np.min(lows[prev_start:lo_w])) if has_prev else 0.0

        mss_lo = float(np.min(lows[max(0, i - 6):i - 1]))
        mss_hi = float(np.max(highs[max(0, i - 6):i - 1]))
        bear_mss = (closes[i - 1] < mss_lo or closes[i] < mss_lo)
        bull_mss = (closes[i - 1] > mss_hi or closes[i] > mss_hi)

        swept_hi = (has_prev and sw_hi > prior_hi) or (pdh > 0 and sw_hi > pdh and closes[i] < pdh)
        swept_lo = (has_prev and sw_lo < prior_lo) or (pdl > 0 and sw_lo < pdl and closes[i] > pdl)

        # SMT divergence vs NIFTY (exact same bar windows)
        smt_bear = False
        smt_bull = False
        if has_prev and n_highs is not None:
            n_sw_hi = float(np.max(n_highs[lo_w:i]))
            n_pr_hi = float(np.max(n_highs[prev_start:lo_w]))
            n_sw_lo = float(np.min(n_lows[lo_w:i]))
            n_pr_lo = float(np.min(n_lows[prev_start:lo_w]))
            # Stock HH while NIFTY LH -> Bearish SMT (or vice-versa)
            if math.isfinite(n_sw_hi) and math.isfinite(n_pr_hi):
                smt_bear = (sw_hi > prior_hi and n_sw_hi < n_pr_hi)
            # Stock LL while NIFTY HL -> Bullish SMT
            if math.isfinite(n_sw_lo) and math.isfinite(n_pr_lo):
                smt_bull = (sw_lo < prior_lo and n_sw_lo > n_pr_lo)

        # Breaker Blocks (last opposing candle before sweep extreme in [lo_w, i])
        bear_bb = None
        for k in range(i - 1, lo_w - 1, -1):
            if closes[k] > opens[k]:
                bear_bb = (float(lows[k]), float(highs[k]))
                break
        bull_bb = None
        for k in range(i - 1, lo_w - 1, -1):
            if closes[k] < opens[k]:
                bull_bb = (float(lows[k]), float(highs[k]))
                break

        # CISD (Change in State of Delivery)
        cisd_bear = False
        if closes[i] < opens[i]:
            j_k = i - 1
            cnt = 0
            while j_k >= 0 and closes[j_k] > opens[j_k] and cnt < 5:
                cnt += 1
                j_k -= 1
            if cnt >= 2 and closes[i] < opens[j_k + 1]:
                cisd_bear = True

        cisd_bull = False
        if closes[i] > opens[i]:
            j_k = i - 1
            cnt = 0
            while j_k >= 0 and closes[j_k] < opens[j_k] and cnt < 5:
                cnt += 1
                j_k -= 1
            if cnt >= 2 and closes[i] > opens[j_k + 1]:
                cisd_bull = True

        # Active IFVGs (just inverted within last 3 bars)
        inv_bear = [bf for bf in bull_fvgs if bf[3] != -1 and 0 <= i - bf[3] <= 3]
        inv_bull = [sf for sf in bear_fvgs if sf[3] != -1 and 0 <= i - sf[3] <= 3]

        # ---------------- SHORT SETUPS ----------------
        # 1. Sweep + MSS + FVG
        if new_bear is not None and swept_hi and bear_mss:
            _, f_lo, f_hi = new_bear
            if (f_hi - f_lo) >= 0.20 * atr:
                for j in range(i + 1, min(n - 1, i + 7)):
                    if highs[j] >= f_lo:
                        ep = min(max(opens[j], f_lo), f_hi)
                        _sim(f"{tf_tag}_1_Sweep_MSS_FVG_S", j + 1, "SHORT", ep, sw_hi + 0.3 * atr)
                        break

        # 2. Sweep + BPR (new bearish FVG overlapping recent bullish FVG)
        if new_bear is not None and swept_hi:
            _, s_lo, s_hi = new_bear
            for bf in reversed(bull_fvgs):
                if 1 <= i - bf[0] <= 10:
                    ov_lo = max(s_lo, bf[1])
                    ov_hi = min(s_hi, bf[2])
                    if ov_hi > ov_lo:
                        for j in range(i + 1, min(n - 1, i + 7)):
                            if highs[j] >= ov_lo:
                                ep = min(max(opens[j], ov_lo), ov_hi)
                                _sim(f"{tf_tag}_2_Sweep_BPR_S", j + 1, "SHORT", ep, sw_hi + 0.3 * atr)
                                break
                        break

        # 3. SMT + MSS + IFVG
        if smt_bear and bear_mss and inv_bear:
            _, z_lo, z_hi, _ = inv_bear[-1]
            for j in range(i + 1, min(n - 1, i + 7)):
                if highs[j] >= z_lo:
                    ep = min(max(opens[j], z_lo), z_hi)
                    _sim(f"{tf_tag}_3_SMT_MSS_IFVG_S", j + 1, "SHORT", ep, sw_hi + 0.3 * atr)
                    break

        # 4. SMT + MSS + BB
        if smt_bear and bear_mss and bear_bb is not None:
            b_lo, b_hi = bear_bb
            for j in range(i + 1, min(n - 1, i + 7)):
                if highs[j] >= b_lo:
                    ep = min(max(opens[j], b_lo), b_hi)
                    _sim(f"{tf_tag}_4_SMT_MSS_BB_S", j + 1, "SHORT", ep, sw_hi + 0.3 * atr)
                    break

        # 5. Sweep + MSS + BB + FVG
        if new_bear is not None and swept_hi and bear_mss and bear_bb is not None:
            _, f_lo, f_hi = new_bear
            b_lo, b_hi = bear_bb
            if (f_hi >= b_lo - atr) and (b_hi >= f_lo - atr):
                for j in range(i + 1, min(n - 1, i + 7)):
                    if highs[j] >= f_lo:
                        ep = min(max(opens[j], f_lo), f_hi)
                        _sim(f"{tf_tag}_5_Sweep_MSS_BB_FVG_S", j + 1, "SHORT", ep, sw_hi + 0.3 * atr)
                        break

        # 6. CISD + IFVG
        if cisd_bear and inv_bear:
            _, z_lo, z_hi, _ = inv_bear[-1]
            for j in range(i + 1, min(n - 1, i + 7)):
                if highs[j] >= z_lo:
                    ep = min(max(opens[j], z_lo), z_hi)
                    _sim(f"{tf_tag}_6_CISD_IFVG_S", j + 1, "SHORT", ep, sw_hi + 0.3 * atr)
                    break

        # ---------------- LONG SETUPS ----------------
        # 1. Sweep + MSS + FVG
        if new_bull is not None and swept_lo and bull_mss:
            _, f_lo, f_hi = new_bull
            if (f_hi - f_lo) >= 0.20 * atr:
                for j in range(i + 1, min(n - 1, i + 7)):
                    if lows[j] <= f_hi:
                        ep = max(min(opens[j], f_hi), f_lo)
                        _sim(f"{tf_tag}_1_Sweep_MSS_FVG_L", j + 1, "LONG", ep, sw_lo - 0.3 * atr)
                        break

        # 2. Sweep + BPR
        if new_bull is not None and swept_lo:
            _, b_lo, b_hi = new_bull
            for sf in reversed(bear_fvgs):
                if 1 <= i - sf[0] <= 10:
                    ov_lo = max(b_lo, sf[1])
                    ov_hi = min(b_hi, sf[2])
                    if ov_hi > ov_lo:
                        for j in range(i + 1, min(n - 1, i + 7)):
                            if lows[j] <= ov_hi:
                                ep = max(min(opens[j], ov_hi), ov_lo)
                                _sim(f"{tf_tag}_2_Sweep_BPR_L", j + 1, "LONG", ep, sw_lo - 0.3 * atr)
                                break
                        break

        # 3. SMT + MSS + IFVG
        if smt_bull and bull_mss and inv_bull:
            _, z_lo, z_hi, _ = inv_bull[-1]
            for j in range(i + 1, min(n - 1, i + 7)):
                if lows[j] <= z_hi:
                    ep = max(min(opens[j], z_hi), z_lo)
                    _sim(f"{tf_tag}_3_SMT_MSS_IFVG_L", j + 1, "LONG", ep, sw_lo - 0.3 * atr)
                    break

        # 4. SMT + MSS + BB
        if smt_bull and bull_mss and bull_bb is not None:
            b_lo, b_hi = bull_bb
            for j in range(i + 1, min(n - 1, i + 7)):
                if lows[j] <= b_hi:
                    ep = max(min(opens[j], b_hi), b_lo)
                    _sim(f"{tf_tag}_4_SMT_MSS_BB_L", j + 1, "LONG", ep, sw_lo - 0.3 * atr)
                    break

        # 5. Sweep + MSS + BB + FVG
        if new_bull is not None and swept_lo and bull_mss and bull_bb is not None:
            _, f_lo, f_hi = new_bull
            b_lo, b_hi = bull_bb
            if (f_hi >= b_lo - atr) and (b_hi >= f_lo - atr):
                for j in range(i + 1, min(n - 1, i + 7)):
                    if lows[j] <= f_hi:
                        ep = max(min(opens[j], f_hi), f_lo)
                        _sim(f"{tf_tag}_5_Sweep_MSS_BB_FVG_L", j + 1, "LONG", ep, sw_lo - 0.3 * atr)
                        break

        # 6. CISD + IFVG
        if cisd_bull and inv_bull:
            _, z_lo, z_hi, _ = inv_bull[-1]
            for j in range(i + 1, min(n - 1, i + 7)):
                if lows[j] <= z_hi:
                    ep = max(min(opens[j], z_hi), z_lo)
                    _sim(f"{tf_tag}_6_CISD_IFVG_L", j + 1, "LONG", ep, sw_lo - 0.3 * atr)
                    break


def load_df1(path: Path):
    raw = json.loads(path.read_text(encoding="utf-8")).get("candles", [])
    if len(raw) < 10000:
        return None
    df = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
    df["dt"] = pd.to_datetime(df["ts"])
    return df.set_index("dt").sort_index()


def main():
    t0 = time.time()
    d1m = Path("data/ohlcv_1m_full")
    nifty_df1 = load_df1(d1m / "NIFTY.json")
    nifty_map = {}
    if nifty_df1 is not None:
        for tf_tag, rule in (("15m", "15min"), ("5m", "5min")):
            ndf = nifty_df1.resample(rule, label="left", closed="left").agg({"high": "max", "low": "min"}).dropna()
            nifty_map[tf_tag] = ndf
        print(f"Loaded NIFTY benchmark ({len(nifty_df1)} 1m bars) for exact SMT divergence.", flush=True)
    else:
        print("WARNING: NIFTY.json missing/small; SMT setups will have 0 trades.", flush=True)

    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Testing 6 ICT/SMC combos across {len(syms)} F&O stocks (15m & 5m)...", flush=True)

    buckets = defaultdict(list)
    all_dates = set()

    for idx_s, sym in enumerate(syms):
        if (idx_s + 1) % 50 == 0:
            print(f"  ...{idx_s + 1}/{len(syms)} stocks ({time.time() - t0:.1f}s)", flush=True)
        try:
            df1 = load_df1(d1m / f"{sym}.json")
            if df1 is None:
                continue
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max", "low": "min"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        d_map = {
            idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdh"]) and math.isfinite(r["pdl"])
        }

        for tf_tag, rule in (("15m", "15min"), ("5m", "5min")):
            df = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last"
            }).dropna(subset=["open", "close"])
            pc = df["close"].shift(1)
            tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
            df["atr14"] = tr.rolling(14).mean()
            if tf_tag in nifty_map:
                ndf = nifty_map[tf_tag]
                df["n_high"] = ndf["high"].reindex(df.index)
                df["n_low"] = ndf["low"].reindex(df.index)
            else:
                df["n_high"] = np.nan
                df["n_low"] = np.nan
            df["date"] = df.index.strftime("%Y-%m-%d")
            df["time"] = df.index.strftime("%H:%M")

            for d_str, g in df.groupby("date"):
                if d_str not in d_map or len(g) < (20 if tf_tag == "15m" else 40):
                    continue
                if tf_tag == "15m":
                    all_dates.add(d_str)
                pdh, pdl = d_map[d_str]
                run_day_combos(
                    g["open"].to_numpy(dtype=float),
                    g["high"].to_numpy(dtype=float),
                    g["low"].to_numpy(dtype=float),
                    g["close"].to_numpy(dtype=float),
                    g["atr14"].to_numpy(dtype=float),
                    g["time"].to_numpy(),
                    g["n_high"].to_numpy(dtype=float),
                    g["n_low"].to_numpy(dtype=float),
                    pdh, pdl, d_str, sym, tf_tag, buckets
                )

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    combos = [
        "1_Sweep_MSS_FVG",
        "2_Sweep_BPR",
        "3_SMT_MSS_IFVG",
        "4_SMT_MSS_BB",
        "5_Sweep_MSS_BB_FVG",
        "6_CISD_IFVG",
    ]
    out_rows = []
    for tf_tag in ("15m", "5m"):
        print(f"\n=== {tf_tag.upper()} | 6 ICT/SMC COMBOS ({len(syms)} F&O | {n_days}d | Train<{TRAIN_CUTOFF} vs OOS) ===")
        print(f"{'Strategy':<28} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>11}")
        print("-" * 126)
        for c in combos:
            for side in ("S", "L"):
                k = f"{tf_tag}_{c}_{side}"
                trs = buckets[k]
                if not trs:
                    print(f"{k:<28} |    0 (0.00) |")
                    continue
                sa = calc_stats(trs, n_days, "ALL")
                st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
                so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
                wins = sum(1 for t in trs if t["net_pnl"] > 0)
                wl, wh = wilson_ci(wins, len(trs))
                er, el, eh = exp_r_ci([t["r"] for t in trs])
                print(
                    f"{k:<28} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
                    f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
                    f"{er:+6.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | ₹{sa['total_pnl']:>10,.0f}"
                )
                out_rows.append({
                    "strategy": k, "trades": sa["trades"], "calls_per_day": sa["calls_per_day"],
                    "wr": sa["wr"], "wr_ci": [round(wl, 2), round(wh, 2)],
                    "pf": sa["pf"], "exp_r": round(er, 4), "exp_r_ci": [round(el, 4), round(eh, 4)],
                    "train_pf": st["pf"], "oos_pf": so["pf"], "net_pnl": sa["total_pnl"],
                })

    Path("data/backtest_6_ict_combos.json").write_text(json.dumps({
        "universe_size": len(syms),
        "days": n_days,
        "train_cutoff": TRAIN_CUTOFF,
        "results": out_rows,
    }, indent=2), encoding="utf-8")
    print(f"\nSaved to data/backtest_6_ict_combos.json ({time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
