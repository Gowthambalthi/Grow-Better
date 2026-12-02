#!/usr/bin/env python
"""
research/shadow/fam5_frozen.py — FROZEN five-cell shadow engine (the Family Batch 1 "positives").

The five cells are the ONLY cells with positive trade-weighted net7 in FAMILY BATCH 1. They are
frozen here, byte-for-byte semantics, for SHADOW-ONLY recording on FRESH sessions. This file is
never tuned: no threshold, window, direction or exit may change after any daily result.

Frozen cells and their frozen exits:
  GAP_fade       fam1  | prior-close gap >= 0.75%; first bar (i>=1) closing back through the
                        session open -> fade.            exit = close of 60th bar after entry
  PDL_fail       fam2  | first bar wicking below prior-day low and closing back above -> long.
                                                         exit = close of 60th bar after entry
  LATE_break     fam2  | 09:15-14:00 running high/low; first close beyond after 14:00, direction
                        = break side.                    exit = close of 60th bar after entry
  VWAP_snapback  fam3  | >=2.5x volume climax with |close-VWAP| >= 1.0% -> fade the stretch.
                                                         exit = close of 60th bar after entry
  LUNCH_break    fam11 | 11:30-13:00 range; first close beyond after 13:00, direction = break side.
                                                         exit = session close

Time-window and level-touch logic is delegated to research/lib/levels.py (unit-tested) so the
recurring minute-of-day-vs-bar-index bug cannot recur here.

Usage:
  python research/shadow/fam5_frozen.py --reproduce   # must match FAMILY BATCH 1 counts
  python research/shadow/fam5_frozen.py --sha256      # print this file's hash for the registry
"""
import os, sys, json, math, glob, hashlib, argparse
import numpy as np
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)                                   # pit_universe
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))       # levels
import pit_universe as PIT     # noqa: E402
import levels as L             # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OHLCV = os.path.join(ROOT, 'data', 'ohlcv_1m')
TURNOVER_MIN_CR = 25.0
PRICE_MIN = 100.0
LOOKBACK, MINHIST = 5, 5
COST = 7.0
H60 = 60

CELLS = ['GAP_fade', 'PDL_fail', 'LATE_break', 'VWAP_snapback', 'LUNCH_break']
FAM = {'GAP_fade': 1, 'PDL_fail': 2, 'LATE_break': 2, 'VWAP_snapback': 3, 'LUNCH_break': 11}

# FAMILY BATCH 1 reproduced counts (the fidelity anchor). Do not edit.
EXPECTED = {'GAP_fade': 1016, 'PDL_fail': 2060, 'LATE_break': 1019,
            'VWAP_snapback': 3406, 'LUNCH_break': 5140}


def sha256_self():
    with open(os.path.abspath(__file__), 'rb') as f:
        return hashlib.sha256(f.read()).hexdigest()


def arr(bars):
    """Bar features. Mirrors fam_batch1/fam_engine.arr (frozen)."""
    a = np.array(bars, float)
    o, h, l, c, v = a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]
    m = a[:, 0].astype(int)
    n = len(c)
    stale = (v <= 0) | ((o == h) & (h == l) & (l == c))
    nz = (v > 0).astype(float)
    nz20 = np.full(n, 0.0)
    for i in range(n):
        if i >= 19:
            nz20[i] = nz[i - 19:i + 1].sum()
    tp = (h + l + c) / 3.0
    cv = np.cumsum(tp * v); vv = np.cumsum(v)
    vwap = np.where(vv > 0, cv / np.maximum(vv, 1e-9), np.nan)
    tp2 = np.cumsum(tp * tp * v)
    mean = np.where(vv > 0, cv / np.maximum(vv, 1e-9), np.nan)
    var = np.where(vv > 0, tp2 / np.maximum(vv, 1e-9) - mean * mean, np.nan)
    vsd = np.sqrt(np.maximum(var, 0.0))
    return {'n': n, 'm': m, 'o': o, 'h': h, 'l': l, 'c': c, 'v': v, 'stale': stale,
            'nz20': nz20, 'vwap': vwap, 'vsd': vsd,
            'sums3': np.concatenate([[np.nan, np.nan], v[2:] + v[1:-1] + v[:-2]])}


