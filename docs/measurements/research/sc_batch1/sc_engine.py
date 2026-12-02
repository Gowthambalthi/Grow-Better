#!/usr/bin/env python
"""
research/sc_batch1/sc_engine.py — SC BATCH 1: 20 frozen scalping mechanisms (SC01-SC20).

Normal NSE cash equities. Development segment only (locked sessions are never read).
Implements SC_BATCH1_SPEC.md. Writes registry.jsonl (20 trials), results.json, report.

Usage: python research/sc_batch1/sc_engine.py [--plans=SC01,SC02] [--maxsecs=N]
"""
import os, sys, json, math, random, time, argparse
import numpy as np
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'shadow'))
import pit_universe as PIT          # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OUT = HERE
REG = os.path.join(OUT, 'registry.jsonl')
SPLIT = os.path.join(OUT, 'split.json')

TURNOVER_MIN_CR = 25.0
PRICE_MIN = 100.0
COST_PRIMARY = 7.0
COST_SENS = [3.0, 10.0]
MAX_RISK_PCT = 0.010
TIME_STOP = 10
COOLDOWN = 5
FIRE_FLAG = 0.02
PREFLIGHT_STOP_MIN_BP = 25.0
LOOKBACK, MINHIST = 5, 5
DEFAULT_WINDOW = (9 * 60 + 35, 14 * 60 + 45)
WINDOWS = {'SC14': (9 * 60 + 25, 10 * 60 + 15), 'SC15': (9 * 60 + 30, 10 * 60 + 30)}
FAMILY = {
 'SC01': 'extension fade', 'SC02': 'extension fade', 'SC03': 'extension fade',
 'SC18': 'extension fade', 'SC19': 'extension fade',
 'SC04': 'impulse pullback', 'SC07': 'impulse pullback', 'SC08': 'impulse pullback',
 'SC09': 'impulse pullback', 'SC10': 'impulse pullback', 'SC11': 'impulse pullback',
 'SC20': 'impulse pullback',
 'SC05': 'compression breakout', 'SC06': 'compression breakout', 'SC12': 'compression breakout',
 'SC13': 'compression breakout',
 'SC14': 'gap', 'SC15': 'gap',
 'SC16': 'failed breakout', 'SC17': 'failed breakout',
}


def roll(arr, w, fn):
    n = len(arr); out = np.full(n, np.nan)
    if n <= w:
        return out
    sw = np.lib.stride_tricks.sliding_window_view(arr, w)
    out[w:] = fn(sw, axis=1)[:n - w]
    return out


def build_ctx(bars):
    a = np.array(bars, dtype=float)
    m = a[:, 0].astype(int); o = a[:, 1]; h = a[:, 2]; l = a[:, 3]; c = a[:, 4]; v = a[:, 5]
    n = len(c)
    x = {'n': n, 'm': m, 'o': o, 'h': h, 'l': l, 'c': c, 'v': v}
    x['rng'] = np.maximum(h - l, 1e-12)
    for k in (1, 3, 5, 15):
        r = np.full(n, np.nan); r[k:] = c[k:] / c[:-k] - 1; x['roc%d' % k] = r
    x['atr14'] = roll(h - l, 14, np.mean)
    x['medvol20'] = roll(v, 20, np.median)
    sums3 = np.full(n, np.nan); sums3[2:] = v[2:] + v[1:-1] + v[:-2]
    x['sums3'] = sums3
    x['med3vol20'] = roll(sums3, 20, np.median)
    x['medv3n20'] = roll(v, 20, np.median)
    for w in (10, 20):
        x['hi%d' % w] = roll(h, w, np.max); x['lo%d' % w] = roll(l, w, np.min)
    x['medrng20'] = roll(h - l, 20, np.median)
    tp = (h + l + c) / 3.0
    cv = np.cumsum(tp * v); vv = np.cumsum(v)
    x['vwap'] = np.where(vv > 0, cv / np.maximum(vv, 1e-9), np.nan)
    # causal 20-bar nonzero-volume count (>=16 check at bar i uses bars [i-19, i])
    nz = (v > 0).astype(int)
    x['nz20'] = roll(nz, 20, np.sum)
    x['stale'] = (v <= 0) | ((o == h) & (h == l) & (l == c))
    return x


def ok_bar(x, i):
    return (i >= 20 and i < x['n'] - 2 and not x['stale'][i]
            and np.isfinite(x['medvol20'][i]) and x['nz20'][i] >= 16)


def add_five_min(x):
    """Attach causal 5m aggregates (from the last COMPLETED 5m bar) to an existing ctx."""
    n = x['n']; m = x['m']
    base = 9 * 60 + 15
    buck = (m - base) // 5
    five_roc = np.full(n, np.nan); five_rng = np.full(n, np.nan)
    # map each 5m bucket to (o,h,l,c) then compute roc of completed buckets
    agg = {}
    for i in range(n):
        b = buck[i]
        if b < 0:
            continue
        if b not in agg:
            agg[b] = [x['o'][i], x['h'][i], x['l'][i], x['c'][i]]
        else:
            a = agg[b]; a[1] = max(a[1], x['h'][i]); a[2] = min(a[2], x['l'][i]); a[3] = x['c'][i]
    bs = sorted(agg)
    closes = {b: agg[b][3] for b in bs}
    ranges = {b: agg[b][1] - agg[b][2] for b in bs}
    for i in range(n):
        b = buck[i]
        # last completed 5m bar is bucket b-1
        if (b - 1) in closes and (b - 4) in closes:
            five_roc[i] = closes[b - 1] / closes[b - 4] - 1
        prev = [ranges[k] for k in (b - 2, b - 3, b - 4, b - 5, b - 6, b - 7, b - 8, b - 9, b - 10, b - 11) if k in ranges]
        if (b - 1) in ranges and len(prev) >= 5:
            five_rng[i] = ranges[b - 1] / (np.median(prev) or 1e-9)
    x['five_roc'] = five_roc; x['five_rng'] = five_rng
    return x


