#!/usr/bin/env python
"""
research/catalog/audit_existing_sweep.py — PHASE 0: AUDIT THE EXISTING WORLD-STRATEGY SWEEP.

READ-ONLY. Does not run, retest or re-rank any strategy. Its job is to turn the loose
`data/github_strategies*.json` artifacts into a canonical TESTED set that Phase 1 can diff
against, and to record honestly that the harness which produced them is GONE from the tree.

Outputs (all under research/catalog/):
  existing_sweep.csv          one row per catalogued strategy
  tested_set.json             the canonical "already tested" ids (external + in-house)
  EXISTING_SWEEP_AUDIT.md     the human-readable audit + limitations

Usage: python research/catalog/audit_existing_sweep.py
"""
import os, re, json, glob, csv, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
DATA = os.path.join(ROOT, 'data')
OUT = HERE

SOURCES = ['github_strategies.json', 'github_strategies.partial.json',
           'github_strategies_995_142s_oldmetrics.json']

# harness the sweep was produced by; must exist for the numbers to be reproducible locally
HARNESS = ['gb_scoring_v2/github/strategies', 'gb_scoring_v2/github/backtest.js',
           'gb_scoring_v2/github/data']

RE_MEANR = re.compile(r'(-?\d+\.\d+)\s*R net per trade')
RE_TAPE = re.compile(r'(\d+)\s+symbols\s*/\s*(\d+)\s+sessions')


def read_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def parse_retired(row):
    """Retired rows carry their measurement in prose; recover it rather than losing the number."""
    reason = row.get('reason') or ''
    m = RE_MEANR.search(reason)
    meanR = float(m.group(1)) if m else None
    t = RE_TAPE.search(reason)
    symbols = int(t.group(1)) if t else None
    sessions = int(t.group(2)) if t else None
    return meanR, symbols, sessions


def collect_rows():
    rows = []
    for src in SOURCES:
        j = read_json(os.path.join(DATA, src))
        if not j:
            continue
        for r in (j.get('ranked') or []):
            rid = r.get('id')
            if not rid:
                continue
            rows.append({
                'id': rid, 'status': 'RANKED', 'source_file': src,
                'repo': r.get('repo') or '',
                'trades': r.get('trades'), 'meanR': r.get('meanR'),
                'grossR': r.get('meanGrossR'), 'costR': r.get('meanCostR'),
                'winRate': r.get('winRate'),
                'symbols': j.get('symbols'), 'sessions': (j.get('tape') or {}).get('calendarSessions'),
            })
        for r in (j.get('notPortable') or []):
            rid = (r.get('id') or '').replace(' (RETIRED)', '')
            if not rid:
                continue
            meanR, syms, sess = parse_retired(r)
            retired = 'RETIRED' in (r.get('id') or '') or meanR is not None
            rows.append({
                'id': rid, 'status': 'RETIRED' if retired else 'NOT_PORTABLE',
                'source_file': src, 'repo': r.get('repo') or '',
                'trades': None, 'meanR': meanR, 'grossR': None, 'costR': None,
                'winRate': None, 'symbols': syms, 'sessions': sess,
            })
    # de-dup: prefer the richest row per id (RANKED > RETIRED > NOT_PORTABLE)
    rank = {'RANKED': 3, 'RETIRED': 2, 'NOT_PORTABLE': 1}
    best = {}
    for r in rows:
        cur = best.get(r['id'])
        if cur is None or rank[r['status']] > rank[cur['status']]:
            best[r['id']] = r
    return sorted(best.values(), key=lambda r: (rank[r['status']] * -1, r['id']))


def in_house_cells():
    """Every cell id the in-house research program has already spent, from its own registries."""
    ids = {}
    for path in glob.glob(os.path.join(ROOT, 'research', '**', '*.jsonl'), recursive=True):
        if os.path.basename(path) not in ('cell_registry.jsonl', 'registry.jsonl'):
            continue
        study = os.path.relpath(os.path.dirname(path), os.path.join(ROOT, 'research'))
        for ln in open(path, encoding='utf-8', errors='replace'):
            ln = ln.strip()
            if not ln:
                continue
            try:
                r = json.loads(ln)
            except Exception:
                continue
            cid = r.get('cell') or r.get('mechanism') or r.get('id') or r.get('name')
            if cid:
                ids.setdefault(str(cid), study)
    return ids


def harness_status():
    return {p: os.path.exists(os.path.join(ROOT, p)) for p in HARNESS}


