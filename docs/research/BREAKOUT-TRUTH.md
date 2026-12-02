# Breakout truth — what is real and what is fake in CODEX / TB01

**Question asked:** deep research on the breakout, then update the logic — what was fake, what
was real.

**Answer:** the strategy as shipped could not fire a single trade, because a double-escaped
regex made its entry check refuse every bar. With that repaired and every rule measured
individually through the real harness, one rule was carrying the whole result (relative
strength), one rule that was switched *off* was the only thing that made it profitable (the
index regime), and seven advertised rules were fake or inert. Applying that leaves
**122 trades · 44.3% win · netPF 1.25 · +15.9R**, against **265 trades · netPF 0.90 · −16.2R**
before.

Every number here comes from [backtest/breakoutTruth.js](../../backtest/breakoutTruth.js),
which drives the shipped module's own `setup()` and `createEngine().onBar()` rather than a
copy of the logic:

```
node backtest/breakoutTruth.js
```

| | |
| --- | --- |
| symbol-days examined | 454,829 |
| universe | 925 symbols, 2023-09-18 → 2026-09-15 |
| cost | 12.5 bps round trip |
| in/out split | 2025-04-01 |

---

## 0. The strategy was dead

`onBar` opened with:

```js
const minuteMatch = /(\\d{2}):(\\d{2})/.exec(String(bar[T.TIME]));
```

Two backslashes. That pattern matches a literal `\d`, not a digit pair, so it never matched
`"2023-09-18 09:20"` — and `if (!minuteMatch) return null` fired on **every bar of every
symbol**. The engine returned `null` forever: no signals, no refusals, no exception, and
because the harness swallows per-bar errors with `catch (_) { continue; }`, nothing was
logged either. `node backtest/dailySwing.js --engine=CODEX` printed `0 trades` and finished
in 1.1 seconds, which is how fast you can run a loop that does no work.

The damage was silent because the unit tests call `setup()` directly, which does not contain
the regex. The gate logic was healthy the whole time; the *entry point* to it was not.

Repaired, the same module produces 353 signals and 265 trades.

## 1. The funnel, and a check that the measurement is honest

`setup()` answers yes/no, so a funnel needs to know *which* test refused. `breakoutTruth.js`
therefore re-derives each gate as a boolean from the metrics the module itself returns. That
is a copy of logic by another name, so section 1 proves it is faithful by recombining the
booleans and comparing against the module's own default-config count:

| stage | count |
| --- | ---: |
| symbol-days with enough history | 454,829 |
| `setup()` with every optional gate off | 454,369 |
| …and also passing every DEFAULT gate (booleans recombined) | **2,139** |
| `setup()` with DEFAULTS, called directly | **2,139** |

Exact match. Everything below rests on that.

The same section confirms the second defect: `prev.close <= baseHigh` refused **0 of 454,829
days**. The previous session sits *inside* the 15-session base window, so its own high is part
of `baseHigh`, and a close can never exceed its own high. The "first break" test the Pine
intended was unsatisfiable — always true, never filtering — while the label advertised it as a
rule. It has been removed.

## 2. Forward return by gate — no stop, no target, no cost

The decisive test is whether a gate keeps the days that go up. Measured on breakout days only
(n = 21,481), so every row reads "the breakout, plus this one test":

| cohort | n | +5d | +10d | +20d | **+30d** | +45d |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BASELINE (every decidable day) | 454,369 | 0.25% | 0.48% | 0.96% | **1.34%** | 1.79% |
| breakout alone | 21,481 | 0.26% | 0.49% | 1.14% | **1.52%** | 2.53% |
| breakout + **relative strength** | 11,177 | 0.47% | 0.97% | 1.72% | **2.44%** | 3.03% |
| breakout + close quality | 13,328 | 0.30% | 0.59% | 1.17% | **1.50%** | 2.46% |
| breakout + chase ceiling | 15,831 | 0.21% | 0.46% | 1.10% | **1.57%** | 2.66% |
| breakout + **coil** | 13,459 | 0.18% | 0.32% | 0.93% | **1.38%** | 2.50% |
| breakout + **volume** | 13,510 | 0.17% | 0.40% | 1.05% | **1.40%** | 2.11% |
| breakout + **trend** | 12,563 | 0.31% | 0.57% | 1.09% | **1.41%** | 1.61% |
| breakout + **index regime** | 15,312 | 0.07% | 0.26% | 0.78% | **0.94%** | 1.78% |
| breakout + **risk band** | 15,789 | 0.12% | 0.19% | 0.61% | **0.79%** | 1.36% |
| breakout + **tight base** | 15,202 | 0.10% | 0.17% | 0.60% | **0.71%** | 1.30% |

