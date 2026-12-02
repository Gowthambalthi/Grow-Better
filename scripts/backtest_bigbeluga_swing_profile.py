"""
scripts/backtest_bigbeluga_swing_profile.py
-------------------------------------------
Exact causal backtest of "Swing Profile [BigBeluga]" (Pine Script v6)
across the full 1,006 liquid NSE stock universe (data/universe_filtered.json).

Methodology (GEMINI.md compliant):
  - Full 1,006-stock universe on multi-year daily OHLCV (data/scanner_backtest_panel.parquet)
  - Strict Next-Bar Open execution (zero lookahead)
  - Zerodha/NSE delivery friction: 0.28% round-trip
  - R-multiple: R = Net PnL / Initial Cash Risk (where Risk = SL_PCT * Capital)
  - Train (first 50% dates) vs Out-of-Sample Holdout (last 50% dates)
  - 95% Wilson CI on Win Rate and 95% CI on Expectancy E(R)
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
PANEL_PATH = ROOT / "data" / "scanner_backtest_panel.parquet"
UNIVERSE_PATH = ROOT / "data" / "universe_filtered.json"
OUT_PATH = ROOT / "data" / "bigbeluga_swing_profile_backtest.json"

FRICTION = 0.0028  # 0.28% NSE delivery round-trip
SL_PCT = 0.07      # 7% stop loss
TGT_PCT = 0.14     # 14% target (2.0R)
MAX_HOLD = 15      # 15 trading sessions max hold
SWING_LEN = 50     # BigBeluga default swingLen = 50


def wilson_ci(wins: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2))


def mean_ci(vals: List[float], z: float = 1.96) -> tuple[float, float, float]:
    if not vals:
        return (0.0, 0.0, 0.0)
    arr = np.array(vals, dtype=float)
    m = float(np.mean(arr))
    if len(arr) < 2:
        return (round(m, 4), round(m, 4), round(m, 4))
    se = float(np.std(arr, ddof=1)) / math.sqrt(len(arr))
    return (round(m, 4), round(m - z * se, 4), round(m + z * se, 4))


def load_universe_symbols() -> List[str]:
    u = json.loads(UNIVERSE_PATH.read_text(encoding="utf-8"))
    if isinstance(u.get("passed"), list) and u["passed"]:
        return [str(x).upper() for x in u["passed"]]
    if isinstance(u.get("stocks"), list):
        return [str(x.get("symbol") or x).upper() for x in u["stocks"]]
    return []


def compute_bigbeluga_signals_for_symbol(df: pd.DataFrame) -> List[Dict[str, Any]]:
    """
    Replicates BigBeluga Swing Profile state machine bar-by-bar (causal)
    and returns trade candidates for V1..V5 setups.
    """
    n = len(df)
    if n < 220:
        return []

    dates = df["DATE_INT"].to_numpy()
    o = df["OPEN_PRICE"].to_numpy(dtype=float)
    h = df["HIGH_PRICE"].to_numpy(dtype=float)
    l = df["LOW_PRICE"].to_numpy(dtype=float)
    c = df["CLOSE_PRICE"].to_numpy(dtype=float)
    v = df["TTL_TRD_QNTY"].to_numpy(dtype=float)
    deliv = df["DELIV_PER"].to_numpy(dtype=float)

    s_c = pd.Series(c)
    s_h = pd.Series(h)
    s_l = pd.Series(l)
    s_v = pd.Series(v)

    sma50 = s_c.rolling(50).mean().to_numpy()
    sma200 = s_c.rolling(200).mean().to_numpy()
    vol20 = s_v.rolling(20).mean().shift(1).to_numpy()
    hh50 = s_h.rolling(SWING_LEN).max().to_numpy()
    ll50 = s_l.rolling(SWING_LEN).min().to_numpy()

    pc = s_c.shift(1)
    tr = np.maximum(s_h - s_l, np.maximum((s_h - pc).abs(), (s_l - pc).abs()))
    atr200 = tr.rolling(200).mean().to_numpy()

    is_down = False
    prev_is_down = False
    high_swing_idx = -1
    high_swing_px = np.nan
    low_swing_idx = -1
    low_swing_px = np.nan

    active_poc = np.nan
    active_delta = np.nan
    active_top = np.nan
    active_bot = np.nan

    candidates: List[Dict[str, Any]] = []

    for i in range(200, n - 1):  # n-1 so next-bar open exists
        if not np.isfinite(hh50[i]) or not np.isfinite(ll50[i]) or not np.isfinite(atr200[i]):
            continue

        # Pine: if high == highestSwingHigh -> isDownMove := true; if low == lowestSwingLow -> false
        if h[i] >= hh50[i]:
            is_down = True
        if l[i] <= ll50[i]:
            is_down = False

        # Store completed swing high / low (1 bar after extreme)
        if h[i - 1] >= hh50[i - 1] and h[i] < hh50[i]:
            high_swing_idx = i - 1
            high_swing_px = h[i - 1]
        if l[i - 1] <= ll50[i - 1] and l[i] > ll50[i]:
            low_swing_idx = i - 1
            low_swing_px = l[i - 1]

        flipped = (is_down != prev_is_down)
        prev_is_down = is_down

        # Finalize swing leg profile when direction flips
        if flipped and high_swing_idx >= 0 and low_swing_idx >= 0:
            last_idx = max(high_swing_idx, low_swing_idx)
            prev_idx = min(high_swing_idx, low_swing_idx)
            sw_bot = min(high_swing_px, low_swing_px)
            sw_top = max(high_swing_px, low_swing_px)
            bin_sz = max(atr200[i] * 0.5, 1e-6)
            span = sw_top - sw_bot
            bin_count = int(span / bin_sz) if span > 0 else 0
            if bin_count >= 1 and last_idx > prev_idx:
                bin_count = min(bin_count, 200)
                bin_step = span / bin_count
                vol_bins = np.zeros(bin_count, dtype=float)
                buy_vol = 0.0
                sell_vol = 0.0
                for j in range(prev_idx, last_idx + 1):
                    cc = c[j]
                    vv = v[j]
                    if cc > o[j]:
                        buy_vol += vv
                    else:
                        sell_vol += vv
                    k = int((cc - sw_bot) / bin_step)
                    k = max(0, min(bin_count - 1, k))
                    vol_bins[k] += vv
                tot_v = vol_bins.sum()
                if tot_v > 0:
                    poc_k = int(np.argmax(vol_bins))
                    active_poc = sw_bot + (poc_k + 0.5) * bin_step
                    active_delta = (buy_vol - sell_vol) / tot_v * 100.0
                    active_top = sw_top
                    active_bot = sw_bot

        if not np.isfinite(active_poc) or not np.isfinite(sma50[i]) or not np.isfinite(sma200[i]):
            continue

        stage2 = c[i] > sma50[i] > sma200[i]
        rvol = (v[i] / vol20[i]) if (np.isfinite(vol20[i]) and vol20[i] > 0) else 1.0
        dp = deliv[i] if np.isfinite(deliv[i]) else 0.0

        # Simulate forward exit from Next-Bar Open (i+1) up to MAX_HOLD
        def sim_forward(side: str) -> tuple[float, float, int]:
            ep = o[i + 1]
            if ep <= 0:
                return (0.0, 0.0, 0)
            sl_p = ep * (1.0 - SL_PCT) if side == "LONG" else ep * (1.0 + SL_PCT)
            tg_p = ep * (1.0 + TGT_PCT) if side == "LONG" else ep * (1.0 - TGT_PCT)
            ex_p = c[min(i + MAX_HOLD, n - 1)]
            end_j = min(i + MAX_HOLD, n - 1)
            for j in range(i + 1, end_j + 1):
                if side == "LONG":
                    if l[j] <= sl_p:
                        ex_p = sl_p
                        end_j = j
                        break
                    if h[j] >= tg_p:
                        ex_p = tg_p
                        end_j = j
                        break
                else:
                    if h[j] >= sl_p:
                        ex_p = sl_p
                        end_j = j
                        break
                    if l[j] <= tg_p:
                        ex_p = tg_p
                        end_j = j
                        break
            raw_ret = ((ex_p - ep) / ep) if side == "LONG" else ((ep - ex_p) / ep)
            net_ret = raw_ret - FRICTION
            r_mult = net_ret / SL_PCT
            return (net_ret, r_mult, int(dates[end_j]))

        d_int = int(dates[i])

        # Setup V1: PoC Pullback Long in Stage 2 with Positive Delta
        if stage2 and active_delta > 0 and l[i] <= active_poc * 1.01 and c[i] > active_poc:
            net_r, rm, ex_d = sim_forward("LONG")
            candidates.append({"setup": "V1_PoC_Pullback_Long", "date": d_int, "exit_date": ex_d, "net_ret": net_r, "r": rm})

        # Setup V2: Swing Flip Bullish + Delta >= 10%
        if flipped and (not is_down) and active_delta >= 10.0 and c[i] > sma200[i]:
            net_r, rm, ex_d = sim_forward("LONG")
            candidates.append({"setup": "V2_Swing_Flip_Delta10", "date": d_int, "exit_date": ex_d, "net_ret": net_r, "r": rm})

        # Setup V3: PoC Breakout + Delta >= 5% + RVOL >= 1.3x + Stage 2
        if stage2 and active_delta >= 5.0 and rvol >= 1.3 and c[i - 1] <= active_poc and c[i] > active_poc:
            net_r, rm, ex_d = sim_forward("LONG")
            candidates.append({"setup": "V3_PoC_Breakout_Stage2", "date": d_int, "exit_date": ex_d, "net_ret": net_r, "r": rm})

        # Setup V4: Calibrated Institutional PoC Pullback (4-5 calls/wk target)
        if stage2 and active_delta >= 10.0 and dp >= 50.0 and rvol >= 1.5 and l[i] <= active_poc * 1.01 and c[i] > active_poc:
            net_r, rm, ex_d = sim_forward("LONG")
            candidates.append({"setup": "V4_PoC_Pullback_Inst_Calibrated", "date": d_int, "exit_date": ex_d, "net_ret": net_r, "r": rm})

        # Setup V5: Bearish PoC Rejection Short (Delta <= -10%, below 50SMA)
        if c[i] < sma50[i] and active_delta <= -10.0 and h[i] >= active_poc * 0.99 and c[i] < active_poc:
            net_r, rm, ex_d = sim_forward("SHORT")
            candidates.append({"setup": "V5_Bear_PoC_Rejection_Short", "date": d_int, "exit_date": ex_d, "net_ret": net_r, "r": rm})

    return candidates


def summarize_trades(trades: List[Dict[str, Any]], weeks: float) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"trades": 0, "calls_pw": 0.0, "wr": 0.0, "wr_ci": [0.0, 0.0], "pf": 0.0, "exp_r": 0.0, "exp_r_ci": [0.0, 0.0], "tot_ret_pct": 0.0}
    wins = sum(1 for t in trades if t["net_ret"] > 0)
    gw = sum(t["net_ret"] for t in trades if t["net_ret"] > 0)
    gl = abs(sum(t["net_ret"] for t in trades if t["net_ret"] <= 0))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    ci_wr = wilson_ci(wins, n)
    er, er_lo, er_hi = mean_ci([t["r"] for t in trades])
    return {
        "trades": n,
        "calls_pw": round(n / max(weeks, 1.0), 2),
        "wr": round(wins / n * 100.0, 2),
        "wr_ci": list(ci_wr),
        "pf": pf,
        "exp_r": er,
        "exp_r_ci": [er_lo, er_hi],
        "tot_ret_pct": round(sum(t["net_ret"] for t in trades) * 100.0, 2),
    }


def main():
    syms = set(load_universe_symbols())
    df = pd.read_parquet(PANEL_PATH)
    if syms:
        df = df[df["SYMBOL"].isin(syms)].copy()
    df = df.sort_values(["SYMBOL", "DATE_INT"])

    all_dates = sorted(df["DATE_INT"].unique())
    mid_date = all_dates[len(all_dates) // 2]
    train_weeks = max(1.0, (len(all_dates) // 2) / 5.0)
    oos_weeks = max(1.0, (len(all_dates) - len(all_dates) // 2) / 5.0)

    print(f"Loaded {df['SYMBOL'].nunique()} stocks, {len(all_dates)} trading days ({all_dates[0]} -> {all_dates[-1]}), split at {mid_date}")

    all_cands: List[Dict[str, Any]] = []
    for sym, g in df.groupby("SYMBOL", sort=False):
        all_cands.extend(compute_bigbeluga_signals_for_symbol(g))

    setups = sorted({c["setup"] for c in all_cands})
    report: Dict[str, Any] = {
        "universe_stocks": int(df["SYMBOL"].nunique()),
        "date_range": [int(all_dates[0]), int(all_dates[-1])],
        "split_date": int(mid_date),
        "setups": {},
    }

    print(f"\n{'Setup':<33} | {'Split':<5} | {'Trades':>6} | {'Calls/Wk':>8} | {'WR % (95% CI)':<21} | {'PF':>5} | {'E(R) (95% CI)':<22}")
    print("-" * 116)
    for st in setups:
        st_trades = [c for c in all_cands if c["setup"] == st]
        tr_t = [c for c in st_trades if c["date"] < mid_date]
        oo_t = [c for c in st_trades if c["date"] >= mid_date]
        s_tr = summarize_trades(tr_t, train_weeks)
        s_oo = summarize_trades(oo_t, oos_weeks)
        report["setups"][st] = {"train": s_tr, "oos": s_oo}
        for lbl, s in [("TRAIN", s_tr), ("OOS", s_oo)]:
            wr_s = f"{s['wr']:5.1f}% [{s['wr_ci'][0]:.1f},{s['wr_ci'][1]:.1f}]"
            er_s = f"{s['exp_r']:+.3f} [{s['exp_r_ci'][0]:+.3f},{s['exp_r_ci'][1]:+.3f}]"
            print(f"{st:<33} | {lbl:<5} | {s['trades']:>6} | {s['calls_pw']:>8.2f} | {wr_s:<21} | {s['pf']:>5.2f} | {er_s:<22}")

    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved full results to {OUT_PATH}")


if __name__ == "__main__":
    main()
