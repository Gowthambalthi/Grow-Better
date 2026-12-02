# KEYIDEA_V1 — the frozen spec, implemented in Java, and what it measures

**Run 2026-10-24** · 100 symbols · `src/main/java/com/keyidea/v1/` · raw log: [KEYIDEA-JAVA-RUN-2026-10-24.txt](KEYIDEA-JAVA-RUN-2026-10-24.txt)

---

## 1. The verdict first

The strategy loses money. Not marginally, and not for a reason that a better broker
fixes:

| | In-sample (460 sess.) | Holdout (120 sess.) |
|---|---:|---:|
| trades after the 1-position cap | 4,169 | 1,240 |
| win rate | 30.3 % | **28.5 %** |
| **frictionless expectancy** (ideal fills, zero charges) | **−0.052 R** | **−0.120 R** |
| net expectancy after costs | −1.141 R | **−1.301 R** |
| 95 % block-bootstrap CI on net R | [−1.200, −1.077] | **[−1.383, −1.211]** |
| profit factor | 0.249 | 0.206 |
| cost share of gross | 77.4 % | 69.5 % |
| median risk ratio 3m/15m | 0.459 | 0.444 |

Every acceptance criterion in §7.5 passes only on trade count and session count. The
rest fail, and the primary statistical test — the 5-session block bootstrap with seed
42 — lands an interval that is not merely below zero but **more than one whole R below
it**, on a set the parameters never saw.

### The number that decides it

`frictionless expectancy = −0.12 R` on the holdout. That column prices every fill at
the modelled price and charges nothing at all — no brokerage, no STT, no slippage. In
that frictionless market the rule still loses, because it wins 28.5 % of the time
against a 1.5 R target and a 1 R stop, and that pair breaks even at **40 %**.

So the loss is not a cost problem. Costs then take a −0.12 R rule and turn it into a
−1.30 R one, roughly a tenfold amplification, but fixing the cost model cannot rescue
a 28.5 % hit rate.

---

## 2. What was built

`src/main/java/com/keyidea/v1/`, no dependencies beyond the JDK 21 that was already
installed:

| file | the spec it implements |
|---|---|
| `Config.java` | every frozen parameter, with its section number |
| `Bar.java` | §3.1 — a bar exists only at `closeTime` |
| `Timeframes.java` | §2 — 3m/5m/15m aggregated from 1m, **anchored at 09:15** |
| `Levels.java` | §4.1 — PDH/PDL, OR30, 15m pivots N=2 with a 2-bar availability lag |
| `Costs.java` | §6 + §7.6 — itemized charges, tick rounding, adverse slippage |
| `Trigger.java` | §7.7 — C1/C2/C3, 5m sweep, and §4.2 `selectTarget` |
| `News.java` | §7.1 Gate G2, §9.1.2, §7.2 M1, §9.1.3 M2 |
| `Engine.java` | §3.2 event ordering, §5 lifecycle, §7.10 portfolio rules |
| `Stats.java` | §7.4 block bootstrap, §7.5 acceptance, §7.13 regimes |
| `KeyIdeaBacktest.java` | the runner |
| `SelfTest.java` | §9 Phase 1 — the pre-run synthetic assertions |

```
javac -d /tmp/kbuild $(find src/main/java -name "*.java")
java -cp /tmp/kbuild com.keyidea.v1.SelfTest             # 22 assertions, exits non-zero on failure
java -cp /tmp/kbuild com.keyidea.v1.KeyIdeaBacktest 100  # 100 symbols
java -cp /tmp/kbuild com.keyidea.v1.KeyIdeaBacktest --all
```

`SelfTest` covers the four things §9 Phase 1 demands before any session runs, plus the
pivot lag: the 09:45 coincident boundary (OR30 absent at 09:44:59.999 and present at
09:45), `selectTarget` including the 1.5 R clearance and `T_avail <= T` filter, the
`q_final × R <= 1250` invariant across four parameter sets, and a same-bar tie
resolving to STOP on both sides. All 22 pass. It was also used as a regression check
on the tie refactor: the 3-symbol holdout expectancy is `−1.1369 R` before and after,
bit for bit.

