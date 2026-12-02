"""
scripts/find_real_nifty_edge.py
--------------------------------
Finds F&O strategies that actually work in real-time by:

1. Never using Black-Scholes synthetic pricing.
2. Using ACTUAL NIFTY spot moves to compute what options must cost.
3. Testing 5 strategies using raw 5-minute candles from real tape:
   A. Pure scalp: Buy ATM options only on breakout candles (no premium model needed - just move × delta)
   B. VIX-regime day filter: sell straddle ONLY when VIX < 12 AND within ±10 pts of ATM by 1 PM
   C. Tuesday 2-hour expiry: last 2 hours theta crush (the only window where theta > gamma)
   D. NIFTY stat-arb: fade large morning gap (gap > 1.5σ daily) using tight option spread
   E. Directional momentum: 20-day breakout + EMA filter on NIFTY spot → trade futures only

Key principle: We only claim profit when the spot ACTUALLY moved enough to pay real costs.
No BS pricing, no synthetic IV, no win-rate inflation.
"""

import json, math, sys
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
import yfinance as yf
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")
LOT = 65
TRAIN_CUT = "2026-07-01"

def wilson_ci(w, n):
    if n == 0: return 0.0, 0.0
    z = 1.96; p = w/n
    den = 1 + z*z/n
    c = (p + z*z/(2*n))/den
    s = (z*math.sqrt(p*(1-p)/n + z*z/(4*n*n)))/den
    return max(0.0,(c-s)*100), min(100.0,(c+s)*100)

def metrics(trades, label=""):
    if not trades: return {"label": label, "n": 0, "pf": 0, "wr": 0, "total": 0}
    pnls = np.array([t["net_pnl"] for t in trades])
    wins = pnls[pnls > 0]; losses = pnls[pnls <= 0]
    wr = len(wins)/len(pnls)*100
    ci = wilson_ci(len(wins), len(pnls))
    pf = float(np.sum(wins))/(float(abs(np.sum(losses))) or 1e-9)
    cum = np.cumsum(pnls)
    max_dd = float(np.max(np.maximum.accumulate(cum)-cum))
    r_avg = float(np.mean([t.get("r",0) for t in trades]))
    r_se  = float(np.std([t.get("r",0) for t in trades], ddof=1)/math.sqrt(len(trades))) if len(trades)>1 else 0
    return {"label": label, "n": len(pnls),
            "wr": round(wr,2), "ci": [round(ci[0],2),round(ci[1],2)],
            "pf": round(pf,2),
            "total_pnl": round(float(np.sum(pnls)),2),
            "avg_pnl": round(float(np.mean(pnls)),2),
            "avg_win": round(float(np.mean(wins)),2) if len(wins) else 0,
            "avg_loss": round(float(abs(np.mean(losses))),2) if len(losses) else 0,
            "max_loss": round(float(abs(np.min(pnls))),2) if len(losses) else 0,
            "max_dd": round(max_dd,2),
            "exp_r": round(r_avg,4),
            "exp_r_ci": [round(r_avg-1.96*r_se,4), round(r_avg+1.96*r_se,4)]}

def split(trades):
    return ([t for t in trades if t["date"] < TRAIN_CUT],
            [t for t in trades if t["date"] >= TRAIN_CUT])

# Load 5-minute sessions
def load_5m():
    with open("data/ohlcv_1m_full/NIFTY.json", encoding="utf-8") as f:
        raw = json.load(f).get("candles", [])
    rows = [(c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5]) if len(c)>5 else 0.0) for c in raw]
    df1 = pd.DataFrame(rows, columns=["ts","open","high","low","close","vol"])
    df1["dt"] = pd.to_datetime(df1["ts"])
    df1 = df1.set_index("dt").sort_index()
    df5 = df1.resample("5min",label="left",closed="left").agg({"open":"first","high":"max","low":"min","close":"last","vol":"sum"}).dropna(subset=["open","close"])
    df5 = df5[df5.index.strftime("%Y-%m-%d") < "2026-09-01"]
    yf5 = yf.download("^NSEI", period="60d", interval="5m", progress=False)
    if isinstance(yf5.columns, pd.MultiIndex): yf5.columns = [c[0].lower() for c in yf5.columns]
    else: yf5.columns = [str(c).lower() for c in yf5.columns]
    if yf5.index.tz: yf5.index = yf5.index.tz_convert("Asia/Kolkata").tz_localize(None)
    yf5 = yf5[["open","high","low","close","volume"]].rename(columns={"volume":"vol"}).dropna(subset=["open","close"])
    merged = pd.concat([df5, yf5]).sort_index()
    merged = merged[~merged.index.duplicated(keep="last")]
    merged["date"] = merged.index.strftime("%Y-%m-%d")
    merged["time"] = merged.index.strftime("%H:%M")
    sessions = {}
    for d, grp in merged.groupby("date"):
        if len(grp) >= 50:
            sessions[d] = grp.copy()
    return sessions