Ranked by what they do to the breakout's own edge:

| rule | +30d vs breakout alone | verdict |
| --- | ---: | --- |
| relative strength | **+0.92pp** | **REAL** |
| chase ceiling | +0.05pp | marginal |
| close quality | −0.02pp | neutral |
| trend | −0.11pp | **FAKE** |
| volume | −0.13pp | **FAKE** |
| coil | −0.14pp | **FAKE** |
| index regime | −0.58pp | FAKE *by this measure* — see §5 |
| risk band | −0.73pp | **FAKE** |
| tight base | −0.81pp | **FAKE** |

## 3. In-sample vs out-of-sample

A rule that only works before the split is curve fitting:

| gate set | n | +30d all | +30d IS | +30d OOS | verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| breakout only | 21,481 | 1.52% | −1.42% | 2.53% | mixed |
| **breakout + rs** | 11,177 | 2.44% | −1.08% | 3.51% | **beats breakout in both halves** |
| breakout + rs + close quality | 6,966 | 2.37% | −0.89% | 3.39% | beats breakout in both halves |
| SHIPPED (all default gates) | 2,139 | 1.36% | −1.28% | 2.09% | mixed |
| SHIPPED + tight base | 1,770 | 0.94% | −1.48% | 1.65% | **worse in both halves** |
| SHIPPED + volume | 997 | 1.44% | −1.97% | 2.37% | **worse in both halves** |
| SHIPPED + trend | 1,748 | 1.19% | −1.66% | 2.13% | **worse in both halves** |
| SHIPPED + index regime | 1,477 | 0.65% | −0.77% | 1.02% | mixed |
| BASELINE (every day) | 454,369 | 1.34% | −1.14% | 2.46% | — |

Two things to be honest about. First, **the in-sample half is a falling market**: the baseline
itself is −1.14%, so a negative IS number is not by itself a verdict on the rule. What matters
is *relative to the baseline in the same half*. Second, **the SHIPPED gate set is worse than
buying an arbitrary day in both halves** (−1.28 vs −1.14, +2.09 vs +2.46). The gates as a
bundle were destroying the edge they were meant to confirm.

## 4. New candidate rules

These are the conditions `tradeOrigins.js` found where the trades actually formed, measured the
same way, on top of the breakout:

| candidate | n | +30d | IS | OOS | edge vs breakout | verdict |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| **relative strength ≥ 20%** | 7,190 | 2.89% | −0.73% | 3.99% | **+1.37pp** | **REAL (both halves)** |
| **base range ≥ 12%** | 14,016 | 2.32% | −1.22% | 3.61% | **+0.80pp** | **REAL (both halves)** |
| **within 5% of the 52w high** | 7,980 | 1.90% | −0.78% | 3.14% | **+0.38pp** | **REAL (both halves)** |
| more than 15% below the 52w high | 8,815 | 1.22% | −1.75% | 1.93% | −0.30pp | **FAKE (both halves)** |
| cup + handle cleared | 1,836 | 1.91% | −2.28% | 3.14% | +0.39pp | mixed |
| ATR ≥ 2% of price | 19,947 | 1.62% | −1.49% | 2.70% | +0.10pp | mixed |
| ATR ≥ 1.5% of price | 21,140 | 1.52% | −1.47% | 2.54% | −0.01pp | mixed |
| base range ≥ 8% | 18,820 | 1.80% | −1.42% | 2.94% | +0.28pp | mixed |

The cup-and-handle you asked about is **not** an edge: it adds +0.39pp overall but is *worse*
than the breakout alone in-sample (−2.28% vs −1.42%), so it fails the both-halves test.

## 5. Trade result — where the two tests disagree

Forward return asks whether the *day* is good. The trade asks whether the *bracket* makes
money: a limit at the broken level, the 10-session swing low as the stop, 8%/10% targets, a
30-session cap, 12.5 bps. Through the real engine, **measured against the pre-update
configuration** (index regime off, no 52-week gate — i.e. what was actually shipped):

