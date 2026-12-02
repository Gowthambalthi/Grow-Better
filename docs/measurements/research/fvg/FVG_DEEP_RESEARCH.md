# FVG DEEP RESEARCH — IDENTIFICATION, ENTRY, EXIT, NO-TRADE RULES, MEASURED RESULTS

Date: 2026-10-12 · Compiled by Freebuff (5 parallel research passes + direct searches)
Scope: **RESEARCH ONLY** — no code, engine, backtest or frontend change. Reading material for your decision.
Sources: **56 distinct FVG URLs**, all read (plus 12 related market-regime sources in Appendix B — 68 distinct URLs total).

Labels used throughout:
- **[MEASURED]** = the page reports an actual test (win rate / PF / sample size). Self-reported unless noted.
- **[CLAIM]** = author asserts it, no reproducible sample or method.
- **[CONVENTION]** = community rule of thumb, no evidence either way.
- **[DEFAULT]** = an indicator's default setting — not optimized, not validated.

---

## PART 1 — HOW TO IDENTIFY AN FVG (11 sources)

Consistent across all sources: compare the **WICKS of candle 1 and candle 3**, with a displacement candle in the middle.
- **Bullish FVG**: candle 3's LOW > candle 1's HIGH → zone = [c1.high .. c3.low]
- **Bearish FVG**: candle 3's HIGH < candle 1's LOW → zone = [c3.high .. c1.low]
- The zone spans the outer **wicks**, NOT the middle candle's body.

1. **LuxAlgo — Fair Value Gap** https://www.luxalgo.com/library/concept/fair-value-gap/
   - Wick-to-wick definition; wants a wide-range directional middle candle.
   - Midpoint = "consequent encroachment (CE)"; a CE touch counts as "filled enough" in some models [CONVENTION].
   - Balanced Price Range (BPR) = overlap of two opposing FVGs.

2. **LuxAlgo Docs — Imbalance Concepts** https://docs.luxalgo.com/platform/algos/price-action-concepts/imbalances
   - Formula: bullish = current low > high two bars ago; bearish = current high < low two bars ago.
   - Distinguishes FVG (3 candles, wicks) from **volume imbalance** (2 candles, bodies apart but wicks overlap) and opening gaps (no wick overlap).

3. **Flux Charts — FVGs Explained** https://www.fluxcharts.com/articles/fair-value-gaps-fvg-explained
   - Middle candle must be large relative to both neighbours; valid vs invalid examples shown.
   - Crossing the far boundary = invalidation. Prefers 3/5/15-min charts and higher-volume markets.

4. **HowToTrade — Fair Value Gap** https://howtotrade.com/blog/fair-value-gap/
   - Wick-to-wick definition; middle-candle body-to-wick ratio ~70% as a guide [CONVENTION].
   - Defines **inverse FVG** (failed zone reused opposite) and **implied FVG** (no literal gap; between outer-wick midpoints).

5. **FXOpen — FVGs vs Liquidity Voids** https://fxopen.com/blog/en/fair-value-gaps-vs-liquidity-voids-in-trading/
   - One 3-candle FVG vs a multi-candle liquidity void. 1H/4H gaps called more significant [CLAIM].
   - Price often reacts at the midpoint instead of fully filling.

6. **TradingView (TehThomas) — FVGs: A Complete Guide** https://www.tradingview.com/chart/BTCUSD/TwGf2kqg-Fair-Value-Gaps-FVGs-A-Complete-Guide/
   - 3-candle sequence with a large middle candle; mark the outer-wick span. 1H/4H/Daily gaps called more reliable [CLAIM, no numbers].

7. **LuxAlgo — Inversion FVG** https://www.luxalgo.com/library/concept/inversion-fvg/
   - Inversion needs a candle **BODY CLOSE beyond the far side**; a wick through is only a probe.
   - The flipped zone must be retested; a reclaim back through invalidates the inversion.

8. **FXOpen — Inverse Fair Value Gaps (IFVG)** https://fxopen.com/blog/en/what-is-an-inverse-fair-value-gap-ifvg-concept-in-trading/
   - Failed FVG flips role. This source allows invalidation by "a wick OR a close" — **CONTRADICTS LuxAlgo's close-only rule**.
   - → Decide WICK-breach vs CLOSE-breach before coding anything.

9. **LuxAlgo — Implied FVG** https://www.luxalgo.com/library/concept/implied-fvg/
   - Outer wicks overlap; zone drawn between outer-wick midpoints toward a strong middle candle.
   - Explicitly weaker than a standard gap; loosely specified; "no solid public statistic is available".

10. **LuxAlgo — Consequent Encroachment** https://www.luxalgo.com/library/concept/consequent-encroachment/
    - CE = the 50% midpoint of the FVG. Reaching CE is NOT the same as filling; no reaction is guaranteed.

11. **LuxAlgo — Volume Imbalance** https://www.luxalgo.com/library/concept/volume-imbalance/
    - The "what is NOT an FVG" reference: 2-candle body gap with overlapping wicks.

### PART 1 — IDENTIFICATION STANDARD (distilled)
- 3 candles, wick-to-wick: bullish = c3.low > c1.high; bearish = c3.high < c1.low.
- Middle candle must be a wide-range displacement candle closing near its extreme.
- Box = candle1 wick → candle3 wick; midpoint = CE (50%).
- Do not confuse with a volume imbalance (2 candles) or an opening gap.
- Pre-decide: does a WICK through kill the gap, or only a CLOSE through? Sources disagree.

---

## PART 2 — WHICH FVG IS BETTER / WORSE (QUALITY FILTERS) (13 sources)

Importance order most sources support: **displacement size + structure break > liquidity sweep + HTF alignment > freshness > location (premium/discount) > volume/confluence > session.**

12. **TradingView — FVG Significant Displacement** https://www.tradingview.com/script/PsBN8tD2-Fair-Value-Gaps-Significant-Displacement/
    - [DEFAULT] gap ≥ **0.10 ATR**, middle body ≥ **0.70 ATR**, body ≥ **60%** of range, relative volume ≥ **1.25×**.

13. **TradingView — Equalhigh True FVG Scanner** https://www.tradingview.com/script/Y5IbwnEo-Equalhigh-True-FVG-Scanner/
    - [DEFAULT] gap ≥ **0.10 ATR**, body ≥ **0.80 ATR**, body/range ≥ **65%**, structure break = close beyond the 10-candle high/low, score ≥ 70/100.
    - Score weights: displacement 25, structure break 25, sweep 20, premium/discount 10, freshness 10, session 5, opposite-colour candle 5. The page states the score is NOT a probability.

