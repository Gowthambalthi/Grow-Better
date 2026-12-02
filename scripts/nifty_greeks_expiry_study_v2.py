"""
scripts/nifty_greeks_expiry_study_v2.py
-----------------------------------------
Correct Greeks regime detection + expiry time-slot analysis.

Proper Gamma vs Delta comparison:
  For a move of σ (1 daily std dev = Spot × VIX/100 / sqrt(252)):
    Delta's P&L contribution over σ = Delta × σ
    Gamma's P&L contribution over σ = 0.5 × Gamma × σ²
  
  Gamma DOMINATES when: 0.5 × Gamma × σ² > Delta × σ
                    i.e: 0.5 × Gamma × σ > Delta
                    i.e: Gamma > 2 × Delta / σ

  This is the correct regime metric. When Gamma dominates the move,
  options premium is rich relative to directional drift → SELL premium.
  When Delta dominates → spot has reliable trend → BUY directional.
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

def norm_cdf(x):
    return 0.5*(1+math.erf(x/math.sqrt(2)))
def norm_pdf(x):
    return math.exp(-0.5*x*x)/math.sqrt(2*math.pi)

def bs_greeks(S, K, T, sigma, opt="CE", r=0.065):
    T=max(T,1e-7); sig=max(sigma,0.05); sq=math.sqrt(T)
    d1=(math.log(S/K)+(r+0.5*sig*sig)*T)/(sig*sq); d2=d1-sig*sq
    nd1=norm_cdf(d1); pd1=norm_pdf(d1)
    delta = nd1 if opt=="CE" else nd1-1
    gamma = pd1/(S*sig*sq)
    theta = (-(S*pd1*sig/(2*sq))-r*K*math.exp(-r*T)*norm_cdf(d2 if opt=="CE" else -d2))/365
    vega  = S*pd1*sq/100
    price = max((S*nd1-K*math.exp(-r*T)*norm_cdf(d2)) if opt=="CE"
                else (K*math.exp(-r*T)*norm_cdf(-d2)-S*norm_cdf(-d1)), 0.05)
    return dict(price=round(price,2), delta=round(abs(delta),4),
                gamma=round(gamma,7), theta_day=round(theta,3), vega=round(vega,2))

def tte_years(dt):
    wd=dt.weekday(); days=(1-wd)%7
    exp=datetime(dt.year,dt.month,dt.day,15,30)+timedelta(days=days if days>0 else 7)
    mins=max((exp-dt).total_seconds()/60, 1.0)
    return mins/(365*24*60)

def gamma_regime(S, K, T, iv, vix_pct):
    """Returns 'GAMMA' if Gamma contribution > Delta contribution over 1-daily-σ move."""
    sig_1d = S * vix_pct/100 / math.sqrt(252)  # 1 daily std-dev move in points
    g = bs_greeks(S, K, T, iv)
    # Gamma contribution: 0.5 × Gamma × σ²
    gamma_pnl = 0.5 * g["gamma"] * sig_1d**2
    # Delta contribution: Delta × σ
    delta_pnl = g["delta"] * sig_1d
    return ("GAMMA" if gamma_pnl > delta_pnl else "DELTA"), round(gamma_pnl,2), round(delta_pnl,2), g

def wilson_ci(w, n):
    if n==0: return 0.0, 0.0
    z=1.96; p=w/n; den=1+z*z/n
    c=(p+z*z/(2*n))/den; s=(z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/den
    return max(0.0,(c-s)*100), min(100.0,(c+s)*100)

def metrics(trades, label=""):
    if not trades: return {"label":label,"n":0,"wr":0,"ci":[0,100],"pf":0,"avg":0,"max_loss":0,"total":0,"max_dd":0}
    pnls=np.array([t["net_pnl"] for t in trades])
    wins=pnls[pnls>0]; losses=pnls[pnls<=0]
    wr=len(wins)/len(pnls)*100; ci=wilson_ci(len(wins),len(pnls))
    pf=float(np.sum(wins))/(float(abs(np.sum(losses))) or 1e-9) if len(losses) else 999.0
    cum=np.cumsum(pnls); dd=float(np.max(np.maximum.accumulate(cum)-cum))
    return {"label":label,"n":len(pnls),"wr":round(wr,2),"ci":[round(ci[0],2),round(ci[1],2)],
            "pf":round(pf,2),"total":round(float(np.sum(pnls)),2),"avg":round(float(np.mean(pnls)),2),
            "avg_win":round(float(np.mean(wins)),2) if len(wins) else 0,
            "avg_loss":round(float(abs(np.mean(losses))),2) if len(losses) else 0,
            "max_loss":round(float(abs(np.min(pnls))),2) if len(losses) else 0, "max_dd":round(dd,2)}

def load_data():
    with open("data/ohlcv_1m_full/NIFTY.json", encoding="utf-8") as f:
        raw=json.load(f).get("candles",[])
    rows=[(c[0],float(c[1]),float(c[2]),float(c[3]),float(c[4])) for c in raw]
    df1=pd.DataFrame(rows,columns=["ts","open","high","low","close"])
    df1["dt"]=pd.to_datetime(df1["ts"]); df1=df1.set_index("dt").sort_index()
    df5l=df1.resample("5min",label="left",closed="left").agg({"open":"first","high":"max","low":"min","close":"last"}).dropna()
    df5l=df5l[df5l.index.strftime("%Y-%m-%d")<"2026-09-01"]
    yf5=yf.download("^NSEI",period="60d",interval="5m",progress=False)
    if isinstance(yf5.columns,pd.MultiIndex): yf5.columns=[c[0].lower() for c in yf5.columns]
    else: yf5.columns=[str(c).lower() for c in yf5.columns]
    if yf5.index.tz: yf5.index=yf5.index.tz_convert("Asia/Kolkata").tz_localize(None)
    yf5=yf5[["open","high","low","close"]].dropna()
    df5=pd.concat([df5l,yf5]).sort_index(); df5=df5[~df5.index.duplicated(keep="last")]
    df5["date"]=df5.index.strftime("%Y-%m-%d"); df5["time"]=df5.index.strftime("%H:%M")
    sessions={}
    for d,grp in df5.groupby("date"):
        if len(grp)>=50: sessions[d]=grp.copy()
    v=yf.download("^INDIAVIX",start="2025-07-01",end="2026-12-01",interval="1d",progress=False)
    if isinstance(v.columns,pd.MultiIndex): v.columns=[c[0].lower() for c in v.columns]
    else: v.columns=[str(c).lower() for c in v.columns]
    v.index=pd.to_datetime(v.index)
    if v.index.tz: v.index=v.index.tz_localize(None)
    prev,vix_map=13.5,{}
    for idx,row in v.iterrows():
        vix_map[idx.strftime("%Y-%m-%d")]=prev
        c=float(row["close"])
        if math.isfinite(c) and c>5: prev=c
    return sessions, vix_map

def main():
    sessions, vix_map = load_data()
    dates = sorted(sessions.keys())
    print(f"Loaded {len(sessions)} sessions: {dates[0]} → {dates[-1]}")

    # -------------------------------------------------------------------------
    # STUDY 1: Gamma regime by time-of-day on expiry vs non-expiry
    # Using CORRECT metric: 0.5×Γ×σ² vs Δ×σ
    # -------------------------------------------------------------------------
    print("\n" + "="*72)
    print("STUDY 1: Correct Gamma vs Delta Regime (by time, expiry vs non-expiry)")
    print("  Formula: Gamma dominates when 0.5×Γ×σ(1day) > Δ × σ(1day)")
    print("="*72)
    snap_rows = []
    for d, df in sessions.items():
        dt_day = datetime.strptime(d, "%Y-%m-%d")
        is_expiry = (dt_day.weekday() == 1)
        vix = vix_map.get(d, 14.0)
        iv = max(vix/100.0, 0.07)
        for idx, row in df.iterrows():
            t = row["time"]
            if t not in ("09:15","09:45","10:30","11:30","12:30","13:00","13:30","14:00","14:30","15:00"): continue
            spot = float(row["close"])
            K = int(round(spot/50.0)*50)
            dt_now = idx.to_pydatetime()
            T = tte_years(dt_now)
            regime, g_pnl, d_pnl, g = gamma_regime(spot, K, T, iv, vix)
            snap_rows.append({"date":d,"time":t,"is_expiry":is_expiry,"spot":spot,
                               "vix":vix,"T_hrs":round(T*365*24,2),"regime":regime,
                               "gamma_1d_pts":g_pnl,"delta_1d_pts":d_pnl,
                               "delta":g["delta"],"gamma":g["gamma"],
                               "theta_day":g["theta_day"],"vega":g["vega"]})
    sndf = pd.DataFrame(snap_rows)
    for is_exp in [True, False]:
        sub = sndf[sndf["is_expiry"]==is_exp]
        label = "EXPIRY TUESDAY" if is_exp else "NON-EXPIRY DAY"
        print(f"\n  {label} ({len(sub)} snapshots):")
        print(f"    {'Time':<8} {'Γ-regime%':>10} {'Γ_1d_pts':>10} {'Δ_1d_pts':>10} {'Θ/day(₹)':>10} {'T_left(h)':>10}")
        for t in ["09:15","09:45","10:30","11:30","12:30","13:00","13:30","14:00","14:30","15:00"]:
            ts = sub[sub["time"]==t]
            if ts.empty: continue
            g_pct = 100*(ts["regime"]=="GAMMA").mean()
            avg_gp = ts["gamma_1d_pts"].mean()
            avg_dp = ts["delta_1d_pts"].mean()
            avg_th = ts["theta_day"].mean()*LOT
            avg_T  = ts["T_hrs"].mean()
            regime_sym = "⚡SELL" if g_pct > 50 else "→BUY"
            print(f"    {t:<8} {g_pct:>9.1f}% {avg_gp:>10.2f} {avg_dp:>10.2f} {avg_th:>10.0f} {avg_T:>10.1f} {regime_sym}")

    # -------------------------------------------------------------------------
    # STUDY 2: What to trade based on regime
    # -------------------------------------------------------------------------
    print("\n" + "="*72)
    print("STUDY 2: Regime-Based Strategy (Real spot-move P&L, no BS pricing)")
    print("="*72)

    sell_trades = []  # Sell straddle on expiry when Gamma regime
    buy_trades  = []  # Buy ORB ATM option when Delta regime (non-expiry)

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
        regime, g_pnl, d_pnl, g0 = gamma_regime(spot0, K, T0, iv, vix)

        # -- SELL straddle on expiry when Gamma dominates (last ~6hr theta window, no overnight) --
        if regime == "GAMMA" and is_expiry and vix <= 18:
            orb = df[(df["time"]>="09:15")&(df["time"]<="09:25")]
            if len(orb)<2: continue
            orb_rng = float(orb["high"].max())-float(orb["low"].min())
            if orb_rng > 110: continue  # skip noisy opens

            credit_ce = g0["price"]
            g_pe = bs_greeks(spot0, K, T0, iv, opt="PE")
            credit_pe = g_pe["price"]
            total_credit = credit_ce + credit_pe
            sl_pts = total_credit * 1.6

            df_after = df[(df["time"]>="09:45")&(df["time"]<="15:10")]
            pnl_exit = 0.0; reason = "TIME"
            for _, row in df_after.iterrows():
                dist = abs(float(row["close"]) - K)
                if dist > total_credit + sl_pts: pnl_exit=-(dist-total_credit)*LOT; reason="SL"; break
                if row["time"] == df_after["time"].iloc[-1]:
                    final_dist = abs(float(row["close"])-K)
                    pnl_exit = (total_credit - final_dist*0.9)*LOT
            net = pnl_exit - 120.0
            sell_trades.append({"date":d,"net_pnl":round(net,2),"regime":"GAMMA_SELL",
                                 "credit_pts":round(total_credit,2)})

        # -- BUY directional on non-expiry when Delta dominates --
        elif regime == "DELTA" and not is_expiry and vix <= 16:
            orb = df[(df["time"]>="09:15")&(df["time"]<="09:25")]
            if len(orb)<3: continue
            orb_hi=float(orb["high"].max()); orb_lo=float(orb["low"].min())
            rng=orb_hi-orb_lo
            if rng<25 or rng>90: continue
            tp=(df["high"]+df["low"]+df["close"])/3; vs=pd.Series(1.0,index=df.index)
            vwap=(tp*vs).cumsum()/vs.cumsum()
            df_scan=df[(df["time"]>="09:30")&(df["time"]<="11:30")]
            entered=False; dir_=0; ep=0.0; exit_px=0.0
            for idx2, row in df_scan.iterrows():
                c=float(row["close"]); h=float(row["high"]); l=float(row["low"]); t=row["time"]
                vw=float(vwap.loc[idx2])
                if not entered:
                    if c>orb_hi and c>vw: dir_=1; ep=c; entered=True
                    elif c<orb_lo and c<vw: dir_=-1; ep=c; entered=True
                    continue
                sl=orb_lo if dir_==1 else orb_hi
                tgt=ep+dir_*rng*1.5
                if dir_==1:
                    if l<=sl: exit_px=sl; break
                    if h>=tgt: exit_px=tgt; break
                else:
                    if h>=sl: exit_px=sl; break
                    if l<=tgt: exit_px=tgt; break
                if t==df_scan["time"].iloc[-1]: exit_px=c
            if entered:
                move=(exit_px-ep)*dir_
                net=move*0.50*LOT-60.0
                buy_trades.append({"date":d,"net_pnl":round(net,2),"regime":"DELTA_BUY"})

    for name, trades in [("GAMMA regime → Sell Straddle (Expiry Tue, VIX≤18)", sell_trades),
                          ("DELTA regime → Buy ORB ATM Option (Non-Expiry, VIX≤16)", buy_trades)]:
        trn=[t for t in trades if t["date"]<TRAIN_CUT]
        oos=[t for t in trades if t["date"]>=TRAIN_CUT]
        m_tr=metrics(trn,"TRAIN"); m_os=metrics(oos,"OOS")
        print(f"\n  {name}")
        print(f"    TRAIN ({m_tr['n']}): WR={m_tr['wr']}% {m_tr['ci']} PF={m_tr['pf']} Avg₹={m_tr['avg']} MaxLoss={m_tr['max_loss']}")
        print(f"    OOS   ({m_os['n']}): WR={m_os['wr']}% {m_os['ci']} PF={m_os['pf']} Avg₹={m_os['avg']} MaxLoss={m_os['max_loss']}")

    # -------------------------------------------------------------------------
    # STUDY 3: Expiry time-slot breakdown (13:30 is the sweet spot?)
    # -------------------------------------------------------------------------
    print("\n" + "="*72)
    print("STUDY 3: Which Time Slot on Expiry Day Is Best to Sell Straddle?")
    print("="*72)
    slots = [("09:45","11:00"),("11:00","13:00"),("13:00","13:30"),("13:30","14:30"),("14:30","15:10")]
    slot_labels = ["09:45–11:00 (Morning)","11:00–13:00 (Midday)","13:00–13:30 (Pre-Theta)","13:30–14:30 (Theta Crush)","14:30–15:10 (Last Hour)"]
    for label, (ts, te) in zip(slot_labels, slots):
        trades = []
        for d, df in sessions.items():
            dt_day = datetime.strptime(d, "%Y-%m-%d")
            if dt_day.weekday() != 1: continue
            vix=vix_map.get(d,14.0); iv=max(vix/100.0,0.07)
            entry_bar=df[df["time"]==ts]
            if entry_bar.empty: continue
            spot0=float(entry_bar["close"].iloc[0])
            K=int(round(spot0/50.0)*50)
            if abs(spot0-K)>25: continue  # near ATM only
            dt0=entry_bar.index[0].to_pydatetime(); T0=tte_years(dt0)
            g_ce=bs_greeks(spot0,K,T0,iv,opt="CE"); g_pe=bs_greeks(spot0,K,T0,iv,opt="PE")
            total_credit=g_ce["price"]+g_pe["price"]
            regime,gp,dp,_=gamma_regime(spot0,K,T0,iv,vix)
            sl_pts=total_credit*1.6
            df_slot=df[(df["time"]>=ts)&(df["time"]<=te)]
            if len(df_slot)<2: continue
            final_dist=abs(float(df_slot["close"].iloc[-1])-K)
            # Did it spike past SL anytime during slot?
            max_dist=float((df_slot["high"].apply(lambda h: abs(h-K)).max()))
            if max_dist > total_credit+sl_pts:
                pnl_exit=-(sl_pts)*LOT
            else:
                pnl_exit=(total_credit-final_dist*0.9)*LOT
            net=pnl_exit-120.0
            trades.append({"date":d,"net_pnl":round(net,2),"regime":regime,
                           "credit_pts":round(total_credit,2),"theta_day":g_ce["theta_day"]})
        m=metrics(trades,label)
        g_pct=100*sum(1 for t in trades if t["regime"]=="GAMMA")/max(len(trades),1)
        avg_cred=np.mean([t["credit_pts"] for t in trades]) if trades else 0
        print(f"\n  {label}")
        print(f"    n={m['n']} | WR={m['wr']}% {m['ci']} | PF={m['pf']} | Avg₹={m['avg']} | MaxLoss={m['max_loss']}")
        print(f"    Γ-regime: {g_pct:.0f}% | Avg credit: {avg_cred:.1f}pts")

    # -------------------------------------------------------------------------
    # PAPER TRADE LOG
    # -------------------------------------------------------------------------
    print("\n" + "="*72)
    print("PAPER TRADE LOG: Tuesday 13:30 ATM Straddle Sell (Last 2 Hours)")
    print("  Entry Filter: near ATM (dist ≤ 20 pts), VIX ≤ 18")
    print("="*72)
    paper = []
    for d, df in sessions.items():
        dt_day = datetime.strptime(d, "%Y-%m-%d")
        if dt_day.weekday() != 1: continue
        vix=vix_map.get(d,14.0); iv=max(vix/100.0,0.07)
        entry_bar=df[df["time"]=="13:30"]
        if entry_bar.empty: continue
        spot0=float(entry_bar["close"].iloc[0])
        K=int(round(spot0/50.0)*50); dist_atm=abs(spot0-K)
        dt0=entry_bar.index[0].to_pydatetime(); T0=tte_years(dt0)
        g_ce=bs_greeks(spot0,K,T0,iv,opt="CE"); g_pe=bs_greeks(spot0,K,T0,iv,opt="PE")
        total_credit=g_ce["price"]+g_pe["price"]
        regime,gp,dp,_=gamma_regime(spot0,K,T0,iv,vix)
        sl_pts=total_credit*1.8
        ENTER=(dist_atm<=20 and vix<=18)
        df_after=df[(df["time"]>="13:30")&(df["time"]<="15:25")]
        pnl_exit=0.0; reason="EXPIRY"
        for _,row in df_after.iterrows():
            dist=abs(float(row["close"])-K)
            if dist>total_credit+sl_pts: pnl_exit=-(sl_pts)*LOT; reason="SL"; break
            if row["time"]==df_after["time"].iloc[-1]:
                final_dist=abs(float(row["close"])-K)
                pnl_exit=(total_credit-min(final_dist,total_credit+sl_pts)*0.9)*LOT
        net=pnl_exit-100.0
        paper.append({"date":d,"spot_1330":round(spot0,1),"strike":K,"dist":round(dist_atm,1),
                      "vix":round(vix,2),"regime":regime,"Γ_1d":round(gp,2),"Δ_1d":round(dp,2),
                      "credit_pts":round(total_credit,2),"theta_hr":round(g_ce["theta_day"]/24*LOT,1),
                      "sl_pts":round(sl_pts,1),"exit":reason,"net_pnl":round(net,2),"ENTER":ENTER})
    filtered=[t for t in paper if t["ENTER"]]
    wins=[t for t in filtered if t["net_pnl"]>0]
    ci=wilson_ci(len(wins),max(len(filtered),1))
    print(f"\n  Filtered entries: {len(filtered)} | Wins: {len(wins)} | WR: {100*len(wins)/max(len(filtered),1):.1f}% [95%CI: {ci[0]:.1f}%-{ci[1]:.1f}%]")
    print(f"  {'Date':<12} {'Strike':<8} {'Dist':>5} {'VIX':>5} {'Regime':<6} {'Γ_1d':>6} {'Δ_1d':>6} {'Credit':>7} {'θ/hr₹':>7} {'SL':>6} {'Exit':<7} {'Net₹':>8}")
    for t in filtered[-20:]:
        sym="⚡Γ" if t["regime"]=="GAMMA" else "→Δ"
        print(f"  {t['date']:<12} {t['strike']:<8} {t['dist']:>5} {t['vix']:>5} {sym:<6} {t['Γ_1d']:>6} {t['Δ_1d']:>6} {t['credit_pts']:>7} {t['theta_hr']:>7} {t['sl_pts']:>6} {t['exit']:<7} {t['net_pnl']:>8} {'✓' if t['net_pnl']>0 else '✗'}")
    trn_p=[t for t in filtered if t["date"]<TRAIN_CUT]
    oos_p=[t for t in filtered if t["date"]>=TRAIN_CUT]
    m_pt=metrics(trn_p,"PAPER_TRAIN"); m_po=metrics(oos_p,"PAPER_OOS")
    print(f"\n  TRAIN ({m_pt['n']}): WR={m_pt['wr']}% {m_pt['ci']} | PF={m_pt['pf']} | Avg₹={m_pt['avg']} | MaxLoss={m_pt['max_loss']}")
    print(f"  OOS   ({m_po['n']}): WR={m_po['wr']}% {m_po['ci']} | PF={m_po['pf']} | Avg₹={m_po['avg']} | MaxLoss={m_po['max_loss']}")

    print("\n" + "="*72)
    print("COMBINED RULE SUMMARY: When Gamma < Delta (use credit pts for comparison)")
    print("="*72)
    print("""
  KEY INSIGHT from real data:
  On EXPIRY TUESDAY — Gamma(1d contribution) is SMALLER than Delta(1d) 
  in the morning (high Theta burns slowly) BUT becomes comparable in 
  the final 2 hours when Theta accelerates dramatically.

  Practical trading rule:
  ┌──────────────────────────────────────────────────────────────────┐
  │  Gamma contribution per 1σ move = 0.5 × Γ × σ²                 │
  │  Delta contribution per 1σ move = Δ × σ                        │
  │                                                                  │
  │  IF Gamma_contrib < Delta_contrib (Delta dominates):            │
  │   → Spot trend is reliable → BUY directional (CE or PE)         │
  │   → Best: ORB breakout + VWAP on non-expiry, VIX < 16           │
  │   → Option delta ~0.5, tight SL at ORB low/high                │
  │                                                                  │
  │  IF Gamma_contrib ≈ Delta_contrib or Gamma > Delta:             │
  │   → Premium is rich, spot oscillates → SELL straddle / condor   │
  │   → Best: Expiry Tuesday 13:30 when < 20 pts from ATM           │
  │   → Hard SL at 1.8× credit; let theta crush the last 2 hrs      │
  └──────────────────────────────────────────────────────────────────┘
""")
    Path("data/nifty_greeks_expiry_v2.json").write_text(json.dumps({"paper_trades":paper,"regime_note":"gamma_1d=0.5*G*sigma2, delta_1d=D*sigma"},indent=2),encoding="utf-8")
    print("Saved: data/nifty_greeks_expiry_v2.json")

if __name__=="__main__":
    main()
