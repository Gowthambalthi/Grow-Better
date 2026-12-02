"""Complete BUY/SELL call book for the most recent traded session, with performance.

Reads the REAL recorded books — nothing here re-simulates or invents a price:

  data/live_history_board.json   the closed-call board (every call, its entry/stop/
                                 target/exit, verdict and reason)
  data/trade_log_mae_mfe.json    the trade log (gross/net PnL and R, MAE/MFE, hold)
  data/live_strategy_board.json  the board's own per-strategy performance and tier net

and writes:

  docs/measurements/reports/live_calls_<date>.csv    one row per call
  docs/measurements/reports/live_calls_<date>.json   the complete artifact, every field preserved
  docs/measurements/reports/live_calls_<date>.md     a readable report, per-call and per-strategy

Usage:  python scripts/liveCallBookReport.py [--date YYYY-MM-DD]
"""
import argparse
import csv
import io
import json
import pathlib
from collections import Counter, defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
OUT = ROOT / 'data' / 'reports'   # generated output (was reports/ until the 2026-10-27 cleanup)

HISTORY = DATA / 'live_history_board.json'
TRADELOG = DATA / 'trade_log_mae_mfe.json'
BOARD = DATA / 'live_strategy_board.json'


def load(path, default):
    if not path.exists():
        return default
    with io.open(path, encoding='utf-8') as fh:
        return json.load(fh)


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def held_minutes(rec):
    if rec.get('heldMin') is not None:
        return num(rec['heldMin'])
    ms = num(rec.get('heldMs'))
    return None if ms is None else ms / 60000.0


def pick(a, b):
    """Prefer the board's own figure; fall back to the matched trade-log row. The board
    only computes a net figure for the rows it rebuilt, so for most calls the trade log
    is the only place net-of-cost PnL exists."""
    return a if a is not None else b


