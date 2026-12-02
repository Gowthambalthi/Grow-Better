# Quantitative Trading System Specification & Research Protocol (SPEC.md)

> [!IMPORTANT]
> **Core Mandate**: This document defines the frozen rules, hypotheses, cost models, data boundaries, and validation acceptance criteria for finding a true edge on NSE equities. No rules or parameters defined here may be modified post-hoc after observing backtest results. An outcome of **"No Edge Found"** is an acceptable, valid, and honest result.

---

## 1. Governance & Protocol Rules

### 1.1 Data Splits & Quarantine
- **Research / In-Sample Set (Train)**: `2010-01-01` to `2021-12-31` (Used for initial strategy hypothesis testing).
- **Validation Set (Out-of-Sample)**: `2022-01-01` to `2024-12-31` (Used ONLY for checking finalists that pass all research gates).
- **Final Quarantine Test Set**: `2025-01-01` to `Present` (UNTOUCHED by automated code; evaluated once by the user).

### 1.2 Trial Budget & Logging
- **Maximum Trial Budget**: 300 backtest runs total across all hypothesis families.
- **Trial Log Requirement**: Every run (including failures, parameter tweaks, and variations) MUST be logged in `research/trial_log.csv` with:
  - `trial_id`, `timestamp`, `hypothesis_family`, `strategy_name`, `parameters_json`, `gross_sharpe`, `net_sharpe`, `max_drawdown`, `expectancy_per_trade_bps`, `win_rate`, `num_trades`, `status` (PASS/FAIL).

### 1.3 Execution & Lookahead Rules
- **Signal-to-Execution Lag**: Signals calculated on Day $T$ close are executed at **Day $T+1$ Open** (or $T+1$ VWAP proxy).
- **Circuit Filter**: Orders CANNOT fill on days where price hits upper or lower circuits ($0$ fill volume allowed).
- **Position Capacity**: Single position size capped at **$\le 1-2\%$ of 30-day Average Daily Volume (ADV)**. Max position weight in portfolio: **10-15% per stock**, **25-30% per sector**.
- **Gap Fill Model**: Stops and targets that gap beyond specified levels fill at **$T+1$ Open Price**, NOT the trigger price.

---

## 2. Institutional Cost Model Schema (`costs/costs.yaml`)

Every trade pays the full Indian statutory charges and liquidity slippage model:

```yaml
brokerage:
  type: "flat_or_percent"
  flat_inr: 20.0
  percent: 0.0005 # 0.05% cap

stt:
  delivery_buy: 0.001   # 0.1% on buy
  delivery_sell: 0.001  # 0.1% on sell
  intraday_sell: 0.00025 # 0.025% on sell

exchange_txn_charge: 0.0000345 # 0.00345% NSE
sebi_fee: 0.000001           # ₹10 per crore
stamp_duty_buy: 0.00015      # 0.015% buy side
gst_rate: 0.18               # 18% on (Brokerage + Txn Charges + SEBI Fee)
dp_charges_sell_inr: 15.93   # Per scrip per day on delivery sell

slippage_model:
  base_bps: 15.0 # 15 bps base slippage for liquid names
  market_impact_k: 0.5 # Impact coefficient k * (order_val / adv_val)
```

---

## 3. Initial Hypothesis List (Pre-Registered)

Only 5 core hypothesis families will be explored in hierarchical order:

### Hypothesis 1: Cross-Sectional Momentum with Trend Overlay (`H1_CS_MOM`)
- **Premise**: Stocks outperforming the market over 6–12 months continue outperforming over the next 1–3 months due to institutional under-reaction and persistent capital inflows, provided they trade above their 200-day moving average.
- **Universe**: NSE Top 500 stocks by 6-month median daily turnover (> ₹5–10 Crore).
- **Exact Parameters**: Rank by 12-month return skipping most recent month (Lookback: $252$ days, Skip: $21$ days). Hold Top Decile (Top 10%). Trend Filter: Close > 200 SMA.
- **Rebalance**: Monthly (21 trading days).
- **Kill Condition**: Dead if Net OOS Sharpe $< 0.8$ or Drawdown $> 30\%$.

### Hypothesis 2: Low-Volatility / Quality Tilt (`H2_LOW_VOL`)
- **Premise**: Low-historical-volatility stocks deliver higher risk-adjusted returns (Low-Volatility Anomaly) by protecting capital during market drawdowns.
- **Universe**: NSE Turnover > ₹5 Crore.
- **Exact Parameters**: Rank by 1-year (252-day) daily return volatility. Hold Lowest Volatility Quintile (Top 20%). Weighting: Inverse Volatility.
- **Rebalance**: Monthly.
- **Kill Condition**: Dead if Net OOS Sharpe $< 0.8$ or CAGR $< 10\%$.

### Hypothesis 3: Multi-Day Trend Following with ATR Trailing Stops (`H3_TREND_ATR`)
- **Premise**: Strong directional breakouts beyond multi-month Donchian/SMA channels trend for several weeks. ATR-based position sizing and trailing stops lock in profits while capping single-trade risk at 1% of portfolio equity.
- **Universe**: NSE Turnover > ₹10 Crore.
- **Exact Parameters**: Entry when Close > 100-day High. Stop Loss: $3.0 \times \text{ATR}(20)$. Position Sizing: Risk $1\%$ equity per trade.
- **Rebalance**: Daily evaluation, holding days to weeks.
- **Kill Condition**: Dead if Win Rate $< 35\%$ with Payoff Ratio $< 2.5 : 1$.

### Hypothesis 4: Mean-Reversion on Extended Liquid Names (`H4_MEAN_REV`)
- **Premise**: Short-term extreme sell-offs ($> 3\sigma$ below 20-day SMA or RSI(4) $< 15$) in strong structural uptrend stocks (above 200-day SMA) mean-revert back to the 20-day mean within 3–10 days.
- **Universe**: Top 200 NSE stocks by turnover.
- **Exact Parameters**: Entry when Close < 20-day SMA - $2.0 \times \text{StdDev}$ AND 200-day SMA is rising. Target: 20-day SMA. Stop: $1.5 \times \text{ATR}(14)$ below entry.
- **Kill Condition**: Dead if Expectancy per trade $< 25 \text{ bps}$ Net of costs.

### Hypothesis 5: Volatility Contraction Breakout (`H5_VCP_BREAKOUT`)
- **Premise**: Stocks undergoing multi-week volatility compression (VCP / Narrow Range NR7) followed by volume expansion break out into explosive multi-day trends.
- **Universe**: NSE Turnover > ₹5 Crore.
- **Exact Parameters**: 20-day Bollinger Band Width at 6-month low + Volume $\ge 2.5\times$ 20-bar avg on breakout candle.
- **Kill Condition**: Dead if parameter sensitivity $\pm 25\%$ collapses net returns.

---

## 4. Finalist Acceptance Criteria (Strict Out-of-Sample Gates)

A strategy is declared a **Finalist** ONLY if it passes ALL of the following 8 quantitative gates on research data (`2010-2021`) AND validation data (`2022-2024`) Net of Costs:

1. **Net Sharpe Ratio**: $> 0.80$ (Net of full cost & slippage).
2. **Maximum Drawdown**: $< 30.0\%$.
3. **Statistical Sample**: $\ge 100$ trades OR $\ge 10$ years of monthly rebalances.
4. **Parameter Robustness**: Performance degrades smoothly when parameters vary by $\pm 25\%$.
5. **Cost Stress Test**: Strategy remains net-profitable when slippage & transaction costs are **DOUBLED**.
6. **Subperiod Consistency**: Positive net returns in at least 3 of 4 distinct subperiods (2010–2013, 2014–2017, 2018–2020, 2021–2024).
7. **Permutation Test**: Beats $\ge 95\%$ of 1,000 randomized-signal Monte Carlo runs.
8. **Deflated Sharpe Ratio (DSR)**: $DSR > 0.95$ accounting for total trial count in `trial_log.csv`.

---

## 5. Repository Architecture

```
research/
  SPEC.md                     # Frozen specifications & hypotheses
  costs/costs.yaml            # Statutory fees & slippage configuration
  data/                       # Ingest, adjustment, point-in-time universe
  engine/                     # Vectorized backtest & fill simulator
  strategies/                 # Momentum, LowVol, Trend, MeanReversion
  validation/                 # Robustness, Monte Carlo, Cost Stress, OOS tests
  trial_log.csv               # Mandatory audit log of all runs
live/
  signals_job.py
  orders.py
  reconcile.py
```

---

## 6. Pre-Registration Addenda — frozen 2026-10-07, **before any run**

Added to close the gaps between this SPEC and the operating brief. Nothing here was chosen
after seeing a result; `trial_log.csv` still has **zero rows**, so every item below is
pre-registered. Where the two briefs disagree (the earlier draft used train 2010-2019 /
validation 2020-2023 / final 2024+), **the splits in §1.1 govern**: research 2010-2021,
validation 2022-2024, quarantine 2025+.

### 6.1 Regime overlay (`R_REGIME`) — an overlay, never a standalone hypothesis
- **Rule**: Nifty 500 (NIFTYBEES/`^CRSLDX` proxy acceptable if index history is thin) **below
  its 200-day SMA** → cut gross exposure. Two frozen states only: `HALF` (50% gross) and
  `CASH` (0% gross, liquid-fund proxy at 0% return).
- **Where**: applied to the frozen *default* configuration of H1, H2 and H3 — the standard-value
  configs declared in §3, **not** each family's best-performing variant. This avoids picking the
  overlay winner after seeing which base config it flattered.
- **Not** a 6th hypothesis family: it owns no independent edge claim and no separate kill
  condition. It is reported as overlay-on / overlay-off pairs.

### 6.2 Coarse grids only, and no rescues
- Lookbacks from the frozen coarse set `{63, 126, 252}` (plus `21` skip for momentum), never a
  fine sweep.
- **Any tweak to an idea after seeing its result is a NEW trial** and must be a new `trial_id`.
  An idea that fails its kill condition is dead; it is not re-tuned, re-scaled, or rescued with
  a "small" parameter change.

### 6.3 What counts against the 300-run budget
- **Counts as one trial each**: every distinct strategy configuration run on research data —
  including each ±25% robustness variant, each cost-stress re-run, each walk-forward window
  re-fit, and each validation-set run.
- **One entry, not 1,000**: a permutation/Monte-Carlo block of 1,000 randomized-signal runs is
  logged as a single `stage=permutation` entry with the run count in `notes`. It chooses no
  parameters, so it adds no selection degrees of freedom. *This convention is stated up front so
  it cannot be invented later; it is trivial to change before the first run.*
- **No extra trials**: subperiod (§4 gate 6) and exposure/turnover/MAE-MFE statistics are derived
  from the same run's trade ledger — they are not separate backtests.
- `trial_log.csv` carries an added `stage` column: `research | robustness | regime | cost_stress |
  walkforward | permutation | validation | final`.

### 6.4 Bug-first rule
If any daily-bar result shows **net Sharpe > 2.0**, treat it as a **lookahead or fill bug** until an
audit proves otherwise. Audit order: signal timestamp vs execution bar, universe known-at-date,
corporate-action adjustment, gap fills, cost application. Report the audit, not the Sharpe.

### 6.5 No frontend, no UI work
Nothing in `public/`, `python_app/` or any live page is touched for this project until a strategy
has passed all §4 gates. All work stays in the backend research tree. Live paper trading (§7 of the
brief) is out of scope until a finalist exists.

### 6.6 Required deliverable format
1. **Every idea tried**, with trial count and best/median net Sharpe **per family** — failures
   included, nothing hidden.
2. **Up to 3 finalists**: exact rules, frozen parameters, equity curve, net metrics, validation
   results.
3. **A plain verdict**: `edge found` or `no edge found`. "No edge found" is a valid, acceptable
   answer.
4. No claim that any strategy will be profitable going forward — only what the tests showed.

---

## 7. Known State & Blockers (recorded before work starts)