def signals(X, pdl, pdc, session_open):
    """Yield (cell, signal_index, direction) for the five frozen cells. One first signal per cell."""
    o, h, l, c, m, n = X['o'], X['h'], X['l'], X['c'], X['m'], X['n']
    L.validate_session_minutes(m)
    ok = lambda i: 0 <= i < n and not X['stale'][i] and X['nz20'][i] >= 16  # noqa: E731
    out = []

    # ---- GAP_fade (fam 1) ----
    if pdc:
        gap = L.gap_pct(float(o[0]), float(pdc))
        if gap >= 0.0075:
            i = L.first_close_beyond(c, m, ok, float(o[0]), -1, 0, 1)
            if i is not None:
                out.append(('GAP_fade', i, -1))
        elif gap <= -0.0075:
            i = L.first_close_beyond(c, m, ok, float(o[0]), +1, 0, 1)
            if i is not None:
                out.append(('GAP_fade', i, +1))

    # ---- PDL_fail (fam 2) ----
    if pdl is not None:
        i = L.first_failed_break(h, l, c, m, ok, float(pdl), -1)
        if i is not None:
            out.append(('PDL_fail', i, +1))

    # ---- LATE_break (fam 2): 09:15-14:00 running range, break after 14:00 ----
    wr = L.window_range(h, l, m, L.OPEN_MIN, 840)
    if wr is not None:
        lh, ll = wr[0], wr[1]
        i = L.first_close_beyond(c, m, ok, lh, +1, 840)
        if i is not None:
            out.append(('LATE_break', i, +1))
        i = L.first_close_beyond(c, m, ok, ll, -1, 840)
        if i is not None:
            out.append(('LATE_break', i, -1))

    # ---- VWAP_snapback (fam 3): volume climax + >=1% stretch -> fade ----
    vw = X['vwap']
    for i in range(20, n):
        if not ok(i) or not np.isfinite(vw[i]) or not np.isfinite(X['sums3'][i]):
            continue
        mv = np.nanmedian(X['v'][i - 20:i])
        if mv > 0 and X['sums3'][i] >= 2.5 * mv:
            dev = (c[i] - vw[i]) / vw[i] if vw[i] else 0.0
            if abs(dev) >= 0.01:
                out.append(('VWAP_snapback', i, -1 if dev > 0 else +1))
                break

    # ---- LUNCH_break (fam 11): 11:30-13:00 range, break after 13:00 ----
    wr = L.window_range(h, l, m, 690, 780)
    if wr is not None:
        rh, rl = wr[0], wr[1]
        i = L.first_close_beyond(c, m, ok, rh, +1, 780)
        if i is not None:
            out.append(('LUNCH_break', i, +1))
        i = L.first_close_beyond(c, m, ok, rl, -1, 780)
        if i is not None:
            out.append(('LUNCH_break', i, -1))
    return out


def load_daily(dev):
    daily = defaultdict(dict); bars = defaultdict(dict); keep = set(dev)
    for f in sorted(glob.glob(os.path.join(OHLCV, '*.json'))):
        try:
            j = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        sym = j.get('symbol') or os.path.splitext(os.path.basename(f))[0]
        agg = {}; per = defaultdict(list)
        for cd in j.get('candles', []):
            try:
                day = cd[0][:10]; o, h, l, c, v = map(float, cd[1:6])
            except Exception:
                continue
            a = agg.get(day)
            if a is None:
                agg[day] = [o, h, l, c]
            else:
                a[0] = o if a[0] is None else a[0]; a[1] = max(a[1], h)
                a[2] = min(a[2], l); a[3] = c
            if day in keep:
                per[day].append((int(cd[0][11:13]) * 60 + int(cd[0][14:16]), o, h, l, c, v))
        for day, a in agg.items():
            daily[sym][day] = tuple(a)
        for day, bl in per.items():
            bl.sort(); bars[day][sym] = bl
    return daily, bars


def dev_sessions(ps):
    def present(d):
        return sum(1 for st in ps.stats.values() if d in st)
    complete = [d for d in ps.dense if present(d) >= 0.9 * len(ps.eligible(d))]
    withhist = [d for d in complete if len(ps.prior_sessions(d, lookback=LOOKBACK)) >= MINHIST]
    cut = int(math.ceil(0.7 * len(withhist)))
    dev, locked = withhist[:cut], withhist[cut:]
    assert not any('2026-09-24' <= d <= '2026-09-30' for d in dev), 'LOCKED LEAK'
    return dev, locked