14. **Edgeful — FVG best practices** https://www.edgeful.com/blog/posts/fair-value-gap-best-practices-guide
    - **[MEASURED, publisher]** YM futures, 30-min FVGs, 6 months: **60.71% bullish / 63.2% bearish unmitigated by session close**; wick-touch basis 52.38% / 50.4%.
    - Prefers 30-min over 5-min (noise) and 1-hour (few setups). Retest quality = rejection candle + volume spike + slowing momentum.
    - "Gap stayed open" ≠ "trade won".

15. **NinjaTrader — Ultimate Guide to FVGs** https://ninjatrader.com/futures/blogs/fair-value-gaps/
    - HTF alignment adds significance; a gap "in open air" is weaker. Confluence to check: prior-day OHLC, VWAP, footprint/order flow, volume profile.
    - Small low-timeframe gaps, and gaps in choppy directionless markets, offer little edge [CLAIM].

16. **TradeZella — Josh's IFVG Model** https://www.tradezella.com/strategies/ifvg-trading-model
    - Bias on 1H/4H, entries on 1-5 min, New York session from 9:30 ET. Sweep → displacement through FVG → close back through = inversion.
    - **Single clean FVG only — multiple FVGs in the same move reduce accuracy** [CLAIM]. Judge after 30-50 replay trades.

