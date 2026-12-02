# GROW scalping — edge study, 2026-10-28

**Question.** GROW's gross expectancy measured +0.001R over 62 sessions (coin flip). Is there
*any* context, filter or geometry that turns it positive without overfitting?

**Short answer: no.** Every candidate was tested on samples that had no hand in choosing it.
The base signal carries no directional information at a 1–10 minute horizon, and the apparent
wins in any single week are noise.

---

## 1. How the search was constrained

`backtest/growEdgeStudy.js` searched 11 features across ~38 buckets. Bucket cut points are
computed on **discovery only** and applied unchanged to validation, so a bucket cannot be drawn
around the winners. A bucket is only listed as a survivor if it has positive gross expectancy in
**all three** samples (corpus discovery, corpus validation, this week's live tape).

That search produced 9 survivors out of ~38 comparisons. Under the null, ~4.75 are expected by
chance, so the list was treated as *hypotheses*, not results, and handed to
`backtest/growEdgeVerify.js` with the cut points frozen before looking.

## 2. Confirmation on two samples that took no part in the search

`validation` = the held-out half of the study corpus. `fresh` = 119 symbols that were **never**
in the study universe (3657 trades, 63 sessions).

| Rule | discovery | validation | week | fresh (unseen) | verdict |
|---|---|---|---|---|---|
| side = LONG | +0.044 | +0.016 | +0.087 | **−0.026** | rejected |
| time 09:30–10:00 | +0.021 | +0.017 | +0.287 | **−0.009** | rejected |
| openDist 1.143..2.362% | +0.016 | +0.089 | +0.042 | +0.019 | holds (see below) |
| runRange > 3.803% | +0.115 | +0.014 | +0.012 | **−0.056** | rejected |
| roc3m −0.44..0.43 | +0.110 | +0.044 | +0.069 | **−0.040** | rejected |
| bodyRatio > 0.940 | +0.038 | +0.006 | +0.038 | **−0.050** | rejected |
| atrPct1m ≤ 0.150 | +0.031 | +0.049 | +0.129 | +0.044 | holds (see below) |
| atrPct1m 0.180..0.230 | +0.148 | +0.034 | +0.048 | **−0.044** | rejected |
| turnover 9.2..22.7 cr | +0.034 | +0.061 | +0.093 | **−0.033** | rejected |
| [expl] LONG & 09:30–10:00 | +0.073 | +0.018 | +0.314 | **−0.033** | rejected |
| [expl] LONG & roc3 ≤ 0.43 | +0.193 | +0.029 | +0.226 | **−0.026** | rejected |
| [expl] 09:30–10:00 & atr ≤ 0.23 | +0.056 | −0.032 | +0.288 | +0.054 | rejected |

**Ten of twelve were artifacts of the search.** The two that held do not survive error bars —
net expectancy per trade, and its t-statistic (per-trade R sd ≈ 0.83):

| Rule at 12.5 bps | corpus | fresh | week |
|---|---|---|---|
| atrPct1m ≤ 0.150 | +0.004R, **t = 0.11** | +0.009R, **t = 0.25** | +0.093R, **t = 1.61** |
| openDist 1.143..2.362% | — | −0.016R (net) | +0.042R |

Nothing reaches t ≈ 2 on any sample. The only rule that is positive on both unseen samples
(atr ≤ 0.15%) is positive by an amount four times smaller than its own standard error.

## 3. The structural test: was the stop inside the noise?

Median 1-minute ATR is 0.20% of price (p25 0.16, p75 0.27) while the shipped stop is 0.35%. A
stop only ~1.75× the 1-minute range is inside normal noise, so the exit — and therefore the
outcome — is decided by noise rather than by signal. Tested by widening the stop and scaling
the target to keep 1.86R, one parameter, no new indicator:

| stop / target | fresh gross | fresh net @12.5bps | week net |
|---|---|---|---|
| 0.35% / 0.65% (shipped) | −0.030R | −0.067R | +0.043R |
| 0.80% / 1.49% | −0.020R | — | — |
| 1.50% / 2.79% | −0.010R | −0.025R | +0.029R |

Gross improves monotonically as the stop leaves the noise, exactly as the mechanism predicts —
and **converges towards zero without crossing it**. Widening the stop removes a noise cost; it
cannot manufacture a directional edge that is not there. On the fresh universe the best
achievable geometry is still net negative.

## 4. Conclusion

1. A 1-minute RVOL/ROC burst carries no directional information at 1–10 minutes. Gross
   expectancy is 0.00R ± 0.03R across 63 sessions and 119 unseen symbols.
2. No context filter, time window, side, liquidity band, volatility band or payoff geometry
   tested turns that positive out of sample. The best 12 of these were measured and 10 died on
   unseen data; the survivors are statistically zero.
3. Therefore costs cannot be "tuned around": at 0.00R gross, any toll at all is a loss. At the
   measured 12.5 bps the fresh universe returns −0.025R to −0.067R per trade.
4. What *does* help is not trading it: the BE lock removal and the account-wide daily cap
   (2026-10-28) cut the bleed roughly in half (see `strategies/grow/liveAdapter.js` and
   `liveMinuteEngine.js`). They reduce damage; they do not create profit.

**Recommendation.** Retire GS01/GS05 from the live scanner until a signal class is found that
clears the 12.5 bps toll on unseen symbols — the same standard GS15 was already retired under.
`enabled: false` in `strategies/grow/growScalping.js` DEFAULTS is the one-line switch.

## 5. Reproduce

```bash
node backtest/growEdgeStudy.js        # the search (discovery cuts, 3-sample rule)
node backtest/growEdgeVerify.js       # the pre-registered confirmation on unseen samples
```

Trade ledgers: `data/terminal/grow-corp-trades.json` (study universe),
`data/terminal/grow-fresh-trades.json` (119 unseen symbols),
`data/terminal/grow-week-trades.json` (this week's tape).
