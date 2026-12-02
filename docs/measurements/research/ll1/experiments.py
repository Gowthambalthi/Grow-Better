#!/usr/bin/env python
"""
research/ll1/experiments.py — LL-1 LEARNING EXPERIMENT DRIVER (§28.6-8, §18).

Runs a predefined, LOGGED set of learning experiments through the LL-1 engine on the
LEARNING block only (DataGate('learning') is the only loader; validation/final are
physically unreachable). Each experiment is summarised (§14), checked for subperiod
stability (§15), compared to a matched-random control (§16), and appended to the
permanent registry (research/framework/registry.jsonl) with the full §18 field set.

Usage:
  python research/ll1/experiments.py --dry-run     # synthetic plumbing check, no registry writes
  python research/ll1/experiments.py               # real LEARNING run (requires data)

Never deletes a row. Losing experiments stay.
"""
import argparse
import collections
import json
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
FRAMEWORK = os.path.join(ROOT, 'research', 'framework')
sys.path.insert(0, HERE)
sys.path.insert(0, FRAMEWORK)

import engine as E          # noqa: E402
import universe as U        # noqa: E402

OUT_DIR = os.path.join(HERE, 'learning')
RESULTS_LOG = os.path.join(HERE, 'learning', 'experiments.jsonl')


def code_hash():
    import hashlib
    h = hashlib.sha256()
    for f in ('engine.py', 'experiments.py', 'universe.py'):
        h.update(open(os.path.join(HERE, f), 'rb').read())
    return h.hexdigest()[:16]


def config_hash(params):
    import hashlib
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]


# ---------------------------------------------------------------------------
# experiment definitions: BASE -> STRICT -> VERY STRICT (original + inverse)
# ---------------------------------------------------------------------------
def build_experiments():
    base = dict(leader_k=50, leader_min=0.0020, lag_min=0.0040, confirm='close_dir',
                window=(10 * 60 + 15, 14 * 60 + 15), min_symbols=200,
                horizons=(1, 3, 5, 10, 15, 30, 60))
    exps = []
    exps.append(('L1-base-original', dict(base)))
    exps.append(('L1-base-inverse', dict(base, invert=True)))
    exps.append(('L1-strict-original', dict(base, leader_k=25, leader_min=0.0035,
                                            lag_min=0.0070)))
    exps.append(('L1-strict-inverse', dict(base, leader_k=25, leader_min=0.0035,
                                           lag_min=0.0070, invert=True)))
    exps.append(('L1-verystrict-original', dict(base, leader_k=25, leader_min=0.0050,
                                                lag_min=0.0100,
                                                window=(10 * 60 + 30, 13 * 60 + 30))))
    exps.append(('L1-broadmedian-original', dict(base, leader_k='median', leader_min=0.0015,
                                                 lag_min=0.0060)))
    return exps


# ---------------------------------------------------------------------------
def matched_random(trades, panel, eligible, h, cost_bp, seed=1):
    """§16 control: same session, same entry time, same direction, same horizon; random
    eligible symbol (never the signal's own symbol). Returns control net expectancy bp."""
    rng = random.Random(seed)
    by_min = {d: {s: {b[0]: b for b in bars} for s, bars in panel[d].items()}
              for d in panel}
    nets = []
    for t in trades:
        day = t['day']
        pool = [s for s in eligible.get(day, set()) if s != t['symbol']]
        if not pool:
            continue
        pick = pool[rng.randrange(len(pool))]
        fb = E.forward_bp(by_min[day].get(pick, {}), t['entry_min'], t['side'], h)
        if fb is None:
            continue
        nets.append(fb - cost_bp)
    if not nets:
        return {'n': 0, 'net_expectancy_bp': None}
    return {'n': len(nets), 'net_expectancy_bp': round(sum(nets) / len(nets), 3)}


def market_residual(trades, panel, h, cost_bp):
    """§17 crude beta residual: subtract the eligible equal-weight market forward return
    over the same window/direction. (Full NIFTY beta is added when NIFTY is in the panel.)"""
    by_min = {d: {s: {b[0]: b for b in bars} for s, bars in panel[d].items()} for d in panel}
    resid = []
    for t in trades:
        day = t['day']
        mkt = [E.forward_bp(bm, t['entry_min'], t['side'], h) for bm in by_min[day].values()]
        mkt = [m for m in mkt if m is not None]
        if not mkt:
            continue
        resid.append(t['fwd_bp'][str(h)] - sum(mkt) / len(mkt))
    if not resid:
        return {'n': 0, 'residual_bp': None}
    return {'n': len(resid), 'residual_bp': round(sum(resid) / len(resid), 3)}