# ---------------------------------------------------------------- plan setups
# Each yields (setup_i, direction, trig, stop_spec)
# trig: ('cb', level) close below | ('ca', level) close above | ('bm',) | ('bem',)
# stop_spec: ('fixed', px) | ('max_high', start_i) | ('min_low', start_i)

def p_SC01(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (x['roc3'][i] >= 0.006 and np.isfinite(x['med3vol20'][i])):
            continue
        if x['sums3'][i] < 2.0 * x['med3vol20'][i]:
            continue
        if not (x['c'][i] >= x['lo20'][i] + 1.5 * x['atr14'][i] if np.isfinite(x['lo20'][i]) and np.isfinite(x['atr14'][i]) else False):
            continue
        body = abs(x['c'][i] - x['o'][i]) / x['rng'][i]
        uw = (x['h'][i] - max(x['o'][i], x['c'][i])) / x['rng'][i]
        if not (body <= 0.35 or uw >= 0.40):
            continue
        if not (np.isfinite(x['roc15'][i]) and x['roc15'][i] >= -0.003):
            continue
        out.append((i, -1, ('cb', x['l'][i]), ('max_high', i - 2)))
    return out


def p_SC02(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['vwap'][i]) and x['c'][i] >= x['vwap'][i] * 1.010):
            continue
        if not (np.isfinite(x['med3vol20'][i]) and x['sums3'][i] >= 2.5 * x['med3vol20'][i]):
            continue
        if not (x['roc3'][i] >= 0.004):
            continue
        if not (np.isfinite(x['hi10'][i]) and x['h'][i] >= x['hi10'][i]):
            continue
        if not (x['c'][i] <= (x['h'][i] + x['l'][i]) / 2):
            continue
        mid = (x['h'][i] + x['l'][i]) / 2
        out.append((i, -1, ('cb', mid), ('fixed', x['h'][i])))
    return out


def p_SC03(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['vwap'][i]) and x['l'][i] <= x['vwap'][i] * 0.995):
            continue
        if not (x['roc3'][i] <= -0.004):
            continue
        if not (np.isfinite(x['med3vol20'][i]) and x['sums3'][i] >= 1.8 * x['med3vol20'][i]):
            continue
        if not (x['c'][i] > x['vwap'][i]):          # reclaim candle
            continue
        out.append((i, 1, ('ca', x['h'][i]), ('min_low', i)))
    return out


def p_SC04(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (x['roc3'][i] >= 0.005):
            continue
        if not (np.isfinite(x['med3vol20'][i]) and x['sums3'][i] >= 2.0 * x['med3vol20'][i]):
            continue
        if not (np.isfinite(x['hi20'][i]) and x['h'][i] >= x['hi20'][i]):
            continue
        imp_lo = x['l'][i - 2]; imp_hi = x['h'][i]; imp_rng = max(imp_hi - imp_lo, 1e-9)
        imp_vol = x['sums3'][i]
        for pull in range(i + 1, min(i + 3, n - 2) + 1):
            if x['c'][pull] >= imp_lo + 0.6 * imp_rng:
                continue
            if x['sums3'][pull] > 0.7 * imp_vol:
                continue
            pb_lo = x['l'][i + 1:pull + 1].min(); pb_hi = x['h'][i + 1:pull + 1].max()
            out.append((pull, 1, ('ca', pb_hi), ('fixed', pb_lo)))
            break
    return out


def p_SC05(x, W):
    n = x['n']; out = []
    for i in range(20, n - 4):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['medvol20'][i])):
            continue
        imp2 = x['c'][i] / x['c'][i - 2] - 1
        vol2 = x['v'][i] + x['v'][i - 1]
        if not (imp2 >= 0.0035 and vol2 >= 1.8 * 2 * x['medvol20'][i]):
            continue
        imp_lo = x['l'][i - 1]; imp_hi = x['h'][i]; imp_rng = max(imp_hi - imp_lo, 1e-9)
        comp = range(i + 1, min(i + 3, n - 2) + 1)
        comp_hi = max(x['h'][k] for k in comp); comp_lo = min(x['l'][k] for k in comp)
        if (comp_hi - comp_lo) > 0.6 * imp_rng:
            continue
        if comp_lo <= (imp_lo + imp_hi) / 2:
            continue
        out.append((i + 3, 1, ('ca', comp_hi), ('fixed', comp_lo)))
    return out


