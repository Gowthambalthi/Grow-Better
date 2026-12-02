#!/usr/bin/env python
"""
research/catalog/delta_engine.py — PHASE 2: THE DELTA SWEEP.

One frozen batch of the 15 pre-registered UNTESTED mechanisms (see DELTA_PREREGISTRATION.md).
Normal NSE cash equities only. Dev sessions only; locked five never read. Cost 7 bp primary.
Session-level inference + family-wide max-T (B=5000).

All time-window / level-touch logic is delegated to research/lib/levels.py (unit-tested).

Usage: python research/catalog/delta_engine.py
"""
import os, sys, json, math, time, glob
import numpy as np
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'shadow'))   # pit_universe
sys.path.insert(0, os.path.join(HERE, '..', 'lib'))       # levels
import pit_universe as PIT  # noqa: E402
import levels as L          # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
OHLCV = os.path.join(ROOT, 'data', 'ohlcv_1m')
OUT = HERE
TURNOVER_MIN_CR = 25.0
PRICE_MIN = 100.0
LOOKBACK, MINHIST = 5, 5
COST = 7.0
H60 = 60

EOD = ('RSI2_revert', 'LATEDAY_revert')     # cells whose frozen exit is the session close
CELLS = ['MACD_cross', 'STOCH_revert', 'ADX_trend', 'RSI2_revert',
         'DONCHIAN_break', 'KELTNER_break', 'VWAP_band_break',
         'CPR_fade', 'PIVOT_break', 'POC_revert',
         'INSIDE_break', 'ENGULF_revert',
         'OPENDRIVE_mom', 'LATEDAY_revert', 'MTF_align']
FAMILY = {'MACD_cross': 'D1', 'STOCH_revert': 'D1', 'ADX_trend': 'D1', 'RSI2_revert': 'D1',
          'DONCHIAN_break': 'D2', 'KELTNER_break': 'D2', 'VWAP_band_break': 'D2',
          'CPR_fade': 'D3', 'PIVOT_break': 'D3', 'POC_revert': 'D3',
          'INSIDE_break': 'D4', 'ENGULF_revert': 'D4',
          'OPENDRIVE_mom': 'D5', 'LATEDAY_revert': 'D5', 'MTF_align': 'D5'}


# ---------------------------------------------------------------- indicators
def ema(x, n):
    a = np.full(len(x), np.nan, float)
    k = 2.0 / (n + 1.0)
    prev = None
    for i, v in enumerate(x):
        if not np.isfinite(v):
            continue
        prev = v if prev is None else v * k + prev * (1 - k)
        a[i] = prev
    return a


def rsi_wilder(c, n):
    N = len(c)
    out = np.full(N, np.nan, float)
    if N <= n:
        return out
    g = np.zeros(N); ls = np.zeros(N)
    for i in range(1, N):
        d = c[i] - c[i - 1]
        g[i] = d if d > 0 else 0.0
        ls[i] = -d if d < 0 else 0.0
    ag = g[1:n + 1].mean(); al = ls[1:n + 1].mean()
    out[n] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    for i in range(n + 1, N):
        ag = (ag * (n - 1) + g[i]) / n
        al = (al * (n - 1) + ls[i]) / n
        out[i] = 100.0 if al == 0 else 100 - 100 / (1 + ag / al)
    return out


def atr_mean(h, l, c, n):
    """ATR as the MEAN of the last n true ranges (the program's convention, see AUDIT1)."""
    N = len(c)
    tr = np.zeros(N)
    tr[0] = h[0] - l[0]
    for i in range(1, N):
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    out = np.full(N, np.nan, float)
    for i in range(n - 1, N):
        out[i] = tr[i - n + 1:i + 1].mean()
    return out


