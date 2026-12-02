#!/usr/bin/env python3
"""
scripts/gap_news_backtest.py
----------------------------
Does a gap-up extend, and does overnight news change the odds?

WHAT THIS MEASURES. For every session of every index:
  gapPct   = (open - prev close) / prev close
  contPct  = (close - open) / open            <- did price continue from the open?
  maxUpPct = (high - open) / open             <- best excursion for a long taken at open
  maxDnPct = (open - low) / open              <- worst excursion against it

Sessions are bucketed by gap size, then split by whether overnight news (previous 15:30 to
09:15 IST) hit that index's heavyweights. Every cell reports its own sample size.

CAVEAT STATED UP FRONT: daily candles give high and low but not order, so "target touched"
and "stop touched" can both be true on the same day. The touch rates are therefore upper
bounds for a target-first exit. Close-to-open is unambiguous.

Out: data/institutional/gap_news_backtest.json
"""

import ast
import json
import os
import statistics
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HIST = os.path.join(ROOT, 'data', 'institutional', 'index_daily_history.json')
OUT = os.path.join(ROOT, 'data', 'institutional', 'gap_news_backtest.json')
ENGINE = os.path.join(ROOT, 'scripts', 'heavyweight_catalyst_engine.py')
NEWS_FILES = [os.path.join(ROOT, 'data', 'news', 'items_archive.jsonl'),
              os.path.join(ROOT, 'data', 'news', 'items.jsonl')]
OHLCV_DIR = os.path.join(ROOT, 'data', 'ohlcv')

IST = timezone(timedelta(hours=5, minutes=30))
ROUTINE = ('concall', 'transcript', 'audio', 'newspaper', 'schedule', 'investor presentation',
           'form 15', 'tds', 'analyst meet', 'investor meet')
# Price-ticker pages harvested from Google News are not news events.
SPAM = ('share price today', 'stock price live', 'share price live', 'stock price today',
        'share price -', 'stock price -', 'share price on',
        # market recaps mention every heavyweight and would label a whole day as "news"
        'top gainers', 'top losers', 'market wrap', 'stocks to watch', 'market live',
        'closing bell', 'opening bell', 'sensex today', 'nifty today', 'trade setup',
        'weekly wrap', 'market outlook', 'stock market today')

# A company item only counts as a gap driver if it carries a material event.
MATERIAL = ('result', 'profit', 'revenue', 'order', 'contract', 'acquisition', 'acquire',
            'merger', 'stake', 'block deal', 'buyback', 'dividend', 'guidance', 'upgrade',
            'downgrade', 'capex', 'plant', 'probe', 'penalty', 'fine', 'recall', 'qip',
            'fundrais', 'demerger', 'delisting', 'bonus', 'split', 'wins', 'won a',
            'partnership', 'tie-up', 'investment', 'subsidiary', 'divest', 'approval of',
            'board approves', 'raises', 'layoff', 'restructur')

# gap buckets as fractions; (lo, hi, label)
BUCKETS = [
    (0.0000, 0.0015, '0.00-0.15%'),
    (0.0015, 0.0035, '0.15-0.35%'),
    (0.0035, 0.0060, '0.35-0.60%'),
    (0.0060, 0.0100, '0.60-1.00%'),
    (0.0100, 9.0000, '>1.00%'),
]


def load_weights():
    import ast
    src = open(ENGINE, encoding='utf-8').read()
    tree = ast.parse(src)
    out = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id.endswith('_WEIGHTS'):
            out[n.targets[0].id] = ast.literal_eval(n.value)
    return out


def parse_ts(r):
    """The archive stores `published` as ISO text and `ts` as STRING milliseconds."""
    for key in ('published', 'pubDate', 'firstSeenAt'):
        v = r.get(key)
        if isinstance(v, str) and len(v) >= 19 and v[:4].isdigit():
            try:
                return datetime.fromisoformat(v.replace('Z', '+00:00')).astimezone(IST)
            except ValueError:
                pass
    v = r.get('ts') or r.get('filingTs') or r.get('receivedAt')
    try:
        return datetime.fromtimestamp(float(v) / 1000, IST)
    except (TypeError, ValueError):
        return None


