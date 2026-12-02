# OF05 — Locked Holdout Manifest

**Locked before any modeling.** The holdout is the chronological **last 20% of intraday sessions**:
**29 of 145** sessions, `2026-08-20` … `2026-09-30`.

- Session list: [session_ids.json](session_ids.json) (`all_sessions`, `search_sessions`,
  `holdout_sessions`).
- Search sessions (never touching holdout): **116**, `2026-02-27` … `2026-08-19`.
- Holdout sessions: **29**, `2026-08-20` … `2026-09-30`.

## Isolation mechanism
1. **Directory separation.** Holdout rows are materialised only under
   `research/of05/holdout/data/` (created at dataset-build time). Training/search code loads only
   from `research/of05/data/`.
2. **Loader guard.** The dataset loader refuses any path under `holdout/` unless it is invoked with
   the explicit one-shot flag `--open-holdout` (used exactly once by the final evaluation).
3. **Hash manifest.** The materialised holdout feature/label arrays are hashed (sha256) into
   `holdout/data.sha256` at build time; any later change is detectable.
4. **Access log.** Every read of the holdout directory is appended to [access.log](access.log) with a
   timestamp and the caller tag. It starts empty; the first line must be the single final evaluation.
5. **OS-level ACL:** *not applied* on this Windows checkout (toggling read-denial per process is not
   reliable here). This is a stated deviation: isolation is enforced by code + directory + hash +
   access log, not by the filesystem ACL the spec mentions. Recorded as a limitation.

## Rule
Opened **exactly once**, by the final evaluation only. No retraining, no parameter or feature changes,
no second run.
