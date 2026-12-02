# Fake gap: 09:15 vs 09:30, intraday vs scalp

Measured 2026-11-28 on the recorded 1-minute NSE corpus. Every number below comes
from real bars - no simulated or interpolated sessions.

- **Corpus:** `data/ohlcv_1m_full`, 300 symbols, 2024-06-05 -> 2026-10-06
  (1-minute OHLCV, 715 sessions).
- **Script:** `scratch/fake_gap_study.py`
  (`--symbols 300 --jobs 6 --gap 0.5` and `--gap 1.0`).
- **Output:** `scratch/fake_gap_study.json`, `scratch/fake_gap_1pct.json`.
- **Filters:** day turnover >= Rs 5 crore, open price >= Rs 50, so the trades are
  actually fillable. Sessions missing the 09:15/09:30 bar are skipped.
- **Cost:** 0.10% round trip (brokerage + STT + exchange + stamp + GST + slippage)
  deducted from every trade. Gross is carried in the JSON.
- **Direction:** a gap is always *faded* - SHORT on a gap up, LONG on a gap down.
- **Fake gap:** the gap has traded back through the prior session's close.

## 1. How often an opening gap actually fills

| gap size | days | filled by 09:30 | by 10:00 | by close |
|---|---|---|---|---|
| 0.5 - 1% | 18,126 | 57.97% | 65.08% | 78.26% |
| 1 - 2% | 9,314 | 38.09% | 46.46% | 63.58% |
| >= 2% | 3,959 | 16.39% | 21.90% | 38.14% |
| all >= 0.5% | 31,399 | 46.83% | 54.11% | 68.85% |
| all >= 1.0% | 13,273 | 31.62% | 39.13% | 55.99% |

So the "gap fills in the first 15 minutes" story is true for about half of small
gaps and only a third of 1%+ gaps. Most gaps do **not** fill by 09:30.

## 2. Fading the gap, entry 09:15 vs 09:30 (net of 0.10%)

Gap >= 0.5%, 31,399 gap days:

| entry | exit | n | win rate | avg net | PF |
|---|---|---|---|---|---|
| 09:15 open | hold to close | 31,399 | 54.54% | **+0.144%** | **1.157** |
| 09:15 open | 1.0% target/stop | 31,399 | 57.80% | +0.062% | 1.138 |
| 09:15 open | 0.5% target/stop | 31,399 | 59.66% | -0.003% | 0.987 |
| 09:15 open | 0.3% target/stop | 31,399 | 57.93% | -0.052% | 0.689 |
| 09:30, gap already filled | hold to close | 14,591 | 49.77% | -0.064% | 0.924 |
| 09:30, gap already filled | 1.0% target/stop | 14,591 | 50.28% | -0.080% | 0.842 |
| 09:30, gap already filled | 0.5% target/stop | 14,591 | 51.66% | -0.082% | 0.714 |
| 09:30, any gap | hold to close | 31,194 | 49.27% | -0.076% | 0.911 |

Gap >= 1.0%, 13,273 gap days:

| entry | exit | n | win rate | avg net | PF |
|---|---|---|---|---|---|
| 09:15 open | hold to close | 13,273 | 54.74% | **+0.217%** | **1.209** |
| 09:15 open | 1.0% target/stop | 13,273 | 59.23% | +0.087% | 1.198 |
| 09:15 open | 0.5% target/stop | 13,273 | 60.02% | +0.000% | 1.002 |
| 09:30, gap already filled | hold to close | 4,172 | 49.88% | -0.062% | 0.935 |
| 09:30, gap already filled | 1.0% target/stop | 4,172 | 51.01% | -0.070% | 0.863 |

## 3. Year by year - the edge is decaying

| run | 2024 PF | 2025 PF | 2026 PF | 2026 avg net |
|---|---|---|---|---|
| 09:15, hold to close (>=0.5%) | 1.268 | 1.369 | **1.023** | +0.022% |
| 09:15, 1% target/stop (>=0.5%) | 1.196 | 1.390 | 0.999 | -0.001% |
| 09:30 confirmed, hold to close (>=0.5%) | 1.094 | 0.989 | **0.843** | -0.141% |
| 09:15, hold to close (>=1.0%) | 1.249 | 1.511 | 1.071 | +0.076% |
| 09:30 confirmed, hold to close (>=1.0%) | - | 1.070 | 0.860 | -0.142% |

(2026 covers 2026-01-01 -> 2026-10-06; 2024 starts in June, which is why its n is
smaller.)

## 4. Direction

Gap >= 0.5%, 09:15 entry, hold to close:

| side | n | win rate | avg net | PF |
|---|---|---|---|---|
| LONG gap-down | 10,361 | 51.25% | +0.242% | 1.269 |
| SHORT gap-up | 21,038 | 56.17% | +0.097% | 1.104 |

Gap >= 1.0%: LONG PF 1.522, SHORT PF 1.062. Buying a gap-down and holding it into
the close is the only leg with a real margin; fading gap-ups is close to break-even
once you use 1%+ gaps.

## 5. Verdict

- **09:30 is the wrong time for this trade.** By the time the gap has filled, the
  move that paid is over: confirmed-fake-gap fades lose in every year and every
  exit tested (PF 0.84-0.94). Waiting for confirmation costs the whole edge.
- **09:15 works, but only as an intraday hold, and not any more.** Fading at the
  open and holding to the close was PF 1.16-1.27 over the full sample, but 2026 is
  PF 1.02 (>=0.5% gaps) and 1.07 (>=1% gaps). That is inside the noise of a 0.10%
  cost, so it is not a live edge today.