| variant | trades | win% | netR | netPF | IS PF | OOS PF |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| **SHIPPED (as it was)** | 265 | 37.7 | **−16.2** | **0.90** | 0.93 | 0.89 |
| no close-location gate | 274 | 38.3 | −13.2 | 0.92 | 0.82 | 0.94 |
| no upper-wick gate | 265 | 37.7 | −16.2 | 0.90 | 0.93 | 0.89 |
| no coil gate | 308 | 39.6 | −8.2 | 0.95 | 1.02 | 0.94 |
| **no relative strength** | 861 | 35.3 | **−115.8** | **0.78** | 1.00 | 0.73 |
| no risk band | 265 | 37.7 | −16.2 | 0.90 | 0.93 | 0.89 |
| no chase ceiling | 347 | 38.3 | −18.2 | 0.91 | 0.99 | 0.90 |
| + tight-base gate | 259 | 37.5 | −17.6 | 0.89 | 0.93 | 0.88 |
| + volume gate | 116 | 35.3 | −11.3 | 0.84 | 0.69 | 0.86 |
| + trend gate | 224 | 36.6 | −16.2 | 0.88 | 0.97 | 0.86 |
| **+ index regime gate** | 203 | 40.9 | **+6.4** | **1.06** | **1.17** | **1.04** |

That table is what decided the update. The same ablation **after** it, against the new
baseline, shows what is still load-bearing:

| variant (post-update baseline = 122 trades, netPF 1.25) | trades | netPF | IS PF | OOS PF |
| --- | ---: | ---: | ---: | ---: |
| **no relative strength** | 230 | **0.82** | 1.02 | **0.75** |
| no chase ceiling | 162 | 1.16 | 1.11 | 1.17 |
| no coil gate | 151 | 1.22 | 1.41 | 1.17 |
| + tight-base gate | 121 | 1.23 | 1.34 | 1.19 |
| **SHIPPED (new defaults)** | **122** | **1.25** | **1.34** | **1.22** |
| no upper-wick gate | 122 | 1.25 | 1.34 | 1.22 |
| no risk band | 122 | 1.25 | 1.34 | 1.22 |
| + trend gate | 122 | 1.25 | 1.34 | 1.22 |
| + index regime gate | 122 | 1.25 | 1.34 | 1.22 |
| + volume gate | 44 | 1.29 | 0.87 | 1.36 |
| no close-location gate | 128 | 1.33 | 1.34 | 1.33 |

Three readings, and they matter:

- **Relative strength is the only gate worth having, in both configurations.** Under the old
  baseline removing it took netPF from 0.90 to 0.78 and netR from −16 to −116; under the new one
  it takes 1.25 → 0.82 and pushes out-of-sample below 1.0 (0.75). It is the one rule that is
  REAL by *both* measures.
- **The upper-wick gate never fires.** Turning it off changes nothing at all — the same trade
  count to the digit, before and after the update. It is inert, not protective.
- **The risk band is redundant.** Turning it off also changes nothing (122 trades), because
  `backtest/dailySwing.js` applies its own 0.5–15% band afterwards. It refuses no trade the
  harness would not refuse anyway.
- **`+ trend` and `+ index regime` are now no-ops by construction** — the index regime is the
  default and trend is satisfied by every signal that survives it. Their absence in this table
  is not evidence about them; the evidence is in the table above.
- **Close quality measured neutral-to-mildly-harmful four separate times** (forward return
  −0.02pp; 0.90 → 0.92 without it pre-update; 1.25 → 1.33 without it post-update, in both
  halves). It was **left on anyway**: turning it off would be a fifth, post-hoc optimisation
  taken after seeing this very table, and §8 explains why that is the trap the study exists to
  avoid. It is recorded as neutral, not as an improvement.

### The index regime: the two tests disagree, and the trade is right

Forward return says the index gate is FAKE (−0.58pp). The trade says it is the **only**
profitable configuration (1.06 vs 0.90, positive in both halves). Both numbers are correct,
and the reason is structural: forward return measures the *average* day over 30 sessions with
no stop, while the bracket is destroyed by a handful of large stopped losses. A regime filter
that cuts the worst tail costs a little average drift and saves a lot of stopped-out risk. It
protects the **stop**, not the **mean**. The bracket is the thing being shipped, so the
bracket's verdict wins.

## 6. Is it just the market going up?

Long-only strategies in a rising market print green from beta alone, so the same bracket was
run **without the signal** — the pocket floor, ceiling, close quality, coil and RS all
switched off, so it fires on ordinary days:

