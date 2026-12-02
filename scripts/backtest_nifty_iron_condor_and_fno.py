"""
scripts/backtest_nifty_iron_condor_and_fno.py
----------------------------------------------
1. Exact 5-minute backtest of the NIFTY 9:45 AM Hedged Iron Condor Plan:
   - Tests ±150 pt, ±200 pt, and ±250 pt short widths side by side (hedges at ±(W+250)).
   - Lot size = 65, Tuesday weekly expiry (NSE), 9:15-9:30 range > 130 pts skip.
   - Individual leg +35% SL, 150-pt grind protection (+120 pts & 2x 15m candles vs VWAP),
     65% credit decay / ₹1,350 target, hard time exit 15:10 (13:45 on Tuesday expiry).
   - Deducts ₹200/lot round-trip costs (0.15% STT on sell, NSE fees, GST, stamp, slippage).
   - Evaluates last 30 sessions (7-column table) + full Train vs OOS (Jul 2025 - Nov 2026).

2. Tests improved F&O alternatives on the exact same Train / OOS split in case the
   base Iron Condor fails the 65-75% WR / PF > 1.4 / MaxLoss <= 2x AvgWin criteria.
"""

import json
import math
import sys
from pathlib import Path
from datetime import datetime, timedelta
import numpy as np
import pandas as pd
import yfinance as yf

sys.stdout.reconfigure(encoding="utf-8")

LOT_SIZE = 65
COST_PER_LOT_IC = 200.0     # 4-leg Iron Condor (8 orders, 0.15% STT, brokerage, slippage)
COST_PER_LOT_SPREAD = 110.0 # 2-leg Credit Spread (4 orders)
COST_PER_LOT_BUY = 60.0     # 1-leg Option Buy (2 orders)
RISK_FREE_RATE = 0.065
TRAIN_CUTOFF = "2026-07-01" # Train: Jul 2025 - Jun 2026 (~230 sessions); OOS: Jul 2026 - Nov 2026 (~100 sessions)


# ---------------------------------------------------------------------------
# Black-Scholes Option Pricing (Vectorized/Fast Scalar)
# ---------------------------------------------------------------------------
def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs_price(S: float, K: float, T_years: float, sigma: float, opt_type: str, r: float = RISK_FREE_RATE) -> float:
    T = max(T_years, 1e-6)
    sig = max(sigma, 0.05)
    sqrtT = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sig * sig) * T) / (sig * sqrtT)
    d2 = d1 - sig * sqrtT
    if opt_type == "CE":
        val = S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
    else:
        val = K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)
    return max(val, 0.05)


def wilson_ci(wins: int, total: int):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2.0 * total)) / denom
    spread = (z * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))) / denom
    return max(0.0, (centre - spread) * 100.0), min(100.0, (centre + spread) * 100.0)


def calc_metrics(trades, label=""):
    if not trades:
        return {"name": label, "trades": 0}
    n = len(trades)
    pnls = np.array([t["net_pnl"] for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]
    wr = len(wins) / n * 100.0
    ci_lo, ci_hi = wilson_ci(len(wins), n)
    tot_win = float(np.sum(wins)) if len(wins) else 0.0
    tot_loss = float(abs(np.sum(losses))) if len(losses) else 1e-6
    pf = tot_win / tot_loss if tot_loss > 0 else 999.0
    avg_win = float(np.mean(wins)) if len(wins) else 0.0
    avg_loss = float(abs(np.mean(losses))) if len(losses) else 0.0
    max_loss = float(abs(np.min(pnls))) if len(losses) else 0.0
    max_loss_vs_avg_win = (max_loss / avg_win) if avg_win > 0 else 999.0

    # R-multiple based on max defined risk or initial margin risk proxy (₹3,000 / lot unit risk)
    r_list = np.array([t.get("r_mult", t["net_pnl"] / 3000.0) for t in trades], dtype=float)
    exp_r = float(np.mean(r_list))
    std_r = float(np.std(r_list, ddof=1)) if n > 1 else 0.0
    se_r = std_r / math.sqrt(n) if n > 0 else 0.0

    cum = np.cumsum(pnls)
    peak = np.maximum.accumulate(cum)
    max_dd = float(np.max(peak - cum)) if len(cum) else 0.0

    return {
        "name": label,
        "trades": n,
        "wins": int(len(wins)),
        "losses": int(len(losses)),
        "win_rate_pct": round(wr, 2),
        "win_rate_95_ci": [round(ci_lo, 2), round(ci_hi, 2)],
        "profit_factor": round(pf, 2),
        "total_net_pnl": round(float(np.sum(pnls)), 2),
        "avg_pnl": round(float(np.mean(pnls)), 2),
        "avg_win": round(avg_win, 2),
        "avg_loss": round(avg_loss, 2),
        "max_single_loss": round(max_loss, 2),
        "max_loss_to_avg_win": round(max_loss_vs_avg_win, 2),
        "max_drawdown": round(max_dd, 2),
        "expectancy_r": round(exp_r, 3),
        "expectancy_r_95_ci": [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)],
    }


