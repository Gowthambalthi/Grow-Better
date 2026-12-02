# docs/measurements — frozen provenance for the numbers in the code

**Created 2026-10-27**, when eight scratch directories were cleared out of the repo root:
`scratch/`, `research/`, `handoff/`, `reports/`, `review_package/`, `temp/`, `python_app/`,
`experiments/` — 2,693 files.

Those directories were research sandboxes, but they were not disposable: the engines, the
tests and the docs cite specific files in them as **the measurement behind a shipped
parameter**. "Cutoff 11:30 measured −0.331R against 12:30's −0.423R" is not an opinion, it is
a number that came out of a script, and if the script disappears the number becomes folklore.
So every file that is cited anywhere in this repo was copied **here, byte-for-byte, before
anything was deleted**. Nothing in this directory has been reformatted, renamed or edited.

Integrity: the copies are byte-identical to the deleted originals, which is why the hash pins
recorded in the docs still verify. The strongest check available is
`c4037412deff0b14` — the sha256 prefix the research reports pin to
`research/candidateGate.js`: that file survived the cleanup, moved to
`strategy-core/candidateGate.js`, and still hashes to exactly that value.

## Layout — the original paths, mirrored

| archived path | was |
|---|---|
| `docs/measurements/scratch/X` | `scratch/X` |
| `docs/measurements/research/X` | `research/X` |
| `docs/measurements/reports/X` | `reports/X` |
| `docs/measurements/python_app/X` | `python_app/X` |

180 files: 102 from `scratch/`, 73 from `research/`, 2 from `reports/`, 3 from `python_app/`.

The **complete list of what was deleted** (including everything not preserved here) is in
[DELETED-MANIFEST.txt](DELETED-MANIFEST.txt) — path and size, 2,693 rows.

## Path mapping, applied repo-wide

Every citation in code, tests and docs was rewritten, so a reader following one lands here
instead of on a 404. 112 files carried at least one citation.

| cited as (before) | resolves to (now) |
|---|---|
| `scratch/X` | `docs/measurements/scratch/X` |
| `research/X` | `docs/measurements/research/X` |
| `reports/X`, `python_app/X` | `docs/measurements/{reports,python_app}/X` |

Inside `docs/*.md`, markdown link destinations are relative (`measurements/scratch/X`).

The archived scripts keep the **old** `scratch/...` paths in their own headers and internal
cross-references — they are a frozen snapshot, not a live tool tree.

**Archived scripts do not run in place.** A script's `require('../strategy-core/...')` resolves
relative to the file's own directory, so from here it would point one level too deep. To re-run
one, restore it to the path it was written for and run it from the repo root:

```
mkdir -p scratch && cp docs/measurements/scratch/gb_live_dryrun.js scratch/
node scratch/gb_live_dryrun.js --symbols=40
```

That is also why the three test-imported modules above were moved to real homes instead of
being archived: a test can point at a new path, but nothing can fix a script's own relative
require from inside the archive.

## Three modules were moved, not archived — tests import them

A test cannot import a frozen snapshot, so these went to real homes and their tests were
updated. Their **contents are unchanged**:

| was | now | imported by |
|---|---|---|
| `scratch/targetCalculator.js` | `strategy-core/targetCalculator.js` | `test/targetCalculator.test.js` |
| `scratch/trade_simulator.js` | `backtest/tradeSimulator.js` | `test/tradeSimulator.test.js` |
| `research/candidateGate.js` | `strategy-core/candidateGate.js` | `test/candidateGate.test.js` |

`strategy-core/candidateGate.js` is the one file in this whole operation that is hash-pinned
in the docs, and the pin still matches (see above).

## Runtime output paths that had to move with them

Three code paths *wrote into* `scratch/`, so deleting the directory would have broken them.
They now write to `data/backtests/`, which is not part of the record:

- `backtest/runAll.js` — module replays and windowed runs. The canonical
  `data/terminal/backtest_results.json` is still never touched by a windowed run; `windowGate.test.js`
  pins that, and now pins the new destination too.
- `scripts/backtestGrowScalping.js` — default `--out` is
  `data/backtests/grow_scalping_backtest_results.json`.
- `test/windowGate.test.js` — follows both, and reads its authorization manifest from
  `docs/measurements/research/framework/manifests/learning_1m.json`.

## Which live code cites which study

These are the files a maintainer is most likely to go looking for, because the parameter they
justify is shipping right now.

