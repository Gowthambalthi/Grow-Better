#!/usr/bin/env python
"""
research/mechanism-discovery/run_i1.py

ONE frozen historical test of:

    I1 — OPENING-RANGE IMBALANCE -> CONTINUATION

Frozen definition (research/mechanism-discovery/MECHANISM_DISCOVERY.md, section 7), used exactly:
  - avgTurnoverCr >= 25 (point-in-time, trailing sessions only — amendment #3)
  - OR = 09:15-09:45 IST
  - OR close in top/bottom quartile (frac >= 0.75 long / <= 0.25 short)
  - opening aggressive volume >= 60% one-sided
  - OR_range >= 0.35 x trailing median daily range
  - 5m close outside OR
  - pullback holds outside OR (no 5m close back inside)
  - new 5m extreme beyond the breakout bar
  - entry next 1m bar open, NO new entries after 14:50
  - target = entry +/- 1.0 x OR_range ; stop = OR midpoint ; hard exit 15:00

Costs: 7 bp primary, 3/10 bp sensitivity (round-trip).
Execution: LAST price + estimated half-spread (no quote prices exist) -> "execution estimated".
Intrabar ordering: STOP assumed first when a bar could hit both (conservative).
One signal per symbol per session (the first trigger).

Writes research/mechanism-discovery/i1_results.json
"""
import json, os, glob, random
from collections import defaultdict, Counter

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
OHLCV = os.path.join(ROOT, 'data', 'ohlcv_1m')
AUDIT = os.path.join(ROOT, 'research', 'mechanism-discovery', 'audit.json')
OUT = os.path.join(ROOT, 'research', 'mechanism-discovery', 'i1_results.json')

COST_PRIMARY = 7.0
COST_SENS = [3.0, 10.0]
MIN_PRIOR = 5
LOOKBACK = 20
TURNOVER_MIN_CR = 25.0
OR_QUARTILE = 0.25
ONESHOT = 0.60
RANGE_MULT = 0.35
NO_ENTRY_AFTER = 14 * 60 + 50
EXIT_TIME = 15 * 60


def hhmm_to_min(s):
    h, m = s.split(':')
    return int(h) * 60 + int(m)


def load(dense_set):
    """Stream every symbol file once.
    Returns:
      bars:      sym -> {day -> [(min,o,h,l,c,v), ...]}   (dense days only)
      stats:     sym -> {day -> (turnover_inr, range_pct)} (all days)
    """
    bars = {}
    stats = {}
    files = sorted(glob.glob(os.path.join(OHLCV, '*.json')))
    for f in files:
        try:
            d = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        sym = d.get('symbol') or os.path.splitext(os.path.basename(f))[0]
        per_stats = {}
        per_bars = {}
        agg = {}                       # day -> [n,to,hi,lo,open,close]
        for c in d.get('candles', []):
            try:
                ts, o, h, l, cl, v = c[0], float(c[1]), float(c[2]), float(c[3]), float(c[4]), float(c[5])
            except Exception:
                continue
            day, hm = ts.split(' ')
            a = agg.get(day)
            if a is None:
                agg[day] = [1, cl * v, h, l, o, cl]
            else:
                a[0] += 1; a[1] += cl * v; a[2] = max(a[2], h); a[3] = min(a[3], l); a[5] = cl
            if day in dense_set:
                per_bars.setdefault(day, []).append((hhmm_to_min(hm), o, h, l, cl, v))
        for day, a in agg.items():
            rng = (a[2] - a[3]) / a[4] * 100.0 if a[4] else 0.0
            per_stats[day] = (a[1], rng)
        for day in per_bars:
            per_bars[day].sort()
        stats[sym] = per_stats
        bars[sym] = per_bars
    return bars, stats


def make_5m(one_min):
    out = {}
    for (m, o, h, l, c, v) in one_min:
        b = (m - hhmm_to_min('09:15')) // 5
        if b < 0:
            continue
        k = out.get(b)
        if k is None:
            out[b] = [o, h, l, c, v]
        else:
            k[1] = max(k[1], h); k[2] = min(k[2], l); k[3] = c; k[4] += v
    return out


