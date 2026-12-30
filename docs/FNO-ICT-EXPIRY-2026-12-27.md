# All strategies, a new ICT test, and NIFTY expiry-day F&O — 2026-12-27

Three questions this round:
1. backtest all strategies again;
2. is there a new ICT strategy that works;
3. can we get a working F&O (expiry) strategy, guided by SSRN research.

Every number below comes from a run in this repo. Nothing is typed by hand.
The two new scripts from today are `scripts/backtest_ict_nifty_expiry.py` and
`scripts/backtest_fno_expiry_0dte.py`.

---

## 1. Backtest all strategies — state after the re-run

### 1.1 Swing catalogue — re-run today

`python scripts/backtest_all_strategies.py` (re-ran 2026-12-27):
23 strategies · 624,028 trades · 465 stocks · 2022-12-22 → 2026-12-03 · 0.341% round-trip cost.
Exit chosen only on the in-sample half (before 2024-07-01); the number below is what that
exit did on the held-out half.

**3 of 23 strategies make money out of sample:**

| strategy | exit | OOS trades | OOS net % / trade | OOS PF |
|---|---|---|---|---|
| Earnings-style gap & go | trail3 | 421 | +0.76 | 1.22 |
| Golden cross | trail3 | 770 | +0.03 | 1.01 |
| VCP tightening break | rr3_40 | 1,270 | +0.01 | 1.00 |

The other 20 are negative OOS. Full table: `data/swing_backtest_all.json`,
`docs/BACKTEST-ALL-2026-12-06.md` §1.

### 1.2 Intraday catalogue — latest artifact (2026-12-06)

39 rules in `vendor/market-lab/lab/strategies.py` (PDL sweep, ORB, FVG retest, BOS, VWAP, …):
**0 of 39 positive out of sample** (`data/intraday_backtest_all.json`, `docs/BACKTEST-ALL-2026-12-06.md` §2).
Before cost 11 of 34 measured rules have a positive gross expectation; round-trip cost in R
is larger than that edge for nearly all of them.

### 1.3 Live intraday strategies — latest artifact (2026-12-23)

`data/backtest_all_live_strategies.json` (1,066 symbols, 15m and 5m tapes, 0.06% MIS cost,
IS/OOS split).

| strategy | OOS n | OOS PF | OOS E(R) |
|---|---|---|---|
| Gap_Go_Aligned | 227 | **1.15** | +0.136 |
| V8_Confluence_15m | 2,959 | **1.11** | +0.029 |
| Old_Fake_Breakout_V2 | 1,070 | **1.07** | +0.010 |
| V4_NF_15m / V5_Unfilt_15m / V6_NF_15m | 8–9k | 1.01–1.02 | −0.002…+0.005 |
| V9_3D_15m | 2,466 | 1.01 | +0.027 |
| V1_Old_Sweep, Base_V3, V7/V10/V11, New_Breakout_V2_5m | — | 0.79–0.97 | negative |

The two new live-tracker finalists (FVG Morning Short: 1,262 trades, PF 1.12;
All-Highs Sweep + OF: 1,348 trades, PF 1.13) are measured in
`data/fvg_of_final_champions_wide.json` and `data/sweep_orderflow_combined_fno.json`.
Both edges are thin; both are paper-live candidates.

### 1.4 Scanner presets — latest artifact (2026-12-14)

`data/scanner_backtest_presets.json` (25 rows, full-window, not OOS):
best row `panic_dip_15_50dma` — PF 2.53, +65.3%, 215 trades, 13.96% max DD.
`delivery_breakout` (20/10/20) PF 1.35, +63.1%; `gap_and_go` PF 1.27, +67.5%.
These are in-sample selections (see `docs/BETTER-STRATEGY-2026-11.md` §12–13).

**Bottom line:** across the whole book, only a handful of rules are above break-even out
of sample, and none has a large edge. The swing table, the 39-rule intraday catalogue and
the live list all say the same thing.

---

## 2. A new ICT strategy — what the honest tests say

### 2.1 Already measured across 995 stocks (15m, 577 sessions)

`data/backtest_ict_honest_full_universe.json` — train before 2025-10-01, OOS after;
0.06% cost inside the simulator; 95% CI on E(R).