| live file | studies it cites |
|---|---|
| `strategies/orderflow/liveMinuteEngine.js` | `scratch/keyidea_deep.js`, `scratch/keyidea_be_cost.js`, `scratch/be_lock_study.js`, `scratch/measure_struct_stop.js`, `scratch/measure_fvg_structural.js`, `scratch/fvg_parity_check.js`, `scratch/gb03_live_vs_forming_2026-10-19.js`, `scratch/momentum_gate_study_2026-10-16.md`, `scratch/engine_long_gate_reachability_2026-10-16.md`, `scratch/PREREGISTERED_MOMENTUM_GATE_STUDY.md`, `scratch/PREREGISTERED_ENGINE_LONG_REACHABILITY.md`, `scratch/STRUCT_STOP_AB_2026-10-14.md`, `research/fvg/FVG_DEEP_RESEARCH.md`, `experiments/EXP001.md` |
| `strategies/keyidea/index.js` | `scratch/keyidea_optimize.js`, `scratch/keyidea_planner_probe.js` |
| `strategies/fvg/index.js` | `scratch/gb01_gates.js`, `scratch/gb01_funnel.js`, `scratch/gb01_cost_ladder.js`, `scratch/gb01_mtf_sweep.js`, `scratch/gb01_down_after_up_study.js`, `scratch/gb_fvg_age_ab.js` |
| `strategy-core/engines.js` | `scratch/of03_cutoff_1130_vs_1230.js` |
| `strategy-core/audit.js` | `scratch/time_buckets_2026-10-16.md` |
| `backtest/runAll.js` | `scratch/time_buckets_2026-10-16.md`, `research/framework/authorize.py` |
| `backtest/follow.js` | `scratch/time_buckets_deep.js`, `scratch/time_buckets_2026-10-16.md` |
| `common/news/newsSignals.js` | `scratch/lean_walkforward.js`, `scratch/global_india_study.js` |
| `common/news/leanVerified.js` | `scratch/lean_walkforward.js` |
| `common/news/newsReaction.js` | `scratch/news_reaction_study.js` |
| `common/news/flashNews.js` | `scratch/flash_study.js` |
| `common/news/filingExclusion.js` | `scratch/news_gapdown_oos.js`, `scratch/gapdown_exclusion_backtest.js` |
| `common/scheduler/cronJobs.js` | `scratch/news_lean_backtest.js`, `scratch/lean_walkforward.js` |
| `common/notifications/telegramService.js` | `scratch/measure_struct_stop.js` |
| `Server.js` | `scratch/flash_study.js`, `scratch/gapdown_exclusion_backtest.js`, `scratch/news_tag_audit.js`, `scratch/strategy_showdown.js`, `scratch/study_10day.js` |

## What is *not* here — and one mistake worth reading

**The scan that chose this archive matched `scratch/X`-style text.** Three runtime paths are built
out of `path.join(…, 'scratch', 'x.json')` segments instead, so they never matched — and their files
were deleted without being copied:

| file deleted | consequence | recoverable? |
|---|---|---|
| `scratch/corrected_367_universe.json` (69 KB) | GB01's 367-name liquid NSE universe. `strategies/fvg/sweepFvgLive.js` now prints an explicit warning on every engine creation and reports `universeSize = null`, so the profile scans whatever the feed pushes (~500 names) instead of the 367 it was measured on. | **Not from this checkout** — untracked, no copy in `.freebuff/` backups, and no data artifact contains the list. Restore it from a backup at `scratch/corrected_367_universe.json`, or pass `universe` explicitly. |
| `research/pybacktest/bars.py` | `backtest/flowlib.py`'s bar reader, so the python SPEC 8.26 suite (`backtest/s1..i3`) and the f1 flow tools cannot read bars any more. `flowlib` now names what is missing and what to restore instead of dying in a traceback. | **Not from this checkout** — same reason. |
| `research/market_context/logic3_symbols.json` | Symbol cache for `flowlib` and the two `gb18_*standalone*.py` scripts (those two fall back to globbing `data/ohlcv_1m_full`, so they still run). | **Regenerable** — restore `logic3_trend.py` from this archive to `research/market_context/` and run it once. |

Restore any of them to their **original path** and everything stops warning; no code change is
needed. The rest of the referenced paths all resolve, and the deletion manifest below records the
full set of files removed.

**Also absent:** 22 paths cited in docs/code that had already been deleted *before* this cleanup.
Each one is a `docs/measurements/…` reference with no file behind it — a pre-existing broken
reference, not a casualty of this one.