def adx_wilder(h, l, c, n=14):
    N = len(c)
    tr = np.zeros(N); pdm = np.zeros(N); ndm = np.zeros(N)
    for i in range(1, N):
        up = h[i] - h[i - 1]; dn = l[i - 1] - l[i]
        pdm[i] = up if (up > dn and up > 0) else 0.0
        ndm[i] = dn if (dn > up and dn > 0) else 0.0
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr = np.full(N, np.nan); sp = np.full(N, np.nan); sn = np.full(N, np.nan)
    if N > n:
        atr[n] = tr[1:n + 1].sum(); sp[n] = pdm[1:n + 1].sum(); sn[n] = ndm[1:n + 1].sum()
        for i in range(n + 1, N):
            atr[i] = atr[i - 1] - atr[i - 1] / n + tr[i]
            sp[i] = sp[i - 1] - sp[i - 1] / n + pdm[i]
            sn[i] = sn[i - 1] - sn[i - 1] / n + ndm[i]
    with np.errstate(invalid='ignore', divide='ignore'):
        pdi = 100 * sp / np.maximum(atr, 1e-9)
        ndi = 100 * sn / np.maximum(atr, 1e-9)
        dx = 100 * np.abs(pdi - ndi) / np.maximum(pdi + ndi, 1e-9)
    adx = np.full(N, np.nan)
    first = 2 * n
    if N > first:
        adx[first] = np.nanmean(dx[n + 1:first + 1])
        for i in range(first + 1, N):
            adx[i] = (adx[i - 1] * (n - 1) + dx[i]) / n
    return pdi, ndi, adx


def stoch(h, l, c, n=14, d=3):
    N = len(c)
    k = np.full(N, np.nan)
    for i in range(n - 1, N):
        hh = h[i - n + 1:i + 1].max(); ll = l[i - n + 1:i + 1].min()
        k[i] = 100 * (c[i] - ll) / (hh - ll) if hh > ll else 50.0
    dd = np.full(N, np.nan)
    for i in range(d - 1, N):
        v = k[i - d + 1:i + 1]
        if np.isfinite(v).any():
            dd[i] = np.nanmean(v)
    return k, dd


def donchian(h, l, n=20):
    N = len(h)
    hi = np.full(N, np.nan); lo = np.full(N, np.nan)
    for i in range(n, N):
        hi[i] = h[i - n:i].max(); lo[i] = l[i - n:i].min()
    return hi, lo


def frame_series(bars, span, base_min=555):
    """Cumulative VWAP and last-completed-frame close for clock-aligned `span`-minute frames.

    Returns (vwap_at_bar, lastclose_at_bar) arrays aligned to the 1m bars, using ONLY frames that
    are fully closed before each bar (no look-ahead).
    """
    m = np.array([b[0] for b in bars], int)
    o = np.array([b[1] for b in bars], float); h = np.array([b[2] for b in bars], float)
    lo = np.array([b[3] for b in bars], float); c = np.array([b[4] for b in bars], float)
    v = np.array([b[5] for b in bars], float)
    n = len(c)
    N = int(math.ceil((m[-1] - base_min + 1) / span)) if n else 0
    fvw = [np.nan] * N; fcl = [np.nan] * N; fend = [None] * N
    csum = 0.0; vsum = 0.0
    for k in range(N):
        s = base_min + k * span; e = s + span - 1
        idx = np.where((m >= s) & (m <= e))[0]
        if len(idx) == 0:
            continue
        tp = (h[idx] + lo[idx] + c[idx]) / 3.0
        vol = v[idx]
        csum += float((tp * vol).sum()); vsum += float(vol.sum())
        fvw[k] = csum / vsum if vsum > 0 else np.nan
        fcl[k] = float(c[idx[-1]])
        fend[k] = e
    # for each 1m bar, the largest k whose frame end < m[i]
    vw = np.full(n, np.nan); lc = np.full(n, np.nan)
    k = -1
    for i in range(n):
        while k + 1 < N and fend[k + 1] is not None and fend[k + 1] < m[i]:
            k += 1
        if k >= 0:
            vw[i] = fvw[k]; lc[i] = fcl[k]
    return vw, lc


def arr(bars):
    a = np.array(bars, float)
    o, h, l, c, v = a[:, 1], a[:, 2], a[:, 3], a[:, 4], a[:, 5]
    m = a[:, 0].astype(int); n = len(c)
    stale = (v <= 0) | ((o == h) & (h == l) & (l == c))
    nz = (v > 0).astype(float); nz20 = np.full(n, 0.0)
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
            'nz20': nz20, 'vwap': vwap, 'vsd': vsd}