| model | trades | WR | PF | E(R) | 95% CI | Train PF | OOS PF |
|---|---|---|---|---|---|---|---|
| **ICT 2022 — PDH sweep short → MSS → FVG → 2R** | 14,315 | 52.0% | **1.09** | **+0.0168** | [+0.004, +0.029] | 1.21 | 1.06 |
| **ICT OTE 0.618–0.786 — PDH short** | 13,115 | 46.8% | **1.09** | **+0.0298** | [+0.007, +0.053] | 1.29 | 1.04 |
| ICT 2022 — PDL long | 17,310 | 44.5% | 0.92 | −0.0387 | [−0.051, −0.027] | 0.71 | 0.98 |
| Judas Swing short | 25,385 | 40.8% | 1.01 | −0.0023 | [−0.019, +0.014] | 1.05 | 1.00 |
| Silver Bullet (10:00–11:00) short | 4,131 | 51.6% | 1.03 | +0.0098 | [−0.012, +0.031] | 1.05 | 1.03 |
| FVG 50% CE + HTF + RVOL long/short | 6–8k | 35–38% | 0.88–0.91 | negative | below 0 | ≤1.0 | 0.88 |

Only two rows have a CI above zero: **ICT 2022 PDH short** and **OTE PDH short**, both
short-only. Their edge is about +0.02R to +0.03R per trade after cost — the same size as
the FVG and All-Highs finalists. That is a thin, paper-live edge, not a "wonderful" one.
The GitHub sweep+MSS+FVG variant (`data/backtest_github_ict_sweep_1006.json`) showed
PF 1.44–1.58 on 64–66 trades per half, but the CI spans zero; sample too small.

### 2.2 NIFTY index, all sessions vs expiry sessions — new test today

`python scripts/backtest_ict_nifty_expiry.py` · 327 NIFTY 1m sessions
(2025-07-18 → 2026-12-18, 64 expiry sessions), 5m bars, 6 bps cost, stop first,
split 2026-03-01. Rule: the same ICT 2022 / OTE logic on the index (no volume filter —
the index tape carries zero volume).

| variant | n | WR | PF | E(R) | 95% CI | OOS PF |
|---|---|---|---|---|---|---|
| ICT 2022 PDH short, all days | 55 | 38.2% | 0.58 | −0.282 | [−0.594, +0.030] | 0.50 |
| ICT 2022 PDH short, expiry days only | 14 | 42.9% | 0.63 | −0.229 | [−0.888, +0.430] | 1.24 (n=7) |
| ICT OTE PDH short, all days | 29 | 31.0% | 0.54 | −0.463 | [−1.092, +0.166] | 0.18 |
| ICT 2022 PDL long, all days | 53 | 34.0% | 0.47 | −0.385 | [−0.718, −0.053] | 1.22 |

**Result: the NIFTY-index version does not work on this tape, and the expiry-day subset
is too small (14 trades) and negative.** The positive ICT rows are a broad-universe,
stock-level effect, not an index effect.

**ICT verdict:** there is no new "wonderful" ICT strategy here. The best ICT candidate is
the already-known **ICT 2022 PDH short on liquid stocks** (PF 1.09, OOS 1.06, +0.017R after
cost). It deserves a paper-live test at small size, not real size.

---

## 3. F&O on expiry day — SSRN evidence + first model backtest

### 3.1 What the research says (SSRN / peer-reviewed)

| source | finding |
|---|---|
| **SSRN 7722539** — *Variance Time and the 0-DTE Straddle* (Mathurawale & Sharma), NIFTY 1-min, Nov-2023 → May-2025 | On NIFTY expiry day **implied variance exceeds realised by ≈1.37× (vol ratio ≈1.17, 95% CI 1.08–1.26)**. Session variance is front-loaded (12.6% in the first 5 minutes); intraday trend widens moves to settlement by 1.22×; convexity cuts the short-straddle payout. Explains why short straddles decay slower intraday one session before expiry. |
| **SSRN 7684463** — *The Mathematics of TBS: Time-Based Straddles* | Exact theta-gamma identity; expected P&L of a short straddle = variance-risk-premium × dollar gamma. **Stop-loss / re-entry rules on observable prices do not change expected P&L when IV = realised vol**; they only reshape the distribution. |
| **SSRN 7162898** — Perz, *Profitability of Selected 0DTE Index Options Strategies* | SPX 0DTE iron condors were profitable over 12 months of 1-minute data; 0DTE implied vol is overstated relative to realised vol. |
| **SSRN 6564078** — Elms, *From Pinning to Amplification*, 2016–2025, 1.6M SPY option records | **No evidence of pinning** in the modern weekly/0DTE sample. Highest ATM open-interest days had 16% wider ranges — gamma amplification, not pinning. |
| **SSRN 7330098** — Garcia-Ares et al., *The Price Impact of Hedging Expiring Index Options* | Market-maker delta-hedge **unwinding concentrates in the last 30 minutes before expiry**, moving index futures returns and volatility. |
| **SSRN 7691341** — Veldanda, *The 15:50 Candle* (pre-registered, SPX 0DTE) | A strong 15:50 one-minute candle (body ≥60% of range) was right 57.5% of 644 trades on 2021–2026. |
| **Review of Derivatives Research (2025)** — multiple-index expiry in India | After the expiry-day change, NIFTY / BANKNIFTY volume and volatility rose on expiry day (expiry-day anomaly). |