def subperiod_stability(trades, h, cost_bp, k=3):
    days = sorted(set(t['day'] for t in trades))
    if len(days) < k:
        return {'subperiods': 0}
    chunk = len(days) // k
    out = []
    for i in range(k):
        lo = i * chunk
        hi = (i + 1) * chunk if i < k - 1 else len(days)
        ds = set(days[lo:hi])
        nets = [t['fwd_bp'][str(h)] - cost_bp for t in trades if t['day'] in ds]
        out.append({'sessions': len(ds), 'n': len(nets),
                    'net_expectancy_bp': round(sum(nets) / len(nets), 3) if nets else None})
    return {'subperiods': k, 'detail': out}


# ---------------------------------------------------------------------------
def synthetic_panel(days=8, n_syms=60):
    """Plumbing fixture: repeats a lagger-behind-leader pattern across days."""
    import importlib
    st = importlib.import_module('selftest')
    panel = {}
    for i in range(days):
        d = '2026-01-%02d' % (i + 2)
        p = st.make_panel(n_syms=n_syms, lagger='S59', lagger_r5=0.0)
        panel[d] = p['2026-01-02']
    return panel


def turnover_index(sessions):
    """One cheap corpus pass -> {sym: {day: turnover_inr}} for the requested days."""
    want = set(sessions)
    corpus = os.path.join(ROOT, 'data', 'ohlcv_1m')
    turn = {}
    for fn in sorted(os.listdir(corpus)):
        if not fn.endswith('.json'):
            continue
        sym = fn[:-5]
        try:
            d = json.load(open(os.path.join(corpus, fn), encoding='utf-8'))
        except Exception:
            continue
        agg = {}
        for c in d.get('candles') or []:
            day = str(c[0])[:10]
            if day not in want:
                continue
            try:
                agg[day] = agg.get(day, 0.0) + float(c[4]) * float(c[5])
            except Exception:
                continue
        if agg:
            turn[sym] = agg
    return turn


def run_chunked(params, gate, sessions, eligible_all, tag, h_primary=30, cost_bp=7.0,
                chunk=10):
    """Load bars one chunk at a time (bounded memory) and accumulate trades + controls."""
    all_trades = []
    mr_sum = mr_n = resid_sum = resid_n = 0.0
    for i in range(0, len(sessions), chunk):
        ds = sessions[i:i + chunk]
        panel = gate.load_session_bars(ds)
        elig = {d: eligible_all.get(d, set()) for d in ds}
        trades = E.generate(panel, params, eligible=elig)
        all_trades.extend(trades)
        if trades:
            mr = matched_random(trades, panel, elig, h_primary, cost_bp)
            mr_sum += (mr['net_expectancy_bp'] or 0) * mr['n']
            mr_n += mr['n']
            rs = market_residual(trades, panel, h_primary, cost_bp)
            resid_sum += (rs['residual_bp'] or 0) * rs['n']
            resid_n += rs['n']
    summ = E.summarize(all_trades, cost_bp=cost_bp, primary_h=h_primary)
    mr = {'n': int(mr_n), 'net_expectancy_bp': round(mr_sum / mr_n, 3) if mr_n else None}
    beta = {'n': int(resid_n), 'residual_bp': round(resid_sum / resid_n, 3) if resid_n else None}
    stab = subperiod_stability(all_trades, h_primary, cost_bp) if all_trades else {'subperiods': 0}
    return {'tag': tag, 'params': params, 'summary': summ,
            'matched_random': mr, 'beta_residual': beta, 'stability': stab,
            'concentration': {'top_day_share': summ.get('concentration_top_day')}}


