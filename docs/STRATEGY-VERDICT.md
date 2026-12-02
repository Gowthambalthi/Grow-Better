# Strategy verdict — why most lost, and what actually works

All numbers are after 0.28% round-trip friction, next-session-open entries, a
₹1,00,000 book of ten ₹10,000 positions.

## Why they were losing

It was almost never the stock picking. The default exits were the problem:

| Strategy | Win rate | Avg win | Avg loss | Expectancy | Result |
|---|---|---|---|---|---|
| Rocket · Momentum Breakout | 55.5% | +5.45% | −7.76% | −0.42%/trade | −17.5% |
| Custom · Volume Breakout | 52.3% | +5.41% | −7.43% | −0.71%/trade | −24.8% |
| Sniper · VCP only | 27.7% | +7.25% | −3.21% | −0.31%/trade | −10.6% |
| Custom · Fresh 52W High | 21.6% | +10.26% | −3.18% | −0.27%/trade | −7.2% |

A 55% win rate still loses money when the average win is smaller than the
average loss. `stop 8% / target 6%` guarantees that: you risk 8 to make 6. The
tight-stop setups are the mirror image — a 3% stop is hit by normal noise before
a 15% target can be reached, so only 21.6% of trades win. On top of that, 0.28%
friction per trade costs 34–137% of capital over a few hundred trades.

There is a second, bigger effect: **regime**. Almost every strategy made money in
the development window and lost on the raw holdout:

| Strategy | Dev base | Holdout base (untuned) |
|---|---|---|
| Momentum Leaders | +39.9% | −34.1% |
| Minervini Stage 2 | +39.5% | −3.4% |
| Sniper · SEA | +25.2% | −22.1% |
| Delivery · Breakout | +35.8% | +19.6% |
| Delivery · Exhaustion | +31.2% | +15.3% |
| Delivery · Pullback | +35.3% | +2.9% |

Momentum and breakout entries stopped working after September 2025. Delivery
setups kept working without any tuning, which is the strongest evidence of a
real edge rather than a curve fit.

## The fix: exit geometry

`scripts/exit_search.py` tried 12 exit combinations per strategy on the
development window only (hold 10/20 d × stop 5/8% × target 10/15/25%), then
scored the development winner once on holdout. The winning shape is consistent:
**20-day hold, 8% stop, 15–25% target** — let winners run instead of capping them
at 6%.

## Ranked out-of-sample result (dev-chosen exits, scored on holdout)

| # | Strategy | Dev | Holdout | Trades | PF | Max DD |
|---|---|---|---|---|---|---|
| 1 | Custom · Momentum Leaders | +78.6% | **+37.2%** | 277 | 1.36 | 21.4% |
| 2 | Delivery · Breakout + High Delivery | +62.6% | **+24.3%** | 113 | **1.75** | **5.6%** |
| 3 | Sniper · SEA Setups | +61.3% | +21.1% | 208 | 1.27 | 23.2% |
| 4 | Custom · Minervini Stage 2 | +61.7% | +15.4% | 332 | 1.14 | 25.7% |
| 5 | Delivery · Accumulation Near Support | +41.9% | +14.9% | 308 | 1.19 | 19.9% |
| 6 | Custom · Fresh 52W High | +11.1% | +14.9% | 182 | 1.26 | 7.6% |
| 7 | Delivery · Pullback Entry | +74.2% | +14.8% | 205 | 1.22 | 14.8% |
| 8 | Delivery · Downtrend Exhaustion | +48.7% | +7.6% | 210 | 1.12 | 15.1% |
| 9 | Rocket · Reversal | +35.0% | −8.8% | 408 | 0.93 | 22.7% |
| 10 | Rocket · Momentum Breakout | +37.2% | −11.4% | 324 | 0.91 | 25.0% |
| 11 | Sniper · VCP only | +33.2% | −12.9% | 313 | 0.83 | 18.8% |
| 12 | Custom · Volume Breakout | +13.6% | −31.1% | 230 | 0.69 | 32.4% |

## Verdict

- **Best risk-adjusted: Delivery · Breakout + High Delivery.** Highest profit
  factor (1.75), smallest drawdown (5.6%), and it was already positive on the
  raw holdout before any tuning. 20 d / 8% stop / 25% target.
- **Highest return: Momentum Leaders (+37.2%)** but it is the most fragile — its
  untuned holdout was −34%, so the return depends entirely on the tuned entry
  conditions. Treat it as conditional, not as a base strategy.
- **Do not trade:** Rocket · Momentum Breakout, Rocket · Reversal, Sniper · VCP,
  Custom · Volume Breakout. They stay negative after every exit fix tried, which
  says the entry itself has no edge in this regime.

Reproduce: `python scripts/exit_search.py` (writes `data/exit_search.json`),
then `python scripts/build_verified_runs.py` to refresh the Backtest History.
Both choose on development only; holdout is scored once.