Take-away: the only documented, repeatable premium is the **expiry-day variance risk
premium** (sell options when IV > realised); pinning is not a reliable edge in modern
data, and the last 30 minutes have a hedge-unwind effect. Costs are the main enemy:
0DTE premiums are small, so a 4-leg basket pays a large cost in R.

### 3.2 What we tested today — `scripts/backtest_fno_expiry_0dte.py`

- **Data:** NIFTY 1-minute tape, 327 sessions (2025-07-18 → 2026-12-18), **64 expiry
  sessions** (Tuesday from 2025-09-01, Thursday before). Lot 65.
- **Pricing:** Black-Scholes, IV = 20-day realised vol × 1.15 (baseline; sensitivity
  1.0 and 1.30), time to 15:30 shrinking bar by bar.
- **Costs:** ₹20/order brokerage, STT 0.1% on sell premium, exchange 0.03503%, GST 18%,
  SEBI, stamp, plus 0.5 option points slippage per leg side.
- **Important caveat:** option premiums are **modelled, not real quotes**. The repo has
  no historical option-chain database. The test measures whether the SSRN variance-risk
  premium survives costs on the real NIFTY path — it is not a replay of traded prices.

| strategy | n | WR | PF | avg net / session | total net | OOS avg | OOS PF |
|---|---|---|---|---|---|---|---|
| A. Short ATM straddle, 09:21 → settlement | 57 | 38.6% | 0.30 | **−₹2,549** | −₹145,282 | −₹2,628 | 0.33 |
| B. Iron condor ±0.5% / ±1.2%, 09:21 → settlement | 57 | 15.8% | 0.10 | **−₹1,457** | −₹83,066 | −₹1,716 | 0.13 |
| C. Short ATM straddle, 13:30 → settlement | 57 | 43.9% | 0.27 | **−₹1,557** | −₹88,773 | −₹1,358 | 0.37 |
| D. Last-30-min momentum, 15:00 ATM option → settlement | 29 | 27.6% | 1.17 | **+₹98** | +₹2,842 | −₹154 | 0.78 |

IV sensitivity (avg net per expiry session, A / B / C / D):
- IV ×1.0: −₹3,084 / −₹1,600 / −₹1,854 / +₹171
- IV ×1.15: −₹2,549 / −₹1,457 / −₹1,557 / +₹98
- IV ×1.30: −₹1,978 / −₹1,288 / −₹1,240 / +₹20

**Result: no expiry-day F&O strategy survives cost here.**
- Selling 0DTE premium loses even when IV is set to 1.30× realised vol. The loss is
  driven by the fat left tail (single-day losses up to ~₹40k per lot) plus the cost/slippage
  on small 0DTE premiums; this matches the earlier corrected 09:20 strangle audit
  (`data/strangle_backtest_v2_results.json`: 304 NIFTY sessions, −₹367/session, PF 0.32).
- The last-30-minute momentum idea has a positive mean on the full sample but the CI spans
  zero (`[−₹545, +₹741]`) and the out-of-sample half is negative. Not validated.
- The old files in `data/backtest_results/fno/` (`summary_fno.json` claims 100% win rate,
  PF 94,196) come from `backend_py/engine/fno_backtest_engine.py`, which **does not use
  real option data**: it hard-codes a PCR cycle and synthesises max-pain strikes. They
  must not be quoted as F&O results.

### 3.3 Why this is hard — and what would actually move it

1. **Real option-chain history is the missing input.** Every premium-selling test here
   lives or dies on the IV assumption. NSE publishes daily bhavcopy but not historical
   intraday option premiums. Without a vendor (or a recorded chain archive), 0DTE backtests
   stay model tests.
2. **Cost in R is the killer on expiry day.** Near expiry, the ATM straddle premium is
   only ~0.3–0.6% of spot, while slippage + charges are ~₹250–450 per 2–4-leg basket.
   The SSRN 1.37× variance premium exists, but it is smaller than that friction on the
   days where the tail does not hit.
3. **Pinning is not a safe edge in 2025–2026 data.** SSRN 6564078 finds amplification,
   not pinning. Any "sell max pain" rule should be treated as a gamma-short bet, with the
   tail sized for.
4. **For index F&O without options, use futures on the real tape.** The only real-tape
   expiry work in the repo is `scripts/all_indices_expiry_backtest.py` (index futures,
   20 sessions, 4 indices, +22.2%, PF 2.40, n=48) — small sample, 20 days only, one regime.

### 3.4 Practical next step for F&O