The 09:15 anchor matters: the exchange's own 15m bars close at 09:30, 09:45, 10:00, so
the OR30 freeze (E2) lands on a real bar boundary instead of a 09:29 one.

Causality is structural rather than a convention: `Levels.Book.available(T)` is the only
way to read a level, and it filters on `availTs <= T`. A 15m pivot formed by bar *i*
cannot be read before bar *i+2* closes, because it is not in the set until then.

---

## 3. Three clauses that this corpus cannot evaluate

These are not implemented-and-silently-skipped. Each is either counted or reported, and
none of them is why the strategy loses.

**§9.1.4 confidence guard — INACTIVE.** It needs `C = FinBERT_score × volume_weight`.
The filing store carries no FinBERT score (grep for `finbert`, `sentiment`, `polarity`
over 254,386 rows returns nothing) and the spec never defines `volume_weight`. A guard
that cannot be computed was not applied, and `Engine.Diag.confidenceGuardActive` exists
so a run states that rather than implying it passed.

**§9.1.2 `REJECT_NEWS_GOVT` — CANNOT FIRE.** It requires `region == 'India'`. The store
has **zero rows with a `region` field**. The branch is implemented exactly as specified
and therefore never rejects anything. 0 government rejections in this run is the correct
output of that clause, not a bug.

**§7.2 M1 / §9.1.3 M2 polarity — PROXY.** No FinBERT score exists, so polarity is the
store's `direction` tag mapped to +1 / −1 / 0. It is not FinBERT. M1 fired on 4 of 1,240
holdout trades (ALIGNED) and 0 OPPOSED, so the modifier had essentially no effect on the
result either way.

---

## 4. Two contradictions in the spec, and how each was resolved

**Brokerage: §6's table says `min(₹20, 0.03 %)`; §7.6 says "minimum ₹20".** These
disagree whenever turnover exceeds ₹66,667, which is almost every trade here. The run
uses the **floor** (more expensive) and prints the cap as a sensitivity:

| holdout | ₹20 floor (7.6) | min(₹20, 0.03 %) (§6) |
|---|---:|---:|
| charges | ₹661,271 | ₹278,192 |
| net expectancy | −1.301 R | **−0.992 R** |
| profit factor | 0.21 | 0.29 |

The broker's real schedule is the capped form — `angelone/charges.js` models it that way
— so a reader may reasonably prefer the right-hand column. It does not change the
verdict: the strategy still loses about 1 R per trade, and the frictionless column above
says why.

**Stop slippage: "10 bps (or max(5 bps, 2 × ATR%))".** The parenthetical is unusable as
written. The 3m ATR of an NSE intraday name is 0.4–0.9 % of price, so `2 × ATR%` lands
at 100–200 bps — an order of magnitude above the 10 bps baseline it is offered as an
alternative to, and enough on its own to turn a −1 R stop into a −5 R one. The first
implementation used it; stops averaged **−4.14 R** and the strategy looked catastrophically
worse for a modelling reason rather than a market one. The baseline 10 bps is now the
default and `Config.STOP_SLIP_ATR_MODE` exists to switch it back.

---

## 5. Where the money actually goes

Holdout, 1,240 trades:

| exit | n | win % | mean R |
|---|---:|---:|---:|
| STOP | 824 | 0.0 % | −2.361 |
| STOP_GAP | 18 | 0.0 % | −2.802 |
| TARGET | 356 | 94.4 % | +1.078 |
| SESSION_END (+last bar) | 42 | 42.3 % | −0.026 |

A stop is supposed to cost 1 R. It costs **2.36 R**, and nothing in the exit logic is
wrong — the decomposition is arithmetic:

