---
name: swing-trading
description: Comprehensive institutional swing trading engine for NSE equities, covering 5 core setups (Breakout, Trend Follow, Pullback, Support Bounce, Accumulation), Zerodha/NSE delivery cost accounting (0.28% friction), 4-5 weekly calls calibration, universe screening, and Pine Script v6 generation.
---

# Institutional Swing Trading Skill (NSE Equities)

This skill equips the agent to design, backtest, calibrate, scan, and deploy quantitative swing trading systems on the National Stock Exchange of India (NSE).

## 1. Core Principles & Philosophy
- **Timeframe**: Daily bars (holding 5 to 25 trading sessions). Intraday wicks are ignored for entry; decisions require confirmed daily closes.
- **Universe**: Liquid NSE universe (`data/universe_filtered.json` covering 1,006 stocks across Nifty 500, Midcaps, and Smallcaps). Never restrict scans to Nifty 50 only.
- **Friction Model**: Always account for full Indian delivery costs (~0.28% round-trip: STT 0.1% buy + 0.1% sell, GST 18%, exchange turnover, stamp duty 0.015%, and 0.05% slippage).
- **Target Call Frequency**: Calibrate strategies strictly to 4 to 5 high-conviction calls per week (~200–250 trades/year). Avoid loose filters that trigger 15+ calls/week.

## 2. The 5 Trading Engines
1. **Engine 1: BREAKOUT (Fixed High)**
   - Base: 30-day consolidation high (strictly `high[1]`, excluding today).
   - Buy Pocket: `baseHigh * 1.005 <= Close <= baseHigh + 0.6 * ATR(14)` (no chasing extended spikes).
   - Volume: $\ge 1.5\times$ 20 SMA.
   - Market Gate: NIFTY > 50 EMA.
   - RS: 3-month return $\ge \text{NIFTY} + 10\%$.
2. **Engine 2: TREND FOLLOW (Alpha Driver)**
   - EMA ribbon: `20 > 50 > 200 EMA`.
   - Multi-timeframe: Weekly Close > Weekly 20 EMA and Weekly RSI > 50.
   - Pullback / Momentum: RSI between 55 and 75, rising 20 EMA.
3. **Engine 3: PULLBACK**
   - Stage 2 Trend + dip below 20 EMA with 2 consecutive days of drying volume.
   - Requires bullish candlestick reversal (Hammer / Bullish Engulfing).
4. **Engine 4: SUPPORT BOUNCE**
   - Structural support test with oversold RSI and volume confirmation.
5. **Engine 5: ACCUMULATION**
   - Tight base ($< 10\%$ range over 20 days) above rising 200 EMA.

## 3. Risk Management & Exits
- **Initial Stop Loss**: Structural swing low of past 3–5 bars (clamped between 1.5% and 5.0% cash risk).
- **Target 1**: $+8\%$ to $+10\%$ (Book 50% profit immediately).
- **Breakeven Rule**: Move Stop Loss to Entry $+0.2\%$ buffer once Target 1 is hit.
- **Trailing Runner**: Trail remaining 50% on daily close below 20 EMA.

## 4. Execution Tools in OpenAlgo
- Run live universe scanner: `python scripts/scan_full_universe_live.py`
- Run engine backtests: `python scripts/backtest_engine1_swing_breakout.py`
- Pine Script library: `strategies/`