def p_SC06(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['medrng20'][i]) and np.isfinite(x['hi10'][i]) and np.isfinite(x['lo10'][i])):
            continue
        r3 = np.median(x['rng'][i - 2:i + 1])
        if r3 > 0.55 * x['medrng20'][i]:
            continue
        pos = (x['c'][i] - x['lo10'][i]) / max(x['hi10'][i] - x['lo10'][i], 1e-9)
        if pos < 0.60:
            continue
        if x['roc3'][i] < 0.0015:
            continue
        if x['v'][i] < 1.5 * x['medvol20'][i]:
            continue
        out.append((i, 1, ('ca', x['hi10'][i]), ('fixed', min(x['l'][i - 2:i + 1]))))
    return out


def p_SC07(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (x['c'][i] > x['c'][i - 1] > x['c'][i - 2] > x['c'][i - 3]):
            continue
        bodies = [abs(x['c'][k] - x['o'][k]) / x['rng'][k] for k in (i, i - 1, i - 2)]
        if min(bodies) < 0.55:
            continue
        if x['roc3'][i] < 0.003:
            continue
        if not (x['v'][i] >= x['v'][i - 1] >= x['v'][i - 2]):
            continue
        mid1 = (x['o'][i - 2] + x['c'][i - 2]) / 2
        for pull in range(i + 1, min(i + 2, n - 2) + 1):
            if x['l'][pull] <= mid1:
                continue
            pb_lo = x['l'][i + 1:pull + 1].min()
            out.append((pull, 1, ('ca', max(x['h'][i + 1:pull + 1])), ('fixed', pb_lo)))
            break
    return out


def p_SC08(nifty, x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        nr = nifty.get(x['m'][i])
        if nr is None or not np.isfinite(x['roc5'][i]):
            continue
        if (x['roc5'][i] - nr) < 0.004 or x['roc3'][i] < 0.002:
            continue
        if x['v'][i] < 1.5 * x['medvol20'][i]:
            continue
        imp_lo = x['l'][i - 2]; imp_hi = x['h'][i]; imp_rng = max(imp_hi - imp_lo, 1e-9)
        pull = i + 1
        if pull >= n - 2:
            continue
        if x['c'][pull] >= imp_lo + 0.6 * imp_rng:
            continue
        out.append((pull, 1, ('ca', x['h'][pull]), ('fixed', x['l'][pull])))
    return out


def p_SC09(nifty, x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        nr = nifty.get(x['m'][i])
        if nr is None or not np.isfinite(x['roc5'][i]):
            continue
        if (x['roc5'][i] - nr) > -0.004 or x['roc3'][i] > -0.002:
            continue
        if x['v'][i] < 1.5 * x['medvol20'][i]:
            continue
        imp_hi = x['h'][i - 2]; imp_lo = x['l'][i]; imp_rng = max(imp_hi - imp_lo, 1e-9)
        pull = i + 1
        if pull >= n - 2:
            continue
        if x['c'][pull] <= imp_lo + 0.6 * imp_rng:
            continue
        out.append((pull, -1, ('cb', x['l'][pull]), ('fixed', x['h'][pull])))
    return out


def p_SC10(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['five_roc'][i]) and x['five_roc'][i] >= 0.005):
            continue
        if not (np.isfinite(x['five_rng'][i]) and x['five_rng'][i] >= 1.3):
            continue
        # displacement reference: last 3 bars
        disp_hi = x['h'][i - 2:i + 1].max(); disp_lo = x['l'][i - 2:i + 1].min()
        rng = max(disp_hi - disp_lo, 1e-9)
        for pull in range(i + 1, min(i + 3, n - 2) + 1):
            ret = (disp_hi - x['c'][pull]) / rng
            if not (0.30 <= ret <= 0.50):
                continue
            if x['v'][i + 1:pull + 1].mean() >= x['v'][i - 2:i + 1].mean():
                continue
            if x['c'][pull] > (x['o'][pull] + x['c'][pull]) / 2 and x['c'][pull] > x['o'][pull]:
                pb_lo = x['l'][i + 1:pull + 1].min()
                out.append((pull, 1, ('ca', x['h'][pull]), ('fixed', pb_lo)))
                break
    return out


def p_SC11(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['five_roc'][i]) and x['five_roc'][i] <= -0.005):
            continue
        if not (np.isfinite(x['five_rng'][i]) and x['five_rng'][i] >= 1.3):
            continue
        disp_lo = x['l'][i - 2:i + 1].min(); disp_hi = x['h'][i - 2:i + 1].max()
        rng = max(disp_hi - disp_lo, 1e-9)
        for pull in range(i + 1, min(i + 3, n - 2) + 1):
            ret = (x['c'][pull] - disp_lo) / rng
            if not (0.30 <= ret <= 0.50):
                continue
            if x['v'][i + 1:pull + 1].mean() >= x['v'][i - 2:i + 1].mean():
                continue
            if x['c'][pull] < (x['o'][pull] + x['c'][pull]) / 2 and x['c'][pull] < x['o'][pull]:
                pb_hi = x['h'][i + 1:pull + 1].max()
                out.append((pull, -1, ('cb', x['l'][pull]), ('fixed', pb_hi)))
                break
    return out


def p_SC12(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['vwap'][i]) and x['c'][i] > x['vwap'][i]):
            continue
        if x['roc3'][i] < 0:
            continue
        r_now = x['h'][i - 2:i + 1].max() - x['l'][i - 2:i + 1].min()
        ranges = []
        for t in range(i - 3, i - 15, -3):
            if t - 2 < 0:
                break
            ranges.append(x['h'][t - 2:t + 1].max() - x['l'][t - 2:t + 1].min())
        if not ranges or r_now > min(ranges):
            continue
        if x['v'][i] < 2.0 * x['medvol20'][i]:
            continue
        out.append((i, 1, ('ca', x['h'][i - 2:i + 1].max()), ('fixed', x['l'][i - 2:i + 1].min())))
    return out