- per-share risk `R` is only **0.3–0.4 % of price** (C3's wick plus 0.2 ATR), so
- 5 bps of entry slip + 10 bps of stop slip + tick rounding = **0.4–0.5 R** of fill
  friction, and
- turnover is `₹1,000 / R` ≈ ₹3 lakh per trade, so statutory charges add **≈ 0.5 R**
  (₹661,271 of charges over 1,240 trades = ₹533 each against a ₹1,000 risk budget).

That is ≈ 1.0 R of pure friction riding on a 1 R stop, which is the whole of the
2.36 R average; the rest is the 18 gap-through fills. Wins pay +1.08 R because the
same friction is subtracted from them. The rule is being ground down by its own stop
geometry: the tighter the stop, the more shares, the more turnover, the more tax.

Time of day agrees with that reading — the 11:30–13:30 bucket, where spreads widen and
sweeps are least reliable, is the worst at −1.52 R, while the first two hours are the
least bad at −1.03 R.

---

## 6. Gate G2 barely exists

Across 254,386 filing rows, **1,683 (0.7 %)** meet any of G2's negative conditions, and
over this 100-symbol, 500-session run the gate rejected **exactly one entry** (plus zero
geopolitical and zero government rejections).

That is not a threshold that needs tuning; it is a gate that cannot participate. Two
things cause it:

- **The 60-minute window (§7.1) cannot see the previous evening.** 64 % of filings land
  after 15:30 IST. By the 09:45 open they are eighteen hours old and outside
  `(T − 60 min, T]`. The repo's own gap-down exclusion was built on postclose filings
  precisely because they are the ones that move the next open.
- **`direction` is `NEUTRAL` for 98.9 % of rows** (251,654 of 254,386). G2's
  `RESULTS`/`MANAGEMENT`/`results`/`ceo` branches all require `DOWN`, so they almost never
  match.

---

## 7. Limitations — what this run does not establish

- **100 of 1,031 symbols.** Chosen alphabetically for a bounded run, not sampled for any
  property. The full cassette is a 35-minute run and is the obvious next step; nothing
  here suggests the remaining symbols differ, but that is a belief, not a measurement.
- **The 1-position cap is applied after generation**, chronologically over the candidate
  list. Because signals do not interact, this yields the same set a live portfolio loop
  would, but it is a re-derivation rather than the same code path.
- **Same-bar stop/target ties resolve to STOP** (§5, per spec). That is the conservative
  choice and it costs wins; a midpoint-resolution variant would improve the numbers
  somewhat and is not implemented.
- **`target fill probability` (§7.9 `p_fill`) is not modelled** — a target is assumed to
  fill at its limit price. That is generous to the strategy, and it still loses.
- **Only one synthetic gap is modelled** — a stop gap fills at the bar open plus slippage.
  Real gap risk on a −2.36 R stop is likely understated.
- **The frictionless column is sample-sensitive.** On the alphabetically first three
  symbols it reads **+0.049 R**; on a hundred it reads **−0.120 R**. Three symbols is not
  a result and the hundred is not the full cassette. The direction of travel is negative
  in both the in-sample and holdout hundred-symbol runs, which is why the conclusion is
  stated for those and not for the three.

---

## 8. What a v2 would have to change

Not implemented, and not started — recorded because the run makes the direction
unusually clear.

1. **Widen the stop to match the cost of trading.** R must be several times the
   round-trip friction, or the tax bill alone sets the expectancy. Any rule whose R is
   0.3 % of price cannot pay 0.25 % to get in and out.
2. **Require more than a wick-and-close for C3.** The current trigger accepts a very
   narrow rejection bar, which produces small R and therefore enormous size. A minimum
   R as a fraction of ATR would cap turnover as a side effect.
3. **Rebuild G2 around postclose filings**, not a 60-minute intraday window.
4. **Get a real sentiment score** before M1/M2/§9.1.4 mean anything.

Any of those is a new version under §1.1 and needs a fresh holdout. This document is the
record of v1 as frozen, not a proposal to re-tune it.
