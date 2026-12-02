# EX1 — VOLUME-BACKED EXTENSION → EXHAUSTION → CONFIRMED SHORT (FROZEN SPEC)

**New mechanism. Normal NSE cash equities only. Sealp research, not live.** Does not reuse OR1 logic.
Not connected to production, OF01/OF03, Phase 5A, OR1, AR1 or any frozen strategy.

**Hypothesis under test:** an abnormally fast, high-participation upside extension followed by
measurable momentum deterioration and confirmed rejection may produce a repeatable **short** scalp.
We are **not** asserting "it went up a lot, so it must fall".

**Frozen before evaluation. No threshold, target or filter may change after results.** Every trial
is recorded. Fixed global budget.

---

## 1. Universe (PIT)

- Normal NSE cash equities only. Exclude index ETFs (`*BEES`, `NIFTY*`, `*ETF`) and any non-equity file.
- **Liquidity floor (predeclared, scalping requirement):** trailing mean daily turnover
  **>= ₹50 Cr**, computed **point-in-time from prior dense sessions only** (never the 2026-09-30 snapshot).
- Also require the symbol's PIT 1m coverage to exist for the session.
- **Documented limitation:** SME / T2T / restricted / locked securities are **not identifiable** from
  the available metadata; they are approximated by the liquidity floor + `universe_filtered.json`
  membership. This is a known gap, not a claim of exclusion.

## 2. Timeframes

| role | timeframe | availability |
|---|---|---|
| primary | 1-minute | full dense panel (22 sessions) — the historical test |
| context | 5-minute, 15-minute | derived causally from 1m |
| primary (sub-minute) | 10-second, 20-second | **NOT available historically** — only 4 tick days exist |

**Documented limitation:** 10s/20s execution is not historically available, so the historical test is
**1m-primary with 5m/15m context**. Sub-minute execution can only be probed on the tick days and is
out of scope for this run. No future candle information is used anywhere.

## 3. Volume requirement

- `vol_x = v[i] / median(v[i-20 : i])` (causal 20-bar median).
- Require `vol_x >= volume_mult`. Also computed (reported): volume burst, turnover burst, volume
  acceleration. The extension must occur with materially elevated participation.

## 4. Price extension

- `roc1, roc3, roc5, roc15` = causal returns over 1/3/5/15 bars.
- `atr` = mean(high-low) over bars `[i-14, i-1]`.
- `ext_atr = (high[i] - min(low[i-20 : i])) / atr` (ATR-normalised extension from the recent low).
- `dist_vwap = (high[i] - VWAP_session_so_far) / high[i]` (causal session VWAP).
- Require `ext_atr >= ext_atr_min` **and** `roc3 > 0` (the extension is up and structurally large
  relative to recent volatility — not merely "a rise").

## 5. Exhaustion library (require at least ONE)

| id | condition |
|---|---|
| E1 | upper-wick ratio `(high - max(open,close)) / range >= 0.50` |
| E2 | body ratio `|close-open| / range <= 0.35` (doji / small body) |
| E3 | failed push: `high[i] < max(high[i-3 : i])` |
| E4 | new high with weaker volume: `high[i] >= max(high[i-3 : i])` and `v[i] < v[i-1]` |

Requiring every condition is explicitly **not** done; any one suffices.

## 6. Multi-timeframe momentum logic (required)

- **ROC deterioration** required: `roc1[i] < roc1[i-1]` **and** `roc3[i] < roc3[i-1]`.
- **Background filter (must not short strong continuation blindly):** `roc15 >= 0` (higher-timeframe
  trend still up — we fade an extension inside strength, not a downtrend) and `high[i] > VWAP`.

## 7. Trigger (confirmation, required)

After the exhaustion bar `i`, require confirmation on bar `i+1`: `low[i+1] <= low[i]`.
**Entry:** next available execution point = **open of bar i+2** (fully causal on 1m).

## 8. Anti-chase

Reject if the market has already collapsed before entry:
`entry <= low[i] - 0.25 * R_est` (more than 25% of the intended risk already captured) — reject.
Also reject if `R <= 0`.

## 9. Stop

- Primary stop: above the exhaustion high: `stop = max(high[i], high[i+1]) + tick_buffer`.
- ATR cap: `stop <= entry + atr_max_mult * atr` (else clamp).
- Reject the trade if `stop` is abnormally large for a scalp: `(stop - entry) / entry > 0.007` (0.7%).
- Recorded in rupees, %, bp and R.

## 10. Targets (frozen, sub-1R allowed)

Test only **0.50R, 0.75R, 1.00R**. Also recorded diagnostically whether the move reaches
0.25R / 0.50R / 0.75R / 1.00R.

## 11. Time stop (frozen)

Test only **1, 2, 3 bars** (= 60 / 120 / 180 s). Sub-minute time stops (30 s) are not modelable on
1m bars and are out of scope for this run.

## 12. Costs

- Primary **7 bp** round trip; sensitivity **3 bp** and **10 bp**.
- Slippage: a fixed **2 bp** adverse assumption is embedded (documented), so entry is worsened and
  exit worsened by 1 bp each. Never zero cost.

## 13. Frozen grid / global budget

| axis | values | count |
|---|---|---|
| `volume_mult` | 2.5, 4.0 | 2 |
| `ext_atr_min` | 2.0, 3.0 | 2 |
| `target_R` | 0.50, 0.75, 1.00 | 3 |
| `time_stop_bars` | 1, 2, 3 | 3 |

**Budget = 2 × 2 × 3 × 3 = 36 trials.** Every trial is recorded to `registry.jsonl`.

## 14. Stage diagnostics (requirement 15)

Reported for the **primary configuration** (`volume_mult=2.5`, `ext_atr_min=2.0`, `target_R=1.0`,
`time_stop=2`) so we can see where any edge lives:

| stage | definition |
|---|---|
| A | extension only (ext + `roc3>0`); entry next-bar open |
| B | A + volume |
| C | B + ROC deterioration |
| D | C + exhaustion candle |
| E | **D + confirmation** (the actual EX1 mechanism) |

For A–C the entry is the next-bar open with `stop = high[i]`; for D/E the stop is the exhaustion-bar
high. This is stated so the stages are not silently apples-to-oranges.

## 15. Reporting (requirement 17)

trade count · win rate · gross/net PF · net expectancy · drawdown · positive-session % · symbol
count · top-trade concentration · top-symbol concentration · average MAE · average MFE · holding
time · 3/7/10 bp sensitivity · session-block bootstrap CI · NIFTY beta/residual · per-target
(0.50R / 0.75R / 1.00R) breakdown · candle-sequence analysis (consecutive bullish candles, body
size, upper wick, range, body/range, doji, volume per candle, ROC per candle, distance between
successive highs).

## 16. Classification (automatic)

- **PASS** — positive net expectancy, bootstrap CI lower bound > 0, positive-session % >= 60,
  not tail-dependent (top-10 trades < 40% of gross profit), not symbol-dependent (no symbol > 15%),
  and still positive at 10 bp.
- **INCONCLUSIVE** — positive point estimate but the robustness conditions above are not all met.
- **FAIL** — non-positive net expectancy at 7 bp.

If **FAIL**: **CLOSE EX1** — do not start another large cycle of modifications.
If **PASS**: freeze the exact version, do **not** send it to live trading.

**No target PF / win rate is optimised for.** No manual cherry-picking; every trial is recorded.