def evaluate(sym, day, one_min, tr_range):
    or_bars = [b for b in one_min if hhmm_to_min('09:15') <= b[0] < hhmm_to_min('09:45')]
    if len(or_bars) < 20:
        return None
    o_high = max(b[2] for b in or_bars)
    o_low = min(b[3] for b in or_bars)
    o_close = or_bars[-1][4]
    or_open = or_bars[0][1]
    or_range = o_high - o_low
    if or_range <= 0 or or_open <= 0:
        return None
    frac = (o_close - o_low) / or_range
    if frac >= 1 - OR_QUARTILE:
        direction = 1
    elif frac <= OR_QUARTILE:
        direction = -1
    else:
        return None
    sv = 0.0; vv = 0.0
    for (m, o, h, l, c, v) in or_bars:
        vv += v
        if c > o:
            sv += v
        elif c < o:
            sv -= v
    if vv <= 0:
        return None
    onesided = sv / vv
    if direction == 1 and onesided < ONESHOT:
        return None
    if direction == -1 and onesided > -ONESHOT:
        return None
    if (or_range / or_open * 100.0) < RANGE_MULT * tr_range:
        return None

    fivem = make_5m(one_min)
    or_mid = (o_high + o_low) / 2.0
    breakout_b = None; breakout_ext = None
    for b in sorted(fivem):
        if b < 6:
            continue
        o, h, l, c, v = fivem[b]
        if direction == 1 and c > o_high:
            breakout_b, breakout_ext = b, h; break
        if direction == -1 and c < o_low:
            breakout_b, breakout_ext = b, l; break
    if breakout_b is None:
        return None

    trigger_b = None
    n_after = 0
    for b in sorted(fivem):
        if b <= breakout_b:
            continue
        n_after += 1
        o, h, l, c, v = fivem[b]
        if direction == 1 and c <= o_high:
            return None
        if direction == -1 and c >= o_low:
            return None
        if direction == 1 and h > breakout_ext and n_after >= 2:
            trigger_b = b; break
        if direction == -1 and l < breakout_ext and n_after >= 2:
            trigger_b = b; break
    if trigger_b is None:
        return None

    entry_min = hhmm_to_min('09:15') + 5 * (trigger_b + 1)
    if entry_min > NO_ENTRY_AFTER:
        return None
    entry_bar = None
    for b in one_min:
        if b[0] >= entry_min:
            entry_bar = b; break
    if entry_bar is None:
        return None
    entry_min_actual = entry_bar[0]
    entry_px = entry_bar[1]
    target = entry_px + direction * or_range
    stop = or_mid

    exit_px = None; exit_min = None; reason = None
    for b in one_min:
        if b[0] < entry_min_actual:
            continue
        m, o, h, l, c, v = b
        if direction == 1:
            if l <= stop:
                exit_px, exit_min, reason = stop, m, 'stop'; break
            if h >= target:
                exit_px, exit_min, reason = target, m, 'target'; break
        else:
            if h >= stop:
                exit_px, exit_min, reason = stop, m, 'stop'; break
            if l <= target:
                exit_px, exit_min, reason = target, m, 'target'; break
        if m >= EXIT_TIME:
            exit_px, exit_min, reason = c, m, 'time'; break
    if exit_px is None:
        exit_px, exit_min, reason = one_min[-1][4], one_min[-1][0], 'time'

    gross_bp = direction * (exit_px - entry_px) / entry_px * 1e4
    return {
        'symbol': sym, 'day': day, 'direction': direction,
        'entry_min': entry_min_actual, 'exit_min': exit_min, 'reason': reason,
        'entry_px': entry_px, 'exit_px': exit_px,
        'or_range_bp': or_range / entry_px * 1e4,
        'gross_bp': gross_bp, 'net_bp': gross_bp - COST_PRIMARY,
        'hold_min': exit_min - entry_min_actual,
    }


def metrics(net, gross=None):
    n = len(net)
    if n == 0:
        return None
    wins = [x for x in net if x > 0]
    gp = sum(wins); gl = -sum(x for x in net if x < 0)
    pf = (gp / gl) if gl > 0 else (float('inf') if gp > 0 else None)
    out = {'trades': n, 'win_rate': len(wins) / n, 'net_exp_bp': sum(net) / n,
           'net_pf': pf, 'sum_net_bp': sum(net)}
    if gross is not None:
        ggp = sum(x for x in gross if x > 0); ggl = -sum(x for x in gross if x < 0)
        out['gross_exp_bp'] = sum(gross) / n
        out['gross_pf'] = (ggp / ggl) if ggl > 0 else (float('inf') if ggp > 0 else None)
    return out


def block_bootstrap(values, B=5000, seed=20261005):
    if len(values) < 2:
        return (None, None)
    rng = random.Random(seed)
    n = len(values)
    out = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return out[int(0.025 * B)], out[int(0.975 * B)]