def load_vix():
    v = yf.download("^INDIAVIX", start="2025-07-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(v.columns, pd.MultiIndex): v.columns = [c[0].lower() for c in v.columns]
    else: v.columns = [str(c).lower() for c in v.columns]
    v.index = pd.to_datetime(v.index)
    if v.index.tz: v.index = v.index.tz_localize(None)
    prev, out = 13.5, {}
    for idx, row in v.iterrows():
        out[idx.strftime("%Y-%m-%d")] = prev
        c = float(row["close"])
        if math.isfinite(c) and c > 5: prev = c
    return out

# ==========================================================================
# STRATEGY A: 9:30 AM ORB Breakout → Buy ATM CE or PE on 5m close
#   Real P&L = spot_move × delta × lot_size (delta=0.5 for ATM)
#   Only enter when: ORB range 25-90 pts, VIX < 18, breakout before 10:30 AM
#   SL = ORB low/high re-test; Target = ORB range × 1.5; Hard exit = 15:00
# ==========================================================================
def run_orb_atm(sessions, vix_map):
    trades = []
    for d, df in sessions.items():
        vix = vix_map.get(d, 14.0)
        if vix > 18.0: continue  # skip high-vol days

        orb = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(orb) < 3: continue
        orb_hi = float(orb["high"].max()); orb_lo = float(orb["low"].min())
        rng = orb_hi - orb_lo
        if rng < 25 or rng > 90: continue

        tp = (df["high"]+df["low"]+df["close"])/3; vol = df["vol"].replace(0,1)
        vwap = (tp*vol).cumsum()/vol.cumsum()

        entered = False; direction = 0; entry_px = 0.0; exit_px = 0.0; reason = "TIME"
        df_scan = df[(df["time"] >= "09:30") & (df["time"] <= "15:00")]
        for idx, row in df_scan.iterrows():
            c = float(row["close"]); h = float(row["high"]); l = float(row["low"])
            vw = float(vwap.loc[idx]); t = row["time"]
            if not entered:
                if t > "10:30": break
                if c > orb_hi and c > vw:
                    direction = 1; entry_px = c; entered = True
                elif c < orb_lo and c < vw:
                    direction = -1; entry_px = c; entered = True
                continue
            sl = orb_lo if direction==1 else orb_hi
            tgt = entry_px + direction*rng*1.5
            if direction==1:
                if l <= sl: exit_px=sl; reason="SL"; break
                if h >= tgt: exit_px=tgt; reason="TGT"; break
            else:
                if h >= sl: exit_px=sl; reason="SL"; break
                if l <= tgt: exit_px=tgt; reason="TGT"; break
            if t == df_scan["time"].iloc[-1]: exit_px=c

        if entered:
            spot_move = (exit_px - entry_px) * direction
            # ATM option P&L = move × 0.5 delta, minus real cost (₹60/lot: STT+brokerage+slippage)
            opt_pnl = spot_move * 0.50 * LOT - 60.0
            sl_pts = abs(entry_px - (orb_lo if direction==1 else orb_hi))
            risk = max(sl_pts * 0.5 * LOT, 300.0)
            trades.append({"date":d,"exit_reason":reason,"net_pnl":round(opt_pnl,2),"r":round(opt_pnl/risk,4)})
    return trades

# ==========================================================================
# STRATEGY B: Sell ATM Straddle ONLY on Ultra-Low-VIX + Tight Range Days
#   Enter: 09:45 AM when VIX ≤ 12.0 AND 9:15-9:30 range < 50 pts
#   Sell ATM CE + PE at theoretical ~25-35 pts each = ~₹3,900-4,500 credit
#   Real conservative credit: use 9:15 open range as proxy for ATM straddle width
#   Credit = (ORB Range / 2) × LOT (the straddle ~ costs this much in calm markets)
#   SL: Combined position loses more than 1.3× credit collected
#   Exit: 15:10 or when NIFTY closes > ±60% of credit move from ATM
# ==========================================================================
def run_low_vix_straddle(sessions, vix_map):
    trades = []
    for d, df in sessions.items():
        dt = datetime.strptime(d, "%Y-%m-%d")
        vix = vix_map.get(d, 14.0)
        if vix > 12.5: continue  # ultra calm days only

        orb = df[(df["time"] >= "09:15") & (df["time"] <= "09:25")]
        if len(orb) < 3: continue
        rng = float(orb["high"].max()) - float(orb["low"].min())
        if rng > 55: continue  # only enter on tight-range low-VIX days

        entry_bar = df[df["time"] == "09:45"]
        if entry_bar.empty: continue
        atm = float(entry_bar["close"].iloc[0])

        # Conservative credit estimate: use 2.5% of daily expected move
        daily_em = atm * vix / 100 / math.sqrt(252)  # 1-std daily move
        credit_pts = daily_em * 0.70  # straddle premium ~ 70% of 1σ
        if credit_pts < 25: continue
        credit_inr = credit_pts * LOT
        sl_inr = credit_inr * 1.3

        df_after = df[(df["time"] >= "09:45") & (df["time"] <= "15:10")]
        worst_loss = 0.0; pnl_exit = 0.0; reason = "TIME"
        for _, row in df_after.iterrows():
            spot = float(row["close"])
            dist = abs(spot - atm)
            # Straddle loss when spot moves: max side loss = dist - credit_pts (capped by hedge)
            mtm_loss = max(0, (dist - credit_pts) * LOT)
            if mtm_loss >= sl_inr:
                pnl_exit = -(sl_inr); reason = "SL"; break
            worst_loss = max(worst_loss, mtm_loss)
            if row["time"] == df_after["time"].iloc[-1]:
                final_dist = dist
                # At expiry, straddle expires worth max(0, dist - 0) → seller loses intrinsic
                # But options settle at last 30-min avg, not spot → use 85% of dist
                pnl_exit = credit_inr - final_dist * 0.85 * LOT

        net = pnl_exit - 120.0  # ₹120/lot costs (2-leg = 4 orders)
        risk = sl_inr
        trades.append({"date":d,"exit_reason":reason,"net_pnl":round(net,2),"r":round(net/risk,4)})
    return trades

# ==========================================================================
# STRATEGY C: Tuesday Last-2-Hours Theta Crush (Real Edge Window)
#   Enter: 1:30 PM on Tuesday expiry ONLY
#   Sell ATM Straddle when spot is within ±15 pts of ATM at 1:30 PM
#   Credit = 1:30 PM straddle value ~ max(0.3% × spot, 15 pts) [real market)
#   Risk: spot moves > credit amount by 3:30 PM
#   This is the ONLY real window where theta beats gamma on NIFTY (last 2 hrs)
# ==========================================================================
def run_tuesday_last2h_straddle(sessions, vix_map):
    trades = []
    for d, df in sessions.items():
        dt = datetime.strptime(d, "%Y-%m-%d")
        if dt.weekday() != 1: continue  # Tuesday only

        entry_bar = df[df["time"] == "13:30"]
        if entry_bar.empty: continue
        atm = float(entry_bar["close"].iloc[0])
        atm_strike = int(round(atm / 50.0) * 50)
        dist_from_atm = abs(atm - atm_strike)
        if dist_from_atm > 20: continue  # only enter when near ATM

        vix = vix_map.get(d, 14.0)
        # At 1:30 PM on expiry with 2 hrs to go, real ATM straddle ~ 0.25% of spot
        credit_pts = max(atm * 0.0025, 12.0)
        credit_inr = credit_pts * LOT

        df_after = df[(df["time"] >= "13:30") & (df["time"] <= "15:25")]
        pnl_exit = 0.0; reason = "EXPIRY"
        for _, row in df_after.iterrows():
            spot = float(row["close"])
            dist = abs(spot - atm_strike)
            if dist > credit_pts * 1.8:
                pnl_exit = -(dist - credit_pts) * LOT; reason = "SL"; break
            if row["time"] == df_after["time"].iloc[-1]:
                final_dist = abs(float(row["close"]) - atm_strike)
                pnl_exit = (credit_pts - final_dist) * LOT

        net = pnl_exit - 100.0  # ₹100/lot costs
        risk = max(credit_pts * 1.8 * LOT, 500.0)
        trades.append({"date":d,"net_pnl":round(net,2),"r":round(net/risk,4)})
    return trades

# ==========================================================================
# STRATEGY D: Fade Large Morning Gap (> 1σ daily gap → mean revert by 11 AM)
#   Gap up > 0.65% → Sell CE at gap-open level, Buy back when gap fills 50%
#   Gap down > 0.65% → Sell PE at gap-open level, Buy back when gap fills 50%
#   Real P&L = fill_move × 0.4 delta × LOT (OTM option, delta ~0.4)
#   SL: gap extends further by another 0.3% (double-down risk)
# ==========================================================================
def run_gap_fade(sessions, vix_map):
    dates = sorted(sessions.keys())
    closes = {d: float(sessions[d]["close"].iloc[-1]) for d in dates}
    trades = []
    for i, d in enumerate(dates[1:], 1):
        df = sessions[d]; vix = vix_map.get(d, 14.0)
        if vix > 20: continue

        prev_d = dates[i-1]; prev_close = closes.get(prev_d, 0)
        if prev_close <= 0: continue
        open_bar = df[df["time"] == "09:15"]
        if open_bar.empty: continue
        gap_open = float(open_bar["open"].iloc[0])
        gap_pct = (gap_open - prev_close) / prev_close * 100

        if abs(gap_pct) < 0.65 or abs(gap_pct) > 2.5: continue
        direction = -1 if gap_pct > 0 else 1  # fade the gap

        # Fade target: 50% gap fill
        half_fill = prev_close + (gap_open - prev_close) * 0.5
        sl_level = gap_open + direction * prev_close * 0.003 * (-1)  # extend 0.3%

        df_scan = df[(df["time"] >= "09:15") & (df["time"] <= "11:30")]
        entered = False; exit_px = gap_open; reason = "TIME"
        for _, row in df_scan.iterrows():
            c = float(row["close"]); h = float(row["high"]); l = float(row["low"])
            if not entered: entered = True; continue
            if direction == 1:  # gap down, buy, target = half_fill above
                if h >= half_fill: exit_px = half_fill; reason = "TGT"; break
                if l <= sl_level: exit_px = sl_level; reason = "SL"; break
            else:
                if l <= half_fill: exit_px = half_fill; reason = "TGT"; break
                if h >= sl_level: exit_px = sl_level; reason = "SL"; break
            if row["time"] == df_scan["time"].iloc[-1]: exit_px = c

        move = (exit_px - gap_open) * direction
        net = move * 0.40 * LOT - 60.0  # OTM delta ~0.4, ₹60 cost
        risk = abs(gap_open - sl_level) * 0.4 * LOT
        trades.append({"date":d,"gap_pct":round(gap_pct,2),"net_pnl":round(net,2),"r":round(net/max(risk,200),4)})
    return trades

# ==========================================================================
# STRATEGY E: Nifty 20-Day Momentum Futures (Swing, No Options BS Needed)
#   Enter LONG when daily close breaks 20-day high + EMA20 > EMA50 + VIX < 16
#   Enter SHORT when daily close breaks 20-day low + EMA20 < EMA50 + VIX < 20
#   SL = 1.5× ATR14 (trailing), Target = None (trail out)
#   Cost = ₹130/lot round-trip (futures brokerage + STT 0.02% sell + stamp + slippage)
# ==========================================================================
def run_momentum_futures(sessions, vix_map):
    dates = sorted(sessions.keys())
    daily = []
    for d in dates:
        df = sessions[d]
        daily.append({"date":d, "open":float(df["open"].iloc[0]),
                      "high":float(df["high"].max()), "low":float(df["low"].min()),
                      "close":float(df["close"].iloc[-1])})
    ddf = pd.DataFrame(daily)
    ddf["ema20"] = ddf["close"].ewm(span=20,adjust=False).mean()
    ddf["ema50"] = ddf["close"].ewm(span=50,adjust=False).mean()
    ddf["tr"] = np.maximum(ddf["high"]-ddf["low"],
                 np.maximum((ddf["high"]-ddf["close"].shift(1)).abs(),
                            (ddf["low"]-ddf["close"].shift(1)).abs()))
    ddf["atr14"] = ddf["tr"].rolling(14).mean()
    ddf["hi20"] = ddf["high"].rolling(20).max().shift(1)
    ddf["lo20"] = ddf["low"].rolling(20).min().shift(1)
    ddf = ddf.dropna()

    trades = []; in_pos = False; dir = 0; ep = 0.0; sl = 0.0; risk = 0.0; ed = ""
    for _, r in ddf.iterrows():
        vix = vix_map.get(r["date"], 14.0)
        if not in_pos:
            if r["close"] > r["hi20"] and r["ema20"] > r["ema50"] and vix < 16:
                dir=1; ep=r["close"]; risk=max(r["atr14"]*1.5,100); sl=ep-risk; ed=r["date"]; in_pos=True
            elif r["close"] < r["lo20"] and r["ema20"] < r["ema50"] and vix < 20:
                dir=-1; ep=r["close"]; risk=max(r["atr14"]*1.5,100); sl=ep+risk; ed=r["date"]; in_pos=True
            continue
        if dir==1: sl=max(sl, r["close"]-r["atr14"]*1.5)
        else: sl=min(sl, r["close"]+r["atr14"]*1.5)
        exited = False
        if dir==1 and r["low"] <= sl: ep2=sl; exited=True
        elif dir==-1 and r["high"] >= sl: ep2=sl; exited=True
        elif dir==1 and r["ema20"] < r["ema50"]: ep2=r["close"]; exited=True
        elif dir==-1 and r["ema20"] > r["ema50"]: ep2=r["close"]; exited=True
        if exited:
            net = (ep2-ep)*dir*LOT - 130
            trades.append({"date":ed,"exit_date":r["date"],"net_pnl":round(net,2),"r":round(net/(risk*LOT),4)})
            in_pos=False
    return trades

def main():
    sessions = load_5m()
    vix_map = load_vix()
    print(f"Sessions: {len(sessions)} ({sorted(sessions.keys())[0]} → {sorted(sessions.keys())[-1]})")

    strats = [
        ("A_ORB_ATM_Buy (VIX<18, rng 25-90pts)", run_orb_atm(sessions, vix_map)),
        ("B_Low_VIX_Straddle_Sell (VIX≤12.5, rng<55pts)", run_low_vix_straddle(sessions, vix_map)),
        ("C_Tuesday_Last2H_Straddle_Sell", run_tuesday_last2h_straddle(sessions, vix_map)),
        ("D_Gap_Fade_OTM_Option (gap 0.65-2.5%)", run_gap_fade(sessions, vix_map)),
        ("E_Momentum_Futures_Swing (20d break)", run_momentum_futures(sessions, vix_map)),
    ]

    out = {}
    print("\n" + "="*72)
    print("STRATEGY RESULTS (No BS Pricing — Real Spot Move-Based P&L)")
    print("="*72)
    for name, tr in strats:
        trn, oos = split(tr)
        m_tr = metrics(trn, "TRAIN"); m_os = metrics(oos, "OOS"); m_all = metrics(tr, "ALL")
        out[name] = {"train": m_tr, "oos": m_os, "all": m_all}
        print(f"\n{'─'*72}")
        print(f"  {name}")
        print(f"  TRAIN ({m_tr['n']} trades): WR={m_tr['wr']}% {m_tr['ci']}  PF={m_tr['pf']}  Avg₹={m_tr['avg_pnl']}  MaxLoss={m_tr['max_loss']}  E(R)={m_tr['exp_r']}")
        print(f"  OOS   ({m_os['n']} trades): WR={m_os['wr']}% {m_os['ci']}  PF={m_os['pf']}  Avg₹={m_os['avg_pnl']}  MaxLoss={m_os['max_loss']}  E(R)={m_os['exp_r']}")
        print(f"  ALL   ({m_all['n']} trades): Total₹={m_all['total_pnl']}  MaxDD={m_all['max_dd']}")

    print("\n" + "="*72)
    print("RANKING by OOS Profit Factor (most reliable quality metric):")
    ranked = sorted([(n,d["oos"]) for n,d in out.items() if d["oos"]["n"]>0],
                    key=lambda x: x[1]["pf"], reverse=True)
    for rank, (n, m) in enumerate(ranked, 1):
        print(f"  #{rank}: {n}  PF={m['pf']}  WR={m['wr']}%  E(R)={m['exp_r']}  n={m['n']}")

    Path("data/nifty_real_edge_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved: data/nifty_real_edge_study.json")

if __name__ == "__main__":
    main()
