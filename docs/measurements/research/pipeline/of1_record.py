#!/usr/bin/env python
"""
research/pipeline/of1_record.py — record the FROZEN OF-1 detector for ONE session.

Used by daily.py (fresh shadow sessions) and by the calibration runner
(research/shadow/of1_calibration.py) on the four historical tapes.

WHAT IT ENFORCES (OF1_SHADOW_SPEC sections 1/4 and the calibration instruction):

* TAPE COMPLETENESS GUARD — a session is ELIGIBLE-OF1 only if its tick tape
  exists, starts by 09:20 (09:15 + 5 min startup grace), still streams at
  15:00, has no stream gap > 5 minutes, and contains >= 150 PIT-eligible
  symbols. Otherwise the session is INELIGIBLE-OF1 with a reason; it can never
  increment the OF1 X/40 counter.

* PROXY-DELTA CONSISTENCY — any bid/ask fields that future quote capture adds
  to the tape are STRIPPED before the detector sees rows, so OF-1 computes the
  same proxy delta (tick-rule + book-counter) on historical AND forward
  sessions. Bid/ask prices stay in the tape for the separate strict-classifier
  evaluation; they never enter OF-1's logic.

* The detector is the frozen engine (research/shadow/of1_frozen.py), imported
  read-only. This module changes no threshold, window, exit or universe rule.
"""
import json
import os
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'shadow'))

import of1_frozen as OF1  # noqa: E402  (frozen engine — read-only import)

TAPE_DIR = os.path.join(ROOT, 'data', 'orderflow')
SIGNALS_JOURNAL = os.path.join(HERE, 'of1_signals.jsonl')

DAY_MS = 86400000
IST_OFFSET_MS = 330 * 60000
FIRST_TICK_DEADLINE_MS = (9 * 60 + 20) * 60000   # 09:20 IST (09:15 + 5 min grace)
LAST_TICK_REQUIRED_MS = 15 * 60 * 60000          # still streaming at 15:00 IST
MAX_STREAM_GAP_MS = 5 * 60000                    # no capture stall > 5 min
MIN_ELIGIBLE_SYMBOLS = 150                       # >= 150 PIT-eligible symbols seen


def _ist_ms(t):
    return (t + IST_OFFSET_MS) % DAY_MS


def tape_path(day):
    return os.path.join(TAPE_DIR, 'ticks-%s.jsonl' % day)


