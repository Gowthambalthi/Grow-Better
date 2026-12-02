"""
scripts/calibrate_swing_4_to_5_weekly.py
----------------------------------------
Calibrates Swing Trade systems on the FULL 1,006 NSE stock universe (data/ohlcv/*.json)
to hit GEMINI.md's strict 4-5 calls/week target (~85-110 trades in 21 weeks),
with 0.28% Zerodha delivery cost and Next-Day Open entry.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

from swing_trade_universe_study import DELIVERY_COST, CAPITAL_PER_TRADE, calc_stats, rsi_series


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    ohlcv_dir = Path("data/ohlcv")

    buckets = {
        "1_Swing_Stage2_RSI2_lt2_Turn15Cr": [],
        "2_Swing_Stage2_RSI2_lt3.5_Turn25Cr": [],
        "3_Swing_Engine1_RS_Leader_Vol2x": [],
        "4_Swing_Engine5_Tight8_RS_Vol1.8x": [],
    }

    loaded = 0
    for sym in universe:
        p = ohlcv_dir / f"{sym}.json"
        if not p.exists():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            candles = raw.get("candles", raw) if isinstance(raw, dict) else raw
            if not isinstance(candles, list) or len(candles) < 220:
                continue
            df = pd.DataFrame(candles, columns=["ts", "open", "high", "low", "close", "volume"][:len(candles[0])])
            for c in ["open", "high", "low", "close", "volume"]:
                if c in df.columns:
                    df[c] = pd.to_numeric(df[c], errors="coerce")
            df = df.dropna(subset=["open", "high", "low", "close"]).reset_index(drop=True)
            if len(df) < 220:
                continue
        except Exception:
            continue

        loaded += 1
        df["date"] = df["ts"].astype(str).str[:10]
        df["ema5"] = df["close"].ewm(span=5, adjust=False).mean()
        df["ema20"] = df["close"].ewm(span=20, adjust=False).mean()
        df["ema50"] = df["close"].ewm(span=50, adjust=False).mean()
        df["ema200"] = df["close"].ewm(span=200, adjust=False).mean()
        df["rsi2"] = rsi_series(df["close"], 2)
        df["ret63"] = df["close"].pct_change(63)
        df["hi30"] = df["high"].rolling(30).max().shift(1)
        df["hi20"] = df["high"].rolling(20).max().shift(1)
        df["lo20"] = df["low"].rolling(20).min().shift(1)
        df["rng20_pct"] = (df["hi20"] - df["lo20"]) / df["lo20"].replace(0, np.nan)
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
        df["tv20_cr"] = (df["close"] * df["volume"]).rolling(20).mean().shift(1) / 1e7
        df["tr"] = np.maximum(
            df["high"] - df["low"],
            np.maximum((df["high"] - df["close"].shift(1)).abs(), (df["low"] - df["close"].shift(1)).abs()),
        )
        df["atr14"] = df["tr"].rolling(14).mean()

        for mode in buckets.keys():
            in_pos = False
            ep = sl = tgt = risk = 0.0
            ed = ""
            hold = 0
            for i in range(205, len(df) - 1):
                r = df.iloc[i]
                nxt = df.iloc[i + 1]
                d_str, nxt_d = r["date"], nxt["date"]
                o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                atr = float(r["atr14"])
                vol_r = float(r["volume"]) / max(float(r["vol20"]), 1.0)
                tv_cr = float(r["tv20_cr"]) if math.isfinite(float(r["tv20_cr"])) else 0.0
                ret63 = float(r["ret63"]) if math.isfinite(float(r["ret63"])) else 0.0
                if not math.isfinite(atr) or atr <= 0:
                    continue

                if not in_pos:
                    stage2 = c > float(r["ema50"]) > float(r["ema200"])
                    sig = False
                    if mode == "1_Swing_Stage2_RSI2_lt2_Turn15Cr":
                        if stage2 and float(r["rsi2"]) < 2.0 and tv_cr >= 15.0:
                            ep = float(nxt["open"]); risk = 2.5 * atr; sl = ep - risk; tgt = 0.0; sig = True
                    elif mode == "2_Swing_Stage2_RSI2_lt3.5_Turn25Cr":
                        if stage2 and float(r["rsi2"]) < 3.5 and tv_cr >= 25.0:
                            ep = float(nxt["open"]); risk = 2.5 * atr; sl = ep - risk; tgt = 0.0; sig = True
                    elif mode == "3_Swing_Engine1_RS_Leader_Vol2x":
                        hi30 = float(r["hi30"])
                        if stage2 and ret63 >= 0.15 and tv_cr >= 15.0 and c > hi30 and c <= hi30 + 0.5 * atr and vol_r >= 2.0:
                            ep = float(nxt["open"]); risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; sig = True
                    elif mode == "4_Swing_Engine5_Tight8_RS_Vol1.8x":
                        if stage2 and ret63 >= 0.10 and tv_cr >= 10.0 and float(r["rng20_pct"]) < 0.08 and c > float(r["hi20"]) and vol_r >= 1.8:
                            ep = float(nxt["open"]); risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; sig = True

                    if sig and ep > 0:
                        ed = nxt_d
                        hold = 0
                        in_pos = True
                    continue

                hold += 1
                ex = None
                if o <= sl:
                    ex = o
                elif l <= sl:
                    ex = sl
                elif tgt > 0 and o >= tgt:
                    ex = o
                elif tgt > 0 and h >= tgt:
                    ex = tgt
                elif "RSI2" in mode and (c > float(r["ema5"]) or hold >= 10):
                    ex = c
                elif "RSI2" not in mode and (c < float(r["ema20"]) or hold >= 20):
                    ex = c

                if ex is not None:
                    ret = (ex - ep) / ep - DELIVERY_COST
                    net = ret * CAPITAL_PER_TRADE
                    rm = (ex - ep - ep * DELIVERY_COST) / risk
                    buckets[mode].append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})
                    in_pos = False

    weeks = 21.0
    out = {"universe_loaded": loaded, "strategies": {}}
    print(f"Calibrated Swing Trade Study ({loaded} NSE stocks, 0.28% delivery cost, Next-Day Open):")
    for name, tr in buckets.items():
        st = calc_stats(tr, weeks, name)
        out["strategies"][name] = st
        if st["trades"] == 0:
            print(f"  {name:<36} | n=0")
        else:
            print(f"  {name:<36} | n={st['trades']:<3} ({st['calls_per_wk']:>4}/wk) | WR={st['wr']:>5.2f}% {st['wr_ci']} | PF={st['pf']:>4.2f} | Net=₹{st['total_pnl']:>+9,.0f} | E(R)={st['exp_r']:>+.3f} {st['exp_r_ci']}")

    Path("data/swing_calibrated_4_5_wk.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
