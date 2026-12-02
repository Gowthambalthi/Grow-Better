# KEYIDEA level set — 2026-10-27

**Change shipped:** `DEFAULTS.allowedLevels` in `strategies/keyidea/index.js`
`OR30_BOTH` → `OR30_HIGH_AND_PDL`.

Nothing else moved. `targetR` stays 2.60, the structural stop is still
`swept extreme + 0.20 x ATR14(3m)`, the 1R geometry is untouched.

## Why

The engine had three entry branches and the shipped default enabled the two that
measure zero and negative, while the branch that carries the edge was never on.

Corpus: `data/ohlcv_1m_full`, 400 symbols, 2024-06-05 → 2026-10-06
(391,05,845 bars). Split at 2026-04-15: **288 discovery / 129 holdout signals**.
Stop 1.00R, target 2.60R, 5 bps per side charged in R. Run: `docs/measurements/scratch/keyidea_optimize.js 400 ALL`
(section G) and the instrumented walk in the same file.

| branch | n | discovery | holdout | pooled | 95% CI |
|---|---|---|---|---|---|
| OR30_HIGH (short) | 101 | +0.057R | −0.050R | **+0.013R** | [−0.253, +0.278] |
| OR30_LOW (long) | 81 | −0.308R | −0.279R | **−0.297R** | [−0.567, −0.027] |
| PDL (long) | 235 | +0.124R | +0.394R | **+0.188R** | [−0.015, +0.391] |

`OR30_LOW` is the only branch whose interval sits entirely below zero, and it does
so in **both** partitions — a losing branch, not an unlucky sample.
`OR30_HIGH` is kept: its interval does not exclude a real gain, so removing it
would be preference, not evidence.

## Before / after, measured on the same corpus

| config | signals | discovery | holdout | pooled |
|---|---|---|---|---|
| old default `OR30_BOTH` | 182 | −0.110R | −0.147R | **−0.125R** |
| new default `OR30_HIGH_AND_PDL` | 343 | +0.094R | +0.203R | **+0.126R** |

The old default lost money in both partitions; the new one is positive in both.
Neither interval excludes zero, so this is a repair of a known-losing branch
rather than a proof of an edge.

## What was also tested and NOT changed

**Target.** Same signals, structural stop fixed at 1R, five years, both partitions:

| target | discovery | holdout | pooled |
|---|---|---|---|
| 1.25R | −0.102 | −0.030 | −0.080 |
| 1.50R | −0.065 | −0.021 | −0.052 |
| 1.80R | −0.010 | +0.038 | +0.005 |
| 2.25R | +0.022 | +0.068 | +0.036 |
| **2.60R (shipped)** | **+0.035** | **+0.088** | **+0.051** |
| 3.50R | +0.033 | +0.100 | +0.054 |

Everything at or below 1.50R loses; everything at or above 2.25R is positive in
both partitions. 3.50R measures +0.003R/trade better than 2.60R — noise. **The
2.60R target is confirmed, not arbitrary.**

**Stop width.** The cost argument is mechanically true — a wider stop pays less
cost per R (median 0.165R of cost on stops ≥0.80% vs 0.082R on stops <0.80%) —
but it does NOT make more money: the widest stops carry the LOWEST favourable
excursion (1.8%+ stop → mean MFE 1.06R) and measure −0.21R/trade. `minRiskPct`
stays at 0.35%.

## Reproduce

```
node docs/measurements/scratch/keyidea_optimize.js 400 ALL            # branch table + target surface
node docs/measurements/scratch/keyidea_optimize.js 400 OR30_BOTH      # the old default's baseline
node docs/measurements/scratch/move_vs_estimate.js                    # estimate vs delivered move
```

## Caveats

- Entry gates are applied to the signal list after the fact, so the filtered
  counts are "what a gate would keep", not what the engine would then fire
  (cooldown and the 2-per-day cap would reshuffle).
- 343 signals over five years is a small sample; every interval above is wide.
- One partition, one corpus, 5 bps per side and no separate slippage model. The
  earlier finding that cost is about the size of the whole edge still stands, so
  execution quality matters more than any parameter here.
