"""
scripts/backtest_ict2022_fvg_plus_proven.py
-------------------------------------------
Tests the pure ICT 2022 model (Sweep + MSS/BOS + FVG, NO Golden Pocket restriction)
paired with our PROVEN NSE filters across 205 F&O stocks (~578 days, Train vs OOS):

  1. Pure ICT 2022 (15m, Morning 09:30-11:30, SL = Sweep High/Low) [SHORT & LONG]
  2. ICT 2022 + PDH/PDL Anchor Sweep [SHORT & LONG]
  3. ICT 2022 + RVOL >= 1.5x (on displacement candle) [SHORT & LONG]
  4. ICT 2022 + PDH/PDL + RVOL >= 1.5x + Delta confirm [SHORT & LONG]
  5. 5m ICT 2022 (Morning 09:30-11:30, PDH/PDL Sweep -> 5m MSS -> 5m FVG) [SHORT & LONG]
  6. FVG Continuation (No Sweep) + RVOL >= 2.0x + HTF EMA20 + Morning [SHORT & LONG]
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


def run_fvg_engine(opens, highs, lows, closes, vols, vol20s, atrs, deltas, times,
                   pdh, pdl, pdc, ema20, d_str, sym, tf_tag, buckets):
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

    for i in range(4, n - 3):
        t = times[i]
        if t < "09:30" or t > "11:30":
            continue
        atr = atrs[i]
        if not math.isfinite(atr) or atr <= 0:
            continue
        vr = vols[i - 1] / max(vol20s[i - 1], 1.0) if math.isfinite(vol20s[i - 1]) else 0.0

        # Bearish FVG (SHORT): highs[i] < lows[i-2], impulse red candle i-1
        if highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1]:
            fvg_lo, fvg_hi = float(highs[i]), float(lows[i - 2])
            if (fvg_hi - fvg_lo) < 0.20 * atr:
                continue
            lo_w = max(0, i - 8)
            sw_hi = float(np.max(highs[lo_w:i]))
            prior_hi = float(np.max(highs[max(0, lo_w - 6):lo_w])) if lo_w >= 4 else 0.0
            prior_lo = float(np.min(lows[max(0, i - 6):i - 1]))
            mss = closes[i - 1] < prior_lo or closes[i] < prior_lo
            swept_sw = (prior_hi > 0 and sw_hi > prior_hi)
            swept_pdh = (pdh > 0 and sw_hi > pdh and closes[i] < pdh)
            htf_ok = (pdc < ema20)
            delta_ok = (deltas[i - 1] <= -15.0 or deltas[i] <= -15.0)

            # Pullback entry into FVG within next 6 bars (first touch)
            for j in range(i + 1, min(n - 1, i + 7)):
                if highs[j] >= fvg_lo:
                    ep = min(max(opens[j], fvg_lo), fvg_hi)
                    sl_sw = sw_hi + 0.3 * atr
                    if tf_tag == "15m":
                        if mss and swept_sw:
                            _sim("1_15m_ICT2022_Pure_SHORT_2R", j + 1, "SHORT", ep, sl_sw, 2.0)
                            if vr >= 1.5:
                                _sim("3_15m_ICT2022_RVOL1.5_SHORT_2R", j + 1, "SHORT", ep, sl_sw, 2.0)
                        if mss and swept_pdh:
                            _sim("2_15m_ICT2022_PDH_SHORT_2R", j + 1, "SHORT", ep, sl_sw, 2.0)
                            if vr >= 1.5 and delta_ok:
                                _sim("4_15m_ICT2022_PDH_RV_D_SHORT_2R", j + 1, "SHORT", ep, sl_sw, 2.0)
                                _sim("4b_15m_ICT2022_PDH_RV_D_SHORT_1.5R", j + 1, "SHORT", ep, sl_sw, 1.5)
                        if vr >= 2.0 and htf_ok and mss:
                            _sim("6_15m_FVG_HTF_RV2_SHORT_2R", j + 1, "SHORT", ep, fvg_hi + 0.3 * atr, 2.0)
                    else:
                        if mss and swept_pdh:
                            _sim("5_5m_ICT2022_PDH_SHORT_2R", j + 1, "SHORT", ep, sl_sw, 2.0)
                            if vr >= 1.5 and delta_ok:
                                _sim("5b_5m_ICT2022_PDH_RV_D_SHORT_2R", j + 1, "SHORT", ep, sl_sw, 2.0)
                    break

        # Bullish FVG (LONG): lows[i] > highs[i-2], impulse green candle i-1
        if lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1]:
            fvg_lo, fvg_hi = float(highs[i - 2]), float(lows[i])
            if (fvg_hi - fvg_lo) < 0.20 * atr:
                continue
            lo_w = max(0, i - 8)
            sw_lo = float(np.min(lows[lo_w:i]))
            prior_lo = float(np.min(lows[max(0, lo_w - 6):lo_w])) if lo_w >= 4 else 0.0
            prior_hi = float(np.max(highs[max(0, i - 6):i - 1]))
            mss = closes[i - 1] > prior_hi or closes[i] > prior_hi
            swept_sw = (prior_lo > 0 and sw_lo < prior_lo)
            swept_pdl = (pdl > 0 and sw_lo < pdl and closes[i] > pdl)
            htf_ok = (pdc > ema20)
            delta_ok = (deltas[i - 1] >= 15.0 or deltas[i] >= 15.0)

            for j in range(i + 1, min(n - 1, i + 7)):
                if lows[j] <= fvg_hi:
                    ep = max(min(opens[j], fvg_hi), fvg_lo)
                    sl_sw = sw_lo - 0.3 * atr
                    if tf_tag == "15m":
                        if mss and swept_sw:
                            _sim("1_15m_ICT2022_Pure_LONG_2R", j + 1, "LONG", ep, sl_sw, 2.0)
                            if vr >= 1.5:
                                _sim("3_15m_ICT2022_RVOL1.5_LONG_2R", j + 1, "LONG", ep, sl_sw, 2.0)
                        if mss and swept_pdl:
                            _sim("2_15m_ICT2022_PDL_LONG_2R", j + 1, "LONG", ep, sl_sw, 2.0)
                            if vr >= 1.5 and delta_ok:
                                _sim("4_15m_ICT2022_PDL_RV_D_LONG_2R", j + 1, "LONG", ep, sl_sw, 2.0)
                        if vr >= 2.0 and htf_ok and mss:
                            _sim("6_15m_FVG_HTF_RV2_LONG_2R", j + 1, "LONG", ep, fvg_lo - 0.3 * atr, 2.0)
                    else:
                        if mss and swept_pdl:
                            _sim("5_5m_ICT2022_PDL_LONG_2R", j + 1, "LONG", ep, sl_sw, 2.0)
                    break


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Testing ICT 2022 (Sweep + MSS + FVG) + proven NSE filters across {len(syms)} F&O stocks...", flush=True)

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

        daily = df1.resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        daily["pdc"] = daily["close"].shift(1)
        daily["ema20"] = daily["close"].ewm(span=20, adjust=False).mean().shift(1)
        d_map = {
            idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]), float(r["pdc"]), float(r["ema20"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdh"]) and math.isfinite(r["pdl"]) and math.isfinite(r["ema20"])
        }

        for tf_tag, rule in (("15m", "15min"), ("5m", "5min")):
            df = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            pc = df["close"].shift(1)
            tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
            df["atr14"] = tr.rolling(14).mean()
            df["vol20"] = df["volume"].rolling(20).mean().shift(1)
            rng = (df["high"] - df["low"]).replace(0, np.nan)
            df["delta"] = (((2.0 * (df["close"] - df["low"]) / rng) - 1.0).fillna(0.0) * 100.0)
            df["date"] = df.index.strftime("%Y-%m-%d")
            df["time"] = df.index.strftime("%H:%M")

            for d_str, g in df.groupby("date"):
                if d_str not in d_map or len(g) < (18 if tf_tag == "15m" else 35):
                    continue
                if tf_tag == "15m":
                    all_dates.add(d_str)
                pdh, pdl, pdc, ema20 = d_map[d_str]
                run_fvg_engine(
                    g["open"].to_numpy(dtype=float),
                    g["high"].to_numpy(dtype=float),
                    g["low"].to_numpy(dtype=float),
                    g["close"].to_numpy(dtype=float),
                    g["volume"].to_numpy(dtype=float),
                    g["vol20"].to_numpy(dtype=float),
                    g["atr14"].to_numpy(dtype=float),
                    g["delta"].to_numpy(dtype=float),
                    g["time"].to_numpy(),
                    pdh, pdl, pdc, ema20, d_str, sym, tf_tag, buckets
                )

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))

    order = [
        "1_15m_ICT2022_Pure_SHORT_2R", "1_15m_ICT2022_Pure_LONG_2R",
        "2_15m_ICT2022_PDH_SHORT_2R", "2_15m_ICT2022_PDL_LONG_2R",
        "3_15m_ICT2022_RVOL1.5_SHORT_2R", "3_15m_ICT2022_RVOL1.5_LONG_2R",
        "4_15m_ICT2022_PDH_RV_D_SHORT_2R", "4b_15m_ICT2022_PDH_RV_D_SHORT_1.5R",
        "4_15m_ICT2022_PDL_RV_D_LONG_2R",
        "5_5m_ICT2022_PDH_SHORT_2R", "5b_5m_ICT2022_PDH_RV_D_SHORT_2R",
        "5_5m_ICT2022_PDL_LONG_2R",
        "6_15m_FVG_HTF_RV2_SHORT_2R", "6_15m_FVG_HTF_RV2_LONG_2R",
    ]
    print(f"\n=== ICT 2022 (SWEEP + MSS + FVG) + PROVEN NSE FILTERS ({len(syms)} F&O | {n_days}d) ===")
    print(f"{'Strategy':<36} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 134)
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<36} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{k:<36} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