17. **Trader Dale — How to Trade FVGs the Right Way** https://www.trader-dale.com/how-to-use-fair-value-gaps-in-trading-a-complete-strategy-guide/
    - Large, **stacked** (2-3 nearby gaps = one stronger zone), overlapping a **volume cluster**. A "spent" level must not be re-traded.
    - Entry at the BEGINNING of the gap (candle 1's high/low).

18. **Trader Dale — Volume Profile + FVG** https://www.trader-dale.com/how-to-trade-using-volume-profile-and-fair-value-gaps-a-complete-guide/
    - FVG must overlap a conspicuous high-volume cluster; a gap in a low-volume area is weaker.
    - Claims **80-90% win rate** on the combo [CLAIM — no sample, no method, no dates].

19. **HowToTrade — Inversion FVG** https://howtotrade.com/blog/inverse-fair-value-gap/
    - IFVG after a **liquidity sweep** more likely to hold [CLAIM]. Bullish in **discount**, bearish in **premium** (50% boundary).

20. **Velotrade — Fair Value Gap** https://velotrade.com/blog/fair-value-gap
    - Tradeable = displacement after a liquidity sweep + break of structure. Small gap in a choppy range without those "means very little".
    - Close through the full gap = failure.

21. **TradingRage — ICT FVGs Explained** https://tradingrage.com/learn/fair-value-gaps-explained
    - Buy in discount, sell in premium. Trade only in ICT Killzones; **avoid LARGE FVGs**, especially when price returns after a long time [CLAIM].

22. **FXNX — FVG Entry Filter (mechanical HTF rules)** https://fxnx.com/en/blog/fvg-entry-filter-mechanical-rules-htf-bias
    - LTF FVG must connect to an HTF array (H4/Daily order block, liquidity pool, imbalance). Ignore bullish M5 gaps against bearish daily structure.
    - Displacement = middle candle closes outside the previous 3 candles' range. **Hard rule: invalidate a bullish setup if an M5 candle closes below 50% CE.**

23. **LiteFinance — FVG Strategy** https://www.litefinance.org/blog/for-beginners/trading-strategies/fair-value-gap-trading-strategy/
    - Large-bodied middle candle; trade the correction WITH the primary trend; stop beyond the gap. Volume tools as confirmation [CLAIM].

24. **TradeForGood — Fair Value Gaps** https://tradeforgood.com.au/learn/fvg/
    - HTF gaps (Daily/4H/Weekly) more meaningful; 1H bias + 5M entries; confirmations: liquidity, structure, order blocks, volume profile.

### PART 2 — "BETTER vs WORSE FVG" CHECKLIST (thresholds are DEFAULTS, not proven optima)
BETTER: gap ≥ 0.10-0.25×ATR · displacement body ≥ 0.70 ATR and ≥ 60% of range · relative volume ≥ 1.25× · closes beyond a recent swing (structure break) · follows a liquidity sweep · aligns with HTF direction · sits in premium (short) / discount (long) · never touched · stacked with volume clusters · active session only · single clean gap.
WORSE: micro gap · no displacement · no sweep · no structure break · against HTF trend · already tested ("spent") · multiple gaps in one move · low-volume area · midday/consolidation · price returning to an old gap after a long time.

---

## PART 3 — WHEN NOT TO TRADE AN FVG (INVALIDATION + NO-TRADE RULES) (12 entries)

Sources 14, 15, 17, 19, 20, 23 repeat here with their no-trade rules; new sources are 25-29.

25. **Flux Charts — Inversion FVGs (IFVG)** https://www.fluxcharts.com/articles/inversion-fair-value-gaps-ifvg-explained
    - Invalid on wick OR close through → it becomes an IFVG, not a live gap. An IFVG dies if price passes its far boundary.
    - Never enter on a bare retest — needs confluence (liquidity grab, breaker, trend).

26. **TradingStrategyGuides — ICT FVG** https://tradingstrategyguides.com/ict-fair-value-gap-fvg-definition-chart-examples-and-strategy/
    - Price may stop at the edge or at 50% — never assume a full fill. Body close past midpoint = weakness; close through full gap = role inversion.
    - A gap alone is not enough context.

27. **Tradervue — Fair Value Gaps** https://www.tradervue.com/blog/fair-value-gaps
    - Caution in choppy conditions, especially small gaps. Continuation trades must be WITH the trend; reversal entries against a strong trend need confirmation.
    - Its scanner needs a min gap size + volume thresholds (no numbers given).

28. **Toodegrees — IFVG Indicator** https://www.toodegrees.trade/insights/ifvg-indicator-tradingview
    - Mitigation ≠ inversion; inversion needs acceptance/close through.
    - An inversion inside a range or **midday consolidation is weaker** than one after a liquidity event. Filter micro-gaps by size/session.

29. **Aron Groups — Value Area Trading (80% rule)** https://arongroups.co/forex-articles/value-area-trading/
    - Value Area = ~70% of the prior session's volume. Inside VA = balanced; the mean-reversion rule fails in strong trends. Wait for TWO consecutive closes back inside VA.
    - Context for FVG: check whether the gap sits at VAH/VAL and whether value is accepted or rejected. (Does NOT say an FVG inside VA is automatically no-trade.)

### PART 3 — CONSOLIDATED NO-TRADE LIST (the answer to "when we DON'T trade")
1. Gap already violated under your chosen rule (close through = dead; wick-only = ambiguous — pick one convention).
2. Gap already produced a reaction ("spent") — never re-trade the same level.
3. Micro gap below minimum size (0.10-0.25 ATR) or not visible on the chart.
4. Formed in chop / sideways / midday consolidation without displacement, sweep or structure break.
5. Against the higher-timeframe direction (e.g. bullish gap on a bearish daily).
6. Multiple FVGs stacked in the same move — clarity drops [TradeZella].
7. Low volume behind the gap, or a low-volume retest (suggests it will break).
8. In a low-volume node / inside the value area with no acceptance evidence — contextual caution, not an absolute rule.
9. Price closes through the midpoint (CE) against your direction — a hard invalidation in FXNX's system.
10. No sensible stop location (stop only ticks beyond the gap = vulnerable to noise).
11. Gap age expired — **no source establishes a tested bar-expiry**; tools use 5-60 bars for display/inversion only, configurable and unvalidated.

---

## PART 4 — ENTRY & EXIT RULES (HOW THE TRADE IS EXECUTED) (14 entries)

The central distinction in every source: **limit at the edge / at 50% CE (better price, may be run through) vs wait for confirmation (worse price, less chance of being run over).** No source establishes which is universally superior.

30. **Edgeful — step-by-step FVG trade** https://www.edgeful.com/blog/posts/fair-value-gap-best-practices-guide
    - ENTRY: identify 30-min FVG → wait for price to return → look for a rejection candle / volume spike / slowing momentum.
    - Aggressive entry at the gap edge; conservative entry after a close back OUT of the zone.
    - STOP: below a bullish FVG / above a bearish FVG. TARGET: prior-day or initial-balance levels, swing points, or a move equal to the gap's size.

31. **TradeZella — Josh's IFVG model** https://www.tradezella.com/strategies/ifvg-trading-model
    - ENTRY requires a close through the FVG to confirm inversion; enter on the return (limit or market) or on the inversion-candle close if displacement is clear.
    - First target = internal liquidity; final target = major swing/liquidity draw. Protect capital if the first target is hit without further displacement.

32. **Backtrex — FVG strategy & backtest guide** https://backtrex.com/en/blog/fair-value-gap-trading-strategy
    - ENTRY: HTF alignment (H4/Daily) + FVG after an impulse → wait for a retrace into **50-100% of the gap** → enter on engulfing candle, rejection wick, or M5 micro-CHoCH.
    - STOP beyond the gap. TARGET next liquidity level or **minimum 1:2 R:R**. Killzones: London 3:00-5:00 ET, New York 9:30-11:30 ET.
    - For systematic testing: confirm the FULL 3-candle FVG (never a forming candle), filter micro-gaps, log results by session/timeframe/size/confluence.

33. **Trader Dale — FVGs the right way** https://www.trader-dale.com/how-to-use-fair-value-gaps-in-trading-a-complete-strategy-guide/
    - ENTRY level = the BEGINNING of the gap (candle-1 high for bullish, candle-1 low for bearish). Wait for the pullback; do not chase the impulse.

34. **Trader Dale — Volume Profile + FVG** https://www.trader-dale.com/how-to-trade-using-volume-profile-and-fair-value-gaps-a-complete-guide/
    - Bullish: BUY LIMIT at the top of the bullish FVG, stop below the volume cluster, target the recent high. Bearish mirrors it.

35. **LiteFinance — FVG strategy** https://www.litefinance.org/blog/for-beginners/trading-strategies/fair-value-gap-trading-strategy/
    - Pending order inside the FVG in the momentum direction; stop beyond the opposite side of the zone; correction must end within 1-4 candles for the pattern to be considered effective [CLAIM].

36. **FXNX — ICT 50% FVG (sniper entry)** https://fxnx.com/en/blog/ict-50-fvg-your-sniper-entry-blueprint
    - ENTRY at the **50% midpoint (CE)**: aggressive = limit at CE; conservative = return to CE + LTF confirmation (small structure shift, engulfing, new FVG).
    - Filters: HTF direction (Daily/4H) + entry-timeframe FVG (15m/1H) formed by a move that breaks a recent swing (MSS). STOP just beyond the FVG. TARGET liquidity pools (old/equal highs-lows).

37. **ATAS — FVG trading** https://atas.net/blog/fvg-trading-what-is-fair-value-gap-meaning-strategy/
    - Two choices: limit order INSIDE the FVG, or wait for the return + reversal confirmation from footprint/delta/stacked imbalance/candle pattern.
    - Stop outside the FVG; take-profit at nearby S/R. Example uses a 30-min gap refined on a 3-minute footprint.

38. **ATAS — Liquidity Sweep** https://atas.net/blog/what-is-liquidity-sweep-how-to-trade-it/
    - A sweep is NOT an entry by itself: require rejection/return through the level, weakening momentum, structure shift, or supportive footprint before treating it as a reversal.

39. **TradingView — TraqPullback BOS+FVG** https://www.tradingview.com/script/pfZOJaXK-TraqPullback-BOS-FVG/
    - Workflow: BOS → FVG in the breakout direction → pullback retest (price enters the FVG and closes beyond its midline) + confluence (trend, session, VWAP, liquidity).
    - [DEFAULT] 10-bar swing lookback, 3.0-point min BOS, 0.7×ATR body threshold, 30-bar signal expiry, 3.0-point min FVG size; mitigation = Touch / Midline (50%) / Full Fill.

40. **TradingView — Simple FVG (All Gaps)** https://www.tradingview.com/script/K1rKZeCG-Simple-FVG-All-Gaps/
    - Mitigation options: Touch, **Mid (50%, default)**, Full. Stop just outside the distal boundary; targets = next structure or next unmitigated FVG.
    - IMPORTANT: the default "5 bars" is a VISUAL box length, not an expiry — the gap stays active until mitigated.

41. **TradingView — FVG Prime** https://www.tradingview.com/script/OW5M4xhU-FVG-Prime-Fair-Value-Gap-Prime/
    - [DEFAULT] size filter **0.25 × ATR**, ATR-14, max 20 active FVGs, mitigation = 50% CE, signal = Rejection Close (price enters the gap and closes back in the expected direction). Optional: 200-EMA trend filter, volume > 20-SMA × 1.2.

42. **TradingView — FVG & IFVG (TradingFinder)** https://www.tradingview.com/script/rnE7qIkI-FVG-IFVG-ICT-TradingFinder-Inversion-Fair-Value-Gap-Signal/
    - IFVG requires a CLOSE through the original gap. Mitigation reference selectable: proximal / distal / 50%. Quality presets from "Very Aggressive" to "Very Defensive". Configurable validity period in bars (no default published).

43. **Flux Charts — CISD explained** https://www.fluxcharts.com/articles/change-in-state-of-delivery-cisd-explained-how-to-identify-and-trade-it
    - Bullish CISD: sweep a prior low → recover → close above the opening price that started the latest bearish run (bearish mirrors it).
    - CISD is confluence, NOT a standalone signal; the FVG retracement entry follows it, stop beyond the FVG, example exit at 1:2 R:R.

### PART 4 — ENTRY & EXIT SUMMARY (what the sources collectively specify)
ENTRY OPTIONS (pick one, state it):
  E1 limit at the gap EDGE (candle-1 wick) — best price, gets run through most often.
  E2 limit at the 50% CE — most common default; middle ground.
  E3 retrace into 50-100% of the gap + confirmation (rejection candle / engulfing / micro-CHoCH / rejection close) — best quality, worst price.
  E4 IFVG: wait for a close THROUGH the gap, then enter on the return.
EXIT RULES:
  X1 stop beyond the FAR side of the gap (distal boundary); some sources add a swing/volume-cluster buffer.
  X2 targets: next liquidity pool, prior-day high/low, initial balance, recent swing, or gap-size projection; minimum R:R 1:2 in several sources.
  X3 time exit: intraday sources square off at session end; killzones/active session only.
  X4 invalidation-before-entry: if price closes back through CE (or through the gap), the setup is dead — no trade.
  X5 capital protection: if the first target hits without further displacement, protect the trade [TradeZella].

---

## PART 5 — MEASURED PERFORMANCE: WHAT ACTUAL TESTS SAY (17 sources)

Read this part as the honesty section. Some sources test a mechanical strategy; others measure whether gaps get touched or filled — those are NOT the same as a strategy win rate. The most detailed independent tests find little standalone edge; the impressive numbers come from heavily filtered or repeatedly-inspected samples, or measure gap behaviour rather than profit.

44. **MPM Markets — "Fair Value Gaps Work — Until You Try to Trade Them"** https://mpmmarkets.com/research/does-the-fair-value-gap-strategy-work
    - Also published as a paper: https://papers.ssrn.com/sol3/Delivery.cfm/7148099.pdf?abstractid=7148099&mirid=1
    - **[MEASURED]** ~40,000 FVGs across ES, NQ, GC, SI; 1-minute source data, Apr 2019–May 2026; 18 configurations tested.
    - A favorable midpoint/ATR setup showed ~**73% wins, PF 2.2-2.5 with 1-hour exit resolution**, but resolving the SAME trades on 1-minute data collapsed it to ~**50% wins, PF ~1.0**.
    - Across 18 configurations exactly ONE was positive (gold, 1-hour, 3R) at ~**$6 per trade over seven years** — "indistinguishable from zero".
    - Explicit look-ahead-bias discussion. Costs modeled, not live.

45. **Secuora — FVG Strategy Backtest (real data)** https://secuora.net/strategy/fvg-strategy
    - **[MEASURED]** BTC + ETH, 5-min, 12 months, **2,232 trades**; 50%-of-freshest-unfilled-FVG entry, 2R target.
    - **29.4% win rate, PF 0.43, net −97.4%**, max drawdown 97.5%. ETH: 1,078 trades, 31.6%, PF 0.50. BTC: 1,154 trades, 27.3%, PF 0.34.
    - 0.05% commission/side modeled; no spread/slippage. Unfiltered mechanical baseline.

46. **Backtrex — ICT FVG backtest on Nasdaq 100** https://backtrex.com/en/backtests/ict-fair-value-gap-nasdaq
    - **[MEASURED]** NAS100, 15-min entries, 1-hour FVG zone, 4-hour trend filter, 2016-2026: **852 trades, 27% win rate, PF 1.08, +37.7% total, +3.3% CAGR, −23.7% max DD** vs buy-and-hold +527.2%.
    - Note: 622 stop-outs + 229 targets = 851 ≠ the reported 852 (minor bookkeeping discrepancy in the source).

47. **TradingView — Tap'n'Slap optimized** https://www.tradingview.com/script/m0FwlCdM-Tap-n-Slap-TnS-optimized/
    - **[MEASURED]** 1-min MNQ/NQ, Dec 2025–Mar 2026: **166 trades, 41% wins, PF 1.32, +$16,049**; avg win $984 vs avg loss $519. Only ~3 months; not live.

48. **TradingView — SMC Pro BTC (OB + FVG)** https://www.tradingview.com/script/QMvHkvdQ-SMC-Pro-BTC-ICT-Order-Blocks-FVG-DOE/
    - **[MEASURED]** BTCUSDT 4H, 2021-2026 with OB + BOS/CHoCH + sweeps: aggressive **90 trades, 45.56% wins, PF 1.95**; selective **29 trades, 51.72%, PF 1.32** (author warns the 29-trade sample is tiny).

49. **TradingView — Strict 1-Trade/Day SMC + ORB** https://www.tradingview.com/script/AeYVHi9k-Strict-1-Trade-Day-SMC-ORB/
    - **[MEASURED, weak]** NQ "best result last 30 days": 59 trades, 67% wins, PF 3.1. No specified window or costs; the author himself recommends 2-3 years of testing.

50. **TradingView — EdgeSweep MNQ** https://www.tradingview.com/script/YKvJIY5W-EdgeSweep-MNQ/
    - **[MEASURED]** MNQ 5-min, five years, FVG as one condition inside a sweep/reclaim system: "Max Profit" **461 setups, 52.1% profitable, PF 1.33**; "Quality" **393 setups, 53.4%, PF 1.37**.
    - Author discloses the same 5-year period was examined repeatedly during development → the "final" slice is NOT untouched out-of-sample.

51. **Quant Trading Discoveries — FVG backtest EUR/USD 2022-2026** https://quanttradingdiscoveries.substack.com/p/fair-value-gap-backtest-results-eurusd
    - **[MEASURED, partial]** 1,247 raw setups; **341 passed a five-point filter → 66.5% wins, 2.3:1 R:R, +1.14R expectancy**. Unfiltered setups 41-55% wins by session/bias.
    - Full methodology behind a paywall; no PF, no cost model given.

52. **Offbeat Forex — Is ICT profitable? (AI backtest)** https://offbeatforex.com/is-ict-strategy-profitable/
    - **[MEASURED]** mechanical EUR/USD 15-min, Jul 2025-Jul 2026: **125 trades, 29.6% wins, PF 0.81, −$4,521 (−15.1R)**. Discretionary AI run (2 months): 47 trades, 40.4%, PF 1.99.
    - Trades tagged with FVG: **26 trades, 42.3% wins, +0.45R expectancy, 95% CI −0.24R to +1.21R** → the FVG component alone is not statistically distinguishable from zero.
    - No spread/slippage/commission modeled.

53. **GitHub — Macro Liquidity Sweep Backtester** https://github.com/sarahleesoffice/Macro_Liquidity_Sweep-_Backtester
    - **[MEASURED]** sweep → MSS → FVG entry, NQ proxy (QQQ 1-min scaled), 2022-2025, **409 trades, 50.4% wins, $259.72 expectancy**.
    - By time window: 8:30-9:10 ET **183 trades, 60.7%, PF 3.16**; 9:30-10:00 77 trades, 49.4%, PF 2.47; 10:00-11:00 **149 trades, 38.3%, PF 1.32**.
    - Proxy data, not real NQ bars; multi-condition setup, not FVG alone.

54. **TradingView — ICT Sessions & Liquidity Sweeps** https://www.tradingview.com/script/X2Y61umI-ICT-Sessions-Liquidity-Sweeps-Strategy/
    - **[MEASURED]** 15-min, ~10.5 months: MNQ 126 trades PF 2.01 (50.8%); NAS100 172 PF 1.48 (40.1%); XAUUSD 128 PF 1.46 (47.7%); NQ 53 PF 2.18 (58.5%). Claims 2-tick slippage + commission.
    - Protected source; later updates changed entry selection, so the posted results are author snapshots.

55. **FXNX — FVG fill rate (thousands of gaps)** https://fxnx.com/en/blog/fair-value-gap-fill-rate-measured-across-thousands-gaps
    - **[MEASURED, unverifiable]** claims 12,400 FVGs in major FX pairs: **74.6% edge tap, 61.2% reach 50% midpoint, 48.7% full closure**; mitigation within 20 candles: D1 82.4%, H4 76.1%, H1 68.3%, M15 59.7%, M1 44.2%.
    - Broker article; no sample allocation, costs, or independent verification. These are TOUCH/FILL rates, not strategy win rates.

56. **Reddit r/Trading — "I backtested Fair Value Gaps"** https://www.reddit.com/r/Trading/comments/1qmr3na/i_backtested_fair_value_gaps_heres_what_i_found/
    - **[CLAIM]** reports **85.44% win rate (176W/30L)**. No methodology, costs, or out-of-sample detail in the post.
    - Listed as a counter-example of the extreme claims circulating; treat as unverified.

57. **Tradeify — FVG trading and risk rules** https://tradeify.co/post/fair-value-gap-trading-futures-traders
    - Guidance: look beyond win rate — compare average win vs average loss, losing-streak depth, and drawdown when judging FVG results. (Methodology guidance, no test numbers.)

58. **ForexTester — Why price imbalance matters** https://forextester.com/blog/fair-value-gap/
    - Guide covering bullish/bearish identification, stop/target setting, and backtesting workflow. No measured results.

59. **TrendSpider — Fair Value Gap Trading Strategy** https://trendspider.com/learning-center/fair-value-gap-trading-strategy/
    - Explains FVG and inverse FVG (IFVG) mechanics and how scanners/indicators flag them. No performance numbers.

60. **Daily Price Action — FVGs (Only Guide You'll Need)** https://dailypriceaction.com/blog/fair-value-gap/
    - Three stated rules: (1) [implied] the gap must be valid per wick definition, **2) the FVG must trigger a BOS or CHoCH**, (3) use **premium vs discount** as a filter. No measured results.

### PART 5 — WHAT THE NUMBERS ACTUALLY SAY (summary)
- **Mechanical FVG entry, no filters: loses.** 29.4% wins / PF 0.43 over 2,232 trades (45); 29.6% wins / PF 0.81 over 125 trades (52); PF 1.08 but 27% wins and far below buy-and-hold (46).
- **Resolution honesty matters more than the entry.** ~73% wins / PF 2.2-2.5 at 1-hour exit resolution becomes ~50% / PF ~1.0 on 1-minute data for the SAME trades (44). Any backtest with coarse exit resolution is optimistic.
- **Positive results need several filters AND still have caveats**: PF 1.32-1.95 with OB/sweep/BOS/HTF/volatility filters (48, 50, 54), 66.5% wins after a 5-point filter but only 341 of 1,247 setups survived (51), 60.7% wins in the 8:30-9:10 ET window only (53).
- **The FVG component alone carries ~zero statistical edge in a controlled test** (52: +0.45R, 95% CI −0.24R to +1.21R).
- **Session matters a lot**: the same sweep+FVG system made 60.7% wins in 8:30-9:10 ET and 38.3% in 10:00-11:00 (53).
- **Gap "fill rate" claims (74.6% tap / 48.7% full fill; 55) are about gap behaviour, not about a strategy making money.**
- Widely-cited extreme win rates (80-90% [18], 85.44% [56]) have no reproducible sample, costs, or out-of-sample test.

---

## PART 6 — SYNTHESIS: THE RULEBOOK AND HOW THE LOGIC IS BUILT

### 6.1 — THE FVG RULEBOOK (everything the sources agree on, in one place)

**A. IDENTIFICATION**
1. 3 candles; bullish = c3.low > c1.high; bearish = c3.high < c1.low; zone = between those two wicks.
2. Middle candle must be displacement (wide range, closes near its extreme).
3. Midpoint = CE (50%): the most-watched level, "filled enough" in many models.
4. Use only COMPLETED candles — never a forming 3rd candle.

**B. QUALITY GATE — trade only if (defaults, not proven optima)**
5. gap ≥ 0.10-0.25 × ATR(14)
6. displacement body ≥ 0.70 × ATR and ≥ 60% of the candle range
7. relative volume ≥ 1.25× its 20-bar average
8. displacement closed beyond a recent swing (structure break / BOS / CHoCH)
9. aligned with higher-timeframe direction
10. for shorts: gap sits in PREMIUM (above the 50% equilibrium); for longs: in DISCOUNT
11. fresh (never touched) and a SINGLE clean gap — not one of several stacked gaps

**C. NO-TRADE / INVALIDATION (do not enter)**
12. gap already closed through under your rule (dead) or already reacted ("spent")
13. micro gap / no displacement / no sweep / no structure break
14. chop, sideways, or midday consolidation
15. against HTF direction
16. low volume behind the gap or a low-volume retest
17. price closes through CE against your direction before entry (setup dead)
18. no sensible stop beyond the far side of the gap
19. (context only, not absolute) inside the prior value area with no acceptance evidence

**D. ENTRY (choose and state which)**
20. E1 limit at the gap edge · E2 limit at 50% CE (most common default) · E3 50-100% retrace + confirmation (rejection/engulfing/micro-CHoCH) · E4 IFVG: close through, then enter on the return.

**E. EXIT**
21. Stop beyond the FAR side of the gap (optionally beyond the displacement swing/volume cluster).
22. Targets: next liquidity pool / prior-day high-low / initial balance / recent swing / gap-size projection; sources commonly insist on ≥ 1:2 R:R.
23. Intraday: square off at session close; trade only in the active session/killzone.
24. If the first target is reached without further displacement, protect the trade.

### 6.2 — HOW THE LOGIC IS BUILT (the method, step by step — nothing here is implemented)

This is the process used to turn 60 sources into a rule set. The same process is what should be applied before anything is coded:

1. **Collect from many sources, not one.** Each claim gets tagged MEASURED / CLAIM / CONVENTION / DEFAULT. A rule that only exists as a CLAIM never enters the core; it enters as an optional toggle.
2. **Separate the four decisions.** (a) what an FVG IS — definition; (b) WHICH FVG to prefer — quality; (c) WHEN NOT to trade — filters; (d) HOW to enter/exit — execution. Mixing these is why most published "FVG strategies" cannot be reproduced.
3. **Resolve the convention conflicts explicitly.** WICK-breach vs CLOSE-breach for invalidation; edge vs CE vs confirmation entry; gap-size threshold. Each must be a single stated value, chosen once, not drifting.
4. **Prefer thresholds with a published default over invented ones.** 0.10-0.25 ATR, 0.70-0.80 ATR body, 1.25× volume, 50% CE — these appear in tools, so they are reproducible starting points; none is proven optimal.
5. **Assume zero edge until tested.** The measured evidence says an unfiltered mechanical FVG entry loses (PF 0.43) and the FVG component alone is statistically ~zero (+0.45R, CI crossing zero). So the burden of proof is on the FILTERS, not on the gap.
6. **Test with honest resolution.** Coarse (1-hour) exits turned a PF 0.43-1.0 strategy into PF 2.2-2.5. Any test must resolve exits on the finest available data and must take the STOP first on ambiguous bars.
7. **Test per DAY, not just pooled.** A strategy that makes +47 bps on down days and −28 bps on up days has ~zero pooled edge; only per-day consistency (or an explicit regime gate) shows whether the rules actually work.
8. **Pre-register before looking.** Fix the rules and the acceptance test (win rate, expectancy, PF, per-day consistency) BEFORE running the backtest; anything chosen after seeing outcomes is a hypothesis, not a result.
9. **Report the losers too.** A rule that removes 40% of trades and turns a −28 bps day positive is valuable ONLY if it also keeps the winners — that trade-off must be measured, not assumed.
10. **Only then implement** — and implement the exact stated rule set, with the config as a toggle so a single rule can be switched off and measured alone.

### 6.3 — THE HONEST CAVEAT ON THIS FILE
Every source here is either a practitioner article, an indicator's documentation, or a self-reported backtest. The two most careful tests found the standalone edge to be zero-to-negative. Nothing in this file should be treated as a verified edge; it is the full evidence base to design and then TEST a rule set.

---

## APPENDIX A — FULL SOURCE INDEX (60 numbered entries; 56 distinct FVG URLs, all read)

1. LuxAlgo — Fair Value Gap · https://www.luxalgo.com/library/concept/fair-value-gap/ · concept reference
2. LuxAlgo Docs — Imbalance Concepts · https://docs.luxalgo.com/platform/algos/price-action-concepts/imbalances · indicator docs
3. Flux Charts — FVGs Explained · https://www.fluxcharts.com/articles/fair-value-gaps-fvg-explained · article
4. HowToTrade — Fair Value Gap · https://howtotrade.com/blog/fair-value-gap/ · article
5. FXOpen — FVGs vs Liquidity Voids · https://fxopen.com/blog/en/fair-value-gaps-vs-liquidity-voids-in-trading/ · article
6. TradingView (TehThomas) — FVGs A Complete Guide · https://www.tradingview.com/chart/BTCUSD/TwGf2kqg-Fair-Value-Gaps-FVGs-A-Complete-Guide/ · published chart
7. LuxAlgo — Inversion FVG · https://www.luxalgo.com/library/concept/inversion-fvg/ · concept reference
8. FXOpen — Inverse FVG (IFVG) · https://fxopen.com/blog/en/what-is-an-inverse-fair-value-gap-ifvg-concept-in-trading/ · article
9. LuxAlgo — Implied FVG · https://www.luxalgo.com/library/concept/implied-fvg/ · concept reference
10. LuxAlgo — Consequent Encroachment · https://www.luxalgo.com/library/concept/consequent-encroachment/ · concept reference
11. LuxAlgo — Volume Imbalance · https://www.luxalgo.com/library/concept/volume-imbalance/ · concept reference
12. TradingView — FVG Significant Displacement · https://www.tradingview.com/script/PsBN8tD2-Fair-Value-Gaps-Significant-Displacement/ · indicator script
13. TradingView — Equalhigh True FVG Scanner · https://www.tradingview.com/script/Y5IbwnEo-Equalhigh-True-FVG-Scanner/ · indicator script
14. Edgeful — FVG best practices (measured) · https://www.edgeful.com/blog/posts/fair-value-gap-best-practices-guide · study + article
15. NinjaTrader — Ultimate Guide to FVGs · https://ninjatrader.com/futures/blogs/fair-value-gaps/ · broker education
16. TradeZella — Josh's IFVG Model · https://www.tradezella.com/strategies/ifvg-trading-model · strategy writeup
17. Trader Dale — Trading FVGs the right way · https://www.trader-dale.com/how-to-use-fair-value-gaps-in-trading-a-complete-strategy-guide/ · strategy guide
18. Trader Dale — Volume Profile + FVG · https://www.trader-dale.com/how-to-trade-using-volume-profile-and-fair-value-gaps-a-complete-guide/ · strategy guide
19. HowToTrade — Inversion FVG · https://howtotrade.com/blog/inverse-fair-value-gap/ · article
20. Velotrade — Fair Value Gap · https://velotrade.com/blog/fair-value-gap · article
21. TradingRage — ICT FVGs Explained · https://tradingrage.com/learn/fair-value-gaps-explained · article
22. FXNX — FVG Entry Filter (HTF bias) · https://fxnx.com/en/blog/fvg-entry-filter-mechanical-rules-htf-bias · article
23. LiteFinance — FVG Trading Strategy · https://www.litefinance.org/blog/for-beginners/trading-strategies/fair-value-gap-trading-strategy/ · broker education
24. TradeForGood — Fair Value Gaps · https://tradeforgood.com.au/learn/fvg/ · broker education
25. Flux Charts — Inversion FVGs (IFVG) · https://www.fluxcharts.com/articles/inversion-fair-value-gaps-ifvg-explained · article
26. TradingStrategyGuides — ICT FVG · https://tradingstrategyguides.com/ict-fair-value-gap-fvg-definition-chart-examples-and-strategy/ · article
27. Tradervue — Fair Value Gaps · https://www.tradervue.com/blog/fair-value-gaps · article
28. Toodegrees — IFVG Indicator · https://www.toodegrees.trade/insights/ifvg-indicator-tradingview · article
29. Aron Groups — Value Area Trading (80% rule) · https://arongroups.co/forex-articles/value-area-trading/ · article
30. Edgeful — step-by-step FVG trade · https://www.edgeful.com/blog/posts/fair-value-gap-best-practices-guide · (same study, execution section)
31. TradeZella — IFVG execution · https://www.tradezella.com/strategies/ifvg-trading-model · (same writeup, execution section)
32. Backtrex — FVG strategy guide · https://backtrex.com/en/blog/fair-value-gap-trading-strategy · strategy guide
33. Trader Dale — FVG entry level · https://www.trader-dale.com/how-to-use-fair-value-gaps-in-trading-a-complete-strategy-guide/ · (same guide, entry section)
34. Trader Dale — Volume Profile combo · https://www.trader-dale.com/how-to-trade-using-volume-profile-and-fair-value-gaps-a-complete-guide/ · (same guide, entry rules)
35. LiteFinance — FVG order placement · https://www.litefinance.org/blog/for-beginners/trading-strategies/fair-value-gap-trading-strategy/ · (same page, execution)
36. FXNX — ICT 50% FVG sniper entry · https://fxnx.com/en/blog/ict-50-fvg-your-sniper-entry-blueprint · article
37. ATAS — FVG trading · https://atas.net/blog/fvg-trading-what-is-fair-value-gap-meaning-strategy/ · platform education
38. ATAS — Liquidity Sweep · https://atas.net/blog/what-is-liquidity-sweep-how-to-trade-it/ · platform education
39. TradingView — TraqPullback BOS+FVG · https://www.tradingview.com/script/pfZOJaXK-TraqPullback-BOS-FVG/ · indicator script
40. TradingView — Simple FVG (All Gaps) · https://www.tradingview.com/script/K1rKZeCG-Simple-FVG-All-Gaps/ · indicator script
41. TradingView — FVG Prime · https://www.tradingview.com/script/OW5M4xhU-FVG-Prime-Fair-Value-Gap-Prime/ · indicator script
42. TradingView — FVG & IFVG (TradingFinder) · https://www.tradingview.com/script/rnE7qIkI-FVG-IFVG-ICT-TradingFinder-Inversion-Fair-Value-Gap-Signal/ · indicator script
43. Flux Charts — CISD explained · https://www.fluxcharts.com/articles/change-in-state-of-delivery-cisd-explained-how-to-identify-and-trade-it · article
44. MPM Markets — Does the FVG strategy work? · https://mpmmarkets.com/research/does-the-fair-value-gap-strategy-work · independent study
44b. Same paper on SSRN · https://papers.ssrn.com/sol3/Delivery.cfm/7148099.pdf?abstractid=7148099&mirid=1 · paper PDF
45. Secuora — FVG backtest (2,232 trades) · https://secuora.net/strategy/fvg-strategy · platform backtest
46. Backtrex — ICT FVG backtest NAS100 · https://backtrex.com/en/backtests/ict-fair-value-gap-nasdaq · platform backtest
47. TradingView — Tap'n'Slap optimized · https://www.tradingview.com/script/m0FwlCdM-Tap-n-Slap-TnS-optimized/ · backtested script
48. TradingView — SMC Pro BTC (OB+FVG) · https://www.tradingview.com/script/QMvHkvdQ-SMC-Pro-BTC-ICT-Order-Blocks-FVG-DOE/ · backtested script
49. TradingView — Strict 1-Trade/Day SMC+ORB · https://www.tradingview.com/script/AeYVHi9k-Strict-1-Trade-Day-SMC-ORB/ · backtested script
50. TradingView — EdgeSweep MNQ · https://www.tradingview.com/script/YKvJIY5W-EdgeSweep-MNQ/ · backtested script
51. Quant Trading Discoveries — FVG EUR/USD backtest · https://quanttradingdiscoveries.substack.com/p/fair-value-gap-backtest-results-eurusd · study (partial)
52. Offbeat Forex — Is ICT profitable? · https://offbeatforex.com/is-ict-strategy-profitable/ · backtest
53. GitHub — Macro Liquidity Sweep Backtester · https://github.com/sarahleesoffice/Macro_Liquidity_Sweep-_Backtester · open-source backtest
54. TradingView — ICT Sessions & Liquidity Sweeps · https://www.tradingview.com/script/X2Y61umI-ICT-Sessions-Liquidity-Sweeps-Strategy/ · backtested script
55. FXNX — FVG fill rate study · https://fxnx.com/en/blog/fair-value-gap-fill-rate-measured-across-thousands-gaps · study (unverifiable)
56. Reddit r/Trading — FVG backtest post · https://www.reddit.com/r/Trading/comments/1qmr3na/i_backtested_fair_value_gaps_heres_what_i_found/ · community post (unverified)
57. Tradeify — FVG risk rules · https://tradeify.co/post/fair-value-gap-trading-futures-traders · education
58. ForexTester — FVG guide · https://forextester.com/blog/fair-value-gap/ · platform education
59. TrendSpider — FVG strategy · https://trendspider.com/learning-center/fair-value-gap-trading-strategy/ · platform education
60. Daily Price Action — FVG guide · https://dailypriceaction.com/blog/fair-value-gap/ · article

---

## APPENDIX B — RELATED RESEARCH: WHEN TO TRADE AT ALL (MARKET-REGIME EVIDENCE)

Collected in the same research effort; relevant because the rulebook above says "align with higher-timeframe direction" but no FVG source quantifies WHICH session/regime pays.

1. **Gao, Han, Li & Zhou (2018), Journal of Financial Economics** — the market's first half-hour return (from previous close) positively predicts the last half-hour return; stronger on high-volume/high-volatility days. https://ideas.repec.org/a/eee/jfinec/v129y2018i2p394-414.html · **[MEASURED, peer-reviewed]**, SPY/ETFs; no win rate or bps reported in the accessible record.
2. **Concretum — Conditional profitability of intraday shorts** — tested VIX as a filter on SPY short trades: regression beta p = 0.91 (no relationship); restricting shorts to high-VIX days did NOT improve compounded performance. Also reports that restricting shorts to SPY below its 100/150/200-day SMA sacrificed a substantial part of profitability. https://concretumgroup.com/conditional-profitability-of-intraday-shorts/ · **[MEASURED, practitioner]** — directly against "simple bear-regime filters help".
3. **Concretum — VWAP day-trading system** — a VWAP-directional strategy (long above / short below) with reported backtest returns for QQQ 2018-2023; it is a directional strategy, not a regime filter. https://concretumgroup.com/volume-weighted-average-price-vwap-the-holy-grail-for-day-trading-systems/ · **[MEASURED, practitioner]**.
4. **Patel (2015), Journal of Finance Issues — advance-decline ratio, Indian market** — lagged AD ratios found NOT effective at predicting future Indian stock returns. https://jfi-aof.org/index.php/jfi/article/view/2291 · **[MEASURED, no effect]**. Closest India-specific breadth evidence; does not test intraday VWAP breadth.
5. **RBI Working Paper 13/2022 — VIX as a forward-looking indicator for Indian equities** — VIX's forecasting role; not an intraday filter test. https://rbi.org.in/Scripts/PublicationsView.aspx?id=21337 · **[MEASURED, different question]**.
6. **Zarattini, Barbon & Aziz — Opening Range Breakout (ORB) across 7,000+ US stocks, 2016-2023** — top-20 "Stocks in Play" (relative opening volume filter): 1,600%+ cumulative net, Sharpe 2.81, alpha 36%. Portfolio returns, NOT a bearish-signal accuracy. https://concretumgroup.com/a-profitable-day-trading-strategy-for-the-u-s-equity-market/ · **[MEASURED]**.
7. **QuantConnect — ORB "Stocks in Play" replication** — Sharpe 2.396, beta −0.042 (2016 test). https://www.quantconnect.com/research/18444/opening-range-breakout-for-stocks-in-play/ · **[MEASURED]**.
8. **Holmberg, Lönnbark & Lundström — academic ORB paper** — statistically positive ORB returns; success rate above a fair-game benchmark; no exact hit rate in the record. https://ideas.repec.org/p/hhs/umnees/0845.html · **[MEASURED, abstract only]**.
9. **Pandey & Joshi — Internal Bar Strength (IBS) study, 10 years of country ETFs** — after IBS < 0.2 (close near the LOW), the next day was up 56.55% of the time; after IBS > 0.8 (close near the HIGH), up only 46.05%, i.e. DOWN 53.95%. Modest bearish tilt after a high close-location reading. Needs only prior-day OHLC (available at the open). https://arxiv.org/html/2306.12434v1 · **[MEASURED, working paper]**.
10. **Plastun et al. — price gaps, DJI/S&P/Nasdaq 1928-2018** — prices on gap days tended to continue in the gap's direction with a temporary momentum effect, contradicting the blanket "gaps fill" claim. https://ideas.repec.org/a/eee/ecofin/v52y2020ics1062940820300747.html · **[MEASURED]**.
11. **Avishay, Gil & Griskin (2024) — opening gaps and information adjustment** — negative gaps are larger than positive gaps; bad-news adjustment is quicker. https://ideas.repec.org/a/kap/compec/v63y2024i2d10.1007_s10614-023-10363-w.html · **[MEASURED]**.
12. **StockCharts — Narrow Range Day (NR7)** — contraction as a precursor to expansion; explicitly DIRECTIONALLY NEUTRAL, whipsaw risk above average; no measured win rate. https://chartschool.stockcharts.com/table-of-contents/trading-strategies-and-models/trading-strategies/narrow-range-day-nr7 · **[CONVENTION]**.

### APPENDIX B — WHAT THIS ADDS TO THE FVG RULEBOOK
- The documented directional filters are WEAK: high-VIX and long-SMA bear filters did NOT improve short performance (2); Indian breadth (AD ratio) showed no predictive power (4).
- The documented strength is in the OPENING HOUR: ORB on stocks with unusual opening volume (6, 7, 8) and the first-half-hour → last-half-hour momentum (1).
- Prior-day OHLC alone gives only a small tilt (IBS 53.95% bearish after a high close location, 9).
- Gaps tend to continue rather than fill (10, 11) — which is evidence FOR treating a fresh gap with the trend as more reliable than a gap-fade.

---

## FINAL NOTE
This file is deliberately complete rather than optimistic: it contains the negative results (PF 0.43 mechanical FVG; FVG-component confidence interval crossing zero; regime filters that failed) alongside the positive ones. Use PART 6.1 as the rulebook to review, PART 6.2 as the build process, and PART 5 as the reminder of what must be proven before any rule set is trusted.

_End of file. No code, engine, backtest or frontend change was made; this is research input only._