def earliest(*cands):
    live = [x for x in cands if x is not None]
    return min(live, key=lambda t: t[0]) if live else None


def signals(X, dl, p5_med, session_open, bars):
    """Yield (cell, signal_index, direction) — one first signal per cell per symbol-session."""
    n = X['n']; o, h, l, c, v, m = X['o'], X['h'], X['l'], X['c'], X['v'], X['m']
    L.validate_session_minutes(m)
    okv = ~X['stale'] & (X['nz20'] >= 16)

    def first(cond, start):
        for i in range(max(start, 0), n):
            if okv[i] and cond[i]:
                return i
        return None

    out = []
    # 09:45 and 10:00 as BAR INDICES (never compare a minute-of-day to an index)
    S = L.bar_index_at_or_after(m, 585)
    S10 = L.bar_index_at_or_after(m, 600)
    if S is None:
        return out

    # 1 MACD_cross
    macd = ema(c, 12) - ema(c, 26)
    sig = ema(macd, 9)
    up = np.zeros(n, bool); dn = np.zeros(n, bool)
    for i in range(1, n):
        if np.isfinite(macd[i]) and np.isfinite(sig[i]) and np.isfinite(macd[i - 1]) and np.isfinite(sig[i - 1]):
            up[i] = macd[i] > sig[i] and macd[i - 1] <= sig[i - 1]
            dn[i] = macd[i] < sig[i] and macd[i - 1] >= sig[i - 1]
    a = first(up, S); b = first(dn, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('MACD_cross', cand[0], cand[1]))

    # 2 STOCH_revert
    k, d = stoch(h, l, c)
    lu = np.zeros(n, bool); sd = np.zeros(n, bool)
    for i in range(1, n):
        if np.isfinite(k[i]) and np.isfinite(d[i]) and np.isfinite(k[i - 1]) and np.isfinite(d[i - 1]):
            lu[i] = k[i] > d[i] and k[i - 1] <= d[i - 1] and k[i - 1] < 20
            sd[i] = k[i] < d[i] and k[i - 1] >= d[i - 1] and k[i - 1] > 80
    a = first(lu, S); b = first(sd, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('STOCH_revert', cand[0], cand[1]))

    # 3 ADX_trend
    pdi, ndi, adx = adx_wilder(h, l, c)
    lu = np.zeros(n, bool); sd = np.zeros(n, bool)
    for i in range(1, n):
        if np.isfinite(pdi[i]) and np.isfinite(ndi[i]) and np.isfinite(adx[i]) \
           and np.isfinite(pdi[i - 1]) and np.isfinite(ndi[i - 1]) and adx[i] > 20:
            lu[i] = pdi[i] > ndi[i] and pdi[i - 1] <= ndi[i - 1]
            sd[i] = pdi[i] < ndi[i] and pdi[i - 1] >= ndi[i - 1]
    a = first(lu, S); b = first(sd, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('ADX_trend', cand[0], cand[1]))

    # 4 RSI2_revert
    r2 = rsi_wilder(c, 2)
    lo = np.zeros(n, bool); hi = np.zeros(n, bool)
    for i in range(n):
        if np.isfinite(r2[i]):
            lo[i] = r2[i] < 5; hi[i] = r2[i] > 95
    a = first(lo, S); b = first(hi, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('RSI2_revert', cand[0], cand[1]))

    # 5 DONCHIAN_break
    dhi, dlo = donchian(h, l, 20)
    u = np.zeros(n, bool); dn_ = np.zeros(n, bool)
    for i in range(n):
        if np.isfinite(dhi[i]):
            u[i] = c[i] > dhi[i]; dn_[i] = c[i] < dlo[i]
    a = first(u, S); b = first(dn_, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('DONCHIAN_break', cand[0], cand[1]))

    # 6 KELTNER_break
    e20 = ema(c, 20); at = atr_mean(h, l, c, 14)
    u = np.zeros(n, bool); dn_ = np.zeros(n, bool)
    for i in range(n):
        if np.isfinite(e20[i]) and np.isfinite(at[i]):
            u[i] = c[i] > e20[i] + 2 * at[i]; dn_[i] = c[i] < e20[i] - 2 * at[i]
    a = first(u, S); b = first(dn_, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('KELTNER_break', cand[0], cand[1]))

    # 7 VWAP_band_break
    vw = X['vwap']; vs = X['vsd']
    u = np.zeros(n, bool); dn_ = np.zeros(n, bool)
    for i in range(n):
        if np.isfinite(vw[i]) and np.isfinite(vs[i]) and vs[i] > 0:
            u[i] = c[i] > vw[i] + 2 * vs[i]; dn_[i] = c[i] < vw[i] - 2 * vs[i]
    a = first(u, S); b = first(dn_, S)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('VWAP_band_break', cand[0], cand[1]))

    # 8 CPR_fade (Camarilla H3/L3 from prior-day HLC)
    if dl:
        H, Lo, C = dl
        h3 = C + (H - Lo) * 1.1 / 4.0; l3 = C - (H - Lo) * 1.1 / 4.0
        a = first(h >= h3, S); b = first(l <= l3, S)
        cand = earliest((a, -1) if a is not None else None, (b, 1) if b is not None else None)
        if cand:
            out.append(('CPR_fade', cand[0], cand[1]))

    # 9 PIVOT_break (floor-trader R1/S1)
    if dl:
        H, Lo, C = dl
        P = (H + Lo + C) / 3.0; r1 = 2 * P - Lo; s1 = 2 * P - H
        lu = np.zeros(n, bool); sd = np.zeros(n, bool)
        for i in range(1, n):
            lu[i] = c[i] > r1 and c[i - 1] <= r1
            sd[i] = c[i] < s1 and c[i - 1] >= s1
        a = first(lu, S); b = first(sd, S)
        cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
        if cand:
            out.append(('PIVOT_break', cand[0], cand[1]))

    # 10 POC_revert (developing session profile; 0.05% bins; signal from 10:00)
    base = float(session_open) if session_open else float(c[0])
    w = 0.0005 * base
    tp = (h + l + c) / 3.0
    counts = {}; best_bin = None; best_cnt = 0.0
    poc = np.full(n, np.nan)
    for i in range(n):
        bkey = int(round((tp[i] - base) / w)) if w > 0 else 0
        counts[bkey] = counts.get(bkey, 0.0) + v[i]
        if counts[bkey] > best_cnt:
            best_cnt = counts[bkey]; best_bin = bkey
        if best_bin is not None:
            poc[i] = base + best_bin * w
    dev = np.zeros(n, bool)   # direction: toward POC
    sgn = np.zeros(n, int)
    for i in range(n):
        if np.isfinite(poc[i]) and poc[i] > 0:
            dv = (c[i] - poc[i]) / poc[i]
            if abs(dv) >= 0.005:
                dev[i] = True; sgn[i] = -1 if dv > 0 else 1
    j = first(dev, S10 if S10 is not None else n)
    if j is not None:
        out.append(('POC_revert', j, int(sgn[j])))

    # 11 INSIDE_break (most recent inside bar; close beyond the mother-bar extreme)
    mother = None; res = None
    for i in range(1, n):
        if h[i] < h[i - 1] and l[i] > l[i - 1]:
            mother = (h[i - 1], l[i - 1])
            continue
        if mother is not None and okv[i] and m[i] >= S:
            if c[i] > mother[0]:
                res = ('INSIDE_break', i, 1); break
            if c[i] < mother[1]:
                res = ('INSIDE_break', i, -1); break
    if res:
        out.append(res)

    # 12 ENGULF_revert (engulfing at the session extreme -> fade)
    res = None
    for i in range(1, n):
        if not okv[i] or m[i] < S:
            continue
        prior_lo = np.min(l[:i]); prior_hi = np.max(h[:i])
        bull = c[i] > o[i] and o[i] <= c[i - 1] and c[i] >= o[i - 1] and prior_lo > 0 and l[i] <= prior_lo * 1.002
        bear = c[i] < o[i] and o[i] >= c[i - 1] and c[i] <= o[i - 1] and h[i] >= prior_hi * 0.998
        if bull:
            res = ('ENGULF_revert', i, 1); break
        if bear:
            res = ('ENGULF_revert', i, -1); break
    if res:
        out.append(res)

    # 13 OPENDRIVE_mom (09:15-09:30 range; close in top/bottom 25%; opening 5m volume >= 2x prior median)
    wr = L.window_range(h, l, m, 555, 570)
    if wr is not None and p5_med:
        rh, rl = wr[0], wr[1]
        j = L.bar_index_at_or_after(m, 570)
        if j is not None and rh > rl:
            vol5 = v[(m >= 555) & (m < 560)].sum()
            frac = (c[j] - rl) / (rh - rl)
            if vol5 >= 2.0 * p5_med:
                if frac >= 0.75:
                    out.append(('OPENDRIVE_mom', j, 1))
                elif frac <= 0.25:
                    out.append(('OPENDRIVE_mom', j, -1))

    # 14 LATEDAY_revert (fade an extreme 14:00->14:30 move; exit at close)
    i1400 = L.bar_index_at_or_after(m, 840); i1430 = L.bar_index_at_or_after(m, 870)
    if i1400 is not None and i1430 is not None and c[i1400] > 0:
        ret = c[i1430] / c[i1400] - 1.0
        if ret >= 0.01:
            out.append(('LATEDAY_revert', i1430, -1))
        elif ret <= -0.01:
            out.append(('LATEDAY_revert', i1430, 1))

    # 15 MTF_align (5m and 15m frames on the same side of their own VWAP; first after 10:00)
    v5, c5 = frame_series(bars, 5)
    v15, c15 = frame_series(bars, 15)
    u = np.zeros(n, bool); dn_ = np.zeros(n, bool)
    for i in range(n):
        if np.isfinite(v5[i]) and np.isfinite(v15[i]) and np.isfinite(c5[i]) and np.isfinite(c15[i]):
            u[i] = c5[i] > v5[i] and c15[i] > v15[i]
            dn_[i] = c5[i] < v5[i] and c15[i] < v15[i]
    a = first(u, S10 if S10 is not None else n)
    b = first(dn_, S10 if S10 is not None else n)
    cand = earliest((a, 1) if a is not None else None, (b, -1) if b is not None else None)
    if cand:
        out.append(('MTF_align', cand[0], cand[1]))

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


