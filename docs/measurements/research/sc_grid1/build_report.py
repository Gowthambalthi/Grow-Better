#!/usr/bin/env python
"""research/sc_grid1/build_report.py — generate SC_GRID1_REPORT.md from the run artifacts."""
import os, json
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
rows = [json.loads(l) for l in open(os.path.join(HERE, 'cell_registry.jsonl'))]
res = json.load(open(os.path.join(HERE, 'results.json')))
mx = json.load(open(os.path.join(HERE, 'maxT_null.json')))
short = json.load(open(os.path.join(HERE, 'shortlist.json')))
rng = json.load(open(os.path.join(HERE, 'session_returns.json')))


def g(r, k, d=0):
    return r.get(k, d)


def fmt(v, n=2):
    return '—' if v is None else ('%.*f' % (n, v))


best = [r for r in rows if r['cell'] == res['maxT']['observed_best_cell']][0]
testable = sorted([r for r in rows if r['status'] == 'TESTABLE'], key=lambda r: -g(r, 'net_mean_7bp', -999))
untestable = [r for r in rows if r['status'] == 'UNTESTABLE']

L = []
A = L.append
A('# SC GRID 1 — 100 PRE-REGISTERED CELLS')
A('## Directional opportunity discovery · development segment only\n')
A('**GRID VERDICT: GRID FAIL.**')
A('')
A('The best observed cell (E5|C3|T5, session t = 0.159) does **not** exceed the 95th percentile of')
A('the max-T null distribution (p95 = %.3f), and only 3 of 91 testable cells are net-positive at 7 bp,' % mx['p95_max_t'])
A('all of them statistically indistinguishable from the corrected null. **No shortlist.** The locked 5')
A('sessions were not opened. Per the pre-registration, Grid 1 is closed.\n')
A('Prerequisite satisfied: DATA / CALCULATION INTEGRITY AUDIT 1 = **A (verified)** before execution.\n')
A('---\n')
A('## 1. Grid and method (frozen)')
A('- **5 events x 4 contexts x 5 time windows = 100 cells.** Both directions aggregated per cell.')
A('- **Universe:** existing PIT screen (trailing-5-session turnover >= Rs 25 Cr, price >= Rs 100,')
A('  >=16/20 nonzero-volume 1m bars; ETF/index/SME/T2T excluded).')
A('- **Events:** E1 breakout continuation; E2 extreme fade; E3 impulse pullback (ROC3 >= ±0.40%, 1-3 bar')
A('  pullback <= 40%, break of pullback extreme); E4 volume-climax reversal (3-bar vol >= 2.5x prior-20')
A('  median & ROC3 >= ±0.50%, close against); E5 VWAP cross (close crosses session VWAP after being')
A('  >= 0.30% on the opposite side within prior 10 bars).')
A('- **Contexts:** C1 none; C2 top-quintile causal 1m ATR (threshold from PRIOR sessions only);')
A('  C3 3-bar volume >= 2.0x prior-20 median; C4 stock-vs-NIFTY 5-bar ROC same sign as the trade and')
A('  |diff| >= 0.30pp.')
A('- **Windows:** T1 09:35-10:00, T2 10:00-11:00, T3 11:00-13:00, T4 13:00-14:15, T5 14:15-14:45.')
A('- **Entry = next 1m open. Exit = close of the 10th 1m bar after entry.** No stop, no target.')
A('- **Cost 7 bp primary; 3 and 10 bp sensitivity; subtracted exactly once.**')
A('- **Causality:** all features known at the completed signal bar; no cross-session state.')
A('- **Eligible symbol-minutes:** %d. Testable cells: %d; untestable: %d (kept, not deleted).'
  % (res['eligible_symbol_minutes'], res['testable_cells'], res['untestable_cells']))