def p_SC13(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['vwap'][i]) and x['c'][i] < x['vwap'][i]):
            continue
        if x['roc3'][i] > 0:
            continue
        r_now = x['h'][i - 2:i + 1].max() - x['l'][i - 2:i + 1].min()
        ranges = []
        for t in range(i - 3, i - 15, -3):
            if t - 2 < 0:
                break
            ranges.append(x['h'][t - 2:t + 1].max() - x['l'][t - 2:t + 1].min())
        if not ranges or r_now > min(ranges):
            continue
        if x['v'][i] < 2.0 * x['medvol20'][i]:
            continue
        out.append((i, -1, ('cb', x['l'][i - 2:i + 1].min()), ('fixed', x['h'][i - 2:i + 1].max())))
    return out


def p_SC14(prior, x, W):
    n = x['n']; out = []
    if not prior:
        return out
    pc = prior['close']
    o0 = x['o'][0] if n else np.nan
    gap = o0 / pc - 1 if pc else 0
    if gap < 0.0075:
        return out
    # first 5 minutes = bars with minute < 09:20
    f5 = [k for k in range(n) if x['m'][k] < 9 * 60 + 20]
    if len(f5) < 3:
        return out
    k = f5[-1]
    ret5 = x['c'][k] / o0 - 1
    if ret5 < 0.0030:
        return out
    if prior.get('med_first5vol') and sum(x['v'][j] for j in f5) < 1.5 * prior['med_first5vol']:
        return out
    f5_hi = max(x['h'][j] for j in f5)
    for i in range(k + 1, n - 3):
        if x['m'][i] >= W[1] or not ok_bar(x, i):
            continue
        if x['c'][i] <= o0:
            continue
        # pullback 1-3 bars then close above f5 high
        out.append((i, 1, ('ca', f5_hi), ('fixed', x['l'][max(k, i - 3):i + 1].min())))
        break
    return out


def p_SC15(prior, x, W):
    n = x['n']; out = []
    if not prior:
        return out
    pc = prior['close']; o0 = x['o'][0]
    gap = o0 / pc - 1 if pc else 0
    if gap > -0.0075:
        return out
    early = [k for k in range(n) if x['m'][k] < 9 * 60 + 30]
    if not early:
        return out
    lo_i = min(early, key=lambda k: x['l'][k])
    if prior.get('med_first15vol') and sum(x['v'][k] for k in early) < 1.8 * prior['med_first15vol']:
        return out
    level = max(pc * 0 + o0, (x['h'][early[0]] + x['l'][lo_i]) / 2)
    for i in range(lo_i + 1, n - 3):
        if x['m'][i] >= W[1] or not ok_bar(x, i):
            continue
        if x['c'][i] > level:
            out.append((i, 1, ('ca', level), ('fixed', x['l'][:i + 1].min())))
            break
    return out


def p_SC16(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['hi10'][i - 1]) and np.isfinite(x['medvol20'][i])):
            continue
        if not (x['h'][i] > x['hi10'][i - 1] and x['h'][i] <= x['hi10'][i - 1] * 1.0025):
            continue
        if x['v'][i] < 1.5 * x['medvol20'][i]:
            continue
        for r in range(i + 1, min(i + 2, n - 2) + 1):
            if x['c'][r] < x['hi10'][i - 1]:
                out.append((r, -1, ('cb', x['l'][r]), ('fixed', x['h'][i])))
                break
    return out


def p_SC17(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['lo10'][i - 1]) and np.isfinite(x['medvol20'][i])):
            continue
        if not (x['l'][i] < x['lo10'][i - 1] and x['l'][i] >= x['lo10'][i - 1] * 0.9975):
            continue
        if x['v'][i] < 1.5 * x['medvol20'][i]:
            continue
        for r in range(i + 1, min(i + 2, n - 2) + 1):
            if x['c'][r] > x['lo10'][i - 1]:
                out.append((r, 1, ('ca', x['h'][r]), ('fixed', x['l'][i])))
                break
    return out


def p_SC18(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['hi20'][i - 1]) and np.isfinite(x['medvol20'][i])):
            continue
        if x['h'][i] <= x['hi20'][i - 1]:
            continue
        prior_high_idx = None
        for k in range(i - 1, max(i - 20, 0), -1):
            if np.isfinite(x['hi20'][k - 1]) and x['h'][k] >= x['hi20'][k - 1]:
                prior_high_idx = k; break
        if prior_high_idx is None or x['roc3'][prior_high_idx] - x['roc3'][i] < 0.0015:
            continue
        if x['v'][i] < 1.3 * x['medvol20'][i]:
            continue
        if x['c'][i] >= (x['h'][i] + x['l'][i]) / 2:
            continue
        out.append((i, -1, ('cb', x['l'][i]), ('fixed', x['h'][i])))
    return out