- **Do not put any expiry-day options seller live yet.** No tested variant is positive
  after cost.
- If the goal is a real F&O strategy now, the only honest path is to **record the option
  chain** (live snapshots at 09:20, 13:30, 15:00, 15:25 for NIFTY weekly ATM ± 5 strikes)
  for 4–6 weeks, then re-run this exact script on quoted premiums instead of Black-Scholes.
- Keep the 09:20 strangle engine on paper only; the corrected audit says it loses
  ₹367/session (before any real option quotes), and the live call file shows the same
  structure.

---

## Files from this round

| file | what |
|---|---|
| `scripts/backtest_ict_nifty_expiry.py` | new: NIFTY ICT 2022 / OTE, all days vs expiry days |
| `scripts/backtest_fno_expiry_0dte.py` | new: NIFTY expiry-day 0DTE straddle / condor / last-30-min model test |
| `data/backtest_ict_nifty_expiry.json` | output of the above |
| `data/fno_expiry_0dte_results.json` | output of the above (incl. IV sensitivity) |
| `data/swing_backtest_all.json` | refreshed 2026-12-27 (23 strategies) |
| `data/backtest_all_live_strategies.json` | latest artifact (2026-12-23) |
| `data/backtest_ict_honest_full_universe.json` | 995-stock ICT study (existing) |
| `docs/measurements/research/fvg/FVG_DEEP_RESEARCH.md` | 60-source FVG evidence base (existing) |

No live strategy was changed, no order code was touched, and nothing was committed.

---

## 4. Expanded F&O grid (second pass, same day)

Asked for "more" results, I ran a wider grid instead of a single row.

### 4.1 NIFTY expiry-day option grid — `scripts/backtest_fno_expiry_grid.py`

150 combinations on the same 64 expiry sessions (premiums still Black-Scholes, not quotes):

- 135 short-vol rows: short straddle/strangle (OTM 0%, 0.25%, 0.5%) at 09:21, 10:30, 12:00,
  13:30, 14:00; stop 0 / 1.5x / 2x; IV x1.0, 1.15, 1.30.
- 6 credit-spread rows at 09:45 (trend side and fade side; 0.5% short / 1.0% long).
- 3 last-30-minute momentum rows (candle body >= 0.5 / 0.6 / 0.7 of range; entry 15:01 open).
- 6 opening-range rows: 15m ORB break before 12:00, buy ATM option at the next minute
  open; hold to 15:28 or stop 0.5x / target 1.5x; IV x1.0, 1.15, 1.30.

**Grid outcome: 150 rows tested, 11 positive on the full sample, 18 positive out of sample.**
With 150 random tries, 11-18 positive rows is close to what chance produces; a row being
positive is not evidence by itself.

Best family by far — **ORB 15m ATM option buy, expiry day only**:

| variant | IV x | n | WR | PF | avg net | 95% CI (avg) | IS PF | OOS PF |
|---|---|---|---|---|---|---|---|---|
| hold to 15:28 | 1.15 | 57 | 36.8% | 1.58 | +Rs718 | [−559, +1,996] | 1.51 | 1.51 |
| hold to 15:28 | 1.30 | 57 | 35.1% | 1.31 | +Rs443 | [−842, +1,728] | 1.26 | 1.26 |
| stop 0.5x / target 1.5x | 1.15 | 57 | 59.6% | 1.41 | +Rs207 | [−149, +564] | 1.23 | 1.54 |
| stop 0.5x / target 1.5x | 1.30 | 57 | — | 1.28 | +Rs160 | — | — | — |

Honesty checks on the ORB row (IV x1.15):

- **Tail-driven.** Hold version: 5 best days make 168% of the total net (+Rs40,938);
  PF after removing the top 5 trades is **0.60**. Stop version: top 5 = 100% of net;
  PF without top 5 = **1.00**, median +Rs561, 34/57 winning sessions.
- **Not positive in 2025:** hold avg +Rs7 (PF 1.01, n=19); 2026 avg +Rs1,074 (PF 1.83).
  The stop version is −Rs185 in 2025 and +Rs403 in 2026.
- **CI spans zero** at every IV assumption, and option premiums are modelled, not quoted.

Verdict: this is the first expiry-day options row with a positive mean in both halves and
across IV assumptions, so it is worth a **paper test on real quotes**. It is not proven:
the mean comes from a few large expiry-day trend moves.

### 4.2 Expiry-day stock futures on the 204 F&O names — `scripts/backtest_fno_stock_expiry.py`

Real 15m tape (137 sessions, 2026-03-13 -> 2026-10-01, 27 expiry Tuesdays), futures-level
entry/exit, 0.06% cost, 2R target, stop first. Six strategies, each run on all days and
on expiry days only:

| strategy | scope | n | WR | PF | E(R) | 95% CI | OOS PF |
|---|---|---|---|---|---|---|---|
| S1 ORB15 | all | 20,215 | 44.4% | 0.81 | −0.067 | [−0.078, −0.056] | 0.82 |
| S1 ORB15 | expiry | 4,087 | 47.4% | 0.96 | −0.014 | [−0.040, +0.011] | 0.94 |
| S2 Sweep PDH short | all | 2,826 | 38.7% | 0.94 | −0.041 | [−0.094, +0.012] | 0.97 |
| S2 Sweep PDH short | expiry | 539 | 39.3% | 0.98 | −0.013 | [−0.136, +0.109] | **1.15** |
| S2 Sweep PDL long | expiry | 645 | 30.7% | 0.66 | −0.267 | [−0.376, −0.158] | 0.70 |
| S3 Gap and go | expiry | 214 | 46.3% | 0.90 | −0.033 | [−0.131, +0.065] | **1.35** |
| S4 First-hour momentum | expiry | 2,760 | 46.9% | 0.96 | −0.015 | [−0.046, +0.016] | 0.97 |
| S5 ORB30 | expiry | 3,593 | 47.7% | 0.95 | −0.017 | [−0.042, +0.008] | 0.95 |

**No expiry-day stock-futures strategy is positive over the full window.** Two expiry
subsets are positive out of sample only (S2 Sweep PDH: OOS PF 1.15 on 260 trades;
S3 Gap and go: OOS PF 1.35 on 89 trades), while their in-sample halves are negative —
that is noise, not an edge.

### 4.3 Why the numbers are "this little"

1. **The cost is the largest term.** On expiry day a 0DTE ATM option premium is small, so
   ~Rs250-450 of round-trip cost and slippage is a large share of the trade. Every
   premium-selling row loses even when the IV assumption is generous.
2. **A large search does not create edge.** 150 option rows gave 11 full-sample positives
   and 18 OOS positives; only one family (ORB long option) is positive in both halves
   across IV assumptions, and even that is carried by 5 days.
3. **More trades or bigger filters lower quality.** The stock-futures expiry set has
   4,087 ORB trades and loses money (PF 0.96); the broad catalogue shows the same thing
   (0 of 39 intraday rules positive OOS).
4. **The only honest lever for "more"** is capital and position size on the thin edges
   that survive (ICT 2022 PDH short, FVG Morning Short, All-Highs Sweep, ORB long option
   on expiry), plus a real option-chain feed to replace modelled premiums. Raising the PF
   by picking the best row of a big grid would be fitting, not improvement.

---

## 5. Trade counts and trades per day

### 5.1 NIFTY expiry-day option grid (`scripts/backtest_fno_expiry_grid.py`)

150 rows tested on 64 expiry sessions (out of 327 sessions). No row gives more than one
trade per expiry day, because each row is one fixed entry rule per session.

| strategy row | trades tested | trades per expiry day |
|---|---|---|
| ORB 15m ATM option buy (hold or stop/target; IV 1.0-1.3) | 57 | 0.89 |
| Short straddle 09:21 (hold), same for 0.25%/0.5% strangles at other entry times | 57 (most rows 30-58; a few 6-15) | 0.89 (rows with stops/skips 0.1-0.9) |
| Credit spread 09:45 (trend / fade) | 50 / 52 | 0.78 / 0.81 |
| Last-30-min momentum (body 0.5 / 0.6 / 0.7) | 36 / 29 / 21 | 0.56 / 0.45 / 0.33 |

Earlier 0DTE test (`data/fno_expiry_0dte_results.json`), 64 expiry sessions: both straddles
and the iron condor 57 trades = 0.89/day; last-30-min 29 trades = 0.45/day.

### 5.2 Expiry-day stock futures, 204 F&O stocks, 137 sessions, 27 expiry days

These counts are per day across the whole stock list (204 stocks). Per one stock per
expiry day, every strategy fires less than once (0.04-0.74 trades).

| strategy | all days tested / per day | expiry days tested / per expiry day | per stock per expiry day |
|---|---|---|---|
| S1 ORB15 | 20,215 / 147.6 | 4,087 / 151.4 | 0.74 |
| S2 Sweep PDH short | 2,826 / 20.6 | 539 / 20.0 | 0.10 |
| S2 Sweep PDL long | 2,902 / 21.2 | 645 / 23.9 | 0.12 |
| S3 Gap and go | 1,621 / 11.8 | 214 / 7.9 | 0.04 |
| S4 First-hour momentum | 13,231 / 96.6 | 2,760 / 102.2 | 0.50 |
| S5 ORB30 | 17,646 / 128.8 | 3,593 / 133.1 | 0.65 |

### 5.3 Other tests already on disk

