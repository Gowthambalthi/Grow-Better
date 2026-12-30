"""
scripts/backtest_instagram_4_strategies.py
------------------------------------------
Objective 577-day backtest on 205 F&O stocks (Train < 2025-09-01 vs OOS >= 2025-09-01)
of all 4 strategies extracted from the user's Instagram Reels:

  1. Reel 1 — 4-Box SMC (Sweep + BOS + FVG + 0.618-0.786 Golden Pocket) [LONG & SHORT]
  2. Reel 2 — Impulse -> Tight Consolidation -> Breakout (Patrick Nill style) [LONG & SHORT]
  3. Reel 3 — Double Denial (D2): Breakout Attempt + 2 Consecutive Wrong-Way Closes [LONG & SHORT]
  4. Reel 4 — 15m BOS + FVG inside Golden Pocket (0.618-0.65 & 0.618-0.786) [LONG & SHORT]

All use 15m bars, realistic NSE MIS_COST, active turnover >= Rs 5L, EOD 15:15 exit,
and report 95% Wilson CI on WR + 95% CI on E(R).
"""

import json
import math
import sys
import time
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


def main():
    t0 = time.time()
    fno_set = sorted({
        str(s).upper()
        for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])
    })
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in fno_set if (d1m / f"{s}.json").exists()]
    print(f"Backtesting 4 Instagram Reel strategies across {len(syms)} F&O stocks...", flush=True)

    order = [
        "R1_4Box_SweepBOS_FVG_GP_LONG",
        "R1_4Box_SweepBOS_FVG_GP_SHORT",
        "R4_FVG_GP618_65_15m_LONG",
        "R4_FVG_GP618_65_15m_SHORT",
        "R4_FVG_GP618_786_15m_LONG",
        "R4_FVG_GP618_786_15m_SHORT",
        "R3_DoubleDenial_D2_SHORT",
        "R3_DoubleDenial_D2_LONG",
        "R2_Impulse_TightRng_BO_LONG",
        "R2_Impulse_TightRng_BO_SHORT",
    ]
    buckets = {k: [] for k in order}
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

        df15 = df1.resample("15min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])
        pc15 = df15["close"].shift(1)
        tr15 = np.maximum(
            df15["high"] - df15["low"],
            np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs())
        )
        df15["atr14"] = tr15.rolling(14).mean()
        df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
        df15["date"] = df15.index.strftime("%Y-%m-%d")
        df15["time"] = df15.index.strftime("%H:%M")

        for d_str, g in df15.groupby("date"):
            if len(g) < 20:
                continue
            all_dates.add(d_str)
            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n = len(g)
            taken = set()

            def _sim(bname, start_j, side, ep, sl, tgt):
                if bname in taken or start_j >= n:
                    return
                rp = ((ep - sl) / ep) if side == "LONG" else ((sl - ep) / ep)
                if not (0.0025 <= rp <= 0.030):
                    return
                if side == "LONG" and tgt <= ep * 1.003:
                    return
                if side == "SHORT" and tgt >= ep * 0.997:
                    return
                ret, _ = simulate_15m_trade(opens, highs, lows, closes, times, start_j, side, ep, sl, tgt, rp)
                buckets[bname].append({"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})
                taken.add(bname)

            # ── REEL 2: Strong Impulse (>=2*ATR) -> 3-bar Tight Range (<50% impulse) -> Breakout ──
            for i in range(5, n - 2):
                t = times[i]
                if t < "10:15" or t > "13:45":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0 or (closes[i] * vols[i]) < 500_000.0:
                    continue
                vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                if vr < 1.5:
                    continue
                imp_idx = i - 4
                imp_rng = highs[imp_idx] - lows[imp_idx]
                if imp_rng < 2.0 * atr:
                    continue
                cons_hi = float(np.max(highs[imp_idx + 1:i]))
                cons_lo = float(np.min(lows[imp_idx + 1:i]))
                if (cons_hi - cons_lo) > 0.50 * imp_rng:
                    continue
                ep = opens[i + 1]
                if closes[imp_idx] > opens[imp_idx] and closes[i] > cons_hi:
                    sl = cons_lo
                    _sim("R2_Impulse_TightRng_BO_LONG", i + 1, "LONG", ep, sl, ep + 2.0 * (ep - sl))
                elif closes[imp_idx] < opens[imp_idx] and closes[i] < cons_lo:
                    sl = cons_hi
                    _sim("R2_Impulse_TightRng_BO_SHORT", i + 1, "SHORT", ep, sl, ep - 2.0 * (sl - ep))

            # ── REEL 3: Double Denial (D2) — Breakout poke + 2 consecutive wrong-way closes ──
            for i in range(8, n - 2):
                t = times[i]
                if t < "09:45" or t > "14:00":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0 or (closes[i] * vols[i]) < 500_000.0:
                    continue
                # Breakout bar was i-2; Denial 1 = i-1; Denial 2 = i
                br_hi = float(np.max(highs[max(0, i - 10):i - 2]))
                br_lo = float(np.min(lows[max(0, i - 10):i - 2]))
                ep = opens[i + 1]
                # Bullish breakout attempt at i-2 -> two red closes (i-1, i) closing back below br_hi
                if highs[i - 2] > br_hi and closes[i - 1] < opens[i - 1] and closes[i] < opens[i] and closes[i] < br_hi:
                    sl = max(highs[i - 2:i + 1]) + 0.3 * atr
                    _sim("R3_DoubleDenial_D2_SHORT", i + 1, "SHORT", ep, sl, ep - 2.0 * (sl - ep))
                # Bearish breakdown attempt at i-2 -> two green closes (i-1, i) closing back above br_lo
                if lows[i - 2] < br_lo and closes[i - 1] > opens[i - 1] and closes[i] > opens[i] and closes[i] > br_lo:
                    sl = min(lows[i - 2:i + 1]) - 0.3 * atr
                    _sim("R3_DoubleDenial_D2_LONG", i + 1, "LONG", ep, sl, ep + 2.0 * (ep - sl))

            # ── REELS 1 & 4: BOS + 3-bar FVG inside Golden Pocket (0.618-0.65 / 0.618-0.786) ──
            for i in range(6, n - 4):
                t = times[i]
                if t < "09:45" or t > "13:00":
                    continue
                atr = atrs[i]
                if not math.isfinite(atr) or atr <= 0:
                    continue
                # Bullish 3-bar FVG formed at [i-2, i-1, i]: lows[i] > highs[i-2]
                if lows[i] > highs[i - 2] and closes[i - 1] > opens[i - 1]:
                    prior_hi = float(np.max(highs[max(0, i - 8):i - 2]))
                    sw_lo = float(np.min(lows[max(0, i - 8):i - 1]))
                    sw_hi = float(highs[i])
                    sw_rng = sw_hi - sw_lo
                    # BOS: impulse candle closed above prior swing high
                    if closes[i] > prior_hi and sw_rng >= 1.5 * atr:
                        fvg_lo, fvg_hi = float(highs[i - 2]), float(lows[i])
                        gp_786_lo = sw_hi - 0.786 * sw_rng
                        gp_618_hi = sw_hi - 0.618 * sw_rng
                        gp_65_lo = sw_hi - 0.65 * sw_rng
                        ov_786 = (fvg_lo <= gp_618_hi and fvg_hi >= gp_786_lo)
                        ov_65 = (fvg_lo <= gp_618_hi and fvg_hi >= gp_65_lo)
                        # Check if prior bar swept below an earlier low (Reel 1 4-box check)
                        earlier_lo = float(np.min(lows[max(0, i - 12):max(1, i - 6)])) if i >= 8 else 0.0
                        swept = (earlier_lo > 0 and sw_lo < earlier_lo)
                        if ov_786 or ov_65:
                            # Wait up to 6 bars for pullback into FVG zone
                            for j in range(i + 1, min(n - 1, i + 7)):
                                if lows[j] <= fvg_hi and closes[j] >= fvg_lo:
                                    ep = opens[j + 1] if (j + 1 < n) else closes[j]
                                    if ov_65:
                                        _sim("R4_FVG_GP618_65_15m_LONG", j + 1, "LONG", ep, fvg_lo - 0.2 * atr, sw_hi)
                                    if ov_786:
                                        _sim("R4_FVG_GP618_786_15m_LONG", j + 1, "LONG", ep, fvg_lo - 0.2 * atr, sw_hi)
                                        if swept:
                                            sl_sw = sw_lo - 0.2 * atr
                                            _sim("R1_4Box_SweepBOS_FVG_GP_LONG", j + 1, "LONG", ep, sl_sw, ep + 2.0 * (ep - sl_sw))
                                    break

                # Bearish 3-bar FVG formed at [i-2, i-1, i]: highs[i] < lows[i-2]
                if highs[i] < lows[i - 2] and closes[i - 1] < opens[i - 1]:
                    prior_lo = float(np.min(lows[max(0, i - 8):i - 2]))
                    sw_hi = float(np.max(highs[max(0, i - 8):i - 1]))
                    sw_lo = float(lows[i])
                    sw_rng = sw_hi - sw_lo
                    if closes[i] < prior_lo and sw_rng >= 1.5 * atr:
                        fvg_hi, fvg_lo = float(lows[i - 2]), float(highs[i])
                        gp_786_hi = sw_lo + 0.786 * sw_rng
                        gp_618_lo = sw_lo + 0.618 * sw_rng
                        gp_65_hi = sw_lo + 0.65 * sw_rng
                        ov_786 = (fvg_hi >= gp_618_lo and fvg_lo <= gp_786_hi)
                        ov_65 = (fvg_hi >= gp_618_lo and fvg_lo <= gp_65_hi)
                        earlier_hi = float(np.max(highs[max(0, i - 12):max(1, i - 6)])) if i >= 8 else 0.0
                        swept = (earlier_hi > 0 and sw_hi > earlier_hi)
                        if ov_786 or ov_65:
                            for j in range(i + 1, min(n - 1, i + 7)):
                                if highs[j] >= fvg_lo and closes[j] <= fvg_hi:
                                    ep = opens[j + 1] if (j + 1 < n) else closes[j]
                                    if ov_65:
                                        _sim("R4_FVG_GP618_65_15m_SHORT", j + 1, "SHORT", ep, fvg_hi + 0.2 * atr, sw_lo)
                                    if ov_786:
                                        _sim("R4_FVG_GP618_786_15m_SHORT", j + 1, "SHORT", ep, fvg_hi + 0.2 * atr, sw_lo)
                                        if swept:
                                            sl_sw = sw_hi + 0.2 * atr
                                            _sim("R1_4Box_SweepBOS_FVG_GP_SHORT", j + 1, "SHORT", ep, sl_sw, ep - 2.0 * (sl_sw - ep))
                                    break

    n_days = max(1, len(all_dates))
    n_train = max(1, sum(1 for d in all_dates if d < TRAIN_CUTOFF))
    n_oos = max(1, sum(1 for d in all_dates if d >= TRAIN_CUTOFF))
    print(f"\n=== 4 INSTAGRAM REEL STRATEGIES BACKTEST ({len(syms)} F&O | {n_days}d: Train {n_train}d | OOS {n_oos}d) ===")
    print(f"{'Strategy':<32} | {'n (/d)':>11} | {'WR [95% CI]':>19} | {'PF':>5} | {'E(R) [95% CI]':>21} | {'TrPF':>5} | {'OOSPF':>5} | {'Net PnL':>10}")
    print("-" * 128)
    for k in order:
        trs = buckets[k]
        if not trs:
            print(f"{k:<32} |    0 (0.00) |")
            continue
        sa = calc_stats(trs, n_days, "ALL")
        st = calc_stats([t for t in trs if t["date"] < TRAIN_CUTOFF], n_train, "TR")
        so = calc_stats([t for t in trs if t["date"] >= TRAIN_CUTOFF], n_oos, "OO")
        wins = sum(1 for t in trs if t["net_pnl"] > 0)
        wl, wh = wilson_ci(wins, len(trs))
        er, el, eh = exp_r_ci([t["r"] for t in trs])
        print(
            f"{k:<32} | {sa['trades']:4d} ({sa['calls_per_day']:4.2f}) | "
            f"{sa['wr']:4.1f}% [{wl:4.1f}..{wh:4.1f}] | {sa['pf']:5.2f} | "
            f"{er:+.3f} [{el:+.2f}..{eh:+.2f}] | {st['pf']:5.2f} | {so['pf']:5.2f} | "
            f"₹{sa['total_pnl']:+9,.0f}"
        )


if __name__ == "__main__":
    main()
