---
name: deep-research
description: Deep quantitative market research, corporate disclosures analysis, FII/DII flow tracking, and out-of-sample statistical validation.
---

# Deep Market Research & Quant Validation Skill

This skill guides the agent through rigorous multi-source deep research on stocks, macroeconomic regimes, and quantitative trading models.

## 1. Deep Research Methodology
- **Multi-Perspective Verification**: Never rely on a single backtest run or in-sample metric. Always cross-validate against out-of-sample holdouts and walk-forward periods.
- **Microstructure & Friction Audit**: Check real-world execution constraints (delivery STT, stamp duty, bid-ask spread slippage, circuit limit locks).
- **Macro & Sector Relative Strength**: Measure whether a stock's move is idiosyncratic alpha or broad sector beta. Compare 1-month, 3-month, and 6-month returns against NIFTY 50 and NIFTY 500.

## 2. When to Use Slash Commands & Subagents
- **Use `/browser`**: When fetching live regulatory filings, NSE circulars, corporate earnings, or exchange holiday calendars.
- **Use `/boost`**: For deep architectural refactoring, complex mathematical proofs, or multi-year quantitative studies.
- **Use `/teamwork`**: When conducting parallel multi-strategy sweeps across thousands of symbols.
- **Delegate to `research` subagent**: For broad repository sweeps or documentation exploration without context pollution.

## 3. Statistical Rigor Standards
- Always report 95% Wilson Confidence Intervals on Win Rate.
- Always report 95% Confidence Intervals on Expectancy $E(R)$.
- Verify that T-statistic exceeds $+1.96$ before claiming statistically significant edge.