| test | trades tested | trades per day |
|---|---|---|
| NIFTY ICT, 327 sessions (`backtest_ict_nifty_expiry.json`) | PDH short 55; OTE 29; PDL long 53 | 0.17 / 0.09 / 0.16 per day; on expiry days 0.22 / 0.06 / 0.27 |
| ICT on 995 stocks, 577 sessions (`backtest_ict_honest_full_universe.json`) | 1,056 to 28,316 per strategy (16 strategies) | 1.8 to 49.1 per day across 995 stocks (0.002-0.05 per stock per day) |
| 15 live intraday strategies (`backtest_all_live_strategies.json`) | 169,851 total (647 Gap_Go to 24,793 New Breakout) | 5.1 to 195.2 per day across ~1,006 stocks (15m: 138 sessions; 5m/1m: 127) |
| Swing, 23 strategies, 465 stocks (`swing_backtest_all.json`) | 624,028 | about 645 per day across all stocks and strategies (~968 sessions) |
| 39-rule 5m intraday catalogue, 454 stocks (`intraday_backtest_all.json`) | 4,160,065 | about 14,000 per day across all stocks and rules (~298 sessions, estimate) |

Read the stock counts as signals across the whole list. On one chart the rate per strategy
is below one trade per day for every expiry-day stock rule, and below one trade per expiry
day for every NIFTY expiry option rule.

---

## 6. ORB expiry row: filter test (`scripts/backtest_orb_expiry_filters.py`)

Goal: see if simple filters make the ORB long-option row stop depending on its 5 best
days. Data and model as before (64 expiry sessions, Black-Scholes premiums, IV x1.15,
full cost stack). Filters: minimum opening-range size (0, 0.15, 0.25, 0.35, 0.5, 0.75%
of the 09:15 open), last entry time (10:30, 11:00, 12:00), time exit (11:00, 12:00,
13:00, 14:00, 15:28), hold or stop 0.5x / target 1.5x. 144 rows tested; 31 stay positive
after removing their 5 best trades (and all 31 also have both halves positive).

"No top 5" = remove the 5 best trades of that row, then recompute PF and average.
"Intrabar" = stops and targets trigger on minute high/low, stop checked first.

| variant (IV x1.15) | n | WR | PF | avg net | PF no top 5 | avg no top 5 | IS PF (n) | OOS PF (n) |
|---|---|---|---|---|---|---|---|---|
| baseline: hold, no range filter, exit 15:28 | 57 | 38.6% | 1.59 | +Rs703 | **0.61** | −Rs507 | 1.80 (27) | 1.46 (30) |
| hold, range >= 0.35%, exit 15:28 | 28 | 42.9% | 2.03 | +Rs1,202 | **0.22** | −Rs1,104 | 4.18 (11) | 1.56 (17) |
| stop/target, no range filter, exit 15:28 | 57 | 59.6% | 1.38 | +Rs197 | 0.98 | −Rs11 | 1.23 (27) | 1.49 (30) |
| stop/target, range >= 0.25%, exit 12:00, intrabar | 45 | 64.4% | 1.73 | +Rs277 | 1.14 | +Rs60 | 1.74 (20) | 1.73 (25) |
| **stop/target, range >= 0.35%, exit 12:00, intrabar** | 28 | 67.9% | 2.35 | +Rs471 | **1.32** | +Rs135 | 3.21 (11) | 2.05 (17) |
| stop/target, range >= 0.35%, exit 15:28, intrabar | 28 | 67.9% | 2.25 | +Rs455 | 1.26 | +Rs115 | 3.21 (11) | 1.93 (17) |
| stop/target, range >= 0.50%, exit 12:00, intrabar | 15 | 66.7% | 1.73 | +Rs305 | **0.59** | −Rs260 | 1.04 (4) | 1.98 (11) |

Findings:

1. **Range size alone does not fix it.** With the hold exit, a bigger opening range raises
   the average (+Rs1,202) but makes tail dependence worse (no-top-5 PF 0.22).
2. **Range + stop/target fixes it at the base IV.** At range >= 0.35% with stop 0.5x /
   target 1.5x, 19 of 28 trades hit the target, the average is +Rs471, and profit stays
   positive without the 5 best trades (PF 1.32, +Rs135). In-sample PF 3.21 (11 trades),
   out-of-sample PF 2.05 (17 trades).
3. **Time exit adds almost nothing.** Exits at 12:00, 13:00, 14:00 and 15:28 are within
   Rs30 of each other, because the stop or target closes most trades early. Entry cutoff
   10:30, 11:00 and 12:00 give nearly the same rows.
