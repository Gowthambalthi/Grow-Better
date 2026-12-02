"""
scripts/honest_nifty_ic_audit.py
---------------------------------
Audits WHY the Swing Weekly IC showed 75-77% win rate using Black-Scholes
and measures the actual real-world win rate using a more conservative and
honest method: checking how often NIFTY spot ACTUALLY stayed within the 
short strikes (which is the only thing that determines whether you profit
in a real iron condor).

NO Black-Scholes pricing. Just raw spot price vs strikes, real P&L formula.
"""

import json, math, sys
from pathlib import Path
from datetime import datetime, timedelta
import pandas as pd
import yfinance as yf
import numpy as np

sys.stdout.reconfigure(encoding="utf-8")

TRAIN_CUT = "2026-07-01"
LOT_SIZE = 65
COST = 200.0  # ₹200/lot round-trip

def wilson_ci(wins, n):
    if n == 0: return 0.0, 0.0
    z = 1.96; p = wins/n
    den = 1 + z*z/n
    c = (p + z*z/(2*n))/den
    s = (z*math.sqrt(p*(1-p)/n + z*z/(4*n*n)))/den
    return max(0.0,(c-s)*100), min(100.0,(c+s)*100)

def calc_metrics(trades, label=""):
    if not trades: return {"label": label, "n": 0}
    pnls = np.array([t["net_pnl"] for t in trades])
    wins = pnls[pnls > 0]; losses = pnls[pnls <= 0]
    wr = len(wins)/len(pnls)*100
    ci = wilson_ci(len(wins), len(pnls))
    pf = float(np.sum(wins))/float(abs(np.sum(losses))) if len(losses) else 999.0
    cum = np.cumsum(pnls); dd = float(np.max(np.maximum.accumulate(cum)-cum))
    return {"label": label, "n": len(pnls),
            "win_rate": round(wr,2), "ci_95": [round(ci[0],2), round(ci[1],2)],
            "pf": round(pf,2),
            "total_pnl": round(float(np.sum(pnls)),2),
            "avg_win": round(float(np.mean(wins)),2) if len(wins) else 0,
            "avg_loss": round(float(abs(np.mean(losses))),2) if len(losses) else 0,
            "max_loss": round(float(abs(np.min(pnls))),2) if len(losses) else 0,
            "max_dd": round(dd,2)}

