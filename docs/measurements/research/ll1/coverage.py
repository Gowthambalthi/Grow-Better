#!/usr/bin/env python
"""
research/ll1/coverage.py — LL-1 DATA COVERAGE + PIT-ELIGIBILITY INVENTORY (§28.1/§28.3).

Streams data/ohlcv_1m once and reports, per calendar month and per session:
  * sessions present, bars/session, symbols/session (union + median)
  * dense sessions (>= DENSE_MIN_BARS total rows)
  * PIT-eligible broad universe at several trailing-liquidity floors
    (a symbol is eligible on session d only from PRIOR sessions' data — no look-ahead)

Writes research/ll1/coverage.json and prints a compact table.

READ-ONLY on the corpus. Re-run after any backfill; the report is the evidence used to
decide whether the LL-1 learning panel is adequate (target: >=6 months broad, >=800
PIT-eligible normal NSE cash-equity symbols/session where data permits).
"""
import collections
import json
import os
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
ONEMIN = os.path.join(ROOT, 'data', 'ohlcv_1m')
OUT = os.path.join(ROOT, 'research', 'll1', 'coverage.json')

DENSE_MIN_ROWS = 10000        # matches pit_universe.DENSE_MIN_ROWS (panel-wide rows)
MIN_BARS_SESSION = 200        # a symbol must have this many 1m bars to be "present"
LOOKBACK = 20
MIN_PRIOR = 5
TURNOVER_FLOORS_CR = (1.0, 5.0, 10.0, 25.0)
ALLOWED_START = '09:15'
ALLOWED_END = '15:30'


def scan():
    """-> per_sym[sym][day] = (bars, turnover_inr), rows_by_day[day] = bars total."""
    per_sym = {}
    rows_by_day = collections.Counter()
    n = 0
    for fn in sorted(os.listdir(ONEMIN)):
        if not fn.endswith('.json'):
            continue
        sym = fn[:-5]
        try:
            d = json.load(open(os.path.join(ONEMIN, fn), encoding='utf-8'))
        except Exception:
            continue
        n += 1
        agg = {}
        for c in d.get('candles') or []:
            try:
                ts, o, h, l, cl, v = c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
            except Exception:
                continue
            day = ts.split(' ')[0]
            a = agg.get(day)
            if a is None:
                agg[day] = [1, cl * v]
            else:
                a[0] += 1
                a[1] += cl * v
        for day, (b, to) in agg.items():
            per_sym.setdefault(sym, {})[day] = (b, to)
            rows_by_day[day] += b
    return per_sym, rows_by_day, n


def compute():
    per_sym, rows_by_day, nsym_files = scan()
    days = sorted(rows_by_day)
    dense = [d for d in days if rows_by_day[d] >= DENSE_MIN_ROWS]

    present = collections.defaultdict(set)     # day -> symbols with >= MIN_BARS_SESSION bars
    for sym, dd in per_sym.items():
        for day, (b, _) in dd.items():
            if b >= MIN_BARS_SESSION:
                present[day].add(sym)

    # PIT trailing mean turnover per symbol-day, then eligibility at each floor
    elig = {f: collections.defaultdict(set) for f in TURNOVER_FLOORS_CR}
    for sym, dd in per_sym.items():
        sdays = sorted(dd)
        for i, day in enumerate(sdays):
            prior = sdays[max(0, i - LOOKBACK):i]
            if len(prior) < MIN_PRIOR:
                continue
            mean_to_cr = sum(dd[p][1] for p in prior) / len(prior) / 1e7
            for f in TURNOVER_FLOORS_CR:
                if mean_to_cr >= f:
                    elig[f][day].add(sym)

    per_session = {}
    for d in days:
        per_session[d] = {
            'rows': rows_by_day[d],
            'symbols_present': len(present[d]),
            'eligible': {str(f): len(elig[f].get(d, ())) for f in TURNOVER_FLOORS_CR},
        }

    months = collections.defaultdict(list)
    for d in days:
        months[d[:7]].append(d)

    by_month = {}
    for m, ds in sorted(months.items()):
        pres = sorted(len(present[d]) for d in ds)
        row = {
            'sessions': len(ds),
            'first': ds[0], 'last': ds[-1],
            'dense_sessions': sum(1 for d in ds if d in set(dense)),
            'symbols_present_min': pres[0], 'symbols_present_median': pres[len(pres) // 2],
            'symbols_present_max': pres[-1],
            'union_symbols_month': len(set().union(*[present[d] for d in ds])),
        }
        for f in TURNOVER_FLOORS_CR:
            vals = sorted(len(elig[f].get(d, ())) for d in ds)
            row['eligible_ge_%gcr_median' % f] = vals[len(vals) // 2]
        by_month[m] = row

    return {
        'generated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'corpus_files': nsym_files,
        'params': {'dense_min_rows': DENSE_MIN_ROWS, 'min_bars_session': MIN_BARS_SESSION,
                   'lookback': LOOKBACK, 'min_prior': MIN_PRIOR,
                   'turnover_floors_cr': list(TURNOVER_FLOORS_CR)},
        'totals': {
            'sessions': len(days),
            'first': days[0] if days else None,
            'last': days[-1] if days else None,
            'dense_sessions': len(dense),
        },
        'by_month': by_month,
        'per_session': per_session,
    }


def main():
    r = compute()
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as fh:
        json.dump(r, fh, indent=1)

    print('=== LL-1 COVERAGE (1m corpus) ===')
    print('files=%d  sessions=%d  %s -> %s  dense=%d'
          % (r['corpus_files'], r['totals']['sessions'], r['totals']['first'],
             r['totals']['last'], r['totals']['dense_sessions']))
    print()
    hdr = ('month   sess dense  sym_present(med/min/max)  union')
    for f in TURNOVER_FLOORS_CR:
        hdr += '  e>=%gcr' % f
    print(hdr)
    for m, row in r['by_month'].items():
        line = ('%-7s %4d %5d  %7d /%6d /%6d  %6d'
                % (m, row['sessions'], row['dense_sessions'],
                   row['symbols_present_median'], row['symbols_present_min'],
                   row['symbols_present_max'], row['union_symbols_month']))
        for f in TURNOVER_FLOORS_CR:
            line += '  %7d' % row['eligible_ge_%gcr_median' % f]
        print(line)
    print('\nwrote', OUT)
    return 0


if __name__ == '__main__':
    sys.exit(main())