def tape_guard(day, eligible_syms, tape_dir=None):
    """Fast string-scan of the tape (no JSON parsing).

    eligible_syms: iterable of PIT-eligible symbols for this session.
    Returns {eligible, reason, rows, first_ist, last_ist, max_gap_min,
             tape_symbols, eligible_seen}.
    """
    path = tape_path(day) if tape_dir is None else os.path.join(tape_dir, 'ticks-%s.jsonl' % day)
    elig = set(eligible_syms)
    out = {'eligible': False, 'reason': None, 'rows': 0, 'first_ist': None,
           'last_ist': None, 'max_gap_min': None, 'tape_symbols': 0,
           'eligible_seen': 0, 'path': os.path.relpath(path, ROOT)}
    if not os.path.exists(path):
        out['reason'] = 'NO_TAPE'
        return out

    syms = set()
    elig_seen = set()
    first = last = run_max = None
    max_gap = 0
    rows = 0
    stale = 0                      # rows whose IST date != the session date
    day0 = None                    # epoch ms of this session's IST midnight
    with open(path, encoding='utf-8', errors='replace') as fh:
        for line in fh:
            rows += 1
            i = line.find(',"s":"')
            if i >= 0:
                j = line.find('"', i + 6)
                if j > i:
                    s = line[i + 6:j]
                    syms.add(s)
                    if s in elig:
                        elig_seen.add(s)
            k = line.find('"t":')
            if k < 0:
                continue
            k += 4
            e = line.find(',', k)
            try:
                t = int(line[k:e]) if e > 0 else int(line[k:k + 13])
            except ValueError:
                continue
            # STREAM START = the first row in file order, NOT the global min:
            # the tapes contain a few stale-timestamp rows from earlier days
            # (observed: a 2026-09-25 stamp inside ticks-2026-09-30), and a
            # min() would misread those as the session start.
            if first is None:
                first = t
            if run_max is None or t > run_max:
                if run_max is not None and t - run_max > max_gap:
                    max_gap = t - run_max
                run_max = t
            if last is None or t > last:
                last = t
            if day0 is None:
                day0 = t - ((t + IST_OFFSET_MS) % DAY_MS)
            if t < day0 or t >= day0 + DAY_MS:
                stale += 1

    out.update({'rows': rows, 'tape_symbols': len(syms), 'eligible_seen': len(elig_seen),
                'first_ist': (_ist_ms(first) / 60000.0) if first is not None else None,
                'last_ist': (_ist_ms(last) / 60000.0) if last is not None else None,
                'max_gap_min': round(max_gap / 60000.0, 2) if max_gap else 0.0,
                'stale_rows': stale})

    if first is None or last is None:
        out['reason'] = 'EMPTY_TAPE'
    elif _ist_ms(first) > FIRST_TICK_DEADLINE_MS:
        out['reason'] = 'LATE_START (%02d:%02d IST)' % (_ist_ms(first) // 3600000,
                                                        (_ist_ms(first) % 3600000) // 60000)
    elif _ist_ms(last) < LAST_TICK_REQUIRED_MS:
        out['reason'] = 'EARLY_END (%02d:%02d IST)' % (_ist_ms(last) // 3600000,
                                                        (_ist_ms(last) % 3600000) // 60000)
    elif max_gap > MAX_STREAM_GAP_MS:
        out['reason'] = 'STREAM_GAP (%d min)' % round(max_gap / 60000.0)
    elif len(elig_seen) < MIN_ELIGIBLE_SYMBOLS:
        out['reason'] = 'LOW_SYMBOL_BREADTH (%d < %d)' % (len(elig_seen), MIN_ELIGIBLE_SYMBOLS)
    else:
        out['eligible'] = True
        out['reason'] = 'OK'
    return out


def _load_tape(day, universe, tape_dir=None):
    """{sym: [(t,p,q,v,bq,sq), ...]} for the universe only. Bid/ask keys are not
    carried — the detector sees exactly the six historical fields."""
    path = tape_path(day) if tape_dir is None else os.path.join(tape_dir, 'ticks-%s.jsonl' % day)
    tape = defaultdict(list)
    want = set(universe)
    with open(path, encoding='utf-8', errors='replace') as fh:
        for line in fh:
            i = line.find(',"s":"')
            if i < 0:
                continue
            j = line.find('"', i + 6)
            if j <= i:
                continue
            sym = line[i + 6:j]
            if sym not in want:
                continue
            try:
                r = json.loads(line)
            except Exception:
                continue
            tape[sym].append((r['t'], float(r['p']), int(r.get('q') or 0),
                              int(r.get('v') or 0), int(r.get('bq') or 0),
                              int(r.get('sq') or 0)))
    return tape


def _as_rows(tup):
    for t, p, q, v, bq, sq in tup:
        yield {'t': t, 'p': p, 'q': q, 'v': v, 'bq': bq, 'sq': sq}


def _mfe_mae(tup, entry_t, exit_t, entry, dirn):
    minutes = OF1.build_minute_bars(_as_rows(tup))
    seg = [b for t, b in minutes.items() if entry_t <= t <= exit_t]
    if not seg or not entry:
        return None, None
    hi = max(b['h'] for b in seg)
    lo = min(b['l'] for b in seg)
    if dirn > 0:
        return (hi - entry) / entry * 1e4, (entry - lo) / entry * 1e4
    return (entry - lo) / entry * 1e4, (hi - entry) / entry * 1e4


def run_session(day, eligible, tape_dir=None):
    """Full OF-1 evaluation of one session.

    eligible: {symbol: trailing_median_range_pct} from PIT (the caller's universe).
    Returns a journal-safe dict; never raises on an ineligible tape.
    """
    guard = tape_guard(day, eligible.keys(), tape_dir=tape_dir)
    res = {'session': day, 'eligible': guard['eligible'], 'reason': guard['reason'],
           'guard': guard, 'signals': 0, 'summary': None}
    if not guard['eligible']:
        return res

    tape = _load_tape(day, set(eligible.keys()), tape_dir=tape_dir)
    if not tape:
        res['eligible'] = False
        res['reason'] = 'NO_UNIVERSE_OVERLAP'
        return res

    trace = {}
    signals = OF1.detect_session({s: _as_rows(rows) for s, rows in tape.items()},
                                 day=day, trace=trace)

    # attach MFE/MAE/holding from the timeline + tape (descriptive fields)
    by_sym = {t['symbol']: t for t in trace.get('signals', [])}
    details = []
    for sg in signals:
        tl = by_sym.get(sg['symbol'])
        mfe = mae = holding = None
        if tl:
            mfe, mae = _mfe_mae(tape[sg['symbol']], tl['entry_t'], tl['exit30_bar_t'],
                                sg['entry'], sg['dir'])
            holding = (tl['exit30_bar_t'] + 60000 - tl['entry_t']) / 60000.0
        row = dict(sg)
        row.update({'mfe_bp': mfe, 'mae_bp': mae, 'holding_min': holding,
                    'timeline': tl})
        details.append(row)

    res['signals'] = len(details)
    res['stages'] = trace.get('stages', {})
    res['details'] = details
    res['summary'] = _summary(details, trace.get('stages', {}))
    return res


def _summary(details, stages):
    n = len(details)
    if not n:
        return {'signals': 0, 'buys': 0, 'sells': 0, 'stages': stages}
    g30 = [d['gross30'] for d in details]
    n30 = [d['net30'] for d in details]
    g5 = [d['gross5'] for d in details]
    per_sym = defaultdict(int)
    per_min = defaultdict(int)
    for d in details:
        per_sym[d['symbol']] += 1
        tl = d.get('timeline') or {}
        per_min[tl.get('entry_minute_ist')] += 1
    return {
        'signals': n,
        'buys': sum(1 for d in details if d['side'] == 'BUY'),
        'sells': sum(1 for d in details if d['side'] == 'SELL'),
        'mean_gross30_bp': sum(g30) / n,
        'mean_net30_bp': sum(n30) / n,
        'mean_gross5_bp': sum(g5) / n,
        'sessions': len({d['session'] for d in details}),
        'symbols': len(per_sym),
        'max_symbol_share': max(per_sym.values()) / n,
        'top_symbol': max(per_sym, key=per_sym.get),
        'max_signals_per_entry_minute': max(per_min.values()),
        'entry_minutes_ist': sorted(per_min),
        'stages': stages,
    }


def append_signals(details):
    """Append-only detail journal (one row per signal, all event fields)."""
    if not details:
        return 0
    have = set()
    if os.path.exists(SIGNALS_JOURNAL):
        for ln in open(SIGNALS_JOURNAL, encoding='utf-8'):
            ln = ln.strip()
            if ln:
                try:
                    have.add(json.loads(ln)['session'])
                except Exception:
                    pass
    new = [d for d in details if d['session'] not in have]
    if not new:
        return 0
    with open(SIGNALS_JOURNAL, 'a', encoding='utf-8') as fh:
        for d in new:
            fh.write(json.dumps(d, sort_keys=True, default=str) + '\n')
    return len(new)