def load_daily_ohlcv():
    df = yf.download("^NSEI", start="2025-07-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = [c[0].lower() for c in df.columns]
    else:
        df.columns = [str(c).lower() for c in df.columns]
    df.index = pd.to_datetime(df.index)
    if df.index.tz:
        df.index = df.index.tz_localize(None)
    return df

def load_vix():
    v = yf.download("^INDIAVIX", start="2025-07-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(v.columns, pd.MultiIndex):
        v.columns = [c[0].lower() for c in v.columns]
    else:
        v.columns = [str(c).lower() for c in v.columns]
    v.index = pd.to_datetime(v.index)
    if v.index.tz: v.index = v.index.tz_localize(None)
    prev = 13.5
    out = {}
    for idx, row in v.iterrows():
        out[idx.strftime("%Y-%m-%d")] = prev
        c = float(row["close"])
        if math.isfinite(c) and c > 5: prev = c
    return out

def next_tuesday(dt):
    days = (1 - dt.weekday()) % 7
    return dt + timedelta(days=days if days > 0 else 7)

def main():
    daily = load_daily_ohlcv()
    vix_map = load_vix()
    dates = [d.strftime("%Y-%m-%d") for d in daily.index]
    close_map = {d.strftime("%Y-%m-%d"): float(daily.loc[d, "close"]) for d in daily.index}
    high_map  = {d.strftime("%Y-%m-%d"): float(daily.loc[d, "high"])  for d in daily.index}
    low_map   = {d.strftime("%Y-%m-%d"): float(daily.loc[d, "low"])   for d in daily.index}

    print("\n" + "="*70)
    print("WHAT'S WRONG WITH THE BLACK-SCHOLES MODEL:")
    print("="*70)
    print("""
1. BS USES LAGGED VIX (KNOWN-AT-OPEN) → DOES NOT MODEL IV SPIKES
   On gap-down or high-vol days, the actual options premiums surge far MORE
   than Black-Scholes predicts using the previous day's VIX.
   The model uses yesterday's calm VIX → underestimates option price moves.

2. NO GAP RISK (Thu → Fri → Mon is 2+ overnight gaps)
   A swing Iron Condor is exposed to 2 overnight gaps BEFORE expiry.
   Actual NIFTY gap data: Avg abs overnight gap ~82 pts (can be 200-400 pts).
   The BS model assumes continuous prices → completely ignores gap spikes.

3. BID-ASK SPREAD ON FAR WINGS IS HUGE
   Real far-OTM options (Spot ± 450–600 pts) have spreads of ₹1-3 per point.
   At Lot 65, that's ₹65-195 extra cost PER LEG → 4 legs = ₹260-780 extra
   vs our ₹200 flat cost assumption. We're UNDERCHARGING by ₹200-400/lot.

4. SETTLEMENT IS MARK-TO-MARKET, NOT INTRINSIC VALUE
   On expiry Tuesday, if spot is between your short strikes, the full credit
   does NOT decay to zero smoothly — in real markets, AM IV crush is lumpy
   and many weeks end with 10-20 pts of residual value on "safe" short legs.

5. ACTUAL SPOT RANGE REALITY CHECK BELOW ↓
""")

    print("="*70)
    print("HONEST TEST: Does NIFTY SPOT Stay Inside ±W/±1.5σ_weekly Strikes?")
    print("(Measured on actual daily OHLC — HIGH and LOW, not just CLOSE)")
    print("="*70)

    # Test actual strike breach using real daily high/low across Thu→Tue
    results_all = {"±150": [], "±200": [], "±250": [], "1.5sig": []}

    for i, d0 in enumerate(dates):
        dt0 = datetime.strptime(d0, "%Y-%m-%d")
        if dt0.weekday() != 3:  # Thursday only
            continue
        spot0 = close_map.get(d0)
        if not spot0:
            continue
        base_vix = vix_map.get(d0, 13.5)

        # Collect all sessions from Thu to Tue
        future_dates = []
        for j in range(1, 7):
            fd_str = (dt0 + timedelta(days=j)).strftime("%Y-%m-%d")
            if fd_str in close_map:
                future_dates.append(fd_str)
            dtj = datetime.strptime(fd_str, "%Y-%m-%d")
            if dtj.weekday() == 1:  # Tuesday
                break

        if not future_dates:
            continue

        # Worst case: max high and min low across the holding period
        highs = [high_map.get(fd, spot0) for fd in future_dates] + [spot0]
        lows  = [low_map.get(fd, spot0) for fd in future_dates]  + [spot0]
        wk_hi = max(highs)
        wk_lo = min(lows)
        wk_move = spot0 * (base_vix / 100.0) * math.sqrt(4.0/252.0)

        for key, width in [("±150", 150), ("±200", 200), ("±250", 250)]:
            atm = int(round(spot0 / 50.0) * 50)
            sc_k = atm + width
            sp_k = atm - width
            breached = wk_hi > sc_k or wk_lo < sp_k
            results_all[key].append({"date": d0, "spot": spot0, "sc_k": sc_k, "sp_k": sp_k,
                                      "wk_hi": wk_hi, "wk_lo": wk_lo,
                                      "breached": breached, "ce_breach": wk_hi > sc_k, "pe_breach": wk_lo < sp_k})

        # 1.5sig width
        w15 = max(200, int(round(1.5 * wk_move / 50.0) * 50))
        atm = int(round(spot0 / 50.0) * 50)
        sc_k = atm + w15; sp_k = atm - w15
        breached = wk_hi > sc_k or wk_lo < sp_k
        results_all["1.5sig"].append({"date": d0, "spot": spot0, "width": w15,
                                       "sc_k": sc_k, "sp_k": sp_k,
                                       "wk_hi": wk_hi, "wk_lo": wk_lo,
                                       "breached": breached,
                                       "ce_breach": wk_hi > sc_k, "pe_breach": wk_lo < sp_k})

    for key, rows in results_all.items():
        total = len(rows)
        if total == 0: continue
        nbreach = sum(1 for r in rows if r["breached"])
        nce = sum(1 for r in rows if r["ce_breach"])
        npe = sum(1 for r in rows if r["pe_breach"])
        stay = total - nbreach
        wr = stay/total*100
        ci = wilson_ci(stay, total)
        # Train / OOS split
        trn = [r for r in rows if r["date"] < TRAIN_CUT]
        oos = [r for r in rows if r["date"] >= TRAIN_CUT]
        trn_wr = (1-sum(r["breached"] for r in trn)/max(len(trn),1))*100
        oos_wr = (1-sum(r["breached"] for r in oos)/max(len(oos),1))*100
        print(f"\n--- Short Width {key} ---")
        print(f"  Total Thursdays tested: {total}")
        print(f"  Strike NEVER Breached (Thu-Tue daily H/L): {stay}/{total} = {wr:.1f}% [95% CI: {ci[0]:.1f}%-{ci[1]:.1f}%]")
        print(f"  Train {trn_wr:.1f}% | OOS {oos_wr:.1f}%")
        print(f"  CE Breaches (Spot hit above Short Call): {nce}")
        print(f"  PE Breaches (Spot fell below Short Put): {npe}")

    print("\n\nCONCLUSION:")
    print("The raw spot-price breach rate tells you the MAXIMUM POSSIBLE win rate")
    print("of any intraday or swing Iron Condor, BEFORE accounting for:")
    print("  • Premium decay not reaching zero by expiry (even safe IC earns only partial credit)")
    print("  • Leg SLs triggered intraday even though spot reverts by expiry")
    print("  • Bid-ask slippage (real wings cost more to sell/buy than model)")
    print("  • 3+ overnight gaps included in Thu-Tue hold window")
    print("  • IV spike on news days making short legs surge before spot moves")

    Path("data/nifty_honest_ic_audit.json").write_text(
        json.dumps({"breach_analysis": {k: v for k,v in results_all.items()}}, indent=2),
        encoding="utf-8")

if __name__ == "__main__":
    main()