def run(params, panel, eligible, tag, h_primary=30, cost_bp=7.0):
    trades = E.generate(panel, params, eligible=eligible)
    summ = E.summarize(trades, cost_bp=cost_bp, primary_h=h_primary)
    if trades:
        mr = matched_random(trades, panel, eligible, h_primary, cost_bp)
        beta = market_residual(trades, panel, h_primary, cost_bp)
        stab = subperiod_stability(trades, h_primary, cost_bp)
    else:
        mr = {'n': 0, 'net_expectancy_bp': None}
        beta = {'n': 0, 'residual_bp': None}
        stab = {'subperiods': 0}
    return {'tag': tag, 'params': params, 'summary': summ,
            'matched_random': mr, 'beta_residual': beta, 'stability': stab,
            'concentration': {'top_day_share': summ.get('concentration_top_day')}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--floor-cr', type=float, default=5.0)
    args = ap.parse_args()

    if args.dry_run:
        panel = synthetic_panel()
        eligible = {d: set(panel[d]) for d in panel}
        sessions = sorted(panel)
        mode = 'DRY-RUN (synthetic, no registry writes)'
    else:
        from gate import DataGate
        gate = DataGate('learning')
        # turnover index over the whole LEARNING calendar (one cheap corpus pass),
        # then bars are loaded one CHUNK at a time so memory stays bounded.
        all_sessions = gate.filter_sessions(gate.session_calendar('1m'))
        print('scanning LEARNING turnover index over %d sessions...' % len(all_sessions))
        turn = turnover_index(all_sessions)
        eligible_all = U.eligible_sets_from_turnover(turn, all_sessions, args.floor_cr)
        sessions = [d for d in all_sessions if len(eligible_all.get(d, ())) >= 200]
        mode = 'LEARNING'

    print('=== LL-1 LEARNING EXPERIMENTS (%s) ===' % mode)
    print('sessions=%d  params fixed in build_experiments()' % len(sessions))
    ch = code_hash()
    out_rows = []
    for tag, params in build_experiments():
        if args.dry_run:
            params = dict(params, min_symbols=20, window=(610, 630),
                          leader_min=min(params.get('leader_min', 0.002), 0.0005),
                          lag_min=min(params.get('lag_min', 0.004), 0.0010))
            r = run(params, panel, eligible, tag)
        else:
            r = run_chunked(params, gate, sessions, eligible_all, tag)
        r['code_hash'] = ch
        r['config_hash'] = config_hash(params)
        out_rows.append(r)
        s = r['summary']
        print('%-24s n=%4d sess=%3d sym=%3d net=%s mr=%s resid=%s conc=%s'
              % (tag, s.get('signals', 0), s.get('sessions', 0), s.get('symbols', 0),
                 s.get('net_expectancy_bp'), r['matched_random'].get('net_expectancy_bp'),
                 r['beta_residual'].get('residual_bp'), s.get('concentration_top_day')))

    os.makedirs(OUT_DIR, exist_ok=True)
    with open(os.path.join(OUT_DIR, 'experiments_last.json'), 'w', encoding='utf-8') as fh:
        json.dump({'mode': mode, 'sessions': sessions, 'code_hash': ch,
                   'runs': out_rows}, fh, indent=1)

    if args.dry_run:
        print('\n(dry-run: results written, registry untouched)')
        return 0

    import registry
    with open(RESULTS_LOG, 'a', encoding='utf-8') as fh:
        for r in out_rows:
            p = r['params']
            row = {
                'strategy_id': 'LL1', 'stage': 'learning',
                'hypothesis': 'cross-sectional leader 5m move + lagging stock catch-up '
                              'predicts continuation in the catch-up direction',
                'data_range': {'start': sessions[0], 'end': sessions[-1]},
                'features': ['leader_5m_return', 'stock_5m_return', 'lag_5m', 'confirm_1m'],
                'parameters': p,
                'entry': 'next 1m open after the 1m confirmation bar',
                'stop': None, 'target': None,
                'time_stop': {'primary_minutes': 30},
                'cost_assumption': {'primary_bp': 7, 'sensitivity_bp': [3, 7, 10]},
                'result': r['summary'],
                'reason_for_change': None, 'parent_experiment': None, 'retained': None,
                'code_hash': r['code_hash'], 'config_hash': r['config_hash'],
                'status': 'LEARNING',
                'version': 'V1', 'leader_definition': p.get('leader_k'),
                'lag_definition': p.get('lag_min'), 'confirmation': p.get('confirm'),
                'gross_result': r['summary'].get('gross_expectancy_bp'),
                'net_result': r['summary'].get('net_expectancy_bp'),
                'matched_random': r['matched_random'], 'beta_residual': r['beta_residual'],
                'stability': r['stability'], 'name': r['tag'],
            }
            row['experiment_id'] = registry.next_experiment_id('LL1')
            registry.log_experiment(row)
            fh.write(json.dumps(r, sort_keys=True) + '\n')
    print('\nregistered %d LL-1 experiments in %s' % (len(out_rows), registry.REGISTRY_PATH))
    return 0


if __name__ == '__main__':
    sys.exit(main())