def main():
    audit = json.load(open(AUDIT, encoding='utf-8'))
    dense = audit['dense_sessions']
    dense_set = set(dense)
    print('dense sessions', len(dense))
    bars, stats = load(dense_set)
    print('symbols loaded', len(bars))

    trades = []
    per_session = defaultdict(list)
    diag = {'sessions_considered': len(dense), 'sessions_used': 0,
            'sessions_skipped_insufficient_prior': [],
            'symbols_included_per_session': {}, 'signals_by_session': {},
            'sessions_with_zero_signals': []}

    for i, day in enumerate(dense):
        prior = dense[max(0, i - LOOKBACK):i]
        if len(prior) < MIN_PRIOR:
            diag['sessions_skipped_insufficient_prior'].append(day)
            continue
        diag['sessions_used'] += 1
        included = 0
        for sym, per in bars.items():
            if day not in per:
                continue
            tos = []; rngs = []
            for p in prior:
                st = stats.get(sym, {}).get(p)
                if st is not None:
                    tos.append(st[0]); rngs.append(st[1])
            if len(tos) < MIN_PRIOR:
                continue
            mean_to = (sum(tos) / len(tos)) / 1e7
            if mean_to < TURNOVER_MIN_CR:
                continue
            included += 1
            rs = sorted(rngs)
            med_range = rs[len(rs) // 2]
            t = evaluate(sym, day, per[day], med_range)
            if t:
                trades.append(t)
                per_session[day].append(t)
        diag['symbols_included_per_session'][day] = included
        diag['signals_by_session'][day] = len(per_session[day])
        if not per_session[day]:
            diag['sessions_with_zero_signals'].append(day)

    print('trades', len(trades))
    if not trades:
        json.dump({'diag': diag, 'trades': 0}, open(OUT, 'w', encoding='utf-8'), indent=2, default=str)
        return

    gross = [t['gross_bp'] for t in trades]
    net = [t['net_bp'] for t in trades]
    overall = metrics(net, gross)
    for c in COST_SENS:
        s = metrics([g - c for g in gross])
        overall['net_exp_bp_at_%gbp' % c] = s['net_exp_bp']
        overall['net_pf_at_%gbp' % c] = s['net_pf']

    sess = {}
    for d, ts in per_session.items():
        sess[d] = metrics([t['net_bp'] for t in ts], [t['gross_bp'] for t in ts])
    srets = {d: m['net_exp_bp'] for d, m in sess.items() if m}
    pos = sum(1 for v in srets.values() if v > 0)
    lo, hi = block_bootstrap(list(srets.values()))

    by_sym = defaultdict(float)
    for t in trades:
        by_sym[t['symbol']] += t['net_bp']
    total_abs = sum(abs(v) for v in by_sym.values()) or 1.0
    max_sym_share = max(abs(v) for v in by_sym.values()) / total_abs
    pos_sorted = sorted(net, reverse=True)
    gross_profit = sum(x for x in pos_sorted if x > 0) or 1.0
    top10 = sum(pos_sorted[:10]) / gross_profit
    by_hour = Counter(t['entry_min'] // 60 for t in trades)
    reasons = Counter(t['reason'] for t in trades)
    holds = [t['hold_min'] for t in trades]

    res = {
        'mechanism': 'I1 opening-range imbalance -> continuation (FROZEN)',
        'cost_primary_bp': COST_PRIMARY,
        'execution': 'LAST price + estimated half-spread (no quote prices); execution estimated',
        'point_in_time_filter': True,
        'lookback_sessions': LOOKBACK, 'min_prior_sessions': MIN_PRIOR,
        'baseline_note': 'trailing mean daily turnover + trailing median daily range from PRIOR dense sessions only',
        'overall': overall,
        'sessions_used': diag['sessions_used'],
        'session_metrics': sess,
        'session_returns_bp': srets,
        'positive_sessions': pos, 'pct_positive_sessions': pos / max(1, len(srets)),
        'mean_session_ret_bp': sum(srets.values()) / max(1, len(srets)),
        'median_session_ret_bp': sorted(srets.values())[len(srets) // 2] if srets else None,
        'worst_session': min(srets.items(), key=lambda kv: kv[1]) if srets else None,
        'best_session': max(srets.items(), key=lambda kv: kv[1]) if srets else None,
        'session_block_bootstrap_95ci': [lo, hi],
        'max_symbol_share': max_sym_share, 'distinct_symbols': len(by_sym),
        'top10_trade_share_of_gross_profit': top10,
        'entry_hour_counts': dict(sorted(by_hour.items())),
        'exit_reasons': dict(reasons),
        'mean_hold_min': sum(holds) / len(holds),
        'diag': diag,
    }
    json.dump(res, open(OUT, 'w', encoding='utf-8'), indent=2, default=str)

    print('\n=== I1 overall ===')
    print(json.dumps(overall, indent=2, default=str))
    print('sessions used %d / %d' % (diag['sessions_used'], len(dense)))
    print('positive sessions %d/%d (%.1f%%)' % (pos, len(srets), 100 * pos / max(1, len(srets))))
    print('mean session ret %.3f bp | median %.3f bp' % (
        sum(srets.values()) / max(1, len(srets)),
        sorted(srets.values())[len(srets) // 2] if srets else 0))
    print('worst', min(srets.items(), key=lambda kv: kv[1]) if srets else None)
    print('best', max(srets.items(), key=lambda kv: kv[1]) if srets else None)
    print('session-block bootstrap 95%% CI', [round(lo, 3) if lo is not None else None,
                                              round(hi, 3) if hi is not None else None])
    print('max symbol share %.3f | distinct symbols %d' % (max_sym_share, len(by_sym)))
    print('top10 trade share of gross profit %.3f' % top10)
    print('entry hours', dict(sorted(by_hour.items())))
    print('exit reasons', dict(reasons), 'mean hold %.1f min' % (sum(holds) / len(holds)))
    print('written', OUT)


if __name__ == '__main__':
    main()
