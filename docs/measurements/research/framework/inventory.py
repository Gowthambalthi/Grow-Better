#!/usr/bin/env python
"""
research/framework/inventory.py — DATA INVENTORY FIRST (framework section 3, task A).

Scans BOTH historical stores once and writes research/framework/inventory.json:
  * data/ohlcv/      daily bars  (2,933 symbols, ~1 year)
  * data/ohlcv_1m/   1m bars     (1,028 symbols, backfilled 2023-12-04 -> today;
                                   per-session breadth is UNEVEN: ~700 names from
                                   2025-07-18, >=800 only from 2026-08-31)

Reports earliest/latest, complete/incomplete sessions, dense/sparse sessions,
symbol counts per session, coverage by month, and data-quality issues — the
evidence used to set the LEARNING/VALIDATION/FINAL boundaries in config.py.

The gate reads this file for session calendars, so re-run this only when new
data arrives (never to redefine boundaries: boundaries are frozen in config.py).
"""
import collections
import json
import os
import sys
from datetime import date, timedelta

from config import DAILY_DIR, ONEMIN_DIR, INVENTORY_PATH, PERIODS, SEALED, FRAMEWORK_DIR

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'shadow'))


def _missing_weekdays(dates):
    if not dates:
        return []
    d0, d1 = date(*map(int, dates[0].split('-'))), date(*map(int, dates[-1].split('-')))
    S = set(dates)
    out = []
    cur = d0
    while cur <= d1:
        if cur.weekday() < 5 and cur.isoformat() not in S:
            out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