| control | trades | win% | netR | netPF | IS PF | OOS PF |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| same bracket, no breakout required | 13,752 | 10.2 | −10,669 | **0.14** | 0.15 | 0.14 |
| …plus the index regime | 9,749 | 12.1 | −7,143 | 0.17 | 0.19 | 0.16 |
| **the shipped strategy** | 122 | 44.3 | +15.9 | **1.25** | 1.34 | 1.22 |

The bracket on its own loses **0.14**. The breakout condition is what turns 0.14 into 1.25 —
a spread of +1.11 of profit factor that comes from the rules, not from the index drifting up.
(The control's 10% win rate is itself informative: a limit at the base only fills when price
*falls back* to it, so without the breakout condition the entry mechanic is buying the sample
that failed.)

## 7. Cost sensitivity

| cost | chosen config netPF | IS / OOS | SHIPPED netPF | IS / OOS |
| --- | ---: | ---: | ---: | ---: |
| 0 bps | 1.30 | 1.40 / 1.27 | 0.94 | 0.97 / 0.93 |
| 12.5 bps (the toll) | **1.25** | **1.34 / 1.22** | 0.90 | 0.93 / 0.89 |
| 25 bps | 1.20 | 1.29 / 1.17 | 0.86 | 0.89 / 0.86 |
| 40 bps | 1.14 | 1.23 / 1.11 | 0.82 | 0.85 / 0.81 |

The old configuration **loses even at zero cost** (0.94). The new one stays above 1.1 at
40 bps — 3.2× the measured toll — and is positive in both halves at every level.

## 7b. Exit and entry, on the new configuration

| variant | trades | win% | netR | netPF | outcomes |
| --- | ---: | ---: | ---: | ---: | --- |
| **fixed 8% / 10% targets (default)** | **122** | **44.3** | **+15.9** | **1.25** | STOP:60 T1:35 MAX_HOLD:14 T2:13 |
| Pine trailing exit (`--exit=pine`) | 124 | 22.6 | +3.2 | 1.08 | FAILURE_CUT:75 MAX_HOLD:19 STOP:16 TRAIL:11 BE_STOP:3 |

The original Pine's trailing exit is **worse** here, and the reason is visible in its own
counts: the asymmetric 3-day pivot cut abandons **75 of 124 trades** before the stop or the
trail ever gets a say. This confirms the earlier retraction in
[BREAKOUT-CODEX.md](BREAKOUT-CODEX.md) defect 4 — the trailing exit was never the port's
problem, and it is not the answer now either.

`--entry=close` changes nothing for CODEX (identical 122 / 1.25): the engine declares an
`entryPlan` of type `limit` unconditionally, and `followDaily` honours a declared plan ahead of
the harness's entry mode. The flag is inert for this engine by design, not broken.

## 8. The sweep, including what was rejected

| variant | trades | netPF | IS PF | OOS PF |
| --- | ---: | ---: | ---: | ---: |
| SHIPPED | 265 | 0.90 | 0.93 | 0.89 |
| + index regime | 203 | 1.06 | 1.17 | 1.04 |
| + base floor 12% | 46 | 0.91 | 1.56 | **0.88** |
| + within 5% of 52w high | 159 | 1.03 | 1.04 | 1.02 |
| RS ≥ 20% | 107 | 1.10 | 1.41 | 1.04 |
| + index + base 12% | 30 | 1.45 | — | 1.34 |
| + index + near-high 5% | **122** | **1.25** | **1.34** | **1.22** |
| + index + RS 20% | 83 | 1.30 | 2.20 | 1.18 |
| + index + base12 + near5 | 12 | 4.03 | — | 3.51 |
| + index + base12 + RS20 | 12 | 2.54 | — | 2.15 |
| + index + near5 + RS20 | 56 | 1.24 | 2.20 | 1.06 |
| + index + all three | 7 | 2.05 | — | 1.53 |

**Rejected, and this is the important part of the table.** The base-width *floor* ≥ 12% was
predicted by forward return as REAL in both halves (§4, +0.80pp) and then **failed at trade
level**: IS 1.56 but OOS 0.88. Forward return predicted it; the bracket refuted it. It was not
shipped. The combinations printing 4.03 and 2.54 are built on 12 trades with **no in-sample
trades at all** — unvalidatable, and rejected for that reason rather than for their headline.