- **Scalping it is worse than holding.** Targets/stops of 0.3-0.5% lose after
  cost (PF 0.69-0.99); only a 1% target/stop survives, and in 2026 it is exactly
  break-even (PF 0.999). Small targets cannot pay a 0.10% round trip on a signal
  whose average gross move is ~0.25%.
- **Long side only.** Gap-downs are worth roughly 2.5x the per-trade edge of
  gap-ups, and the gap-up short is the leg that stopped working.

If this is ever traded: entry at the 09:15 open, LONG only on gap-downs of 1%+,
exit at the close (or 15:15), never wait for the fill to "confirm". Treat 2026's
PF 1.07 as the current expectation, not 1.5.

## 6. Reproduce

```
python scratch/fake_gap_study.py --symbols 300 --jobs 6 --gap 0.5 --out scratch/fake_gap_study.json
python scratch/fake_gap_study.py --symbols 300 --jobs 6 --gap 1.0 --out scratch/fake_gap_1pct.json
```

Runtime ~2-3 min each on this machine. The corpus is a 300-symbol sample of
`data/ohlcv_1m_full` (1,033 files); widen `--symbols` for the full universe.

## 7. Full-universe sweep (v2): every entry time, both sides, gap-size buckets

`scratch/fake_gap_study2.py` -> `scratch/fake_gap_study2.json`.
Full 1-minute corpus: **1,031 symbols, 89,247 gap days** (2024-06 -> 2026-10-06),
same filters and 0.10% round-trip cost.

### Entry time decides everything (all gaps >= 0.5%)

| entry | condition | exit | n | win | avg net | PF |
|---|---|---|---|---|---|---|
| 09:15 | none | close | 89,247 | 53.9% | +0.103% | 1.111 |
| 09:15 | none | 13:00 | 89,247 | 54.7% | +0.101% | 1.126 |
| 09:15 | none | 11:00 | 89,247 | 54.2% | +0.082% | 1.115 |
| 09:15 | none | 1% t/s | 89,247 | 57.2% | +0.050% | 1.110 |
| 09:30 | gap filled | close | 40,018 | 49.2% | -0.081% | 0.902 |
| 09:30 | gap filled | 1% t/s | 40,018 | 49.6% | -0.091% | 0.821 |
| 09:45 | gap filled | close | 43,452 | 48.8% | -0.096% | 0.880 |
| 09:45 | gap filled | 1% t/s | 43,452 | 49.2% | -0.095% | 0.810 |
| 10:00 | gap filled | close | 45,339 | 48.7% | -0.088% | 0.884 |
| 10:00 | gap filled | 1% t/s | 45,339 | 49.4% | -0.088% | 0.821 |

Momentum (trade *with* the gap when it has not filled) is also negative at every
entry: 09:30 close PF 0.903, 09:30 1% t/s 0.814, 10:00 close 0.869, 10:00 1% t/s
0.804. There is no "gap holds, ride it" edge in this data either.

### Gap size is what still pays in 2026

09:15 fade, hold to close, by gap size and year (net of 0.10%):

| gap | 2024 PF | 2025 PF | 2026 n | 2026 win | 2026 avg net | 2026 PF |
|---|---|---|---|---|---|---|
| 0.5 - 1% | 1.286 | 1.238 | 30,836 | 51.4% | -0.020% | 0.979 |
| 1 - 2% | 1.257 | 1.424 | 18,463 | 50.2% | -0.112% | 0.897 |
| **2 - 5%** | 1.393 | 1.677 | 8,263 | 54.1% | **+0.266%** | **1.244** |
| **5%+** | 0.755 | 2.305 | 1,177 | 59.8% | **+0.886%** | **1.679** |

The 13:00 exit is slightly steadier for the big buckets (2-5% PF 1.199, 5%+ 1.530
in 2026); the 11:00 exit was not split by gap size, and overall it is
indistinguishable from the close (PF 1.115 vs 1.111). The 0.5-1% and 1-2% gaps are now
break-even-to-losing; the whole remaining edge sits in gaps of 2% or more.

### Direction in 2026

09:15 fade, hold to close:

| side | 2025 PF | 2026 PF | 2026 avg net | 2026 n |
|---|---|---|---|---|
| LONG gap-downs | 1.420 | **1.081** | +0.078% | 21,998 |
| SHORT gap-ups | 1.343 | 0.970 | -0.031% | 36,741 |

Shorting gap-ups stopped working in 2026. Only buying gap-downs is left, and (per
the size table) only the bigger ones.

### Symbol concentration

1,027 symbols traded; the top 10 names are 17.2% of total net, so the result is not
one or two stocks. But the leaderboard is dominated by **ETFs** - MODEFENCE,
SETFGOLD, SETFNIF50, JUNIORBEES, MID150BEES, GOLDBETA, GOLDIETF, HDFCSML250 - and
the worst names are silver ETFs (HDFCSILVER, SILVERBEES). ETF gaps are partly NAV
premium/discount, which an equity gap fade does not have; treat those rows as a
different instrument, not evidence for stocks.

### What this changes

- v1's 300-symbol numbers hold on the full universe, just weaker: 09:15 fade PF
  1.11 (not 1.16), and 2026 is where it dies.
- **Do not wait for 09:30, 09:45 or 10:00.** Confirmed-fill fades lose at every
  later entry, on both sides, in every exit - the move is over by then.
- If anything is traded: gap-down only, gap >= 2%, enter at the 09:15 open, exit
  at the close or 13:00, expect PF ~1.2-1.7 on 2026's own numbers and accept that
  the sample is one regime (2026) plus a decaying 2024-25.
