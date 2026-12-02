# OF05b — Autonomous ML/DL Edge Search (DENSE-PANEL SPLIT) — FROZEN

**Supersedes `of05-1.0`. Version `of05b-1.0`.**
Frozen parameters: [spec.json](spec.json) · sha256 in [spec.sha256](spec.sha256)
(`9c7e38f7436ea6e045a296d58ab513c41d2ab0e06e248705ae1289e609ded8b7`).

**Why this exists.** OF05's frozen split (the last 20% of 145 sessions = 29 sessions) was
**degenerate** on this corpus: row density is 99.4% concentrated in 22 dense September sessions, so
the holdout swallowed all of them and left only **27,913 search rows**. The OF05b change is **only**
the data split — every other frozen parameter (horizons, costs, tasks, model families, hyperparameter
ranges, 300-trial budget, early-stop rule, gates) is **identical** to OF05 and was frozen before any
OF05b data was loaded.

## Split (the only change)
- Basis: the **dense panel** = sessions with > 10,000 rows — **22 sessions**, `2026-08-31`…`2026-09-30`.
- Holdout: chronological **last 20% of dense sessions = 5** — `2026-09-24`…`2026-09-30`.
- Search: chronological first **17** — `2026-08-31`…`2026-09-23`.
- Materialised sizes: **search 4,006,903 rows · holdout 1,223,945 rows** (≈77/23).
- The sparse 123 early sessions (~200 rows/day, ~1–2 symbols) are **excluded entirely** — they are
  not a cross-sectional panel and their inclusion is what broke the OF05 split.
- Session list: [holdout/session_ids.json](holdout/session_ids.json).

Everything else is per [../of05/SPEC.md](../of05/SPEC.md): target = net return in bps after full cost
entering at the next tradable price and exiting at horizon H; horizons intraday {5,15,30} m and scalp
{10,30,60} s (scalp diagnostic only); cost primary 7 bp, sensitivity 3/10 bp; both direction
classification and net-return regression; magnitude-only rejected; fixed causal feature library; nested
purged walk-forward; 300-trial global budget with append-only registry and the 100-trial early-stop;
gates 1–7; one finalist by OOF only; holdout opened once.

## Run
`python research/of05b/run_of05b.py all` →
[leakage.log](leakage.log) · [baselines.log](baselines.log) · [search.log](search.log) ·
registry at [registry.jsonl](registry.jsonl) · result in [REPORT.md](REPORT.md).