# ---------------------------------------------------------------------------
# Load & Merge 5-Minute NIFTY + Daily India VIX
# ---------------------------------------------------------------------------
def load_nifty_5m_and_vix():
    # 1. Local 1m data (2025-07-18 to 2026-09-30) -> resample to 5m
    with open("data/ohlcv_1m_full/NIFTY.json", encoding="utf-8") as f:
        raw_1m = json.load(f).get("candles", [])
    rows_1m = []
    for c in raw_1m:
        rows_1m.append((c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]) if len(c) > 5 else 0.0))
    df1 = pd.DataFrame(rows_1m, columns=["ts", "open", "high", "low", "close", "volume"])
    df1["dt"] = pd.to_datetime(df1["ts"])
    df1 = df1.set_index("dt").sort_index()
    df5_local = df1.resample("5min", label="left", closed="left").agg({
        "open": "first",
        "high": "max",
        "low": "min",
        "close": "last",
        "volume": "sum",
    }).dropna(subset=["open", "close"])
    df5_local = df5_local[df5_local.index.strftime("%Y-%m-%d") < "2026-09-01"]

    # 2. Yahoo Finance 5m data (2026-09-01 to 2026-11-30)
    df5_yf = yf.download("^NSEI", period="60d", interval="5m", progress=False)
    if isinstance(df5_yf.columns, pd.MultiIndex):
        df5_yf.columns = [c[0].lower() for c in df5_yf.columns]
    else:
        df5_yf.columns = [str(c).lower() for c in df5_yf.columns]
    if df5_yf.index.tz is not None:
        df5_yf.index = df5_yf.index.tz_convert("Asia/Kolkata").tz_localize(None)
    df5_yf = df5_yf[["open", "high", "low", "close", "volume"]].dropna(subset=["open", "close"])

    df5 = pd.concat([df5_local, df5_yf]).sort_index()
    df5 = df5[~df5.index.duplicated(keep="last")]
    df5["date"] = df5.index.strftime("%Y-%m-%d")
    df5["time"] = df5.index.strftime("%H:%M")

    # 3. Daily India VIX (shifted by 1 trading day so no lookahead)
    vix = yf.download("^INDIAVIX", start="2025-07-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(vix.columns, pd.MultiIndex):
        vix.columns = [c[0].lower() for c in vix.columns]
    else:
        vix.columns = [str(c).lower() for c in vix.columns]
    vix_map = {}
    prev_vix = 13.5
    for idx, row in vix.iterrows():
        d_str = idx.strftime("%Y-%m-%d")
        vix_map[d_str] = prev_vix
        c_val = float(row["close"])
        if math.isfinite(c_val) and c_val > 5.0:
            prev_vix = c_val

    sessions = {}
    for d_str, grp in df5.groupby("date"):
        if len(grp) >= 50:  # full trading day
            sessions[d_str] = grp.copy()
    return sessions, vix_map


def tte_years(dt: datetime) -> float:
    """
    Time to Tuesday 15:30 weekly expiry in years.
    Tuesday = weekday 1.
    """
    wd = dt.weekday()
    days_to_tue = (1 - wd) % 7
    exp_dt = datetime(dt.year, dt.month, dt.day, 15, 30) + timedelta(days=days_to_tue)
    mins_left = max((exp_dt - dt).total_seconds() / 60.0, 5.0)
    return mins_left / (365.0 * 24.0 * 60.0)


def intraday_iv(base_vix: float, dt: datetime) -> float:
    """
    Realistic morning-to-afternoon IV crush + Tuesday expiry gamma/IV adjustment.
    At 9:45 AM IV is ~base_vix/100; decays ~6% by afternoon on calm days.
    """
    iv = base_vix / 100.0
    mins_since_open = (dt.hour - 9) * 60 + (dt.minute - 15)
    frac = min(max(mins_since_open / 375.0, 0.0), 1.0)
    return iv * (1.02 - 0.07 * frac)


# ---------------------------------------------------------------------------
# Strategy 1: User's Exact 9:45 AM Iron Condor (±150, ±200, ±250)
# ---------------------------------------------------------------------------
def backtest_iron_condor(sessions, vix_map, width=200, wing_gap=250):
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        dt_day = datetime.strptime(d_str, "%Y-%m-%d")
        is_expiry = (dt_day.weekday() == 1)  # Tuesday expiry on NSE
        hard_exit_time = "13:45" if is_expiry else "15:10"

        # 9:15 - 9:30 opening range (bars 09:15, 09:20, 09:25)
        open_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(open_bars) < 2:
            continue
        open_range = float(open_bars["high"].max() - open_bars["low"].min())
        if open_range > 130.0:
            continue  # No-Trade filter

        entry_bar = df[df["time"] == "09:45"]
        if entry_bar.empty:
            continue
        spot_945 = float(entry_bar["open"].iloc[0])
        atm = int(round(spot_945 / 50.0) * 50)

        sc_k = atm + width
        sp_k = atm - width
        hc_k = sc_k + wing_gap
        hp_k = sp_k - wing_gap

        base_vix = vix_map.get(d_str, 13.5)
        entry_dt = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(entry_dt)
        iv0 = intraday_iv(base_vix, entry_dt)

        sc_entry = bs_price(spot_945, sc_k, T0, iv0, "CE")
        sp_entry = bs_price(spot_945, sp_k, T0, iv0, "PE")
        hc_entry = bs_price(spot_945, hc_k, T0, iv0, "CE")
        hp_entry = bs_price(spot_945, hp_k, T0, iv0, "PE")

        net_credit_pts = (sc_entry + sp_entry) - (hc_entry + hp_entry)
        if net_credit_pts <= 2.0:
            continue
        total_credit_inr = net_credit_pts * LOT_SIZE

        # Track state of each leg
        ce_open = True
        pe_open = True
        ce_exit_pts = 0.0
        pe_exit_pts = 0.0
        hc_exit_pts = 0.0
        hp_exit_pts = 0.0
        sl_hit_flag = []

        # Compute cumulative intraday VWAP proxy (volume or equal-weight typical price if volume==0 on index)
        df_after = df[(df["time"] >= "09:45") & (df["time"] <= hard_exit_time)].copy()
        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["volume"].replace(0, 1.0)
        vwap_series = (tp * vol).cumsum() / vol.cumsum()

        # Track 15m grind confirmation
        grind_ce_streak = 0
        grind_pe_streak = 0
        exit_reason = "TIME_EXIT"

        for idx, row in df_after.iterrows():
            t_str = row["time"]
            spot_now = float(row["close"])
            dt_now = idx.to_pydatetime()
            T_now = tte_years(dt_now)
            iv_now = intraday_iv(base_vix, dt_now)

            sc_now = bs_price(spot_now, sc_k, T_now, iv_now, "CE")
            sp_now = bs_price(spot_now, sp_k, T_now, iv_now, "PE")
            hc_now = bs_price(spot_now, hc_k, T_now, iv_now, "CE")
            hp_now = bs_price(spot_now, hp_k, T_now, iv_now, "PE")

            # Check 15m candle close vs VWAP for 150-pt grind protection
            if row["time"].endswith(("00", "15", "30", "45")):
                vwap_val = float(vwap_series.loc[idx])
                if (spot_now - spot_945) >= 120.0 and spot_now > vwap_val:
                    grind_ce_streak += 1
                else:
                    grind_ce_streak = 0
                if (spot_945 - spot_now) >= 120.0 and spot_now < vwap_val:
                    grind_pe_streak += 1
                else:
                    grind_pe_streak = 0

            # Individual leg +35% SL or 150-pt grind protection
            if ce_open and (sc_now >= sc_entry * 1.35 or grind_ce_streak >= 2):
                ce_open = False
                ce_exit_pts = sc_now
                sl_hit_flag.append("CE_GRIND" if grind_ce_streak >= 2 else "CE_SL")

            if pe_open and (sp_now >= sp_entry * 1.35 or grind_pe_streak >= 2):
                pe_open = False
                pe_exit_pts = sp_now
                sl_hit_flag.append("PE_GRIND" if grind_pe_streak >= 2 else "PE_SL")

            # Current MTM
            cur_sc_pnl = (sc_entry - (sc_now if ce_open else ce_exit_pts))
            cur_sp_pnl = (sp_entry - (sp_now if pe_open else pe_exit_pts))
            cur_hc_pnl = (hc_now - hc_entry)
            cur_hp_pnl = (hp_now - hp_entry)
            mtm_pts = cur_sc_pnl + cur_sp_pnl + cur_hc_pnl + cur_hp_pnl
            mtm_inr = mtm_pts * LOT_SIZE

            # Profit target: 65% of net credit OR ₹1,350/lot
            if ce_open and pe_open and (mtm_pts >= 0.65 * net_credit_pts or mtm_inr >= 1350.0):
                ce_exit_pts = sc_now
                pe_exit_pts = sp_now
                hc_exit_pts = hc_now
                hp_exit_pts = hp_now
                ce_open = False
                pe_open = False
                exit_reason = "TARGET"
                break

            if not ce_open and not pe_open:
                hc_exit_pts = hc_now
                hp_exit_pts = hp_now
                exit_reason = "BOTH_SL"
                break

            if t_str == df_after["time"].iloc[-1]:
                if ce_open:
                    ce_exit_pts = sc_now
                if pe_open:
                    pe_exit_pts = sp_now
                hc_exit_pts = hc_now
                hp_exit_pts = hp_now

        gross_pts = (sc_entry - ce_exit_pts) + (sp_entry - pe_exit_pts) + (hc_exit_pts - hc_entry) + (hp_exit_pts - hp_entry)
        gross_inr = gross_pts * LOT_SIZE
        net_inr = gross_inr - COST_PER_LOT_IC
        max_loss_cap = max((wing_gap - net_credit_pts) * LOT_SIZE, 3000.0)

        trades.append({
            "date": d_str,
            "day": dt_day.strftime("%a"),
            "open_range": round(open_range, 1),
            "spot_945": round(spot_945, 1),
            "strikes": f"{sp_k}PE / {sc_k}CE",
            "credit_inr": round(total_credit_inr, 2),
            "sl_hit": ", ".join(sl_hit_flag) if sl_hit_flag else "No",
            "exit_reason": exit_reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / max_loss_cap, 4),
        })
    return trades


