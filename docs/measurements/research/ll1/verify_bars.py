#!/usr/bin/env python
"""
research/ll1/verify_bars.py — LL-1 DATA INTEGRITY (§28.4/§28.5).

Checks the 1m corpus once and writes research/ll1/verification.json:
  A. timestamp format + canonical IST minute grid (09:15..15:29, minutes 555..929)
  B. per symbol-session: first/last minute, missing interior and tail minutes
  C. OHLC/volume sanity
  D. panel per-session completeness (how many symbols have a full session) and
     panel-wide minute coverage (how many symbols trade each minute)
  E. 5m buildability: every minute lies on the canonical 5m-anchored grid, so a 5m
     series is a deterministic aggregation of the 1m bars (no invented bars).

READ-ONLY on the corpus.
"""
import collections
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
ONEMIN = os.path.join(ROOT, 'data', 'ohlcv_1m')
OUT = os.path.join(ROOT, 'research', 'll1', 'verification.json')

OPEN_MIN = 9 * 60 + 15      # 555
CLOSE_MIN = 15 * 60 + 29    # 929  (last 1m bar of the NSE session)
FULL_BARS = CLOSE_MIN - OPEN_MIN + 1   # 375
OPEN_TOL_MIN = 9 * 60 + 20  # accept first bar up to 09:20
TAIL_TOL_MIN = 15 * 60 + 25 # accept last bar from 15:25


def hm(s):
    h, m = s.split(':')
    return int(h) * 60 + int(m)


def main():
    files = sorted(f for f in os.listdir(ONEMIN) if f.endswith('.json'))
    problems = {}
    per_day = collections.defaultdict(lambda: {'sym_full': 0, 'sym_seen': 0, 'minute_cov': collections.Counter()})
    per_symbol = {}
    n = 0
    for fn in files:
        sym = fn[:-5]
        try:
            d = json.load(open(os.path.join(ONEMIN, fn), encoding='utf-8'))
        except Exception as e:
            problems[sym] = ['unreadable: %s' % e]
            continue
        n += 1
        by_day = collections.defaultdict(list)
        bad = []
        for c in d.get('candles') or []:
            try:
                day, hhmm = str(c[0]).split(' ')
                mn = hm(hhmm)
                o, h, l, cl, v = float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
            except Exception:
                bad.append('malformed candle %r' % (c[0] if c else None))
                continue
            if not (OPEN_MIN <= mn <= CLOSE_MIN):
                bad.append('outside grid: %s' % c[0])
            if l > min(o, cl) + 1e-6 or h < max(o, cl) - 1e-6:
                bad.append('OHLC envelope at %s' % c[0])
            if v < 0:
                bad.append('negative volume at %s' % c[0])
            by_day[day].append(mn)
        spans = {}
        for day, mins in by_day.items():
            mins = sorted(mins)
            if len(set(mins)) != len(mins):
                bad.append('duplicate minute on %s' % day)
            interior = [b - a for a, b in zip(mins, mins[1:]) if b - a > 1]
            missing = max(0, FULL_BARS - len(mins))
            spans[day] = (mins[0], mins[-1], missing, len(interior))
            per_day[day]['sym_seen'] += 1
            if mins[0] <= OPEN_TOL_MIN and mins[-1] >= TAIL_TOL_MIN and missing == 0:
                per_day[day]['sym_full'] += 1
            for mn in set(mins):
                per_day[day]['minute_cov'][mn] += 1
        if bad:
            problems[sym] = bad[:8]
        per_symbol[sym] = spans

    days = sorted(per_day)
    session_quality = {}
    for day in days:
        cov = per_day[day]['minute_cov']
        midpoint = OPEN_MIN + (CLOSE_MIN - OPEN_MIN) // 2
        session_quality[day] = {
            'symbols_seen': per_day[day]['sym_seen'],
            'symbols_full_session': per_day[day]['sym_full'],
            'symbols_at_0930': cov.get(9 * 60 + 30, 0),
            'symbols_at_midday': cov.get(midpoint, 0),
            'symbols_at_1500': cov.get(15 * 60, 0),
            'median_minute_coverage': sorted(cov.values())[len(cov) // 2] if cov else 0,
        }

    # 5m buildability: every minute must lie inside the canonical grid so the 5m series
    # is a pure deterministic aggregation of the 1m bars (bins anchored at 09:15).
    off_grid = sum(1 for day in days for mn in per_day[day]['minute_cov']
                   if (mn - OPEN_MIN) < 0 or (mn - OPEN_MIN) >= FULL_BARS)

    worst = sorted(session_quality.items(),
                   key=lambda kv: (kv[1]['symbols_full_session'] / max(1, kv[1]['symbols_seen'])))
    result = {
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'files_scanned': n,
        'symbols_with_problems': len(problems),
        'problem_samples': dict(list(problems.items())[:12]),
        'canonical_grid': {'open': '09:15', 'close': '15:29', 'bars': FULL_BARS},
        'minutes_outside_canonical_grid': off_grid,
        'session_span_first_day': days[0] if days else None,
        'session_span_last_day': days[-1] if days else None,
        'sessions_seen': len(days),
        'session_quality': session_quality,
        'worst_10_sessions_by_full_symbol_fraction': [
            {'day': d, **q, 'full_fraction': round(q['symbols_full_session'] / max(1, q['symbols_seen']), 4)}
            for d, q in worst[:10]
        ],
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(result, fh, indent=1)

    print('=== LL-1 BAR VERIFICATION ===')
    print('files scanned        :', n)
    print('symbols with problems:', len(problems))
    print('sessions seen        :', len(days), days[0] if days else '-', '->', days[-1] if days else '-')
    print('minutes off-grid     :', off_grid)
    print()
    print('worst 10 sessions (full-session symbol fraction):')
    for row in result['worst_10_sessions_by_full_symbol_fraction']:
        print('  %s  seen=%4d full=%4d  at0930=%4d  at1500=%4d  frac=%.3f'
              % (row['day'], row['symbols_seen'], row['symbols_full_session'],
                 row['symbols_at_0930'], row['symbols_at_1500'], row['full_fraction']))
    if problems:
        print('\nproblem samples:')
        for s, p in list(problems.items())[:6]:
            print('  ', s, p[:2])
    print('\nwrote', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
