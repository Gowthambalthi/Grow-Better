"""
scripts/research_winning_nifty_fno.py
-------------------------------------
Tests 3 structurally sound NIFTY F&O models on 336 5-minute sessions (2025-07-18 to 2026-11-30)
with strict Train (< 2026-07-01) vs Out-of-Sample (>= 2026-07-01) validation:

1. High-Theta Mon/Tue Intraday Iron Condor / Fly (±50 / ±100 short, ±300 hedge, combined MTM SL).
2. Swing Weekly Iron Condor (Enter Thu/Fri 09:45 -> Exit Mon/Tue 14:30, ±250/±300 short, ±550 hedge).
3. NIFTY Swing Trend Futures / Deep-ITM (20 EMA > 50 EMA + VWAP/Breakout multi-day hold).
"""

import json
import math
import sys
from pathlib import Path
from datetime import datetime
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

from backtest_nifty_iron_condor_and_fno import (
    LOT_SIZE,
    COST_PER_LOT_IC,
    bs_price,
    calc_metrics,
    intraday_iv,
    load_nifty_5m_and_vix,
    split_train_oos,
    tte_years,
)


# ---------------------------------------------------------------------------
# Model A: High-Theta 0-DTE / 1-DTE Intraday Iron Condor (Mon & Tue ONLY)
# ---------------------------------------------------------------------------
def run_high_theta_mon_tue_ic(sessions, vix_map, width=100, wing_gap=250, sl_mult=0.85, tgt_pct=0.55):
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        dt_day = datetime.strptime(d_str, "%Y-%m-%d")
        if dt_day.weekday() not in (0, 1):  # Monday (1-DTE) and Tuesday (0-DTE) only
            continue
        is_expiry = (dt_day.weekday() == 1)

        open_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(open_bars) < 2:
            continue
        open_range = float(open_bars["high"].max() - open_bars["low"].min())
        if open_range > 120.0:
            continue

        entry_bar = df[df["time"] == "09:45"]
        if entry_bar.empty:
            continue
        spot0 = float(entry_bar["open"].iloc[0])
        base_vix = vix_map.get(d_str, 13.5)
        atm = int(round(spot0 / 50.0) * 50)

        sc_k, sp_k = atm + width, atm - width
        hc_k, hp_k = sc_k + wing_gap, sp_k - wing_gap

        dt0 = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(dt0)
        iv0 = intraday_iv(base_vix, dt0)

        sc_e = bs_price(spot0, sc_k, T0, iv0, "CE")
        sp_e = bs_price(spot0, sp_k, T0, iv0, "PE")
        hc_e = bs_price(spot0, hc_k, T0, iv0, "CE")
        hp_e = bs_price(spot0, hp_k, T0, iv0, "PE")

        net_credit = (sc_e + sp_e) - (hc_e + hp_e)
        if net_credit * LOT_SIZE < 700.0:
            continue

        hard_exit = "14:00" if is_expiry else "15:10"
        df_after = df[(df["time"] >= "09:45") & (df["time"] <= hard_exit)]
        sl_pts = net_credit * sl_mult
        tgt_pts = net_credit * tgt_pct
        mtm_exit = 0.0
        reason = "TIME_EXIT"

        for idx, row in df_after.iterrows():
            spot_n = float(row["close"])
            dt_n = idx.to_pydatetime()
            T_n = tte_years(dt_n)
            iv_n = intraday_iv(base_vix, dt_n)

            sc_n = bs_price(spot_n, sc_k, T_n, iv_n, "CE")
            sp_n = bs_price(spot_n, sp_k, T_n, iv_n, "PE")
            hc_n = bs_price(spot_n, hc_k, T_n, iv_n, "CE")
            hp_n = bs_price(spot_n, hp_k, T_n, iv_n, "PE")

            mtm_pts = (sc_e - sc_n) + (sp_e - sp_n) + (hc_n - hc_e) + (hp_n - hp_e)
            if mtm_pts >= tgt_pts:
                mtm_exit, reason = mtm_pts, "TARGET"
                break
            if mtm_pts <= -sl_pts:
                mtm_exit, reason = mtm_pts, "SL"
                break
            if row["time"] == df_after["time"].iloc[-1]:
                mtm_exit = mtm_pts

        gross_inr = mtm_exit * LOT_SIZE
        net_inr = gross_inr - COST_PER_LOT_IC
        trades.append({
            "date": d_str,
            "day": dt_day.strftime("%a"),
            "exit_reason": reason,
            "credit_inr": round(net_credit * LOT_SIZE, 2),
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / max(sl_pts * LOT_SIZE, 1500.0), 4),
        })
    return trades