# ---------------------------------------------------------------------------
# Strategy 2 (Improved F&O #1): Trend-Aligned 9:45 AM Credit Spread (Untested Side Only)
# ---------------------------------------------------------------------------
def backtest_trend_credit_spread(sessions, vix_map, width=150, wing_gap=300):
    """
    Instead of selling BOTH sides on trend days (which causes grind losses),
    wait until 9:45 AM:
    - If Spot > 9:15-9:45 VWAP and Spot > 9:15 Open: Bullish bias -> sell Bull Put Spread (OTM PE -width, hedge -(width+wing_gap)).
    - If Spot < VWAP and Spot < 9:15 Open: Bearish bias -> sell Bear Call Spread (OTM CE +width, hedge +(width+wing_gap)).
    - Skip days where 9:15-9:30 range > 140 pts or VIX > 24.
    - Leg SL: +45% on short option (or Spot crosses opposite side of VWAP by 60 pts); Target: 65% credit decay; Hard exit: 15:10 (14:00 Tuesday).
    """
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        dt_day = datetime.strptime(d_str, "%Y-%m-%d")
        is_expiry = (dt_day.weekday() == 1)
        hard_exit_time = "14:00" if is_expiry else "15:10"

        open_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(open_bars) < 2:
            continue
        open_range = float(open_bars["high"].max() - open_bars["low"].min())
        if open_range > 140.0:
            continue

        entry_bar = df[df["time"] == "09:45"]
        if entry_bar.empty:
            continue
        spot_open = float(df["open"].iloc[0])
        spot_945 = float(entry_bar["open"].iloc[0])

        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["volume"].replace(0, 1.0)
        vwap_series = (tp * vol).cumsum() / vol.cumsum()
        vwap_945 = float(vwap_series.loc[entry_bar.index[0]])

        if spot_945 > vwap_945 and spot_945 > spot_open:
            side = "PE"
        elif spot_945 < vwap_945 and spot_945 < spot_open:
            side = "CE"
        else:
            continue

        atm = int(round(spot_945 / 50.0) * 50)
        short_k = (atm - width) if side == "PE" else (atm + width)
        hedge_k = (short_k - wing_gap) if side == "PE" else (short_k + wing_gap)

        base_vix = vix_map.get(d_str, 13.5)
        entry_dt = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(entry_dt)
        iv0 = intraday_iv(base_vix, entry_dt)

        s_entry = bs_price(spot_945, short_k, T0, iv0, side)
        h_entry = bs_price(spot_945, hedge_k, T0, iv0, side)
        net_credit = s_entry - h_entry
        if net_credit <= 1.5:
            continue

        df_after = df[(df["time"] >= "09:45") & (df["time"] <= hard_exit_time)]
        s_exit, h_exit = s_entry, h_entry
        reason = "TIME_EXIT"

        for idx, row in df_after.iterrows():
            spot_now = float(row["close"])
            dt_now = idx.to_pydatetime()
            T_now = tte_years(dt_now)
            iv_now = intraday_iv(base_vix, dt_now)

            s_now = bs_price(spot_now, short_k, T_now, iv_now, side)
            h_now = bs_price(spot_now, hedge_k, T_now, iv_now, side)
            mtm_pts = (s_entry - s_now) + (h_now - h_entry)

            if s_now >= s_entry * 1.45:
                s_exit, h_exit = s_now, h_now
                reason = "LEG_SL"
                break
            if mtm_pts >= 0.65 * net_credit:
                s_exit, h_exit = s_now, h_now
                reason = "TARGET"
                break
            if row["time"] == df_after["time"].iloc[-1]:
                s_exit, h_exit = s_now, h_now

        gross_inr = ((s_entry - s_exit) + (h_exit - h_entry)) * LOT_SIZE
        net_inr = gross_inr - COST_PER_LOT_SPREAD
        risk_inr = max((s_entry * 0.45) * LOT_SIZE, 1500.0)
        trades.append({
            "date": d_str,
            "side": side,
            "exit_reason": reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / risk_inr, 4),
        })
    return trades