def scan_daily():
    sessions = collections.Counter()
    total = 0
    spans = []
    for fn in sorted(os.listdir(DAILY_DIR)):
        if not fn.endswith('.json'):
            continue
        total += 1
        try:
            with open(os.path.join(DAILY_DIR, fn), encoding='utf-8') as fh:
                d = json.load(fh)
        except Exception:
            continue
        dates = set()
        for c in d.get('candles') or []:
            dates.add(c[0])
        for x in dates:
            sessions[x] += 1
        spans.append((d.get('from') or '?', d.get('to') or '?'))
    days = sorted(sessions)
    med = sorted(sessions.values())[len(sessions) // 2] if days else 0
    partial = [d for d in days if sessions[d] < 0.5 * med]
    return {
        'store': 'data/ohlcv (daily)',
        'symbols': total,
        'sessions': days,
        'earliest': days[0] if days else None,
        'latest': days[-1] if days else None,
        'per_session_symbols': {d: sessions[d] for d in days},
        'median_symbols_per_session': med,
        'partial_sessions_lt50pct_median': partial,
        'missing_weekdays': _missing_weekdays(days),
        'symbols_with_full_year_span': sum(
            1 for f, t in spans if f <= '2025-10-15' and t >= '2026-09-30'),
    }


def scan_onemin():
    import pit_universe as PU
    stats, rows_by_date, _ = PU._scan()
    days = sorted(rows_by_date)
    per_syms = collections.Counter()
    for sym, dd in stats.items():
        for d in dd:
            per_syms[d] += 1
    dense = [d for d in days if rows_by_date[d] >= PU.DENSE_MIN_ROWS]
    return {
        'store': 'data/ohlcv_1m (1m)',
        'symbols': len(stats),
        'sessions': days,
        'earliest': days[0] if days else None,
        'latest': days[-1] if days else None,
        'per_session_rows': {d: rows_by_date[d] for d in days},
        'per_session_symbols': {d: per_syms[d] for d in days},
        'dense_sessions': dense,
        'dense_min_rows': PU.DENSE_MIN_ROWS,
        'missing_weekdays': _missing_weekdays(days),
        'symbols_starting_before_2026_09': sorted(
            s for s, dd in stats.items() if min(dd) < '2026-09-01'),
    }


def main():
    print('scanning daily store…')
    daily = scan_daily()
    print('scanning 1m store…')
    onemin = scan_onemin()

    blocks = {}
    for stage, p in PERIODS.items():
        blocks[stage] = {
            'period': dict(p),
            'daily_sessions': sum(1 for d in daily['sessions'] if p['start'] <= d <= p['end']),
            'onemin_sessions': sum(1 for d in onemin['sessions'] if p['start'] <= d <= p['end']),
            'onemin_dense_sessions': sum(1 for d in onemin['dense_sessions']
                                         if p['start'] <= d <= p['end']),
        }

    # Breadth claims are MEASURED from this run's scan, never hard-coded — the store was
    # backfilled and any fixed number (e.g. "18 symbols/day") goes stale immediately.
    def _median(xs):
        if not xs:
            return 0
        xs = sorted(xs)
        return xs[len(xs) // 2]

    sym_by_day = onemin['per_session_symbols']
    learn_syms = [sym_by_day.get(d, 0) for d in onemin['sessions']
                  if PERIODS['learning']['start'] <= d <= PERIODS['learning']['end']]
    valid_syms = [sym_by_day.get(d, 0) for d in onemin['sessions']
                  if PERIODS['validation']['start'] <= d <= PERIODS['validation']['end']]
    final_syms = [sym_by_day.get(d, 0) for d in onemin['sessions']
                  if PERIODS['final']['start'] <= d <= PERIODS['final']['end']]
    pre_sep = [sym_by_day[d] for d in onemin['sessions'] if d < '2026-09-01']

    issues = [
        '1m breadth is UNEVEN, not full: per-session symbols — max before 2026-09-01 %d, '
        'LEARNING median %d, VALIDATION median %d, FINAL median %d (store has %d symbols, '
        'history back to %s). The store is deep but THIN outside FINAL; strategies developed '
        'on 1m must declare a universe that exists in their stage — do not assume full-breadth '
        '1m in LEARNING/VALIDATION.'
        % (max(pre_sep) if pre_sep else 0, _median(learn_syms), _median(valid_syms),
           _median(final_syms), onemin['symbols'], onemin['earliest']),
        'daily store ends 2026-10-01 and that session is partial (%d symbols vs median %d); '
        '2026-10-05 exists only in the 1m store.'
        % (daily['per_session_symbols'].get('2026-10-01', 0), daily['median_symbols_per_session']),
        'missing weekdays in both stores are NSE holidays (verified: 2025-10-02, 2026-01-26, '
        '2026-10-02 Gandhi Jayanti, etc.) — not data loss.',
        'Sealed segment %s..%s lives inside FINAL and must stay unreadable until a strategy '
        'freezes and passes validation.' % (SEALED['start'], SEALED['end']),
        'No historical bid/ask or aggressor data in either store (see '
        'research/ORDER_FLOW_DATA_AUDIT.md) — cost stays the estimated 7bp model.',
    ]

    inv = {
        'generated_at': __import__('time').strftime('%Y-%m-%dT%H:%M:%S%z'),
        'daily': daily,
        'onemin': onemin,
        'blocks': blocks,
        'sealed': dict(SEALED),
        'data_quality_issues': issues,
    }
    # calendars the gate consumes (plain sorted date lists)
    inv['daily_sessions'] = daily['sessions']
    inv['onemin_sessions'] = onemin['sessions']
    os.makedirs(FRAMEWORK_DIR, exist_ok=True)
    with open(INVENTORY_PATH, 'w', encoding='utf-8') as fh:
        json.dump(inv, fh, indent=1)

    print('\n=== DATA INVENTORY ===')
    print('daily : %s -> %s  sessions=%d  symbols=%d (median/session=%d)'
          % (daily['earliest'], daily['latest'], len(daily['sessions']),
             daily['symbols'], daily['median_symbols_per_session']))
    print('1m    : %s -> %s  dates=%d  dense=%d  symbols=%d'
          % (onemin['earliest'], onemin['latest'], len(onemin['sessions']),
             len(onemin['dense_sessions']), onemin['symbols']))
    print('\nblock            daily  1m  1m-dense')
    for s in ('learning', 'validation', 'final'):
        b = blocks[s]
        print('%-14s %5d  %3d  %8d   (%s .. %s)'
              % (s, b['daily_sessions'], b['onemin_sessions'],
                 b['onemin_dense_sessions'], b['period']['start'], b['period']['end']))
    print('\ndata-quality issues:')
    for i, msg in enumerate(issues, 1):
        print('  %d. %s' % (i, msg))
    print('\nwrote', INVENTORY_PATH)
    return 0


if __name__ == '__main__':
    sys.exit(main())