# ---------------------------------------------------------------------------
# Model B: Swing Weekly Iron Condor (Thu/Fri Entry -> Hold to Tue 14:00 Expiry)
# ---------------------------------------------------------------------------
def run_swing_weekly_ic(sessions, vix_map, sigma_mult=1.25, wing_gap=300, sl_mult=1.0, tgt_pct=0.55):
    """
    Enter once per week on Thursday (or Friday if Thu is holiday) at 09:45 AM:
    - Short strikes at ± sigma_mult * Weekly Expected Move (~1.25 * Spot * VIX/100 * sqrt(4/252)).
    - Hedge wings at ±(width + wing_gap).
    - Hold across Fri, Mon, Tue until Target (55% credit), Combined MTM SL (1.0x credit), or Tue 14:00.
    """
    dates = sorted(sessions.keys())
    trades = []
    i = 0
    while i < len(dates):
        d0 = dates[i]
        dt0_day = datetime.strptime(d0, "%Y-%m-%d")
        # Enter on Thursday (weekday 3) or Friday (weekday 4) if we didn't enter Thu
        if dt0_day.weekday() not in (3, 4):
            i += 1
            continue

        df0 = sessions[d0]
        entry_bar = df0[df0["time"] == "09:45"]
        if entry_bar.empty:
            i += 1
            continue

        spot0 = float(entry_bar["open"].iloc[0])
        base_vix = vix_map.get(d0, 13.5)
        wk_move = spot0 * (base_vix / 100.0) * math.sqrt(4.0 / 252.0)
        width = max(200, int(round((wk_move * sigma_mult) / 50.0) * 50))
        atm = int(round(spot0 / 50.0) * 50)
        sc_k, sp_k = atm + width, atm - width
        hc_k, hp_k = sc_k + wing_gap, sp_k - wing_gap

        dt0 = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(dt0)
        iv0 = intraday_iv(base_vix, dt0)

        sc_e = bs_price(spot0, sc_k, T0, iv0, "CE")
        sp_e = bs_price(spot0, sp_k, T0, iv0, "PE")
        hc_e = bs_price(spot0, hc_k, T0, iv0, "CE")
        hp_e = bs_price(spot0, hp_k, T0, iv0, "PE")
        net_credit = (sc_e + sp_e) - (hc_e + hp_e)
        if net_credit * LOT_SIZE < 900.0:
            i += 1
            continue

        sl_pts = net_credit * sl_mult
        tgt_pts = net_credit * tgt_pct
        mtm_exit = 0.0
        reason = "EXPIRY_EXIT"
        exit_date = d0

        # Walk forward across sessions until Tuesday (weekday 1) 14:00 or SL/Target
        j = i
        done = False
        while j < len(dates) and not done:
            dj = dates[j]
            dtj = datetime.strptime(dj, "%Y-%m-%d")
            # Stop if we wrapped past Tuesday (next Wed/Thu)
            if j > i and (dtj - dt0_day).days > 6:
                break
            dfj = sessions[dj]
            if j == i:
                df_walk = dfj[dfj["time"] >= "09:45"]
            elif dtj.weekday() == 1:
                df_walk = dfj[dfj["time"] <= "14:00"]
            else:
                df_walk = dfj

            vix_j = vix_map.get(dj, base_vix)
            for idx, row in df_walk.iterrows():
                spot_n = float(row["close"])
                dt_n = idx.to_pydatetime()
                T_n = tte_years(dt_n)
                iv_n = intraday_iv(vix_j, dt_n)

                sc_n = bs_price(spot_n, sc_k, T_n, iv_n, "CE")
                sp_n = bs_price(spot_n, sp_k, T_n, iv_n, "PE")
                hc_n = bs_price(spot_n, hc_k, T_n, iv_n, "CE")
                hp_n = bs_price(spot_n, hp_k, T_n, iv_n, "PE")

                mtm_pts = (sc_e - sc_n) + (sp_e - sp_n) + (hc_n - hc_e) + (hp_n - hp_e)
                if mtm_pts >= tgt_pts:
                    mtm_exit, reason, exit_date, done = mtm_pts, "TARGET", dj, True
                    break
                if mtm_pts <= -sl_pts:
                    mtm_exit, reason, exit_date, done = mtm_pts, "SL", dj, True
                    break
                if dtj.weekday() == 1 and row["time"] == df_walk["time"].iloc[-1]:
                    mtm_exit, reason, exit_date, done = mtm_pts, "TUE_EXIT", dj, True
                    break
                mtm_exit = mtm_pts
                exit_date = dj
            j += 1

        gross_inr = mtm_exit * LOT_SIZE
        net_inr = gross_inr - COST_PER_LOT_IC
        trades.append({
            "date": d0,
            "exit_date": exit_date,
            "width": width,
            "strikes": f"{sp_k}PE / {sc_k}CE",
            "credit_inr": round(net_credit * LOT_SIZE, 2),
            "exit_reason": reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / max(sl_pts * LOT_SIZE, 2000.0), 4),
        })
        i = max(i + 1, j)
    return trades


