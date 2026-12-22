"""SSRN 15-Minute Opening Range Breakout (09:15-09:30) Empirical Backtest (455 NSE Stocks).

Tests 5 variants on 5m & 15m bars (2024-2026) with 60% In-Sample / 40% Out-of-Sample split
and 0.06% Zerodha MIS intraday round-trip friction:
  1) ORB_Raw_15m: First 15m bar (09:30-14:45) closing above 09:15 ORH (LONG) or below ORL (SHORT), 2.0R target / EOD
  2) ORB_SSRN_RVOL2_VWAP: Breakout + RVOL >= 2.0x + VWAP aligned + Strong body (>= 50%), 2.0R target
  3) ORB_Zarattini_5m_RVOL2: First 5m bar (09:30-11:30) breaking 09:15-09:30 ORH/ORL + RVOL >= 2.0x + VWAP aligned, 2.0R
  4) ORB_TightRange_RVOL15_15R: Opening range (09:15-09:30) width <= 1.2% + RVOL >= 1.5x + VWAP aligned, 1.5R target
  5) ORB_LongOnly_Breakout: LONG-only ORH breakout + RVOL >= 2.0x + VWAP aligned + Gap >= 0%, 2.0R target
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_5M_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "orb_15m_ssrn_backtest.json"
MIS_FRICTION = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def summarize(r_vals: List[float], ret_vals: List[float]) -> Dict[str, Any]:
    n = len(r_vals)
    if n == 0:
        return {"trades": 0, "wins": 0, "win_rate": 0.0, "wilson_95": [0.0, 0.0],
                "profit_factor": 0.0, "expectancy_r": 0.0, "er_ci95": [0.0, 0.0]}
    arr_r = np.array(r_vals, dtype=float)
    wins = int((arr_r > 0).sum())
    gp = float(arr_r[arr_r > 0].sum())
    gl = float(abs(arr_r[arr_r < 0].sum()))
    pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)
    mean_r = float(arr_r.mean())
    std_r = float(arr_r.std(ddof=1)) if n > 1 else 0.0
    se_r = std_r / math.sqrt(n) if n > 0 else 0.0
    return {
        "trades": n,
        "wins": wins,
        "win_rate": round(wins / n * 100.0, 2),
        "wilson_95": wilson_ci(wins, n),
        "profit_factor": pf,
        "expectancy_r": round(mean_r, 3),
        "er_ci95": [round(mean_r - 1.96 * se_r, 3), round(mean_r + 1.96 * se_r, 3)],
    }


def eval_trade(bars_after: pd.DataFrame, side: str, ep: float, sl: float, tgt: float) -> Dict[str, float]:
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return {"r": 0.0, "ret": 0.0}
    exit_px = float(bars_after["close"].iloc[-1]) if not bars_after.empty else ep
    for _, b in bars_after.iterrows():
        bh, bl = float(b["high"]), float(b["low"])
        if side == "SHORT":
            if bh >= sl:
                exit_px = sl
                break
            if bl <= tgt:
                exit_px = tgt
                break
        else:
            if bl <= sl:
                exit_px = sl
                break
            if bh >= tgt:
                exit_px = tgt
                break
    raw_ret = ((ep - exit_px) / ep) if side == "SHORT" else ((exit_px - ep) / ep)
    net_ret = raw_ret - MIS_FRICTION
    return {"r": (net_ret * ep) / risk, "ret": net_ret}


def run_study() -> Dict[str, Any]:
    names = [
        "1_ORB_Raw_15m_2R",
        "2_ORB_SSRN_RVOL2_VWAP_2R",
        "3_ORB_Zarattini_5m_RVOL2_2R",
        "4_ORB_TightRange_RVOL15_15R",
        "5_ORB_LongOnly_GapUp_RVOL2_2R",
    ]
    res_map = {n: {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []} for n in names}
    files = sorted(BARS_5M_DIR.glob("*.pkl"))
    used = 0

    for fpath in files:
        try:
            df5 = pd.read_pickle(fpath)
            if df5 is None or df5.empty or len(df5) < 200:
                continue
            df5 = df5.copy()
            df5.columns = [str(c).lower() for c in df5.columns]
            df5.index = pd.to_datetime(df5.index, utc=True).tz_convert("Asia/Kolkata").tz_localize(None)
            df5["date"] = df5.index.strftime("%Y-%m-%d")
            df5["time"] = df5.index.strftime("%H:%M")
            pc5 = df5["close"].shift(1)
            tr5 = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc5).abs(), (df5["low"] - pc5).abs()))
            df5["atr14"] = tr5.rolling(14).mean()
            df5["vol20"] = df5["volume"].rolling(20).median().shift(1)

            df15 = df5.resample("15min", origin="start_day", offset="15min").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna()
            if len(df15) < 60:
                continue
            df15["date"] = df15.index.strftime("%Y-%m-%d")
            df15["time"] = df15.index.strftime("%H:%M")
            pc15 = df15["close"].shift(1)
            tr15 = np.maximum(df15["high"] - df15["low"], np.maximum((df15["high"] - pc15).abs(), (df15["low"] - pc15).abs()))
            df15["atr14"] = tr15.rolling(14).mean()
            df15["vol20"] = df15["volume"].rolling(20).median().shift(1)

            dates = sorted(df15["date"].unique())
            if len(dates) < 20:
                continue
            split_date = dates[int(len(dates) * 0.60)]
            used += 1

            for di in range(1, len(dates)):
                d_cur, d_prev = dates[di], dates[di - 1]
                prev15 = df15[df15["date"] == d_prev]
                cur15 = df15[df15["date"] == d_cur].copy()
                cur5 = df5[df5["date"] == d_cur].copy()
                if prev15.empty or len(cur15) < 5 or len(cur5) < 10:
                    continue
                if str(cur15["time"].iloc[0]) != "09:15":
                    continue
                or_hi = float(cur15["high"].iloc[0])
                or_lo = float(cur15["low"].iloc[0])
                or_open = float(cur15["open"].iloc[0])
                prev_close = float(prev15["close"].iloc[-1])
                if or_hi <= or_lo or prev_close <= 0:
                    continue
                or_width = (or_hi - or_lo) / or_open if or_open > 0 else 1.0
                gap_pct = (or_open - prev_close) / prev_close * 100.0

                tp15 = (cur15["high"] + cur15["low"] + cur15["close"]) / 3.0
                cur15["vwap"] = (tp15 * cur15["volume"]).cumsum() / cur15["volume"].replace(0, np.nan).cumsum()
                tp5 = (cur5["high"] + cur5["low"] + cur5["close"]) / 3.0
                cur5["vwap"] = (tp5 * cur5["volume"]).cumsum() / cur5["volume"].replace(0, np.nan).cumsum()

                c15_list = cur15.reset_index(drop=True)
                c5_list = cur5.reset_index(drop=True)
                bucket = "oos" if d_cur >= split_date else "is"
                fired = set()

                for i in range(1, len(c15_list)):
                    r = c15_list.iloc[i]
                    t = str(r["time"])
                    if not ("09:30" <= t <= "14:45"):
                        continue
                    o, h, l, c, v = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])
                    atr = float(r["atr14"]) if math.isfinite(float(r["atr14"])) else 0.0
                    v20 = float(r["vol20"]) if math.isfinite(float(r["vol20"])) else 0.0
                    vw = float(r["vwap"]) if math.isfinite(float(r["vwap"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or rng <= 0 or vw <= 0:
                        continue
                    body = abs(c - o) / rng
                    side = "LONG" if (c > or_hi and c > o) else ("SHORT" if (c < or_lo and c < o) else None)
                    if not side:
                        continue
                    sl = (l - 0.2 * atr) if side == "LONG" else (h + 0.2 * atr)
                    rp = abs(c - sl) / c
                    if not (0.003 <= rp <= 0.025):
                        continue
                    after = c15_list.iloc[i + 1:]
                    after = after[after["time"] <= "15:15"]

                    def _rec15(k: str, r_mult: float) -> None:
                        if k in fired:
                            return
                        tgt = (c + r_mult * abs(c - sl)) if side == "LONG" else (c - r_mult * abs(sl - c))
                        trd = eval_trade(after, side, c, sl, tgt)
                        fired.add(k)
                        res_map[k][f"{bucket}_r"].append(trd["r"])
                        res_map[k][f"{bucket}_ret"].append(trd["ret"])

                    _rec15("1_ORB_Raw_15m_2R", 2.0)
                    vw_ok = (c > vw) if side == "LONG" else (c < vw)
                    if vr >= 2.0 and vw_ok and body >= 0.50:
                        _rec15("2_ORB_SSRN_RVOL2_VWAP_2R", 2.0)
                        if side == "LONG" and gap_pct >= 0.0:
                            _rec15("5_ORB_LongOnly_GapUp_RVOL2_2R", 2.0)
                    if or_width <= 0.012 and vr >= 1.5 and vw_ok:
                        _rec15("4_ORB_TightRange_RVOL15_15R", 1.5)

                for j in range(len(c5_list)):
                    r5 = c5_list.iloc[j]
                    t5 = str(r5["time"])
                    if not ("09:30" <= t5 <= "11:30"):
                        continue
                    o5, h5, l5, c5, v5 = float(r5["open"]), float(r5["high"]), float(r5["low"]), float(r5["close"]), float(r5["volume"])
                    atr5 = float(r5["atr14"]) if math.isfinite(float(r5["atr14"])) else 0.0
                    v20_5 = float(r5["vol20"]) if math.isfinite(float(r5["vol20"])) else 0.0
                    vw5 = float(r5["vwap"]) if math.isfinite(float(r5["vwap"])) else 0.0
                    vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                    if atr5 <= 0 or vw5 <= 0 or vr5 < 2.0:
                        continue
                    s5 = "LONG" if (c5 > or_hi and c5 > vw5 and c5 > o5) else ("SHORT" if (c5 < or_lo and c5 < vw5 and c5 < o5) else None)
                    if not s5 or "3_ORB_Zarattini_5m_RVOL2_2R" in fired:
                        continue
                    sl5 = (l5 - 0.2 * atr5) if s5 == "LONG" else (h5 + 0.2 * atr5)
                    rp5 = abs(c5 - sl5) / c5
                    if not (0.003 <= rp5 <= 0.025):
                        continue
                    after5 = c5_list.iloc[j + 1:]
                    after5 = after5[after5["time"] <= "15:15"]
                    tgt5 = (c5 + 2.0 * abs(c5 - sl5)) if s5 == "LONG" else (c5 - 2.0 * abs(sl5 - c5))
                    trd5 = eval_trade(after5, s5, c5, sl5, tgt5)
                    fired.add("3_ORB_Zarattini_5m_RVOL2_2R")
                    res_map["3_ORB_Zarattini_5m_RVOL2_2R"][f"{bucket}_r"].append(trd5["r"])
                    res_map["3_ORB_Zarattini_5m_RVOL2_2R"][f"{bucket}_ret"].append(trd5["ret"])
        except Exception:
            continue

    out = {
        "universe_symbols": used,
        "mis_friction_pct": MIS_FRICTION * 100.0,
        "variants": {
            k: {"in_sample": summarize(v["is_r"], v["is_ret"]), "out_of_sample": summarize(v["oos_r"], v["oos_ret"])}
            for k, v in res_map.items()
        },
    }
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    rep = run_study()
    print(f"Symbols: {rep['universe_symbols']} | MIS Friction: {rep['mis_friction_pct']:.2f}%")
    for k, d in rep["variants"].items():
        ins, oos = d["in_sample"], d["out_of_sample"]
        print(f"\n[{k}]")
        print(f"  IS : {ins['trades']} trades | WR {ins['win_rate']}% {ins['wilson_95']} | PF {ins['profit_factor']} | E(R) {ins['expectancy_r']} {ins['er_ci95']}")
        print(f"  OOS: {oos['trades']} trades | WR {oos['win_rate']}% {oos['wilson_95']} | PF {oos['profit_factor']} | E(R) {oos['expectancy_r']} {oos['er_ci95']}")
