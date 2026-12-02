import json, os, sys
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.research_multifactor_strategies import (
    PANEL_PATH, TRAIN_END, OOS_START, attach_multifactor_features, simulate_trades
)

df = pd.read_parquet(PANEL_PATH)
df = attach_multifactor_features(df)

breadth_ok = df["breadth50"].fillna(0) >= 0.42
# Reversal / pullback in uptrend
pullback_ok = (
    df["liq"] & breadth_ok & df["is_stage2"]
    & (df["sector_rank"] <= 5) & (df["sector_alpha_21d"] > 0.5)
    & (df["CLOSE_PRICE"] <= df["sma20"] * 1.015) & (df["CLOSE_PRICE"] >= df["sma20"] * 0.96)
    & (df["CLOSE_PRICE"] > df["prev_close"])
    & (df["deliv"] >= 50.0)
    & (df["fund_score"] >= 60.0)
)

# Short-Term Catalyst (PEAD 5-7d drift)
st_cat = (
    df["liq"] & (df["has_material_news"] == 1)
    & (df["sector_alpha_21d"] > 0.0)
    & (df["CLOSE_PRICE"] > df["sma50"])
    & (df["deliv"] >= 40.0)
    & (df["fund_score"] >= 50.0)
)

# Short-Term High-Delivery Momentum (Breakout / Accumulation in Top Sector)
st_mom_sector = (
    df["liq"] & breadth_ok & df["is_stage2"]
    & (df["sector_rank"] <= 4) & (df["sector_alpha_21d"] > 1.0)
    & (df["CLOSE_PRICE"] >= df["prior_high20"] * 0.99)
    & (df["rvol"] >= 1.4) & (df["deliv"] >= 48.0)
    & (df["fund_score"] >= 60.0)
)

# Long-Term Quality Compounder (Wide structural stop, 60d hold)
lt_comp = (
    df["liq"] & breadth_ok
    & (df["CLOSE_PRICE"] > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
    & (df["sector_alpha_63d"] > 0.0)
    & (df["perf3m"] > 5.0)
    & (df["CLOSE_PRICE"] >= df["high252"] * 0.88)
    & (df["fund_score"] >= 68.0)
    & (df["deliv"] >= 45.0)
)

# Long-Term Stage 2 Breakout + Fundamentals
lt_brk = (
    df["liq"] & breadth_ok & df["is_stage2"] & df["pat_breakout"]
    & (df["sector_rank"] <= 6)
    & (df["deliv"] >= 45.0)
    & (df["fund_score"] >= 62.0)
)

# All-Factor Confluence
all_fac = (
    df["liq"] & breadth_ok & df["is_stage2"]
    & (df["sector_alpha_21d"] > 0.0)
    & (df["fund_score"] >= 65.0)
    & ((df["has_material_news"] == 1) | ((df["deliv"] >= 52.0) & (df["rvol"] >= 1.35)))
)

tests = [
    ("st_sector_pullback_quality", "short_term", pullback_ok, 15, 8.0, 12.0, 1),
    ("st_catalyst_sector_pead",    "short_term", st_cat,       7, 6.0, 10.0, 2),
    ("st_sector_leader_breakout",  "short_term", st_mom_sector, 15, 8.0, 14.0, 1),
    ("lt_quality_compounder",      "long_term",  lt_comp,      60, 14.0, 25.0, 1),
    ("lt_stage2_breakout_fund",    "long_term",  lt_brk,       60, 14.0, 25.0, 1),
    ("all_factor_confluence_alpha","all_factor", all_fac,      20, 8.0, 15.0, 1),
]

out = []
for sid, hor, sig, h, sl, tp, md in tests:
    tr = simulate_trades(df, sig, h, sl, tp, 20240101, TRAIN_END, md)
    oos = simulate_trades(df, sig, h, sl, tp, OOS_START, 20261123, md)
    print(f"\n[{sid}] ({hor}, hold={h}d, SL={sl}%, TP={tp}%)")
    print(f"  TRAIN: N={tr['trades']:3d} ({tr['calls_per_wk']:.2f}/wk) | WR={tr['win_rate']:5.1f}% {tr['ci95']} | PF={tr['pf']:4.2f} | E(R)={tr['exp_r']:+.3f}")
    print(f"  OOS  : N={oos['trades']:3d} ({oos['calls_per_wk']:.2f}/wk) | WR={oos['win_rate']:5.1f}% {oos['ci95']} | PF={oos['pf']:4.2f} | E(R)={oos['exp_r']:+.3f}")
    out.append({"id": sid, "horizon": hor, "hold": h, "stop": sl, "target": tp, "train": tr, "oos": oos})

json.dump(out, open("data/multifactor_research_results.json", "w", encoding="utf-8"), indent=2)
print("\nSaved calibrated results to data/multifactor_research_results.json")
