# Every engine, separately, and the book as a whole

Generated 2026-10-31T07:45:06.272Z by `scripts/reportBacktests.js`.

Two harnesses, because the two families obey different holding rules: `backtest/runAll.js`
closes every hold at the entry session's own close (rule 5) and measures the intraday
engines; `backtest/dailySwing.js` holds across sessions and measures the daily ones.
Neither harness's numbers are used for the other family, and the toll is charged ONCE per
round trip (12.5 bps) in both.

## Intraday engines — `backtest/runAll.js`

Corpus: **120 symbols**, 19216123 one-minute bars, span `2023-12-04 → 2026-10-06` (705 sessions).
Hold caps from the registry; rule 5 ends every hold at its entry session's close.

| engine | trades | win% | netPF @0 | netPF @0.05% | netPF @0.10% | netPF @0.15% | netR @0.10% | verdict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| FVG | 64 | 43.8 | 2.62 | 2.14 | 1.77 | 1.48 | 36.53 | STRADDLES the 1.5 floor: passes at 0.10%, fails at 0.15%, toll is 0.125% |
| ORDERFLOW | 30 | 53.3 | 2.83 | 2.13 | 1.66 | 1.32 | 13.66 | STRADDLES the 1.5 floor: passes at 0.10%, fails at 0.15%, toll is 0.125% |
| GB06 | 52403 | 36.3 | 1.03 | 0.75 | 0.55 | 0.41 | -20822.30 | fails PF 1.5 (0.41 at 0.15%) |
| KEYIDEA | 18 | 38.9 | 1.05 | 0.96 | 0.89 | 0.81 | -0.98 | below the 30-trade floor (n=18) |
| GROW_SCALPING | 0 | — | — | — | — | — | — | no trades — nothing proved |
| **pooled** | 52515 | — | — | — | — | — | -20773.09 | pooled PF 0.56 at 0.10% |

**Read the trade counts, not the PFs.** A 52,000-trade engine at PF 1.03 dominates any
pooled total in this table; pooling is a sum of R, so the book's PF is the big engine's PF.
The 12.5 bps toll sits BETWEEN the 0.10% and 0.15% columns — both are printed rather than
interpolated, because an interpolated PF is a fabricated measurement.

## Daily swing engines — `backtest/dailySwing.js`

Universe: **925 symbols** of 1006 requested, `2026-10-31T07:22:38.805Z`, index gate read from NIFTYBEES daily (ETF proxy).
Rules: no look-ahead, next-open fill, stop-first on a double touch, holds up to the cap
across sessions, exits = T1 half + breakeven, T2, 3-session failure cut, EMA20 runner.

| engine | trades | win% | netR @0 | netR @12.5bps | netPF @12.5bps | verdict |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CODEX | 98 | 29.6 | — | -12.55 | 0.77 | fails PF 1.5 (measured 0.77) |
| SWING | 22 | 31.8 | — | 2.47 | 1.19 | below the 30-trade floor (n=22) |
| SWPT | 2783 | 35.1 | — | -9.81 | 0.99 | fails PF 1.5 (measured 0.99) |
| **pooled** | 2903 | 34.9 | — | -19.88 | 0.99 | all three swing engines as one book |

## What these numbers may and may not be read as

- **The rule for speaking** in this tree is netPF ≥ 1.5 AND ≥ 30 trades at the 12.5 bps toll. An engine under the trade floor is
  "not yet answered", not "good": a 3-trade 3.0 PF is noise wearing a number.
- **No sizing, no concurrency.** Every pooled row is the arithmetic sum of R. It does not
  model margin, position limits, or three signals on one symbol competing for one slot.
- **The intraday rows are a corpus sample**, not the canonical artifact
  (`data/terminal/backtest_results.json`), which this run deliberately did not overwrite.
- **The daily rows are the full universe** the data directory holds (925 of 1,006 symbols
  have ≥210 sessions), so their counts are close to census, not sample.

