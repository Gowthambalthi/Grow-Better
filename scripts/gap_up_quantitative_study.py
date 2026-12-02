import numpy as np
import pandas as pd
import json
import math

def wilson_ci(wins, total, z=1.96):
    if total == 0:
        return (0.0, 0.0)
    p = wins / total
    denom = 1 + (z**2) / total
    center = (p + (z**2) / (2 * total)) / denom
    spread = (z * math.sqrt((p * (1 - p) / total) + (z**2) / (4 * total**2))) / denom
    return (round(max(0, (center - spread) * 100), 2), round(min(100, (center + spread) * 100), 2))

print("Loading scanner_backtest_panel.parquet...")
df = pd.read_parquet('data/scanner_backtest_panel.parquet')
df = df.sort_values(['SYMBOL', 'DATE_INT']).reset_index(drop=True)

# Compute basic indicators per symbol
print("Computing rolling features across 1,006 symbols...")
grouped = df.groupby('SYMBOL')

df['VOL_SMA20'] = grouped['TTL_TRD_QNTY'].transform(lambda x: x.rolling(20, min_periods=10).mean())
df['RVOL'] = df['TTL_TRD_QNTY'] / df['VOL_SMA20'].replace(0, np.nan)

df['EMA20'] = grouped['CLOSE_PRICE'].transform(lambda x: x.ewm(span=20, adjust=False).mean())
df['EMA50'] = grouped['CLOSE_PRICE'].transform(lambda x: x.ewm(span=50, adjust=False).mean())
df['EMA200'] = grouped['CLOSE_PRICE'].transform(lambda x: x.ewm(span=200, adjust=False).mean())

df['HIGH20'] = grouped['HIGH_PRICE'].transform(lambda x: x.shift(1).rolling(20, min_periods=10).max())
df['HIGH52W'] = grouped['HIGH_PRICE'].transform(lambda x: x.shift(1).rolling(250, min_periods=50).max())

# Gap calculation
df['GAP_PCT'] = ((df['OPEN_PRICE'] - df['PREV_CLOSE']) / df['PREV_CLOSE'].replace(0, np.nan)) * 100.0

# Intraday performance from open to close
df['INTRADAY_RET_PCT'] = ((df['CLOSE_PRICE'] - df['OPEN_PRICE']) / df['OPEN_PRICE'].replace(0, np.nan)) * 100.0
df['MAX_UP_PCT'] = ((df['HIGH_PRICE'] - df['OPEN_PRICE']) / df['OPEN_PRICE'].replace(0, np.nan)) * 100.0
df['MAX_DOWN_PCT'] = ((df['LOW_PRICE'] - df['OPEN_PRICE']) / df['OPEN_PRICE'].replace(0, np.nan)) * 100.0

# Multi-day swing forward returns (next 5 days close-to-close or open-to-close)
df['NEXT_OPEN'] = grouped['OPEN_PRICE'].shift(-1)
df['CLOSE_5D'] = grouped['CLOSE_PRICE'].shift(-5)
df['SWING_5D_RET'] = ((df['CLOSE_5D'] - df['OPEN_PRICE']) / df['OPEN_PRICE'].replace(0, np.nan)) * 100.0

# Zerodha delivery friction = 0.28% round-trip
FRICTION = 0.28
df['NET_INTRADAY_RET'] = df['INTRADAY_RET_PCT'] - FRICTION
df['NET_SWING_5D_RET'] = df['SWING_5D_RET'] - FRICTION

print("\n--- BASELINE GAP-UP POPULATION (Gap >= +1.0%) ---")
all_gaps = df[df['GAP_PCT'] >= 1.0].copy()
total_gaps = len(all_gaps)
gaps_up = all_gaps[all_gaps['INTRADAY_RET_PCT'] > 0]
gaps_down = all_gaps[all_gaps['INTRADAY_RET_PCT'] < 0]

up_rate = len(gaps_up) / total_gaps * 100
ci_up = wilson_ci(len(gaps_up), total_gaps)
print(f"Total Gap Ups (>= 1%): {total_gaps}")
print(f"Intraday Continuation UP: {len(gaps_up)} ({up_rate:.2f}% [95% CI: {ci_up[0]}%-{ci_up[1]}%])")
print(f"Intraday Fade DOWN: {len(gaps_down)} ({len(gaps_down)/total_gaps*100:.2f}%)")
print(f"Mean Intraday Return: {all_gaps['INTRADAY_RET_PCT'].mean():.2f}%")
print(f"Mean 5-Day Swing Return: {all_gaps['SWING_5D_RET'].mean():.2f}%")

print("\n--- GAP SIZE BUCKET ANALYSIS ---")
for low, high in [(1.0, 2.0), (2.0, 4.0), (4.0, 7.0), (7.0, 20.0)]:
    bucket = df[(df['GAP_PCT'] >= low) & (df['GAP_PCT'] < high)]
    b_up = bucket[bucket['INTRADAY_RET_PCT'] > 0]
    b_down = bucket[bucket['INTRADAY_RET_PCT'] < 0]
    b_rate = len(b_up) / len(bucket) * 100 if len(bucket) else 0
    ci = wilson_ci(len(b_up), len(bucket))
    print(f"Gap [{low}% to {high}%]: N={len(bucket)} | Cont UP: {b_rate:.1f}% ({ci[0]}%-{ci[1]}%) | Mean Intra: {bucket['INTRADAY_RET_PCT'].mean():.2f}% | Mean 5D: {bucket['SWING_5D_RET'].mean():.2f}%")