# ---------------------------------------------------------------------------
# Model C: Multi-Day NIFTY Futures Swing (Daily EMA20 > EMA50 + 10-Day High)
# ---------------------------------------------------------------------------
def run_nifty_daily_swing_fut(sessions):
    dates = sorted(sessions.keys())
    daily = []
    for d in dates:
        df = sessions[d]
        daily.append({
            "date": d,
            "open": float(df["open"].iloc[0]),
            "high": float(df["high"].max()),
            "low": float(df["low"].min()),
            "close": float(df["close"].iloc[-1]),
        })
    import pandas as pd
    ddf = pd.DataFrame(daily)
    ddf["ema10"] = ddf["close"].ewm(span=10, adjust=False).mean()
    ddf["ema20"] = ddf["close"].ewm(span=20, adjust=False).mean()
    ddf["tr"] = np.maximum(
        ddf["high"] - ddf["low"],
        np.maximum(
            abs(ddf["high"] - ddf["close"].shift(1)),
            abs(ddf["low"] - ddf["close"].shift(1)),
        ),
    )
    ddf["atr"] = ddf["tr"].rolling(14).mean()
    ddf["hi10"] = ddf["high"].rolling(10).max().shift(1)
    ddf["lo10"] = ddf["low"].rolling(10).min().shift(1)

    trades = []
    in_pos = False
    direction = 0
    entry_px = 0.0
    sl_px = 0.0
    entry_date = ""
    risk_pts = 0.0

    for idx in range(25, len(ddf)):
        r = ddf.iloc[idx]
        if not in_pos:
            if r["close"] > r["hi10"] and r["ema10"] > r["ema20"]:
                in_pos, direction, entry_px, entry_date = True, 1, float(r["close"]), r["date"]
                risk_pts = max(float(r["atr"]) * 1.5, 120.0)
                sl_px = entry_px - risk_pts
            elif r["close"] < r["lo10"] and r["ema10"] < r["ema20"]:
                in_pos, direction, entry_px, entry_date = True, -1, float(r["close"]), r["date"]
                risk_pts = max(float(r["atr"]) * 1.5, 120.0)
                sl_px = entry_px + risk_pts
            continue

        if direction == 1:
            sl_px = max(sl_px, float(r["close"]) - float(r["atr"]) * 1.5)
            if r["low"] <= sl_px or r["close"] < r["ema20"]:
                exit_px = sl_px if r["low"] <= sl_px else float(r["close"])
                net_inr = (exit_px - entry_px) * LOT_SIZE - 160.0
                trades.append({"date": entry_date, "exit_date": r["date"], "net_pnl": round(net_inr, 2), "r_mult": round(net_inr / (risk_pts * LOT_SIZE), 4)})
                in_pos = False
        else:
            sl_px = min(sl_px, float(r["close"]) + float(r["atr"]) * 1.5)
            if r["high"] >= sl_px or r["close"] > r["ema20"]:
                exit_px = sl_px if r["high"] >= sl_px else float(r["close"])
                net_inr = (entry_px - exit_px) * LOT_SIZE - 160.0
                trades.append({"date": entry_date, "exit_date": r["date"], "net_pnl": round(net_inr, 2), "r_mult": round(net_inr / (risk_pts * LOT_SIZE), 4)})
                in_pos = False
    return trades


def main():
    sessions, vix_map = load_nifty_5m_and_vix()

    models = [
        ("MonTue_IC_w100_SL0.85", run_high_theta_mon_tue_ic(sessions, vix_map, width=100, wing_gap=250, sl_mult=0.85, tgt_pct=0.55)),
        ("MonTue_IC_w150_SL0.85", run_high_theta_mon_tue_ic(sessions, vix_map, width=150, wing_gap=250, sl_mult=0.85, tgt_pct=0.55)),
        ("Swing_Weekly_IC_1.25sig", run_swing_weekly_ic(sessions, vix_map, sigma_mult=1.25, wing_gap=300, sl_mult=1.0, tgt_pct=0.55)),
        ("Swing_Weekly_IC_1.4sig", run_swing_weekly_ic(sessions, vix_map, sigma_mult=1.40, wing_gap=300, sl_mult=1.0, tgt_pct=0.60)),
        ("Swing_Weekly_IC_1.5sig", run_swing_weekly_ic(sessions, vix_map, sigma_mult=1.50, wing_gap=350, sl_mult=1.1, tgt_pct=0.60)),
        ("NIFTY_Daily_Swing_Fut", run_nifty_daily_swing_fut(sessions)),
    ]

    out = {}
    for name, tr in models:
        trn, oos = split_train_oos(tr)
        m_all = calc_metrics(tr, f"{name}_ALL")
        m_trn = calc_metrics(trn, f"{name}_TRAIN")
        m_oos = calc_metrics(oos, f"{name}_OOS")
        out[name] = {"all": m_all, "train": m_trn, "oos": m_oos, "trades": tr}
        print(f"\n=== {name} ===")
        print("  ALL  :", m_all)
        print("  TRAIN:", m_trn)
        print("  OOS  :", m_oos)

    Path("data/nifty_winning_fno_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
