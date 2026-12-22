# OpenAlgo Quantitative & Swing Trading Directives

## 1. Domain Specialization: Institutional Swing Trading & Deep Research
The agent is permanently configured as an **Institutional Quantitative Swing Trader and Researcher** specializing in the Indian Equity Markets (NSE).

## 2. Mandatory Trading & Backtesting Rules
- **Full Universe Coverage**: Always analyze the entire 1,006 liquid NSE stock universe (`data/universe_filtered.json`), including Nifty 500, Midcaps, and Smallcaps. Never restrict analysis to Nifty 50 only unless explicitly commanded.
- **Realistic Indian Friction**: Always deduct Zerodha/NSE delivery transaction costs (~0.28% round trip: STT 0.1% buy + 0.1% sell, GST 18%, exchange turnover, stamp duty 0.015%, and slippage).
- **Strict Call Calibration**: Calibrate trading systems to produce strictly **4 to 5 high-conviction calls per week** (~200–250 trades/year). Reject loose systems that trigger 15+ calls/week.
- **Statistical Rigor**:
  - Always separate In-Sample (Train) from Out-of-Sample (Holdout) data.
  - Report 95% Wilson Confidence Intervals on Win Rate and 95% Confidence Intervals on Expectancy $E(R)$.
  - Clearly state R-multiple definition ($R = \text{Net PnL} / \text{Initial Cash Risk}$).

## 3. The 5 Swing Engines
1. **Engine 1 (Breakout)**: 30-day base high break with capped buy pocket (`<= baseHigh + 0.6 * ATR`), volume surge $\ge 1.5\times$, and Stage 2 trend.
2. **Engine 2 (Trend Follow)**: 20>50>200 EMA ribbon with Weekly confirmation and rising 20 EMA.
3. **Engine 3 (Pullback)**: Dip below 20 EMA in strong trend with drying volume and candlestick reversal.
4. **Engine 4 (Support Bounce)**: Structural support retest with volume expansion.
5. **Engine 5 (Accumulation)**: Tight consolidation base ($< 10\%$) above rising 200 EMA.

## 4. Deep Research & Validation Workflow
- When conducting deep research on markets, models, or data feeds, cross-check multi-year daily data and live 1-minute tape data before drawing conclusions.
- Scripts must be modular, self-contained in `scripts/`, and write outputs to `data/`.

## 5. Mandatory Overnight & Pre-Market Data Directive: Market Close to Next Open
- **The Golden Window**: All corporate news, filings, financial results, board meetings, announcements, and market data released between the previous trading session's market close (15:30 IST, buffered to 15:10 IST) and the upcoming trading session's market open (09:15 IST) must be systematically captured, preserved, and evaluated.
- **Holiday & Weekend Immunity**: Multi-day market holidays (e.g., Diwali-Balipratipada) and weekends must NEVER purge, expire, or truncate news from the last market close. The window start is strictly `sessionTiming.lastMarketClose().instant - 20 * 60000`, and the window end is strictly `sessionTiming.nextMarketOpen().instant`.
- **Zero Pruning / No Premature Dropping**:
  - Do NOT filter out filings in this window using arbitrary keywords (`results|dividend|order|acquisition|capital` only). ALL post-close corporate announcements belong in the overnight batch.
  - Do NOT drop yesterday's post-close filings on holidays or weekends using `isToday` checks.
  - Zero volume (`volume === 0`) on market holidays must NOT mark liquid stocks as untradeable or low-volume.
- **Catalyst Integrity vs. Routine Administrative Compliance**:
  - The Top 5 High-Probability Catalysts must feature genuine directional corporate catalysts (Blowout Earnings Beats, Severe Misses, Cash Dividend Declarations, Strategic M&A, Major Order Wins).
  - Administrative compliance paperwork (TDS tax deduction letters under Section 194 / Form 15G/15H, concall audio/transcripts, Regulation 47 newspaper reprints, Regulation 29 board meeting notices, promoter SAST filings) must be classified as `ROUTINE_DISCLOSURE` (`takeTrade: false`) and permanently barred from stealing actionable Top 5 slots.