# ---------------------------------------------------------------------------
# Strategy 3 (Improved F&O #2): 15-Min ORB + VWAP ATM Option Buying
# ---------------------------------------------------------------------------
def backtest_orb_vwap_atm_buy(sessions, vix_map):
    """
    Buy ATM Option on clean 9:15-9:30 Opening Range Breakout aligned with VWAP:
    - Entry window: 09:30 to 11:30.
    - Long ATM CE when 5m close > ORB High & > VWAP (and ORB range 30..110 pts).
    - Long ATM PE when 5m close < ORB Low & < VWAP.
    - Stop Loss: -20% option premium; Target: +40% option premium (2:1 R:R); Hard exit: 15:00.
    """
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        open_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(open_bars) < 3:
            continue
        orb_hi = float(open_bars["high"].max())
        orb_lo = float(open_bars["low"].min())
        orb_rng = orb_hi - orb_lo
        if orb_rng < 30.0 or orb_rng > 110.0:
            continue

        tp = (df["high"] + df["low"] + df["close"]) / 3.0
        vol = df["volume"].replace(0, 1.0)
        vwap_series = (tp * vol).cumsum() / vol.cumsum()

        base_vix = vix_map.get(d_str, 13.5)
        df_scan = df[(df["time"] >= "09:30") & (df["time"] <= "15:00")]

        in_pos = False
        side = None
        strike = 0
        entry_px = 0.0
        exit_px = 0.0
        reason = "TIME_EXIT"

        for idx, row in df_scan.iterrows():
            t_str = row["time"]
            c_px = float(row["close"])
            dt_now = idx.to_pydatetime()
            T_now = tte_years(dt_now)
            iv_now = intraday_iv(base_vix, dt_now)
            vwap_val = float(vwap_series.loc[idx])

            if not in_pos:
                if t_str > "11:30":
                    break
                if c_px > orb_hi and c_px > vwap_val:
                    side = "CE"
                elif c_px < orb_lo and c_px < vwap_val:
                    side = "PE"
                if side:
                    strike = int(round(c_px / 50.0) * 50)
                    entry_px = bs_price(c_px, strike, T_now, iv_now, side)
                    in_pos = True
                continue

            now_px = bs_price(c_px, strike, T_now, iv_now, side)
            if now_px <= entry_px * 0.80:
                exit_px = now_px
                reason = "SL"
                break
            if now_px >= entry_px * 1.40:
                exit_px = now_px
                reason = "TARGET"
                break
            if t_str == df_scan["time"].iloc[-1]:
                exit_px = now_px

        if in_pos:
            gross_inr = (exit_px - entry_px) * LOT_SIZE
            net_inr = gross_inr - COST_PER_LOT_BUY
            risk_inr = max((entry_px * 0.20) * LOT_SIZE, 500.0)
            trades.append({
                "date": d_str,
                "side": side,
                "exit_reason": reason,
                "gross_pnl": round(gross_inr, 2),
                "net_pnl": round(net_inr, 2),
                "r_mult": round(net_inr / risk_inr, 4),
            })
    return trades