| Component | State |
|---|---|
| `research/SPEC.md`, `research/trial_log.csv` | present; log has 0 rows |
| `research/costs/costs.yaml` | present — full statutory model + liquidity slippage |
| `research/pybacktest/` | present, but it is the **1-minute intraday** harness (ported from `backtest/intradayStrategies.js`); it refuses any stage but `learning` |
| **Daily EOD price store, 2010-2021, adjusted, incl. delisted names** | **MISSING — Phase 1 has not been built** |
| Point-in-time universe (NSE bhavcopy, turnover > ₹5-10 Cr, no ASM/GSM) | **PARTIAL** — `research/shadow/pit_universe.py` builds a PIT-eligible set for the **1-minute OR1 corpus**; there is no daily-equity PIT universe with turnover/ASM/GSM screens |
| Daily-bar backtest engine (`research/engine/`) | **MISSING** — `pybacktest` is minute-bar and is not it |
| Validation suite (`research/validation/`) | **MISSING** |
| Post-close scheduler / integrity checks | **PRESENT but for a different job** — `research/pipeline/daily.py` + `research/shadow/daily_shadow.py` run the OR1 **intraday shadow** (fetches the session's 1m bars, requires ≥90% of its own PIT-eligible symbols through 15:00, appends one journal row). Reusable pieces: the trading calendar (`research/pipeline/trading_calendar.py`), holiday list, completeness gate. None of it is a daily EOD research store. |

**Blocker**: no idea in §3 can be tested honestly until §Phase 1 exists. A daily engine run on
minute-replay or on unadjusted survivor-only data would produce the exact fake winners this SPEC
exists to prevent.

**Also frozen from the prior research cycle**: the historical studies already completed in this
repo (OR1, EX1, SC batch/census/grid 1, HVE-1, LRD-1) stay untouched and are **not** re-read or
re-run. The 2026-09-24…2026-09-30 sessions stay sealed. Threshold tuning after a result is
overfitting, and the 300-run budget covers this project only.

---

## 8. The intraday / scalping contract — frozen 2026-10-07, before the first run

### 8.1 The bar: 75% NET win rate, on completed round trips only
- A **completed round trip** is one buy that has reached its target, its stop, or its session
  close. An open position has no result and is **excluded** from the denominator.
- **Net** means exactly this: take the round trip, subtract the full statutory cost model on
  **both legs** (`research/costs/cost_model.py`: brokerage, STT, exchange txn, SEBI fee, stamp
  duty, GST, DP on delivery sells) plus liquidity slippage, and only then ask whether it won.
- The bar for each of the three scalping and three intraday strategies is **≥ 75% of completed
  round trips finishing net-positive** (user's decision, 2026-10-07), with ≥100 completed trips.
- A strategy that only works at zero cost is dead by construction — the accounting cannot
  express a gross win as a net one.

### 8.2 Different timeframes get different logic
The same logic is not reused across timeframes, because the behaviour being traded is
investor mood at that horizon:
- **SCALPING (minutes)**: burst/flush behaviour — volume explosions, VWAP reclaims,
  volatility-compression fades. Hold ≤ 20 bars, stops a fraction of ATR(14).
- **INTRADAY (hours)**: participation/trend behaviour — opening-range expansion, VWAP trend
  rides on pullbacks, range expansion. Hold ≤ 120 bars, targets ≈ 2× the risk.
Parameters live frozen in `research/moodengine/logic.py`; each definition owns its own mood gate,
and the module asserts at import that no two families share a key, a gate, or a hold window.

### 8.3 Harness and accounting rules
- Signals are evaluated on the closed bar and filled at the **next** bar's open; stop/target
  levels that gap are filled at the open, not at the level (the shared `bracket_resolve`).
- Slippage is subtracted as a cost, never embedded in the fill — so gross and cost are separable
  and a negative result can be attributed to the right one.
- Sizing is a fixed ₹1,00,000 notional per trip so rupee costs are comparable across strategies;
  slippage impact uses the ADV given (`research/moodengine/accounting.py`).
- Every run is a trial: `trial_log.csv`, `stage=research`, with the sample size in `notes`.
- Parameters are frozen before the run. Any change after seeing a result is a **new** trial
  (6.2) — the six families in this batch are not rescued, re-scaled, or re-tuned.

### 8.4 First batch (2026-10-07) — result as measured, not as hoped
10 symbols from the 1-minute corpus, ₹1,00,000 notional, intraday cost model:

| strategy | completed trips | net win % | net ₹/trip | net bps |
|---|---|---|---|---|
| SC1 burst scalp | 9,041 | 2.50% | −425 | −42.47 |
| SC2 VWAP reclaim scalp | 34,054 | 0.56% | −427 | −42.73 |
| SC3 compression fade scalp | 652 | 5.21% | −394 | −39.38 |
| IN1 opening-range breakout | 22,117 | 2.73% | −428 | −42.81 |
| IN2 VWAP trend ride | 39,379 | 2.17% | −431 | −43.12 |
| IN3 range expansion | 14,881 | 4.87% | −432 | −43.16 |

Cost attribution (1 symbol, same rules): **costs ≈ 41.6 bps per round trip** against a gross
edge of −1.4 to **+5.4** bps (SC3 is the only positive one). The loss is not an accounting
artefact — the logics simply have no gross edge at this horizon to pay a 42 bps toll.

**Verdict for batch 1: no edge found.** SC3's positive gross is recorded as a lead, and testing
anything derived from it requires a NEW pre-registered hypothesis — not a tweak to SC3.

### 8.5 Known state of `trial_log.csv`
Rows 2–6 (H1_CS_MOM … H5_VCP_BREAKOUT) were written by a different writer with a **shorter,
mis-aligned column set** (14-column header). They were left exactly as found — not rewritten,
not deleted. They report net Sharpe −0.60, −0.76, −1.80, −1.38, −1.02 for the five daily
hypotheses (all FAIL). They need normalising into the documented schema with the writer's
consent before they can be counted reliably toward the 300-run budget.

**Amended 2026-10-08 after an integrity audit — the defect is larger than this section
stated.** A full scan of every row against the 14-column header finds **20 malformed
rows in two blocks, not 5 in one**:

| lines | trial_ids | counted in the original 8.5 |
|---|---|---|
| **2–6** | `1`…`5` | yes |
| **25–39** | `1`…`15` | **no — undocumented until now** |

Both blocks are the same earlier writer's daily-hypothesis batch (H1_CS_MOM and siblings),
so ids `1`–`5` appear **twice** — 5 duplicate trial_ids. That is material because §1.2
counts trials by `trial_id`, and a duplicated id double-counts a run in the 300-run budget.
As of this audit the log holds **62 data rows: 42 well-formed (14 cols), 20 malformed
(13 cols), 5 duplicated ids**. All 11 rows written in this research cycle (FEAT-, COST-,
DEFECT-, FRAME-) are 14 columns with unique ids and are unaffected. The legacy rows stay
exactly as found; only this record has been corrected, and the duplicate-id problem is now
declared rather than silent so nobody counts the budget from a raw row tally.

### 8.6 DATA-WINDOW AUDIT — batch 1 was run mostly on quarantine data (2026-10-07)

Found while building round 2, and it invalidates §8.4 as a research result:

| window | sessions present in `data/ohlcv_1m` |
|---|---|
| research (2010-2021) | **0** — the corpus begins 2024-06-05 |
| validation (2022-2024) | 143 (2024-06-05 .. 2024-12-31) |
| quarantine (2025-01-01 ..) | ~437 |

Batch 1 read each file whole, so ~75% of its bars were quarantine. The numbers in §8.4
were therefore computed on the wrong data and stand only as a record of what happened.

**The guard** — `research/moodengine/datawindow.py` — is now on every path into the
corpus: `authorized()` cuts at `DATA_CUTOFF = 2024-12-31` and never lets a later bar
reach a strategy, an indicator or a measurement. `engine.py` takes `--window`
(`authorized | discovery | heldout`) and records the window in every trial row.

**The compromise, stated plainly**: with no research-window 1-minute data at all, the
split has to sit *inside the validation window* — discovery = 2024-06-05..2024-09-30,
held-out = 2024-10-01..2024-12-31. That consumes the validation set, so **nothing
measured here is out-of-sample in the §1.1 sense**, and a pass would not be confirmation.
The real fix is a data task, not a strategy task: a 1-minute store covering 2022-2025,
quarantined from the day it is written. 2010-2021 1-minute bars do not exist for NSE,
so this contract can only ever be tested on 2022+ intraday data.

### 8.7 What a 75% NET bar requires — the arithmetic, before any measurement

With target `T` bps, stop `S` bps and round-trip cost `c` bps: a completed round trip wins
net twice over — the win-rate condition and the money condition:

    P(target first) = p
    net win  ⟺  p·(T − c) − (1 − p)·(S + c) > 0   ⟹   p > (S + c) / (S + T)      (money)
    75% of trips net-positive                        ⟹   p ≥ 0.75                 (the bar)

A driftless market supplies `p = S/(S+T)` — *exactly* the money break-even and nothing
toward `c`. The skill a strategy must have, in probability points, is therefore

    c / (S + T)      8.4 pts at 100/200 · 3.5 pts at 150/300 · 14 pts at 50/100 · 28 pts at 25/50

and it must then clear 0.75 in absolute terms. **Corollary the bar alone hides:** 75% is
not sufficient. A wide stop buys a high win rate and can still lose — measured below at
55.5% win rate and −50 bps per trip. Both conditions must hold.

### 8.8 The geometry of the bar, measured — `research/moodengine/excursion.py`

16 pre-registered gates (flow burst, flush revert, VWAP reclaim/spine, gap up/down,
new 60-bar high/low, opening-range reclaim, late strength/weakness, RSI dip, compression,
near-session-high, plus `ALL` as the unconditional control) × 3 hold windows (20, 120,
session) × 3 targets (50/100/150/200 bps) × 3 stop ratios (1, 2, 3) = **540 cells**, on the
60-symbol discovery split, 24,000 entries per gate. Mechanics are the harness's: entry at
the next bar's open, stop before target on the same bar, gapped levels filled at the open.
The fast scan is cross-checked against a literal transcription of `bracket_resolve`
(`--verify`: 400 outcomes, 0 mismatches).

| | with the frozen cost model (c = 41.56 bps) | with the toll switched off (c = 0) |
|---|---|---|
| best NET win rate of any condition in any cell | **63.1%** (VOL_BURST_UP, T=50/S=150, hold to close) | **65.9%** (FLUSH_REVERT, same cell) |
| cells clearing 75% net | **0 of 540** | **0 of 540** |
| cells with positive expectancy | **0 of 540** | 90 of 540 |
| unconditional baseline, T=50/S=150 | 54.2% net win | — |

**The decisive result is the right-hand column.** Even if trading were free, no gate in
this catalogue wins 75% of its round trips — so the barrier is a *missing signal*, not a
broker's fee. The cost toll is the second problem: it converts the few cells with a
positive gross expectancy (+0.3 to +0.9 bps) into −42 bps per trip.

The one real signal found: the flow burst (volume ≥ 3× its 20-bar average with a +0.4%
5-bar push) lifts the target-first probability by **+22.4 points** over its own baseline at
a 20-bar horizon (0.204 → 0.427) and +13.8 points at the session horizon. It is a genuine
continuation effect and still only reaches ~54% net win.

Where the 41.56 bps toll comes from (₹1,00,000, intraday, ₹50 Cr ADV): slippage model
**32.0 bps** (77%), brokerage 4.0, STT 2.5, exchange 0.69, stamp 1.55, SEBI 0.02, GST 0.85.
The *statutory* toll is 9.56 bps. The frozen model is the authority; the split is recorded
so that a future decision about execution style is made with the real numbers in view.

### 8.9 Round 2 — six new families, and their corrected readings

`logic.py` now carries SC4–SC6 and IN4–IN6, built only from gates with measured lift and
frozen at the geometry the study says is the best available (`T = 50 bps`, `S = 150 bps`;
a target below ~42 bps can never win net however often it is reached). The two timeframes
keep different LOGIC (`SC` = flow/structure inside the session, `IN` = session structure
held to the close); the risk geometry is shared, which is about levels, not logic.

Held-out window, 19 symbols with ≥60 admissible held-out sessions, ₹1,00,000/trip, net of
the full cost model (12 trials logged, `trial_log.csv` rows 12–23):

| family | trips | net win % | net bps/trip | vs 75% |
|---|---|---|---|---|
| SC1 burst scalp (round 1) | 2,226 | 3.9% | −43.21 | fail |
| SC2 VWAP reclaim scalp (round 1) | 6,618 | 1.5% | −43.05 | fail |
| SC3 compression fade (round 1) | 95 | 7.4% | −35.83 | fail |
| **SC4 flow burst** | 2,089 | **42.6%** | −45.46 | fail |
| **SC5 flush revert** | 1,915 | **35.0%** | −39.18 | fail |
| **SC6 VWAP spine reclaim** | 2,554 | **36.7%** | −46.65 | fail |
| IN1 opening-range breakout (round 1) | 4,335 | 5.4% | −42.32 | fail |
| IN2 VWAP trend ride (round 1) | 7,403 | 3.6% | −43.70 | fail |
| IN3 range expansion (round 1) | 2,759 | 8.0% | −44.79 | fail |
| **IN4 session range break** | 2,320 | **51.3%** | −49.72 | fail |
| **IN5 holding the high** | 1,379 | **55.5%** | −50.17 | fail |
| **IN6 failed-gap reclaim** | 752 | **51.7%** | −44.63 | fail |

The round-2 geometry moved the win rate from 1.5–8% to 35–56% — the contract is now being
measured rather than accidentally violated — and it is still 20 points short of 75%, with
every family losing 39–50 bps per trip because gross edge ≈ 0.

**Verdict for round 2: no edge found.** Neither batch has produced a strategy that reaches
the 75% NET bar, and §8.8 shows why: the ceiling of this signal family, with free trading,
is 65.9%.

### 8.10 What would have to be true (so the next attempt is not a repeat)

Not a rescue of SC4–IN6 — those are dead (6.2). The gates that could plausibly close a
20-point gap are the ones this catalogue does not have: **market-regime conditioning**
(trade only against a rising index, which no gate here uses), **cross-sectional /
index-relative strength** (rank the universe at time t and buy relative winners — a much
stronger intraday effect than single-name technicals), **event data**, and a genuine
**1-minute store covering 2022-2025** so the study is not run on the validation window.
Until one of those is built and frozen before its run, "no edge found" is the honest state.

### 8.11 ROUND 3 pre-registration — target = 1.00%, changed stop ladder (frozen BEFORE the run)

User's instruction, 2026-10-07: *"make target 1 per, stop loss change, use like that,
research, find, don't overfit."* Translated into a protocol before anything is run:

**Grid** (one coarse ladder, declared here, written into the output file by the tool itself)
- `target = 100 bps` fixed (1.00% of entry) — no target tuning of any kind.
- `stop ratio ∈ {0.5, 1.0, 1.5, 2.0, 3.0}` → stop = 50 / 100 / 150 / 200 / 300 bps.
- `hold ∈ {45, 120, session}` (scalp window, intraday window, run to the close).
- 15 cells × 16 gates = 240 cells, discovery split only.

**Anti-overfit rules (6.2 restated for this round)**
1. Selection happens **only** on the discovery split (2024-06-05..2024-09-30).
2. Gates already used by SC1–SC6 / IN1–IN6 are dead (6.2) and cannot be reused — round 3
   gets **new** gates, not round-2 gates with new levels.
3. **Selection rule, fixed now:** rank the candidate gates by their *average* target-first
   lift over their own unconditional baseline across all 15 cells (a property of the
   signal, not of one lucky geometry). Take the top 3 scalp-candidates and top 3
   intraday-candidates. For each chosen gate, the stop is the one cell with the highest
   net win rate (tie → the smaller stop). Frozen into `logic.py`, then **one** backtest
   per tier on the held-out split (2024-10-01..2024-12-31). Nothing is changed after
   that run; a held-out FAIL is a FAIL.
4. The whole 15-cell ladder is also reported on the held-out split, so a lucky pick on
   discovery cannot hide behind a single number.
5. The bar is unchanged: ≥75% of completed round trips net-positive, ≥100 trips, and the
   trip must actually make money (expectancy > 0) — a win rate bought with a wide stop
   that loses money does not count (§8.7).

### 8.11b ROUND 3 gate pool — six NEW gates, registered before they are ever measured

**Why the pool changed, declared openly (2026-10-07, after the discovery study of §8.11,
before any held-out run):** §8.11's rule "any gate not yet used is a candidate" assumed the
unused gates were untested. They are not — the excursion study just measured them, and the
pool it left is thin: average target-first lift over the 1% ladder was GAP_UP_HOLD +2.48,
LATE_STRENGTH +1.41, RSI_DIP_UP −0.65, NEW_LOW_60 −0.71, WEAK_TAPE −2.69,
LATE_WEAKNESS −11.23 points — against the +22 points the flow-burst gate scored. Three of
the six are anti-signals or controls written to prove a point, not candidate longs.
A gate that fails its test is dead like any other idea (6.2), so round 3 does not get them.

Round 3 therefore gets **six gates that have never been measured at all**, three per
timeframe, each assigned to its tier by DESIGN (flow/structure inside the session for the
scalp, session-and-multi-session structure for the intraday) so no tier is starved by an
ordering rule:

| gate | tier | mood |
|---|---|---|
| `OR_LOW_RECLAIM` | scalp | price dips below the first-15-min low and closes back above it — buying the reclaim of the opening-range floor |
| `VWAP_TIGHT_BURST` | scalp | volume ≥ 2× 20-bar average while price closes within 0.3 ATR of VWAP and above it — compressed participation, not a trend |
| `RSI_40_BOUNCE` | scalp | RSI(14) between 38 and 55 and rising, price above VWAP, close above the prior bar — a controlled pullback, not the SC5 flush |
| `PREV_DAY_HIGH_BREAK` | intraday | close above the **previous session's** high — multi-day structure, a different horizon from IN4's intra-session break |
| `OR_AGREE_TREND` | intraday | close above VWAP **and** above the first-15-min high **and** the day green — three-way agreement, held to the close |
| `GAP_UP_VWAP_HOLD` | intraday | session gaps ≥0.5% up and holds above VWAP — the held-gap counterpart of IN6's failed gap |

Everything else in §8.11 stands unchanged: same 1% target ladder (50/100/150/200/300 bps
stops), discovery-only selection, one stop per gate chosen by highest net win rate inside
its tier's hold window (tie → smaller stop), one backtest per tier on the held-out split,
all cells reported. These six gates were registered here **before** they were run.

### 8.12 ROUND 3 RESULT + THE BACKTEST AUDIT (2026-10-07)

**The audit first, because it was asked for directly** — *was the old backtest correct?*
`research/moodengine/audit_backtest.py` re-derives every answer with its own code and
compares it against what the harness stored:

| check | result |
|---|---|
| C1 reproducibility — same run twice | identical ledgers |
| C2 no lookahead — signal bar is exactly one bar before the fill, fill = that bar's open | 0 violations across all audited families |
| C3 session isolation | 0 violations |
| C4 **exit re-simulation** — a literal stop-before-target loop from the raw bars reproduces every exit price AND reason | 0 mismatches |
| C5 gross arithmetic | 0 mismatches |
| C6 cost/net reassembled from the frozen cost model | 0 mismatches |
| C7 win rate recounted from the ledger | identical to the reported figure |
| C8 one position at a time, cooldown respected | 0 violations |
| C9 **what the old (unguarded) runs read** | 1,739 sessions, of which **1,310 (75%) were quarantine** |
| C10 excursion fast scan vs literal resolver | 200 outcomes, 0 mismatches |
| C11 accounting suite | 27 checks, 0 failures |

**Verdict: the backtest's MECHANICS were correct — 216 checks, 0 failures** (re-run after
round 3, so the new families are audited too: SC7–SC9 and IN7–IN9 all pass C2–C8). Its
**data window was wrong** for anything before the guard (C9), which is why §8.6 exists.

**A second bug found while building round 3, in the study, not the backtest.** The
excursion study's opening-range high kept widening with every bar, so it already contained
the bar being tested — `close > OR-high` was therefore *impossible*, and two gates
(`OR15_HIGH_RECLAIM` and, briefly, `OR_AGREE_TREND`) silently never fired. A gate that can
never fire reads as "no signal", the worst way for a study to be wrong. Fixed (the range
now freezes at the session's 15th bar; the strategy code's own `_opening_range` was already
correct and needed no change). The whole original study was re-run on the fix:

| §8.8 claim | before fix | after fix |
|---|---|---|
| cells measured | 540 | **756** (22 gates × 36 cells) |
| best net win rate, real costs | 63.1% (VOL_BURST_UP, T=50/S=150) | **63.1% — unchanged** |
| cells clearing 75% | 0 | **0** |
| cells with positive expectancy | 0 | **0** |
| `OR15_HIGH_RECLAIM` | never fired (0 hits) | 36 cells, best 55.7% — below the ceiling |

The fix did not move the conclusion; it removed a silent hole in it.

**Round 3 — six new families at the requested geometry (target 1.00%, stop 1.00%)**
Gates registered in §8.11b *before* they were run; stops chosen on discovery only by
§8.11 rule 3 + rule 5 (all six landed on `S = 100 bps`, the wider of the two cells where
75% and positive expectancy can both still exist for a 100 bps target). Held-out backtest,
19 symbols with ≥60 admissible held-out sessions, ₹1,00,000/trip, full cost model:

| family | trips | net win % | net ₹/trip | net bps | vs 75% |
|---|---|---|---|---|---|
| SC7 opening-range floor reclaim | 1,962 | 24.9% | −475 | −47.53 | fail |
| SC8 tight-burst at VWAP | 990 | 25.2% | −421 | −42.07 | fail |
| SC9 RSI 40-55 pullback bounce | 3,797 | 25.8% | −439 | −43.94 | fail |
| IN7 previous-session high break | 1,461 | 39.6% | −473 | −47.31 | fail |
| IN8 range / VWAP / day agreement | 1,759 | 38.9% | −465 | −46.50 | fail |
| IN9 held gap above VWAP | 812 | 39.7% | −498 | −49.85 | fail |

Held-out matched discovery (20%→25% scalp, 35–37%→39–40% intraday), so the numbers are
not a discovery artefact. The intraday gates did carry real, measured lift — +4.7 points of
target-first probability for `OR_AGREE_TREND`, +3.5 for `PREV_DAY_HIGH_BREAK` — against the
**~39 points** a 1% target with a 1% stop needs to reach 75%. That gap, not the cost model,
is the binding constraint.

**Round 3 verdict: no edge found.** 0 of 18 families across three rounds reach the 75% NET
bar; 0 of 756 measured cells do either.

**Trial log state (counted, not assumed): 44 data rows** — 24 of them mine (round 1: 6,
round 2: 12, round 3: 6), all in the documented 14-column format; 20 written by the other
writer in the short 13-column format noted in §8.5, including a **duplicate block of ids
1–5** alongside H1b…H12. Left exactly as found — not rewritten, not deleted — and they
still need normalising with that writer's consent before they can be counted toward the
300-run budget.

### 8.13 DEEP STUDY pre-registration — three hypotheses, frozen BEFORE the run

Asked: *"still I don't see a better strategy — find the best one, research deeply."* Three
hypotheses, all registered here first, all measured on the discovery split only, all
carrying the frozen cost model unless explicitly labelled a diagnostic.

**A. Asymmetric geometry — the stop is what has been killing the win rate.**
Every cell measured so far used `S ≤ 3T`, and at those stops the losing tail is −(S+c),
which drags the win rate down. Hypothesis: moving the stop OUT of reach converts most
exits into *target-or-close*, which is where the 63.1% ceiling came from.
Grid: `target ∈ {45, 60} bps` (both just above the 41.56 bps toll, so a target hit is
worth +3.4 / +18.4 bps net) × `stop ∈ {200, 400, 800, 1600} bps` × `hold ∈ {45, 120, 0}`
= 24 cells. **A target of 45 bps is only 3.4 bps clear of the toll — if that cell wins on
win rate it is one slippage assumption away from losing, and it will be reported as such.**

**B. Market regime overlay — the one signal family never tested.**
There is no intraday index for this window (the NIFTY file starts 2025-07-18, past the
cutoff), so the market is built from the corpus itself: an equal-weighted, session-open-
normalised average of the discovery universe's closes at each minute — **only bars at or
before that minute**, so it cannot leak. Gate: the market proxy above its own session open.
Five overlays: `MKT_GREEN_ALL` (pure regime test — does the regime alone lift anything?),
`MKT_GREEN_BURST`, `MKT_GREEN_PREVHIGH`, `MKT_GREEN_AGREE`, `MKT_RED_FLUSH`.
This is the §6.1 regime overlay, moved onto intraday.

**C. Combination gates — two lifts stacked.**
`BURST_ABOVE_VWAP` (≥3× volume, +0.4% five-bar push, close > VWAP), `PREVHIGH_BURST`
(previous session high break on ≥1.5× volume), `AGREE_BURST` (range/VWAP/day agreement
on ≥1.5× volume).

**Rules:** gates registered here before they run; selection on discovery only; the whole
grid reported (nothing hidden); any winner must then survive ONE held-out backtest with
its parameters frozen. A `--cost-override 9.56` run is a labelled DIAGNOSTIC (statutory
charges only, no slippage) and is never used to claim a result under §8.1.

### 8.13D Universe selection — declared BEFORE running (2026-10-07)

Measured distribution of the median 1-minute ATR(14) over the discovery window (52
qualifying symbols): min 8.39, q25 11.87, **median 13.61**, q67 14.71, q75 15.57, max
21.38 bps of price. A 45 bps target is 3.2× the median symbol's *single-minute* range, so
whether `P(reach target within the session)` can clear 75% is largely a question of which
symbols are in the sample.

**Declared:** a second universe, `ATR(14) median >= 14.5 bps per minute` — a round number
just under the measured 67th percentile, i.e. the top third by per-minute volatility. The
threshold was chosen from the ATR distribution alone, **before any win rate was measured
on either universe**, and both universes will be reported side by side. This is a universe
definition, not a per-symbol parameter: no symbol is tuned, no threshold is searched.

### 8.13E Universe ladder + target floor — declared BEFORE any deep-study result

The first two runs (full universe, ATR ≥ 14.5 bps) were still running when this was
written. Declared now so it cannot be invented later:

- **Universe ladder, coarse, all reported:** `atr >= 0` (the whole discovery sample),
  `>= 14.5` bps (~top third), `>= 15.5` bps (~top quarter), `>= 16.8` bps (~top decile).
  The thresholds are the measured q67/q75/q90 of the ATR distribution from §8.13D — chosen
  from volatility alone, never from a win rate. Every run of the ladder is reported,
  including the ones that come out worse; no threshold is picked silently.
- **Target floor:** the smallest target that still beats the toll is 41.56 bps, so
  `target = 43 bps` is probed once alongside 45 and 60 (`+1.4`, `+3.4`, `+18.4` bps per
  hit). A target below the toll cannot win net at all and is not run.
- **What counts as found:** a cell with `net win rate >= 75%`, `>= 100` trips, on the
  discovery split, that then holds up in ONE frozen held-out backtest. Whether such a cell
  also makes money is reported **separately and never hidden** — §8.7 shows why a 45 bps
  target cannot satisfy the money condition at any stop, and a win rate that clears the bar
  at negative expectancy is not a profitable strategy.

### 8.13F Round-4 selection rule — declared BEFORE the ladder results arrive

Runs in hand at the time of writing: `t45_full` (best 69.5%) and `t45_vol` (best 73.4%);
`t60_full` (62.9%). The ladder runs at ≥15.5 and ≥16.8 bps and `t60_vol` were still
running. Declared now:

1. **Universe:** the **least restrictive** ATR threshold at which some candidate cell
   clears 75% — largest honest sample wins. If none clears, the best cell overall is
   reported as *the best found, below the bar*, with its threshold.
2. **Per gate:** the cell with the highest net win rate; cells within 0.2 points of each
   other tie-break on **better expectancy**, then on the **smaller stop** (a smaller stop
   means less tail loss per hit).
3. **Gates already used by SC1–SC9 / IN1–IN9 are dead (§6.2)** — round 4 may only use
   gates that have never been a strategy (e.g. `MKT_RED_FLUSH`, `MKT_GREEN_BURST`,
   `BURST_ABOVE_VWAP`, `MKT_GREEN_ALL`, `PREVHIGH_BURST`, `AGREE_BURST`).
4. **Tier split by design:** a cell may only enter the SCALP tier if its hold window is
   ≤ 60 bars, and the INTRADAY tier if it holds to the session close. A tier whose best
   cell is below the bar is reported as such — it is not padded with a weaker claim.
5. One frozen held-out backtest per tier afterwards; nothing is changed once held-out
   numbers exist.

### 8.14 The 1% target probe + ladder completion — declared BEFORE running (2026-10-07)

**Runs in hand at the time of writing:** the universe ladder at `target=45` produced its
first cells above the bar — at `atr >= 15.5` (q75 universe, 20 symbols, discovery),
`FLUSH_REVERT` reaches **76.1%** net (hold=session, T=45, S=1600, n=7955) and 75.7% at
S=400; `MKT_RED_FLUSH` reaches 74.6%. `atr >= 16.8` was still running. FLUSH_REVERT is
SC5's gate and therefore **dead as a new family (§6.2)** — the cell is reported as the
best found, but it cannot be entered as a round-4/5 strategy. No cell in any run to date
has positive net expectancy (best mean is −33 bps/trip).

**Why the target must change (the money condition, §8.7).** At the 75% bar,
`p·(T−c) − (1−p)·(S+c) > 0` requires `S < 3T − 4c` with the frozen cost `c = 41.56` bps:

| target T | max stop S that can pay at p=75% | net bps per win | verdict so far |
|---|---|---|---|
| 45 bps | **impossible** (3·45 − 4·41.56 < 0) | +3.44 | all cells negative |
| 60 bps | 13.8 bps (useless) | +18.44 | all cells negative |
| **100 bps (1%)** | **133.8 bps** | +58.44 | never probed |

So 1% is the **smallest target at which the 75% bar and the money condition can both be
satisfied with a stop wide enough to survive one minute of the median symbol's range.**
This matches the operator instruction "target 1%, change stop loss".

**Declared grid — run on the discovery split, every cell reported:**

- **Targets:** `100` bps (the probe). The already-declared `43` bps floor probe runs
  **once** at `atr >= 14.5`, stops at the absolute ladder 200/400/800/1600
  (ratios 4.651163 / 9.302326 / 18.604651 / 37.209302), holds 45,120,0 — owed from
  §8.13E and never run; it closes that promise.
- **Stops for T=100:** ratios `0.5, 1.0, 1.2, 2.0` → S = **50, 100, 120, 200** bps. The
  first three are the money-eligible stops (S ≤ 133.8); S=200 is included as a declared
  **money-impossible control** (its p·be is 0.805, so it can never be both ≥75% and
  profitable) — it stays in the table so the win-rate/expectancy tradeoff is visible in
  one place rather than argued after the fact.
- **Holds:** `45, 120, 0` — unchanged from the deep study.
- **Universes:** the already-declared ladder thresholds `14.5 / 15.5 / 16.8` (§8.13E),
  **all three reported**, no threshold picked silently. The T=60 target also completes
  the ladder at 15.5 and 16.8 (it ran only at 0 and 14.5).
- **What counts as found (unchanged):** net win rate ≥ 75%, ≥ 100 trips, discovery,
  then ONE frozen held-out backtest. For round 5, **gates used by SC1–SC12 / IN1–IN12
  are all dead (§6.2)**; a clearing cell on a dead gate is reported as *found but not
  enterable*, never silently promoted into a family.
- **No other parameter moves.** No new gates, no new thresholds, no stop tuning outside
  the ratios above. If nothing clears, the honest report is *no net-positive 75% strategy
  found within the declared grids*.

## §8.14 Round-4 results — the wall, measured

The §8.13 declared grids all finished (12 result files, `excursion_deep_*.json`), round 4
was backtested frozen, and the audit re-run. Reported in full, including the negatives.

### 8.14A Round 4 held-out backtest — FAIL

Frozen held-out (`--window heldout`, cutoff 2024-12-31, split 2024-09-30), 30 symbols,
`--min-atr-bps 15.5`, net of the full 41.56 bps round trip. Log: `.freebuff/round4_heldout.log`.

| family | trips | net win% | net ₹/trip | net bps |
|---|---|---|---|---|
| IN10_MKT_RED_FLUSH_INTRADAY | 1641 | 47.5% | −402 | −40.21 |
| IN11_MKT_GREEN_BURST_INTRADAY | 2115 | 55.5% | −420 | −42.03 |
| IN12_BURST_ABOVE_VWAP_INTRADAY | 2857 | 55.3% | −443 | −44.31 |
| SC10_AGREE_BURST_SCALP | 3817 | 41.9% | −405 | −40.53 |
| SC11_PREV_HIGH_BURST_SCALP | 3090 | 42.7% | −435 | −43.49 |
| SC12_MKT_GREEN_AGREE_SCALP | 3810 | 41.0% | −414 | −41.43 |

0 of 6 clear 75%. The discovery-sample advantage (69–73% on the deep gates) did **not**
survive held-out — it reproduced the round-3 pattern exactly: discovery win rates in this
feature space are not a generalising edge. Round 4 is closed as a failure; its gates are
now dead under §6.2 like every family before them.

### 8.14B The full grid, all universes, all targets — 0 cells make money

12 study files, 4,320 cells. Two counts decide everything:

- **cells with positive mean net bps: 0.** Best in the whole grid is
  **−25.70 bps/trip** (`t60_v168`, FLUSH_REVERT, T=60, S=1600, hold=0, win 73.2%).
- **cells with `net_win_rate > p_breakeven`: 0.** Best margin (win rate minus the
  break-even rate the same cell must beat) is **−0.203** — `t45_v168` FLUSH_REVERT,
  T=45, S=800, hold=0: win **79.3%**, but p·be **0.996**, so it is 20.3 points short.

**15 cells do clear the literal 75% bar** (`clears_75`, win ≥ 75% and n ≥ 100) — every one
is T=45, a wide stop (S 200–1600), hold = 0 (to the session close), on an ATR ≥ 15.5
universe, on FLUSH_REVERT / MKT_RED_FLUSH / MKT_GREEN_BURST. All have negative expectancy
(−28.6 to −49.3 bps). They are reported, not promoted: §8.13F/§6.2 require positive
expectancy too, and the win-rate bar alone is a mirage here. The mechanism is visible in
one cell: `t45_v168` FLUSH_REVERT S=800 hold=0 has p_target 0.792, p_stop **0.0011**, so
~20.7% of trades touch neither level and ride to the closing bell — and those cost about
**−307 bps** each, which is what eats the 79%.

### 8.14C The 1% target (§8.14 declared probe) — 0 cells, 27 points short

Three universes (14.5 / 15.5 / 16.8), stops 50/100/120/200, holds 45/120/0:

| universe | best win% | best cell | p·be | margin | net bps |
|---|---|---|---|---|---|
| atr ≥ 14.5 | 52.3% | MKT_GREEN_BURST, S=200, hold=0 | 0.805 | −0.282 | −45.73 |
| atr ≥ 15.5 | 53.2% | MKT_GREEN_BURST, S=200, hold=0 | 0.805 | −0.273 | −45.76 |
| atr ≥ 16.8 | 53.7% | FLUSH_REVERT, S=200, hold=0 | 0.805 | −0.268 | −34.45 |

`clears_75` cells at T=100: **0 of 1,080.** The tight stops the money condition asked for
(S=50 → p·be 0.610) do worse, not better: win rate collapses to 0.31–0.32 because a 50 bps
stop is inside one minute of range. Win rate climbs monotonically with the stop (0.31 → 0.44
→ 0.47 → 0.53) but p·be climbs faster (0.61 → 0.71 → 0.73 → 0.81); the two curves move in
the same direction and never meet. That is the wall, and it is not a tuning problem.

### 8.14D Why the grid cannot cross — two ceilings, both fatal

1. **T=45 is dead for any stop.** Minimum possible p·be is `c/T = 41.56/45 = 0.9235` (at
   S→0). No achievable barrier-hit rate of 92.4% exists in this feature space. Same for
   T=43 (0.967). T=60's floor is 0.693 — the only sub-45 target with any headroom.
2. **Wide stops lose by construction.** p·be = (S+c)/(S+T) → 1 as S grows, while the
   measured target-first rate asymptotes to ~0.75–0.79. The curves cross nowhere in
   T ∈ {43,45,60,100} × S ∈ {50…1600}. The best cell in 4,320 is 20 points from crossing.

The cost is the whole story: 41.56 bps round trip, **32.0 bps of it assumed slippage
(77%)**, against a target the operator asked to be 1% = 100 bps. Even a *zero* stop at
T=100 needs a 41.6% hit rate; at T=45 it needs 92.4%.

### 8.14E What was never tested (the only declared-free corner)

Stop coverage was not uniform and this is stated plainly rather than hidden:

- T=43/45/60 ran **only wide stops** (ratios 4.44 / 8.89 / 17.78 / 35.56 at T=45). The
  money-eligible tight-stops for those targets were never probed.
- T=100 ran **only tight stops** (ratios 0.5 / 1.0 / 1.2 / 2.0).
- **T ≥ 150 was never run at all.** RATIOS in `excursion.py` currently sits at
  `(1.0, 2.0, 3.0)`; the study runs passed explicit `--ratios`.

§8.14D says a larger T lowers the p·be floor (`c/T` = 0.277 at T=150, 0.208 at T=200). That
is the single unexamined region, so §8.15 declares it as the next and last probe.

### 8.14F Honest status

**No net-positive intraday or scalping strategy has been found.** 4,320 cells, 0 profitable,
0 with positive expectancy, best margin −0.203. Round 4's six new market-regime families
failed held-out. `final.html` still must not be built (SPEC §5). This is a legitimate
"no edge found" outcome under §6.2 — the honest deliverable is the wall's coordinates, not
a strategy. §8.15 is declared and run anyway, because T ≥ 150 is genuinely untested, not
because a crossing is expected.

## §8.15 The last uncovered corner: targets ≥ 150 bps

**Declared before running.** §8.14E leaves exactly one region unexamined: targets at or
above 150 bps. §8.14D gives the reason it is the only one worth one more run — the p·be
floor is `c/T`, so it falls with T:

| T | floor p·be (S→0) | p·be at S=T/2 | p·be at S=T |
|---|---|---|---|
| 100 | 0.416 | 0.610 (S=50) | 0.708 (S=100) |
| **150** | **0.277** | 0.544 (S=75) | 0.638 (S=150) |
| **200** | **0.208** | 0.472 (S=100) | 0.569 (S=200) |

**Declared grid — discovery split, every cell reported:**

- **Targets:** `150`, `200` bps.
- **Stops:** ratios `0.5, 1.0, 2.0` → T=150: S = 75, 150, 300; T=200: S = 100, 200, 400.
  Both ratio-0.5 cells sit under the money-eligible line for a 75% win rate.
- **Holds:** `45, 120, 0`.
- **Universes:** `14.5 / 15.5 / 16.8`, same symbol budgets as §8.13 (60 / 30 / 20 files
  passed, ATR filter applied), so the universes stay nested and comparable.
- **What counts as found:** unchanged — net win rate ≥ 75%, ≥ 100 trips, positive
  expectancy, discovery first, then ONE frozen held-out backtest.
- **Expectation, stated up front:** the tight-stop cells at T=100 already showed the win
  rate falling *below* p·be as the stop tightens (0.31 vs 0.610). Nothing about a larger
  target changes that mechanism; a larger T only lowers the line that must be beaten. This
  run closes the corner so the answer is exhaustive, not because a crossing is expected.
- **After §8.15:** the T ∈ {43…200} × S ∈ {30…1600} × hold ∈ {45,120,0} × ATR ≥ 0/14.5/15.5/16.8
  space is fully swept. If nothing crosses, the exhaustion is complete and the honest
  report is that the frozen cost model admits no 75% net-positive intraday family here.

## §8.16 §8.15 results and the exhaustion — the gates have no directional skill

### 8.16A §8.15 (T = 150 / 200) — 0 of 1,620

Three universes, no gate silently quiet (`gates_never_fired: []` everywhere). Result:
**0 cells with positive net bps, 0 `clears_75`, 540 rows per universe.**

| universe | best margin (win − p·be) | cell | win | p·be | net bps |
|---|---|---|---|---|---|
| atr ≥ 14.5 | −0.148 | GAP_DN_RECLAIM, T=200, S=100, hold=0 | 0.324 | 0.472 | −41.69 |
| atr ≥ 15.5 | −0.148 | MKT_GREEN_AGREE, T=200, S=100, hold=0 | 0.324 | 0.472 | −40.08 |
| atr ≥ 16.8 | −0.159 | GAP_DN_RECLAIM, T=200, S=100, hold=0 | 0.313 | 0.472 | −45.38 |

The corner is closed, and it closed for the reason §8.15 predicted: a bigger target lowers
the line (`p·be` = 0.472 at T=200/S=100) but the achieved hit rate falls with it (0.32).
The best margin in the whole T ≥ 150 grid (−0.148) is still 14.8 points short.

### 8.16B The decisive number: `skill_vs_theory_pts`

§8.14/§8.15 measure the strategy against its own cost. This measures it against **chance**:
the probability a *driftless random walk* touches +T before −S is exactly `S/(S+T)`
(the same "fair" figure the study already stores as `S/(S+T)` in `skill_vs_theory_pts`).
A gate is worth something only if it beats that.

**Across all 15 study files and 5,940 cells:**

- **0 cells have `skill_vs_theory_pts > 0`** — not one gate, at any target or stop, beats the
  coin-flip barrier probability.
- Best in the entire corpus: **−2.33 pts** (`MKT_GREEN_BURST`, T=100, S=50, hold=0,
  win 0.318 vs fair 0.333). The single most skilful configuration in 5,940 is already
  *worse* than random.
- **Median skill: −30.13 pts.** Typical gates are thirty points of accuracy worse than a
  driftless walk — the gates are anti-predictive, not merely uninformative.

That is the whole result. The 75% bar was never the binding constraint; the binding
constraint is that this feature space contains **no directional signal**, and the frozen
cost model charges 41.56 bps (77% of it assumed slippage) for the privilege of being wrong.

### 8.16C Exhaustion statement

The swept space, now complete:

- **gates:** 30 conditions (session, VWAP, volume-burst, opening-range, gap, prior-extreme,
  RSI, market-regime proxies, and their combinations)
- **targets:** 43, 45, 60, 100, 150, 200 bps
- **stops:** 30 → 1600 bps (ratios 0.5 → 37)
- **holds:** 45, 120, 0 (to session close)
- **universes:** all, ATR ≥ 14.5, ≥ 15.5, ≥ 16.8
- **splits:** discovery swept; 4 rounds of frozen held-out backtests all failed
  (round 3: 24.9–39.7%; round 4: 41.0–55.5%)

**5,940 cells. 0 positive net expectancy. 0 clearing 75% with positive expectancy.
0 beating chance.** Under SPEC §6.2 this is a valid "no edge found" result, and it is
declared as such: **there is no net-positive intraday or scalping strategy in this feature
space at this cost.** Further grid search inside this space is not research, it is
fishing. The only two levers that could change the answer are outside the space:

1. **Cost** — 32.0 bps of the 41.56 bps round trip is *assumed* slippage, never measured
   against real fills. This is 77% of the toll and the single largest unknown in the study.
2. **Features** — a signal family with actual forward information (order-flow imbalance,
   cross-asset lead-lag, event timing) rather than another permutation of the same
   price/volume geometry, all of which §8.16B now shows to be anti-predictive.

`final.html` remains not built (SPEC §5). No family is promoted.

## §8.17 Round 5 — new indicator families, tested at 1:1 (2026-10-08)

§8.16 named two levers outside the grid: **cost** and **features**. The user fixed
risk:reward at **1:1** and asked for new indicators, so the features lever is tested
here at that ratio.

Pre-registered 12 gates on five genuinely new indicator series — MACD histogram,
Bollinger z-score, ADX(14), volume z-score, and a signed close streak — none of them
a recombination of vwap / atr / rsi. Grid: targets 100 / 200 / 300 bps, ratio **1.0**
only, holds 20 / 120 / 0. Universe: 20 symbols, ATR ≥ 15.5 bps. Cost: 41.56 bps.

- **378 cells, 0 net-positive.**
- Best win rate 44.4% (`MKT_GREEN_BURST`, pre-existing). Best **new**-indicator cell
  42.9% (`STREAK_UP_PERSIST`).
- Best new-indicator **gross** edge +2.16 bps (`VOLZ_BREAK_HIGH`) against the 41.56 bps
  toll.
- Break-even p at T = S = 100 is **0.708**; the best signal reaches **0.444** — a
  **26.3 probability-point gap**.

One gate failed the never-fired check on the first run: `STREAK_DN_REVERT` tested
`streak[j] ≤ −3` **and** `c[j] > c[j−1]`, which is unsatisfiable (a 3-bar decline means
`c[j] < c[j−1]`). Fixed to test the turn bar and re-run clean — no gate never-fires
now.

**Verdict.** The features lever named in §8.16 is tested at 1:1 and closed. New
indicators lift the 1:1 win rate from ~40% to ~43%, against the 57–71% a 1:1 target
needs to clear the toll. This confirms §8.16: at this cost the binding constraint is
the **toll**, not the signal. Artifacts: `.freebuff/excursion_r5_1to1.json`; trial row
`FEAT-20261008T1142-0051`. No family is promoted; `final.html` research surface stays
unbuilt (SPEC §5).

## §8.18 Round 6 — order-flow delta and cross-sectional selection, at 1:1 (2026-10-08)

Two further feature spaces, neither of them a price/volume permutation, tested at
1:1 with the frozen cost model (41.56 bps). Contract: LONG only, entry at the next
bar's open, stop checked before target, holds to 60 bars or a 1:1 touch.

**A. Order-flow delta** (data/orderflow/replay-*.jsonl, `bar.delta` = buy-initiated
minus sell-initiated volume), 4 sessions, 1,143 symbols, n = 513,262 at baseline:

| signal | win% | need% (1:1, T=100) | gross bps |
|---|---|---|---|
| ALL baseline | 44.7 | 70.8 | −3.67 |
| DELTA_Z_UP | 44.9 | 70.8 | −3.61 |
| DELTA_Z_DN | 45.4 | 70.8 | −3.69 |
| CD_RISING | 45.7 | 70.8 | −2.58 |

Order-flow imbalance is indistinguishable from the baseline. No edge.

**B. Cross-sectional selection** (rank every symbol each minute; buy the decile),
2 sessions, n = 25,374 per leg, T=100:

| signal | win% | need% | gross bps |
|---|---|---|---|
| XS_TOP_MOMO (strongest decile) | 39.4 | 70.8 | −16.62 |
| XS_BOT_MOMO (weakest decile) | 41.9 | 70.8 | −11.59 |
| XS_TOP_DELTA | 38.3 | 70.8 | −16.28 |
| XS_BOT_DELTA | 39.1 | 70.8 | −15.24 |

Buying the strongest is WORSE than the average (short-horizon reversal, not
momentum); the weakest is also negative. No edge.

**Verdict.** Three distinct feature spaces — time-series price/volume (§8.16/§8.17),
order-flow delta, and cross-sectional selection — all sit at gross edge ≈ 0 or below
against a 41.56 bps toll that needs a 70.8% win rate at a 100 bps 1:1 target. The
binding constraint is the **toll**, not the signal family. Artifacts:
`.freebuff/of_delta_test.py`, `.freebuff/xs_test.py`. No family promoted; `final.html`
research surface stays unbuilt (SPEC §5).

## §8.19 Round 7 — order-book queue imbalance, at 1:1, on the last three sessions (2026-10-08)

The last untested feature: ORDER-BOOK DEPTH (resting quantity at the best bid vs best
ask, from the raw tick stream `bidq`/`askq`), not trade-flow delta. Imbalance
`(bidq − askq) / (bidq + askq)`; LONG only, entry at the next minute's price, 1:1,
stop first on the same minute, net = gross − 41.56 bps.

Tested on the last three sessions — **today (10-08), yesterday (10-07) and the day
before (10-06)** — from `data/orderflow/ticks-2026-10-0{6,7,8}.jsonl`:

| signal | win% (T=100) | need% | gross bps |
|---|---|---|---|
| ALL baseline | 48.0 | 70.8 | +0.95 |
| OBI_BID_HEAVY (bid queue > ask) | 47.9 | 70.8 | +0.76 |
| OBI_ASK_HEAVY | 48.8 | 70.8 | +1.76 |

n = 259,462. Bid-heavy depth is **no better than the baseline** (47.9% vs 48.0%),
i.e. order-book imbalance carries no 1:1 edge either.

**Verdict — four feature spaces, all at gross edge ≈ 0–4 bps against a 41.56 bps
toll:** time-series price/volume (§8.16/§8.17), order-flow delta, cross-sectional
selection (§8.18), and order-book depth (§8.19). None reaches the ~70.8% win rate a
1:1 target needs to clear the toll. The binding constraint is the **toll**, not the
signal family. Artifact: `.freebuff/obi_test.py`; trial row `FEAT-20261008T1240-0053`.

### §8.19a — per-day detail, and why "today" is empty

Same OBI test, split by session:

| session | best signal | win% (T=100) | gross bps | net bps |
|---|---|---|---|---|
| 10-06 (day before) | OBI_ASK_HEAVY | 56.7 | +10.76 | −30.80 |
| 10-07 (yesterday) | OBI_ASK_HEAVY | 45.1 | −2.34 | −43.90 |
| 10-08 (today) | — | — | — | — (no usable sample) |

10-06 was an up session (55.8% baseline) and 10-07 a down session (44.5%) — the
"edge" simply tracks the day's drift. **Every signal is net-negative on every day.**
Today (10-08) yielded no result: its tick file is only 13.8 MB against 417 MB / 1.05 GB
for the prior two days, so no signal reached the 45-minute sample floor. Today is not
yet evaluable.

Next-best overall is `OBI_ASK_HEAVY` at T=300: gross +4.11 bps, **net −37.45 bps** —
not good, so nothing is promoted to the frontend.

## §8.20 Round 8 — FVG / liquidity sweep / Fibonacci / order flow, at 1:1, last three sessions (2026-10-08)

The four most-cited price-action setups, built as LONG entries on 1-minute OHLC
reconstructed from the tick stream, 1:1, stop first, net − 41.56 bps. Sessions
10-06 and 10-07 (10-08's tick capture is too thin — 13.8 MB, 0 symbols reached the
60-bar floor, so today is not evaluable).

| signal | n | win% (T=100) | need% | gross bps | net bps |
|---|---|---|---|---|---|
| ALL baseline | 261,446 | 48.0 | 70.8 | +1.03 | −40.53 |
| FVG_BREAK (3-bar imbalance) | 31,126 | 47.3 | 70.8 | +0.25 | −41.31 |
| FVG_RETEST | 9,484 | 46.9 | 70.8 | −0.17 | −41.73 |
| LIQ_SWEEP (stop-run reclaim) | 8,064 | 48.4 | 70.8 | +1.18 | −40.38 |
| FIB_61 (50–75% retracement) | 27,039 | 48.1 | 70.8 | +0.59 | −40.97 |

Every family is **statistically indistinguishable from the baseline** (46.9–48.4% vs
48.0%) and net-negative. On the up session (10-06) all show positive gross; on the
down session (10-07) all show negative gross — they track drift, not skill.

**Verdict.** Five feature spaces now tested at 1:1 and all closed: price/volume
(§8.16–§8.17), order-flow delta, cross-sectional (§8.18), order-book depth (§8.19),
and FVG / liquidity-sweep / Fibonacci (§8.20). None reaches the ~70.8% win rate the
41.56 bps toll demands. **Nothing is promoted; the frontend is not updated.** The
loop terminates with no winner. Artifact: `.freebuff/smc_test.py`; trial row
`FEAT-20261008T1320-0054`.

## §8.21 Round 9 — the target sweep, the cost frontier, and the best cell run SESSION BY SESSION (2026-10-08)

The user asked for the loop to continue until something is net-positive, then be
tested on the past three sessions and today. This round runs the loop three ways:
a wider 1:1 target sweep, an exhaustive re-read of every cell already on disk, and
a per-session test of the single best cell the corpus contains. Result: **still
zero.** The new number below is the most decisive one in the study.

### 8.21A Wider 1:1 sweep — targets 100 / 300 / 500 bps, all sessions

Every prior 1:1 test used T = 100/200/300. Larger 1:1 targets lower the break-even
win rate (`0.5 + c/2T`), so the sweep is extended to 500 bps. Same four setups as
§8.20 (FVG_BREAK, FVG_RETEST, LIQ_SWEEP, FIB_61) plus a 2-of-4 confluence gate,
on ticks-2026-10-06 and ticks-2026-10-07 (n = 261,446):

| signal | T | win% | need% | gross bps | **net bps** |
|---|---|---|---|---|---|
| ALL baseline | 500 | 47.9 | 54.2 | +3.25 | **−38.31** |
| CONFLUENCE2 | 500 | 47.8 | 54.2 | +2.96 | −38.60 |
| FVG_BREAK | 500 | 47.0 | 54.2 | +2.73 | −38.83 |
| LIQ_SWEEP | 500 | 48.4 | 54.2 | +2.66 | −38.90 |
| FIB_61 | 500 | 48.1 | 54.2 | +2.39 | −39.17 |
| FVG_RETEST | 500 | 46.6 | 54.2 | +2.17 | −39.39 |

Raising the target from 100 to 500 bps moves the required win rate from 70.8% to
54.2% and the achieved rate from ~47.3% to ~47.9% — the requirement falls by 16.6
points, the signal rises by 0.6. **The two curves still never meet.** Best net in
the sweep is −38.31 bps. Nothing is promoted.

### 8.21B THE COST FRONTIER — all 8,367 cells already on disk, re-read

Every study file stores both `mean_net_bps` and `mean_gross_bps`, so the break-even
cost of every cell is already known: it is exactly `mean_gross_bps`. Re-reading all
20 excursion files (8,367 cells, no new data and no re-fitting):

- **934 cells have POSITIVE gross expectancy** (they beat the market before the toll).
- **28 of those remain net-positive at the STATUTORY cost of 9.56 bps** (brokerage,
  STT, exchange, stamp, SEBI, GST — i.e. **zero slippage**, an execution quality the
  project has never measured and cannot assume).
- **0 of the 934 beat chance.** Every gross-positive cell has
  `skill_vs_theory_pts < 0` — the probability a *driftless random walk* touches +T
  before −S is `S/(S+T)`, and not one of the 934 reaches it. Median skill of the
  gross-positive set is ~−25 points.

The gross-positive cells are not spread across the grid: they are **all** wide-stop,
ride-to-close dip-buys — FLUSH_REVERT and MKT_RED_FLUSH at S = 400–1600 bps with
hold = close. Best gross in the entire corpus is **+15.86 bps** (FLUSH_REVERT,
T = 60, S = 1600, hold = close, n = 4,355, win 72.9%, skill **−23.48 pts**).

That combination — positive gross, wide stop, ride to close, skill far below chance
— is the signature of **long-only drift capture**, not an edge. §8.21C tests it.

### 8.21C The best cell in 8,367, run SESSION BY SESSION — the decisive result

The pooled study average is not the question. The question is whether the cell makes
money **every session** or only on up sessions. `.freebuff/session_sweep.py` re-runs
the identical harness (same cost model, same ATR ≥ 16.8 universe, same entry at the
next bar's open, stop-first, ride to close) but keeps the counters **per session**,
154 sessions with n ≥ 20.

**FLUSH_REVERT, T = 60 bps, S = 1600 bps, hold to close — the best of 8,367 cells:**

| | value |
|---|---|
| sessions scored (n ≥ 20) | **154** |
| **sessions with POSITIVE net** | **38 of 154 (24.7%)** |
| **mean net per session** | **−30.35 bps** |
| corr(per-session net, session return) | **+0.458** |
| pooled gross (14-session slice shown) | +10.41 bps |
| pooled net | **−31.15 bps** |

Session detail, the last 14 (net bps follows the session's own return):

| session | n | win% | gross bps | **net bps** | mkt ret% |
|---|---|---|---|---|---|
| 2024-12-11 | 40 | 65.0 | +10.99 | −30.57 | +2.018 |
| 2024-12-12 | 94 | 86.2 | +38.80 | −2.76 | −1.080 |
| 2024-12-13 | 50 | 88.0 | +45.18 | **+3.63** | −0.039 |
| 2024-12-16 | 89 | 55.1 | +16.25 | −25.31 | −0.157 |
| 2024-12-17 | 42 | 47.6 | −3.21 | −44.76 | −0.503 |
| 2024-12-18 | 89 | 61.8 | +15.78 | −25.78 | −1.618 |
| 2024-12-19 | 27 | 74.1 | +33.83 | −7.73 | +2.095 |
| 2024-12-20 | 338 | 36.1 | −21.24 | −62.80 | −3.162 |
| 2024-12-23 | 221 | 26.2 | +9.15 | −32.41 | −2.606 |
| 2024-12-24 | 36 | 47.2 | +8.69 | −32.87 | −0.089 |
| 2024-12-26 | 73 | 86.3 | +44.91 | **+3.35** | −0.786 |
| 2024-12-27 | 107 | 73.8 | +31.27 | −10.28 | −0.715 |
| 2024-12-30 | 57 | 75.4 | +19.59 | −21.96 | −1.095 |
| 2024-12-31 | 22 | 36.4 | +22.84 | −18.72 | +1.192 |

**The gross is real and the net is not.** The cell collects +10 to +45 bps of gross
on most sessions — it genuinely buys flushes and rides the rebound — and then pays
**41.56 bps** for the privilege. The toll is 2.5-4x the entire gross edge. Only 3 of
these 14 sessions net positive, and all three are the sessions with the smallest
round-trip counts.

**Verdict:** the best cell in 8,367 configurations is net-negative on 116 of 154
sessions, averages **−30.35 bps per session**, and its per-session net correlates
+0.458 with the session's own drift. It is drift capture paying a 41.56 bps toll,
not a strategy. **Nothing is promoted. §5 stands: `final.html`'s research surface
stays unbuilt.**

### 8.21D The past three sessions and today, as asked

| session | evaluable? | best signal | win% | gross bps | **net bps** |
|---|---|---|---|---|---|
| 2026-10-06 (2 days ago) | yes | FVG_RETEST @ T=500 | 55.4 | +11.80 | **−29.76** |
| 2026-10-07 (yesterday) | yes | ALL @ T=500 | 44.5 | −0.55 | **−42.11** |
| 2026-10-08 (**today**) | **no** | — | — | — | **not evaluable** |

10-06 was an up session (baseline 55.8%) and 10-07 a down one (44.5%): every signal
is positive gross on the up day and negative on the down day, which is §8.21C's
drift mechanism reproduced on the live tape. **Every signal is net-negative on every
day that can be scored.**

Today (2026-10-08) still cannot be scored. Its tick capture grew from 13.8 MB to
**112 MB** by 13:23 IST but remains truncated and sparse: 553 symbols were read and
**none** reached the 60-bar session floor, against 581 and 554 symbols reaching it on
10-06 and 10-07. A capture that ends mid-session at 4-5x less depth than its
neighbours cannot produce a verdict, and scoring a partial session would be a
look-ahead artefact, not a result.

### 8.21E Loop status — exhausted, with the strongest number in the study

Nine rounds, five feature spaces, 8,367 measured cells, and now a per-session test
of the best of them. The loop is closed:

- **1:1 at any target 100→500 bps:** no family, best net −38.31 bps (§8.21A).
- **Every cell on disk:** 0 of 8,367 net-positive at the frozen cost; 0 of the 934
  gross-positive cells beat chance (§8.21B).
- **The best cell, session by session:** −30.35 bps/session, positive on 24.7% of
  sessions (§8.21C).

The binding constraint is not the signal family and not the target size. It is the
**41.56 bps round trip, 32.0 bps of which (77%) is assumed slippage that has never
been measured against a real fill**. §8.16C named cost and features as the only two
levers outside the swept space; the features lever is now tested across five spaces
(§8.17-§8.20) and closed, and the cost lever is the last one standing.

**CORRECTION (2026-10-08).** The sentence that stood here previously referred to a
"declared `market-context` replay (§1)". **No such deliverable was ever declared** —
§1 contains no replay, and that phrase was invented in this section rather than read
out of the SPEC. It is withdrawn. The cost lever was instead measured directly from
the recorded tick tape in §8.22, which is the measurement this section was actually
asking for.

Artifacts: `.freebuff/session_sweep.py`, `.freebuff/session_sweep.json`,
`.freebuff/smc_test.py`; trial rows `FEAT-20261008T1512-0055` and
`FEAT-20261008T1512-0056`. No family promoted; `final.html` research surface unbuilt.

## §8.22 Round 10 — the cost model measured against the recorded tape (2026-10-08)

§8.16C named **cost** and **features** as the only two levers outside the swept
space. §8.17-§8.21 closed the features lever. This round closes the cost lever by
measuring it. Artifact: `research/market_context/spread_audit.py`, output
`research/market_context/spread_audit.json`. Runs on the recorded tick tapes
(10-06: 3.37M records / 574 symbols quoted, 10-07: 8.29M / 552, 10-08: 1.23M / 549).

### 8.22A The toll, decomposed exactly

Pricing one round trip through `research/costs/cost_model.py` (entry == exit, so the
number is pure cost) at Rs 1,00,000 notional and the model's own Rs 50 Cr ADV:

| leg | slippage | statutory | total |
|---|---|---|---|
| BUY | 16.00 | 4.2789 | 20.2789 |
| SELL | 16.00 | 5.2789 | 21.2789 |
| **round trip** | **32.00** | **9.5578** | **41.5578** |

`16.00 = base_bps 15.0 + market_impact_k 0.5 x (100000/50Cr) x 1e4 = 1.0`.
**So 30.00 of the 41.5578 bps — 72% of the entire toll — is the flat
`slippage_model.base_bps: 15.0` constant**, a number typed into `costs.yaml` with no
measurement behind it. That is what this round measures.

### 8.22B A data defect that had to be resolved first: the `bid`/`ask` labels are INVERTED

`strategies/orderflow/tickCapture.js` stores `bestBids[0].price` as `bid` and `bestAsks[0].price`
as `ask`, which is faithful to what `angelone/marketFeed.js:_parseBest5` produced. But
on the tape a quote comes out **crossed (`bid > ask`) for 98.6-100% of in-session
observations**, which no real market produces:

Orientation shares below are from the full-file audit run (§8.22C); the two gap medians
come from a 1.5M-record probe of each tape (the audit reports the pooled `|gap|`
distribution, not the crossed/valid split):

| tape | crossed (full file) | valid | median gap of the "crossed" set | median gap of the "valid" set |
|---|---|---|---|---|
| 10-06 | 98.6% | 1.4% | **3.3 bps** | 1,568 bps |
| 10-07 | 99.4% | 0.6% | **4.5 bps** | 1,473 bps |
| 10-08 | 100.0% | 0.0% | **3.5 bps** | — (none) |

The two subsets separate cleanly: the "crossed" ~99% carry gaps of 3-5 bps (exactly
a real spread, and consistent with the trade price sitting 1-3 bps from both sides),
while the tiny "valid" remainder carries gaps of ~1,500 bps (15% — impossible). It is
the RARE subset that is anomalous, which is what rules out the labels being correct. The
conclusion is that the two labels are swapped; the magnitude **|ask - bid| is the real
spread either way**, and that is what §8.22C measures. `_parseBest5` splits depth
entries by a 2-byte `flag` at offset 0 (`flag === 0 -> buy`); the evidence points at
that split, not at the price offset. **Not fixed here** — changing it alters live data
and must be verified against a live session, which cannot be done outside market
hours. It is recorded as a defect with evidence, not silently patched.

### 8.22C The measured spread — against the 30.0 bps the model charges

Time-weighted over the continuous session (09:15-15:30 IST; the files start ~08:00 and
the pre-open auction is excluded), per symbol, then aggregated. The tape's structure,
measured rather than assumed: it is **snapshot-batched**, with ~99% of consecutive
records sharing the same millisecond timestamp and records interleaving across symbols
(true byte-identical consecutive lines: ~0%). A symbol's own quote is therefore carried
forward and only its own **positive-duration** intervals are credited; intervals longer
than 60 s (stale) are capped and their excess counted separately (6.5% / 30.4% / 15.9%
of quoted time on the three tapes).

| tape | coverage (IST) | median across symbols (time-wtd) | cross-sectional median | p25 / p75 / p90 | quoted-time-wtd aggregate |
|---|---|---|---|---|---|
| 10-06 | 06:55-16:08 | 7.35 bps | 4.55 | 2.95 / 5.65 / 6.85 | 13.71 |
| 10-07 | 08:00-16:08 | 7.52 bps | 4.45 | 2.85 / 5.65 / 6.65 | 14.01 |
| 10-08 | **12:14-14:01** (partial: recorder started mid-session) | 4.27 bps | 4.45 | 3.15 / 5.45 / 6.15 | 4.80 |
| **pooled** | | **5.95 bps** | ~4.5 | — | — |

**The measured spread is 5.95 bps against the 32.00 bps the model charges — the flat
constant overstates the spread by ~5.4x.**

Two reproducibility notes, both measured rather than assumed. (1) **10-08's capture is
partial** — the recorder started at 12:14 IST, so today never covered the open and stops
before the close; its 4.27 bps is a valid spread for the window it covers but its
"session" is not the session. This is also why 10-08 still cannot carry a strategy
verdict (§8.21D). (2) The tape was **still being appended during the first audit run**
(10-08 grew 1.23M -> 1.38M records, mtime 13:59); the numbers above are from a re-run
against the now-static tapes and differ from that first pass by only 0.01-0.03 bps, so
nothing in this section turns on it. Crossing the book once on each leg costs
one full spread, so the spread component of slippage is ~6 bps (median) to ~14 bps
(time-weighted), not 32.

### 8.22D The measurement that stops this from being good news: the book is THIN

Top-of-book notional (`min(bidq x bid, askq x ask)`, 10-07 tape, 1.5M quotes):

| percentile | touch notional |
|---|---|
| p25 | Rs 3,813 |
| **p50** | **Rs 13,264** |
| p75 | Rs 41,250 |
| p90 | Rs 108,289 |
| p99 | Rs 574,222 |

**A standard Rs 1,00,000 order exceeds the thinner side of the best level ~89% of the
time** (it fits inside the touch only 10.95% of quotes, and only **2.2-3.3% of quoted
time** — thin states persist longer than deep ones). This tape records **level 1 only**,
so the walk-the-book cost beyond the touch **cannot be computed from it**. The measured
spread is therefore a **floor on execution cost, not the full cost**, and the model's
1.0 bps/leg impact term is almost certainly far too small for this order size.

### 8.22E Does the corrected cost flip the verdict? NO — and this corrects §8.16C

Applying each candidate toll to all 8,367 measured cells already on disk:

| what the toll represents | toll (bps) | cells net-positive, of 8,367 |
|---|---|---|
| frozen model (base_bps 15/leg + impact + statutory) | 41.5578 | **0** |
| spread 13.71 (time-wtd) + impact 2 + statutory | 25.27 | **0** |
| spread 13.71 (time-wtd) + statutory, impact ignored | 23.27 | **0** |
| spread 5.95 (pooled median) + impact 2 + statutory | 17.51 | **0** |
| spread 5.95 + statutory, impact ignored | 15.51 | **2** |
| (reference rung) | 13.71 | **4** |
| statutory + impact, zero spread | 11.56 | 11 |
| statutory only (zero slippage, zero impact) | 9.5578 | 28 |

**At the measured toll nothing clears.** The reason is now visible and it is not the
cost: **the best gross edge in all 8,367 cells is +15.86 bps**, and 0 of the 934
gross-positive cells beat chance (`skill_vs_theory_pts <= 0`). And the one rung that
does bend the curve is not reachable: even charging the measured spread with the
impact term deleted entirely (15.51 bps -- i.e. assuming a Rs 1,00,000 order walks
nothing, which §8.22D shows is false 89% of the time) buys only **2 cells out of
8,367**.

**This corrects §8.16C.** That section concluded the binding constraint was the
**toll**, not the signal. With the toll now measured and cut by ~58% (41.56 -> 17.51)
and the answer unchanged, the conclusion must be revised: **the binding constraint is
the gross edge itself.** No feature space tested (§8.17-§8.21, five spaces, 8,367
cells) produced more than +15.86 bps of gross expectancy, and none beat chance. Cost
was the largest *unknown*; it was never the whole blocker.

### 8.22F Honest status

- **Measured:** the spread component of the toll — 5.95 bps pooled median (4.27-7.52
  per session) against 32.00 bps assumed. The flat 15 bps/leg constant overstates the
  spread by ~5.4x.
- **Coverage limit recorded:** 10-08's capture is partial (12:14-14:01 IST only);
  10-06 and 10-07 cover the full session (06:55/08:00 to 16:08). 10-05 has no depth
  at all (0 scorable symbols in 77,155 records).
- **Not measured:** realized fill prices for our own orders (no such record exists),
  and market impact beyond level 1 (not recorded). With a Rs 1,00,000 order exceeding
  the touch 89% of the time, the unmeasured part is likely the larger part.
- **Defect recorded:** the tape's `bid`/`ask` labels are inverted (98.6-100% crossed);
  magnitude is unaffected, but the feed parser needs fixing and live verification.
- **Verdict unchanged: no edge found.** Nothing promoted; `final.html` research surface
  stays unbuilt (§5). Correcting the cost model was worth doing and it did not save
  any strategy — which is the honest answer to the question that was asked.

## §8.23 Round 11 — three dimensions the study never varied (2026-10-08)

§8.17-§8.21 varied the *feature family* nine rounds and never varied the *frame*: every
result pooled the whole session, went LONG only, and was built on 1-minute bars. Those
three conventions are assumptions, not findings. This round tests them. Artifact:
`research/market_context/deep_probe.py` (`--part tod|todall|short|micro|first`).

### 8.23A Two bugs in this probe, found and fixed before reporting

Both were caught because the first output was physically impossible, and both would have
produced a **fake positive**:

1. **Time-of-day bucketing (every row was empty).** Bars stored `m = t // 60000` — UTC
   minutes since epoch — and handed it to a bucketer expecting IST minute-of-day, so
   every row returned `None` and the part printed nothing. Fixed to `(m + 330) % 1440`.
2. **Tuple-sort tie-break manufactured a +10.45 bps edge.** `pairs.sort()` on
   `(value, fwd)` sorts *by fwd inside value ties*. `TRADE_INTENSITY` and `QUOTE_CHURN`
   are integer counts with enormous tie groups, so the "bottom decile" became the lowest
   forward returns among ties: a spread of **+10.45 bps** with a decile that was **0.0%
   up, 0.0% flat — 100% down**, which is not a market state. Sorting on the key only
   collapsed it (below). `SIGNED_FLOW` and `AVG_TRADE_SIZE` are floats with rare ties,
   which is why their first-pass numbers were already sane.

### 8.23B SHORT side — a perfect mirror, no edge

Same setups, same sessions, mirrored. At T=500:

| tape | LONG gross (best) | SHORT gross (best) | reading |
|---|---|---|---|
| 10-06 (up) | FVG_RETEST **+9.04** | FVG_RETEST **−8.61** | short loses what long gains |
| 10-07 (down) | FVG_BREAK −0.60 | FVG_BREAK **+1.09** | short wins what long loses |

Net at the measured 17.51 bps: **no cell positive on either side**; the best is
−8.47 (LONG FVG_RETEST, 10-06). The short side is not an independent strategy — it is
the same drift-exposure with the sign flipped, so the up day and the down day cancel.
Dimension closed.

### 8.23C Time-of-day — one window looked real, then failed out-of-sample

Pooling hides windows, so part 1 split each setup into seven 30-minute buckets. The
**opening bucket was net-positive on both scored sessions**:

| window (ALL, T=300) | 10-06 gross | 10-07 gross | net@17.5 both? |
|---|---|---|---|
| **09:15-09:45** | **+20.60** | **+24.33** | **+3.09 / +6.82 YES** |
| 09:45-10:15 | +6.76 | +25.87 | −10.75 no |
| 10:15-11:15 | +0.80 | −2.32 | no |
| 11:15-13:00 | +1.66 | −19.72 | no |
| 13:00-14:00 | +8.30 | +10.94 | no |
| 14:00-15:00 | **+21.91** | +4.41 | −13.10 no |

Notably 10-07 was a **down** session (baseline 44.5%) and the open was strongly up, so
this was not simple drift-following. Because the window was *found* by scanning seven
buckets on two days, it is only an observation until it survives days that were not used
to find it — so it was run across **every tape available (7 sessions, 09-28 → 10-07)**:

| tape | ALL, opening window, gross bps | net@17.5 |
|---|---|---|
| 2026-09-29 | +1.28 | −16.23 |
| 2026-09-30 | **−36.10** | −53.61 |
| 2026-10-01 | **−23.20** | −40.71 |
| 2026-10-06 | +20.38 | +2.87 |
| 2026-10-07 | +23.41 | +5.90 |
| 2026-09-28 | *not scorable* | see 8.23D |
| **pooled, 7 tapes** | **−11.80** (n = 62,178, win 43.6%) | **−29.31** |

**It fails out-of-sample.** The window is positive on exactly the two sessions it was
found on and sharply negative on the ones that were not used to find it. Pooled gross is
**−11.80 bps** against the 17.51 bps toll — the opening window is *worse* than the
session average, not better. Dimension closed as overfitting.

### 8.23D A sampling defect this exposed, in the test itself

The opening bucket never produced a comparable sample. The loop needs `j >= 20`
(indicator warm-up), so an entry lands in 09:15-09:45 only if a symbol has traded
**22 of the first 31 minutes**. Capture density varies too much for that to hold:

| tape | median minutes/symbol | opening-bucket entries |
|---|---|---|
| 09-28 | 228 | **0** |
| 09-29 | 255 | 2,113 |
| 09-30 | — | 33,183 |

So the opening-bucket sample is conditioned on being a *dense* symbol, and the density
condition varies by day — 09-28 cannot be scored at all. That makes §8.23C's out-of-sample
failure **weaker evidence than it looks**: the sample is not comparable across days, and
the warm-up is an artifact for an unconditional `ALL` entry, where no lookback is needed.

### 8.23D-2 The owed re-test, run — wall-clock anchored, comparable sample

`deep_probe.py --part open` drops the `j >= 20` warm-up for the unconditional entry and
buckets purely on the entry bar's own wall-clock minute, so every tape produces a
comparable sample (09-28 goes from 0 entries to 4,248):

| tape | T=100 | T=300 | T=500 | net@17.51 (T=300) |
|---|---|---|---|---|
| 2026-09-28 | +12.52 | +10.13 | +10.45 | −7.38 |
| 2026-09-29 | −14.68 | −22.73 | −21.36 | −40.24 |
| 2026-09-30 | −21.86 | **−36.51** | −37.01 | −54.02 |
| 2026-10-01 | +7.79 | +1.82 | +6.59 | −15.69 |
| 2026-10-06 | +19.82 | +25.30 | +26.71 | **+7.79** |
| 2026-10-07 | +15.65 | +26.27 | +25.91 | **+8.76** |
| **pooled** | | **−8.78** (n = 237,858, win 44.9%) | | **−26.29** |

**The re-test strengthens the overfitting conclusion rather than weakening it.** With the
confound removed, the window is positive on exactly the two sessions that were used to
discover it (10-06, 10-07) and negative or near-flat on all four that were not — including
09-29 (−22.73) and 09-30 (−36.51). Pooled gross is **−8.78 bps**, still 16 bps short of the
measured toll. §8.23C stands on a sound sample: **the opening window is not an edge.**

### 8.23E 1-second tape features — no forward information

The last frame never tested: the raw tape at millisecond resolution, at a horizon under
one minute. Per symbol per second we record signed tick flow, trade count, traded
quantity and quote-update count, then measure the forward **60-second** return of the
top vs bottom decile (after the §8.23A fix, with guards requiring >=3 trades in the
lookback window and >=1 trade in the forward window so stale prices cannot manufacture a
return):

| feature | 10-06 spread | 10-07 spread | stable sign? |
|---|---|---|---|
| SIGNED_FLOW (uptick/downtick ratio) | −1.68 bps | +0.12 bps | **no** (flips) |
| TRADE_INTENSITY | −0.32 bps | +1.83 bps | no |
| AVG_TRADE_SIZE | +0.11 bps | +0.80 bps | weak, tiny |
| QUOTE_CHURN | −0.07 bps | +2.11 bps | no |

Every spread is **under ~2 bps** against a **17.51 bps** toll, and three of four **flip
sign between the two sessions**. Before the sort fix, `TRADE_INTENSITY` appeared to be
+10.45 bps; after it, −0.32/+1.83. **The tape carries no usable forward information at
the 1-second horizon.** Dimension closed.

### 8.23F Verdict

Three dimensions varied for the first time in eleven rounds — SHORT, time-of-day,
tick-resolution — and **all three close with no edge**. The one result that looked
positive (the opening window) was found by scanning, then destroyed by the sessions it
had not been fitted to, on both the original sample (§8.23C) and a methodologically
clean re-test (§8.23D-2). Nothing is promoted; `final.html` research surface stays
unbuilt (§5).

## §8.24 PRE-REGISTRATION — three retail-facing strategies, declared BEFORE any run (2026-10-08)

The operator supplied three logics (VWAP mean reversion / pairs z-score / daily trend with
intraday entry) with an explicit instruction to **pre-register the pass/fail threshold before
running**, and to keep the three **separate — never combined**. This section is that
pre-registration. Written before any of the three has been executed. Nothing here changes
after a result (§6.2).

### 8.24A The shared contract (all three)

- **Bars, splits, guard.** `research/moodengine/datawindow.py` only. `DATA_CUTOFF =
  2024-12-31` — automated code reads no 2025+ bar (quarantine, §1.1/§8.6). Discovery
  2024-06-05…2024-09-30, held-out 2024-10-01…2024-12-31. **Parameters are fit on
  discovery and never touched again; the held-out set is run exactly once.**
- **Execution.** Next bar's open, never the signal bar's close. Stop checked before target
  on the same bar; a gapped level fills at the open (§8.3). An open position at the
  session close is closed at that close and counts as a trip.
- **Costs.** Primary = frozen `cost_model.py` round trip **41.5578 bps** (§8.22A).
  Secondary sensitivity = the measured **17.51 bps** (§8.22C). Both are reported; only the
  frozen one decides PASS/FAIL.
- **Separation.** Each logic runs, is judged, and is reported on its own. No entry is
  gated on another logic's output, and there is no combined run.

### 8.24B PASS/FAIL threshold, frozen here

A logic **PASSES discovery** only if **ALL** hold:

1. **n ≥ 200** completed round trips;
2. **net expectancy > 0** at 41.5578 bps;
3. **the lower bound of the 95% confidence interval on mean net bps/trip is > 0**
   (Student-t on per-trip net);
4. it is positive in the **majority of the calendar quarters present in the split it is
   being judged on, and on BOTH up and down market-proxy days** — i.e. positive in the
   majority of regimes, not one stretch. (Amended before any run: the original wording
   demanded "3 of 4 quarters", but `DATA_CUTOFF = 2024-12-31` from a 2024-06-05 start
   leaves only **Q2, Q3, Q4 — three quarters total**, of which discovery holds **Q2 and
   Q3**. The rule as first written could never be satisfied and would have mis-scored a
   valid result. Recorded here as a pre-run correction, which is the only legal time to
   change it (§6.2). Practice: discovery is judged on **2 of 2 quarters** plus both
   regimes; held-out is Q4, judged on 1 of 1 plus both regimes.)
5. **no cell** in its own grid is chosen after seeing held-out. The held-out set is used
   **once**, on the single best discovery cell, and PASS requires rules 1–4 to hold there
   too.

A failure of any rule is FAIL, and a FAIL is not re-tuned — it is dead (§6.2).

### 8.24C LOGIC 1 — intraday VWAP mean reversion (tested first, as the operator suggested)

Operator's spec, taken literally:

- `vwap` session-anchored from bars at or before the decision bar (no lookahead).
- `sigma` = rolling stdev of `(price − vwap)` over the session so far, window 30 bars.
- Trend gate: only trade when not trending.
- **Entry LONG**: bar dips below `vwap − k·sigma` and **closes back above that band**.
- **Target** = `vwap`; **stop** = `vwap − 3·sigma`; **time stop** = N bars.
- Skip the first **15** and last **20** minutes of the session.

**Declared grid (discovery only):**

| parameter | values | note |
|---|---|---|
| band `k` | **2.0, 2.5** | operator's range |
| time stop `N` | **30, 45** bars | operator's range |
| stop multiple | **3.0** fixed | operator's spec, not swept |
| trend gate | **flat** / **none** | flat := `abs(vwap − vwap[−30]) / price <= 0.10%`; `none` is the control |
| window/lookback | sigma 30 bars fixed | |

2 bands × 2 time stops × 2 gates = **8 cells** on discovery, all reported
(count amended before running; a preceding line mis-stated it as 16).
**Expected stated up front, honestly:** the project has no VWAP family with a measured
edge beyond the ≈0 bps of its baseline (§8.17), and a `vwap − 3σ` stop sitting only
`3 − k` σ from entry means the stop is *closer* than the target, so the win rate will be
dominated by stop-hits. This is registered because the operator asked for it and because
it is genuinely untested — not because a pass is anticipated.

### 8.24D LOGIC 2 — sector pairs / spread z-score (registered, not yet run)

- Sector pairs from a fixed list, **no lookahead**: β and the spread mean/std fitted on a
  rolling window ending at the decision bar.
- `z = (spread − mean) / std`, window **20, 60** bars.
- Entry `|z| > 2.0`, exit `|z| < 0.5`, stop `|z| > 3.5`, time stop **30, 60** bars.
- **Two legs, so costs are charged twice** (×2 of the round trip), as the operator specified.
- Requires a cointegration screen on the formation window **only**, never the trading window.
- **Constraint to respect before running:** the admissible corpus ends 2024-12-31 and sector
  membership is not stored point-in-time, so pairs must be declared from a static list rather
  than inferred, or this cannot be run honestly. Not started until that is resolved.

### 8.24E LOGIC 3 — daily trend with intraday entry (registered, not yet run)

- Daily filter: close > 50-day MA **and** 50-day MA > 200-day MA.
- Entry: first 30 minutes of the next session, breakout of that range, **only if** its
  volume exceeds a multiple of that time-of-day's average.
- Stop: below the breakout bar's low or an ATR multiple.
- Exit: trailing stop on daily close below the 20-day low, or a fixed holding limit.
- **Data prerequisite, stated before running:** 200 daily bars are needed for the 200-day
  MA, but `data/ohlcv_1m` starts **2024-06-05** and is cut at **2024-12-31** — roughly 143
  sessions, of which discovery holds ~66. **A 200-day MA cannot be formed inside the
  admissible window.** This logic therefore **cannot be run honestly on the authorized
  slice** without a longer authorized daily store, which §7 records as still MISSING
  (Phase 1). Declared blocked rather than quietly run on quarantine data.

### 8.24F LOGIC 1 discovery — result, plus a window deviation found at runtime (2026-10-08)

**Run 1 was executed against a window that is NOT the registered one.** `datawindow.split_of()`
tests only `day <= DISCOVERY_END`; it has no *lower* bound, so `--split discovery` returned
every bar at or before 2024-09-30 — which turned out to reach back to **2023-12-04**. The
registered discovery window (§8.24A) is **2024-06-05 … 2024-09-30**. Consequence: the run was
judged on **four** quarters (2023Q4, 2024Q1, 2024Q2, 2024Q3), not the registered two.

**Why the lower bound was missing from the guard.** `datawindow.py`'s docstring states the
1-minute corpus *starts 2024-06-05*; that is now stale. The store has been re-extended since
the guard was written, and two things changed on disk:

- only **75 of 1028** files in `data/ohlcv_1m/` retain **any** authorized (≤ 2024-12-31) bar —
  the other 953 were re-fetched and now begin in 2025 (e.g. `HDFCBANK` `extendedFrom
  2025-07-18`, `RELIANCE` `2025-05-28`), i.e. entirely quarantine under §1.1;
- among the 75 that do, the authorized prefix extends back past the documented start.

A lower bound is therefore a real gap in the registration-to-code mapping, not a cosmetic one.

**Run 1 result (admissible bars, unregistered window) — recorded, not discarded, and NOT the
deciding run.** Cost 41.5578 bps decides; 17.51 bps is the sensitivity column:

| cell | n | win% | gross bps | net@41.5578 | net@17.51 | rule |
|---|---|---|---|---|---|---|
| k=2.0 N=30 flat | 43,751 | 3.6 | −2.36 | −43.92 | −19.87 | FAIL |
| k=2.0 N=30 none | 56,174 | 5.8 | −2.25 | −43.81 | −19.76 | FAIL |
| k=2.0 N=45 flat | 43,751 | 4.0 | −2.41 | −43.97 | −19.92 | FAIL |
| k=2.0 N=45 none | 56,174 | 6.3 | −2.40 | −43.95 | −19.91 | FAIL |
| k=2.5 N=30 flat | 38,978 | 3.1 | −2.37 | −43.93 | −19.88 | FAIL |
| k=2.5 N=30 none | 51,867 | 5.1 | −2.21 | −43.76 | −19.72 | FAIL |
| k=2.5 N=45 flat | 38,978 | 3.4 | −2.41 | −43.97 | −19.92 | FAIL |
| k=2.5 N=45 none | 51,867 | 5.5 | −2.30 | −43.86 | −19.81 | FAIL |

**0 of 8 cells PASS.** Read the `gross` column first: every cell is **negative before a single
rupee of cost is deducted** (−2.21 … −2.41 bps), so no cost assumption can rescue it — the
strategy loses on price alone. This is the outcome §8.24C predicted up front (stop closer than
target, win rate dominated by non-target exits); the `win%` column is a *net* win rate, and
`n` is identical across the two time stops because `N` governs the exit, never the entry.

**Correction made before the deciding run:** `WIN_START = '2024-06-05'` is now applied after
`datawindow.window()`, so discovery is 2024-06-05…2024-09-30 exactly as registered. This
tightens the window toward the registered contract; it does not select cells and cannot turn a
negative gross positive. Run 1 is kept above as the audit record of the deviation.

### 8.24G LOGIC 1 — DECIDING discovery run on the registered window (2026-10-08)

Window now exactly as §8.24A registers it: **2024-06-05 … 2024-09-30**, 73 symbols, **81
sessions**, quarters **2024Q2 and 2024Q3** (the registered two). Cost 41.5578 bps decides.

| cell | n | win% | gross bps | net@41.5578 | CI95 on net | quarters | up / down days | rule |
|---|---|---|---|---|---|---|---|---|
| k=2.0 N=30 flat | 43,305 | 3.4 | −2.33 | −43.88 | [−44.10, −43.67] | Q2 −42.97, Q3 −44.13 | −43.07 / −44.57 | FAIL |
| k=2.0 N=30 none | 55,295 | 5.6 | −2.19 | −43.75 | [−43.98, −43.51] | Q2 −42.65, Q3 −44.04 | −42.66 / −44.60 | FAIL |
| k=2.0 N=45 flat | 43,305 | 3.8 | −2.37 | −43.93 | [−44.15, −43.71] | Q2 −42.89, Q3 −44.21 | −42.98 / −44.73 | FAIL |
| k=2.0 N=45 none | 55,295 | 6.1 | −2.32 | −43.87 | [−44.12, −43.63] | Q2 −42.52, Q3 −44.23 | −42.62 / −44.85 | FAIL |
| k=2.5 N=30 flat | 38,646 | 3.0 | −2.39 | −43.94 | [−44.13, −43.76] | Q2 −43.68, Q3 −44.01 | −43.38 / −44.40 | FAIL |
| k=2.5 N=30 none | 51,134 | 4.9 | −2.17 | −43.73 | [−43.94, −43.51] | Q2 −43.41, Q3 −43.81 | −43.04 / −44.23 | FAIL |
| k=2.5 N=45 flat | 38,646 | 3.3 | −2.41 | −43.97 | [−44.16, −43.78] | Q2 −43.60, Q3 −44.07 | −43.39 / −44.45 | FAIL |
| k=2.5 N=45 none | 51,134 | 5.4 | −2.25 | −43.81 | [−44.03, −43.59] | Q2 −43.33, Q3 −43.93 | −43.09 / −44.34 | FAIL |

**0 of 8 PASS. All four rules fail on every cell** — and note *which* one matters:
**gross is negative (−2.17 … −2.41 bps) before any cost.** At the measured 17.51 bps toll the
cells are still −19.68 … −19.92 bps. There is no cost assumption under which this is positive.
Every cell is also negative on **both** up and down market days and in **both** quarters, so
it is uniformly bad rather than regime-limited.

**LOGIC 1 IS DEAD (§6.2). It is not re-tuned, and nothing from it is implemented** — the
operator's condition was to implement only on a positive result. No held-out run is made,
because §8.24B rule 5 authorises the held-out set only for a cell that passed discovery.

### 8.24H Data-corpus finding — the authorized slice is alphabetically truncated (2026-10-08)

Recorded because it governs what Logic 2 and Logic 3 can honestly be. A full scan of
`data/ohlcv_1m/` (1028 files) finds **75 with any bar ≤ 2024-12-31**, and those 75 are
**exactly the first 75 names in alphabetical order** (`360ONE` … `ASKAUTOLTD`). Every file from
`ASKAUTOLTD` onward begins in 2025. The store was evidently re-fetched in alphabetical batches
and only the head of the alphabet retains pre-cutoff history.

Consequences, all of which are *facts about the data*, not choices:

- **No large-cap bank or IT name survives.** `HDFCBANK` (`extendedFrom` 2025-07-18), `ICICIBANK`,
  `INFY`, `TCS`, `RELIANCE` (2025-05-28) are 100% quarantine. §8.24D's example pairs — "two
  large private banks, two IT majors" — are **unavailable on the authorized slice**.
- **Session depth is 143 for most**: 73 of the 75 start 2024-06-05 → exactly 143 authorized
  sessions. Only `ANTELOPUS` and `ARIES` reach 268 (from 2023-12-04), plus `ALKALI` at 146.
- **Logic 3's blocker therefore still stands**: a 200-day MA needs 200 prior sessions, and
  **only 2 of 75 symbols** have that many. Two symbols cannot supply n ≥ 200 trades.
  §8.24E remains **BLOCKED, now with the count instead of an assertion**.
- **Logic 2 is runnable**, but only with pairs both drawn from this alphabetical head. The
  same-sector pairs that are actually present are **ACC + AMBUJACEM** (cement) and
  **ADANIGREEN + ADANIPOWER** (power). That is the honest candidate set; §8.24D's static
  declaration will be made from it, before running.

The earlier `datawindow.py` docstring ("the corpus starts 2024-06-05") is now doubly stale:
the head goes back to 2023-12-04 and the tail starts in 2025. The guard's *upper* cut is
intact; its missing *lower* bound was fixed in §8.24F.

### 8.24I LOGIC 2 PRE-REGISTRATION — sector pairs / spread z-score (frozen 2026-10-08, before any run)

Written after §8.24H established which symbols exist on the authorized slice, and **before**
`logic2_pairs.py` was written or executed. Grid and PASS/FAIL frozen here; §8.24B governs.

**Static pair declaration** (§8.24D requires pairs be *declared*, never inferred, because
sector membership is not stored point-in-time). Chosen from the 75 available names — the
operator's own examples (two private banks, two IT majors) are unavailable:

| id | legs | sector | rationale |
|---|---|---|---|
| **P1** | **ACC / AMBUJACEM** | Cement | Same industry, same ownership group since 2022 — the closest available analogue to a classic sector pair |
| **P2** | **ADANIGREEN / ADANIPOWER** | Power | Both are Adani-group power producers; shared sponsor and shared driver |

**No other pair is declared.** Two pairs is a thin sample and that is recorded as a limitation,
not a reason to widen the set after seeing results.

**Formation vs trading window.** The cointegration screen runs on the **first 25% of the
sessions in the split being judged** (discovery: 20 of 81; held-out: 15 of 62) and on *nothing
else*. Trading begins only after that formation window closes. The screen is Engle–Granger:
OLS of `log A` on `log B` with a constant, ADF t-statistic on the residuals, pair admitted iff
t < **−2.86** (the standard 5% EG critical value for this sample-size range). `statsmodels` is
**not installed**, so the ADF is implemented directly and the critical value is the textbook
constant rather than a MacKinnon-computed one — an approximation, declared here rather than
after the fact.

**Trading rules, exactly as the operator specified:**
- `spread = log A − β·log B`, with **β a rolling OLS over the same window used for z** (a rolling
  regression ending at the decision bar — no full-sample fit).
- `z = (spread − rolling mean)/rolling std` over window **20 or 60 bars**.
- Entry `|z| > 2.0`: **z > +2 → short A / long B** (A rich); **z < −2 → long A / short B**.
- Exit `|z| < 0.5`; stop `|z| > 3.5`; **time stop 30 or 60 bars**. Stop before target on the
  same bar (§8.3). Entry on the **next bar's open** after the signal bar.
- Positions are **dollar-neutral** (equal notional per leg).

**Declared grid:** z-window **{20, 60}** × time stop **{30, 60}** = **4 cells per pair,
8 cells total**; every cell is reported. Nothing outside this grid is run.

**Costs — doubled, as instructed.** One leg's frozen round trip is 41.5578 bps; a pairs trade
pays it on **both** legs, so the primary charge is **83.1156 bps** per trip and the measured
sensitivity is **35.02 bps**. Gross is reported as `−sign(z)·Δspread` in bps of one leg's
notional; multiplying gross and cost together by 2 versus the per-capital convention leaves the
sign and the PASS/FAIL verdict unchanged. Only 83.1156 decides.

**PASS/FAIL:** §8.24B in full — n ≥ 200, net > 0 at 83.1156 bps, 95% CI lower bound > 0,
positive in the majority of quarters present **and** on both up and down market-proxy days, and
the held-out set used **once**, on the single best discovery cell.

**Stated up front, honestly:** the two legs are Adani-group and cement names in a 2024 index
rally; if both legs trend together, z reverts only because of shared drift, and a rolling
β over 20 bars will chase noise. Expected outcome is a FAIL. Registered because the operator
asked and because it is genuinely untested here — not because a pass is anticipated.

### 8.24J LOGIC 2 — DECIDING discovery run, plus an attribution check (2026-10-08)

Window exactly as registered: **2024-06-05 … 2024-09-30, 81 sessions**. Formation = first 20
sessions; trading = the remaining 61. Cost **83.1156 bps** decides (2 × 41.5578).

**Both pairs were ADMITTED by the cointegration screen** — the screen is not the failure:

| pair | legs | sector | formation obs | β | ADF t | crit | verdict |
|---|---|---|---|---|---|---|---|
| P1 | ACC / AMBUJACEM | cement | 7,497 | 0.8375 | **−3.766** | −2.86 | ADMITTED |
| P2 | ADANIGREEN / ADANIPOWER | power | 7,500 | 0.6888 | **−5.452** | −2.86 | ADMITTED |

| cell | n | win% | gross bps | net@83.1156 | CI95 on net | Q3 | up / down days | rule |
|---|---|---|---|---|---|---|---|---|
| P1 W=20 N=30 | 897 | 0.0 | **+2.03** | −81.08 | [−82.11, −80.05] | −81.08 | −80.90 / −81.34 | FAIL |
| P1 W=20 N=60 | 897 | 0.0 | **+2.06** | −81.06 | [−82.08, −80.03] | −81.06 | −80.88 / −81.30 | FAIL |
| P1 W=60 N=30 | 559 | 0.2 | **+3.78** | −79.34 | [−81.03, −77.65] | −79.34 | −79.69 / −78.85 | FAIL |
| P1 W=60 N=60 | 552 | 0.2 | **+3.84** | −79.28 | [−81.00, −77.55] | −79.28 | −79.47 / −79.01 | FAIL |
| P2 W=20 N=30 | 895 | 0.6 | **+4.86** | −78.25 | [−80.04, −76.47] | −78.25 | −78.32 / −78.15 | FAIL |
| P2 W=20 N=60 | 895 | 0.6 | **+4.85** | −78.27 | [−80.06, −76.48] | −78.27 | −78.33 / −78.18 | FAIL |
| P2 W=60 N=30 | 630 | 1.9 | **+4.22** | −78.89 | [−81.74, −76.05] | −78.89 | −80.51 / −76.42 | FAIL |
| P2 W=60 N=60 | 623 | 1.9 | **+4.12** | −79.00 | [−81.95, −76.05] | −79.00 | −80.51 / −76.68 | FAIL |

**0 of 8 cells PASS.** Rule 4 is judged on one quarter (Q3) rather than two: the registered
25% formation window consumes all of Q2, so the trading window holds only Q3 and `need_q`
collapses to 1 of 1. Recorded as a limitation of the registered design, not adjusted after the
fact. Both regimes are negative on every cell, so rule 4 fails on the up/down test regardless.

**This is a COST failure, not a signal failure — the opposite of Logic 1.** Logic 1 was negative
*before* cost (−2.17 … −2.41 bps gross). Logic 2 is **positive in gross on all 8 cells**
(+2.03 … +4.86 bps): the spread does revert. It simply reverts by **an order of magnitude less
than two legs cost to trade**. Even at the measured 35.02 bps two-leg toll the cells are
−30.16 … −32.99 bps. This is exactly the operator's own framing — *"costs are doubled because
there are two legs, so this needs a larger expected move per trade to pay off"* — and here it
does not.

**Attribution check (SPEC 8.24K-adjacent, `logic2_attribution.py`; diagnostic only, changes no
cell and no verdict).** A positive gross that is real mean reversion must GROW with the size of
the dislocation |z| at entry. It does not:

| series | n | corr(\|z\|, gross) | Q1 → Q4 gross bps | monotone |
|---|---|---|---|---|
| P1 W=20 | 897 | −0.015 | 2.22 → 1.73 | no |
| P1 W=60 | 552 | +0.044 | 4.38 → 4.39 | no |
| P2 W=20 | 895 | +0.066 | 1.79 → 6.93 | yes |
| P2 W=60 | 623 | −0.070 | 6.48 → **−4.19** | no |

Three of four series are flat or non-monotone, and the deepest dislocations in P2 W=60 **lose**
4.19 bps. A genuine reversion edge does not pay less for a bigger stretch. The +2 … +5 bps gross
is therefore consistent with **two-leg microstructure noise** (the bid-ask bounce of two minute
closes, and the mismatch between the rolling-β signal and the entry-frozen-β P&L), not with an
exploitable reversion. The verdict does not depend on this: the gross fails on magnitude either
way.

**Repair made to my own work before reporting (not a suppression).** The first run printed
`market proxy: 0 bhavcopy days`, which left rule 4's up/down test unjudgeable and would have
reported `regimes False` from a *data-loading fault*. Cause: the NSE bhavcopy header carries
leading spaces (`" SYMBOL"`, `" PREV_CLOSE"`), so every row KeyError'd and the proxy came back
empty. Fixed by stripping keys; the proxy now returns **84 trading days, 54 up / 30 down, mean
|daily move| 76.2 bps**, a real market-wide series. `judge()` now also reports **UNDECIDABLE**
instead of FAIL when the proxy is missing, so a loading fault can never be laundered into a
negative result.

**LOGIC 2 IS DEAD (§6.2). Not re-tuned, and nothing from it is implemented** — the operator's
condition was to implement only on a positive result. No held-out run: §8.24B rule 5 authorises
the held-out set only for a cell that passed discovery.

### 8.24K LOGIC 3 — the declared blocker in 8.24E is WRONG, corrected before running (2026-10-08)

§8.24E declared Logic 3 **blocked** because "a 200-day MA cannot be formed inside the admissible
window". That was derived from `data/ohlcv_1m` alone. It is **false**, and the correction is
recorded here *before* any Logic 3 run rather than after.

**The store I had not checked.** `data/ohlcv_3y` is a **daily** store (742 bars per symbol,
roughly 247/year) which **predates the 1-minute corpus**. For every symbol checked it holds
**319 authorized daily bars, 2023-09-18 … 2024-12-31** — i.e. it reaches back *before* the
1m corpus begins. The earlier blocker also mis-stated the count: it is **176** bars before
2024-06-05, not the figure implied in §8.24H.

**Consequence, computed exactly.** The 200-day MA first becomes available on **2024-07-10**;
from there the authorized window supplies **57 discovery sessions (2024-07-10 … 2024-09-30) and
all 62 held-out sessions**. Logic 3 is therefore **RUNNABLE on authorized data**, and the whole
of §8.24E's "Data prerequisite" paragraph is superseded.

**Also recorded, because it is the honest counterweight:** `data/ohlcv/` (the *other* daily
store, 2,933 symbols) is **2025-09-30 … 2026-10-01**, i.e. entirely quarantine. Only
`ohlcv_3y` carries pre-2024 daily history. §7's "MISSING longer authorized daily store" is
updated: it exists, it is just not the store §8.24E assumed.

**Amendment forced by the operator's own Logic 3 spec — frozen before running.** §8.24A's rule
"an open position at the session close is closed at that close" was written for the two intraday
logics and **cannot apply to Logic 3**, which explicitly holds for N *days*. Logic 3 is
therefore **exempt** from the session-close flat rule. In exchange, two things are declared:

- **Overnight gap risk is unmodelled by a stop.** The intraday stop is not checked between the
  close and the next open, so a gap fills at the next session's open even if that is worse than
  the stop level (§8.3's gapped-level rule).
- The daily-close exit signal executes at the **next session's open**, never at the signal
  close.

**Registered rules (operator's spec, taken literally):**
- **Daily filter:** close > 50-day MA **and** 50-day MA > 200-day MA. No trade before
  2024-07-10, when the 200-day MA first exists.
- **Opening range:** high/low of **09:15–09:44** (the first 30 minutes).
- **Volume filter:** total volume in 09:15–09:44 ≥ **V** × the trailing **20-session** average
  of that same window, computed on sessions strictly before the entry day.
- **Entry:** the first 1-minute bar at or after 09:45 that **closes above** the opening-range
  high; entered at the **next bar's open**.
- **Stop:** either the **breakout bar's low**, or **1.5 × ATR(14)** on daily bars — swept.
- **Exit:** daily close below the **20-day low** → exit at the next session's open; **or** a
  holding limit of **N** sessions → exit at the open of session N+1. Both swept.
- **Costs:** single leg, so primary **41.5578 bps** (decides) and sensitivity **17.51 bps**.

**Declared grid:** V ∈ **{1.0, 1.5}** × stop ∈ **{range_low, 1.5×ATR}** × N ∈ **{5, 10}** =
**8 cells**, every one reported. Nothing outside this grid is run.

**Stated up front, honestly:** this is the one of the three the operator expected to validate
most easily, and it is the only one whose *sign* is not yet known. §8.24B still requires
**n ≥ 200**, and a 50>200 daily filter is restrictive — if the trade count comes in far below
200 the cell FAILS on rule 1 regardless of its expectancy, and that will be reported as
underpowered rather than as a negative edge.

### 8.24L LOGIC 3 — DECIDING discovery run (2026-10-08)

Window: entries run **2024-07-10 … 2024-09-30** (the first day the 200-day MA exists, §8.24K)
across the **75 authorized 1m symbols**; 64 had at least one qualified entry day. **3,215
symbol-days were rejected by the 50 > 200 rule** — the filter is doing most of the work, which
is why the trade count is thin. Cost **41.5578 bps** decides. Market proxy: 59 bhavcopy days.

| cell | n | win% | gross bps | net@41.5578 | CI95 on net | up / down days | rule |
|---|---|---|---|---|---|---|---|
| V=1.0 range_low N=5 | 255 | 5.1 | **−20.45** | −62.01 | [−81.18, −42.83] | −67.42 / −54.02 | FAIL |
| V=1.0 range_low N=10 | 255 | 2.0 | **−33.33** | −74.88 | [−94.93, −54.83] | −73.87 / −76.38 | FAIL |
| V=1.0 atr15 N=5 | 256 | 41.4 | **−47.31** | −88.87 | [−160.02, −17.72] | −57.03 / −136.16 | FAIL |
| V=1.0 atr15 N=10 | 256 | 35.2 | **−97.33** | −138.89 | [−214.03, −63.75] | −112.85 / −177.56 | FAIL |
| V=1.5 range_low N=5 | 164 | 3.7 | **−40.03** | −81.59 | [−97.13, −66.04] | −80.27 / −83.58 | FAIL (n<200) |
| V=1.5 range_low N=10 | 164 | 1.2 | **−44.00** | −85.56 | [−107.19, −63.93] | −83.02 / −89.43 | FAIL (n<200) |
| V=1.5 atr15 N=5 | 165 | 39.4 | **−75.21** | −116.77 | [−201.80, −31.74] | −76.86 / −178.16 | FAIL (n<200) |
| V=1.5 atr15 N=10 | 165 | 32.1 | **−141.97** | −183.52 | [−273.29, −93.76] | −150.69 / −234.04 | FAIL (n<200) |

**0 of 8 cells PASS, and — as with Logic 1 — gross is negative on every cell**, before any cost:
−20.45 … −141.97 bps. All four **V=1.5** cells are additionally **UNDERPOWERED**: n = 164–165 is below
§8.24B's 200, so they FAIL on rule 1 and their expectancy is not a proven negative edge, merely
an untrustworthy one. Only Q3 appears (entries cannot start before 2024-07-10), so rule 4 is
again judged on 1 of 1 quarters.

**The two stops the operator offered are not comparable, and that is the finding.** Measured on
84 sampled entries:

| stop | width (entry − stop), median | p25 | p75 | stop-out rate | win% |
|---|---|---|---|---|---|
| breakout bar's low | **26.7 bps** | 15.1 | 45.6 | **94.5%** (241/255) | 2–5 |
| 1.5 × ATR(14) | **507.5 bps** | 411.6 | 605.7 | 40.6% (104/256) | 32–41 |

A one-minute candle's low sits **26.7 bps** below the next bar's open — and the round trip costs
**41.5578 bps**. The `range_low` stop is therefore **narrower than the toll it must pay**: it is
hit 94.5% of the time, and no win rate can rescue a trade whose loss is smaller than its cost.
This is a structural property of the operator's literal wording, not a tuning failure. The
1.5×ATR stop is wide enough to survive (12× the cost) and does raise the win rate to 41%, but
the underlying daily-trend entries still lose ~47 bps gross — so widening the stop converts a
"stopped out instantly" result into a "loses deliberately" one. Neither is an edge.

**Censoring, declared:** 14–23 of the four `atr15` cells (and 0–1 of the `range_low` cells) exit as `data_end` — still open when the
authorized slice ends (2024-12-31) and force-closed. That is a small, unavoidable artefact of a
149-session window and it is *not* corrected, because correcting it would mean reading
quarantine data (§1.1).

**LOGIC 3 IS DEAD (§6.2). Not re-tuned, and nothing from it is implemented.**

### 8.24M VERDICT ON ALL THREE — the operator's condition was not met (2026-10-08)

The operator supplied three logics, required a pre-registered threshold before each run, and
stated: **implement only if it comes back positive, and do not combine them.** All three were
run **separately** — no code path in `logic1_vwap.py`, `logic2_pairs.py` or `logic3_trend.py`
imports, reads or gates on another logic, and there is no combined run.

| logic | cells | PASSED | fails on | best gross | implemented |
|---|---|---|---|---|---|
| 1 — intraday VWAP mean reversion | 8 | **0** | gross (−2.17 … −2.41 bps) | −2.17 | **no** |
| 2 — sector pairs / spread z-score | 8 | **0** | cost (gross +2.03 … +4.86, toll −83.12) | +4.86 | **no** |
| 3 — daily trend, intraday entry | 8 | **0** | gross (−20.45 … −141.97 bps) | −20.45 | **no** |

**24 cells, 0 PASS, nothing promoted to the frontend or to any live path.** The three failure
modes are genuinely different and worth naming, because they say different things:

- **Logic 1** had no information at all — it lost before cost.
- **Logic 2** had *some* information (gross positive on all 8 cells) but the two-leg toll is
  17–40× the move it captures, and the attribution check (8.24J) shows the gross does not grow
  with dislocation, so even that is likely microstructure noise rather than reversion.
- **Logic 3** had a structural defect in one of its two proposed stops: a 26.7 bps stop against
  a 41.56 bps cost cannot be profitable at any win rate.

**What a reader should take from this, stated plainly:** the operator's own diagnosis was
correct — *"your scalping logic is failing because most retail intraday signals are built from
public price data."* What this run adds is the arithmetic: for these three public-data logics,
on this venue and this fee structure, the **toll is the binding constraint**, not the signal.
Logic 2 is the cleanest illustration — a real, screened, cointegrated pair whose spread does
mean-revert, by **4 bps per trip**, against **83 bps** to trade it.

## §8.25 NEWS × INTRADAY — market-level sentiment, pre-registered before any run (2026-10-08)

The operator asked to connect news to intraday/scalping and to test market sentiment. This is
the pre-registration; it is written **before** `news_sentiment.py` exists or has run.

### 8.25A What the news store actually contains — measured, not assumed

`data/news/items.jsonl`, 81,373 items, `published` range **2023-01-01 … 2026-10-07**. Fields
carry a pre-classified `direction` (UP / DOWN / NEUTRAL / MIXED), `symbols`, `category` and a
`ts`. Authorship is the Google News RSS harvest classified by `common/news/newsStore.js`.

**Authorized slice (≤ 2024-12-31): 29,027 items**, covering 731 distinct days (median **40
headlines/day**, 700 days with ≥10). Categories are **macro/theme queries** — `war`, `ai`,
`fed`, `oil`, `results`, `deals`, `ceo`, `promoter`, `bulk` — so this is a *query-filtered*
sample of the news day, not a complete feed. That bias is declared, not corrected.

### 8.25B THREE FINDINGS THAT CONSTRAIN THE DESIGN, all measured here

**(1) THE PUBLISHED TIMESTAMPS ARE NOT REAL.** Of the 29,027 authorized items, **97.9%** carry a
timestamp of exactly **07:00 UTC (12:30 IST)** or **08:00 UTC (13:30 IST)** — hour-rounded, and
both *inside the trading session*. Only ~600 items have a minute-level time. The store therefore
does **not** know when a headline was published, only which *date* it belongs to.

**(2) THIS CONTAMINATES THE EXISTING STUDY'S HEADLINE NUMBER.** `data/news/reaction.json` is a
prior `news-event-study` (4,400 events, 475 symbols; LEARNING window to 2026-05-29) whose method
is "event day = first session at or after the news date" and whose striking result is
**event-day intraday (open→close, market-adjusted) = +20.6 bps, t = 5.57**, against a no-news
control of −0.02 bps (t = −0.04). But if the stamp sits at 12:30 or 13:30 IST, then the measured
09:15→15:30 window **contains time before the news is claimed to exist**. The +20.6 bps cannot be
traded as recorded. Its `byDirection` split is asymmetric in a way that supports this read —
UP +38.3 bps (t 5.32) vs DOWN **−5.3** bps (t −0.53): a directional classifier that were simply
reading the tape would show a symmetric mirror, and it does not.

**The fix, and it is the whole design:** a headline dated D may only be acted on **from session
D+1's open**. That is robust to *any* timestamp coarseness — whatever hour on D the news broke,
D+1's open is after it. Every tradable cell below is therefore **D-signal → D+1 execution**.

**(3) THE SYMBOL-LEVEL VERSION IS NOT RUNNABLE.** Only **261** authorized items map to a symbol
present in the authorized 1m corpus, and only **79** fall inside the 1m window (2024-06-05+), of
which just **52** carry UP/DOWN — **70 distinct (day,symbol) events**. Cause: headlines name
large caps (RELIANCE, TCS, HDFCBANK) and the authorized 1m corpus is the alphabetical head
(§8.24H, `360ONE`…`ASKAUTOLTD`). 70 events cannot satisfy §8.24B's n ≥ 200.

**Declared BLOCKED: news→intraday at the SYMBOL level.** Not attempted, not softened into a
"no effect" claim. It needs one of: a wider authorized 1m corpus, or news->symbol mapping for
the small-cap head. **The market-level version is runnable and is what §8.25C tests.**

### 8.25C THE REGISTERED TEST — market sentiment → next-session intraday

**Data, all authorized.**
- *Signal*: `data/news/items.jsonl`, every headline dated D (all categories, symbol-mapped or
  not) — the breadth series needs no symbol mapping, so it uses all 29,027 items.
- *Market, intraday*: `data/nse_bhav/raw`, which carries **OPEN_PRICE and CLOSE_PRICE** for the
  whole EQ universe. **274 authorized days** (13 in 2023, 261 in 2024; 149 inside the 1m window).
  This is a genuine broad-market open→close, not a proxy from 75 small caps.

**Signal, exactly.**
- `breadth_D = (UP_D − DOWN_D) / (UP_D + DOWN_D)`, over headlines dated D. NEUTRAL and MIXED are
  excluded from the numerator **and** from the denominator, by the pre-registered formula.
- Eligible only if **UP_D + DOWN_D ≥ 10** (needs a real cross-section; median is 40/day).
- `signal_D = breadth_D − median(breadth over the 20 eligible days strictly before D)` — a causal,
  trailing location adjustment. No full-sample mean is ever used.

**Execution.** Trade the **next** trading day D+1 (first bhavcopy day after D). Position =
`sign(signal_D)`; flat when the threshold is not met. Entry at D+1's universe **open**,
exit at D+1's **close** (primary horizon). Position is the **equal-weighted EQ universe**,
rebalanced daily, so it is one basket and pays **one** round trip.

**Costs.** Primary **41.5578 bps** (decides); sensitivity **17.51 bps**. Both reported.

**Declared grid — 4 cells, every one reported:**
| parameter | values |
|---|---|
| magnitude floor on \|signal_D\| | **0.0** (any nonzero) , **0.10** (10 points of net breadth) |
| horizon | **open→close** (D+1 intraday) , **close→close** (D close→D+1 close) |

Nothing outside this grid is run. Long/short legs are reported **descriptively** and are not
cells.

**A contaminated control, run on purpose.** The same signal is also evaluated on **day D itself**
(signal → same-day intraday), which is exactly the configuration §8.25B(2) shows to be
un-tradable. It is included so the size of the lookahead inflation is *visible* rather than
argued: if same-day ≫ next-day, the contamination is real and this study's design is the reason
it can be seen at all. Marked `CONTROL — not a cell, cannot PASS`.

**PASS/FAIL:** §8.24B in full — n ≥ 200, net > 0 at 41.5578 bps, 95% CI lower bound > 0, positive
in the majority of quarters present **and** on both up and down market days.

**Stated up front, honestly.** Two prior results argue against a pass: the existing study's
directional asymmetry (8.25B-2), and the fact that its net drift **reverses hard** after the
event day (h=5 −28 bps, h=10 −78 bps, h=20 −123 bps, all t ≤ −3.1). If the same-day pop is
lookahead, the D+1 horizon is where it should vanish. Registered because the operator asked and
because the D+1 intraday horizon is genuinely untested in this project — not because a pass is
anticipated.

### 8.25D RESULTS — 0 of 4 PASS, and the registered instrument was biased (2026-10-08)

**Registered run** (equal-weighted EQ universe, the universe 8.25C froze). 731 authorized news
days, 274 bhavcopy days, **245 eligible signal-days**, 243 traded. Cost 41.5578 bps decides.

| cell | n | win% | gross bps | net@41.5578 | CI95 on net | rule |
|---|---|---|---|---|---|---|
| th=0.00 open_close D+1 | 243 | 30.0 | **+16.95** | −24.61 | [−39.29, −9.93] | FAIL |
| th=0.10 open_close D+1 | 175 | 30.3 | **+18.10** | −23.46 | [−41.38, −5.54] | FAIL (n<200) |
| th=0.00 close_close D+1 | 243 | 39.5 | **+20.49** | −21.07 | [−36.01, −6.13] | FAIL |
| th=0.10 close_close D+1 | 175 | 38.9 | **+17.45** | −24.11 | [−42.40, −5.82] | FAIL (n<200) |

**0 of 4 PASS.** As with Logic 2 the **gross is positive on every cell** (+16.95 … +20.49 bps) and
below the toll; at the measured 17.51 bps the cells are −0.56 … +2.98, i.e. break-even. The leg
split is **contra**rian: bullish breadth → next session −15.10 bps gross, bearish breadth →
+49.26 bps gross.

**The same-day control did NOT show the predicted inflation.** Same-day gross +5.28 (o2c) and
+12.74 (c2c) vs D+1 +16.95 and +20.49 — so the effect is *stronger* on D+1, the opposite of the
lookahead story that motivated the control (SPEC 8.25B-2). Recorded as a **negative result for
the diagnostic**: it does not confirm timestamp contamination here. It is also consistent with
plain attenuation (a mid-session stamp means much of day D's open→close precedes the news).

**Confound check (`news_attribution.py`) — the rival explanation is REFUTED, which is the useful
part.** The obvious objection was that news breadth merely restates day D's own market move, so
"fade bearish news" is really "buy after a down day".

| relationship | correlation |
|---|---|
| breadth signal_D vs market c2c on D | **+0.086** |
| breadth signal_D vs next-day o2c | +0.128 |
| market c2c on D vs next-day o2c | **−0.009** |

Breadth is **not** a proxy for the day's move, and there is **no short-term reversal** in this
sample at all (corr −0.009). Collapsed on one dimension at a time, breadth separates the next-day
outcome ~6× more strongly than the market's own sign (between-group SS **70,898 vs 11,285**). So
the effect is genuinely news-related, and the failure is **economic, not a confound**.

**But the registered instrument is biased, and this is the important finding.** Every quadrant of
the 2×2 was negative next-day o2c, which pointed at an unconditional drift rather than a signal.
Measuring it:

| universe (bhavcopy, 274 authorized days) | names/day | mean o2c | median o2c |
|---|---|---|---|
| all EQ | ~1,885 | **−30.49 bps** | −35.96 |
| TURNOVER_LACS ≥ 100 | ~1,416 | **−16.04** | −29.71 |
| TURNOVER_LACS ≥ 1000 | ~767 | **+9.68** | −7.75 |

Equal-weighting ~1,885 names including microcaps manufactures a **−30.5 bps/day open→close
drift** that shrinks to **+9.7 bps** once illiquid names are removed. A constant short of the
all-EQ basket would have grossed **+32.43 bps/day** — an apparently enormous edge that is purely
a microcap artifact. Against that baseline the registered signal's +16.95 is **−15.16 bps/day**:
worse than doing nothing but shorting, and *both* numbers are unusable.

**Post-hoc robustness run on the clean universe (TURNOVER_LACS ≥ 1000).** Declared post-hoc, not
a cell, and it does not decide anything:

| cell | n | win% | gross bps | net@41.5578 | CI95 on net | rule |
|---|---|---|---|---|---|---|
| th=0.00 open_close | 243 | 42.0 | +20.13 | −21.43 | [−37.15, −5.71] | FAIL |
| th=0.10 open_close | 175 | 41.7 | +20.84 | −20.72 | [−40.11, −1.32] | FAIL (n<200) |
| th=0.00 close_close | 243 | 47.3 | +24.39 | −17.17 | [−34.58, **+0.24**] | FAIL |
| th=0.10 close_close | 175 | 45.7 | +20.62 | −20.94 | [−42.36, +0.47] | FAIL (n<200) |

**Still 0 of 4 PASS** — no CI lower bound above zero. And the post-hoc run contains its own
disproof: the **leg split FLIPS** between universes. On all-EQ the *short* side made the money
(net +7.70) and the long side lost (−56.65); on the clean universe the *long* side makes it
(close_close net **+25.50**) and the short side loses (−60.19). A real directional signal cannot
reverse when you delete illiquid names; both readings are artifacts of their universe.

**CORRECTION, made in the completion check — the first version of this paragraph was wrong.**
It claimed the clean close_close result was "a 13-day 2023Q4 artifact". Re-measured with the
position actually applied, per quarter, that is false on both counts. Gross by quarter and leg,
clean universe, th=0.00 close_close:

| quarter | n | long gross | short gross | all gross | all net |
|---|---|---|---|---|---|
| 2023Q4 | **3** | +111.08 (n=3) | n/a | **+111.08** | +69.52 |
| 2024Q1 | 59 | +71.79 (n=29) | −5.05 (n=30) | **+32.72** | −8.84 |
| 2024Q2 | 59 | +69.62 (n=36) | −48.80 (n=23) | **+23.46** | −18.10 |
| 2024Q3 | 63 | +65.07 (n=25) | −32.30 (n=38) | **+6.34** | −35.22 |
| 2024Q4 | 59 | +56.29 (n=29) | +8.24 (n=30) | **+31.86** | −9.70 |
| **all** | **243** | +67.05 (n=122) | −18.63 (n=121) | **+24.39** | **−17.17** |

**Every quarter is positive in gross, and 2023Q4 is 3 trades, not 13.** Excluding 2023Q4 entirely
leaves **gross +23.31 (n=240, net −18.25)**. So this is *not* a bad-quarter artefact — it is the
Logic 2 pattern again: a **persistent gross edge that sits below the 41.5578 bps toll**, net-negative
in all four 2024 quarters.

**The long leg's large gross is mostly market beta, not news.** Its gross is +67.05, but on these
same 243 days the clean universe's **unconditional c2c is +42.94 bps** — that is simply being long
in 2024. Net of that drift the long leg retains only **+24.11 bps** gross — and its apparently
positive **+25.50 net** is *entirely* that drift plus noise: remove the toll and the drift and
the long-only leg is **−17.44 bps**. The long side is beta wearing a news costume. A long/short
sign position carries ~zero mean exposure, so the drift-free number is the **+24.39 gross** in the
table above, and that is the one that counts. Neither clears 41.5578.


**VERDICT.** Market-level news sentiment, registered and post-hoc, **fails to beat cost and fails
to beat a constant position**; the symbol-level version is **BLOCKED at 70 events**. Nothing is
implemented and nothing is wired into the live path. The most useful output of this study is
**negative knowledge about the instruments**: `data/news/items.jsonl` timestamps are mid-session
placeholders, `data/nse_bhav` equal-weighted open→close carries a −30 bps microcap drift, and the
prior `reaction.json` headline of +20.6 bps (t = 5.57) sits on a measurement window that contains
time before its own event stamp. Any future news study must fix all three first.

## §8.26 ORDER-FLOW STRATEGY SUITE — six strategies, pre-registered before any run (2026-10-08)

The operator supplied six coded specifications (S1/S2/S3 scalping, I1/I2/I3 intraday) and asked
for **all six**, not one. This is the pre-registration; it is written before any of the six
files exists or has run. Each strategy lives in its own directory as specified
(`backtest/s1/` … `backtest/i3/`) so a result can never be attributed to the wrong rule set.

### 8.26A The shared contract

- **Data.** `data/ohlcv_1m`, the **75 authorized symbols** (`backtest/../research/market_context/
  logic3_symbols.json`, reproduced independently in §8.24H). Window **2024-06-05 … 2024-12-31**;
  discovery **2024-06-05 … 2024-09-30**, held-out **2024-10-01 … 2024-12-31**. `DATA_CUTOFF`
  is enforced: no 2025+ bar is read (§1.1).
- **Execution.** Signals are read only from **completed** bars; entry at the **next bar's open**
  (§8.24A). Stop checked before target on the same bar; a level gapped through fills at the open
  (§8.3).
- **Costs.** The frozen toll **41.5578 bps round trip** (§8.22A: ₹1,00,000 notional at the model's
  own ₹50 Cr ADV, reproduced from `research/costs/cost_model.py`). Sensitivity: the measured
  **17.51 bps** (§8.22C). Only the frozen figure decides.
  **Note on the operator's "1 tick per fill":** the model's slippage term already carries a flat
  15 bps/leg plus market impact, so an added tick would double-count. The tick is therefore
  *inside* the 41.5578, not added to it, and this is declared rather than silently dropped.
- **Delta, and why it is an approximation.** No tick or depth feed is authorized for this window
  (the 1-second tape in §8.23 covers 2026 sessions only), so `delta` is the operator's own
  fallback: the **tick rule** (close > prior close → +volume, < → −volume, = → 0), and `CD` its
  session running total. Every delta-dependent rule below is therefore a proxy for real
  order-flow imbalance, and that limits how much any PASS could mean.
- **"Nifty" is a proxy.** There is no authorized index 1-minute store. Every rule that refers to
  Nifty uses the **equal-weighted authorized 75-symbol basket** on 1m bars, declared here.
- **Regime labels.** `trend day` := basket open→close |return| ≥ 0.5%; `range day` := below that.
  Frozen before running, because S2 and S3 both depend on a regime gate.
- **PASS/FAIL.** §8.24B unchanged — n ≥ 200, net > 0 at 41.5578 bps, 95% CI lower bound > 0,
  positive in the majority of quarters present **and** on both up and down days — so these results
  are directly comparable to §8.24 and §8.25. A FAIL is **not** re-tuned (§6.2). Held-out is run
  **once**, only for a cell that passed discovery (§8.24B rule 5).

### 8.26B Declared grids — every cell reported, nothing outside these is run

| id | strategy | swept parameters | cells |
|---|---|---|---|
| **S1** | Fibonacci pullback + delta confirmation | retrace zone **{38.2–50%, 50–61.8%}** | 2 |
| **S2** | Exhaustion reversal (short) | run-up **{1%, 2%}** × time stop **{15, 30} min** | 4 |
| **S3** | Absorption at VWAP/POC | volume multiple **{2.0, 3.0}×** × time stop **{20, 40} min** | 4 |
| **I1** | Opening-range order flow continuation | volume multiple **{1.5, 2.0}×** × target **{1×, 2×} range** | 4 |
| **I2** | News shock, then confirmation | — **BLOCKED**, see 8.26C | 0 |
| **I3** | Trend pullback + volume-profile confluence | none — the operator gave fixed values | 1 |

All other parameters are fixed at the operator's stated values and are **not** swept: S1 stop =
min(61.8% level, impulse low), time stop 15 min; S2 stop = run's highest high, R:R ≥ 1:1.2;
S3 stop = absorption bar extreme, R:R ≥ 1:1.2; I1 stop = opening-range midpoint, scale 50% at
target 1; I3 stop = min(78.6%, leg low). Entry windows: no entries 09:15–09:25 or after 15:00.

### 8.26C I2 IS DECLARED BLOCKED, before running

I2 requires *"a gap of ≥ 1% vs prior close within 30 minutes of a labeled event"*. §8.25B-1
measured that **97.9% of authorized news items carry a placeholder timestamp** of exactly 12:30 or
13:30 IST — and that the defect is **systemic, not historical** (98.6% of 2025 items, 86.8% of
2026). The phrase "within 30 minutes of a labeled event" is therefore not computable: the store
does not know when an event happened. §8.25B-3 adds that only **70** (day, symbol) events survive
into this corpus at all.

**I2 is not run.** The news-agnostic half of the rule (gap → hold → continuation) would be a
*different, unregistered* strategy, so it is not substituted. I2 becomes runnable when the
harvest records true publication times (§8.25D).

### 8.26D Stated up front, honestly

The operator's own framing is correct: *"everyone can see the same candles, so the edge is small
and has to be proven in a backtest."* Three prior results set expectations low: §8.24 found 0 of
24 cells pass, §8.22C measured the true spread at 17.51 bps against a 41.5578 bps modelled toll,
and §8.25 found news adds no intraday edge. Also relevant: the operator's I1 note says a prior run
showed *"+13 bp net on 79 trades with a CI crossing zero"* — this suite re-tests I1 fresh on the
registered window and does **not** treat that prior number as evidence.

### 8.26E RESULTS - all 15 cells, discovery (REGENERATED 2026-10-08 after the 8.26F fix)

Window 2024-06-05 .. 2024-09-30, **73 of 75 symbols** usable, **all 81 sessions** regime-labelled
(the pre-fix version of this section had only 20 - see 8.26F). Cost **41.5578 bps** decides.
This table is generated from `.freebuff/suite_disc_v2.log`, not transcribed by hand.

| id | cell | n | win% | gross bps | net bps | CI95 on net | rule |
|---|---|---|---|---|---|---|---|
| S1 Fibonacci pullback | `zone=38.2-50` | 1110 | 4.9 | -0.14 | -41.69 | [-43.03, -40.36] | FAIL |
| S1 Fibonacci pullback | `zone=50-61.8` | 2145 | 3.8 | -2.72 | -44.27 | [-45.19, -43.36] | FAIL |
| S2 exhaustion reversal | `runup=1% N=15` | 26 | 23.1 | +3.43 | -38.12 | [-55.99, -20.25] | n<200 |
| S2 exhaustion reversal | `runup=1% N=30` | 26 | 23.1 | +3.18 | -38.38 | [-56.25, -20.50] | n<200 |
| S2 exhaustion reversal | `runup=2% N=15` | 4 | 50.0 | +22.02 | -19.54 | [-158.19, +119.11] | n<200 |
| S2 exhaustion reversal | `runup=2% N=30` | 4 | 50.0 | +22.02 | -19.54 | [-158.19, +119.11] | n<200 |
| S3 absorption at VWAP/POC | `vol=2.0x N=20` | 112 | 5.4 | -2.21 | -43.77 | [-47.83, -39.71] | n<200 |
| S3 absorption at VWAP/POC | `vol=2.0x N=40` | 112 | 3.6 | -2.63 | -44.19 | [-48.15, -40.23] | n<200 |
| S3 absorption at VWAP/POC | `vol=3.0x N=20` | 44 | 4.5 | -2.69 | -44.25 | [-51.25, -37.24] | n<200 |
| S3 absorption at VWAP/POC | `vol=3.0x N=40` | 44 | 4.5 | -1.63 | -43.19 | [-50.38, -36.00] | n<200 |
| I1 opening-range order flow | `vol=1.5x target=1x` | 1821 | 32.1 | -0.01 | -41.57 | [-46.60, -36.54] | FAIL |
| I1 opening-range order flow | `vol=1.5x target=2x` | 2029 | 33.1 | +0.45 | -41.11 | [-46.69, -35.52] | FAIL |
| I1 opening-range order flow | `vol=2.0x target=1x` | 1963 | 33.1 | +3.52 | -38.04 | [-43.05, -33.03] | FAIL |
| I1 opening-range order flow | `vol=2.0x target=2x` | 1965 | 33.2 | +0.77 | -40.79 | [-46.48, -35.09] | FAIL |
| I3 trend pullback + VP confluence | `I3 registered` | 70 | 12.9 | +0.66 | -40.90 | [-51.35, -30.45] | n<200 |

| id | cells | PASS | powered (n>=200) | verdict |
|---|---|---|---|---|
| S1 | 2 | **0** | yes (1,110 / 2,145) | FAIL - gross ~0 |
| S2 | 4 | **0** | no (26 / 26 / 4 / 4) | UNDERPOWERED |
| S3 | 4 | **0** | no (112 / 112 / 44 / 44) | UNDERPOWERED |
| I1 | 4 | **0** | yes (1,821 / 2,029 / 1,963 / 1,965) | FAIL on cost (see 8.26F correction) |
| I3 | 1 | **0** | no (70) | FAIL, no longer proxy-limited (8.26F) |

**15 cells, 0 PASS.** Nothing is promoted; nothing is wired into any live path. No held-out run was made, because SPEC 8.24B rule 5 authorises the held-out set only for a cell that passed discovery.

**The decisive fact is the size of the gross edge, not the toll.** 8 of the 15 cells are gross-positive before any cost, but only 3 of those clears n>=200, and the largest gross edge on any properly-powered cell is **vol=2.0x target=1x at +3.52 bps on 1,963 trades** - against a toll of 41.5578 bps. The largest gross anywhere in the suite is runup=2% N=15 at +22.02 bps on **4 trades**, which is the lure the pass threshold exists to reject.

**11475 of the 11475 trades in the suite are charged 41.5578 bps each.** At that toll a 1:1 target/stop needs a 56.9% win rate to break even; the best measured win rate on a powered cell here is 33.2%. That is the wall, and 8.26F shows the target size and the toll are the only levers that move it.

**Corrected by 8.26F:** the first version of this table presented I1 `vol=1.5x target=2x` as the suite's only full-power positive gross (+19.76 bps on 206 trades). It is **+0.45 bps on 2029 trades** once the basket covers every session. The positive gross was a coverage artifact, and the earlier explanation of it ("a real edge too small to pay the toll") is retracted. The same defect explains I3, whose earlier n=8 was attributed to a weak proxy gate; it is n=70.

**Regime.** Every trade day now carries a real SPEC 8.26A label (38 trend / 43 range sessions). The up/down-day split printed by the runs is the r4 component of the pass rule; because every cell is net-negative on both, r4 could never have passed, so no verdict turns on the regime label - but the label itself was wrong before 8.26F and is now correct.


### 8.26F A DEFECT IN THE "NIFTY" BASKET PROXY, AND THE CORRECTION IT FORCES (2026-10-08)

`basket()` built the declared Nifty stand-in (SPEC 8.26A) as the **intersection of every authorized symbol's minute set** - `set.intersection(*sets)` over ~73 symbols. Only the **20 of 81** discovery sessions where every symbol happened to share the same minutes survived. Two silent harms followed.

**1. A missing day read as a failed gate, not as missing data.** `basket_up_at()` and `basket_above_or_high()` return `False` when a day has no basket entry, so I1 and I3 were rejected on 75 of 81 sessions for *data-availability* reasons, and the result was attributed to their rules. I1 fires on 2,029 trades across all 81 sessions at **+0.45 bps gross**, not 206 trades at +19.76. I3 is n=70, not n=8.

**2. The regime split silently mislabelled.** `regime.get(day, {}).get('trend')` returns `None` for an unlabelled day, which is falsy, so 74-93% of S1/S2/S3 trades were counted as **range days**. The trend/range columns in the first version of the five strategy READMEs are void and have been regenerated.

**The fix, and why it cannot recur.** `basket()` now requires a **quorum** - a minute needs at least 50% of the day's symbols (minimum 5) rather than all of them - and the basket covers all 81 sessions (38 trend / 43 range). `report_fix.py` now **refuses to write** a regime split containing an unlabelled day, and `backtest/verify_trades.py` checks every published number against the raw trades independently and exits non-zero on any disagreement. The lesson is the general one: a missing value must never default to a plausible category.

**Corrections at a glance** (first 8.26E -> corrected):

| cell | n (before -> after) | gross bps (before -> after) |
|---|---|---|
| I1 `vol=1.5x target=1x` | 115 -> 1,821 | -0.74 -> -0.01 |
| I1 `vol=1.5x target=2x` | 206 -> 2,029 | **+19.76 -> +0.45** |
| I1 `vol=2.0x target=1x` | 199 -> 1,963 | +10.80 -> +3.52 |
| I1 `vol=2.0x target=2x` | 199 -> 1,965 | +17.03 -> +0.77 |
| I3 `I3 registered` | 8 -> 70 | -1.35 -> +0.66 |
| S2 (all four cells) | 61/61/7/7 -> 26/26/4/4 | gate now applies on every session |
| S1, S3 | unchanged | unchanged - their signals never used the basket |

**Two claims are RETRACTED:** that I1's result was "a real edge too small to pay the toll" (it was a coverage artifact), and that I3 was "proxy-limited" (same defect). **The verdict is unchanged: 15 cells, 0 PASS.**

Superseded artifact: `.freebuff/suite_disc_v1.log` (the 20-session run). The deciding run is `.freebuff/suite_disc_v2.log`.
### 8.27 F1 - FOOTPRINT-DELTA SCALPER (PRE-REGISTRATION, written BEFORE any code)

This section is frozen before a line of F1 exists. Every threshold, grid and rule below is
declared now so that a later result cannot be argued into a pass by moving one of them. If F1
fails, that is the finding; it is not a prompt to re-tune (SPEC 6.2).

#### 8.27A Data and split

* Source: the recorded tick tapes `data/orderflow/ticks-2026-*.jsonl`, field schema per
  `strategies/orderflow/tickCapture.js`: `t` epoch ms, `s` symbol, `p` last trade price, `q` last trade
  qty, `v` cumulative traded volume today, `bq` **totalBuyQuantity**, `sq`
  **totalSellQuantity**, and (one-sided per record) `bid`/`bidq` or `ask`/`askq`.
* Sessions, in order: 2026-09-28, 09-29, 09-30, 10-01, 10-05, 10-06, 10-07, 10-08.
* **Discovery** = the first five (09-28, 09-29, 09-30, 10-01, 10-05).
  **Held-out** = the last three (10-06, 10-07, 10-08).
* **Nothing in discovery selection may look at held-out.** The one session already known to
  have a positive gross (10-06) sits in **held-out precisely so it cannot contaminate
  selection.** It is used once, at the end, to confirm or refute.
* A session with fewer than 20 usable 5m bars for a symbol is excluded for that symbol and
  the exclusion is reported, never silently filled.

#### 8.27B Universe (pre-registered rule, no hand-picking)

A symbol is tradable if, across the discovery sessions: (a) median daily turnover
(`p x delta v` summed) is **>= Rs 20 Cr**; (b) the tape carries both `bq` and `sq` for
**>= 50%** of its records; (c) it has bars in **both** the discovery and held-out sets.

The two index tokens (`99926000`, `99926009`) are **context only**: they carry no traded
volume (`v` stays 0), so they have no footprint and cannot be traded. They are used solely for
the trend/range regime label in 8.27G. This is a declared limitation of the tape, not a choice.

#### 8.27C Footprint delta - the "big buyers vs big sellers" measurement

Reconstructed per symbol from the tape, exactly as the operator's footprint chart shows it:

1. **Orientation.** `bid`/`ask` labels on this tape are swapped (SPEC 8.22B). Orientation is
   re-derived here and **must** be validated by the sign test in 8.27E before any use; if it
   cannot be resolved, the flow legs are void and F1 reports BLOCKED rather than guessing.
2. **Quote book.** Carry the last known bid and the last known ask forward **independently**
   (they arrive one side per record).
3. **Aggressor.** For each trade at price `p`, qty `q`: `p >= ask` -> **buy-initiated**;
   `p <= bid` -> **sell-initiated**; inside the spread -> tick rule (`p` vs previous `p`;
   on equality carry the previous side).
4. **Per traded price level, per 5m bar:** buy-initiated volume and sell-initiated volume.
   **Bar delta = buy - sell. Bar total = buy + sell.** The **heaviest level = the bar POC**
   (the operator's highlighted row).
5. **Traded volume** also cross-checked against `delta v` (cumulative volume differences), and
   the two must agree within 2%; a larger gap marks the bar unusable.

#### 8.27D Location

Session (intraday) volume profile over traded prices: **POC** = the heaviest price level;
**value area** = the smallest contiguous set of levels covering >= 70% of session volume, giving
**VAH/VAL**. Session **VWAP** up to the current bar. All three are computed from trades only,
using no held-out information.

#### 8.27E Participation thresholds (grid fixed now)

* `vol_mult` in **{1.5, 2.0, 3.0}**: bar total >= vol_mult x the rolling median total of the
  previous 20 bars of the same symbol.
* `flow_theta` in **{0.0, 0.10, 0.20}**: flow imbalance `FI = (buy - sell) / (buy + sell)`.
* `book_theta` in **{0.0, 0.10, 0.20}**: book imbalance `BI = (bq - sq) / (bq + sq)` at the
  bar's last tick.
* Every cell of the grid is reported. No cell is chosen after seeing results.

#### 8.27F Chart patterns - ALL of them, each scored separately

Strict predicates on the signal bar (`B` = |close-open|, `R` = high-low, `U` = high-max(o,c),
`L` = min(o,c)-low), each also classified bull/bear; the operator's point is that a single doji
must not stand in for "the pattern":

| id | predicate |
|---|---|
| `marubozu` | R > 0 and B/R >= 0.90 |
| `doji` | R > 0 and B/R <= 0.10 |
| `hammer` | L >= 2B and U <= 0.30B (bull) |
| `shooting_star` | U >= 2B and L <= 0.30B (bear) |
| `engulf` | body of the bar engulfs the prior bar's body, and opposite in direction to it |
| `inside_bar` | high <= prior high and low >= prior low |
| `outside_bar` | high > prior high and low < prior low |
| `pin_bar` | (U >= 0.60R and U >= 2B) bear / (L >= 0.60R and L >= 2B) bull |

#### 8.27G Regime label

A session is a **trend day** if the equal-weighted authorized basket's open-to-close move
exceeds **0.5%**, else a **range day** (same definition as SPEC 8.26A). The index tokens are
used for context; the basket rule is the fallback if index coverage is short.

#### 8.27H Trade rules (the operator's specification, verbatim in intent)

* Signals come from **completed** 5m bars only; entry at the **next bar's open**.
* **SHORT** when: bar total >= `vol_mult` x median, **and** `FI <= -flow_theta` (seller-driven),
  **and** `BI <= -book_theta`, **and** price at or **above the session POC** (upper value
  area), **and** the bar carries a **bearish** pattern from 8.27F.
* **LONG** is the exact mirror (buyer-driven, at or below POC / lower value area, bullish
  pattern).
* **Stop loss = the far side of the signal candle** (the operator's "sl at top of candle": for
  a short, the signal bar's **high**; for a long, its **low**).
* **Target = the session POC** in the profitable direction; if the POC is on the wrong side of
  entry, the next volume node beyond it is used.
* **Dynamic exit:** if a bar closes with an **opposite** big-flow event (a big buyer bar while
  short, or a big seller bar while long), exit at the following bar's open. The operator's
  "observe big buyers coming when we sell, so we book".
* **Hard rules:** flat by session close (15:30); a signal whose stop distance is below
  **5 bps** or above **2%** is skipped as unmeasurable, and the skip count is reported.

#### 8.27I Cost - the measured toll decides (operator decision, 2026-10-08)

* **Primary:** `toll(symbol) = median_relative_spread_bps(symbol) + impact 2.0 + statutory
  9.5578`, where the spread is measured on this tape after the 8.27C orientation fix. This is
  the same construction as SPEC 8.22C, applied per symbol on the same data.
* **Secondary:** the frozen **41.5578 bps** (SPEC 8.22A) is reported on every cell alongside.
* Both columns are always shown; the primary decides PASS/FAIL.

#### 8.27J What is reported

Per cell **and per session**: n, win%, avg win, avg loss, net at the measured toll, net at the
frozen toll, CI95 on net, max DD, the POC-hit rate, mean MFE and MAE, and the count of signals
skipped by 8.27H. Plus a **pattern x location x delta** table so each pattern is scored on its
own, and the target-sensitivity curve from the geometry pass.

#### 8.27K PASS rule (frozen)

SPEC 8.24B adapted only where the window makes a clause meaningless, and the adaptation is
declared here rather than chosen later:

* `n >= 200`, `net > 0` at the **measured** toll, 95% CI lower bound `> 0`;
* **positive on both trend and range sessions**, and on a **majority of the eight sessions**.
* The quarters clause of 8.24B is **replaced** by that session clause: eight sessions span no
  meaningful quarter, so requiring quarters would be meaningless.
* A cell that passes discovery is then run **once** on held-out; only a held-out pass is
  reported as a pass.

#### 8.27L Known limits, declared before the result

* Eight sessions only; the aggressor side is **inferred by rule, never recorded**.
* The tape is best-five depth but only level 1 is usable here, so any measured spread is a
  **floor** on execution cost, not the full cost.
* A large order walks the book (SPEC 8.22D: a Rs 1,00,000 order exceeds the touch ~89% of the
  time), which this study cannot price.
* Therefore a pass here means **"the price/volume/book skeleton works"**, never "this is
  proven order flow", and never "this is tradeable size".
### 8.27M AMENDMENT 1 - data availability, written BEFORE any F1 result

SPEC 8.27A declared eight sessions with discovery = the first five. That split is **impossible
to execute as written**, and the reason is measured rather than assumed:

| session | records | lines carrying `bid` | `ask` | both `bq` and `sq` | usable for a footprint? |
|---|---|---|---|---|---|
| 2026-09-28 | 3,623,040 | **0** | **0** | 95.1% | no - no quote side at all |
| 2026-09-29 | 4,466,164 | **0** | **0** | 95.7% | no |
| 2026-09-30 | 5,522,980 | **0** | **0** | 96.7% | no |
| 2026-10-01 | 2,522,534 | **0** | **0** | 88.8% | no |
| 2026-10-05 | 77,155 | 140 (0.2%) | 89 (0.2%) | 81.7% | no - degenerate, and its 240 quote pairs show a 8,964 bps gap |
| 2026-10-06 | 3,368,620 | 2,931,863 | 2,918,374 | 85.9% | **yes** |
| 2026-10-07 | 8,294,930 | 7,732,288 | 7,714,130 | 92.6% | **yes** |
| 2026-10-08 | 2,210,361 | 2,088,169 | 2,086,745 | 94.4% | **yes** |

The tape's own recorder (`strategies/orderflow/tickCapture.js`) states that the feed only parses the
best-five quote fields **in a required subscription mode**; the first four tapes were captured
without it. So "buy-initiated at the ask vs sell-initiated at the bid" - the operator's actual
mechanism - **cannot be computed** on 09-28..10-01.

**Amendment (before any result exists):**

* **Primary, quote-bearing:** `2026-10-06`, `2026-10-07`, `2026-10-08`. This is the only set on
  which the declared footprint delta and the measured toll (8.27I) are computable.
  * **Discovery** = `2026-10-06`, `2026-10-07`. **Held-out** = `2026-10-08`.
* **Secondary, tick-rule only:** `2026-09-28` .. `2026-10-01`. No quote rule is possible, so the
  delta there is the weaker tick-rule proxy only. Reported **separately**, never pooled with the
  primary set, and never used to select anything.
* **Excluded:** `2026-10-05` - 77,155 records and quotes in 0.2% of them; reported as excluded.
* The universe rule (8.27B) is applied to the **primary** sessions: a symbol must trade in all
  three, clear the turnover floor, and carry `bq`+`sq` in >= 50% of its records.
* The measured toll (8.27I) is computed from the primary sessions only, since spreads need quotes.

**Disclosure.** The aggregate order-book-imbalance test already on disk (`.freebuff/obi_days.log`)
recorded `2026-10-06` as gross-positive on a *different* measure (bar-level tick-rule delta).
That session is now a **discovery** session, so I am recording that I already knew it was
favourable on a related measure before choosing this split. Nothing was tuned to it - the
thresholds in 8.27E and the rules in 8.27H are unchanged - and `2026-10-08` is the held-out
session that decides.

**What is NOT amended:** the thresholds (8.27E), the pattern set (8.27F), the trade rules
(8.27H), the cost construction (8.27I) and the pass rule (8.27K). Only the session set moved,
and only because two thirds of the declared sessions physically lack the fields the mechanism
requires.

### 8.27N F1 RESULTS - footprint-delta scalper, discovery (2026-10-08)

Run: `python backtest/f1/flow_scalper.py --split discovery`. Sessions 2026-10-06, 2026-10-07. 134 symbols passed the 8.27B universe rule (102 usable on 10-06, 134 on 10-07). Measured toll decides; frozen toll shown beside it.

**Verdict: 0 of 27 cells PASS. The study is UNDERPOWERED, not proven negative.**

The pre-registered pass rule (8.27K) requires n>=200. The largest cell reaches **n=94**, and collapsing the overlapping cells to distinct signals leaves only **94 unique events** across the two discovery sessions - **106 short of the requirement**. JSON and trade files AGREE.

| cell (vol_mult|flow|book) | n | win% | net@measured | CI95 | net@frozen |
|---|---|---|---|---|---|
| `1.5|0.00|0.00` | 94 | 27.7 | -12.06 | [-16.97, -7.15] | -39.43 |
| `1.5|0.10|0.00` | 76 | 28.9 | -11.55 | [-17.15, -5.95] | -38.87 |
| `2|0.00|0.00` | 61 | 31.1 | -10.66 | [-17.40, -3.92] | -38.03 |
| `1.5|0.20|0.00` | 57 | 28.1 | -12.48 | [-18.85, -6.11] | -39.74 |
| `2|0.10|0.00` | 50 | 34.0 | -8.91 | [-16.71, -1.10] | -36.13 |
| `1.5|0.00|0.10` | 49 | 30.6 | -11.59 | [-18.27, -4.90] | -38.94 |
| `1.5|0.10|0.10` | 37 | 32.4 | -10.49 | [-18.17, -2.81] | -37.78 |
| `2|0.20|0.00` | 37 | 35.1 | -9.38 | [-18.19, -0.57] | -36.49 |
| `2|0.00|0.10` | 32 | 31.2 | -10.81 | [-20.16, -1.47] | -38.18 |
| `1.5|0.00|0.20` | 27 | 22.2 | -15.86 | [-25.08, -6.64] | -43.09 |
| `1.5|0.20|0.10` | 25 | 28.0 | -12.26 | [-21.49, -3.03] | -39.50 |
| `2|0.10|0.10` | 25 | 36.0 | -7.39 | [-18.43, +3.65] | -34.59 |

Best-powered cell `1.5|0.00|0.00`: n=94, gross +2.12 bps, net -12.06 bps at the measured toll, net -39.43 at the frozen toll.

#### Unique signals (the number that matters)

Cells overlap by construction: one signal satisfies many threshold combos. Counting each signal once - `(symbol, session, side, bar)` - gives:

| slice | n | net@measured | CI95 | win% |
|---|---|---|---|---|
| ALL unique | 94 | -12.06 | [-16.97, -7.15] | 27.7 |
| side=long | 51 | -10.42 | [-16.89, -3.94] | 29.4 |
| side=short | 43 | -14.01 | [-21.76, -6.26] | 25.6 |

Exit mix: stop 41, target 25, opposite-flow 18, session-close 9, opposite-flow-close 1.

#### Every pattern, scored on its own (the operator's "compare all past")

| pattern | n (unique) | net@measured | CI95 | win% |
|---|---|---|---|---|
| `pin_bar-bull` | 27 | -9.17 | [-18.25, -0.08] | 33.3 |
| `pin_bar-bear` | 22 | -17.90 | [-30.01, -5.79] | 18.2 |
| `engulf-bull` | 22 | -13.31 | [-22.69, -3.93] | 27.3 |
| `engulf-bear` | 20 | -12.95 | [-24.34, -1.57] | 30.0 |
| `shooting_star` | 7 | -16.03 | [-39.90, +7.84] | 14.3 |
| `hammer` | 7 | +1.77 | [-29.23, +32.78] | 57.1 |
| `marubozu-bear` | 7 | -4.07 | [-26.84, +18.70] | 42.9 |
| `marubozu-bull` | 5 | +2.07 | [-36.59, +40.73] | 40.0 |

The only positive slices are `hammer` (n=7, +1.77) and `marubozu-bull` (n=5, +2.07). Both carry confidence intervals spanning tens of bps, so neither is distinguishable from noise. **Reporting note:** pooling the overlapping cells would have shown `hammer` at n=71 and +18.35 bps; that number is an artifact of counting one signal once per cell and is not used.

#### Geometry: no target size clears the toll

`need% = 0.5 + toll/(2 x target)`. Against the mean measured toll actually charged on these trades (14.33 bps), the achieved win rate is below the requirement at every target:

| target bps | win% achieved | need% @measured | net@measured |
|---|---|---|---|
| 50 | 44.7 | 64.2 | -12.14 |
| 100 | 44.7 | 57.1 | -11.57 |
| 150 | 44.7 | 54.7 | -11.04 |
| 200 | 44.7 | 53.5 | -10.50 |
| 300 | 44.7 | 52.4 | -12.06 |
| 500 | 44.7 | 51.4 | -12.06 |

Raising the target improves the gross (about +4 bps at 100 bps) but never reaches the toll. **The signal set is too rare and too small an edge for the measured cost.**

#### Per session (gross, before cost)

| session | n (rows) | gross | win(gross>0) |
|---|---|---|---|
| 2026-10-06 | 323 | -4.01 | 23.2 |
| 2026-10-07 | 463 | +8.42 | 61.8 |

#### Held-out

Per 8.27K, held-out is run only for a cell that passes discovery. **No cell passed, so 2026-10-08 was not used.** It remains unused and available for a future pre-registered test; spending it here would destroy the only uncontaminated session left.

#### Declared limitations

* Only **three** sessions carry quotes at all (8.27M); 09-28..10-01 have no `bid`/`ask` fields, so the real footprint mechanism cannot run on them and they were not pooled.
* 10-06 is a partial capture: 32 of 134 symbols carried only 19 bars and were excluded.
* The aggressor side is inferred by rule, never recorded; level-1 only, so the measured spread is a floor on execution cost and a large order would walk the book.
* 94 unique signals in two sessions is a small sample; the CIs above are wide enough that nothing here should be read as settled.

#### What this says about the mechanism, plainly

The mechanism the operator described - a big, one-sided bar at a volume level with the matching candle - **does fire, on both sides, with the right exit behaviour**. It is not broken. But the conjunction is **rare** (94 events in two sessions from 134 symbols), the gross edge is **small** (a few bps), and the measured toll (about 14 bps on the names that traded) is larger still. The one lead worth a future pre-registered test is the **long side with a `hammer`**, which is positive but on 7 observations - a lead, not a result.
#### Validation: my reconstruction vs the project's own classifier

`python backtest/tapeflow.py check` compares my rebuilt 5m bars against the pre-computed
`bar` records in `data/orderflow/replay-*.jsonl`. Two things had to be right before the
comparison meant anything, and the first attempt got one of them wrong and was caught:

1. **The reference bar is 1-MINUTE, not 5.** `orderflow/footprint.js` buckets on `BAR_MS`.
   Comparing directly showed a 5.13x volume ratio (284,586 vs 55,519 shares on KOTAKBANK) that
   was purely a bar-size mismatch, not lost volume. The check now aggregates the reference 1m
   bars into my 5m buckets first.
2. **The reference weights a zero-quantity tick as 1** (`footprint.js: row.q > 0 ? row.q : 1`)
   and adds an `exchange-qty` rule (the delta of `bq` vs `sq`) that **SPEC 8.27C does not
   declare**.

Result on the only overlap available - the replay set covers 09-28..10-01 and my caches cover
10-06..10-08, so 2026-09-28 is the sole shared session:

| check | result |
|---|---|
| comparable 5m bars | 4,741 |
| volume within 5% of the reference | **4,634 (97.7%)** |
| delta sign agreement | **3,505 (73.9%)** |

The volume agreement validates the bar building and the traded-quantity accumulation. The 26%
delta disagreement is **attributable to the declared classifier difference**: 09-28 carries no
`bid`/`ask` field at all, so my 8.27C path falls back to the tick rule alone, while the reference
uses the exchange-quantity rule first. I did **not** add that rule after the fact - changing a
classifier after seeing results is the tuning the pre-registration exists to prevent. On
10-06/07/08, where the quote rule is available and is the primary path, there is no replay file
to compare against, so the quote-rule path itself is **not** independently cross-checked. That is
a limitation, stated rather than glossed.

### 8.27O F1 ON THE LIVE FEED - implementation and defects found

Purpose. 8.27N measured F1 on recorded tape. This section records the port of the same mechanism
onto the live Angel feed, so the values reported by the running system can be read against the
research numbers instead of being a separate, unverifiable claim.

Files. orderflow/f1Live.js evaluates; orderflow/f1ParityVerify.js is the acceptance test (replays
the DISCOVERY tapes through the live module and requires agreement on signals, entry/exit prices,
gross bps AND exit reason); orderflow/f1LiveScoreboard.js prints the live module's per-cell table;
orderflow/f1ReplayCheck.js is the signal-level cross-check; test/f1LiveWiring.test.js drives the
real socket -> armCapture -> tickCapture -> f1Live composition over a synthetic feed.

Wiring. Server.js builds the evaluator and hands it to armCapture as `onRow`, so it consumes the
exact row object tickCapture.record() stored. It is armed only when GB_F1_LIVE=1 (separate from
GB_TICK_CAPTURE=1), it is PASSIVE - it journals and scores, and places no order - and it is NEVER
attached to the raw socket 'tick' event. Live values land in data/orderflow/f1-live-<day>.jsonl;
replays write to data/orderflow/replay/ so a replayed session can never be read as a captured one
(test/f1LiveGuard.test.js pins all three properties).

VERIFIED. node orderflow/f1ParityVerify.js - 2026-10-06: 323/323 trades reproduced, 0 missed, 0
invented, 0 gross-bps mismatches (max |diff| 4.9e-7), 0 exit-reason mismatches. 2026-10-07:
463/463, same result. Both discovery sessions PASS. 2026-10-08 stays unused (8.27K). The live
module's own per-cell table on both discovery sessions reproduces 8.27N's numbers exactly, e.g.
1.5|0.00|0.00 n=94 gross +2.12 - the same 94 trades and the same average.

DEFECTS FOUND DURING THE PORT (each one silently produces a WRONG number, not a crash).

D1. Wall-clock session gate mislabelled a final-bar exit. flow_scalper's `k == len(bars) - 1`
means "the last bar THIS SYMBOL traded", not "a bar near 15:25". The port used a fixed 15:25
threshold, so a symbol whose tape stops at 15:20 (DRREDDY 10-06 bar 71) had its opposite-flow
exit labelled `session-close`. Exit price identical; the label was wrong. Now resolved at
settlement from the pending flag.

D2. Opposite-flow test too loose. `fi > 0` instead of the cell's own `fi * want >= ft`, and it was
evaluated on the entry bar. 55 of 323 trades exited early that research held to a stop or target.
Signal parity stayed at 100% while the MONEY did not - which is why the acceptance test compares
the money, not the signals.

D3. Bars sealed a bar too early. A bar was finalised on the first tick of the NEXT bar and every
later tick stamped inside it was dropped, deleting the tail of a symbol's late-session bars
(ASHOKLEY 10-07 bar 71: 33,392 of 42,749 volume) and moving signals. Measured: every late tick is
exactly one bar late (max lag 1 on all ten symbols), so a ONE-BAR settle window is exactly
sufficient. The offline path never saw this because it buckets all ticks into a dict and sorts at
the end.

D4. The live wiring fed the evaluator the WRONG OBJECT. The socket emits {token,
lastTradedPrice, lastTradedQuantity, exchangeTimestamp, ...}; the evaluator reads {t, s, p, q, v,
bq, sq}. Attaching it to angel.on('tick') makes every field undefined, so it returns on every tick
and reports ZERO bars, ZERO signals - indistinguishable from a quiet market. Compounded by
tickCapture.record() returning a row WITHOUT `s` even though the persisted line had it (the parity
harness reads the FILE, so it could never see this). Both are now closed: the evaluator is fed via
armCapture's onRow hook, and record() returns a self-describing row.

LIMITATION. D4 is the reason test/f1LiveWiring.test.js exists and asserts that the socket-attached
form records nothing. The parity harness proves the evaluator matches research; it cannot prove the
wiring delivers anything, because it replays the file where every field is present. Only the
composition test covers that gap.

LIVE VALUES are not yet claimed from a captured session. The market was closed when this was
written; the numbers above are the live module's values on recorded tape. A genuinely live run
requires GB_TICK_CAPTURE=1 with GB_F1_LIVE=1 for a full session, and its journal is the artifact to
read.

D5. Excursions floored at -Infinity instead of zero. `mfe`/`mae` are SIGNED per-bar readings, and
flow_scalper.simulate seeds them at `mfe = mae = 0.0`. The port seeded them at -Infinity, so a bar
that only moved favourably kept its negative "adverse" reading: ASIANPAINT 10-07 bar 71 reported
mae 0.0000 in the research file and -17.7590 in the live module. Invisible on `stop` and `target`
trades (those touched an extreme, so the running max dominates either way) and on most of 10-06; it
showed up on monotone winners riding to the session close - 12 of 138 `session-close` trades on
10-07. It feeds the 8.27J geometry report only, never a signal or an exit, which is why signal
parity stayed perfect while the number was wrong. Fixed, and the acceptance test now FAILS on it
(10-07 reports `mae: 12, mfe: 3` when re-introduced).

COLUMN COVERAGE - what the acceptance test actually checks. It previously compared only the exit
price, the exit REASON and gross bps; that is how D5 survived a "PASS". It now also compares mfe,
mae, risk_bps, tgt_bps, fi and bi, against a tolerance of 2e-4 because the trade CSVs are written
to 4 decimal places and tighter would flag the file's own precision rather than the code.

ONE COLUMN IS NOT COMPARABLE, BY CONSTRUCTION. `net_meas` differs on every trade (js minus py
between -1.20 and +1.37 bps, median -0.27). This is not a defect: research computes the measured
toll as `symbol_tolls(session)` - the median relative spread over the symbol's WHOLE session,
including bars that had not happened yet at entry - while the live module can only use the causal
trailing-20-bar spread as of entry, which is what a live reader actually has. The live number is
the honest one and the two will never agree; `net_frozen` is the column that means the same thing
on both sides, and it is EXACT (max |diff| 4.9e-7) on both discovery sessions. Any live
net@measured figure must therefore be read as a live-only quantity, never as a reproduction of
8.27N's net@measured column.

### 8.27P F1 HELD-OUT RUN (2026-10-08) - out of sample

Run: `python backtest/f1/flow_scalper.py --split heldout`. One session, 134 symbols, basket o2c
-0.773% (TREND day). Measured toll median **25.65 bps**, against ~14 bps on discovery - a trend day
costs roughly twice as much to cross.

**Verdict: 0 of 27 cells PASS. Every cell is negative at both tolls.** Largest cell `1.5|0.00|0.00`
n=14. This is consistent with 8.27N and does not change it: the mechanism is rare and its gross edge
is small relative to the toll.

CROSS-CHECK. The live module reproduces the research run on this session exactly -
`node orderflow/f1ParityVerify.js 2026-10-08 heldout`: 80/80 trades, 0 missed, 0 invented, 0
gross-bps mismatches (max 4.8e-7), 0 exit-reason mismatches, and the excursion/geometry columns
(mfe, mae, risk_bps, tgt_bps, fi, bi) exact within the trade CSV's own 4-decimal precision. This is
the first session on which the port was verified WITHOUT having been used to build it.

BY SIDE - and the counting matters more than the number. Pooled over the 27 overlapping cells the
side split looks extreme (long n=22, gross +23.50, win 100%; short n=58, gross -22.61). The cells
are not independent: they re-count the same signal. Collapsing to UNIQUE signals, (symbol, side,
bar), the same session is:

| session | unique | long-only gross | long-only net@measured | long-only net@frozen |
|---|---|---|---|---|
| 2026-10-06 | 17 | -4.66 | -18.87 | -46.22 |
| 2026-10-07 | 34 | +8.49 | -5.96 | -33.07 |
| 2026-10-08 | 5 | +24.24 | +9.96 | -17.32 |

So long-only on the held-out day is net POSITIVE at the causal measured toll (+9.96 bps/signal) and
net NEGATIVE at the frozen toll (-17.32) - and it was net negative at BOTH tolls on both discovery
sessions. Five signals is not a sample.

READ THIS BEFORE USING THE HELD-OUT DAY. Selecting "long only" after seeing the held-out result is
selection on the test set; the same number did not exist before the run. The pre-registered rule
(8.27K) scores both sides together and no cell passes. The held-out session has now been OBSERVED
and can no longer serve as a clean holdout for any threshold chosen from it - a further session is
required before anything here is treated as a finding.

D6. The per-pattern table was built from the RAW pattern set. flow_scalper records the patterns that
can justify the trade's direction - `meta['pats'] = sorted(pats & BEARISH)` for a short, `& BULLISH`
for a long (flow_scalper lines 353 and 360). The port recorded `pats`, the whole set including the
NEUTRAL family (doji, inside_bar, outside_bar). Arming is IDENTICAL either way - a neutral pattern is
in neither family, so it could never have armed the trade - which is exactly why it survived: signal
parity, entry/exit prices and gross bps agreed to the digit on all 80 held-out trades while the two
per-pattern tables described different things. Live rows for `outside_bar` (n=84), `doji` (n=157) and
`inside_bar` (n=103) existed on discovery that research's table cannot contain, and every trade was
double-counted across context patterns as well as signal patterns. Caught by the cross-verification
tool (orderflow/f1CrossVerify.js), which compares a chosen trade field by field against the research
CSV - the aggregate parity harness never looked at `pats`. Fixed: signals now carry `patternsArming`,
the directional subset, and performance() builds byPattern from it. A guard test asserts the
structure and a wiring test asserts no neutral pattern can appear in the table; both were shown to
fail when the bug is re-introduced. NOTE FOR READING OLD NUMBERS: any per-pattern figure produced
before this fix mixes neutral context patterns into the table and is not comparable to 8.27N/8.27P.

### 8.27Q WHAT THE FOOTPRINT IS ACTUALLY BUILT FROM - three data-integrity findings

These are findings about the INPUT, and they are stated here because the footnote to 8.27C ("traded
volume also cross-checked against delta v; a larger gap marks the bar unusable") was never enforced
and would have failed if it had been. Parity cannot see any of this: orderflow/f1Live.js and
backtest/f1/flow_scalper.py both consume the same `q` column, so they agree perfectly on a series
that is itself incomplete. Agreement between two readers is not evidence about the text.

G1. THE DECLARED VOLUME CROSS-CHECK IS INERT AND UNSATISFIABLE. `tapeflow` computes `dv_error`
(|sum(q) - sum(delta v)| / sum(q)) and stores it per symbol; nothing reads it. `usable` is gated only
on `len(bars) >= 20 and vol_q > 0` (tapeflow line 326). Measured on the three quote-bearing sessions,
`dv_error` is NOT near the declared 2% - it is **573% at the median and 6,170% at the maximum, and
EVERY usable symbol exceeds 2%** (102/102 on 10-06, 133/134 on 10-07, 134/134 on 10-08). Enforcing
the rule as written would mark essentially every symbol unusable and F1 would produce zero trades.
The guard rail that was supposed to catch G2 therefore provided no protection at all.

G2. THE PER-TICK QUANTITY IS A SMALL SAMPLE OF REAL VOLUME. For each symbol the sum of
`lastTradedQuantity` over the tape is far below the advance of the exchange's own cumulative volume
field. Measured `sum(delta v) / sum(q)`: ANGELONE 6.1x / 10.2x / 7.3x, BHARATFORG 4.5x / 4.3x / 6.5x,
BEL 13.0x / 24.1x / 30.0x, CUPID 19.2x / 61.9x / 16.6x across 10-06/10-07/10-08. Large `v` advances
pair with `q` of 2-826. The mechanism is an inference, but a coherent one: the socket delivers only
the LAST trade's size while `v` counts every trade, so the stream appears to be dropping roughly six
of every seven prints.
  WHAT THIS DOES AND DOES NOT BREAK. The threshold tests are SCALE-INVARIANT, so the signal set
  survives: the big-bar test compares a bar's sampled total against the median of the SAME sampled
  series, and FI and BI are ratios. What does not survive is any ABSOLUTE volume statement - "this
  bar traded 31,020" is really about 14% of what traded - and any size or liquidity decision scaled
  to real volume. The footprint's SHAPE is usable; its MAGNITUDE is not.

G3. 2026-10-08 IS A PARTIAL CAPTURE. It carries 38 of 75 five-minute bars, first bar **12:15**, last
**15:25** - the entire morning is missing (10-06 and 10-07 both run 09:15-15:25, and 10-06 excludes
32 of 134 symbols for thin bars). Consequences for 8.27P: the "TREND day" label is derived from a
basket open-to-close measured from 12:15, the 25.65 bps measured toll is an afternoon-only toll, and
every signal on that day sits in the afternoon. 10-08 is an afternoon window, not a session, and
should be described that way in any later citation.

G2b. CORRECTION - THE SAMPLING RATIO IS NOT STABLE, SO THE TESTS ARE NOT SCALE-INVARIANT.

The first write-up of G2 claimed the signal set survives because the threshold tests are
scale-invariant. That claim was tested and it is WRONG, and the correction matters more than the
original finding.

Measured per 5-minute bar (sampled sum(q) divided by that bar's advance in the cumulative volume
field), within a single symbol and session:

| session | symbol | bars | min ratio | median | max ratio | |dev from median| |
|---|---|---|---|---|---|---|
| 2026-10-07 | ANGELONE | 74 | 0.012 | 0.199 | 1.118 | p50 63%, max 463% |
| 2026-10-07 | BEL | 74 | 0.002 | 0.074 | 0.356 | p50 44%, max 385% |
| 2026-10-08 | ANGELONE | 37 | 0.008 | 0.141 | 54.089 | p50 55%, max 38,223% |
| 2026-10-08 | BEL | 37 | 0.003 | 0.038 | 1013.1 | p50 61%, max 101,361% |

A bar's sampled total is between roughly 0.3% and 112% of its own true volume, and the ratio moves
bar to bar with a median 44-63% deviation from its own median. Ratios above 1 in particular show the
two series are not a stable rescaling of each other.

CONSEQUENCE. `total >= vol_mult x median(previous 20 totals)` compares a bar against a baseline
built from the SAME sampled series, which is scale-invariant ONLY if the sampling rate is constant.
It is not. So the test does not reliably identify an abnormally large bar - it identifies a bar where
the feed happened to deliver an unusually large SHARE OF PRINTS. Those are different things, and the
second one is plausibly a property of feed burstiness (order-arrival bursts, socket coalescing,
subscription load) rather than of informed activity. FI and BI are still ratios of the same bar's own
buy and sell legs, so they are less exposed, but the "big" half of the conjunction rests on an
unstable quantity.

WHAT REMAINS TRUE. The two implementations still agree exactly (323/323, 463/463, 80/80) - but on a
series whose relationship to true volume varies bar to bar, so that agreement is agreement about the
tape, not about the market. And note the direction of the earlier interpretation: 8.27N and 8.27P
read the null result as "the conjunction is RARE and the edge is SMALL". G2b offers a competing
explanation that has not been ruled out: the conjunction may be selecting on feed delivery rather
than on trading activity, in which case the measured event count is a property of the capture, not
of the strategy, and the pre-registered result cannot be read as evidence about the mechanism until
the volume series is rebuilt from a source that is not a sample (see the cumulative-volume route).

NOT YET SETTLED. Two candidate mechanisms for the ratio moving so much within a symbol: (a) the
socket genuinely drops prints and the drop rate varies with load, (b) per-bar attribution error,
because a tick's `v` is cumulative as of that tick, so the first tick of a bar carries volume that
belongs to the previous bar. (b) is bounded by one tick per boundary and cannot explain a 1013x
ratio, which points at (a) plus `v` resets inside a bar. This is stated as unresolved rather than
settled.

### 8.27R The `q` field is a LAST-TRADED quantity, not a trade size (found and fixed 2026-10-09)

FOUND BY READING THE RAW TAPE, then confirmed against an INDEPENDENT source. A row looks like this
(ANGELONE, 2026-10-08, verbatim):

    12:16:46   p 296.00   q 224     v 3040494   bid 296.00 ask 295.95  bq 490720  sq 775777
    12:16:47   p 296.00   q 11408   v 3040494   bid 296.00 ask 295.95  bq 490720  sq 775777
    12:16:48   p 296.00   q 11408   v 3040494   bid 296.00 ask 295.95  bq 490720  sq 775777
    12:16:49   p 296.00   q 11408   v 3040494   bid 296.00 ask 295.95  bq 490720  sq 775777

`q` and the whole book repeat BYTE FOR BYTE while the cumulative field `v` does not move. `q` is a
last-traded quantity re-emitted with every snapshot, so adding it once per row is not traded volume.
Measured against Yahoo's volume for the same minutes (backtest/f1/qfield_audit.py):

| day | symbol | sum(q) / yahoo | dv = v_last - v_first / yahoo |
|---|---|---|---|
| 2026-10-06 | ANGELONE | 0.14x | **1.13x** |
| 2026-10-06 | BHARATFORG | 0.19x | **1.01x** |
| 2026-10-06 | CAMS | 0.27x | **1.05x** |
| 2026-10-08 | ANGELONE | 0.14x | **1.01x** |
| 2026-10-08 | BHARATFORG | 0.16x | **1.04x** |
| 2026-10-08 | CAMS | 0.14x | **1.05x** |

THE FIX (backtest/tapeflow.py, build_session): the bar's volume, its buy/sell split and its footprint
levels now take `dv` - the advance of `v` - attributed to the row where it advances. `q` is kept as
`qsum` for audit only. After the rebuild, per-bar volume matches Yahoo to within 0.01% on most bars
(ANGELONE 12:25: ours 322,415 against Yahoo's 322,435) and session totals land at 0.90-1.02x.

WHAT THIS INVALIDATES. Every F1 number computed before this fix rests on a volume series running at
about one seventh of the real one, and the DELTA SIGNS change with it - ANGELONE's 12:15 bar was
+31,437 on `sum(q)` and is **-11,420** on `dv`. The signal set, the big-bar test, the footprint POC
and the reported net bps are all affected. `strategies/orderflow/f1Live.js` reads `q` the same way, so the live
implementation carries the identical defect and the parity check passes for that reason - parity
compares one implementation against the other, never against the market.

RETRACTION OF 8.27Q / G2. The earlier reading - "the tape records a SAMPLE of volume, 0.3% to 112% of
true volume, so the big-bar test is not scale-invariant" - is WITHDRAWN. The tape's cumulative series
is faithful (1.01-1.13x on the clean sessions). The instability was the pipeline summing the wrong
field, not the feed dropping prints. The scale-invariance objection to the big-bar test disappears
with the fix; what replaces it is the defect list below.

DEFECTS STILL OPEN (each located, none fixed):

1. **The 2026-10-07 tape is duplicated delivery.** 299,053 backward jumps in `v` across the tape
   (ANGELONE alone: 1,436 in 35,209 rows) against 74 for the whole of 10-08. The consequence is
   measured: 10-07's `dv` reads 2.11x-3.11x Yahoo's volume, while 10-06 and 10-08 read 1.01-1.13x.
   10-07 is a DISCOVERY session, so discovery results sit on an inflated tape and must be rebuilt
   after de-duplication on (t, p, q, v, bid, ask, bq, sq).
2. **A one-bar boundary shift.** 2026-10-08 ANGELONE 12:35 runs 144,828 shares SHORT of Yahoo and
   12:40 runs 144,820 OVER - the same quantity in the wrong bucket (161,219+277,713 = 438,932
   against Yahoo's 306,047+132,893 = 438,940). A burst is stamped into the following bar.
3. **The tick rule fabricates a maximal delta on flat bars.** Price unchanged -> `p == last_p` ->
   "carry the previous side", so every share in a flat bar is attributed to the side that happened
   to be last. 2026-10-08 ANGELONE: 15:15 classifies 26 shares with `buy = 0` (FI = -1.0000) and
   15:25 classifies 11,575 with `buy = 0` (FI = -1.0000), entirely from zero price movement. That is
   a maximum-magnitude seller signal produced by arithmetic, exactly at the close.
4. **Crossed quotes force the fallback.** The swap-corrected book is still crossed in the last bars
   (bid 683.70 / ask 643.90 -> a spread of -599 bps), the quote gate refuses them, and every tick in
   those bars drops to the tick rule - so defects 3 and 4 compound in the same bars.
5. **The declared 8.27C step-5 cross-check is now degenerate.** It compared `vol_q` against `vol_dv`,
   which is why the 2% rule was unsatisfiable; with the fix both sides are `dv`, so it can no longer
   detect anything. It must be re-pointed at an EXTERNAL volume source (Yahoo 5m/1m, which is
   internally consistent: 0/657 high-low mismatches against its own 1m roll-up).
6. **The universe rule still uses `p * q`** (pass 1 turnover), so the selected symbol list was built
   on the mis-summed field and needs regenerating.

STATE OF THE REPO AFTER THE FIX. `backtest/f1/cache/2026-10-08.pkl` is rebuilt. The 10-06 and 10-07
caches and every `results_*.json` / `trades_*.csv` are PRE-FIX and are not comparable with it. The
pre-fix 10-08 cache is kept at `.freebuff/cache_2026-10-08_qsum.pkl.bak`.

ON THE LIVE FEED. Yahoo is NOT the 15-minute-delayed feed the folklore describes for these symbols:
its newest bar stamps the CURRENT minute (measured 0.0-0.1 min behind the wall clock, with bar 10:24
sealing and 10:25 appearing with 10,447 shares 90 seconds later while prior bars stayed byte-
identical). Its limits are different and worse for this purpose: it stops at 15:15 and therefore
omits the last 15 minutes of the 09:15-15:30 session, and it carries NO bid, ask, per-trade quantity
or trade count, so it cannot produce the 8.27C footprint at all - no aggressor, no delta, no
volume-weighted POC, no book imbalance. It is usable as an independent price/volume grader, which is
the role it plays above, and not as a substitute for the tape.

### 8.27S The volume fix completed and ported to the live path (2026-10-09)

THE FIX, IN FULL. Bar volume is the advance of the cumulative field `v`, taken on a per-symbol
HIGH-WATER MARK: `dv = max(0, v - hwm)`, then `hwm = max(hwm, v)`. The mark exists because the feed is
not monotonic - the 2026-10-07 tape carries 299,053 backward steps in `v` - and counting every forward
step there inflates a session because the same shares are counted again on the way back up.

| day | symbol | sum(+dv) / yahoo | high-water / yahoo | after rebuild |
|---|---|---|---|---|
| 2026-10-07 | ANGELONE | 3.11x | **1.07x** | 1.06x |
| 2026-10-07 | BHARATFORG | 2.11x | **1.06x** | 1.02x |
| 2026-10-07 | CAMS | 3.09x | **1.10x** | 1.08x |
| 2026-10-06 | ANGELONE | 1.13x | 1.13x | 1.13x |
| 2026-10-08 | ANGELONE | 1.01x | 1.01x | 1.01x |

All three caches (10-06, 10-07, 10-08) are rebuilt on this code, and the ratio against Yahoo is
0.97-1.13x over the bars both sources carry.

THE LIVE PATH WAS PORTED, AND PARITY CAUGHT THE PORT. `strategies/orderflow/f1Live.js` now computes the same
`dv` on the same high-water mark. The first attempt was WRONG and the acceptance test said so: it
advanced the mark BEFORE checking the session window, while `tapeflow.build_session` advances it
after. Because the recorded tapes run 06:55-16:08, that order hands the whole pre-open volume to the
first in-session bar, and the result was `VERDICT: FAIL` - 342 signals missed and 82 invented on
10-06, 480 and 33 on 10-07. Moving the session check first made it exact:

| session | trades | missed | invented | gross max | VERDICT |
|---|---|---|---|---|---|
| 2026-10-06 | 387 | 0 | 0 | 4.97e-7 | PASS |
| 2026-10-07 | 538 | 0 | 0 | 4.98e-7 | PASS |
| 2026-10-08 | 120 | 0 | 0 | 4.91e-7 | PASS |

Note the trade counts: **387 / 538** against the pre-fix **323 / 463**. The corrected volume changes
which bars clear the big-bar gate, so it changes the signal set - which is the point. On the held-out
day the primary cell moves from `n=14, net -10.67, win 43%` to **`n=10, net -23.65, win 10%`**.

REPRODUCE (one command, exit status preserved at every step):

    bash backtest/f1/verify_day.sh 2026-10-08 ANGELONE BHARATFORG CAMS

That runs the rebuild, the per-bar ingredient table, the volume-field audit, the Yahoo grading, the
integrity comparison, the held-out scoring and the parity check, and prints the acceptance thresholds.
Written up in `backtest/f1/LIVE_HANDOFF.md` for the first session captured from Angel One.

STILL OPEN: items 3-7 of 8.27R (the tick-rule fabrication on flat bars, crossed quotes forcing the
tick rule, the one-bar boundary shift, the now-degenerate 8.27C step-5 cross-check, and the universe
rule still scoring turnover on `p * q`).

### 8.27T Delivery outages, and the volume they collapse onto one tick (2026-10-09, second pass)

FOUND BY MEASURING THE GAP BETWEEN CONSECUTIVE ROWS, per symbol, at every bar boundary. The tapes are
not merely non-monotonic (8.27R/8.27S) - they contain repeated, FEED-WIDE silences, at the same
wall-clock times for every symbol, so this is a socket/feed event and not a symbol problem.

| day | outage-affected boundaries | total silence | worst |
|---|---|---|---|
| 2026-10-06 | 5 | 15.7 min | 455 s at 11:35 |
| 2026-10-07 | 9 | 10.4 min | 159 s at 11:25 |
| 2026-10-08 | 7 | **22.7 min** | 503 s at 14:45 |

10-08 is the HELD-OUT session, and it is an afternoon-only window (188 minutes), so roughly 12% of it
is silence.

WHAT SILENCE DOES, because volume here is the advance of a CUMULATIVE field. When the feed resumes,
every share traded during the gap appears in `v` at once, so the whole outage is credited to the ONE
row that ends it:

| symbol | at | silence | shares credited to ONE tick |
|---|---|---|---|
| ANGELONE | 12:43:35 | 377 s | **254,769** |
| ANGELONE | 13:35:18 | 308 s | 223,484 |
| ANGELONE | 14:57:31 | 501 s | 88,561 |
| CAMS | 14:57:32 | 503 s | 38,931 |
| BHARATFORG | 14:57:32 | 490 s | 18,489 |

ANGELONE shows 21 such recovery lumps on 10-08, BHARATFORG 25, CAMS 15. A single tick carrying a full
bar's volume does three separate kinds of damage: the entire lump takes ONE side from ONE tick's
classification, so that bar's buy/sell split and delta are effectively invented; the whole lump lands
on ONE price level, so the per-price profile that POC/VAH/VAL are built from is wrong; and it lands in
the bar where the feed resumed, not in the bars where the trades actually happened.

THIS ALSO EXPLAINS 8.27R's "one-bar boundary shift" (10-08 12:35 short 144,828, 12:40 over 144,820).
It was not a burst landing in the wrong bucket - it was this outage, whose recovery lump is booked in
the later bar.

FURTHER DEFECTS FROM THE SAME PASS (backtest/f1/bug_hunt.md):

1. **`trades` is a ROW COUNT, not a trade count.** ANGELONE 10-08 reports 5,334 "trades" while `v`
   advanced on only 2,072 rows. The bar table's `trades` column is therefore ~2.6x the real count.
2. **17-36% of rows are byte-identical to their predecessor** (ANGELONE 10-08 22%, 10-07 34%). The
   snapshot re-emits the same row; only `v` distinguishes a trade from a repeat.
3. **1,705 / 1,070 / 1,012 out-of-order rows on 10-07** (zero on 10-06 and 10-08): timestamps that go
   BACKWARDS. The research path accumulates into a dict so it is unaffected, but the live module seals
   bars on a one-bar settle window and drops later ticks stamped inside a sealed bar, so 10-07 carries
   a real asymmetry risk between the two paths.
4. **`q > dv` on 88-541 rows per session.** The last-traded quantity exceeding the volume traded since
   the previous row is impossible if `q` were a trade size - direct evidence for 8.27R's reading.
5. **Rows with a spread above 50 bps: 159-221 per symbol per session** (~1.3% of rows), concentrated
   in the close (the -599 bps crossed quotes). These are the rows where the quote rule refuses to
   classify and the tick rule takes over.
6. **Price integrity against Yahoo runs BOTH ways**: 15-38% of bars disagree on the close beyond half
   a tick, and bars appear both WIDER than Yahoo (our high above / low below - impossible for a subset
   of prints) and NARROWER (we missed a print). The outages are the leading explanation for both.

NONE OF THIS IS FIXED YET. The corrected volume field (8.27S) removes the double counting, but a
recovery lump is still one tick's worth of classification and one price level. The fixes to consider
are: drop bars containing a recovery lump from the signal set, and attribute the lump's volume across
the bars it spans (proportionally or not at all), rather than to the single resuming tick.

### 8.27U The bar OHLC was being moved by snapshot repeats with no trade (found 2026-10-09)

THE BUG. The gate that admits a row was `q > 0 or dv > 0`. A snapshot that repeats the last traded
price has `q > 0` but `v` unchanged, so `dv == 0` - it is a SNAPSHOT, not a trade in that bar - and yet
it was allowed to move `o/h/l/c`. Its `p` is the LAST-TRADED price from an earlier moment, so the first
such row of a bar set the bar's OPEN to a stale price, usually the PREVIOUS bar's close.

MEASURED, 2026-10-08, 38 bars per symbol:

| symbol | open == PREVIOUS close | first row of the bar carried no trade | open != first TRADED price | a no-trade row set a new h/l |
|---|---|---|---|---|
| ANGELONE | 59% | 63% | 34% | 35 of 37 bars |
| BHARATFORG | 43% | 47% | 21% | 35 of 37 bars |
| CAMS | 43% | 55% | 26% | 36 of 37 bars |

This is what made open and close disagree with Angel One's own candles while the CLOSE test passed:
the last row of a bar is as often a repeat as the first, so `c` could be a snapshot price too. It also
gave bars spurious extremes, which is part of why bars disagreed with Yahoo in BOTH directions in
8.27T.

THE FIX. After the volume gate, `if dv <= 0: continue` - in `backtest/tapeflow.py` and, identically, in
`strategies/orderflow/f1Live.js`. Only a row that advanced `v` may move a bar's prices, so a bar's open is the
first TRADED price in that window and a bar with no trade has no OHLC at all (it is no longer created
with stale prices).

EFFECT, 2026-10-09, before -> after: ANGELONE open == previous close 100% -> 80%, BHARATFORG 80% -> 0%,
CAMS 60% -> 20%, and the rows contributing to a bar fell to the 20-94 that actually traded (previously
the repeats were mixed in). A residual genuine case remains: a real open CAN equal the previous close
when the price simply did not move - the test is a screen, not a proof.

STATE (updated 2026-10-09, after the re-run). Both implementations changed, so every recorded result
was briefly PRE-8.27U. Rebuilt and re-scored: the discovery split was re-scored, and the frozen
acceptance test now reads **PARITY VERIFY: PASS, exit 0** - 2026-10-06 310/310 matched, 2026-10-07
451/451 matched, 0 signals missed, 0 invented, worst gross-bps difference 4.9e-07 against a 1e-06
tolerance, geometry within the CSV's own 4-decimal precision. Held-out parity has NOT been re-run.

A NOTE ON GATE PLACEMENT, because it cost a false FAIL. The live guard was first put AFTER the
aggressor classification while the research guard sits BEFORE it, so the tick rule's carry state
(`last_p`/`last_side`) advanced on snapshot rows in one path and not the other: 6 signals were
invented on 10-08. The two gates must sit in the same place relative to the classification, not merely
exist. The Angel-side candle check remains the natural acceptance test on the OHLC/volume side, but
Angel egress was down when this was written.

### 8.27V The bar DELTA is buy-skewed by 2-3x and contradicts the tape's own bars (found 2026-10-09)

THE QUESTION. 8.27C classifies a trade by where its price sits: `p >= ask` = buy, `p <= bid` = sell,
otherwise the tick rule guesses. That rule is only a measurement if prints really do land on both
edges comparably often. They do not. Nothing below is inferred from the code; every number is
measured by a tool in `.freebuff/`.

FIRST, THE ORIENTATION IS NOT THE PROBLEM. `depth5-<day>.jsonl` records the orientation it verified
PER RECORD (`o:"n"|"s"|"x"`), so it is an independent second opinion on the tick tape's labels. At the
identical timestamp `1791525755000`: depth5 (o:"s") has bid 293.95 size 513 / ask 294.10 size 335,
while the tick tape has bid 294.10 qty 335 / ask 293.95 qty 513. The tick tape's `bid` IS the true ask
and the quantities swap with it. Across the session the tape's swap-corrected edge equals the depth
file's own edge on 100.0% (ANGELONE), 96.1% (BHARATFORG), 94.2% (CAMS) and 87.3% (BSE) of traded rows.
So 8.22B's swap correction is CONFIRMED, by a second file, and the delta defect is not an orientation
or an implementation divergence - parity passes while the delta is wrong.

MEASURED 1 - WHERE THE PRINTS LAND, against the VERIFIED book (`align_probe.py`, 2026-10-09):

| symbol | print | p>ask | p==ask | p==bid | p<bid | inside | buy share of observed |
|---|---|---|---|---|---|---|---|
| ANGELONE | fresh | 9.5% | 40.5% | 29.1% | 6.8% | 14.2% | 58.3% |
| ANGELONE | repeat | 2.9% | 58.6% | 25.7% | 2.9% | 10.0% | 68.3% |
| CAMS | fresh | 12.7% | 54.2% | 15.3% | 3.8% | 14.0% | 77.8% |
| CAMS | repeat | 8.3% | 75.7% | 6.9% | 0.0% | 9.0% | 92.4% |
| BSE | fresh | 15.1% | 34.7% | 26.8% | 10.3% | 13.1% | 57.3% |
| BSE | repeat | 5.9% | 51.8% | 25.9% | 8.2% | 8.2% | 62.8% |

A print that merely REPEATS the previous traded price sits on the ask 11x more often than on the bid
(CAMS 75.7% vs 6.9%). Prints that only repeat the last price cannot be eleven-to-one buyer-initiated in
a window in which CAMS closed DOWN. A believable book splits near 50%. This is NOT a snapshot-offset
error: the same table was computed against the book BEFORE the print and the book AFTER it, and both
alignments are skewed (POST fresh: CAMS p>ask rises to 24.6% while p==ask falls to 36.4%, buy share
still 75.8%).

MEASURED 2 - THE DELTA AGAINST THE TAPE'S OWN BARS (`delta_rules.py`, 2026-10-08, in-session
12:15-15:29 IST, 37 five-minute bars per symbol, identical rows for all three rules):

| symbol | traded dv | edge rule guesses | midpoint guesses | agreement with bar direction edge / midpoint / tick | net delta edge / midpoint / tick |
|---|---|---|---|---|---|
| ANGELONE | 4,097,419 | 14.4% | 4.5% | 59% / 56% / 71% | +1,232,853 / +1,351,491 / +745,463 |
| CAMS | 419,795 | 8.3% | 1.0% | 41% / 38% / 62% | +65,317 / +93,343 / -46,129 |
| BSE | 1,814,343 | 9.0% | 0.7% | 57% / 57% / 83% | +285,981 / +282,495 / +383,497 |

ANGELONE's edge-rule delta is +1,232,853 shares net buy - **+30% of the entire day's traded volume**.
CAMS' SIGN FLIPS with the rule (+65,317 edge vs -46,129 tick). The book rule agrees with each bar's own
direction only 41-59% of the time, AT OR BELOW CHANCE, while the naive price-path rule agrees 62-83%.
Using the book makes the delta worse, and the book is present for 86-92% of the volume, so this is not
missing data. (The tick rule's 62-83% is NOT evidence in its favour: it is defined off the price path,
so its agreement is an echo. It is the floor a real measurement must beat, not a benchmark.)

MEASURED 3 - AN INDEPENDENT RULE, FROM BOOK CONSUMPTION (`depth_delta.py`, 2026-10-09). Which side
LOST size at the price that traded? A refilled level hides the consumption, so the rule stays silent
rather than guessing:

| symbol | shares | consumption buy / sell / undetermined | edge rule buy / sell |
|---|---|---|---|
| ANGELONE | 184,508 | 19.6% / 51.6% / 28.9% | 38.3% / 61.7% |
| CAMS | 47,927 | 27.3% / 7.9% / 64.8% | 79.5% / 20.5% |
| BSE | 191,850 | 13.6% / 20.9% / 65.6% | 35.7% / 64.3% |
| BHARATFORG | 10,624 | 18.4% / 23.1% / 58.5% | 40.7% / 59.3% |

All four agree on SIGN, but the edge rule's magnitude is 2-3x the consumption rule's (CAMS +59% vs
+19% of volume). The consumption rule is silent on 58-65% of volume, so it cannot carry a bar alone.

MEASURED 4 - A SECOND SAMPLE, three DIFFERENT names (HDFCBANK, ICICIBANK, BEL, 2026-10-09 verified
book for the print position; 2026-10-08 in-session 12:15-15:29 for the bar test):

| symbol | fresh buy share | repeat buy share | p==ask vs p==bid (repeat) | consumption buy/sell (10-09) | edge buy/sell (10-09) | edge net delta 10-08 | agreement edge/mid/tick |
|---|---|---|---|---|---|---|---|
| HDFCBANK | 48.5% | 65.6% | 60.4% vs 33.0% | 37.1% / 30.0% | 52.7% / 47.3% | +4,088,972 on 12,862,732 dv (+31.8%) | 45% / 48% / 52% |
| ICICIBANK | 45.2% | 55.6% | 51.0% vs 32.9% | 31.9% / 26.6% | 49.1% / 50.9% | +700,421 on 6,024,917 dv (+11.6%) | 39% / 42% / 73% |
| BEL | 58.0% | 77.1% | 66.5% vs 21.3% | 39.6% / 25.3% | 66.9% / 33.1% | +4,514,623 on 8,378,057 dv (+53.9%) | 36% / 36% / 61% |

THIS REFINES THE FINDING - the defect is not uniform. For the two most liquid names the FRESH prints
are near-balanced (48.5%, 45.2%) and HDFCBANK's edge rule even lands within 6 points of the
independent consumption rule (52.7/47.3 vs 37.1/30.0). The skew lives in (a) REPEAT prints - the same
signature as MEASURED 1, the sticky last-traded price sitting on the ask - and (b) the thinner names:
BEL is called +53.9% net buy over an entire day (4.5M shares) while the rule agrees with the bar's own
direction only 36% of the time, and the independent measure says +14%. A +32% to +54% net-buy reading on
a whole day's volume is a screaming accumulation signal produced by the classifier, not by the market.

CAUTION ON THE METRIC ITSELF. The bar-direction agreement is weaker evidence for a name whose bars
barely move: HDFCBANK's tick rule reaches only 52%, i.e. even the price-path rule has little to agree
with there. The load-bearing comparison for those names is the agreement between the edge rule and the
independently computed consumption rule, not the agreement with the bar sign.

MEASURED 5 - THREE MEASURES ON THE SAME WINDOW (2026-10-09, 11:31-11:59 IST, so the book ratio and the
flow measures describe the same minutes; `crosscheck_sheet.py` + `depth_delta.py`):

| symbol | whole-book mean buy% | consumption net | edge net | reading |
|---|---|---|---|---|
| BEL | 56.03% | +14.3 | +33.8 | all positive, agree |
| HDFCBANK | 39.47% | +7.1 | +5.4 | book says SELL-heavy, both flow rules say net BUY |
| ICICIBANK | 69.12% | +5.3 | -1.8 | book buy-heavy; the two flow rules disagree with each other |
| CAMS | 64.18% | +19.4 | +59.0 | agree in sign, magnitudes far apart |
| BSE | 28.50% | -7.3 | -28.6 | all negative, agree |

SAID PLAINLY: the edge rule and the independent consumption rule agree in SIGN for 4 of 5 names, but the
edge rule's MAGNITUDE is 2-3x the independent one (BEL 33.8 vs 14.3, CAMS 59.0 vs 19.4). And for
HDFCBANK the whole-book ratio (39.47% buy, persistently sell-heavy all session: min 37.20, max 42.35)
points AGAINST the flow, while that same name's full-day delta on 10-08 read +31.8% net buy. A name whose
book was sell-heavy for the whole captured window cannot plausibly have been 32% net buyer-initiated on
a 12.9M-share day. That is independent, same-instant evidence that the delta magnitude is inflated, and
it is the comparison to make when the bar-direction metric has little power.

CAVEAT ON THIS TABLE: `bq`/`sq` are whole-book and far-level-dominated (8.27W), so a mismatch against
flow is weaker evidence than a mismatch between the two FLOW rules. The table's real value is the
magnitude gap, which does not depend on the book at all.

PROVEN: the swap correction is right; the edge rule is buy-skewed against an independent measure - by
2-3x on the thinner names (CAMS, BEL) and near parity on the most liquid ones (HDFCBANK), but with the
skew present in every name's repeat prints; its time series contradicts the bars' own direction at
36-59% across the seven names measured; and the sign of the net delta depends on which rule you
choose.

OPEN, AND DELIBERATELY NOT GUESSED: the mechanism that makes the last traded
price coincide with the ask, and which classifier is closer to the true aggressor. No exchange-provided
aggressor flag exists anywhere in this data, so the remaining question is empirical - whether the quote
is the book as of the trade or as of the next quote event - and it needs the exchange's own trade
timestamps rather than record timestamps. Any FI/BI/absorption filter is currently reading a
buy-skewed proxy, and the recorded scores that depend on it are therefore not comparable to future
runs. 8.27C stays in force (it is what parity compares) until a replacement is validated against the
bars; do not change one implementation alone.

TOOLS: `.freebuff/align_probe.py <day> [SYM]` (print position vs verified book, pre/post alignment),
`.freebuff/delta_rules.py <day> [SYM]` (edge vs midpoint vs tick, agreement with bar direction),
`.freebuff/depth_delta.py <day> [SYM]` (independent book-consumption rule),
`.freebuff/delta_audit.py <day> [SYM]` (how much volume each branch carries),
`.freebuff/qty_side_test.py <day> [SYM]` (is `bq` the bid side?),
`.freebuff/verify_bars.py <session> [SYM]` (recompute bars from the tape and diff against the cache),
`.freebuff/price_gate.py <session> [SYM]` (does the price gate change an extreme?),
`.freebuff/crosscheck_sheet.py <session> [HH:MM] SYM...` (every field at one instant, in the broker's own
terms, for holding next to the Market Depth panel).

### 8.27W The broker panel decodes to `bq`/`sq` - and its own bar contradicts its own levels (2026-10-09)

SOURCE: the broker's live market-depth panel for BEL at 13:13 IST, read against the captured tape.

WHAT THE PANEL IS. `Buy orders 55.59% / Sell orders 44.41%` is exactly `bq/(bq+sq)`:
1,294,550 / (1,294,550 + 1,034,032) = 55.594%. `Bid Total`/`Ask Total` are the WHOLE-BOOK totals
(1,294,550 and 1,034,032) - proven to be `bq`/`sq` by that exact match, and proven NOT to be the five
levels shown beside them, which sum to only 7,969 and 11,137 (~160x smaller).

THE FIVE `Qty` CELLS ARE NOT SIMPLY `bidq`/`askq` - the swap applies to the quantities too, so each
field sits on the side OPPOSITE its own name. Same snapshot (`v=9964955`, BEL) in both files:

| file | field 1 / size | field 2 / size |
|---|---|---|
| depth5 (o:"s", orientation-corrected) | B0 = 367.30 / **1351** (true bid) | A0 = 367.40 / **781** (true ask) |
| tick tape | `bid` 367.40 / `bidq` **781** | `ask` 367.30 / `askq` **1351** |

So the panel's first BID cell is our `askq`, and its first ASK cell is our `bidq`; the panel's five
cells are all five levels while our tape keeps only the best one of each side. `bq`/`sq` themselves are
UNTOUCHED by the swap - byte-identical in both files on the same snapshot (1,172,062 / 997,847), as they
must be, being whole-book totals rather than an ordered group. So the panel's headline percentage is
computed from the same two fields this tape records, which makes it a checkable external reference for
anything BI feeds.

ITS OWN NUMBERS DISAGREE WITH ITSELF. The visible five levels are ASK-heavy - bids 596+461+2500+1832+2580
= 7,969 against asks 281+2202+2002+3160+3492 = 11,137, i.e. 41.7% bid - while the bar above them reads
55.59% BUY. The bar is whole-book and therefore dominated by levels far from the touch, which are the
levels that are least likely to trade. BEL's mean whole-book `bq%` over 11:31-11:59 is 56.20% against a
mean top-5 bid share of 52.73%.

THE DIVERGENCE RUNS BOTH WAYS, which is what makes it a defect and not a lag. Our capture holds a case
where the ladder is MORE bid-heavy than the bar - BEL at 11:48, same snapshot: top-5 bids
522+3098+3253+2652+5341 = 14,866 against top-5 asks 799+536+1225+1023+1630 = 5,213, i.e. **74% bid**, while
`bq/(bq+sq)` reads **54.3%**. So near-touch depth and the whole-book bar can point in opposite
directions, in either direction. Read the bar as a whole-book statistic, never as near-touch pressure,
and never use it to infer what the touch is doing.

IS `bq` THE BID SIDE? The TOP-OF-BOOK quantities ARE swapped - proven above, `bidq` carries the ask's
size - so 8.27V's open question narrows to `bq`/`sq` alone: whole-book totals arrive outside the ordered
groups, so they need not have moved with the labels. `qty_side_test.py` correlates `bq` against the
verified B and A ladder sums to settle it. RESULT: **INCONCLUSIVE**, and it must not be read either way. Level
correlations are weak (0.07-0.43) with mixed signs; on first differences ANGELONE weakly supports
"as labelled" (r=0.353 vs -0.137) but BEL, CAMS and HDFCBANK fail the clarity bar, so the top-5 ladder
is simply too weak a proxy for a whole-book total. Weak corroboration only: our captured BEL `bq%` of
56.20% matches the panel's 55.59%, whereas the swapped hypothesis predicts the MIRROR, 44.41% - which
would only be misleading if the ratio moved by 12 points between 11:59 and 13:13. So `bq` is
PRESUMED to be on the broker's "Buy orders" side, NOT verified. Treat BI's sign as unproven until a
tape exists that spans a moment whose panel was also captured.

SEPARATE FROM THE DELTA. A whole-book, far-level ratio cannot explain 8.27V's print-position skew: the
edge rule reads the top-of-book edge at the instant of each print, and that skew survives against the
orientation-verified book. The two defects are independent and must not be traded off against each
other.

### 8.27X 8.27U IS TOO STRICT: `dv == 0` does not mean the price is stale (found 2026-10-09)

THE WRONG ASSUMPTION. 8.27U gated prices on the VOLUME high-water mark: a row may move `o/h/l/c` only if
it ADVANCED `v`, on the reasoning that `dv == 0` means a snapshot repeating a stale last-traded price.
That reasoning is wrong. `dv == 0` means only that the day's cumulative volume did not advance - which
happens while prices still print. Measured per symbol per session, rows with a CHANGED price and no
volume advance number in the thousands.

MEASURED - 2026-10-06, in-session rows only, recomputed from the tape (`price_gate.py`):

| symbol | rows dropped that carried a price CHANGE | day range under the current gate | day range if a changed price may move prices |
|---|---|---|---|
| BSE | 6,061 | 3220.10 - 3305.00 | **3210.00** - 3305.00 (LOW and OPEN both wrong by 10.10) |
| HDFCBANK | 5,010 | 701.00 - 714.50 | unchanged |
| ICICIBANK | 3,568 | 1328.10 - 1343.40 | unchanged |
| CAMS | 1,613 | 678.70 - 693.90 | OPEN 688.00 -> **688.25** |
| BEL | 2,982 | 382.80 - 387.60 | unchanged on this session |

And on other sessions for BEL alone: 10-07 has 3,818 such rows and its day HIGH is wrong (386.20 shown,
386.30 actual); 10-08 has 1,026 and its day LOW is wrong (366.35 shown, 366.25 actual). So this is not an
exotic name or a single day: the open and the extremes of the day are silently wrong wherever the feed
freezes `v` while prices move.

THE CACHE IS NOT THE FAULT - THE RULE IS. `verify_bars.py` rebuilt the 2026-10-09 bars from the raw tape
with independent code and compared them with `backtest/f1/cache/2026-10-09.pkl`: 0 OHLC mismatches, 0 key
differences, identical bar keys. The cache faithfully records what the rule produces. (A first version of
that tool compared volume against a non-existent `v` key and printed a bogus difference; the cache's
volume field is `vol`.)

THE OPEN IS WRONG FOR A SECOND, INDEPENDENT REASON. The high-water mark is seeded at the session start with
no predecessor, so the FIRST in-session row can never register an advance and is discarded. Measured for
BEL on 2026-10-06, straight from the tape:

| time | price | day `v` | dv under the current rule |
|---|---|---|---|
| 09:14:10 (pre-open) | 383.20 | 62,511 | - |
| 09:15:00 (first trade) | **383.35** | 62,571 | discarded (no seeded predecessor) |
| 09:15:00 | 383.75 | 62,571 | 0 - price moved, volume did not |
| 09:15:01 | **383.90** | 78,573 | +16,002 - the first row the builder accepts |

The built bar's open is therefore **383.90**, the second printed price of the session, not the opening
trade of **383.35** - wrong by 0.55 on a single tick of real data. This is a different fault from the one
above: even a perfect price gate leaves it, because the fault is in how `v` is seeded. Both must be fixed
together: seed the high-water mark from the last PRE-session row for that symbol (here 62,511, so the
first trade registers +60), and gate prices on a price change.

A CLAIM I MADE AND THEN CHECKED. It was implied above that a full-session capture reports `v = 0` at
09:15. It does not. BEL's earliest row on 10-06 is **07:51:48** (pre-open) carrying `v = 10,909,395` -
LARGER than the whole day's 9,964,226 shares, i.e. the previous session's total carried forward - and by
09:14:10 `v` is 62,511. So the tape contains a pre-open session with its own `v` regime, the session start
does NOT begin from zero, and anything that assumes a clean zero baseline is wrong.

THE RULE TO REPLACE IT WITH - two questions, two gates:
    a row may move a bar's PRICE  only if its price CHANGED from the last price seen
    a row may add VOLUME          only if `v` ADVANCED
This keeps what 8.27U was for (a pure repeat still cannot set an open - it has no price change) and drops
what it broke (a genuine price move is included whatever the volume field did). `price_gate.py` computes
both variants side by side.

SIDE FINDING, SAME INVESTIGATION. The 15:20 bar is absent on every session and every symbol, which looked
like a builder bug. It is not: the tape carries 89-115 rows for BEL in 15:20-15:25 on every day, but **0 of
them advance `v`** - no trade is recorded in that window at all. The closing volume then arrives as ONE
traded row (320,091 shares on 10-06, 239,366 on 10-07, 383,420 on 10-08), i.e. 8.27T's recovery lump again,
this time at the close.

STATE. IMPLEMENTED IN BOTH PATHS, VERIFIED AGAINST THE EXCHANGE, CACHES NOT YET REBUILT - AND THE
TWO-GATE REPLACEMENT ABOVE IS PARTLY WITHDRAWN. Read the next section before implementing 8.27X anywhere
else.

PART OF THIS STEP IS SUPERSEDED BY MEASUREMENT. 8.27X proposes TWO changes - (i) seed the volume
high-water mark from the last PRE-session row, and (ii) let any CHANGED price move a bar's prices,
whatever `v` did. Change (i) is right and is implemented in `backtest/tapeflow.py` AND
`strategies/orderflow/f1Live.js` together. Change (ii) is NOT supported by the exchange and is withdrawn: measured
over the four cases this SPEC names, it alters exactly ONE session bar and gets that one wrong. BEL
2026-10-08's low moves from **366.35** to **366.25** only under (ii), and 366.35 is what the exchange's own
bars print for that session. The tape says why: the 366.25 is a single row, 14:27:41, with `q = 20` and NO
volume advance - a price change with no trade behind it - and the exchange's bars for the day do not
contain it. 8.27X's supporting numbers came from `.freebuff/price_gate.py`, which SKIPS every row carrying
no `v` field, so they are not reproducible against the builder: its "CAMS 10-06 opened at 688.25" is
684.15 in the exchange's own 09:15 bar and in both variants of the real code.

WHAT IS IMPLEMENTED, IN BOTH PATHS: the `pre_v` seed; the 8.27U price gate KEPT (only a row that
ADVANCED `v` may move a bar's prices or volume), which the exchange upholds on all four cases; the
`priceSet`/`price_set` open rule, so a traded row that merely repeats the carried price cannot OPEN a bar
and the first genuine print re-seeds it; and a `price_only`/`priceOnly` COUNTER, so the rows 8.27X was
pointing at stay measurable without being allowed to set an extreme.

THE TWO PATHS WERE COMPARED AGAINST EACH OTHER, NOT ONLY AGAINST 8.27X. SPEC requires `f1Live.js` and
`tapeflow.build_session` to agree, and `.freebuff/js_bar_parity.js` feeds the same tape rows to both and
compares the session bar. It failed on the first run and found a second, independent bug in the live path:
its high-water mark was seeded from the last pre-session row correctly, but the advance was evaluated
inside the `else`, so the row that SEEDED the mark never registered its own advance and the session's
FIRST TRADE was swallowed. On BSE 2026-10-06 that trade is the opening print, so the live path opened at
3210.00 where both the research path and the exchange print 3209.00. With the comparison moved out of the
`else`, all three symbols are bar-identical and the `price_only`/`priceOnly` counters agree exactly. This
is the divergence `strategies/orderflow/f1ParityVerify.js` exists to catch at trade granularity; comparing bars
locates it at a price level instead of at a P&L difference, so both belong in the loop.

THE ACCEPTANCE TEST IS THE EXCHANGE, NOT THIS DOCUMENT. `.freebuff/gate_827x_check.py` puts each
rebuilt session bar against the exchange's own 5m bars aggregated over 09:15-15:25, and
`.freebuff/real_builder_827x.py` runs `tapeflow.build_session` itself so what is measured is the code that
writes the caches rather than a reimplementation of it. Result, 2026-10-10:

| session | symbol | our session bar (o/h/l/c) | the exchange's own 5m bars | verdict |
|---|---|---|---|---|
| 2026-10-06 | BSE | 3209.00/3305.00/3209.00/3305.00 | same, all four | EXACT |
| 2026-10-06 | CAMS | 684.15/693.90/678.70/693.90 | same, all four | EXACT |
| 2026-10-07 | BEL | 386.45/386.45/378.00/378.30 | same, all four | EXACT |
| 2026-10-08 | BEL | 371.80/371.90/**366.35**/367.30 | 377.90/377.90/**366.35**/367.10 | LOW matches; high and close NOT comparable - the capture starts at 12:15 |

The 10-08 row is the one the withdrawn loosening had made wrong: under the two-gate rule its low reads
366.25, which the exchange's bars do not contain, and under the implemented rule it reads 366.35, which is
the exchange's own low for that session. The high and the close are not comparable because the capture is
partial; for a subset window the high can only be too low and the low too high, so on that day the LOW is
the only figure that can confirm anything, and it does.

TWO THINGS IN THIS TABLE CORRECT THIS DOCUMENT. First, the numbers in the table ABOVE are what
`price_gate.py` computed, and that tool SKIPS every row carrying no `v` field - rows the builder admits.
Three of its four values are therefore one or two ticks off the exchange: it says CAMS 10-06 opened at
688.25 where the exchange's own 09:15 bar opens at **684.15**. The DIRECTION of the finding stands; the
figures are approximations and are superseded by the table here. Second, an earlier verdict that the
corrected gate still failed three of four cases compared our 09:15-15:30 session bars against the feed's
**daily** bar. That is not a like-for-like yardstick: on this feed the daily open and low follow a
different convention (CAMS 10-06 daily open 688.00 against its own 09:15 bar's 684.15; BSE 10-06 daily low
3206.50 against every one of its 73 intraday bars, which bottom at 3209.00). Against the intraday bars,
which is the same window we build, three of the four cases are exact on all four prices.

THE ONE REMAINING OPEN ITEM - BEL 2026-10-08, and it is a DATA question, not a rule question. That tape is
a PARTIAL capture: its first in-session row is 12:15:18, so its "day" open and high are the first prices
after noon and are not comparable to anything (this is the same partial-capture fact that made CUPID's
10-08 close in the five-way check the last price RECEIVED rather than the official close). Its LOW is the
only comparable figure, and it needs an explanation: our 366.25 is 0.10 BELOW the exchange's own session
low of 366.35, and a subset window cannot print a lower low than the whole session. So either our capture
holds a print the exchange's bars do not (a bad tick), or the intraday series omits it - and the daily bar
agrees with neither, claiming 366.20. RESOLVED, and by the tape. `.freebuff/bel_1008_low_probe.py` found that rows at or below 366.30 number
exactly ONE in the whole captured window - 14:27:41, p = 366.25, q = 20 - and the builder's `price_only`
counter shows it advanced no volume, which is why the trade-gated rule excludes it and the exchange's bars
do not contain it either. Our low is therefore 366.35, the exchange's own low, and the 10-08 low is not an
open item. What it IS is the reason the two-gate loosening was withdrawn: it was the only case among the
four where that loosening changed a value, and it changed it against the exchange.

NOT YET DONE, AND IT MUST BE DONE AS ONE UNIT. The caches in `backtest/f1/cache/` are still the pre-8.27X
build (they are internally consistent, which is why a partial rebuild would be worse than none: DISCOVERY
is the 10-06/10-07 PAIR, so rebuilding only one of them silently mixes two gates inside one split):

    python backtest/tapeflow.py build 2026-10-06 2026-10-07     # discovery, as a pair
    python backtest/tapeflow.py build 2026-10-08                # held out
    # then re-score both splits and re-run:  node orderflow/f1ParityVerify.js

Until that runs, every OHLC-derived number written down so far (bar direction, MFE/MAE, VWAP-to-bar
comparisons, the recorded scores) is pre-8.27X. The live path is changed but its parity proof is one of the
things the re-score feeds, so `node orderflow/f1ParityVerify.js` is expected to fail until then - it
compares the live module against research trades written before this change.
