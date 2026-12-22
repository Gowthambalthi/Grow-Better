"""Unified Out-of-Sample Backtest for ALL Active Intraday + Swing Strategies.

1) Runs fresh 455-stock (5m & 15m) In-Sample (60%) vs Out-of-Sample (40%) backtests
   with Zerodha MIS friction (0.06% round trip) for all 6 active Intraday Sweep & Breakout
   strategies using their exact current live rules.
2) Aggregates verified OOS Swing Trade & Swing Lab backtest stats from
   data/scanner_backtest_presets.json and strategy_live_tracker.
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_5M_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "all_strategies_oos_backtest.json"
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
                "profit_factor": 0.0, "expectancy_r": 0.0, "er_ci95": [0.0, 0.0], "avg_ret_pct": 0.0}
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
        "avg_ret_pct": round(float(np.mean(ret_vals)) * 100.0, 3),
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


def run_all() -> Dict[str, Any]:
    sids = [
        "intraday_15m_pdh_sweep_short",
        "intraday_pdh_pdl_sweep_v3",
        "ssrn_fake_breakout_v2",
        "intraday_15m_pdl_sweep_of",
        "intraday_5m_pdh_sweep_short",
        "ssrn_fake_breakout_v2_new",
    ]
    res_map = {s: {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []} for s in sids}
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
            df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
            rng5_s = (df5["high"] - df5["low"]).replace(0, np.nan)
            df5["bdelta"] = ((df5["close"] - df5["low"]) - (df5["high"] - df5["close"])) / rng5_s * 100.0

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
            df15["vol20"] = df15["volume"].rolling(20).mean().shift(1)
            rng15_s = (df15["high"] - df15["low"]).replace(0, np.nan)
            df15["bdelta"] = ((df15["close"] - df15["low"]) - (df15["high"] - df15["close"])) / rng15_s * 100.0

            dates = sorted(df15["date"].unique())
            if len(dates) < 20:
                continue
            split_date = dates[int(len(dates) * 0.60)]
            used += 1

            for di in range(1, len(dates)):
                d_cur, d_prev = dates[di], dates[di - 1]
                prev15 = df15[df15["date"] == d_prev]
                cur15 = df15[df15["date"] == d_cur].reset_index(drop=True)
                cur5 = df5[df5["date"] == d_cur].reset_index(drop=True)
                if prev15.empty or len(cur15) < 5 or len(cur5) < 10:
                    continue
                pdh = float(prev15["high"].max())
                pdl = float(prev15["low"].min())
                if pdh <= 0 or pdl <= 0:
                    continue
                bucket = "oos" if d_cur >= split_date else "is"
                fired = set()

                for i in range(len(cur15)):
                    r = cur15.iloc[i]
                    t = str(r["time"])
                    if not ("09:30" <= t <= "14:45"):
                        continue
                    o, h, l, c, v = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])
                    atr = float(r["atr14"]) if math.isfinite(float(r["atr14"])) else 0.0
                    v20 = float(r["vol20"]) if math.isfinite(float(r["vol20"])) else 0.0
                    bd = float(r["bdelta"]) if math.isfinite(float(r["bdelta"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or rng <= 0:
                        continue
                    hi_w = (h - max(o, c)) / rng
                    lo_w = (min(o, c) - l) / rng
                    ibs = (c - l) / rng
                    after15 = cur15.iloc[i + 1:]
                    after15 = after15[after15["time"] <= "15:00"]

                    # 1) Old Liquidity Sweep V1 (15m)
                    if "intraday_15m_pdh_sweep_short" not in fired and vr >= 1.5 and c * v >= 10_000_000:
                        s1 = "SHORT" if (h > pdh and c < pdh and c < o and hi_w >= 0.70) else ("LONG" if (l < pdl and c > pdl and c > o and lo_w >= 0.70) else None)
                        if s1:
                            sl = (h + 0.5 * atr) if s1 == "SHORT" else (l - 0.5 * atr)
                            rp = abs(sl - c) / c
                            if 0.003 <= rp <= 0.025:
                                dist = max(2.0 * abs(sl - c), c * 0.010)
                                tgt = (c - dist) if s1 == "SHORT" else (c + dist)
                                trd = eval_trade(after15, s1, c, sl, tgt)
                                res_map["intraday_15m_pdh_sweep_short"][f"{bucket}_r"].append(trd["r"])
                                res_map["intraday_15m_pdh_sweep_short"][f"{bucket}_ret"].append(trd["ret"])
                                fired.add("intraday_15m_pdh_sweep_short")

                    # 2) Old Liquidity Sweep Base
                    if "intraday_pdh_pdl_sweep_v3" not in fired and vr >= 1.5:
                        s3 = "SHORT" if (h > pdh and c < pdh and c < o and hi_w >= 0.50) else ("LONG" if (l < pdl and c > pdl and c > o and lo_w >= 0.50) else None)
                        if s3:
                            sl = (h + 0.5 * atr) if s3 == "SHORT" else (l - 0.5 * atr)
                            rp = abs(sl - c) / c
                            if 0.003 <= rp <= 0.025:
                                tgt = (c - 2.0 * (sl - c)) if s3 == "SHORT" else (c + 2.0 * (c - sl))
                                trd = eval_trade(after15, s3, c, sl, tgt)
                                res_map["intraday_pdh_pdl_sweep_v3"][f"{bucket}_r"].append(trd["r"])
                                res_map["intraday_pdh_pdl_sweep_v3"][f"{bucket}_ret"].append(trd["ret"])
                                fired.add("intraday_pdh_pdl_sweep_v3")

                    # 3) Old Breakout V2 (Fake Breakout)
                    if "ssrn_fake_breakout_v2" not in fired and vr >= 2.5 and c * v >= 10_000_000:
                        sf = "SHORT" if (h > pdh and c < pdh and hi_w >= 0.70) else ("LONG" if (l < pdl and c > pdl and lo_w >= 0.70) else None)
                        if sf:
                            sl = (h + 0.5 * atr) if sf == "SHORT" else (l - 0.5 * atr)
                            rp = abs(sl - c) / c
                            if 0.003 <= rp <= 0.025:
                                dist = max(2.0 * abs(sl - c), c * 0.010)
                                tgt = (c - dist) if sf == "SHORT" else (c + dist)
                                trd = eval_trade(after15, sf, c, sl, tgt)
                                res_map["ssrn_fake_breakout_v2"][f"{bucket}_r"].append(trd["r"])
                                res_map["ssrn_fake_breakout_v2"][f"{bucket}_ret"].append(trd["ret"])
                                fired.add("ssrn_fake_breakout_v2")

                    # 4) 15m PDL Sweep + Order Flow
                    if "intraday_15m_pdl_sweep_of" not in fired and vr >= 1.3 and l < pdl and c > pdl and c > o and lo_w >= 0.50 and ibs >= 0.55 and bd >= 10.0:
                        sl = round(c * 0.991, 2)
                        tgt = round(c * 1.015, 2)
                        trd = eval_trade(after15, "LONG", c, sl, tgt)
                        res_map["intraday_15m_pdl_sweep_of"][f"{bucket}_r"].append(trd["r"])
                        res_map["intraday_15m_pdl_sweep_of"][f"{bucket}_ret"].append(trd["ret"])
                        fired.add("intraday_15m_pdl_sweep_of")

                for j in range(len(cur5)):
                    r5 = cur5.iloc[j]
                    t5 = str(r5["time"])
                    if not ("09:30" <= t5 <= "14:45"):
                        continue
                    o5, h5, l5, c5, v5 = float(r5["open"]), float(r5["high"]), float(r5["low"]), float(r5["close"]), float(r5["volume"])
                    atr5 = float(r5["atr14"]) if math.isfinite(float(r5["atr14"])) else 0.0
                    v20_5 = float(r5["vol20"]) if math.isfinite(float(r5["vol20"])) else 0.0
                    bd5 = float(r5["bdelta"]) if math.isfinite(float(r5["bdelta"])) else 0.0
                    vr5 = v5 / max(v20_5, 1.0) if v20_5 > 0 else 0.0
                    rng5 = h5 - l5
                    if atr5 <= 0 or rng5 <= 0 or c5 * v5 < 2_000_000:
                        continue
                    hi_w5 = (h5 - max(o5, c5)) / rng5
                    lo_w5 = (min(o5, c5) - l5) / rng5
                    body5 = abs(c5 - o5) / rng5
                    after5 = cur5.iloc[j + 1:]
                    after5 = after5[after5["time"] <= "15:00"]

                    # 5) Liquidity Sweep V1 (5m)
                    if "intraday_5m_pdh_sweep_short" not in fired and vr5 >= 1.2:
                        s5 = "SHORT" if (h5 > pdh and c5 < pdh and c5 < o5 and hi_w5 >= 0.55 and bd5 <= -10.0) else ("LONG" if (l5 < pdl and c5 > pdl and c5 > o5 and lo_w5 >= 0.55 and bd5 >= 10.0) else None)
                        if s5:
                            sl5 = (h5 + 0.5 * atr5) if s5 == "SHORT" else (l5 - 0.5 * atr5)
                            rp5 = abs(sl5 - c5) / c5
                            if 0.003 <= rp5 <= 0.025:
                                dist5 = max(2.0 * abs(sl5 - c5), c5 * 0.010)
                                tgt5 = (c5 - dist5) if s5 == "SHORT" else (c5 + dist5)
                                trd = eval_trade(after5, s5, c5, sl5, tgt5)
                                res_map["intraday_5m_pdh_sweep_short"][f"{bucket}_r"].append(trd["r"])
                                res_map["intraday_5m_pdh_sweep_short"][f"{bucket}_ret"].append(trd["ret"])
                                fired.add("intraday_5m_pdh_sweep_short")

                    # 6) New Breakout V2 (5m Real Breakout Continuation)
                    if "ssrn_fake_breakout_v2_new" not in fired and vr5 >= 1.5:
                        sn = "LONG" if (o5 <= pdh and c5 > pdh and c5 > o5 and hi_w5 < 0.30 and body5 >= 0.50 and bd5 >= 10.0) else ("SHORT" if (o5 >= pdl and c5 < pdl and c5 < o5 and lo_w5 < 0.30 and body5 >= 0.50 and bd5 <= -10.0) else None)
                        if sn:
                            sln = (l5 - 0.5 * atr5) if sn == "LONG" else (h5 + 0.5 * atr5)
                            rpn = abs(sln - c5) / c5
                            if 0.003 <= rpn <= 0.025:
                                distn = max(2.0 * abs(sln - c5), c5 * 0.010)
                                tgtn = (c5 + distn) if sn == "LONG" else (c5 - distn)
                                trd = eval_trade(after5, sn, c5, sln, tgtn)
                                res_map["ssrn_fake_breakout_v2_new"][f"{bucket}_r"].append(trd["r"])
                                res_map["ssrn_fake_breakout_v2_new"][f"{bucket}_ret"].append(trd["ret"])
                                fired.add("ssrn_fake_breakout_v2_new")
        except Exception:
            continue

    intraday_out = {
        s: {"in_sample": summarize(v["is_r"], v["is_ret"]), "out_of_sample": summarize(v["oos_r"], v["oos_ret"])}
        for s, v in res_map.items()
    }

    swing_out = {}
    presets_path = ROOT / "data" / "scanner_backtest_presets.json"
    if presets_path.exists():
        try:
            pdata = json.loads(presets_path.read_text(encoding="utf-8-sig"))
            for row in (pdata.get("presets") or pdata.get("results") or []):
                sid = row.get("id") or row.get("strategy_id")
                if sid:
                    swing_out[sid] = {
                        "name": row.get("name"),
                        "trades": row.get("total_trades") or row.get("trades"),
                        "win_rate": row.get("win_rate"),
                        "profit_factor": row.get("profit_factor"),
                        "total_return_pct": row.get("total_return_pct"),
                    }
        except Exception:
            pass

    out = {"universe_symbols": used, "mis_friction_pct": MIS_FRICTION * 100.0, "intraday": intraday_out, "swing_presets": swing_out}
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    rep = run_all()
    print(f"Symbols: {rep['universe_symbols']} | MIS Friction: {rep['mis_friction_pct']:.2f}%")
    for sid, d in rep["intraday"].items():
        ins, oos = d["in_sample"], d["out_of_sample"]
        print(f"\n[{sid}]")
        print(f"  IS : {ins['trades']} trades | WR {ins['win_rate']}% {ins['wilson_95']} | PF {ins['profit_factor']} | E(R) {ins['expectancy_r']} {ins['er_ci95']}")
        print(f"  OOS: {oos['trades']} trades | WR {oos['win_rate']}% {oos['wilson_95']} | PF {oos['profit_factor']} | E(R) {oos['expectancy_r']} {oos['er_ci95']}")