def syms_of(r):
    """`symbols` is a Python-repr STRING like \"['BSE']\", not a list."""
    raw = r.get('symbols')
    vals = []
    if isinstance(raw, str):
        try:
            parsed = ast.literal_eval(raw)
            vals = list(parsed) if isinstance(parsed, (list, tuple)) else [parsed]
        except (ValueError, SyntaxError):
            vals = [raw]
    elif isinstance(raw, (list, tuple)):
        vals = list(raw)
    for key in ('symbol', 'rawSymbol'):
        if r.get(key):
            vals.append(r[key])
    for s in (r.get('extractedSymbols') or []):
        vals.append(s)
    return {str(x).upper().replace('-EQ', '').strip() for x in vals if x}


def load_news():
    """day -> list of {syms, title, at}. Filings/wire only; routine paperwork dropped."""
    by_day = {}
    seen = set()
    total = 0
    for f in NEWS_FILES:
        if not os.path.exists(f):
            continue
        with open(f, encoding='utf-8') as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                total += 1
                title = (r.get('title') or r.get('headline') or '')
                low = title.lower()
                if any(k in low for k in ROUTINE) or any(k in low for k in SPAM):
                    continue
                at = parse_ts(r)
                if not at:
                    continue
                syms = syms_of(r)
                if not syms:
                    continue
                key = (at.date().isoformat(), title[:80])
                if key in seen:
                    continue
                seen.add(key)
                by_day.setdefault(at.date(), []).append({'syms': syms, 'title': title[:120], 'at': at,
                                                         'dir': str(r.get('direction') or '').upper()})
    return by_day, total


def bucket_of(g):
    for lo, hi, label in BUCKETS:
        if lo <= g < hi:
            return label
    return None


def pct(x):
    return None if x is None else round(x * 100, 2)


def summarize(rows):
    n = len(rows)
    if n == 0:
        return None
    up = sum(1 for r in rows if r['contPct'] > 0)
    return {
        'n': n,
        'continuedPct': pct(up / n),
        'medianContPct': pct(statistics.median(r['contPct'] for r in rows)),
        'meanContPct': pct(statistics.mean(r['contPct'] for r in rows)),
        'medianMaxUpPct': pct(statistics.median(r['maxUpPct'] for r in rows)),
        'medianMaxDnPct': pct(statistics.median(r['maxDnPct'] for r in rows)),
        'touchUp03Pct': pct(sum(1 for r in rows if r['maxUpPct'] >= 0.003) / n),
        'touchDn03Pct': pct(sum(1 for r in rows if r['maxDnPct'] >= 0.003) / n),
        'touchHalfGapPct': pct(sum(1 for r in rows if r['gapPct'] > 0 and r['maxUpPct'] >= r['gapPct'] * 0.5) / n),
        'bestDay': max(rows, key=lambda r: r['contPct'])['day'] if n else None,
    }