def prior5m_median(bars_day, sym):
    bl = bars_day.get(sym)
    if not bl:
        return None
    vols = defaultdict(float)
    for (mi, _o, _h, _l, _c, vv) in bl:
        vols[(mi - 555) // 5] += vv
    if not vols:
        return None
    return float(np.median(list(vols.values())))


def main():
    t0 = time.time()
    ps = PIT.PanelStats()

    def present(d):
        return sum(1 for st in ps.stats.values() if d in st)

    complete = [d for d in ps.dense if present(d) >= 0.9 * len(ps.eligible(d))]
    withhist = [d for d in complete if len(ps.prior_sessions(d, lookback=LOOKBACK)) >= MINHIST]
    cut = int(math.ceil(0.7 * len(withhist)))
    dev, locked = withhist[:cut], withhist[cut:]
    assert not any('2026-09-24' <= d <= '2026-09-30' for d in dev), 'LOCKED LEAK'
    print('dev %d locked %d (NOT read)' % (len(dev), len(locked)))
    daily, bars = load_daily(dev)

    cells = defaultdict(list)
    raw = defaultdict(int)
    for d in dev:
        elig = ps.eligible(d, turnover_min_cr=TURNOVER_MIN_CR, lookback=LOOKBACK, min_prior=MINHIST)
        elig = {s: x for s, x in elig.items()
                if not (s.upper().endswith('BEES') or s.upper().startswith('NIFTY') or 'ETF' in s.upper())}
        priors = ps.prior_sessions(d, lookback=LOOKBACK)
        pday = priors[-1] if priors else None
        pmap = {s: prior5m_median(bars.get(pday, {}), s) for s in bars.get(d, {})} if pday else {}
        for sym in sorted(bars.get(d, {})):
            if sym not in elig:
                continue
            bl = bars[d][sym]
            if len(bl) < 80 or float(bl[0][1]) < PRICE_MIN:
                continue
            X = arr(bl)
            dl = daily.get(sym, {}).get(pday) if pday else None
            dlhlc = (dl[1], dl[2], dl[3]) if dl else None
            seen = set()
            for (name, i, side) in signals(X, dlhlc, pmap.get(sym), float(bl[0][1]), bl):
                if name in seen:
                    continue
                seen.add(name)
                raw[name] += 1
                if name in EOD:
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
                cells[name].append({'session': d, 'symbol': sym, 'dir': side,
                                    'gross': float(gross), 'net7': float(gross - COST)})
        print('  %s total=%d (%.0fs)' % (d, sum(len(x) for x in cells.values()), time.time() - t0))

    def stats(recs):
        if not recs:
            return {'trades': 0}
        g = np.array([r['gross'] for r in recs]); net = g - COST
        bys = defaultdict(list)
        for r, x in zip(recs, net):
            bys[r['session']].append(x)
        sm = {s: float(np.mean(x)) for s, x in bys.items()}
        a = np.array(list(sm.values()))
        t = float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))) if len(a) >= 2 and a.std(ddof=1) > 0 else None
        return {'trades': len(recs), 'sessions': len(bys), 'symbols': len(set(r['symbol'] for r in recs)),
                'gross_mean_bp': float(g.mean()), 'net_mean_3bp': float(np.mean(g - 3)),
                'net_mean_7bp': float(net.mean()), 'net_mean_10bp': float(np.mean(g - 10)),
                'win_rate': float((net > 0).mean()),
                'positive_session_pct': sum(1 for x in sm.values() if x > 0) / len(sm),
                'long_trades': sum(1 for r in recs if r['dir'] > 0),
                'short_trades': sum(1 for r in recs if r['dir'] < 0),
                'session_t': t, 'session_mean_bp': float(a.mean()), 'session_net': sm}

    # NIFTY session returns (bp) — the beta regressor (declared in the pre-registration)
    nj = json.load(open(os.path.join(OHLCV, 'NIFTY.json')))
    nb = defaultdict(list)
    for cd in nj['candles']:
        if cd[0][:10] in dev:
            nb[cd[0][:10]].append(cd)
    nifty_ret = {}
    for d, rows in nb.items():
        rows.sort(key=lambda r: r[0])
        nifty_ret[d] = (float(rows[-1][4]) - float(rows[0][1])) / float(rows[0][1]) * 1e4

    reg = []
    sess_returns = {}
    for k in CELLS:
        s = stats(cells[k])
        s['cell'] = k; s['family'] = FAMILY[k]
        sess_returns[k] = s.pop('session_net', {})
        sr = sess_returns[k]
        xs = [nifty_ret.get(d, 0.0) for d in dev if d in sr]
        ys = [sr[d] for d in dev if d in sr]
        beta = resid = None
        if len(xs) >= 3 and np.std(xs) > 0:
            beta = float(np.polyfit(xs, ys, 1)[0]); resid = float(np.mean(ys) - beta * np.mean(xs))
        s['nifty_beta'] = beta
        s['nifty_resid_exp_bp'] = resid
        reg.append(s)

    testable = [r for r in reg if r.get('trades', 0) >= 150 and r.get('sessions', 0) >= 10]
    S = len(dev)
    obs = {}
    for r in testable:
        sr = sess_returns[r['cell']]
        a = np.array([sr[d] for d in dev if d in sr], float)
        obs[r['cell']] = float(a.mean() / (a.std(ddof=1) / math.sqrt(len(a)))) if len(a) >= 2 and a.std(ddof=1) > 0 else 0.0
    centered = np.array([[sess_returns[r['cell']].get(d, np.nan) for d in dev] for r in testable], float) \
        if testable else np.zeros((0, S))
    for i in range(len(testable)):
        a = centered[i]; centered[i] = a - np.nanmean(a)
    fin = np.isfinite(centered)
    B = 5000
    rng = np.random.default_rng(20261005)
    max_t = np.empty(B)
    for b in range(B):
        idx = rng.integers(0, S, S); signs = rng.choice(np.array([-1.0, 1.0]), S)
        sel = centered[:, idx] * signs; msk = fin[:, idx]
        cnt = msk.sum(1).astype(float)
        x = np.where(msk, sel, 0.0); ssum = x.sum(1); sq = (x * x).sum(1)
        var = np.where(cnt > 1, (sq - ssum * ssum / np.maximum(cnt, 1)) / np.maximum(cnt - 1, 1), 0.0)
        with np.errstate(invalid='ignore', divide='ignore'):
            tt = (ssum / np.maximum(cnt, 1)) / np.sqrt(var / np.maximum(cnt, 1))
        tt = np.where((cnt >= 2) & (var > 0), tt, -np.inf)
        max_t[b] = tt.max() if len(tt) else -np.inf
    p95 = float(np.percentile(max_t, 95))
    p50 = float(np.percentile(max_t, 50))
    p90 = float(np.percentile(max_t, 90))
    best = max(obs, key=lambda k: obs[k]) if obs else None
    best_t = obs.get(best) if best else None
    for r in reg:
        if r.get('trades', 0) >= 150 and r.get('sessions', 0) >= 10:
            r['adjusted_p'] = float((max_t >= obs[r['cell']]).mean())
            r['status'] = 'TESTABLE'
        else:
            r['status'] = 'UNTESTABLE'
    short = [r['cell'] for r in reg if r['status'] == 'TESTABLE'
             and r.get('adjusted_p', 1) < 0.10 and r.get('net_mean_7bp', -1) > 0 and r.get('net_mean_10bp', -1) > 0]
    verdict = 'DELTA FAIL' if (best_t is None or best_t <= p95) else ('DELTA PASS' if short else 'DELTA INCONCLUSIVE')

    results = {'batch': 'DELTA SWEEP (15 untested mechanisms)', 'dev_sessions': dev, 'locked_not_read': locked,
               'cost_primary': COST, 'cells': len(reg), 'testable_cells': len(testable),
               'maxT': {'B': B, 'p95_max_t': p95, 'null_p50': p50, 'null_p90': p90,
                        'observed_best_t': best_t, 'observed_best_cell': best},
               'verdict': verdict, 'shortlist': short}
    json.dump(results, open(os.path.join(OUT, 'results.json'), 'w'), indent=2, default=float)
    with open(os.path.join(OUT, 'cell_registry.jsonl'), 'w') as f:
        for r in reg:
            f.write(json.dumps(r, default=float) + '\n')
    json.dump({'observed_t': obs, 'p95_max_t': p95, 'B': B}, open(os.path.join(OUT, 'maxT_null.json'), 'w'),
              indent=2, default=float)
    json.dump(sess_returns, open(os.path.join(OUT, 'session_returns.json'), 'w'), indent=2, default=float)

    print('\n%-16s %-3s %6s %5s %8s %8s %8s %5s %6s' % (
        'cell', 'fam', 'trades', 'sess', 'gross', 'net7', 'net10', 'win', 'adjp'))
    for r in sorted(reg, key=lambda r: -r.get('net_mean_7bp', -999)):
        if r.get('trades', 0) == 0:
            print('%-16s %-3s %6d  (no trades)' % (r['cell'], r['family'], 0)); continue
        print('%-16s %-3s %6d %5d %8.2f %8.2f %8.2f %5.2f %6s' % (
            r['cell'], r['family'], r['trades'], r['sessions'], r['gross_mean_bp'],
            r['net_mean_7bp'], r['net_mean_10bp'], r['win_rate'],
            round(r.get('adjusted_p', 1), 3) if r['status'] == 'TESTABLE' else '-'))
    print('testable %d | best_t %s | p95 %.3f | verdict %s | shortlist %s'
          % (len(testable), best_t, p95, verdict, short))
    print('done %.0fs' % (time.time() - t0))


if __name__ == '__main__':
    main()