def classify(net_pct):
    if net_pct is None:
        return 'UNKNOWN'
    if net_pct > 0:
        return 'WIN'
    if net_pct < 0:
        return 'LOSS'
    return 'FLAT'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--date', default=None)
    args = ap.parse_args()

    hist = load(HISTORY, {'history': []}).get('history', [])
    if not hist:
        raise SystemExit('no call history found in %s' % HISTORY)
    date = args.date or load(HISTORY, {}).get('date') or hist[0]['date']
    calls = [h for h in hist if h.get('date') == date]
    if not calls:
        raise SystemExit('no calls for %s' % date)

    log = [t for t in load(TRADELOG, []) if t.get('date') == date]
    board = load(BOARD, {})

    # Index the trade log so gross/net R and the hold time join onto the board rows.
    # The board is authoritative for the call; the log only supplies extra measures.
    by_key = defaultdict(list)
    for t in log:
        by_key[(t.get('symbol'), t.get('strategyId'), num(t.get('entryPrice')))].append(t)

    rows = []
    matched = 0
    for c in calls:
        key = (c.get('symbol'), c.get('strategyId'), num(c.get('entryPrice')))
        cands = by_key.get(key, [])
        t = cands.pop(0) if cands else None
        if t:
            matched += 1
        entry = num(c.get('entryPrice'))
        target = num(c.get('target1'))
        stop = num(c.get('stopLoss'))
        # net-of-cost numbers: board first, trade log second (it carries all 153)
        realized_pct = pick(num(c.get('realizedPnLPct')), num(t.get('grossPnLPct')) if t else None)
        net_pct = pick(num(c.get('netPnLPct')), num(t.get('netPnLPct')) if t else None)
        realized_r = pick(num(c.get('realizedR')), num(t.get('grossR')) if t else None)
        net_r = pick(num(c.get('netR')), num(t.get('netR')) if t else None)
        mae_pct = pick(num(c.get('maePct')), num(t.get('maePct')) if t else None)
        mfe_pct = pick(num(c.get('mfePct')), num(t.get('mfePct')) if t else None)
        mae_r = pick(num(c.get('maeR')), num(t.get('maeR')) if t else None)
        mfe_r = pick(num(c.get('mfeR')), num(t.get('mfeR')) if t else None)
        rows.append({
            'date': c.get('date'),
            'time_ist': c.get('time'),
            'symbol': c.get('symbol'),
            'side': c.get('action'),
            'strategy_id': c.get('strategyId'),
            'strategy_name': c.get('strategyName'),
            'category': c.get('category'),
            'entry': entry,
            'stop': stop,
            'target1': target,
            'exit': num(c.get('exitPrice')),
            'status': c.get('status'),
            'verdict': c.get('verdict'),
            'reason': c.get('reason'),
            'realized_pct': realized_pct,
            'net_pct': net_pct,
            'realized_R': realized_r,
            'net_R': net_r,
            'mae_pct': mae_pct,
            'mfe_pct': mfe_pct,
            'mae_R': mae_r,
            'mfe_R': mfe_r,
            'net_source': 'board' if c.get('netPnLPct') is not None else ('trade_log' if t else None),
            'held_min': pick(held_minutes(c), held_minutes(t) if t else None),
            'risk_pct': None if not entry or stop is None else abs(entry - stop) / entry * 100.0,
            'reward_pct': None if not entry or target is None else abs(target - entry) / entry * 100.0,
            'outcome': classify(net_pct),
            'log_gross_pct': num(t.get('grossPnLPct')) if t else None,
            'log_gross_R': num(t.get('grossR')) if t else None,
            'log_net_R': num(t.get('netR')) if t else None,
            'in_trade_log': bool(t),
            'net_measurable': net_pct is not None,
        })

    rows.sort(key=lambda r: (r['time_ist'] or '', r['symbol'] or ''))

    # ---- summaries -----------------------------------------------------------
    def summarise(rs):
        ws = [r for r in rs if r['outcome'] == 'WIN']
        ls = [r for r in rs if r['outcome'] == 'LOSS']
        fl = [r for r in rs if r['outcome'] == 'FLAT']
        netR = sum(r['net_R'] or 0.0 for r in rs)
        netp = sum(r['net_pct'] or 0.0 for r in rs)
        done = len(ws) + len(ls)
        return {
            'calls': len(rs),
            'wins': len(ws),
            'losses': len(ls),
            'flat': len(fl),
            'net_win_rate_pct': round(100.0 * len(ws) / done, 2) if done else None,
            'sum_net_R': round(netR, 2),
            'sum_net_pct': round(netp, 2),
            'avg_net_pct': round(netp / len(rs), 3) if rs else None,
            'target_hits': sum(1 for r in rs if r['status'] == 'CLOSED_TARGET_HIT'),
            'stop_hits': sum(1 for r in rs if r['status'] == 'CLOSED_SL_HIT'),
        }

    by_strategy = {}
    for r in rows:
        by_strategy.setdefault(r['strategy_id'], []).append(r)
    by_category = {}
    for r in rows:
        by_category.setdefault(r['category'], []).append(r)

    gross = [r['realized_pct'] for r in rows if r['realized_pct'] is not None]
    net = [r['net_pct'] for r in rows if r['net_pct'] is not None]
    artifact = {
        'date': date,
        'gross_vs_net': {
            'gross_positive_calls': sum(1 for x in gross if x > 0),
            'net_positive_calls': sum(1 for x in net if x > 0),
            'sum_gross_pct': round(sum(gross), 2),
            'sum_net_pct': round(sum(net), 2),
            'cost_drag_pct_points': round(sum(gross) - sum(net), 2),
            'avg_cost_per_call_pct': round((sum(gross) - sum(net)) / len(rows), 3) if rows else None,
        },
        'source': {
            'board': str(HISTORY.relative_to(ROOT)),
            'trade_log': str(TRADELOG.relative_to(ROOT)),
            'strategy_board': str(BOARD.relative_to(ROOT)),
            'note': 'Real recorded calls. entryPrice/exitPrice are the prices the book '
                    'recorded at call time and at exit; nothing is re-simulated.',
        },
        'totals': summarise(rows),
        'by_side': {s: summarise([r for r in rows if r['side'] == s])
                    for s in sorted({r['side'] for r in rows})},
        'by_strategy': {k: summarise(v) for k, v in sorted(by_strategy.items())},
        'by_category': {k: summarise(v) for k, v in sorted(by_category.items())},
        'by_status': dict(Counter(r['status'] for r in rows)),
        'by_verdict': dict(Counter(r['verdict'] for r in rows)),
        'reconciliation': {
            'calls_on_board': len(rows),
            'rows_in_trade_log': len(log),
            'calls_matched_to_trade_log': matched,
            'calls_without_log_row': len(rows) - matched,
        },
        'board_reported': {
            'dailyNet': board.get('dailyNet'),
            'tierNet': board.get('tierNet'),
            'strategyPerformance': board.get('strategyPerformance'),
            'costBasis': board.get('costBasis'),
            'gateStatus': board.get('gateStatus'),
            'timestamp': board.get('timestamp'),
        },
        'calls': rows,
    }

    OUT.mkdir(exist_ok=True)
    stem = 'live_calls_%s' % date
    with io.open(OUT / (stem + '.json'), 'w', encoding='utf-8') as fh:
        json.dump(artifact, fh, indent=1, ensure_ascii=False)

    cols = list(rows[0].keys())
    with io.open(OUT / (stem + '.csv'), 'w', encoding='utf-8', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        for r in rows:
            w.writerow(r)

    # ---- readable report -----------------------------------------------------
    t = artifact['totals']
    L = []
    L.append('# Complete call book — %s\n' % date)
    L.append('Every BUY/SELL call recorded for the session, with how it performed. '
             'Real recorded prices; nothing re-simulated.\n')
    L.append('## Session totals\n')
    L.append('| calls | wins | losses | flat | net win rate | Σ net R | Σ net % | avg net % | target hits | stop hits |')
    L.append('|---|---|---|---|---|---|---|---|---|---|')
    L.append('| %d | %d | %d | %d | %s | %+.2f | %+.2f | %+.3f | %d | %d |\n' % (
        t['calls'], t['wins'], t['losses'], t['flat'],
        ('%.2f%%' % t['net_win_rate_pct']) if t['net_win_rate_pct'] is not None else '—',
        t['sum_net_R'], t['sum_net_pct'], t['avg_net_pct'] or 0.0,
        t['target_hits'], t['stop_hits']))

    L.append('## By side\n')
    L.append('| side | calls | wins | losses | net win rate | Σ net R | Σ net % |')
    L.append('|---|---|---|---|---|---|---|')
    for k, v in artifact['by_side'].items():
        L.append('| %s | %d | %d | %d | %s | %+.2f | %+.2f |' % (
            k, v['calls'], v['wins'], v['losses'],
            ('%.1f%%' % v['net_win_rate_pct']) if v['net_win_rate_pct'] is not None else '—',
            v['sum_net_R'], v['sum_net_pct']))
    L.append('')

    L.append('## By strategy\n')
    L.append('| strategy | category | calls | wins | losses | net win rate | Σ net R | Σ net % |')
    L.append('|---|---|---|---|---|---|---|---|')
    for k, v in sorted(artifact['by_strategy'].items(), key=lambda kv: kv[1]['sum_net_R'], reverse=True):
        cat = by_strategy[k][0]['category']
        L.append('| %s | %s | %d | %d | %d | %s | %+.2f | %+.2f |' % (
            k, cat, v['calls'], v['wins'], v['losses'],
            ('%.1f%%' % v['net_win_rate_pct']) if v['net_win_rate_pct'] is not None else '—',
            v['sum_net_R'], v['sum_net_pct']))
    L.append('')

    gv = artifact['gross_vs_net']
    L.append('## Gross vs net — what the costs took\n')
    L.append('| | calls positive | Σ % |')
    L.append('|---|---|---|')
    L.append('| gross (before costs) | %d / %d | %+.2f |' % (
        gv['gross_positive_calls'], len(rows), gv['sum_gross_pct']))
    L.append('| net (after costs) | %d / %d | %+.2f |' % (
        gv['net_positive_calls'], len(rows), gv['sum_net_pct']))
    L.append('| **cost drag** | **%d calls flipped** | **%.2f pp** (%.3f pp per call) |' % (
        gv['gross_positive_calls'] - gv['net_positive_calls'],
        gv['cost_drag_pct_points'], gv['avg_cost_per_call_pct'] or 0.0))
    L.append('')
    L.append('The book is negative **before** costs (Σ gross %+.2f%%), so the drag is not the '
             'only problem — but it is %.2f points of it, and it flips %d calls from green to red.\n'
             % (gv['sum_gross_pct'], gv['cost_drag_pct_points'],
                gv['gross_positive_calls'] - gv['net_positive_calls']))

    L.append('## Careful: this is not the number the board displays\n')
    dn = artifact['board_reported'].get('dailyNet') or {}
    tn = artifact['board_reported'].get('tierNet') or {}
    L.append('- the board\'s `dailyNet` reports **%s total calls, %s positive**' % (
        dn.get('totalCalls'), dn.get('positiveCalls')))
    L.append('- this measured book counts **%d calls, %d net-positive**' % (
        len(rows), gv['net_positive_calls']))
    L.append('- the board\'s `tierNet` reports **%s** — that figure covers only the %s still-open '
             'tier positions, not the closed book'
             % (tn.get('totalR'), tn.get('counts')))
    L.append('- the difference is gross vs net and open vs closed. Both numbers are real; they are '
             'not the same statistic, and only this file measures every closed call net of cost.\n')

    L.append('## By exit status\n')
    for k, v in sorted(artifact['by_status'].items(), key=lambda kv: -kv[1]):
        L.append('- `%s`: %d' % (k, v))
    L.append('')

    L.append('## Every call\n')
    L.append('| # | time | symbol | side | strategy | entry | stop | target | exit | status | '
             'realized % | net % | net R | MFE % | MAE % | held min |')
    L.append('|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|')
    for i, r in enumerate(rows, 1):
        def f(v, d=2):
            return '—' if v is None else ('%.*f' % (d, v))
        L.append('| %d | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            i, r['time_ist'], r['symbol'], r['side'], r['strategy_id'],
            f(r['entry']), f(r['stop']), f(r['target1']), f(r['exit']),
            r['status'].replace('CLOSED_', '') if r['status'] else '—',
            f(r['realized_pct']), f(r['net_pct']), f(r['net_R'], 2),
            f(r['mfe_pct']), f(r['mae_pct']), f(r['held_min'], 1)))
    L.append('')

    rc = artifact['reconciliation']
    L.append('## Reconciliation\n')
    L.append('- calls on the closed-call board: **%d**' % rc['calls_on_board'])
    L.append('- rows in the trade log for the same date: **%d**' % rc['rows_in_trade_log'])
    L.append('- matched 1:1 to a trade-log row: **%d**' % rc['calls_matched_to_trade_log'])
    L.append('- board calls with no trade-log row: **%d** '
             '(booking/rebuild rows the trade log does not carry)' % rc['calls_without_log_row'])
    L.append('')

    with io.open(OUT / (stem + '.md'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(L))

    # ---- html (same content, readable in a browser) -------------------------
    def fmt(v, d=2):
        return '—' if v is None else ('%.*f' % (d, v))

    def cls(v):
        if v is None:
            return ''
        return 'win' if v > 0 else ('loss' if v < 0 else '')

    H = ['<!doctype html><html><head><meta charset="utf-8">',
         '<title>Call book %s</title>' % date,
         '<style>',
         'body{font:13px/1.5 system-ui,Segoe UI,sans-serif;margin:24px;color:#e8e8ea;background:#14161a}',
         'h1{font-size:20px;margin:0 0 4px}h2{font-size:15px;margin:26px 0 8px;color:#c9cdd6}',
         'table{border-collapse:collapse;width:100%;margin:8px 0 18px}',
         'th,td{padding:4px 7px;border-bottom:1px solid #2a2e36;text-align:right;white-space:nowrap}',
         'th{background:#1e222a;text-align:right;position:sticky;top:0}',
         'td.l,th.l{text-align:left}',
         '.win{color:#5fd38a;font-weight:600}.loss{color:#ff7a7a}',
         '.big{font-size:15px}tr:hover td{background:#1a1e25}',
         '.note{color:#9aa2b1;max-width:900px}',
         '</style></head><body>']
    H.append('<h1>Complete call book — %s</h1>' % date)
    H.append('<p class="note">Every BUY/SELL call recorded for the session with how it performed. '
             'Real recorded prices; nothing re-simulated. Net figures are after the board\'s own '
             'cost model (%s).</p>' % (artifact['board_reported'].get('costBasis') or {}).get('label', ''))
    H.append('<h2>Session totals</h2><table class="big"><tr><th class="l">calls</th><th>wins</th>'
             '<th>losses</th><th>net win rate</th><th>Σ net R</th><th>Σ net %</th>'
             '<th>target hits</th><th>stop hits</th></tr>')
    H.append('<tr><td class="l">%d</td><td class="win">%d</td><td class="loss">%d</td><td>%s</td>'
             '<td class="%s">%+.2f</td><td class="%s">%+.2f</td><td>%d</td><td>%d</td></tr></table>'
             % (t['calls'], t['wins'], t['losses'],
                ('%.2f%%' % t['net_win_rate_pct']) if t['net_win_rate_pct'] is not None else '—',
                cls(t['sum_net_R']), t['sum_net_R'], cls(t['sum_net_pct']), t['sum_net_pct'],
                t['target_hits'], t['stop_hits']))

    H.append('<h2>By strategy (net)</h2><table><tr><th class="l">strategy</th><th class="l">category</th>'
             '<th>calls</th><th>wins</th><th>losses</th><th>net win rate</th><th>Σ net R</th><th>Σ net %</th></tr>')
    for k, v in sorted(artifact['by_strategy'].items(), key=lambda kv: kv[1]['sum_net_R'], reverse=True):
        H.append('<tr><td class="l">%s</td><td class="l">%s</td><td>%d</td><td class="win">%d</td>'
                 '<td class="loss">%d</td><td>%s</td><td class="%s">%+.2f</td><td class="%s">%+.2f</td></tr>'
                 % (k, by_strategy[k][0]['category'], v['calls'], v['wins'], v['losses'],
                    ('%.1f%%' % v['net_win_rate_pct']) if v['net_win_rate_pct'] is not None else '—',
                    cls(v['sum_net_R']), v['sum_net_R'], cls(v['sum_net_pct']), v['sum_net_pct']))
    H.append('</table>')

    H.append('<h2>Gross vs net</h2><table><tr><th class="l"></th><th>calls positive</th><th>Σ %</th></tr>')
    H.append('<tr><td class="l">gross (before costs)</td><td>%d / %d</td><td>%+.2f</td></tr>'
             % (gv['gross_positive_calls'], len(rows), gv['sum_gross_pct']))
    H.append('<tr><td class="l">net (after costs)</td><td>%d / %d</td><td>%+.2f</td></tr>'
             % (gv['net_positive_calls'], len(rows), gv['sum_net_pct']))
    H.append('<tr><td class="l"><b>cost drag</b></td><td><b>%d calls flipped</b></td>'
             '<td><b>%.2f pp</b></td></tr></table>' % (
                 gv['gross_positive_calls'] - gv['net_positive_calls'], gv['cost_drag_pct_points']))

    H.append('<h2>Every call</h2><table><tr><th>#</th><th class="l">time</th><th class="l">symbol</th>'
             '<th class="l">side</th><th class="l">strategy</th><th>entry</th><th>stop</th><th>target</th>'
             '<th>exit</th><th class="l">status</th><th>realized %</th><th>net %</th><th>net R</th>'
             '<th>MFE %</th><th>MAE %</th><th>held min</th></tr>')
    for i, r in enumerate(rows, 1):
        H.append('<tr><td>%d</td><td class="l">%s</td><td class="l">%s</td><td class="l">%s</td>'
                 '<td class="l">%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="l">%s</td>'
                 '<td class="%s">%s</td><td class="%s">%s</td><td class="%s">%s</td>'
                 '<td>%s</td><td>%s</td><td>%s</td></tr>'
                 % (i, r['time_ist'], r['symbol'], r['side'], r['strategy_id'],
                    fmt(r['entry']), fmt(r['stop']), fmt(r['target1']), fmt(r['exit']),
                    (r['status'] or '').replace('CLOSED_', ''),
                    cls(r['realized_pct']), fmt(r['realized_pct']),
                    cls(r['net_pct']), fmt(r['net_pct']),
                    cls(r['net_R']), fmt(r['net_R']),
                    fmt(r['mfe_pct']), fmt(r['mae_pct']), fmt(r['held_min'], 1)))
    H.append('</table></body></html>')
    with io.open(OUT / (stem + '.html'), 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(H))

    print('date %s: %d calls (%d matched to the trade log)' % (date, len(rows), matched))
    print('  wins %d / losses %d / flat %d -> net win rate %s' % (
        t['wins'], t['losses'], t['flat'],
        ('%.2f%%' % t['net_win_rate_pct']) if t['net_win_rate_pct'] is not None else 'n/a'))
    print('  sum net R %+.2f   sum net %% %+.2f   avg net %% %+.3f' % (
        t['sum_net_R'], t['sum_net_pct'], t['avg_net_pct'] or 0.0))
    print('  wrote:')
    for ext in ('csv', 'json', 'md', 'html'):
        p = OUT / (stem + '.' + ext)
        print('    %s  (%d bytes)' % (p.relative_to(ROOT), p.stat().st_size))


if __name__ == '__main__':
    main()
