#!/usr/bin/env python3
"""
scripts/gap_minute_backtest.py
------------------------------
MINUTE-LEVEL test of the gap + overnight-news signal.

The daily version (gap_news_backtest.py) could only ask "was +0.3% touched at some point",
because daily candles cannot say whether the target or the stop came first. This walks the
actual one-minute path of every session, so the answer is an ordered outcome:

    entry  = open of the 09:20 candle (after the 09:15-09:19 observation window)
    target = entry * (1 + T)
    stop   = entry * (1 - S)
    first touch wins; a bar that spans both is recorded as AMBIGUOUS and scored as a loss
    (the conservative assumption, since the minute bar cannot order them either)

Reported per rule: win rate, expectancy in R (R = S), and the split by overnight news.

SAMPLE WARNING, printed with the results: Angel caps minute history at ~22 sessions per
index. The seven indices share those 22 dates, so the rows are correlated and the effective
number of independent observations is closer to 22 than to 154.

Out: data/institutional/gap_minute_backtest.json
"""

import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
import gap_news_backtest as gb  # reuse the news parser and weight tables

MINUTE = os.path.join(ROOT, 'data', 'institutional', 'index_minute_history.json')
DAILY = os.path.join(ROOT, 'data', 'institutional', 'index_daily_history.json')
# 298 sessions of real NIFTY minute bars already on disk (2025-07-18 -> 2026-09-30).
# Only NIFTY has this; the other six indices are limited to Angel's ~22-day API window.
LOCAL_MINUTE = {'NIFTY 50': os.path.join('data', 'ohlcv_1m_full', 'NIFTY.json')}
OUT = os.path.join(ROOT, 'data', 'institutional', 'gap_minute_backtest.json')

IST = timezone(timedelta(hours=5, minutes=30))
NAME_TO_WEIGHTS = {
    'NIFTY 50': 'NIFTY_WEIGHTS', 'BANKNIFTY': 'BANKNIFTY_WEIGHTS', 'FINNIFTY': 'FINNIFTY_WEIGHTS',
    'MIDCPNIFTY': 'MIDCPNIFTY_WEIGHTS', 'NIFTYNXT50': 'NIFTYNXT50_WEIGHTS',
    'SENSEX': 'SENSEX_WEIGHTS', 'BANKEX': 'BANKEX_WEIGHTS',
}


def sessions(rows):
    """day -> list of bars sorted by time; bar = (ts, o, h, l, c)."""
    out = {}
    for r in rows:
        try:
            ts = str(r[0])
            out.setdefault(ts[:10], []).append((ts[11:16], float(r[1]), float(r[2]), float(r[3]), float(r[4])))
        except (TypeError, ValueError):
            continue
    for v in out.values():
        v.sort()
    return out


def simulate(bars, T, S):
    """Enter at the 09:20 open, first touch of target or stop wins."""
    entry_i = next((i for i, b in enumerate(bars) if b[0] >= '09:20'), None)
    if entry_i is None:
        return None
    entry = bars[entry_i][1]
    if entry <= 0:
        return None
    for b in bars[entry_i:]:
        hi, lo = b[2], b[3]
        up_hit = hi >= entry * (1 + T)
        dn_hit = lo <= entry * (1 - S)
        if up_hit and dn_hit:
            return {'outcome': 'ambiguous', 'r': -1.0, 'minute': None}
        if up_hit:
            return {'outcome': 'target', 'r': round(T / S, 2), 'minute': b[0]}
        if dn_hit:
            return {'outcome': 'stop', 'r': -1.0, 'minute': b[0]}
    last = bars[-1][4]
    return {'outcome': 'close', 'r': round((last - entry) / entry / S, 2), 'minute': bars[-1][0]}


def summarize(trades):
    n = len(trades)
    if not n:
        return None
    wins = sum(1 for t in trades if t['r'] > 0)
    return {
        'n': n,
        'targetPct': round(sum(1 for t in trades if t['outcome'] == 'target') / n * 100, 1),
        'stopPct': round(sum(1 for t in trades if t['outcome'] == 'stop') / n * 100, 1),
        'ambiguousPct': round(sum(1 for t in trades if t['outcome'] == 'ambiguous') / n * 100, 1),
        'closePct': round(sum(1 for t in trades if t['outcome'] == 'close') / n * 100, 1),
        'winPct': round(wins / n * 100, 1),
        'expectancyR': round(sum(t['r'] for t in trades) / n, 3),
    }


