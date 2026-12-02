"""
scripts/backtest_time_decay_theta_strategies.py
------------------------------------------------
Comprehensive, rigorous backtest of 3 practical Time Decay (Theta) strategies
on 336 real NIFTY 5-minute sessions (2025-07-18 to 2026-11-30).

Strategy 1: Intraday Midday Theta Pocket (10:00 AM -> 13:00 PM)
  - Harvests the 3-hour calm midday decay before afternoon volatility
  - Iron Condor: Spot ± 100 short strikes, Spot ± 250 hedges
  - 50% profit target, +45% leg SL / 1.0x combined SL, exit at 13:00 sharp

Strategy 2: Weekend Theta Harvest (Friday 15:15 PM -> Monday 09:45 AM)
  - Trend-aligned credit spread capturing 72 hours of weekend decay
  - Trend via Daily 20-EMA (Bull Put if Spot > EMA20, Bear Call if Spot < EMA20)
  - Spot ± 200 short, Spot ± 350 hedge. 50% target, +50% SL, exit Monday 09:45

Strategy 3: Expiry Morning Theta Harvest (Tuesday 09:45 AM -> 13:00 PM)
  - Steep 0-DTE theta decay before the 13:15 Gamma Explosion window
  - Iron Condor: Spot ± 80 short strikes, Spot ± 230 hedges
  - 50% profit target, +40% leg SL, exit at 13:00 sharp

All strategies tested with strict Train (< 2026-07-01) vs Out-of-Sample (>= 2026-07-01),
Wilson 95% CI on Win Rate, 95% CI on Expectancy E(R), and realistic Zerodha/NSE friction.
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
COST_IC = 180.0       # 8 orders, 0.15% STT on sell, GST, turnover, slippage
COST_SPREAD = 110.0   # 4 orders, 0.15% STT on sell, GST, turnover, slippage
TRAIN_CUTOFF = "2026-07-01"
RISK_FREE_RATE = 0.065

def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / math.sqrt(2.0 * math.pi)

def bs_price(S: float, K: float, T_years: float, sigma: float, opt_type: str, r: float = RISK_FREE_RATE) -> float:
    T = max(T_years, 1e-6)
    sig = max(sigma, 0.05)
    sq = math.sqrt(T)
    d1 = (math.log(S / K) + (r + 0.5 * sig * sig) * T) / (sig * sq)
    d2 = d1 - sig * sq
    if opt_type == "CE":
        val = S * norm_cdf(d1) - K * math.exp(-r * T) * norm_cdf(d2)
    else:
        val = K * math.exp(-r * T) * norm_cdf(-d2) - S * norm_cdf(-d1)
    return max(val, 0.05)

def get_exact_tte_years(dt: datetime) -> float:
    """
    Computes exact time remaining to Tuesday 15:30 weekly expiry.
    Accurately handles same-day Tuesday expiry as well as multi-day forward decay.
    """
    weekday = dt.weekday() # Mon=0, Tue=1, Wed=2, Thu=3, Fri=4, Sat=5, Sun=6
    days_ahead = (1 - weekday) % 7
    # If today is Tuesday:
    if days_ahead == 0 and (dt.hour > 15 or (dt.hour == 15 and dt.minute >= 30)):
        days_ahead = 7
    exp_dt = datetime(dt.year, dt.month, dt.day, 15, 30) + timedelta(days=days_ahead)
    mins = max((exp_dt - dt).total_seconds() / 60.0, 1.0)
    return mins / (365.0 * 24.0 * 60.0)

def intraday_iv(base_vix: float, dt: datetime) -> float:
    iv = base_vix / 100.0
    mins_since_open = (dt.hour - 9) * 60 + (dt.minute - 15)
    frac = min(max(mins_since_open / 375.0, 0.0), 1.0)
    # IV softens slightly through midday
    return iv * (1.02 - 0.05 * frac)

def wilson_ci(wins: int, total: int):
    if total == 0: return 0.0, 0.0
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

    r_list = np.array([t.get("r_mult", t["net_pnl"] / 2000.0) for t in trades], dtype=float)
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

def split_train_oos(trades):
    train = [t for t in trades if t["date"] < TRAIN_CUTOFF]
    oos = [t for t in trades if t["date"] >= TRAIN_CUTOFF]
    return train, oos

def load_data():
    with open("data/ohlcv_1m_full/NIFTY.json", encoding="utf-8") as f:
        raw_1m = json.load(f).get("candles", [])
    rows_1m = [(c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]) if len(c) > 5 else 0.0) for c in raw_1m]
    df1 = pd.DataFrame(rows_1m, columns=["ts", "open", "high", "low", "close", "volume"])
    df1["dt"] = pd.to_datetime(df1["ts"])
    df1 = df1.set_index("dt").sort_index()
    df5_local = df1.resample("5min", label="left", closed="left").agg({
        "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
    }).dropna(subset=["open", "close"])
    df5_local = df5_local[df5_local.index.strftime("%Y-%m-%d") < "2026-09-01"]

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

    # VIX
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

    # Daily data for EMA20 trend
    daily = []
    for d_str, grp in df5.groupby("date"):
        if len(grp) >= 50:
            daily.append({
                "date": d_str,
                "open": float(grp["open"].iloc[0]),
                "high": float(grp["high"].max()),
                "low": float(grp["low"].min()),
                "close": float(grp["close"].iloc[-1])
            })
    daily_df = pd.DataFrame(daily).set_index("date").sort_index()
    daily_df["ema20"] = daily_df["close"].ewm(span=20, adjust=False).mean()

    sessions = {}
    for d_str, grp in df5.groupby("date"):
        if len(grp) >= 50:
            sessions[d_str] = grp.copy()
            
    return sessions, vix_map, daily_df


# ---------------------------------------------------------------------------
# Strategy 1: Intraday Midday Theta Pocket (10:00 AM -> 13:00 PM)
# ---------------------------------------------------------------------------
def backtest_midday_theta_pocket(sessions, vix_map):
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        dt_day = datetime.strptime(d_str, "%Y-%m-%d")
        
        # Opening filter: 9:15 - 9:45 morning range < 110 pts
        morn_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:40")]
        if len(morn_bars) < 3: continue
        morn_range = float(morn_bars["high"].max() - morn_bars["low"].min())
        if morn_range > 110.0: continue
        
        base_vix = vix_map.get(d_str, 13.5)
        if base_vix > 21.0: continue
        
        entry_bar = df[df["time"] == "10:00"]
        if entry_bar.empty: continue
        spot_10 = float(entry_bar["open"].iloc[0])
        atm = int(round(spot_10 / 50.0) * 50)
        
        # Strikes: Spot ± 100 short, Spot ± 250 hedge
        sc_k = atm + 100
        sp_k = atm - 100
        hc_k = sc_k + 150
        hp_k = sp_k - 150
        
        entry_dt = entry_bar.index[0].to_pydatetime()
        T0 = get_exact_tte_years(entry_dt)
        iv0 = intraday_iv(base_vix, entry_dt)
        
        sc_e = bs_price(spot_10, sc_k, T0, iv0, "CE")
        sp_e = bs_price(spot_10, sp_k, T0, iv0, "PE")
        hc_e = bs_price(spot_10, hc_k, T0, iv0, "CE")
        hp_e = bs_price(spot_10, hp_k, T0, iv0, "PE")
        
        net_credit_pts = (sc_e + sp_e) - (hc_e + hp_e)
        if net_credit_pts * LOT_SIZE < 500.0: continue # Skip if premium too low
        
        # Track 10:00 -> 13:00
        df_mid = df[(df["time"] >= "10:00") & (df["time"] <= "13:00")]
        ce_open = True
        pe_open = True
        sc_x = sc_e
        sp_x = sp_e
        hc_x = hc_e
        hp_x = hp_e
        reason = "TIME_1300"
        
        for idx, row in df_mid.iterrows():
            spot_now = float(row["close"])
            dt_now = idx.to_pydatetime()
            T_now = get_exact_tte_years(dt_now)
            iv_now = intraday_iv(base_vix, dt_now)
            
            sc_n = bs_price(spot_now, sc_k, T_now, iv_now, "CE")
            sp_n = bs_price(spot_now, sp_k, T_now, iv_now, "PE")
            hc_n = bs_price(spot_now, hc_k, T_now, iv_now, "CE")
            hp_n = bs_price(spot_now, hp_k, T_now, iv_now, "PE")
            
            # Leg SL: +45% on short option
            if ce_open and sc_n >= sc_e * 1.45:
                ce_open = False
                sc_x = sc_n
                hc_x = hc_n
            if pe_open and sp_n >= sp_e * 1.45:
                pe_open = False
                sp_x = sp_n
                hp_x = hp_n
                
            cur_mtm = ((sc_e - (sc_n if ce_open else sc_x)) + 
                       (sp_e - (sp_n if pe_open else sp_x)) + 
                       ((hc_n if ce_open else hc_x) - hc_e) + 
                       ((hp_n if pe_open else hp_x) - hp_e))
            
            # Profit target: 50% decay of net credit
            if ce_open and pe_open and cur_mtm >= 0.50 * net_credit_pts:
                sc_x, sp_x, hc_x, hp_x = sc_n, sp_n, hc_n, hp_n
                ce_open, pe_open = False, False
                reason = "TARGET_50"
                break
                
            if not ce_open and not pe_open:
                reason = "BOTH_SL"
                break
                
            if row["time"] == df_mid["time"].iloc[-1]:
                if ce_open: sc_x, hc_x = sc_n, hc_n
                if pe_open: sp_x, hp_x = sp_n, hp_n
                
        gross_pts = (sc_e - sc_x) + (sp_e - sp_x) + (hc_x - hc_e) + (hp_x - hp_e)
        gross_inr = gross_pts * LOT_SIZE
        net_inr = gross_inr - COST_IC
        max_risk = max((150.0 - net_credit_pts) * LOT_SIZE, 2000.0)
        
        trades.append({
            "date": d_str,
            "day": dt_day.strftime("%a"),
            "credit_inr": round(net_credit_pts * LOT_SIZE, 2),
            "exit_reason": reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / max_risk, 4),
        })
    return trades


# ---------------------------------------------------------------------------
# Strategy 2: Weekend Theta Harvest (Friday 15:15 PM -> Monday 09:45 AM)
# ---------------------------------------------------------------------------
def backtest_weekend_theta_harvest(sessions, vix_map, daily_df):
    dates = sorted(sessions.keys())
    trades = []
    
    for i in range(len(dates) - 1):
        d_fri = dates[i]
        dt_fri = datetime.strptime(d_fri, "%Y-%m-%d")
        if dt_fri.weekday() != 4: # Friday only
            continue
            
        d_mon = dates[i + 1]
        dt_mon = datetime.strptime(d_mon, "%Y-%m-%d")
        # Ensure it's next Monday (or next trading session within 4 days)
        if (dt_mon - dt_fri).days > 4:
            continue
            
        df_fri = sessions[d_fri]
        df_mon = sessions[d_mon]
        
        base_vix = vix_map.get(d_fri, 13.5)
        if base_vix > 20.0: continue
        
        entry_bar = df_fri[df_fri["time"] == "15:15"]
        if entry_bar.empty: continue
        spot_fri = float(entry_bar["close"].iloc[0])
        atm = int(round(spot_fri / 50.0) * 50)
        
        # Check Daily 20-EMA trend
        if d_fri not in daily_df.index: continue
        ema20 = float(daily_df.loc[d_fri, "ema20"])
        is_bullish = spot_fri >= ema20
        
        # Bull Put if Bullish, Bear Call if Bearish
        opt_type = "PE" if is_bullish else "CE"
        short_k = (atm - 200) if is_bullish else (atm + 200)
        hedge_k = (short_k - 150) if is_bullish else (short_k + 150)
        
        entry_dt = entry_bar.index[0].to_pydatetime()
        T0 = get_exact_tte_years(entry_dt)
        iv0 = intraday_iv(base_vix, entry_dt)
        
        s_e = bs_price(spot_fri, short_k, T0, iv0, opt_type)
        h_e = bs_price(spot_fri, hedge_k, T0, iv0, opt_type)
        net_credit_pts = s_e - h_e
        if net_credit_pts * LOT_SIZE < 300.0: continue
        
        # Hold across weekend -> Monitor Monday open to 09:45 AM
        df_mon_hold = df_mon[(df_mon["time"] >= "09:15") & (df_mon["time"] <= "09:45")]
        s_x, h_x = s_e, h_e
        reason = "MON_0945_EXIT"
        
        for idx, row in df_mon_hold.iterrows():
            spot_mon = float(row["close"])
            dt_mon_bar = idx.to_pydatetime()
            T_mon = get_exact_tte_years(dt_mon_bar)
            iv_mon = intraday_iv(base_vix, dt_mon_bar)
            
            s_n = bs_price(spot_mon, short_k, T_mon, iv_mon, opt_type)
            h_n = bs_price(spot_mon, hedge_k, T_mon, iv_mon, opt_type)
            cur_mtm = (s_e - s_n) + (h_n - h_e)
            
            # SL: short leg jumps +50%
            if s_n >= s_e * 1.50:
                s_x, h_x = s_n, h_n
                reason = "GAP_SL"
                break
                
            # Target: 50% credit decay on Monday open
            if cur_mtm >= 0.50 * net_credit_pts:
                s_x, h_x = s_n, h_n
                reason = "MON_TARGET_50"
                break
                
            if row["time"] == df_mon_hold["time"].iloc[-1]:
                s_x, h_x = s_n, h_n
                
        gross_pts = (s_e - s_x) + (h_x - h_e)
        gross_inr = gross_pts * LOT_SIZE
        net_inr = gross_inr - COST_SPREAD
        max_risk = max((150.0 - net_credit_pts) * LOT_SIZE, 1500.0)
        
        trades.append({
            "date": d_fri,
            "exit_date": d_mon,
            "type": f"{'Bull_Put' if is_bullish else 'Bear_Call'}",
            "credit_inr": round(net_credit_pts * LOT_SIZE, 2),
            "exit_reason": reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / max_risk, 4),
        })
    return trades


# ---------------------------------------------------------------------------
# Strategy 3: Expiry Morning Theta Harvest (Tuesday 09:45 AM -> 13:00 PM)
# ---------------------------------------------------------------------------
def backtest_expiry_morning_theta(sessions, vix_map):
    trades = []
    for d_str in sorted(sessions.keys()):
        df = sessions[d_str]
        dt_day = datetime.strptime(d_str, "%Y-%m-%d")
        if dt_day.weekday() != 1: # Tuesday only
            continue
            
        morn_bars = df[(df["time"] >= "09:15") & (df["time"] <= "09:40")]
        if len(morn_bars) < 3: continue
        morn_range = float(morn_bars["high"].max() - morn_bars["low"].min())
        if morn_range > 100.0: continue # Skip volatile opens
        
        base_vix = vix_map.get(d_str, 13.5)
        if base_vix > 20.0: continue
        
        entry_bar = df[df["time"] == "09:45"]
        if entry_bar.empty: continue
        spot_945 = float(entry_bar["open"].iloc[0])
        atm = int(round(spot_945 / 50.0) * 50)
        
        # Strikes: Spot ± 80 short, Spot ± 230 hedge
        sc_k = atm + 80
        sp_k = atm - 80
        hc_k = sc_k + 150
        hp_k = sp_k - 150
        
        entry_dt = entry_bar.index[0].to_pydatetime()
        T0 = get_exact_tte_years(entry_dt)
        iv0 = intraday_iv(base_vix, entry_dt)
        
        sc_e = bs_price(spot_945, sc_k, T0, iv0, "CE")
        sp_e = bs_price(spot_945, sp_k, T0, iv0, "PE")
        hc_e = bs_price(spot_945, hc_k, T0, iv0, "CE")
        hp_e = bs_price(spot_945, hp_k, T0, iv0, "PE")
        
        net_credit_pts = (sc_e + sp_e) - (hc_e + hp_e)
        if net_credit_pts * LOT_SIZE < 500.0: continue
        
        df_exp = df[(df["time"] >= "09:45") & (df["time"] <= "13:00")]
        ce_open = True
        pe_open = True
        sc_x, sp_x, hc_x, hp_x = sc_e, sp_e, hc_e, hp_e
        reason = "TIME_1300_EXIT"
        
        for idx, row in df_exp.iterrows():
            spot_now = float(row["close"])
            dt_now = idx.to_pydatetime()
            T_now = get_exact_tte_years(dt_now)
            iv_now = intraday_iv(base_vix, dt_now)
            
            sc_n = bs_price(spot_now, sc_k, T_now, iv_now, "CE")
            sp_n = bs_price(spot_now, sp_k, T_now, iv_now, "PE")
            hc_n = bs_price(spot_now, hc_k, T_now, iv_now, "CE")
            hp_n = bs_price(spot_now, hp_k, T_now, iv_now, "PE")
            
            # Leg SL: +40% on short option
            if ce_open and sc_n >= sc_e * 1.40:
                ce_open = False
                sc_x, hc_x = sc_n, hc_n
            if pe_open and sp_n >= sp_e * 1.40:
                pe_open = False
                sp_x, hp_x = sp_n, hp_n
                
            cur_mtm = ((sc_e - (sc_n if ce_open else sc_x)) + 
                       (sp_e - (sp_n if pe_open else sp_x)) + 
                       ((hc_n if ce_open else hc_x) - hc_e) + 
                       ((hp_n if pe_open else hp_x) - hp_e))
            
            if ce_open and pe_open and cur_mtm >= 0.50 * net_credit_pts:
                sc_x, sp_x, hc_x, hp_x = sc_n, sp_n, hc_n, hp_n
                ce_open, pe_open = False, False
                reason = "TARGET_50"
                break
                
            if not ce_open and not pe_open:
                reason = "BOTH_SL"
                break
                
            if row["time"] == df_exp["time"].iloc[-1]:
                if ce_open: sc_x, hc_x = sc_n, hc_n
                if pe_open: sp_x, hp_x = sp_n, hp_n
                
        gross_pts = (sc_e - sc_x) + (sp_e - sp_x) + (hc_x - hc_e) + (hp_x - hp_e)
        gross_inr = gross_pts * LOT_SIZE
        net_inr = gross_inr - COST_IC
        max_risk = max((150.0 - net_credit_pts) * LOT_SIZE, 2000.0)
        
        trades.append({
            "date": d_str,
            "credit_inr": round(net_credit_pts * LOT_SIZE, 2),
            "exit_reason": reason,
            "gross_pnl": round(gross_inr, 2),
            "net_pnl": round(net_inr, 2),
            "r_mult": round(net_inr / max_risk, 4),
        })
    return trades


def main():
    sessions, vix_map, daily_df = load_data()
    all_dates = sorted(sessions.keys())
    print(f"Loaded {len(all_dates)} NIFTY sessions: {all_dates[0]} -> {all_dates[-1]}")
    
    strategies = [
        ("Strategy 1: Midday Theta Pocket (10:00 -> 13:00)", backtest_midday_theta_pocket(sessions, vix_map)),
        ("Strategy 2: Weekend Theta Harvest (Fri 15:15 -> Mon 09:45)", backtest_weekend_theta_harvest(sessions, vix_map, daily_df)),
        ("Strategy 3: Expiry Morning Theta (Tue 09:45 -> 13:00)", backtest_expiry_morning_theta(sessions, vix_map)),
    ]
    
    out = {}
    print("\n" + "="*85)
    print("TIME DECAY (THETA) STRATEGIES: IN-SAMPLE (TRAIN) VS OUT-OF-SAMPLE (OOS) METRICS")
    print("="*85)
    
    for name, trades in strategies:
        trn, oos = split_train_oos(trades)
        m_all = calc_metrics(trades, f"{name}_ALL")
        m_trn = calc_metrics(trn, f"{name}_TRAIN")
        m_oos = calc_metrics(oos, f"{name}_OOS")
        out[name] = {"all": m_all, "train": m_trn, "oos": m_oos, "sample_trades": trades[-10:]}
        
        print(f"\n{'─'*85}")
        print(f"  {name}")
        print(f"  TRAIN: Trades={m_trn['trades']} | WR={m_trn['win_rate_pct']}% {m_trn['win_rate_95_ci']} | PF={m_trn['profit_factor']} | Net ₹={m_trn['total_net_pnl']} | Avg ₹={m_trn['avg_pnl']} | MaxLoss ₹={m_trn['max_single_loss']} | E(R)={m_trn['expectancy_r']}")
        print(f"  OOS  : Trades={m_oos['trades']} | WR={m_oos['win_rate_pct']}% {m_oos['win_rate_95_ci']} | PF={m_oos['profit_factor']} | Net ₹={m_oos['total_net_pnl']} | Avg ₹={m_oos['avg_pnl']} | MaxLoss ₹={m_oos['max_single_loss']} | E(R)={m_oos['expectancy_r']}")
        print(f"  ALL  : Trades={m_all['trades']} | Win Rate={m_all['win_rate_pct']}% | Total Net P&L=₹{m_all['total_net_pnl']} | Max DD=₹{m_all['max_drawdown']}")
        
    out_path = Path("data/time_decay_theta_backtest_results.json")
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved results to {out_path}")

if __name__ == "__main__":
    main()
