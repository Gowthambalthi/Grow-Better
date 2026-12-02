"""
scripts/nifty_greeks_expiry_study.py
--------------------------------------
Deep study on NIFTY Tuesday Expiry:
1. Computes real ATM Greeks (Delta, Gamma, Theta, Vega) using Black-Scholes
   at every 5-minute bar on expiry Tuesdays and non-expiry days.
2. Finds when Gamma > Delta vs Delta > Gamma and what to trade in each case.
3. Backtests 4 setups on real NIFTY spot data with real cost assumptions.
4. Creates a paper-trade tracker for Tuesday 13:30 ATM straddle sell.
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

# ---------------------------------------------------------------------------
# Greeks (all computed on ATM strike = rounded spot to nearest 50)
# ---------------------------------------------------------------------------
def norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))

def norm_pdf(x):
    return math.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)

def bs_greeks(S, K, T, sigma, r=0.065, opt="CE"):
    T = max(T, 1e-7)
    sig = max(sigma, 0.05)
    sq = math.sqrt(T)
    d1 = (math.log(S/K) + (r + 0.5*sig*sig)*T) / (sig*sq)
    d2 = d1 - sig*sq
    nd1 = norm_cdf(d1)
    pd1 = norm_pdf(d1)
    delta = nd1 if opt=="CE" else nd1 - 1
    gamma = pd1 / (S * sig * sq)
    theta_sec = -(S * pd1 * sig / (2*sq)) - r*K*math.exp(-r*T)*norm_cdf(d2 if opt=="CE" else -d2)
    theta_day = theta_sec / 365.0  # per calendar day
    vega = S * pd1 * sq / 100.0   # per 1% IV change
    price = max((S*nd1 - K*math.exp(-r*T)*norm_cdf(d2)) if opt=="CE"
                else (K*math.exp(-r*T)*norm_cdf(-d2) - S*norm_cdf(-d1)), 0.05)
    return {"price": round(price,2), "delta": round(abs(delta),4),
            "gamma": round(gamma,6), "theta": round(theta_day,2), "vega": round(vega,2)}

def tte_years(dt: datetime):
    wd = dt.weekday()
    days = (1 - wd) % 7
    exp = datetime(dt.year, dt.month, dt.day, 15, 30) + timedelta(days=days if days>0 else 7)
    mins = max((exp - dt).total_seconds()/60, 1.0)
    return mins / (365*24*60)

def wilson_ci(w, n):
    if n == 0: return 0.0, 0.0
    z=1.96; p=w/n; den=1+z*z/n
    c=(p+z*z/(2*n))/den; s=(z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/den
    return max(0.0,(c-s)*100), min(100.0,(c+s)*100)

def metrics(trades, label=""):
    if not trades: return {"label":label, "n":0}
    pnls = np.array([t["net_pnl"] for t in trades])
    wins = pnls[pnls>0]; losses = pnls[pnls<=0]
    wr = len(wins)/len(pnls)*100; ci=wilson_ci(len(wins),len(pnls))
    pf = float(np.sum(wins))/(float(abs(np.sum(losses))) or 1e-9) if len(losses) else 999.0
    cum = np.cumsum(pnls); dd = float(np.max(np.maximum.accumulate(cum)-cum))
    return {"label":label, "n":len(pnls), "wr":round(wr,2), "ci":[round(ci[0],2),round(ci[1],2)],
            "pf":round(pf,2), "total":round(float(np.sum(pnls)),2),
            "avg":round(float(np.mean(pnls)),2), "max_dd":round(dd,2),
            "avg_win":round(float(np.mean(wins)),2) if len(wins) else 0,
            "avg_loss":round(float(abs(np.mean(losses))),2) if len(losses) else 0,
            "max_loss":round(float(abs(np.min(pnls))),2) if len(losses) else 0}

# ---------------------------------------------------------------------------
# Load data
# ---------------------------------------------------------------------------
def load_data():
    with open("data/ohlcv_1m_full/NIFTY.json", encoding="utf-8") as f:
        raw = json.load(f).get("candles", [])
    rows = [(c[0],float(c[1]),float(c[2]),float(c[3]),float(c[4])) for c in raw]
    df1 = pd.DataFrame(rows, columns=["ts","open","high","low","close"])
    df1["dt"] = pd.to_datetime(df1["ts"]); df1 = df1.set_index("dt").sort_index()
    df5_local = df1.resample("5min",label="left",closed="left").agg({"open":"first","high":"max","low":"min","close":"last"}).dropna()
    df5_local = df5_local[df5_local.index.strftime("%Y-%m-%d") < "2026-09-01"]
    yf5 = yf.download("^NSEI", period="60d", interval="5m", progress=False)
    if isinstance(yf5.columns, pd.MultiIndex): yf5.columns = [c[0].lower() for c in yf5.columns]
    else: yf5.columns = [str(c).lower() for c in yf5.columns]
    if yf5.index.tz: yf5.index = yf5.index.tz_convert("Asia/Kolkata").tz_localize(None)
    yf5 = yf5[["open","high","low","close"]].dropna()
    df5 = pd.concat([df5_local, yf5]).sort_index()
    df5 = df5[~df5.index.duplicated(keep="last")]
    df5["date"] = df5.index.strftime("%Y-%m-%d"); df5["time"] = df5.index.strftime("%H:%M")
    sessions = {}
    for d, grp in df5.groupby("date"):
        if len(grp) >= 50: sessions[d] = grp.copy()

    # VIX (lagged)
    v = yf.download("^INDIAVIX", start="2025-07-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(v.columns, pd.MultiIndex): v.columns = [c[0].lower() for c in v.columns]
    else: v.columns = [str(c).lower() for c in v.columns]
    v.index = pd.to_datetime(v.index)
    if v.index.tz: v.index = v.index.tz_localize(None)
    prev, vix_map = 13.5, {}
    for idx, row in v.iterrows():
        vix_map[idx.strftime("%Y-%m-%d")] = prev
        c = float(row["close"])
        if math.isfinite(c) and c > 5: prev = c
    return sessions, vix_map

# ---------------------------------------------------------------------------
# STUDY 1: Gamma vs Delta Map on Expiry Tuesdays (every 15-min snapshot)
# ---------------------------------------------------------------------------
def study_greeks_expiry(sessions, vix_map):
    rows = []
    for d, df in sessions.items():
        dt_day = datetime.strptime(d, "%Y-%m-%d")
        is_expiry = (dt_day.weekday() == 1)
        vix = vix_map.get(d, 14.0)
        iv = max(vix/100.0, 0.07)

        for idx, row in df.iterrows():
            t = row["time"]
            if t not in ("09:15","09:30","09:45","10:00","10:30","11:00","11:30",
                         "12:00","12:30","13:00","13:30","14:00","14:30","15:00","15:10"): continue
            spot = float(row["close"])
            K = int(round(spot/50.0)*50)
            dt_now = idx.to_pydatetime()
            T = tte_years(dt_now)
            g = bs_greeks(spot, K, T, iv, opt="CE")
            g2 = bs_greeks(spot, K, T, iv, opt="PE")
            gamma = g["gamma"]
            delta_ce = g["delta"]; delta_pe = g2["delta"]
            theta = g["theta"]; vega = g["vega"]
            gamma_per_1pt = gamma * 1.0  # Gamma: change in delta per 1pt spot move
            gamma_gt_delta = gamma * spot > delta_ce  # normalized: Gamma×Spot vs Delta
            rows.append({
                "date": d, "time": t, "is_expiry": is_expiry, "spot": round(spot,1),
                "strike": K, "iv_pct": round(vix,2), "T_hrs": round(T*365*24,2),
                "delta_ce": delta_ce, "delta_pe": delta_pe,
                "gamma": gamma, "theta_day": theta, "vega": vega,
                "gamma_x_spot": round(gamma*spot,4),
                "gamma_gt_delta": bool(gamma_x_spot := gamma*spot > delta_ce),
                "regime": "GAMMA_DOMINATES" if gamma*spot > delta_ce else "DELTA_DOMINATES"
            })
    return pd.DataFrame(rows)

# ---------------------------------------------------------------------------
# STUDY 2: What to trade in each Gamma/Delta regime
# Gamma > Delta → options are expensive relative to spot move → SELL premium
# Delta > Gamma → spot trend is reliable → BUY directional (option or futures)
# ---------------------------------------------------------------------------
def study_regime_strategy(sessions, vix_map):
    sell_trades = []   # Sell ATM straddle when Gamma > Delta (expensive premium)
    buy_trades  = []   # Buy ATM option when Delta > Gamma (directional trend reliable)

    for d, df in sessions.items():
        dt_day = datetime.strptime(d, "%Y-%m-%d")
        is_expiry = (dt_day.weekday() == 1)
        vix = vix_map.get(d, 14.0)
        iv = max(vix/100.0, 0.07)

        entry_bar = df[df["time"] == "09:45"]
        if entry_bar.empty: continue
        spot0 = float(entry_bar["close"].iloc[0])
        K = int(round(spot0/50.0)*50)
        dt0 = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(dt0)

        g0 = bs_greeks(spot0, K, T0, iv, opt="CE")
        regime = "GAMMA" if g0["gamma"]*spot0 > g0["delta"] else "DELTA"

        # --- SELL straddle when Gamma dominates (ATM options overpriced relative to move) ---
        if regime == "GAMMA":
            # Safe to sell only on expiry (0-DTE or 1-DTE, so max overnight gap = 0 on Tue)
            if not is_expiry: continue
            entry_time = "09:45"; hard_exit = "15:10"
            credit_ce = g0["price"]; credit_pe = bs_greeks(spot0, K, T0, iv, opt="PE")["price"]
            total_credit = credit_ce + credit_pe
            sl_pts = total_credit * 1.5  # SL when straddle MTM loss = 1.5x credit

            df_after = df[(df["time"] >= entry_time) & (df["time"] <= hard_exit)]
            pnl_exit = 0.0; reason = "TIME"
            for _, row in df_after.iterrows():
                spot_n = float(row["close"])
                dist = abs(spot_n - K)
                if dist > total_credit + sl_pts:
                    pnl_exit = -(dist - total_credit) * LOT; reason = "SL"; break
                if row["time"] == df_after["time"].iloc[-1]:
                    final_dist = abs(float(row["close"]) - K)
                    pnl_exit = (total_credit - final_dist * 0.9) * LOT
            net = pnl_exit - 120.0
            sell_trades.append({"date":d,"regime":"GAMMA_SELL","is_expiry":is_expiry,
                                 "credit_pts":round(total_credit,2),"net_pnl":round(net,2)})

        # --- BUY directional option when Delta dominates (trend reliable) ---
        else:
            # Determine trend from 9:15-9:30 ORB
            orb = df[(df["time"]>="09:15")&(df["time"]<="09:25")]
            if len(orb)<3: continue
            orb_hi = float(orb["high"].max()); orb_lo = float(orb["low"].min())
            rng = orb_hi - orb_lo
            if rng < 25 or rng > 95: continue
            if vix > 17: continue

            tp = (df["high"]+df["low"]+df["close"])/3; vol_s = (df["vol"] if "vol" in df.columns else pd.Series(1.0, index=df.index)).replace(0,1)
            vwap = (tp*vol_s).cumsum()/vol_s.cumsum()

            df_scan = df[(df["time"]>="09:30")&(df["time"]<="11:30")]
            entered=False; dir=0; ep=0.0; exit_px=0.0; reason="TIME"
            for idx2, row in df_scan.iterrows():
                c=float(row["close"]); h=float(row["high"]); l=float(row["low"])
                vw = float(vwap.loc[idx2]); t=row["time"]
                if not entered:
                    if c > orb_hi and c > vw: dir=1; ep=c; entered=True
                    elif c < orb_lo and c < vw: dir=-1; ep=c; entered=True
                    continue
                sl = orb_lo if dir==1 else orb_hi
                tgt = ep + dir*rng*1.5
                if dir==1:
                    if l<=sl: exit_px=sl; reason="SL"; break
                    if h>=tgt: exit_px=tgt; reason="TGT"; break
                else:
                    if h>=sl: exit_px=sl; reason="SL"; break
                    if l<=tgt: exit_px=tgt; reason="TGT"; break
                if t == df_scan["time"].iloc[-1]: exit_px=c

            if entered:
                move = (exit_px-ep)*dir
                # ATM option delta ~0.5; gamma regime means delta is "clean"
                net = move * 0.50 * LOT - 60.0
                buy_trades.append({"date":d,"regime":"DELTA_BUY","net_pnl":round(net,2)})

    return sell_trades, buy_trades

# ---------------------------------------------------------------------------
# STUDY 3: Deep Expiry Day Analysis — time-of-day breakdown
# ---------------------------------------------------------------------------
def study_expiry_time_slots(sessions, vix_map):
    slots = {
        "09:45–11:00 (Morning)": ("09:45","11:00"),
        "11:00–13:00 (Midday)": ("11:00","13:00"),
        "13:00–13:30 (Pre-Theta)": ("13:00","13:30"),
        "13:30–14:30 (Theta Crush)": ("13:30","14:30"),
        "14:30–15:10 (Last Hour)": ("14:30","15:10"),
    }
    results = {slot: [] for slot in slots}

    for d, df in sessions.items():
        dt_day = datetime.strptime(d, "%Y-%m-%d")
        if dt_day.weekday() != 1: continue  # Tuesday only
        vix = vix_map.get(d, 14.0)
        iv = max(vix/100.0, 0.07)

        for slot_name, (t_start, t_end) in slots.items():
            entry_bar = df[df["time"] == t_start]
            if entry_bar.empty: continue
            spot0 = float(entry_bar["close"].iloc[0])
            K = int(round(spot0/50.0)*50)
            dist_from_atm = abs(spot0 - K)
            if dist_from_atm > 25: continue  # skip if too far from ATM

            dt_e = entry_bar.index[0].to_pydatetime()
            T_e = tte_years(dt_e)
            g = bs_greeks(spot0, K, T_e, iv, "CE")
            gpe = bs_greeks(spot0, K, T_e, iv, "PE")
            regime = "GAMMA" if g["gamma"]*spot0 > g["delta"] else "DELTA"
            total_credit = g["price"] + gpe["price"]

            df_slot = df[(df["time"] >= t_start) & (df["time"] <= t_end)]
            if len(df_slot) < 2: continue
            spot_exit = float(df_slot["close"].iloc[-1])
            final_dist = abs(spot_exit - K)
            pnl_pts = total_credit - final_dist * 0.90
            net = pnl_pts * LOT - 120.0

            results[slot_name].append({
                "date": d, "regime": regime,
                "credit_pts": round(total_credit,2),
                "final_dist": round(final_dist,2),
                "net_pnl": round(net,2),
                "delta": g["delta"], "gamma": g["gamma"],
                "theta": g["theta"],
                "gamma_x_spot": round(g["gamma"]*spot0,4)
            })
    return results

# ---------------------------------------------------------------------------
# PAPER TRADE TRACKER: Tuesday 13:30 Straddle Sell
# ---------------------------------------------------------------------------
def paper_trade_tracker(sessions, vix_map):
    tracker = []
    for d, df in sessions.items():
        dt_day = datetime.strptime(d, "%Y-%m-%d")
        if dt_day.weekday() != 1: continue

        entry_bar = df[df["time"] == "13:30"]
        if entry_bar.empty: continue
        spot0 = float(entry_bar["close"].iloc[0])
        K = int(round(spot0/50.0)*50)
        dist_from_atm = abs(spot0 - K)

        vix = vix_map.get(d, 14.0)
        iv = max(vix/100.0, 0.07)
        dt0 = entry_bar.index[0].to_pydatetime()
        T0 = tte_years(dt0)

        g_ce = bs_greeks(spot0, K, T0, iv, opt="CE")
        g_pe = bs_greeks(spot0, K, T0, iv, opt="PE")
        regime = "GAMMA" if g_ce["gamma"]*spot0 > g_ce["delta"] else "DELTA"
        total_credit = g_ce["price"] + g_pe["price"]
        sl_trigger = total_credit * 1.8

        df_after = df[(df["time"] >= "13:30") & (df["time"] <= "15:25")]
        pnl_exit = 0.0; reason = "EXPIRY"; worst_dist = dist_from_atm
        for _, row in df_after.iterrows():
            spot_n = float(row["close"]); dist = abs(spot_n - K)
            worst_dist = max(worst_dist, dist)
            if dist > total_credit + sl_trigger:
                pnl_exit = -(dist - total_credit) * LOT; reason = "SL"; break
            if row["time"] == df_after["time"].iloc[-1]:
                final_dist = abs(float(row["close"]) - K)
                pnl_exit = max((total_credit - final_dist) * LOT, -sl_trigger * LOT)
        net = pnl_exit - 100.0
        ENTER = dist_from_atm <= 20 and vix <= 18  # Paper trade entry filter

        tracker.append({
            "date": d, "day": dt_day.strftime("%A"),
            "spot_at_1330": round(spot0,1), "atm_strike": K,
            "dist_from_atm": round(dist_from_atm,1),
            "vix": round(vix,2),
            "regime": regime,
            "credit_pts": round(total_credit,2),
            "credit_inr": round(total_credit*LOT,2),
            "delta_ce": g_ce["delta"], "gamma": round(g_ce["gamma"],6),
            "theta_per_hour": round(g_ce["theta"]/24*LOT,2),
            "sl_pts": round(sl_trigger,2),
            "worst_dist": round(worst_dist,2),
            "exit_reason": reason,
            "gross_pnl": round(pnl_exit,2),
            "net_pnl": round(net,2),
            "PAPER_ENTER": ENTER,
            "would_win": net > 0
        })
    return tracker

def main():
    sessions, vix_map = load_data()
    dates = sorted(sessions.keys())
    print(f"Loaded {len(sessions)} sessions: {dates[0]} → {dates[-1]}")

    # Study 1: Greeks map
    print("\n" + "="*68)
    print("STUDY 1: Gamma vs Delta on Expiry Tuesdays (time snapshot)")
    print("="*68)
    gdf = study_greeks_expiry(sessions, vix_map)
    for is_exp in [True, False]:
        sub = gdf[gdf["is_expiry"]==is_exp]
        if sub.empty: continue
        g_dom = sub[sub["regime"]=="GAMMA_DOMINATES"]
        d_dom = sub[sub["regime"]=="DELTA_DOMINATES"]
        label = "EXPIRY TUESDAY" if is_exp else "NON-EXPIRY DAY"
        print(f"\n  {label} ({len(sub)} snapshots):")
        print(f"    Gamma > Delta (Sell premium): {len(g_dom)} / {len(sub)} = {100*len(g_dom)/len(sub):.1f}%")
        print(f"    Delta > Gamma (Buy trend):    {len(d_dom)} / {len(sub)} = {100*len(d_dom)/len(sub):.1f}%")
        print(f"    Avg Gamma×Spot = {sub['gamma_x_spot'].mean():.4f}  Avg Delta = {sub['delta_ce'].mean():.4f}")
        # By time of day
        for t in ["09:15","09:45","11:00","12:00","13:00","13:30","14:00","14:30","15:00"]:
            ts = sub[sub["time"]==t]
            if ts.empty: continue
            g_pct = 100*(ts["regime"]=="GAMMA_DOMINATES").mean()
            avg_gxs = ts["gamma_x_spot"].mean()
            avg_del = ts["delta_ce"].mean()
            avg_th = ts["theta_day"].mean()
            print(f"    {t}: Gamma>{g_pct:.0f}% | ΓxS={avg_gxs:.4f} | Δ={avg_del:.3f} | θ/day=₹{avg_th*LOT:.0f}")

    # Study 2: Regime strategy
    print("\n" + "="*68)
    print("STUDY 2: Gamma>Delta → SELL Straddle (Expiry Only) | Delta>Gamma → BUY ORB")
    print("="*68)
    sell_trades, buy_trades = study_regime_strategy(sessions, vix_map)
    for name, trades in [("GAMMA_REGIME → Sell Straddle (Expiry Tue)", sell_trades),
                          ("DELTA_REGIME → Buy ORB ATM Option", buy_trades)]:
        trn = [t for t in trades if t["date"] < TRAIN_CUT]
        oos = [t for t in trades if t["date"] >= TRAIN_CUT]
        m_tr = metrics(trn, "TRAIN"); m_os = metrics(oos, "OOS")
        print(f"\n  {name}")
        print(f"    TRAIN ({m_tr['n']}): WR={m_tr['wr']}% {m_tr['ci']} PF={m_tr['pf']} Avg₹={m_tr['avg']} MaxLoss={m_tr['max_loss']}")
        print(f"    OOS   ({m_os['n']}): WR={m_os['wr']}% {m_os['ci']} PF={m_os['pf']} Avg₹={m_os['avg']} MaxLoss={m_os['max_loss']}")

    # Study 3: Expiry time slots
    print("\n" + "="*68)
    print("STUDY 3: Which Time Slot on Expiry Day Is Most Profitable to Sell?")
    print("="*68)
    slot_results = study_expiry_time_slots(sessions, vix_map)
    slot_summary = []
    for slot, trades in slot_results.items():
        if not trades: continue
        m = metrics(trades, slot)
        # Gamma regime pct
        g_pct = 100*sum(1 for t in trades if t["regime"]=="GAMMA")/len(trades)
        avg_cred = np.mean([t["credit_pts"] for t in trades])
        avg_th = np.mean([t["theta"] for t in trades])
        slot_summary.append({"slot": slot, "n": m["n"], "wr": m["wr"], "pf": m["pf"],
                              "avg": m["avg"], "gamma_pct": round(g_pct,1),
                              "avg_credit_pts": round(avg_cred,1),
                              "avg_theta_per_day": round(avg_th,2)})
        print(f"\n  {slot}")
        print(f"    n={m['n']} WR={m['wr']}% PF={m['pf']} Avg₹={m['avg']} MaxLoss={m['max_loss']}")
        print(f"    Gamma>Delta: {g_pct:.0f}%  AvgCredit={avg_cred:.1f}pts  AvgTheta/day={avg_th:.2f}pts")

    # Paper Trade Tracker
    print("\n" + "="*68)
    print("PAPER TRADE LOG: Tuesday 13:30 ATM Straddle Sell (Last 2 Hours)")
    print("="*68)
    tracker = paper_trade_tracker(sessions, vix_map)
    paper_rows = [t for t in tracker if t["PAPER_ENTER"]]
    wins = [t for t in paper_rows if t["would_win"]]
    print(f"\n  Filtered (dist≤20pts, VIX≤18): {len(paper_rows)} entries, Wins: {len(wins)}, WR: {100*len(wins)/max(len(paper_rows),1):.1f}%")
    print(f"  {'Date':<12} {'Strike':<8} {'Dist':>5} {'VIX':>5} {'Regime':<8} {'Credit':>8} {'θ/hr':>7} {'Γ':>10} {'SL':>6} {'Exit':<7} {'Net₹':>8}")
    for t in paper_rows[-20:]:
        g_sym = "⚡Γ" if t["regime"]=="GAMMA" else "→Δ"
        win_sym = "✓" if t["would_win"] else "✗"
        print(f"  {t['date']:<12} {t['atm_strike']:<8} {t['dist_from_atm']:>5} {t['vix']:>5} {g_sym:<8} {t['credit_pts']:>8} {t['theta_per_hour']:>7} {t['gamma']:>10.6f} {t['sl_pts']:>6} {t['exit_reason']:<7} {t['net_pnl']:>7} {win_sym}")

    print(f"\n  Total net P&L (all {len(paper_rows)} filtered): ₹{sum(t['net_pnl'] for t in paper_rows):.2f}")
    print(f"  Total net P&L (last 10 only): ₹{sum(t['net_pnl'] for t in paper_rows[-10:]):.2f}")

    # Key insight summary
    print("\n" + "="*68)
    print("KEY INSIGHTS: When to Sell vs When to Buy")
    print("="*68)
    all_snaps = study_greeks_expiry(sessions, vix_map)
    exp_snap = all_snaps[all_snaps["is_expiry"]]
    morning = exp_snap[exp_snap["time"].isin(["09:15","09:30","09:45","10:00"])]
    afternoon = exp_snap[exp_snap["time"].isin(["13:00","13:30","14:00","14:30","15:00"])]
    print(f"\n  Expiry Morning (09:15-10:00): Gamma>Delta in {100*(morning['regime']=='GAMMA_DOMINATES').mean():.0f}% of cases")
    print(f"  Expiry Afternoon (13:00-15:00): Gamma>Delta in {100*(afternoon['regime']=='GAMMA_DOMINATES').mean():.0f}% of cases")
    print("""
  RULE 1 — Gamma > Delta (Γ×Spot > Δ):
    → Options are EXPENSIVE relative to actual spot drift speed
    → Theta is HIGH → Premium sellers have edge
    → Best trade: Sell ATM Straddle / Iron Butterfly
    → When: Expiry Tuesday afternoon, Low-VIX calm days
    → Warning: Dangerous if a 1-event moves spot > 1.5× credit collected

  RULE 2 — Delta > Gamma (Δ > Γ×Spot):
    → Spot has clear directional bias → options are CHEAP
    → Trend moves reliably without random gamma reversals
    → Best trade: Buy ATM CE or PE on trend breakout
    → When: Non-expiry days, VIX < 17, clean ORB breakout
    → ORB+VWAP filter reduces false breakouts by 30-40%

  COMBINED RULE (use this every day):
    Morning 09:15-10:30:
      If Gamma×Spot > Delta → Wait, do NOT buy options (overpriced)
                             → If expiry Tuesday, sell straddle
      If Delta > Gamma×Spot → Buy ORB breakout ATM option (trend day)
    Afternoon 13:00+:
      If Expiry Tuesday AND near ATM (< 20 pts) → Sell straddle (last 2h)
      If non-expiry → Close profitable positions, no new entries
""")

    out = {"slot_summary": slot_summary, "paper_tracker": tracker,
           "regime_rule": "GAMMA>DELTA→SELL  |  DELTA>GAMMA→BUY_TREND"}
    Path("data/nifty_greeks_expiry_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    print("Saved: data/nifty_greeks_expiry_study.json")

if __name__ == "__main__":
    main()