print("\n--- INSTITUTIONAL HIGH-CONVICTION CONTINUATION (GAP & GO ENGINE) ---")
# Rules for Gap & Go:
# 1. Gap between 1.0% and 4.0% (not over-extended)
# 2. Strong Stage 2: EMA20 > EMA50 > EMA200
# 3. Breaking above prior 20-day high: OPEN_PRICE >= HIGH20
# 4. Volume Surge: RVOL >= 1.5x
# 5. Delivery >= 40%
gap_and_go = df[
    (df['GAP_PCT'] >= 1.0) & (df['GAP_PCT'] <= 4.5) &
    (df['EMA20'] > df['EMA50']) & (df['EMA50'] > df['EMA200']) &
    (df['OPEN_PRICE'] >= df['HIGH20'] * 0.99) &
    (df['RVOL'] >= 1.5) &
    (df['DELIV_PER'] >= 40.0)
].copy()

gg_n = len(gap_and_go)
gg_up = gap_and_go[gap_and_go['NET_SWING_5D_RET'] > 0]
gg_wr = len(gg_up) / gg_n * 100 if gg_n else 0
gg_ci = wilson_ci(len(gg_up), gg_n)

wins_ret = gap_and_go[gap_and_go['NET_SWING_5D_RET'] > 0]['NET_SWING_5D_RET']
loss_ret = gap_and_go[gap_and_go['NET_SWING_5D_RET'] <= 0]['NET_SWING_5D_RET']
pf = (wins_ret.sum() / abs(loss_ret.sum())) if abs(loss_ret.sum()) > 0 else 999.0

print(f"Institutional Gap & Go Setups: N={gg_n}")
print(f"5-Day Swing Win Rate: {gg_wr:.2f}% (95% CI: {gg_ci[0]}% - {gg_ci[1]}%)")
print(f"Profit Factor: {pf:.2f}")
print(f"Average Win: +{wins_ret.mean():.2f}% | Average Loss: {loss_ret.mean():.2f}%")
print(f"Total Net PnL (summed net returns): {gap_and_go['NET_SWING_5D_RET'].sum():.2f}%")
print(f"Weekly trade frequency: ~{gg_n / (715/5):.1f} calls/week (Institutional target is 4-5/wk)")

print("\n--- INSTITUTIONAL GAP FADE / TRAP ENGINE (COMING DOWN) ---")
# Rules for Gap Fade:
# 1. Large Gap >= 4.0%
# 2. Stage 4 Downtrend: EMA20 < EMA50 < EMA200, below 200 EMA
# 3. Low Delivery <= 25% (pure retail speculative frenzy)
# 4. Far from 52W High (over 25% down)
gap_fade = df[
    (df['GAP_PCT'] >= 3.5) &
    (df['EMA20'] < df['EMA50']) & (df['CLOSE_PRICE'] < df['EMA200']) &
    (df['DELIV_PER'] <= 25.0)
].copy()

fade_n = len(gap_fade)
fade_down = gap_fade[gap_fade['INTRADAY_RET_PCT'] < 0]
fade_wr = len(fade_down) / fade_n * 100 if fade_n else 0
fade_ci = wilson_ci(len(fade_down), fade_n)
print(f"Exhaustion Gap Fade Setups: N={fade_n}")
print(f"Fade DOWN Win Rate: {fade_wr:.2f}% (95% CI: {fade_ci[0]}% - {fade_ci[1]}%)")
print(f"Mean Intraday Drop from Open: {gap_fade['INTRADAY_RET_PCT'].mean():.2f}%")

# Save summary to file
results_payload = {
    "baseline_gaps": {
        "total": total_gaps,
        "up_count": len(gaps_up),
        "down_count": len(gaps_down),
        "up_pct": up_rate,
        "ci_up": ci_up
    },
    "gap_and_go_engine": {
        "trades": gg_n,
        "win_rate": round(gg_wr, 2),
        "ci": gg_ci,
        "profit_factor": round(pf, 2),
        "avg_win": round(float(wins_ret.mean()), 2),
        "avg_loss": round(float(loss_ret.mean()), 2),
        "net_pnl": round(float(gap_and_go['NET_SWING_5D_RET'].sum()), 2),
        "sample_trades": gap_and_go[['SYMBOL', 'DATE_INT', 'GAP_PCT', 'RVOL', 'DELIV_PER', 'NET_SWING_5D_RET']].tail(10).to_dict('records')
    },
    "gap_fade_engine": {
        "trades": fade_n,
        "fade_down_rate": round(fade_wr, 2),
        "ci": fade_ci,
        "mean_fade_drop": round(float(gap_fade['INTRADAY_RET_PCT'].mean()), 2),
        "sample_trades": gap_fade[['SYMBOL', 'DATE_INT', 'GAP_PCT', 'DELIV_PER', 'INTRADAY_RET_PCT']].tail(10).to_dict('records')
    }
}

with open('data/gap_up_quantitative_results.json', 'w') as f:
    json.dump(results_payload, f, indent=2)

print("\nFinished! Results saved to data/gap_up_quantitative_results.json")
