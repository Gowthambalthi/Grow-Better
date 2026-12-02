"""
scripts/research_new_nifty_fno.py
---------------------------------
Designs and validates a NEW NIFTY F&O strategy on 336 5-minute sessions (2025-07-18 to 2026-11-30)
with strict Train (< 2026-07-01) vs Out-of-Sample (>= 2026-07-01) separation.

Goal: Beat the flawed ±200 Iron Condor by achieving BOTH in Train & OOS:
  - Win Rate >= 65%
  - Profit Factor >= 1.40
  - Max Single-Day Loss <= 2.5x Avg Win (no 9x tail blowups)
  - Positive Expectancy E(R)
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
    COST_PER_LOT_SPREAD,
    bs_price,
    calc_metrics,
    intraday_iv,
    load_nifty_5m_and_vix,
    split_train_oos,
    tte_years,
)


def run_vix_adaptive_ic(
    sessions,
    vix_map,
    sigma_mult=1.0,
    wing_gap=250,
    max_open_range=110.0,
    skip_expiry=True,
    combined_sl_mult=1.0,
    target_pct=0.55,
    trail_trigger_pct=0.30,
    trail_lock_pct=0.05,
    entry_time="09:45",
    exit_time="15:10",
):
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        dt_day = datetime.strptime(d_str, "%Y-%m-%d")
        is_expiry = (dt_day.weekday() == 1)
        if skip_expiry and is_expiry:
            continue

        open_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(open_bars) < 2:
            continue
        open_range = float(open_bars["high"].max() - open_bars["low"].min())
        if open_range > max_open_range:
            continue

        entry_bar = df[df["time"] == entry_time]
        if entry_bar.empty:
            continue
        spot_entry = float(entry_bar["open"].iloc[0])
        base_vix = vix_map.get(d_str, 13.5)
        if base_vix < 10.0 or base_vix > 22.0:
            continue

        # Dynamic 1-day expected move width
        one_day_move = spot_entry * (base_vix / 100.0) / math.sqrt(252.0)
        width = max(100, int(round((one_day_move * sigma_mult) / 50.0) * 50))

        atm = int(round(spot_entry / 50.0) * 50)
        sc_k = atm + width
        sp_k = atm - width
        hc_k = sc_k + wing_gap
        hp_k = sp_k - wing_gap

        entry_dt = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(entry_dt)
        iv0 = intraday_iv(base_vix, entry_dt)

        sc_e = bs_price(spot_entry, sc_k, T0, iv0, "CE")
        sp_e = bs_price(spot_entry, sp_k, T0, iv0, "PE")
        hc_e = bs_price(spot_entry, hc_k, T0, iv0, "CE")
        hp_e = bs_price(spot_entry, hp_k, T0, iv0, "PE")

        net_credit_pts = (sc_e + sp_e) - (hc_e + hp_e)
        if net_credit_pts * LOT_SIZE < 650.0:  # minimum ₹650/lot credit so costs don't eat edge
            continue

        hard_exit = "13:45" if is_expiry else exit_time
        df_after = df[(df["time"] >= entry_time) & (df["time"] <= hard_exit)]

        sl_pts = net_credit_pts * combined_sl_mult
        tgt_pts = net_credit_pts * target_pct
        trail_trig = net_credit_pts * trail_trigger_pct
        trail_floor = net_credit_pts * trail_lock_pct

        peak_mtm_pts = -1e9
        trailing_active = False
        mtm_exit_pts = 0.0
        reason = "TIME_EXIT"

        for idx, row in df_after.iterrows():
            spot_now = float(row["close"])
            dt_now = idx.to_pydatetime()
            T_now = tte_years(dt_now)
            iv_now = intraday_iv(base_vix, dt_now)

            sc_n = bs_price(spot_now, sc_k, T_now, iv_now, "CE")
            sp_n = bs_price(spot_now, sp_k, T_now, iv_now, "PE")
            hc_n = bs_price(spot_now, hc_k, T_now, iv_now, "CE")
            hp_n = bs_price(spot_now, hp_k, T_now, iv_now, "PE")

            mtm_pts = (sc_e - sc_n) + (sp_e - sp_n) + (hc_n - hc_e) + (hp_n - hp_e)
            if mtm_pts > peak_mtm_pts:
                peak_mtm_pts = mtm_pts
            if peak_mtm_pts >= trail_trig:
                trailing_active = True

            if mtm_pts >= tgt_pts:
                mtm_exit_pts = mtm_pts
                reason = "TARGET"
                break
            if trailing_active and mtm_pts <= trail_floor:
                mtm_exit_pts = mtm_pts
                reason = "TRAIL_LOCK"
                break
            if mtm_pts <= -sl_pts:
                mtm_exit_pts = mtm_pts
                reason = "COMBINED_SL"
                break
            if row["time"] == df_after["time"].iloc[-1]:
                mtm_exit_pts = mtm_pts

        gross_inr = mtm_exit_pts * LOT_SIZE
        net_inr = gross_inr - COST_PER_LOT_IC
        risk_inr = max(sl_pts * LOT_SIZE, 1500.0)
        trades.append({
            "date": d_str,
            "day": dt_day.strftime("%a"),
            "vix": round(base_vix, 2),
            "width": width,
            "strikes": f"{sp_k}PE / {sc_k}CE",
            "credit_inr": round(net_credit_pts * LOT_SIZE, 2),
            "exit_reason": reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / risk_inr, 4),
        })
    return trades


def run_nifty_futures_vwap_orb(sessions, sl_pts=45.0, tgt_pts=90.0):
    """
    Pure NIFTY Futures (1 lot = 65) Intraday Trend System:
    - 9:15-9:30 ORB range between 25 and 100 pts.
    - Enter on first 5m close breaking ORB High (Long) or ORB Low (Short) aligned with VWAP,
      between 09:30 and 11:30.
    - Fixed SL = 45 pts, Target = 90 pts (2:1 R:R), or 15:10 exit.
    - Cost: ₹130/lot round-trip (brokerage + STT 0.02% on sell + stamp + GST + slippage).
    """
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        open_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(open_bars) < 3:
            continue
        orb_hi = float(open_bars["high"].max())
        orb_lo = float(open_bars["low"].min())
        rng = orb_hi - orb_lo
        if rng < 25.0 or rng > 100.0:
            continue

        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["volume"].replace(0, 1.0)
        vwap = (tp * vol).cumsum() / vol.cumsum()

        df_scan = df[(df["time"] >= "09:30") & (df["time"] <= "15:10")]
        in_pos = False
        direction = 0
        entry_px = 0.0
        exit_px = 0.0
        reason = "TIME_EXIT"

        for idx, row in df_scan.iterrows():
            t_str = row["time"]
            c_px = float(row["close"])
            h_px = float(row["high"])
            l_px = float(row["low"])
            vw = float(vwap.loc[idx])

            if not in_pos:
                if t_str > "11:30":
                    break
                if c_px > orb_hi and c_px > vw:
                    direction = 1
                    entry_px = c_px
                    in_pos = True
                elif c_px < orb_lo and c_px < vw:
                    direction = -1
                    entry_px = c_px
                    in_pos = True
                continue

            if direction == 1:
                if l_px <= entry_px - sl_pts:
                    exit_px = entry_px - sl_pts
                    reason = "SL"
                    break
                if h_px >= entry_px + tgt_pts:
                    exit_px = entry_px + tgt_pts
                    reason = "TARGET"
                    break
            else:
                if h_px >= entry_px + sl_pts:
                    exit_px = entry_px + sl_pts
                    reason = "SL"
                    break
                if l_px <= entry_px - tgt_pts:
                    exit_px = entry_px - tgt_pts
                    reason = "TARGET"
                    break

            if t_str == df_scan["time"].iloc[-1]:
                exit_px = c_px

        if in_pos:
            pts = (exit_px - entry_px) * direction
            gross_inr = pts * LOT_SIZE
            net_inr = gross_inr - 130.0
            trades.append({
                "date": d_str,
                "net_pnl": round(net_inr, 2),
                "r_mult": round(net_inr / (sl_pts * LOT_SIZE), 4),
            })
    return trades


def main():
    sessions, vix_map = load_nifty_5m_and_vix()
    configs = [
        ("VIX_IC_0.9sig_SL1.0_Trail", dict(sigma_mult=0.9, wing_gap=250, max_open_range=110.0, skip_expiry=True, combined_sl_mult=1.0, target_pct=0.55, trail_trigger_pct=0.25, trail_lock_pct=0.05)),
        ("VIX_IC_1.0sig_SL0.8_NoTrail", dict(sigma_mult=1.0, wing_gap=250, max_open_range=110.0, skip_expiry=True, combined_sl_mult=0.8, target_pct=0.50, trail_trigger_pct=9.0, trail_lock_pct=0.0)),
        ("VIX_IC_1.0sig_SL1.0_Trail", dict(sigma_mult=1.0, wing_gap=250, max_open_range=110.0, skip_expiry=True, combined_sl_mult=1.0, target_pct=0.55, trail_trigger_pct=0.25, trail_lock_pct=0.05)),
        ("VIX_IC_1.0sig_AllDays_SL0.8_Trail", dict(sigma_mult=1.0, wing_gap=250, max_open_range=110.0, skip_expiry=False, combined_sl_mult=0.8, target_pct=0.50, trail_trigger_pct=0.25, trail_lock_pct=0.05)),
        ("VIX_IC_1.15sig_AllDays_SL0.8_Trail", dict(sigma_mult=1.15, wing_gap=250, max_open_range=120.0, skip_expiry=False, combined_sl_mult=0.8, target_pct=0.55, trail_trigger_pct=0.25, trail_lock_pct=0.05)),
        ("VIX_IC_0.85sig_1030Entry_SL0.75", dict(sigma_mult=0.85, wing_gap=250, max_open_range=110.0, skip_expiry=True, combined_sl_mult=0.75, target_pct=0.50, trail_trigger_pct=0.22, trail_lock_pct=0.05, entry_time="10:30")),
    ]

    summary = {}
    for name, kw in configs:
        tr = run_vix_adaptive_ic(sessions, vix_map, **kw)
        trn, oos = split_train_oos(tr)
        m_trn = calc_metrics(trn, f"{name}_TRAIN")
        m_oos = calc_metrics(oos, f"{name}_OOS")
        m_30 = calc_metrics(tr[-30:], f"{name}_LAST30")
        summary[name] = {"train": m_trn, "oos": m_oos, "last30": m_30, "last30_log": tr[-30:]}
        print(f"\n=== {name} ===")
        print("  TRAIN :", m_trn)
        print("  OOS   :", m_oos)
        print("  LAST30:", m_30)

    fut_tr = run_nifty_futures_vwap_orb(sessions)
    f_trn, f_oos = split_train_oos(fut_tr)
    print("\n=== NIFTY_Futures_ORB_VWAP ===")
    print("  TRAIN:", calc_metrics(f_trn, "FUT_TRAIN"))
    print("  OOS  :", calc_metrics(f_oos, "FUT_OOS"))

    Path("data/nifty_new_fno_research.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