def main():
    minute = json.load(open(MINUTE, encoding='utf-8'))['data']
    daily = json.load(open(DAILY, encoding='utf-8'))['data']
    weights = gb.load_weights()
    by_day, _ = gb.load_news()

    merged = {}
    for name, blob in minute.items():
        merged.setdefault(name, {}).update(sessions(blob.get('rows') or []))
    for name, rel in LOCAL_MINUTE.items():
        p = os.path.join(ROOT, rel)
        if not os.path.exists(p):
            continue
        d = json.load(open(p, encoding='utf-8'))
        rows = d if isinstance(d, list) else (d.get('candles') or d.get('data') or d.get('bars') or [])
        base = merged.setdefault(name, {})
        for day, bars in sessions(rows).items():
            base.setdefault(day, bars)   # API window wins where both exist

    prev_close = {}
    for name, blob in daily.items():
        bars = []
        for r in blob.get('rows') or []:
            try:
                bars.append((str(r[0])[:10], float(r[1]), float(r[4])))
            except (TypeError, ValueError):
                continue
        bars.sort()
        prev_close[name] = {cur[0]: prev[2] for prev, cur in zip(bars, bars[1:])}

    records = []
    for name, day_map in merged.items():
        w = weights.get(NAME_TO_WEIGHTS.get(name, ''), {})
        for day, bars in day_map.items():
            base = prev_close.get(name, {}).get(day)
            open_px = bars[0][1]
            if not base or open_px <= 0 or len(bars) < 50:
                continue
            gap = (open_px - base) / base
            day_dt = datetime.strptime(day, '%Y-%m-%d').replace(tzinfo=IST)
            prev_dt = (day_dt - timedelta(days=1))
            while prev_dt.weekday() >= 5:
                prev_dt -= timedelta(days=1)
            start = prev_dt.replace(hour=15, minute=30)
            end = day_dt.replace(hour=9, minute=15)
            hits = []
            for dd in (start.date(), end.date()):
                for ev in by_day.get(dd, []):
                    if start <= ev['at'] <= end and (ev['syms'] & set(w)):
                        hits.append(ev)
            material = [h for h in hits if any(k in h['title'].lower() for k in gb.MATERIAL)]

            win = [b for b in bars if '09:15' <= b[0] <= '09:19']
            if not win:
                continue
            w_hi = max(b[2] for b in win)
            w_lo = min(b[3] for b in win)
            w_close = win[-1][4]
            rec = {
                'index': name, 'day': day, 'gapPct': round(gap * 100, 3),
                'openWindowRangePct': round((w_hi - w_lo) / open_px * 100, 3),
                'openWindowClosePos': round((w_close - w_lo) / (w_hi - w_lo), 3) if w_hi > w_lo else 0.5,
                'news': bool(hits), 'material': bool(material),
                'newsTitles': [h['title'][:60] for h in material[:2]],
            }
            for label, (T, S) in {'r03': (0.003, 0.003), 'r05_03': (0.005, 0.003), 'r02_02': (0.002, 0.002)}.items():
                sim = simulate(bars, T, S)
                if sim:
                    rec[label] = sim
            records.append(rec)

    report = {
        'generatedAt': datetime.now(IST).strftime('%Y-%m-%d %H:%M IST'),
        'indexDays': len(records),
        'distinctDates': len({r['day'] for r in records}),
        'perIndex': {name: len(days) for name, days in merged.items()},
        'warning': 'NIFTY 50 uses 298 local sessions + the recent API window. The other six indices '
                   'share only Angel\'s ~22-day API window and are correlated with each other.',
        'rules': {'r03': 'target +0.3% / stop -0.3% (R=0.3%)',
                  'r05_03': 'target +0.5% / stop -0.3%',
                  'r02_02': 'target +0.2% / stop -0.2%'},
        'cells': {},
    }

    def run(label, sel):
        out = {}
        for rule in ('r03', 'r05_03', 'r02_02'):
            out[rule] = summarize([r[rule] for r in records if sel(r) and rule in r])
        report['cells'][label] = out
        print(f'\n--- {label} ---')
        for rule, s in out.items():
            if s:
                print(f"  {rule:<7} n={s['n']:<4} target={s['targetPct']}% stop={s['stopPct']}% "
                      f"ambig={s['ambiguousPct']}% win={s['winPct']}% expectancy={s['expectancyR']}R")

    run('all sessions', lambda r: True)
    run('gap-up >=0.3%', lambda r: r['gapPct'] >= 0.3)
    run('gap-up >=0.6%', lambda r: r['gapPct'] >= 0.6)
    run('gap-up >=0.6% + material news', lambda r: r['gapPct'] >= 0.6 and r['material'])
    run('gap-up >=0.6% + no news', lambda r: r['gapPct'] >= 0.6 and not r['news'])
    run('gap-up >=0.3% + material news', lambda r: r['gapPct'] >= 0.3 and r['material'])
    run('any gap-up + material news', lambda r: r['gapPct'] > 0 and r['material'])
    run('opening window closed in top third', lambda r: r['openWindowClosePos'] >= 0.66)
    run('opening window closed in bottom third', lambda r: r['openWindowClosePos'] <= 0.33)

    # NIFTY 50 is the only index with a long minute history, so it carries the real sample.
    run('NIFTY 50: all sessions', lambda r: r['index'] == 'NIFTY 50')
    run('NIFTY 50: gap-up >=0.3%', lambda r: r['index'] == 'NIFTY 50' and r['gapPct'] >= 0.3)
    run('NIFTY 50: gap-up >=0.6%', lambda r: r['index'] == 'NIFTY 50' and r['gapPct'] >= 0.6)
    run('NIFTY 50: gap-up >=0.6% + material news',
        lambda r: r['index'] == 'NIFTY 50' and r['gapPct'] >= 0.6 and r['material'])
    run('NIFTY 50: gap-up >=0.6% + no news',
        lambda r: r['index'] == 'NIFTY 50' and r['gapPct'] >= 0.6 and not r['news'])
    run('NIFTY 50: any gap-up + material news',
        lambda r: r['index'] == 'NIFTY 50' and r['gapPct'] > 0 and r['material'])
    run('other six: gap-up >=0.6% + material news',
        lambda r: r['index'] != 'NIFTY 50' and r['gapPct'] >= 0.6 and r['material'])
    # Stability check on the only long sample: split NIFTY's sessions in half by date.
    nifty = sorted([r for r in records if r['index'] == 'NIFTY 50'], key=lambda r: r['day'])
    half = len(nifty) // 2
    report['niftySplit'] = {'splitDate': nifty[half]['day'] if nifty else None}
    print('\n=== NIFTY stability (split %s) ===' % report['niftySplit']['splitDate'])
    for lab, part in (('firstHalf', nifty[:half]), ('secondHalf', nifty[half:])):
        for cond, sel in (('gap>=0.3%', lambda r: r['gapPct'] >= 0.3),
                          ('gap>=0.6%', lambda r: r['gapPct'] >= 0.6)):
            rows = [r['r02_02'] for r in part if sel(r) and 'r02_02' in r]
            s = summarize(rows)
            report['niftySplit'][f'{lab}_{cond}'] = s
            if s:
                print(f"  {lab:<11}{cond:<10} n={s['n']:<4} target={s['targetPct']}% win={s['winPct']}% expectancy={s['expectancyR']}R")

    print('\nsessions per index:', report['perIndex'])

    # Sanity: what actually happened on the news days, for manual checking
    ex = [r for r in records if r['material'] and 'r03' in r]
    ex.sort(key=lambda r: -r['gapPct'])
    report['materialNewsDays'] = [{'day': r['day'], 'index': r['index'], 'gapPct': r['gapPct'],
                                   'outcome': r['r03']['outcome'], 'r': r['r03']['r'],
                                   'titles': r['newsTitles']} for r in ex]

    json.dump(report, open(OUT, 'w', encoding='utf-8'), indent=2)
    print(f"\nindex-days measured: {len(records)} over {report['distinctDates']} distinct dates")
    print(f"saved -> {OUT}")


if __name__ == '__main__':
    main()