**Chosen: the index regime plus "within 5% of the 250-session high".** 122 trades, the largest
sample of any profitable variant, positive in both halves, robust to cost. The near-high rule
deserves its place on methodological grounds as much as numerical ones: it was predicted by
the forward-return study *before* anyone ran it through the bracket, so its trade-level success
is a genuine out-of-sample confirmation rather than a fit.

## 9. What changed

**Engine — [strategies/mine/institutionalSwingBreakout.js](../../strategies/mine/institutionalSwingBreakout.js)**

| change | why |
| --- | --- |
| repaired `/(\\d{2}):(\\d{2})/` → `/(\d{2}):(\d{2})/` | the engine could not fire at all |
| `filterMarketGate: false` → `true` | only gate whose absence loses money (0.90 → 1.06, both halves) |
| `maxDistanceFromHighPct: 0` → `5` | predicted by forward return, confirmed at trade level |
| added `requireCoil` / `coilTolerance` | the coil was the one gate written inline, so it could not be measured; default behaviour identical |
| added `minBaseRangePct` (default 0 = off) | the base-width *floor*, measured and rejected; left opt-in |
| added `maxDistanceFromHighPct` (default 0 = off) | the 52-week proximity gate |
| removed `prev.close <= baseHigh` | refused 0 of 454,829 days — dead code advertised as a rule |
| removed `entryMode` | never read by anything |
| removed `structuralRiskPct` + `atrRiskMult` | computed and discarded; no consumer |

**Catalogue — [strategy-core/engines.js](../../strategy-core/engines.js)**

The label claimed a 30-session base, a 0.6 ATR pocket, a 20% wick ceiling, a 5-session limit
wait, a **2×ATR stop** and a **2R target**. The module enforces a 15-session base, 0.8 ATR,
25%, 10 sessions, a **10-session swing-low stop** and **8%/10% targets** — none of which the
old text mentioned, and two of which it stated backwards. `test/registryParity.test.js` was
failing on it and now passes.

**Tests — [test/registryParity.test.js](../../test/registryParity.test.js),
[test/swingEngines.test.js](../../test/swingEngines.test.js)**

- The parity test asserted `/2R/` and `/2×ATR/` and interpolated `cfg.targetR` /
  `cfg.atrStopMult` — config keys the module does not have. It was *demanding* a description of
  code that does not exist: the exact drift that file exists to catch, aimed at the test. Both
  assertions now read the real keys (`target1Pct`/`target2Pct`, `swingLowDays`), which is a
  stronger check because it cannot go stale again.
- Two fixtures failed because v3's `minRiskPct: 2.0` floor refuses a synthetic steady climb
  whose swing stop sits 1.00% under the entry. The floor is not what those tests probe (they
  probe base width and pocket geometry), so it is disabled in the config the same way `minRS`
  and `filterMarketGate` already were — with a comment saying why.
- The chase test interpolated its ceiling from `DEFAULTS.maxChaseATR`, so its name cannot drift
  from the config again; the pocket test dropped "first break" from its name along with the
  dead condition.

## 10. Result

| | trades | win% | netR | avgR | netPF |
| --- | ---: | ---: | ---: | ---: | ---: |
| before | 265 | 37.7 | −16.2 | −0.061 | 0.90 |
| **after** | **122** | **44.3** | **+15.9** | **+0.131** | **1.25** |

```
node backtest/dailySwing.js --engine=CODEX        # 122 trades, netPF 1.25
node backtest/breakoutTruth.js                    # every number above
```

### Remaining caveats, stated rather than buried

- **Long-only.** Part of any positive result here is the market rising. The control in §6 puts
  the same bracket at 0.14 without the signal, which is what isolates the rules' contribution —
  but it does not make the strategy market-neutral.
- **Thirteen variants were tested and one was chosen.** The near-high rule was predicted
  before it was tested, which is the strongest available defence, but the sweep is still a
  sweep. The rejected rows are published above for exactly that reason.
- **The index-regime and forward-return measures genuinely disagree** (§5). Both numbers stand;
  the bracket was preferred because the bracket is what trades.
- **Six tests still fail**, none of them in this strategy: four `preMarketCatalysts` cases that
  fail inconsistently between runs, and two SWPT pivot cases
  (`swingPoint.pivotConfirmed` / `confirmedSwings` are not functions) that predate this work.
  403 of 409 pass.