A('')
A('## 2. Full 100-cell table')
A('')
A('Sorted by net expectancy at 7 bp. UNTESTABLE = <150 trades or <10 sessions (flagged, not removed).')
A('')
A('| cell | status | trades | sess | syms | gross bp | net3 | **net7** | net10 | win% | posSess% | adj p |')
A('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
for r in sorted(rows, key=lambda r: -g(r, 'net_mean_7bp', -999)):
    A('| %s | %s | %d | %d | %d | %s | %s | **%s** | %s | %s | %s | %s |' % (
        r['cell'], 'TEST' if r['status'] == 'TESTABLE' else 'UNTE', g(r, 'trades'), g(r, 'sessions'),
        g(r, 'symbols'), fmt(g(r, 'gross_mean_bp')), fmt(g(r, 'net_mean_3bp')), fmt(g(r, 'net_mean_7bp')),
        fmt(g(r, 'net_mean_10bp')), fmt(g(r, 'win_rate') * 100, 1) if r['status'] == 'TESTABLE' else '—',
        fmt(g(r, 'positive_session_pct') * 100, 1) if r['status'] == 'TESTABLE' else '—',
        fmt(g(r, 'adjusted_p'), 3) if r['status'] == 'TESTABLE' else '—'))
A('')
A('**Untestable cells (%d):** %s.' % (len(untestable), ', '.join('%s (%d/%d)' % (r['cell'], r['trades'], r['sessions']) for r in untestable)))
A('All 9 are E2/E4 x C4 combinations where the relative-strength context is too rare to reach the power floor.')
A('')
A('## 3. Best cell (E5|C3|T5)')
A('')
A('| Metric | Value |')
A('|---|---:|')
for label, key, n in [('Trades', 'trades', 0), ('Sessions', 'sessions', 0), ('Symbols', 'symbols', 0),
                      ('Gross mean return', 'gross_mean_bp', 2), ('Gross median return', 'gross_median_bp', 2),
                      ('Net mean @3 bp', 'net_mean_3bp', 2), ('Net mean @7 bp', 'net_mean_7bp', 2),
                      ('Net mean @10 bp', 'net_mean_10bp', 2), ('Win rate %', 'win_rate', 4),
                      ('Positive-session %', 'positive_session_pct', 4),
                      ('Max drawdown (bp)', 'max_drawdown_bp', 1),
                      ('Top-10 gross contribution', 'top10_gross_share', 3),
                      ('Top-symbol net contribution', 'top_symbol_net_share', 3),
                      ('Long / Short trades', 'long_trades', 0), ('Short trades', 'short_trades', 0),
                      ('Long net7 / Short net7', 'long_net7', 2), ('Short net7', 'short_net7', 2),
                      ('NIFTY beta', 'nifty_beta', 3), ('Beta-residual expectancy', 'nifty_resid_exp_bp', 2),
                      ('Matched-random net7', 'matched_random_net7', 2),
                      ('Matched-random differential', 'matched_random_diff_bp', 2),
                      ('Mean trailing 10-bar sigma (bp)', 'mean_sigma10_bp', 2),
                      ('Mean gross / sigma', 'mean_gross_in_sigma', 3),
                      ('Session-level t', 'session_t', 3), ('Max-T adjusted p', 'adjusted_p', 3)]:
    v = g(best, key)
    if key == 'win_rate':
        A('| %s | %.1f%% |' % (label, v * 100))
    elif key == 'positive_session_pct':
        A('| %s | %.1f%% |' % (label, v * 100))
    else:
        A('| %s | %s |' % (label, fmt(v, n)))
A('')
A('The best cell is **gross +11.11 bp / net +4.11 bp at 7 bp**, but it is a **concentration artifact**:')
A('gross median is **-0.55 bp**, win rate 39.5%, **top-10 trades contribute 94% of gross profit**, the top')
A('symbol is 16.8% of net, and its **session-level t is only 0.159** (adjusted p = 1.0). It is reported as')
A('selected-by-rank only and is not shortlisted.')
A('')
A('Only three testable cells are net-positive at 7 bp: **%s**. Only E5|C3|T5 is also net-positive at 10 bp.'
  % ', '.join(res['economically_positive_testable']))
A('None survives the max-T family correction.')
A('')
A('## 4. Max-T null distribution')
A('')
A('B = %d bootstrap replications; per replication the SAME session resample and the SAME +-1 sign flip' % mx['B'])
A('are applied to every cell (cross-cell dependence preserved); each cell recentred under the null first.')
A('')
A('| Statistic | Value |')
A('|---|---:|')
A('| Observed best session t | %.3f (%s) |' % (mx['observed_t'].get(res['maxT']['observed_best_cell'], 0), res['maxT']['observed_best_cell']))
A('| Null max-t mean | %.3f |' % res['maxT']['null_mean'])
A('| Null max-t p50 | %.3f |' % res['maxT']['null_p50'])
A('| Null max-t p90 | %.3f |' % res['maxT']['null_p90'])
A('| **Null max-t p95 (family-wise threshold)** | **%.3f** |' % res['maxT']['p95_max_t'])
A('| Null max-t p99 | %.3f |' % res['maxT']['null_p99'])
A('')
A('The best observed t (0.159) is far below the null max-t median (2.336), i.e. it is indistinguishable from')
A('noise once the whole 100-cell search is accounted for. **No cell meets adjusted p < 0.10.**')
A('')
A('## 5. Event / context / window breakdown (testable cells, trade-weighted net7)')
A('')
for dim, idx, label in [('event', 0, 'Event'), ('context', 1, 'Context'), ('window', 2, 'Window')]:
    A('| %s | cells | trades | weighted net7 (bp) | net-positive cells |' % label)
    A('|---|---:|---:|---:|---:|')
    agg = defaultdict(lambda: [0, 0.0]); pos = defaultdict(int); tot = defaultdict(int)
    for r in testable:
        k = r['cell'].split('|')[idx]; n = r['trades']; s = r['net_mean_7bp']
        agg[k][0] += n; agg[k][1] += n * s; tot[k] += 1
        if s > 0:
            pos[k] += 1
    for k in sorted(agg):
        A('| %s | %d | %d | %.2f | %d |' % (k, tot[k], agg[k][0], agg[k][1] / agg[k][0], pos[k]))
    A('')
A('Every event, every context and every window is **negative** in trade-weighted net expectancy')
A('(-6.3 to -8.6 bp). The 3 positive cells are isolated and do not cluster into any family.')
A('')
A('## 6. Grid-level verdict')
A('')
A('**GRID FAIL.**')
A('')
A('- The best observed cell does **not** beat the 95th-percentile null maximum statistic (0.159 < %.3f).' % res['maxT']['p95_max_t'])
A('- No testable cell is economically meaningful after cost: only 3 of 91 are net-positive at 7 bp, only')
A('  one at 10 bp, and all are concentration-driven and statistically null.')
A('- Therefore no cell qualifies for the shortlist (max-T adjusted p < 0.10 is required; none is).')
A('')
A('## 7. Shortlist')
A('')
A('**Empty.** No cell satisfies adjusted p < 0.10 plus the economic/robustness conditions. The locked 5')
A('sessions remain sealed; they are reserved for a future explicit validation step and were not opened.')
A('')
A('## 8. Integrity audit')
A('')
A('- 100 cells registered before execution; **%d testable, %d untestable** (untestable kept, not deleted).' % (res['testable_cells'], res['untestable_cells']))
A('- No thresholds, exits, windows or combinations changed after the run; no unregistered cells added.')
A('- Every feature is causal at the completed signal bar; entry is the next 1m open; exit is the close of')
A('  the 10th 1m bar after entry, identical across all cells.')
A('- Cost (7 bp primary, 3/10 sensitivity) subtracted exactly once.')
A('- Session-level aggregation used for inference; overlapping minutes are not treated as independent.')
A('- **Locked-segment access confirmation: the locked sessions (%s) were NOT read.**' % ', '.join(res['locked_not_read']))
A('- Deterministic: fixed RNG seed for the matched-random control and the max-T bootstrap.')
A('')
A('## 9. Final rule')
A('')
A('The grid answers its question **NO**: no pre-registered combination of these broad directional')
A('mechanisms contains a repeatable 10-minute directional edge large enough to beat realistic costs.')
A('Per the standing instruction, **Grid 1 is closed. No Grid 2 on the same historical development data.**')
A('Any continuation must move to a fundamentally different axis (longer holding period, event-driven')
A('data, or a lower-friction instrument).')

open(os.path.join(HERE, 'SC_GRID1_REPORT.md'), 'w', encoding='utf-8').write('\n'.join(L) + '\n')
print('wrote SC_GRID1_REPORT.md (%d lines)' % len(L))