def main():
    rows = collect_rows()
    house = in_house_cells()
    hs = harness_status()

    with open(os.path.join(OUT, 'existing_sweep.csv'), 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f)
        w.writerow(['id', 'status', 'repo', 'trades', 'meanR', 'grossR', 'costR',
                    'winRate', 'symbols', 'sessions', 'source_file'])
        for r in rows:
            w.writerow([r['id'], r['status'], r['repo'], r['trades'], r['meanR'], r['grossR'],
                        r['costR'], r['winRate'], r['symbols'], r['sessions'], r['source_file']])

    tested = {
        'external': sorted(r['id'] for r in rows),
        'in_house': sorted(house),
        'harness_present': hs,
    }
    with open(os.path.join(OUT, 'tested_set.json'), 'w', encoding='utf-8') as f:
        json.dump(tested, f, indent=2)

    tape = read_json(os.path.join(DATA, 'tape_coverage.json')) or {}
    cal = tape.get('calendar') or {}
    ranked = [r for r in rows if r['status'] == 'RANKED']
    retired = [r for r in rows if r['status'] != 'RANKED']
    neg = [r for r in ranked if (r['meanR'] or 0) < 0]

    md = []
    md.append('# EXISTING SWEEP AUDIT (PHASE 0)\n')
    md.append('READ-ONLY audit of the world-strategy catalogue that already exists. No strategy was '
              'run, retested or re-ranked by this step.\n')
    md.append('## What exists\n')
    md.append('| item | value |\n|---|---|')
    md.append('| catalogued strategies | **%d** (%d ranked, %d retired / not-portable) |'
              % (len(rows), len(ranked), len(retired)))
    md.append('| tape | %s symbols, %s → %s, **%s sessions** |'
              % (tape.get('symbols'), cal.get('from'), cal.get('to'), cal.get('sessions')))
    md.append('| cost | 0.10%% round-trip (per `costPct`) |')
    md.append('| ranked rows negative net | **%d of %d** |' % (len(neg), len(ranked)))
    md.append('| in-house cells already spent | **%d** |' % len(house))
    md.append('')
    md.append('## The blocking finding: the harness is gone\n')
    md.append('The code that produced these numbers is **not in the working tree**, so this audit is a '
              'data/provenance audit and the existing rows **cannot be reproduced locally**:\n')
    md.append('| path | present |\n|---|---|')
    for p, ok in hs.items():
        md.append('| `%s` | %s |' % (p, 'yes' if ok else '**NO**'))
    md.append('')
    md.append('`freebuff/strategy-accounting.js` requires `../gb_scoring_v2/github/strategies`, which no '
              'longer exists; only a partial backup (`.freebuff/backup/gb_scoring_v2-2203/`, without '
              '`github/`) remains. Consequence: Phase 2 builds the delta in the Python research program, '
              'not by resurrecting this harness.\n')
    md.append('## Ranked rows\n')
    md.append('| id | trades | meanR | grossR | costR | win |\n|---|--:|--:|--:|--:|--:|')
    for r in ranked:
        md.append('| %s | %s | %s | %s | %s | %s |' % (
            r['id'], r['trades'],
            '' if r['meanR'] is None else '%+.3f' % r['meanR'],
            '' if r['grossR'] is None else '%+.3f' % r['grossR'],
            '' if r['costR'] is None else '%.3f' % r['costR'],
            '' if r['winRate'] is None else '%.2f' % r['winRate']))
    md.append('')
    md.append('## Retired / not-portable rows\n')
    md.append('| id | meanR | tape |\n|---|--:|---|')
    for r in retired:
        tape_s = ('%s sym / %s sess' % (r['symbols'], r['sessions'])) if r['symbols'] else ''
        md.append('| %s | %s | %s |' % (r['id'], '' if r['meanR'] is None else '%+.3f' % r['meanR'], tape_s))
    md.append('')
    md.append('## Canonical TESTED set\n')
    md.append('Phase 1 may only test mechanisms **outside** this set. Full lists in '
              '[`tested_set.json`](tested_set.json); per-row detail in [`existing_sweep.csv`](existing_sweep.csv).\n')
    md.append('- external ids: **%d**' % len(tested['external']))
    md.append('- in-house cell ids: **%d**' % len(tested['in_house']))
    md.append('')
    md.append('## Reading\n')
    md.append('Across the catalogue `meanGrossR` sits near zero (or negative) while `meanCostR` is '
              '0.10–0.43. The binding constraint is **cost plus the absence of directional edge in '
              '1-minute OHLCV**, not the entry logic. Re-running the same 31 on the same tape cannot '
              'change that, which is why Phase 2 tests only the delta.\n')

    with open(os.path.join(OUT, 'EXISTING_SWEEP_AUDIT.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))

    print('rows %d (ranked %d, retired %d) | in-house %d | harness %s'
          % (len(rows), len(ranked), len(retired), len(house),
             'present' if all(hs.values()) else 'MISSING'))
    print('wrote existing_sweep.csv, tested_set.json, EXISTING_SWEEP_AUDIT.md')


if __name__ == '__main__':
    main()
