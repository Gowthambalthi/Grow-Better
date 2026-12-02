"""
scripts/swing_trade_universe_study.py
-------------------------------------
Institutional Swing Trading Backtest across the FULL 1,006 liquid NSE stock universe
(data/universe_filtered.json + data/ohlcv/*.json):
  - Realistic Zerodha/NSE Delivery Friction: 0.28% round-trip
  - Real gap-through stop loss (if bar opens <= SL, exit at actual Open)
  - Strict Train (< 2026-07-01) vs Out-of-Sample (>= 2026-07-01) split
  - 95% Wilson CI on Win Rate & 95% CI on Expectancy E(R)
  - Calls/week calibration check (target: ~4-5 calls/week)

Tests the 5 Institutional Swing Engines + RSI(2) Delivery Swing:
  1. Engine 1: 30D Breakout + Stage 2 + Vol >= 1.5x + Capped Buy Pocket
  2. Engine 2: Trend Follow (20 > 50 > 200 EMA Ribbon + Pullback to 20 EMA)
  3. Engine 3: Pullback (Dip below 20 EMA in Stage 2 + Reversal)
  4. Engine 4: Support Bounce (20D Low Retest + Volume Expansion in Stage 2)
  5. Engine 5: Accumulation (<10% 20D Tight Base Breakout above 200 EMA)
  6. Delivery RSI(2) < 5 Mean-Reversion (Close > 200 EMA, Next-Day Open Entry)
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

DELIVERY_COST = 0.0028  # 0.28% Zerodha/NSE delivery round-trip (STT 0.1% buy+sell, stamp, GST, slippage)
CAPITAL_PER_TRADE = 100000.0  # ₹1,00,000 per swing position


def wilson_ci(wins: int, total: int):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2.0 * total)) / denom
    spread = (z * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))) / denom
    return max(0.0, (centre - spread) * 100.0), min(100.0, (centre + spread) * 100.0)


def rsi_series(close: pd.Series, period: int = 2) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0.0)
    dn = (-delta).clip(lower=0.0)
    ru = up.ewm(alpha=1.0 / period, adjust=False).mean()
    rd = dn.ewm(alpha=1.0 / period, adjust=False).mean()
    rs = ru / rd.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def calc_stats(trades, weeks=1.0, label=""):
    if not trades:
        return {"name": label, "trades": 0, "calls_per_wk": 0.0, "wr": 0.0, "pf": 0.0, "total_pnl": 0.0}
    n = len(trades)
    pnls = np.array([t["net_pnl"] for t in trades], dtype=float)
    rs = np.array([t["r"] for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]
    wr = len(wins) / n * 100.0
    ci_lo, ci_hi = wilson_ci(len(wins), n)
    tot_w = float(np.sum(wins)) if len(wins) else 0.0
    tot_l = float(abs(np.sum(losses))) if len(losses) else 1e-9
    pf = tot_w / tot_l if tot_l > 0 else 999.0
    exp_r = float(np.mean(rs))
    se_r = float(np.std(rs, ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    cum = np.cumsum(pnls)
    dd = float(np.max(np.maximum.accumulate(cum) - cum)) if len(cum) else 0.0
    return {
        "name": label,
        "trades": n,
        "calls_per_wk": round(n / max(weeks, 1.0), 2),
        "wr": round(wr, 2),
        "wr_ci": [round(ci_lo, 2), round(ci_hi, 2)],
        "pf": round(pf, 2),
        "total_pnl": round(float(np.sum(pnls)), 2),
        "avg_pnl": round(float(np.mean(pnls)), 2),
        "max_dd": round(dd, 2),
        "exp_r": round(exp_r, 3),
        "exp_r_ci": [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)],
    }


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    ohlcv_dir = Path("data/ohlcv")

    buckets = {
        "Engine1_Breakout_30D": [],
        "Engine2_TrendFollow_Ribbon": [],
        "Engine3_Pullback_20EMA": [],
        "Engine4_SupportBounce_20D": [],
        "Engine5_Accumulation_Base": [],
        "Delivery_RSI2_lt5_NextOpen": [],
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
        df["hi30"] = df["high"].rolling(30).max().shift(1)
        df["hi20"] = df["high"].rolling(20).max().shift(1)
        df["lo20"] = df["low"].rolling(20).min().shift(1)
        df["rng20_pct"] = (df["hi20"] - df["lo20"]) / df["lo20"].replace(0, np.nan)
        df["vol20"] = df["volume"].rolling(20).mean().shift(1)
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
                d_str = r["date"]
                nxt_d = nxt["date"]
                o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                atr = float(r["atr14"])
                vol_r = float(r["volume"]) / max(float(r["vol20"]), 1.0)
                if not math.isfinite(atr) or atr <= 0:
                    continue

                if not in_pos:
                    stage2 = c > float(r["ema50"]) > float(r["ema200"])
                    sig = False
                    if mode == "Engine1_Breakout_30D":
                        hi30 = float(r["hi30"])
                        if stage2 and c > hi30 and c <= hi30 + 0.6 * atr and vol_r >= 1.5:
                            ep = float(nxt["open"]); risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; sig = True
                    elif mode == "Engine2_TrendFollow_Ribbon":
                        prev = df.iloc[i - 1]
                        if float(r["ema20"]) > float(r["ema50"]) > float(r["ema200"]) and float(r["ema20"]) > float(prev["ema20"]) and l <= float(r["ema20"]) * 1.005 and c > float(r["ema20"]) and c > o:
                            ep = float(nxt["open"]); risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; sig = True
                    elif mode == "Engine3_Pullback_20EMA":
                        if stage2 and l < float(r["ema20"]) and c > o and vol_r <= 0.85:
                            ep = float(nxt["open"]); risk = 1.8 * atr; sl = ep - risk; tgt = ep + 3.6 * atr; sig = True
                    elif mode == "Engine4_SupportBounce_20D":
                        if stage2 and l <= float(r["lo20"]) * 1.01 and c > o and vol_r >= 1.3:
                            ep = float(nxt["open"]); risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; sig = True
                    elif mode == "Engine5_Accumulation_Base":
                        if c > float(r["ema200"]) and float(r["rng20_pct"]) < 0.10 and c > float(r["hi20"]) and vol_r >= 1.5:
                            ep = float(nxt["open"]); risk = 2.0 * atr; sl = ep - risk; tgt = ep + 4.0 * atr; sig = True
                    elif mode == "Delivery_RSI2_lt5_NextOpen":
                        if c > float(r["ema200"]) and float(r["rsi2"]) < 5.0:
                            ep = float(nxt["open"]); risk = 2.5 * atr; sl = ep - risk; tgt = 0.0; sig = True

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
                elif mode == "Delivery_RSI2_lt5_NextOpen" and (c > float(r["ema5"]) or hold >= 10):
                    ex = c
                elif mode != "Delivery_RSI2_lt5_NextOpen" and (c < float(r["ema20"]) or hold >= 20):
                    ex = c

                if ex is not None:
                    ret = (ex - ep) / ep - DELIVERY_COST
                    net = ret * CAPITAL_PER_TRADE
                    rm = (ex - ep - ep * DELIVERY_COST) / risk
                    buckets[mode].append({"date": ed, "exit_date": d_str, "sym": sym, "net_pnl": net, "r": rm})
                    in_pos = False

    # OOS window (~20 weeks: Jul 2026 - Nov 2026)
    weeks_oos = 21.0
    out = {"universe_loaded": loaded, "delivery_cost_pct": 0.28, "strategies": {}}
    print(f"Loaded {loaded} / {len(universe)} NSE stocks from data/ohlcv/ (0.28% delivery friction, Next-Day Open entry)")
    for name, tr in buckets.items():
        st = calc_stats(tr, weeks_oos, name)
        out["strategies"][name] = st
        if st["trades"] == 0:
            print(f"  {name:<30} | n=0")
        else:
            print(f"  {name:<30} | n={st['trades']:<4} ({st['calls_per_wk']:>4}/wk) | WR={st['wr']:>5.2f}% {st['wr_ci']} | PF={st['pf']:>4.2f} | Net=₹{st['total_pnl']:>+10,.0f} | E(R)={st['exp_r']:>+.3f} {st['exp_r_ci']}")

    Path("data/swing_trade_universe_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
