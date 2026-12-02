#!/usr/bin/env python
"""
research/pipeline/export_frontend.py — build the frontend payload for the OR1 board.

Reads research/pipeline/journal.jsonl (append-only, already recorded) and re-derives each recorded
session's OR1 trades from the FROZEN engine (or1_frozen.evaluate) so the table can show a real
direction per row. Nothing is tuned here — this is a read-only projection of recorded sessions.

Writes public/data/or1_signals.json:
  { status, provisional, sessions[], trades[], definition, readRule }

  status.sessions / status.target  -> "2 / 40"
  provisional -> true until the frozen checkpoint resolves

Usage: python research/pipeline/export_frontend.py
"""
import os, sys, json, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, os.path.join(HERE, '..', 'shadow'))
import pit_universe as PIT   # noqa: E402
import or1_frozen as FZ      # noqa: E402
import or1_shadow as OR      # noqa: E402
import jsonsafe              # noqa: E402

JOURNAL = os.path.join(HERE, 'journal.jsonl')
OUT = os.path.join(ROOT, 'public', 'data', 'or1_signals.json')
TARGET = 40


def not_etf(s):
    u = s.upper()
    return not (u.endswith('BEES') or u.startswith('NIFTY') or 'ETF' in u)


def side_of(direction):
    d = str(direction).upper()
    if d in ('1', '1.0', 'LONG', 'L', 'BUY'):
        return 'BUY'
    if d in ('-1', '-1.0', 'SHORT', 'S', 'SELL'):
        return 'SELL'
    return str(direction).upper()


def minute_label(m):
    return '%02d:%02d' % (int(m) // 60, int(m) % 60)


def main():
    if not os.path.exists(JOURNAL):
        print('no journal at %s' % JOURNAL)
        return 1
    rows = [json.loads(l) for l in open(JOURNAL, encoding='utf-8') if l.strip()]
    rows = sorted(rows, key=lambda r: r['session'])
    recorded = {r['session'] for r in rows}

    ps = PIT.PanelStats()
    bars = PIT.load_session_bars(sorted(recorded)) if recorded else {}

    sessions = []
    trades = []
    for r in rows:
        sess = r['session']
        elig = {s: v for s, v in ps.eligible(sess).items() if not_etf(s)}
        sess_trades = []
        for sym, bl in (bars.get(sess) or {}).items():
            if sym not in elig or len(bl) < 20:
                continue
            t = FZ.evaluate(sym, sess, bl, elig.get(sym))
            if not t:
                continue
            net = float(t['gross_bp']) - OR.COST_PRIMARY
            sess_trades.append({
                'session': sess, 'symbol': sym, 'side': side_of(t.get('direction')),
                'entry': minute_label(t.get('entry_min', 0)),
                'exit': minute_label(t.get('exit_min', 0)),
                'gross_bp': round(float(t['gross_bp']), 2), 'net_bp': round(net, 2),
                'reason': t.get('reason'), 'hold_min': t.get('hold_min'),
            })
        sess_trades.sort(key=lambda x: x['entry'])
        trades.extend(sess_trades)
        o = r['or1']
        sessions.append({
            'session': sess,
            'coverage': r['coverage']['reached'], 'eligible': r['coverage']['eligible'],
            'signals': o.get('signals'),
            'net_exp_bp': round(o['net_exp_bp'], 2) if o.get('net_exp_bp') is not None else None,
            'net_pf': round(o['net_pf'], 3) if isinstance(o.get('net_pf'), (int, float)) else None,
            'positive': o.get('positive_session'),
            'max_symbol_share': round(o['max_symbol_share'], 3) if o.get('max_symbol_share') is not None else None,
            'nifty_move_bp': round(o['nifty_move_bp'], 2) if o.get('nifty_move_bp') is not None else None,
        })

    n_tr = len(trades)
    wins = sum(1 for t in trades if t['net_bp'] > 0)
    payload = {
        'generatedAt': dt.datetime.now().isoformat(timespec='seconds'),
        'status': {'sessions': len(sessions), 'target': TARGET,
                   'label': '%d / %d' % (len(sessions), TARGET)},
        'provisional': True,
        'whyProvisional': 'FROZEN read rule not reached yet. %d trades over %d sessions. '
                          'Not a finding, not a confirmation, and no rule may act on it as if it were.'
                          % (n_tr, len(sessions)),
        'cost_bp': OR.COST_PRIMARY,
        'definition_sha': OR.definition_sha(),
        'definition': {
            'engine': 'OR1 — opening-range imbalance -> continuation',
            'or_window': '09:15-09:45 IST',
            'entry': 'next 1m bar open',
            'target_stop': 'entry +/- 1.0 x OR range (OR midpoint)',
            'time_exit': '15:00', 'new_entry_cutoff': '14:50',
            'independence': 'one signal per symbol per session',
        },
        'readRule': {
            'first_checkpoint': 40, 'terminal_checkpoint': 80,
            'PASS_requires': ['mean session net exp > 0',
                              'session-block bootstrap 95% CI lower > 0',
                              'positive-session % >= 60',
                              'aggregate net @10 bp > 0'],
            'note': 'PRE-DECLARED in research/shadow/OR1_SHADOW_SPEC.md. Fixed before any session was recorded.',
        },
        'sessions': sessions,
        'trades': trades,
        'totals': {'trades': n_tr, 'wins': wins,
                   'net_exp_bp': round(sum(t['net_bp'] for t in trades) / n_tr, 2) if n_tr else None},
        'journal': os.path.relpath(JOURNAL, ROOT).replace('\\', '/'),
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, 'w', encoding='utf-8') as f:
        json.dump(jsonsafe.clean(payload), f, indent=2, default=str)
    print('wrote %s | %d sessions, %d trades' % (os.path.relpath(OUT, ROOT), len(sessions), n_tr))
    for s in sessions:
        print('  %s signals=%s net_exp_bp=%s' % (s['session'], s['signals'], s['net_exp_bp']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
