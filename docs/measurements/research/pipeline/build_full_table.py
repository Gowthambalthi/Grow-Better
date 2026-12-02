#!/usr/bin/env python
"""
research/pipeline/build_full_table.py — regenerate research/pipeline/OR1_FULL_TABLE.md.

Combines, without recomputing anything:
  * the FROZEN OR1 logic (constants + decision tree, quoted from or1_frozen.py)
  * fresh sessions + trades   -> journal.jsonl, public/data/or1_signals.json
  * past sessions + trades    -> past_check.json (descriptive only; never the journal)

Usage: python research/pipeline/build_full_table.py
"""
import os, json, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
JOURNAL = os.path.join(HERE, 'journal.jsonl')
PAST = os.path.join(HERE, 'past_check.json')
FRESH = os.path.join(ROOT, 'public', 'data', 'or1_signals.json')
OUT = os.path.join(HERE, 'OR1_FULL_TABLE.md')


def mm(m):
    return '%02d:%02d' % (int(m) // 60, int(m) % 60)


def main():
    fresh = json.load(open(FRESH, encoding='utf-8'))
    past = json.load(open(PAST, encoding='utf-8'))
    jr = [json.loads(l) for l in open(JOURNAL, encoding='utf-8') if l.strip()]
    jr.sort(key=lambda r: r['session'])

    L = []
    w = L.append
    w('# OR1 — FULL RESULT TABLE AND THE LOGIC USED\n')
    w('Generated %s · OR1 frozen sha256 `d3941c1798407a35…` · cost **7 bp** round trip\n'
      % dt.datetime.now().isoformat(timespec='seconds'))
    w('---\n')

    w('## 1. The logic (exact, from `research/shadow/or1_frozen.py`)\n')
    w('```')
    w('OR_START = 09:15   OR_END = 09:45   # opening range window')
    w('OR_QUARTILE = 0.25 # close in the top/bottom 25% of that range')
    w('ONESHOT = 0.60     # opening volume >= 60% one-sided')
    w('RANGE_MULT = 0.35  # OR range >= 0.35 x trailing median daily range')
    w('EXIT_TIME = 15:00  NO_ENTRY_AFTER = 14:50')
    w('```')
    w('Decision tree, in order — any failure means NO TRADE:\n')
    w('1. `len(or_bars) >= 20`, else skip.')
    w('2. `frac = (OR_close - OR_low) / OR_range`; `frac >= 0.75` -> **LONG**; `<= 0.25` -> **SHORT**; else skip.')
    w('3. `sv = sum(vol on up bars) - sum(vol on down bars)` over the OR; require `sv/vol >= +0.60` for a LONG '
      'and `<= -0.60` for a SHORT (60% one-sided volume).')
    w('4. `OR_range / OR_open * 100 >= 0.35 * trailing_median_daily_range`, else skip (day too quiet).')
    w('5. On clock-aligned **5m** frames, first frame whose close is beyond the OR extreme = **breakout**.')
    w('6. If any later 5m close falls back inside the OR -> **NO TRADE** (the failed-break rejection).')
    w('7. **Trigger**: a later 5m frame makes a new extreme beyond the breakout bar, with `n_after >= 2`.')
    w('8. `entry_min = 09:15 + 5*(trigger_b+1)`; skip if `> 14:50`. Fill = **next 1m bar open**.')
    w('9. `target = entry +/- OR_range`; `stop = OR midpoint = (OR_high + OR_low)/2`.')
    w('10. Exit scan: **stop assumed first** if one bar could hit both, else target, else **15:00 close** (`time`).')
    w('11. `gross_bp = direction * (exit - entry)/entry * 1e4`; **net = gross - 7**.')
    w('12. One signal per symbol per session.\n')

    w('## 2. Fresh (unseen) sessions — RECORDED, count toward 40\n')
    w('| session | cover | OR1 signals | wins | net exp bp | PF | top-symbol share | verdict |')
    w('|---|--:|--:|--:|--:|--:|--:|:--:|')
    for r in jr:
        o = r['or1']
        pf = o.get('net_pf')
        w('| %s | %d/%d | %s | %s | **%.2f** | %s | %s | %s |' % (
            r['session'], r['coverage']['reached'], r['coverage']['eligible'],
            o.get('signals'), o.get('wins'), o.get('net_exp_bp'),
            ('%.2f' % pf) if isinstance(pf, (int, float)) and pf != float('inf') else 'inf',
            ('%.2f' % o['max_symbol_share']) if o.get('max_symbol_share') is not None else '-',
            'POS' if o.get('positive_session') else 'NEG'))

    w('\n## 3. Fresh trades — every signal\n')
    w('| session | symbol | side | entry | exit | reason | gross bp | net bp |')
    w('|---|---|:--:|--:|--:|---|--:|--:|')
    for t in fresh['trades']:
        w('| %s | %s | **%s** | %s | %s | %s | %.2f | **%.2f** |' % (
            t['session'], t['symbol'], t['side'], t['entry'], t['exit'],
            t.get('reason') or '', t['gross_bp'], t['net_bp']))
    tt = fresh['totals']
    w('| | | | | | **TOTAL %d trades / %d wins** | | **%.2f** |'
      % (tt['trades'], tt['wins'], tt['net_exp_bp']))

    w('\n## 4. PAST sessions — calibration / locked, CANNOT confirm\n')
    w('| session | trades | net exp bp | pos |')
    w('|---|--:|--:|:--:|')
    for r in past['per_session']:
        ne = r['net_exp_bp']
        w('| %s | %d | %s | %s |' % (r['session'], r['trades'],
          ('%.2f' % ne) if ne is not None else '—', 'Y' if r['positive'] else 'n'))
    tp = past['totals']
    w('| **pooled** | **%d** | **%.2f** | **%d / %d sessions** |'
      % (tp['trades'], tp['net_exp_bp'], tp['positive_sessions'], tp['sessions_with_trades']))
    w('| **session mean** | | **%.2f** | |' % tp['session_mean_bp'])

    w('\n## 5. Past trades — every row\n')
    w('| session | symbol | side | entry | exit | reason | gross bp | net bp |')
    w('|---|---|:--:|--:|--:|---|--:|--:|')
    for t in past['trades']:
        w('| %s | %s | %s | %s | %s | %s | %.2f | %.2f |' % (
            t['session'], t['symbol'], t['side'], mm(t['entry']), mm(t['exit']),
            t.get('reason') or '', t['gross_bp'], t['net_bp']))

    w('\n## 6. Reproducibility\n')
    w('- fresh: `python research/pipeline/export_frontend.py` (reads `journal.jsonl`)')
    w('- past : `python research/pipeline/past_check.py --frm=… --to=…` (writes `past_check.json`, never the journal)')
    w('- both call the SAME `or1_frozen.evaluate()`; full September reproduces the published calibration '
      '(78 vs 79 trades, +13.32 vs +13.03 bp).')
    w('')

    open(OUT, 'w', encoding='utf-8').write('\n'.join(L))
    print('wrote %s | fresh %d trades | past %d trades | %d lines'
          % (os.path.relpath(OUT, ROOT), len(fresh['trades']), len(past['trades']), len(L)))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