def run():
    ps = PIT.PanelStats()
    dev, locked = dev_sessions(ps)
    print('dev %d | locked %d (NOT read)' % (len(dev), len(locked)))
    daily, bars = load_daily(dev)
    trades = defaultdict(list)
    for d in dev:
        elig = ps.eligible(d, turnover_min_cr=TURNOVER_MIN_CR, lookback=LOOKBACK, min_prior=MINHIST)
        elig = {s: v for s, v in elig.items()
                if not (s.upper().endswith('BEES') or s.upper().startswith('NIFTY') or 'ETF' in s.upper())}
        priors = ps.prior_sessions(d, lookback=LOOKBACK)
        pday = priors[-1] if priors else None
        for sym in sorted(bars.get(d, {})):
            if sym not in elig:
                continue
            bl = bars[d][sym]
            if len(bl) < 80 or float(bl[0][1]) < PRICE_MIN:
                continue
            X = arr(bl)
            dl = daily.get(sym, {})
            pl = dl.get(pday) if pday else None
            pdl = pl[2] if pl else None
            pdc = pl[3] if pl else None
            seen = set()
            for (name, i, side) in signals(X, pdl, pdc, float(bl[0][1])):
                if name in seen:
                    continue
                seen.add(name)
                if FAM[name] == 11:
                    if i + 1 >= X['n']:
                        continue
                    entry, last = X['o'][i + 1], X['n'] - 1
                else:
                    if i + 1 + H60 > X['n'] - 1:
                        continue
                    entry, last = X['o'][i + 1], i + 1 + H60
                if entry <= 0:
                    continue
                gross = L.signed_ret_bp(entry, X['c'][last], side)
                trades[name].append({'session': d, 'symbol': sym, 'dir': side,
                                     'gross': float(gross), 'net7': float(gross - COST)})
    return dev, trades


def stats(recs):
    if not recs:
        return None
    g = np.array([r['gross'] for r in recs]); net = g - COST
    bys = defaultdict(list)
    for r, x in zip(recs, net):
        bys[r['session']].append(x)
    sm = {s: float(np.mean(v)) for s, v in bys.items()}
    a = np.array(list(sm.values()))
    t = float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))) if len(a) >= 2 and a.std(ddof=1) > 0 else None
    return {'trades': len(recs), 'sessions': len(bys), 'symbols': len(set(r['symbol'] for r in recs)),
            'gross_mean_bp': float(g.mean()), 'net_mean_7bp': float(net.mean()),
            'session_mean_bp': float(a.mean()),
            'positive_session_pct': sum(1 for v in sm.values() if v > 0) / len(sm),
            'session_t': t, 'session_net': sm}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--reproduce', action='store_true')
    ap.add_argument('--sha256', action='store_true')
    args = ap.parse_args()
    print('FAM5_FROZEN sha256:', sha256_self())
    if args.sha256:
        return
    dev, trades = run()
    print('\n%-15s %7s %7s %8s %8s %8s %7s %7s' %
          ('cell', 'trades', 'expect', 'gross', 'net7', 'sess_mean', 'sess_t', 'match'))
    all_ok = True
    for k in CELLS:
        s = stats(trades[k])
        if s is None:
            print('%-15s  NO TRADES' % k); all_ok = False; continue
        okmark = 'OK' if s['trades'] == EXPECTED[k] else 'MISMATCH'
        if s['trades'] != EXPECTED[k]:
            all_ok = False
        print('%-15s %7d %7d %8.2f %8.2f %8.2f %7s %7s' %
              (k, s['trades'], EXPECTED[k], s['gross_mean_bp'], s['net_mean_7bp'],
               s['session_mean_bp'], ('%.3f' % s['session_t']) if s['session_t'] is not None else '-', okmark))
    print('\nFIDELITY:', 'ALL PASS (counts reproduce FAMILY BATCH 1)' if all_ok
          else 'FAIL — frozen engine does not reproduce the batch')


if __name__ == '__main__':
    main()