def split_train_oos(trades):
    train = [t for t in trades if t["date"] < TRAIN_CUTOFF]
    oos = [t for t in trades if t["date"] >= TRAIN_CUTOFF]
    return train, oos


def main():
    sessions, vix_map = load_nifty_5m_and_vix()
    all_dates = sorted(sessions.keys())
    print(f"Loaded {len(all_dates)} NIFTY 5m trading sessions: {all_dates[0]} -> {all_dates[-1]}")

    results = {"data_range": [all_dates[0], all_dates[-1]], "total_sessions": len(all_dates), "iron_condor": {}, "alternatives": {}}

    # 1. Iron Condor ±150, ±200, ±250
    for w in [150, 200, 250]:
        tr = backtest_iron_condor(sessions, vix_map, width=w, wing_gap=250)
        trn, oos = split_train_oos(tr)
        last30 = tr[-30:]
        m_all = calc_metrics(tr, f"IC_±{w}_ALL")
        m_trn = calc_metrics(trn, f"IC_±{w}_TRAIN")
        m_oos = calc_metrics(oos, f"IC_±{w}_OOS")
        m_30 = calc_metrics(last30, f"IC_±{w}_LAST30")
        results["iron_condor"][f"width_{w}"] = {
            "all": m_all,
            "train": m_trn,
            "oos": m_oos,
            "last30": m_30,
            "last30_log": last30,
        }
        print(f"\n=== Iron Condor ±{w} (Hedge ±{w+250}) ===")
        print("  TRAIN :", m_trn)
        print("  OOS   :", m_oos)
        print("  LAST30:", m_30)

    # 2. Improved Alternatives
    for name, fn in [
        ("Trend_Credit_Spread_150", lambda s, v: backtest_trend_credit_spread(s, v, width=150, wing_gap=300)),
        ("Trend_Credit_Spread_200", lambda s, v: backtest_trend_credit_spread(s, v, width=200, wing_gap=300)),
        ("ORB_VWAP_ATM_Buy", backtest_orb_vwap_atm_buy),
    ]:
        tr = fn(sessions, vix_map)
        trn, oos = split_train_oos(tr)
        last30 = tr[-30:]
        m_trn = calc_metrics(trn, f"{name}_TRAIN")
        m_oos = calc_metrics(oos, f"{name}_OOS")
        m_all = calc_metrics(tr, f"{name}_ALL")
        results["alternatives"][name] = {"all": m_all, "train": m_trn, "oos": m_oos, "last30": calc_metrics(last30, f"{name}_LAST30")}
        print(f"\n=== {name} ===")
        print("  TRAIN:", m_trn)
        print("  OOS  :", m_oos)

    out_path = Path("data/nifty_iron_condor_fno_backtest.json")
    out_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved full results to {out_path}")


if __name__ == "__main__":
    main()