4. **Fragile points:** (a) the threshold is a cliff — 0.50% drops to no-top-5 PF 0.59;
   (b) the sample is small, 28 trades (11 in-sample); (c) at IV x1.30 the no-top-5 edge
   nearly disappears (PF 1.05, +Rs25; full PF 1.94, OOS PF 1.57), at IV x1.0 it is PF 1.14
   (+Rs56); (d) 144 rows were tested, so a few good rows are expected by chance; (e) the
   stop fills at the exact level, with no gap-through slippage, and premiums are modelled.

Verdict: the best simple filter is **opening range >= 0.35% of the open, plus a 0.5x stop
and 1.5x target**. It removes the dependence on 5 big days at the base IV assumption, so
it moves from "one tail day away from nothing" to "worth a paper test on real quotes".
It is still a 28-trade, single-threshold result, not a proven edge.

---

## 7. Trying for more trades and higher PF (`scripts/backtest_orb_expiry_more.py`)

Complaint: too few trades and PFs too low. Two tests to see if that can be fixed.

### 7.1 Repeat entries on the same expiry day (NIFTY 1m, 64 sessions, IV x1.15)

After a trade closes (stop, target or time exit), allow a new breakout entry outside the
same 09:15-09:29 range, up to 2 or 3 entries per day. Cutoff 11:00, intrabar stop 0.5x /
target 1.5x.

| range | entries/day | exit | trades | per day | WR | PF | avg net | PF no top 5 | avg no top 5 | IS PF | OOS PF |
|---|---|---|---|---|---|---|---|---|---|---|---|
| >= 0.35% | 1 | 12:00 | 28 | 0.44 | 67.9% | 2.35 | +Rs471 | 1.32 | +Rs135 | 3.21 | 2.05 |
| >= 0.35% | 2 | 12:00 | 47 | 0.73 | 55.3% | 1.07 | +Rs41 | 0.66 | −Rs209 | 1.16 | 1.03 |
| >= 0.35% | 3 | 12:00 | 63 | 0.98 | 54.0% | 0.93 | −Rs38 | 0.65 | −Rs226 | 1.08 | 0.86 |
| >= 0.25% | 1 | 12:00 | 45 | 0.70 | 64.4% | 1.73 | +Rs277 | 1.14 | +Rs60 | 1.74 | 1.73 |
| >= 0.25% | 2 | 12:00 | 75 | 1.17 | 56.0% | 0.99 | −Rs6 | 0.71 | −Rs159 | 0.94 | 1.02 |
| no filter | 1 | 12:00 | 57 | 0.89 | 63.2% | 1.53 | +Rs206 | 1.08 | +Rs32 | 1.43 | 1.60 |
| no filter | 2 | 12:00 | 96 | 1.50 | 56.2% | 0.97 | −Rs13 | 0.75 | −Rs132 | 1.09 | 0.90 |

More trades by re-entry does not work: PF drops from 2.35 to 1.07 (2 entries) and 0.93
(3 entries). The second and third breakouts of the same range are mostly false breaks
after the first option has already stopped out. Hold exits cannot re-enter (no time left).

### 7.2 Extra index sample: NIFTY and BANKNIFTY Thursday 5m sessions (28 each, May-Nov 2026)

Same ORB rule on 5m bars (range 09:15-09:29, entry next 5m open, intrabar stop 0.5x /
1.5x); IV from prior 3 sessions' 5m realised vol x1.15; cutoff 11:00, exit 15:25.
**Caveat: these dates are Thursdays, not Tuesday expiry days. All are after 2026-03-01,
so there is no in-sample half, and the sample is 28 sessions.**

| index | range | trades | per session | WR | PF | avg net | PF no top 5 | avg no top 5 |
|---|---|---|---|---|---|---|---|---|
| NIFTY | any | 24 | 0.86 | 54.2% | 0.82 | −Rs83 | 0.38 | −Rs367 |
| NIFTY | >= 0.35% | 13 | 0.46 | 61.5% | 0.90 | −Rs49 | 0.24 | −Rs602 |
| BANKNIFTY | any | 22 | 0.79 | 72.7% | 2.10 | +Rs433 | 1.26 | +Rs130 |
| BANKNIFTY | >= 0.35% | 17 | 0.61 | 88.2% | 4.79 | +Rs819 | 2.80 | +Rs551 |
| both, >= 0.35% | | 30 | 0.54 | 76.7% | 2.32 | +Rs443 | 1.59 | +Rs239 |

BANKNIFTY on these Thursdays looks strong, but it is 17 trades, NIFTY fails (PF 0.90),
and the dates are not Tuesday expiry days. Treat it as a lead for a paper test, not proof.

### 7.3 What this means