def main():
    store = json.load(open(HIST, encoding='utf-8'))['data']
    weights_all = load_weights()
    name_to_weights = {
        'NIFTY 50': 'NIFTY_WEIGHTS', 'BANKNIFTY': 'BANKNIFTY_WEIGHTS', 'FINNIFTY': 'FINNIFTY_WEIGHTS',
        'MIDCPNIFTY': 'MIDCPNIFTY_WEIGHTS', 'NIFTYNXT50': 'NIFTYNXT50_WEIGHTS',
        'SENSEX': 'SENSEX_WEIGHTS', 'BANKEX': 'BANKEX_WEIGHTS',
    }
    by_day, news_rows = load_news()
    print(f'news items parsed: {news_rows}, days with usable news: {len(by_day)}')

    all_rows = []
    per_index = {}
    for name, blob in store.items():
        rows = blob.get('rows') or []
        bars = []
        for r in rows:
            try:
                bars.append({'d': str(r[0])[:10], 'o': float(r[1]), 'h': float(r[2]),
                             'l': float(r[3]), 'c': float(r[4])})
            except (TypeError, ValueError):
                continue
        bars.sort(key=lambda b: b['d'])
        w = weights_all.get(name_to_weights.get(name, ''), {})
        idx_rows = []
        for prev, cur in zip(bars, bars[1:]):
            if prev['c'] <= 0 or cur['o'] <= 0:
                continue
            day = datetime.strptime(cur['d'], '%Y-%m-%d').replace(tzinfo=IST)
            # overnight window: previous session 15:30 -> today 09:15
            start = datetime.strptime(prev['d'], '%Y-%m-%d').replace(hour=15, minute=30, tzinfo=IST)
            end = day.replace(hour=9, minute=15)
            hits = []
            d0 = start.date()
            for dd in (d0, end.date()):
                for ev in by_day.get(dd, []):
                    if not (start <= ev['at'] <= end):
                        continue
                    if ev['syms'] & set(w):
                        hits.append(ev)
            material = [h for h in hits if any(k in h['title'].lower() for k in MATERIAL)]
            affected = sum(w.get(s, 0) for ev in hits for s in (ev['syms'] & set(w)))
            dirs = {str(ev.get('dir', '')).upper() for ev in hits}
            rec = {
                'index': name,
                'day': cur['d'],
                'newsDir': 'UP' if 'UP' in dirs else ('DOWN' if 'DOWN' in dirs else 'NEUTRAL'),
                'gapPct': (cur['o'] - prev['c']) / prev['c'],
                'contPct': (cur['c'] - cur['o']) / cur['o'],
                'maxUpPct': (cur['h'] - cur['o']) / cur['o'],
                'maxDnPct': (cur['o'] - cur['l']) / cur['o'],
                'news': bool(hits),
                'material': bool(material),
                'newsCount': len(hits),
                'newsWeightPct': round(affected, 1),
                'newsTitles': [h['title'][:70] for h in hits[:2]],
            }
            rec['bucket'] = bucket_of(rec['gapPct'])
            idx_rows.append(rec)
        per_index[name] = idx_rows
        all_rows.extend(idx_rows)
        print(f'{name:<11} sessions {len(idx_rows)}  news days {sum(1 for r in idx_rows if r["news"])}')

    # ---- pooled gap-up analysis -------------------------------------------------
    gap_up = [r for r in all_rows if r['gapPct'] > 0 and r['bucket']]
    report = {'generatedAt': datetime.now(IST).strftime('%Y-%m-%d %H:%M IST'),
              'universe': list(store.keys()),
              'sessions': len(all_rows),
              'caveat': 'Daily H/L cannot order target vs stop touches; touch rates are upper bounds.',
              'gapUp': {}, 'gapUpByIndex': {}, 'examples': {}}

    print('\n=== GAP-UP: continuation from the open (all indices pooled) ===')
    print(f"{'bucket':<13}{'news':<6}{'n':>5}{'cont%':>7}{'medMove':>9}{'hit+0.3%':>10}{'hit-0.3%':>10}{'halfGap':>9}")
    for lo, hi, label in BUCKETS:
        cell = {}
        for flag in (True, False):
            rows = [r for r in gap_up if r['bucket'] == label and r['news'] is flag]
            s = summarize(rows)
            cell['withNews' if flag else 'noNews'] = s
            if s:
                print(f"{label:<13}{('yes' if flag else 'no'):<6}{s['n']:>5}{s['continuedPct']:>7}"
                      f"{s['medianContPct']:>9}{s['touchUp03Pct']:>10}{s['touchDn03Pct']:>10}{s['touchHalfGapPct']:>9}")
        report['gapUp'][label] = cell

    # big gaps only, the case the user described (300 pts): >=0.6%
    big = [r for r in gap_up if r['gapPct'] >= 0.006]
    report['bigGapUp'] = {
        'withNews': summarize([r for r in big if r['news']]),
        'noNews': summarize([r for r in big if not r['news']]),
    }
    print('\n=== GAP-UP >= 0.60% (the "300 points" case) ===')
    for k, v in report['bigGapUp'].items():
        print(f'{k:<10}', v)

    # news-weight gradient: does more weight affected change continuation?
    print('\n=== GAP-UP with news, by how much index weight the news covers ===')
    grad = {}
    for lo_w, hi_w, lab in [(0, 5, '0-5%'), (5, 15, '5-15%'), (15, 100, '>=15%')]:
        rows = [r for r in gap_up if r['news'] and lo_w <= r['newsWeightPct'] < hi_w]
        s = summarize(rows)
        grad[lab] = s
        if s:
            print(f"{lab:<8} n={s['n']:<4} cont={s['continuedPct']}%  medMove={s['medianContPct']}%  hit+0.3%={s['touchUp03Pct']}%")
    report['newsWeightGradient'] = grad

    # ---- does it hold out of sample? split the sessions in half by date ----
    days_sorted = sorted({r['day'] for r in all_rows})
    mid = days_sorted[len(days_sorted) // 2] if days_sorted else None
    oos = {}
    for lab, sel in (('firstHalf', lambda d: d < mid), ('secondHalf', lambda d: d >= mid)):
        rows = [r for r in gap_up if r['gapPct'] >= 0.006 and sel(r['day'])]
        oos[lab] = {'withNews': summarize([r for r in rows if r['news']]),
                    'noNews': summarize([r for r in rows if not r['news']])}
    report['outOfSample'] = {'splitDate': mid, **oos}
    print('\n=== OUT OF SAMPLE (split at %s) ===' % mid)
    for lab, v in oos.items():
        for k in ('withNews', 'noNews'):
            s = v[k]
            if s:
                print(f"{lab:<11}{k:<9} n={s['n']:<4} cont={s['continuedPct']}% medMove={s['medianContPct']}%")

    # ---- does the DIRECTION of the overnight news matter on a gap-up? ----
    big_all = [r for r in gap_up if r['gapPct'] >= 0.006]
    dir_split = {}
    for d in ('UP', 'DOWN', 'NEUTRAL'):
        s = summarize([r for r in big_all if r['news'] and r['newsDir'] == d])
        dir_split[d] = s
        if s:
            print(f"big gap-up + {d:<8} news n={s['n']:<3} cont={s['continuedPct']}% medMove={s['medianContPct']}%")
    report['newsDirection'] = dir_split

    # unambiguous: did the gap hold to the close (no stop/target ordering needed)?
    for r in big_all:
        r['heldGain'] = r['contPct'] >= 0.003
    report['bigGapHeldGain'] = {
        'withNews': summarize([r for r in big_all if r['news']]),
        'noNews': summarize([r for r in big_all if not r['news']]),
    }

    # THE STRICT TEST: only material company events count as news.
    print('\n=== GAP-UP >= 0.60%, STRICT (material company news only) ===')
    strict = {}
    for lab, sel in (('material news', lambda r: r['material']),
                     ('other chatter', lambda r: r['news'] and not r['material']),
                     ('no news', lambda r: not r['news'])):
        s = summarize([r for r in big_all if sel(r)])
        strict[lab] = s
        if s:
            print(f"{lab:<15} n={s['n']:<4} cont={s['continuedPct']}% medMove={s['medianContPct']}% "
                  f"hit+0.3={s['touchUp03Pct']}% hit-0.3={s['touchDn03Pct']}%")
    report['strictMaterial'] = strict

    # per index, big gaps with/without news
    for name, rows in per_index.items():
        big_i = [r for r in rows if r['gapPct'] >= 0.006]
        report['gapUpByIndex'][name] = {
            'withNews': summarize([r for r in big_i if r['news']]),
            'noNews': summarize([r for r in big_i if not r['news']]),
        }

    # concrete examples: the largest gap-ups that had news, for manual cross-check
    examples = sorted([r for r in gap_up if r['news']], key=lambda r: -r['gapPct'])[:10]
    report['examples'] = [{'index': e['index'], 'day': e['day'], 'gapPct': pct(e['gapPct']),
                           'contPct': pct(e['contPct']), 'titles': e['newsTitles']} for e in examples]

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(report, open(OUT, 'w', encoding='utf-8'), indent=2)
    print(f'\nsaved -> {OUT}')


if __name__ == '__main__':
    main()