def p_SC19(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['lo20'][i - 1]) and np.isfinite(x['medvol20'][i])):
            continue
        if x['l'][i] >= x['lo20'][i - 1]:
            continue
        prior_low_idx = None
        for k in range(i - 1, max(i - 20, 0), -1):
            if np.isfinite(x['lo20'][k - 1]) and x['l'][k] <= x['lo20'][k - 1]:
                prior_low_idx = k; break
        if prior_low_idx is None or x['roc3'][i] - x['roc3'][prior_low_idx] < 0.0015:
            continue
        if x['v'][i] < 1.3 * x['medvol20'][i]:
            continue
        if x['c'][i] <= (x['h'][i] + x['l'][i]) / 2:
            continue
        out.append((i, 1, ('ca', x['h'][i]), ('fixed', x['l'][i])))
    return out


def p_SC20(x, W):
    n = x['n']; out = []
    for i in range(20, n - 3):
        if not (W[0] <= x['m'][i] < W[1]) or not ok_bar(x, i):
            continue
        if not (np.isfinite(x['vwap'][i]) and x['c'][i] > x['vwap'][i]):
            continue
        if not (np.isfinite(x['five_roc'][i]) and x['five_roc'][i] >= 0.003):
            continue
        if not (np.isfinite(x['med3vol20'][i]) and x['sums3'][i] >= 1.8 * x['med3vol20'][i]):
            continue
        if not (np.isfinite(x['hi20'][i]) and x['h'][i] > x['hi20'][i - 3]):
            continue
        for k in range(i + 1, min(i + 4, n - 3) + 1):
            near = abs(x['l'][k] - x['vwap'][k]) <= 0.0010 * x['c'][k]
            if near and x['c'][k] > x['o'][k]:
                stop = min(x['l'][k], x['vwap'][k] * 0.9985)
                out.append((k, 1, ('ca', x['h'][k]), ('fixed', stop)))
                break
    return out


PLANS = {
 'SC01': (p_SC01, -1), 'SC02': (p_SC02, -1), 'SC03': (p_SC03, 1), 'SC04': (p_SC04, 1),
 'SC05': (p_SC05, 1), 'SC06': (p_SC06, 1), 'SC07': (p_SC07, 1), 'SC08': (p_SC08, 1),
 'SC09': (p_SC09, -1), 'SC10': (p_SC10, 1), 'SC11': (p_SC11, -1), 'SC12': (p_SC12, 1),
 'SC13': (p_SC13, -1), 'SC14': (p_SC14, 1), 'SC15': (p_SC15, 1), 'SC16': (p_SC16, -1),
 'SC17': (p_SC17, 1), 'SC18': (p_SC18, -1), 'SC19': (p_SC19, 1), 'SC20': (p_SC20, 1),
}
NEEDS_NIFTY = {'SC08', 'SC09'}
NEEDS_PRIOR = {'SC14', 'SC15'}


def trig_ok(xx, trig, t):
    k = trig[0]
    if k == 'cb':
        return xx['c'][t] < trig[1]
    if k == 'ca':
        return xx['c'][t] > trig[1]
    if k == 'bm':
        return xx['c'][t] > xx['o'][t] and xx['c'][t] > (xx['o'][t] + xx['c'][t]) / 2
    if k == 'bem':
        return xx['c'][t] < xx['o'][t] and xx['c'][t] < (xx['o'][t] + xx['c'][t]) / 2
    return False


def resolve_stop(xx, spec, t):
    if spec[0] == 'fixed':
        return spec[1]
    if spec[0] == 'max_high':
        return xx['h'][max(0, spec[1]):t + 1].max()
    if spec[0] == 'min_low':
        return xx['l'][max(0, spec[1]):t + 1].min()
    return None


def simulate(xx, entry_i, direction, entry, stop):
    n = xx['n']
    risk = (entry - stop) if direction == 1 else (stop - entry)
    if risk <= 0:
        return None
    target = entry + direction * risk
    mfe = 0.0; mae = 0.0
    end = min(n - 1, entry_i + TIME_STOP - 1)
    j = entry_i
    while j <= end:
        if direction == 1:
            mfe = max(mfe, (xx['h'][j] - entry) / risk); mae = max(mae, (entry - xx['l'][j]) / risk)
            if xx['l'][j] <= stop:
                return {'exit': stop, 'reason': 'stop', 'mfeR': mfe, 'maeR': mae, 'hold': j - entry_i + 1}
            if xx['h'][j] >= target:
                return {'exit': target, 'reason': 'target', 'mfeR': mfe, 'maeR': mae, 'hold': j - entry_i + 1}
        else:
            mfe = max(mfe, (entry - xx['l'][j]) / risk); mae = max(mae, (xx['h'][j] - entry) / risk)
            if xx['h'][j] >= stop:
                return {'exit': stop, 'reason': 'stop', 'mfeR': mfe, 'maeR': mae, 'hold': j - entry_i + 1}
            if xx['l'][j] <= target:
                return {'exit': target, 'reason': 'target', 'mfeR': mfe, 'maeR': mae, 'hold': j - entry_i + 1}
        j += 1
    return {'exit': xx['c'][end], 'reason': 'time', 'mfeR': mfe, 'maeR': mae, 'hold': end - entry_i + 1}