There is no honest way to get both more trades per day and a higher PF from this data:
repeat entries add trades but cut PF to about 1.0 or below, and every extra filter or
index halves the already small sample. Higher PF on a few trades is easy to find in a
grid and easy to lose out of sample. The limit is the number of expiry sessions with
real option-chain prices (none in the repo) and the small edge left after costs.

---

## 8. Rules with one trade on every expiry day (`scripts/backtest_nifty_expiry_daily.py`)

Question: are there NIFTY expiry-day option rules that give at least one trade per expiry
day, with an honest PF above 1? Answer: **yes, six rows pass the strict checks; all six
buy options (long volatility). Every short-straddle and short-strangle row fails.**

Setup: 64 expiry sessions; the main sample is the 57 sessions that have 20 prior daily
closes for the IV estimate and a full day of 1m bars. Premiums are Black-Scholes at
IV = 20d realised vol x1.15, full costs, lot 65, stop checked first on minute high/low.
248 rows tested: 132 long single ATM option (11 entry times x 4 directions x 3 exits),
44 long ATM straddle (11 times x 4 exits), 36 short ATM straddle (6 times x 6 exits),
36 short strangle 0.25%/0.5% (6 times x 2 OTM x 3 exits).

Pass = one trade on every usable expiry session (n = 57) AND PF > 1 overall AND PF > 1
in-sample AND PF > 1 out-of-sample AND PF > 1 after removing the 5 best trades.

Counts: 80 rows trade on every usable session, 20 have PF > 1, 9 keep PF > 1 in both
halves, **6 pass all checks**.

| Passing rule (IV x1.15) | Trades | Per usable day | WR | PF | Avg net | PF no top 5 | IS PF | OOS PF |
|---|---|---|---|---|---|---|---|---|
| Buy ATM straddle 09:21, stop −50%, target +50% | 57 | 1.00 | 75.4% | **2.00** | +Rs698 | 1.56 | 3.73 | 1.42 |
| Buy ATM straddle 09:30, stop −50%, target +50% | 57 | 1.00 | 73.7% | **1.75** | +Rs584 | 1.37 | 4.01 | 1.15 |
| Buy ATM straddle 09:45, stop −50%, target +50% | 57 | 1.00 | 71.9% | **1.58** | +Rs452 | 1.22 | 2.59 | 1.17 |
| Buy ATM straddle 09:21, stop −50%, target +25% | 57 | 1.00 | 86.0% | **1.50** | +Rs236 | 1.20 | 2.10 | 1.25 |
| Buy ATM put 10:30, stop −50%, target +50% | 57 | 1.00 | 68.4% | **1.49** | +Rs194 | 1.13 | 2.09 | 1.23 |
| Buy ATM straddle 10:30, stop −50%, target +50% | 57 | 1.00 | 68.4% | **1.37** | +Rs305 | 1.06 | 1.74 | 1.17 |

Trade count: each passing row gives exactly one trade on every usable expiry session:
1.00 per usable expiry day, 0.89 per all 64 expiry days. With a fallback IV for the 4 early
sessions (all 61 expiry sessions with a full day of bars): straddle 09:21 gives n = 61
(1.00 per full expiry day, 0.95 per all 64), PF 2.02, no-top-5 PF 1.60, IS 3.47, OOS 1.42;
put 10:30 gives n = 61, PF 1.48, no-top-5 PF 1.14. Three expiry sessions have partial
1m bars and are not traded.

Why the long straddle works in this model: of 57 trades, 42 hit the +50% target, 12 hit
the −50% stop, 3 exited at 15:28. Risk and reward are nearly equal (+50% vs −50% of
premium), so a 75% target rate gives PF near 2. The edge is simply that expiry-day moves
in this sample exceeded the trailing 20-day realised vol x1.15 used as IV.

Honest limits (read before trusting the PF):

1. **Very sensitive to option price.** Straddle 09:21 at IV x1.30: PF 1.30, no-top-5
   PF 0.98, OOS PF 0.85. At IV x1.0: PF 3.16. If real expiry options price near 1.3x
   trailing realised vol, the edge is gone. Premiums are modelled, not real quotes.
2. **Fills are ideal.** Stop at exactly −50% and target at exactly +50% of premium, with
   0.5 point slippage per leg side. Expiry-day ATM option bid-ask is often wider.
3. **Short volatility all fails.** Short ATM straddle best PF 0.66; short strangle best
   full-sample PF 0.38; not one short-vol row has PF > 1 on the full trade set.
4. **Direction:** long calls fail (best 1.00 at 09:21). Long puts pass only at 10:30,
   which may be index drift in this sample; momentum and fade scripts do not pass.
5. **Multiple testing:** 248 rows tested, 6 pass, all from one family (buy options,
   09:21-10:30). The neighbouring entries and two targets agree, which helps, but this is
   not out-of-sample proof on real quotes.