def trades_for_plan(plan, x, nifty, prior, eligible):
    setup_fn = PLANS[plan][0]
    W = WINDOWS.get(plan, DEFAULT_WINDOW)
    if plan in NEEDS_NIFTY:
        setups = setup_fn(nifty, x, W)
    elif plan in NEEDS_PRIOR:
        setups = setup_fn(prior, x, W)
    else:
        setups = setup_fn(x, W)
    trades = []
    cooldown_until = -1
    for (s, direction, trig, stop_spec) in sorted(setups):
        if s < cooldown_until:
            continue
        for t in range(s + 1, min(s + 3, x['n'] - 2) + 1):
            if t <= s:
                continue
            if not trig_ok(x, trig, t):
                continue
            entry_i = t + 1
            if entry_i >= x['n']:
                break
            mm = x['m'][entry_i]
            if not (W[0] <= mm <= W[1]):
                break
            entry = x['o'][entry_i]
            stop = resolve_stop(x, stop_spec, t)
            if stop is None or entry <= 0:
                break
            risk = (entry - stop) if direction == 1 else (stop - entry)
            if risk <= 0 or risk / entry > MAX_RISK_PCT:
                break
            r = simulate(x, entry_i, direction, entry, stop)
            if r is None:
                break
            gross = direction * (r['exit'] - entry) / entry * 1e4
            trades.append({'plan': plan, 'session': x['sess'], 'symbol': x['sym'],
                           'direction': direction, 'entry_i': entry_i, 'gross_bp': gross,
                           'R_bp': risk / entry * 1e4, 'reason': r['reason'],
                           'mfeR': r['mfeR'], 'maeR': r['maeR'], 'hold': r['hold'],
                           'stop_px': stop, 'entry_px': entry})
            cooldown_until = entry_i + r['hold'] + COOLDOWN
            break
    return trades


def boot_ci(vals, B=2000, seed=20261005):
    if len(vals) < 2:
        return (None, None, None)
    rng = random.Random(seed); n = len(vals)
    out = sorted(sum(vals[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    lo = out[int(0.025 * B)]; hi = out[int(0.975 * B)]
    p = sum(1 for v in out if v <= 0) / B     # one-sided p that mean > 0
    return lo, hi, p


def metrics(trades, cost):
    if not trades:
        return {'trades': 0}
    gross = [t['gross_bp'] for t in trades]; net = [g - cost for g in gross]
    wins = [x for x in net if x > 0]; losses = [-x for x in net if x < 0]
    gp = sum(wins); gl = sum(losses)
    pf = gp / gl if gl > 0 else (float('inf') if gp > 0 else None)
    ggp = sum(x for x in gross if x > 0); ggl = -sum(x for x in gross if x < 0)
    gpf = ggp / ggl if ggl > 0 else (float('inf') if ggp > 0 else None)
    by_sym = defaultdict(float)
    for t, x in zip(trades, net):
        by_sym[t['symbol']] += x
    tot_abs = sum(abs(v) for v in by_sym.values()) or 1.0
    pos_sorted = sorted(net, reverse=True)
    gross_profit = sum(x for x in pos_sorted if x > 0) or 1.0
    sess = defaultdict(list)
    for t, x in zip(trades, net):
        sess[t['session']].append(x)
    sret = [sum(v) / len(v) for v in sess.values()]
    pos_s = sum(1 for v in sret if v > 0)
    lo, hi, p = boot_ci(sret)
    # drawdown on chronological equity
    seq = sorted(net)
    eq = 0.0; peak = 0.0; dd = 0.0
    for x in net:
        eq += x; peak = max(peak, eq); dd = min(dd, eq - peak)
    return {
        'trades': len(net), 'win_rate': len(wins) / len(net),
        'gross_pf': gpf, 'net_pf': pf,
        'gross_exp_bp': sum(gross) / len(gross), 'net_exp_bp': sum(net) / len(net),
        'gross_exp_R': sum(gross) / len(gross) / (sum(t['R_bp'] for t in trades) / len(trades)),
        'net_exp_R': sum(net) / len(net) / (sum(t['R_bp'] for t in trades) / len(trades)),
        'net_exp_3bp': sum(gross) / len(gross) - 3, 'net_exp_10bp': sum(gross) / len(gross) - 10,
        'avg_win_bp': (sum(wins) / len(wins)) if wins else 0.0,
        'avg_loss_bp': (sum(losses) / len(losses)) if losses else 0.0,
        'max_drawdown_bp': dd,
        'sessions_with_trades': len(sess), 'positive_session_pct': pos_s / max(1, len(sess)),
        'symbols': len(by_sym), 'max_symbol_share_net': max(abs(v) for v in by_sym.values()) / tot_abs,
        'top10_share_gross': sum(pos_sorted[:10]) / gross_profit,
        'avg_maeR': sum(t['maeR'] for t in trades) / len(trades),
        'avg_mfeR': sum(t['mfeR'] for t in trades) / len(trades),
        'avg_hold': sum(t['hold'] for t in trades) / len(trades),
        'stop_bp_median': _median([t['R_bp'] for t in trades]),
        'session_boot_ci': [lo, hi], 'session_p_one_sided': p,
        'reach_pct': {str(f): sum(1 for t in trades if t['mfeR'] >= f) / len(trades)
                      for f in (0.25, 0.50, 0.75, 1.00, 1.50)},
        'reasons': {k: sum(1 for t in trades if t['reason'] == k) for k in ('target', 'stop', 'time')},
    }


def _median(v):
    v = sorted(v)
    return v[len(v) // 2] if v else None


def prior_features(needed_days):
    """One corpus scan: for each needed prior session, per-symbol last close and first-5/15-min volume."""
    import glob
    need = set(needed_days)
    out = {d: {} for d in need}
    for f in sorted(glob.glob(os.path.join(ROOT, 'data', 'ohlcv_1m', '*.json'))):
        try:
            j = json.load(open(f, encoding='utf-8'))
        except Exception:
            continue
        sym = j.get('symbol') or os.path.splitext(os.path.basename(f))[0]
        for c in j.get('candles', []):
            d = c[0][:10]
            if d not in need:
                continue
            hm = c[0].split(' ')[1]
            rec = out[d].get(sym)
            if rec is None:
                rec = out[d][sym] = {'close': float(c[4]), 'v5': 0.0, 'v15': 0.0}
            rec['close'] = float(c[4])
            if hm < '09:20':
                rec['v5'] += float(c[5])
            if hm < '09:30':
                rec['v15'] += float(c[5])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--plans', default='')
    ap.add_argument('--maxsecs', type=float, default=1e9)
    args = ap.parse_args()
    want = [p.strip() for p in args.plans.split(',') if p.strip()] or list(PLANS)

    ps = PIT.PanelStats()
    def present(d):
        return sum(1 for st in ps.stats.values() if d in st)
    complete = [d for d in ps.dense if present(d) >= 0.9 * len(ps.eligible(d))]
    withhist = [d for d in complete if len(ps.prior_sessions(d, lookback=LOOKBACK)) >= MINHIST]
    cut = int(math.ceil(0.7 * len(withhist)))
    dev, locked = withhist[:cut], withhist[cut:]
    json.dump({'dev': dev, 'locked': locked, 'rule': '70/30 chronological; locked never read'},
              open(SPLIT, 'w'), indent=2)
    print('complete sessions %d | usable(with 5 prior) %d | dev %d | locked %d (not read)'
          % (len(complete), len(withhist), len(dev), len(locked)))

    bars_by_day = PIT.load_session_bars(dev)
    # NIFTY per session
    import glob
    nf = json.load(open(os.path.join(ROOT, 'data', 'ohlcv_1m', 'NIFTY.json')))
    nif_rows = defaultdict(list)
    for c in nf['candles']:
        d = c[0].split(' ')[0]
        if d in dev:
            nif_rows[d].append(c)
    nifty_roc5 = {}
    for d, rows in nif_rows.items():
        cc = np.array([float(r[4]) for r in rows]); mm = [int(r[0].split(' ')[1][:2]) * 60 + int(r[0].split(' ')[1][3:]) for r in rows]
        r5 = np.full(len(cc), np.nan); r5[5:] = cc[5:] / cc[:-5] - 1
        nifty_roc5[d] = {mm[i]: (r5[i] if np.isfinite(r5[i]) else None) for i in range(len(mm))}

    prior_days = set()
    for d in dev:
        prior_days.update(ps.prior_sessions(d, lookback=LOOKBACK))
    PF = prior_features(prior_days)
    print('prior-session feature days loaded:', len(PF))

    all_trades = defaultdict(list)
    eligible_counts = {}
    bar_counts = {}
    t0 = time.time()
    for d in dev:
        elig = ps.eligible(d, turnover_min_cr=TURNOVER_MIN_CR, lookback=LOOKBACK, min_prior=MINHIST)
        elig = {s: v for s, v in elig.items() if not (s.upper().endswith('BEES') or s.upper().startswith('NIFTY') or 'ETF' in s.upper())}
        eligible_counts[d] = len(elig)
        syms = bars_by_day.get(d, {})
        nifty = nifty_roc5.get(d, {})
        for sym, bars in syms.items():
            if sym not in elig:
                continue
            x = build_ctx(bars)
            if x['n'] < 25:
                continue
            x['sess'] = d; x['sym'] = sym
            add_five_min(x)
            first = float(bars[0][1])
            if first < PRICE_MIN:
                continue
            prev = ps.prior_sessions(d, lookback=LOOKBACK)
            pc = None
            for p in reversed(prev):
                if sym in PF.get(p, {}):
                    pc = PF[p][sym]['close']; break
            v5 = [PF[p][sym]['v5'] for p in prev if sym in PF.get(p, {})]
            v15 = [PF[p][sym]['v15'] for p in prev if sym in PF.get(p, {})]
            prior = {'close': pc,
                     'med_first5vol': _median(v5) if len(v5) >= 3 else None,
                     'med_first15vol': _median(v15) if len(v15) >= 3 else None}
            for plan in want:
                tr = trades_for_plan(plan, x, nifty, prior, elig)
                if tr:
                    all_trades[plan].extend(tr)
            bar_counts[d] = bar_counts.get(d, 0) + x['n']
        print('  %s eligible=%d trades_so_far=%d (%.0fs)' % (
            d, eligible_counts[d], sum(len(v) for v in all_trades.values()), time.time() - t0))

    # NIFTY session returns for beta
    nifty_ret = {}
    for d, rows in nif_rows.items():
        cc = [float(r[4]) for r in rows]
        nifty_ret[d] = (cc[-1] / cc[0] - 1) * 1e4 if cc else None

    registry = []
    for i, plan in enumerate(sorted(PLANS)):
        if plan not in want:
            continue
        tr = all_trades.get(plan, [])
        m = metrics(tr, COST_PRIMARY)
        if tr:
            sret = defaultdict(list)
            for t in tr:
                sret[t['session']].append(t['gross_bp'] - COST_PRIMARY)
            sess_mean = {d: sum(v) / len(v) for d, v in sret.items()}
            xs = [nifty_ret.get(d) for d in sess_mean if nifty_ret.get(d) is not None]
            ys = [sess_mean[d] for d in sess_mean if nifty_ret.get(d) is not None]
            beta = resid = None
            if len(xs) >= 3:
                mx = sum(xs) / len(xs); my = sum(ys) / len(ys)
                sxx = sum((a - mx) ** 2 for a in xs); sxy = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
                if sxx > 0:
                    beta = sxy / sxx; resid = my - beta * mx
            m['nifty_beta'] = beta; m['nifty_resid_exp_bp'] = resid
            m['nifty_up_down'] = _up_down(tr, nifty_ret)
        m['plan'] = plan; m['family'] = FAMILY.get(plan)
        m['trial'] = i + 1
        m['eligible_symbol_sessions'] = sum(eligible_counts.values())
        m['fire_rate_per_symbol_bar'] = (len(tr) / max(1, sum(bar_counts.values()))) if bar_counts else None
        registry.append(m)

    # Holm
    ps_vals = [(r['plan'], r.get('session_p_one_sided')) for r in registry if r.get('session_p_one_sided') is not None]
    ps_sorted = sorted(ps_vals, key=lambda kv: kv[1])
    n = len(ps_sorted); holm = {}
    prev = 0.0
    for k, (pl, p) in enumerate(ps_sorted):
        adj = min(1.0, (n - k) * p)
        adj = max(adj, prev); prev = adj
        holm[pl] = adj
    for r in registry:
        r['holm_adj_p'] = holm.get(r['plan'])
        r['verdict'] = verdict(r)
    with open(REG, 'a', encoding='utf-8') as fh:
        for r in registry:
            fh.write(json.dumps(r, default=str) + '\n')
    json.dump(registry, open(os.path.join(OUT, 'results.json'), 'w'), indent=2, default=str)
    json.dump({'development': dev, 'locked': locked, 'eligible_counts': eligible_counts},
              open(os.path.join(OUT, 'dev_meta.json'), 'w'), indent=2, default=str)

    print('\n=== SC BATCH 1 — development segment results ===')
    for r in sorted(registry, key=lambda r: r.get('net_exp_bp', -9e9), reverse=True):
        print(' %s %-13s %-20s trades=%6d netExp=%+7.2fbp netPF=%6.3f posSess=%.2f syms=%4d '
              'holmP=%.3f verdict=%s' % (
                  r['plan'], r['family'], '', r.get('trades', 0), r.get('net_exp_bp', 0) or 0,
                  r.get('net_pf', 0) or 0, r.get('positive_session_pct', 0) or 0,
                  r.get('symbols', 0) or 0, r.get('holm_adj_p') or 1.0, r['verdict']))
    shortlist = [r['plan'] for r in registry if r['verdict'] in ('PASS', 'INCONCLUSIVE')]
    shortlist = sorted(shortlist, key=lambda p: -next(r['net_exp_bp'] for r in registry if r['plan'] == p))[:5]
    json.dump(shortlist, open(os.path.join(OUT, 'shortlist.json'), 'w'), indent=2)
    print('\nstage-2 shortlist (max 5): %s' % (shortlist or 'none'))


def _up_down(trades, nifty_ret):
    up = [t['gross_bp'] - COST_PRIMARY for t in trades if (nifty_ret.get(t['session']) or 0) >= 0]
    dn = [t['gross_bp'] - COST_PRIMARY for t in trades if (nifty_ret.get(t['session']) or 0) < 0]
    return {'up_net_exp': (sum(up) / len(up)) if up else None,
            'down_net_exp': (sum(dn) / len(dn)) if dn else None}


def verdict(r):
    if not r.get('trades'):
        return 'FAIL (no trades)'
    if r.get('stop_bp_median') is not None and r['stop_bp_median'] < PREFLIGHT_STOP_MIN_BP:
        return 'FAIL (PREFLIGHT)'
    ne = r.get('net_exp_bp', -1)
    if ne <= 0:
        return 'FAIL'
    pass_ok = (r['trades'] >= 150 and r.get('sessions_with_trades', 0) >= 10 and r.get('symbols', 0) >= 60
               and r.get('net_exp_10bp', -1) > 0 and (r.get('net_pf') or 0) >= 1.15
               and (r.get('holm_adj_p') or 1) < 0.10 and (r.get('positive_session_pct') or 0) >= 0.55
               and (r.get('nifty_resid_exp_bp') or -1) > 0
               and (r.get('top10_share_gross') or 1) <= 0.40
               and (r.get('max_symbol_share_net') or 1) <= 0.10)
    if pass_ok:
        return 'PASS'
    inc_ok = (ne > 0 and (r.get('net_pf') or 0) >= 1.05
              and (r.get('nifty_resid_exp_bp') or -1) > 0
              and (r.get('top10_share_gross') or 1) <= 0.40
              and (r.get('max_symbol_share_net') or 1) <= 0.10)
    return 'INCONCLUSIVE' if inc_ok else 'FAIL'


if __name__ == '__main__':
    main()
