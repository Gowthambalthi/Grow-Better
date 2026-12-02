"""research/market_context/logic3_trend.py - SPEC 8.24K, daily trend with intraday entry.

Run only against the pre-registration in SPEC 8.24K. Grid and PASS/FAIL were frozen there
BEFORE this file existed; nothing below invents a parameter.

The three supplied logics run SEPARATELY (SPEC 8.24A "Separation"). This file implements
LOGIC 3 only. There is no code path that combines two logics.

THE DATA SPLIT, and why this file reads TWO stores:

  daily  data/ohlcv_3y - a daily store that PREDATES the 1m corpus. 319 authorized bars
         (2023-09-18 .. 2024-12-31). This is what makes the 200-day MA possible at all;
         8.24E wrongly declared the logic blocked because it only looked at ohlcv_1m.
         The 200-day MA first exists on 2024-07-10 (SPEC 8.24K).
  1m     data/ohlcv_1m - the authorized head, for the opening range, the intraday stop and
         the session closes.

  Both are cut at DATA_CUTOFF 2024-12-31 by datawindow. Nothing after it is read.

Contract (all from 8.24K):
  filter     on day T-1's DAILY close: close > MA50 and MA50 > MA200. Entry is on day T,
             and day T-1's close precedes day T's open, so there is no lookahead.
  range      high/low of 09:15-09:44 (the first 30 minutes) of the ENTRY day.
  volume     total volume in 09:15-09:44 >= V x the trailing 20-session mean of that same
             window, on sessions strictly before the entry day.
  entry      first 1m bar at or after 09:45 whose close > range high; filled at the NEXT
             bar's open (never the signal bar's close).
  stop       'range_low' := low of the breakout bar; 'atr15' := 1.5 x ATR(14) on daily
             bars. Fixed, not trailing. Checked on every 1m bar while held, before any
             close-based exit. A bar that OPENS through the stop fills at its open (8.3).
  exit       daily close < the 20-day low of prior session lows -> exit at the NEXT
             session's open; or a holding limit of N sessions -> exit at the open of
             session T+N.
  costs      single leg: primary 41.5578 bps (decides), sensitivity 17.51 bps.
  exempt     8.24K exempts this logic from 8.24A's session-close flat rule: it holds
             overnight by design. Overnight gap risk is NOT covered by the stop.

USAGE
  python research/market_context/logic3_trend.py --split discovery
"""
import argparse
import json
import math
import os
import pathlib
import sys

import numpy as np

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'research' / 'pybacktest'))
sys.path.insert(0, str(ROOT / 'research'))
sys.path.insert(0, str(ROOT / 'research' / 'moodengine'))

from pybacktest import bars as B          # noqa: E402
import datawindow as W                    # noqa: E402

M1 = ROOT / 'data' / 'ohlcv_1m'
DAILY = ROOT / 'data' / 'ohlcv_3y'
BHAV = ROOT / 'data' / 'nse_bhav' / 'raw'
SYMCACHE = HERE / 'logic3_symbols.json'

FROZEN_COST = 41.5578          # single leg - decides PASS/FAIL
MEASURED_COST = 17.51          # sensitivity only

WIN_START = '2024-06-05'
MA_FAST, MA_SLOW = 50, 200
ATR_N = 14
ATR_MULT = 1.5
OR_START, OR_END = 9 * 60 + 15, 9 * 60 + 45      # 09:15 .. 09:44
BREAK_FROM = 9 * 60 + 45                         # first bar allowed to break out
VOL_LOOKBACK = 20
LOW_LOOKBACK = 20

# Frozen grid - SPEC 8.24K
VS = (1.0, 1.5)
STOPS = ('range_low', 'atr15')
HOLDS = (5, 10)
CELLS = [(v, s, n) for v in VS for s in STOPS for n in HOLDS]


def mm_of(ts):
    s = str(ts)
    try:
        return int(s[11:13]) * 60 + int(s[14:16])
    except ValueError:
        return None


def t95(df):
    if df <= 0:
        return float('nan')
    z = 1.959963985
    if df >= 2000:
        return z
    g1 = (z ** 3 + z) / (4.0 * df)
    g2 = (5.0 * z ** 5 + 16.0 * z ** 3 + 3.0 * z) / (96.0 * df ** 2)
    g3 = (3.0 * z ** 7 + 19.0 * z ** 5 + 17.0 * z ** 3 - 15.0 * z) / (384.0 * df ** 3)
    return z + g1 + g2 + g3


def quarter(day):
    s = str(day)[:10]
    try:
        y, m = int(s[:4]), int(s[5:7])
    except ValueError:
        return None
    return '%dQ%d' % (y, (m - 1) // 3 + 1)


# ---------------------------------------------------------------- symbols
def authorized_symbols():
    """The 1m symbols that retain authorized bars (SPEC 8.24H: exactly the alphabetical
    head of the corpus). Cached, because the scan reads ~80 files of ~11 MB each."""
    if SYMCACHE.exists():
        try:
            j = json.load(open(SYMCACHE, encoding='utf-8'))
            if j.get('symbols'):
                return j['symbols'], j.get('scanned', 0)
        except Exception:
            pass
    files = sorted(f for f in os.listdir(M1) if f.endswith('.json'))
    out, scanned = [], 0
    for f in files[:90]:
        scanned += 1
        try:
            j = json.load(open(M1 / f, encoding='utf-8'))
        except Exception:
            continue
        cd = j.get('candles') or []
        auth = [c for c in cd if str(c[0])[:10] <= W.DATA_CUTOFF
                and str(c[0])[:10] >= WIN_START]
        if len(auth) >= 500:
            out.append(f[:-5])
    with open(SYMCACHE, 'w', encoding='utf-8') as fh:
        json.dump({'symbols': out, 'scanned': scanned}, fh, indent=1)
    return out, scanned


def load_daily(sym):
    """Authorized daily bars for `sym`, with MA50/MA200/ATR14 aligned to each bar.

    Returns {'days', 'close', 'ma50', 'ma200', 'atr'} or None.
    """
    p = DAILY / ('%s.json' % sym)
    if not p.exists():
        return None
    raw = B.read_symbol(str(p))
    if not raw or not raw.get('bars'):
        return None
    b = [x for x in raw['bars'] if str(x[0])[:10] <= W.DATA_CUTOFF]
    if len(b) < MA_SLOW + 5:
        return None
    days = [str(x[0])[:10] for x in b]
    c = np.array([x[4] for x in b], dtype=np.float64)
    h = np.array([x[2] for x in b], dtype=np.float64)
    lo = np.array([x[3] for x in b], dtype=np.float64)
    n = len(b)
    ma50 = np.full(n, np.nan)
    ma200 = np.full(n, np.nan)
    for i in range(MA_FAST - 1, n):
        ma50[i] = float(np.mean(c[i - MA_FAST + 1:i + 1]))
    for i in range(MA_SLOW - 1, n):
        ma200[i] = float(np.mean(c[i - MA_SLOW + 1:i + 1]))
    # TR and its simple 14-day mean (declared: np.mean, not Wilder smoothing)
    tr = np.full(n, np.nan)
    tr[0] = h[0] - lo[0]
    for i in range(1, n):
        tr[i] = max(h[i] - lo[i], abs(h[i] - c[i - 1]), abs(lo[i] - c[i - 1]))
    atr = np.full(n, np.nan)
    for i in range(ATR_N - 1, n):
        atr[i] = float(np.mean(tr[i - ATR_N + 1:i + 1]))
    return {'days': days, 'close': c, 'high': h, 'low': lo,
            'ma50': ma50, 'ma200': ma200, 'atr': atr, 'index': {d: i for i, d in enumerate(days)}}


def load_sessions_1m(sym):
    """Authorized 1m bars for `sym`, grouped by session, plus the per-session aggregates
    the logic needs. Processed one symbol at a time so the corpus is never fully resident."""
    p = M1 / ('%s.json' % sym)
    if not p.exists():
        return None
    raw = B.read_symbol(str(p))
    if not raw or not raw.get('bars'):
        return None
    b = [x for x in raw['bars'] if WIN_START <= str(x[0])[:10] <= W.DATA_CUTOFF]
    if not b:
        return None
    sess = []
    cur = None
    for x in b:
        d = str(x[0])[:10]
        if cur is None or d != cur['day']:
            cur = {'day': d, 'ts': [], 'o': [], 'h': [], 'l': [], 'c': [], 'v': []}
            sess.append(cur)
        cur['ts'].append(str(x[0]))
        cur['o'].append(x[1])
        cur['h'].append(x[2])
        cur['l'].append(x[3])
        cur['c'].append(x[4])
        cur['v'].append(x[5])
    out = []
    for s in sess:
        if len(s['ts']) < 20:
            continue
        mins = [mm_of(t) for t in s['ts']]
        idx = [i for i, m in enumerate(mins) if m is not None and OR_START <= m < OR_END]
        if not idx:
            continue
        s['mins'] = mins
        s['or_high'] = max(s['h'][i] for i in idx)
        s['or_low'] = min(s['l'][i] for i in idx)
        s['or_vol'] = float(sum(s['v'][i] for i in idx))
        s['or_last'] = idx[-1]
        s['o'] = np.array(s['o'], dtype=np.float64)
        s['h'] = np.array(s['h'], dtype=np.float64)
        s['l'] = np.array(s['l'], dtype=np.float64)
        s['c'] = np.array(s['c'], dtype=np.float64)
        out.append(s)
    return out


# ---------------------------------------------------------------- trade logic
def find_entry(s, v_mult, vol_hist):
    """First bar at/after 09:45 closing above the opening-range high, subject to the
    volume filter. Returns (sig_i, entry_i, stop_hint) or None."""
    if not vol_hist or len(vol_hist) < 10:
        return None
    avg = float(np.mean(vol_hist[-VOL_LOOKBACK:]))
    need = v_mult * avg
    if need <= 0 or s['or_vol'] < need:
        return None
    for i in range(s['or_last'] + 1, len(s['ts'])):
        m = s['mins'][i]
        if m is None or m < BREAK_FROM:
            continue
        if s['c'][i] > s['or_high']:
            if i + 1 >= len(s['ts']):
                return None
            return i, i + 1
    return None


def simulate(sessions, si, ei, stop_level, hold):
    """One trade. `sessions` is the symbol's session list, `si` the entry session index.

    Returns (gross_bps, exit_day, exit_reason) or None if it cannot be resolved.
    """
    s = sessions[si]
    entry = float(s['o'][ei])
    if not (entry > 0) or not (stop_level < entry):
        return None
    # remainder of the entry session
    for k in range(ei, len(s['ts'])):
        if s['l'][k] <= stop_level:
            px = float(s['o'][k]) if s['o'][k] < stop_level else stop_level
            return (px / entry - 1.0) * 1e4, s['day'], 'stop'
    # subsequent sessions
    for held in range(1, hold + 1):
        j = si + held
        if j >= len(sessions):
            last = sessions[-1]
            return (float(last['c'][-1]) / entry - 1.0) * 1e4, last['day'], 'data_end'
        t = sessions[j]
        # intraday stop first, then the close-based exit
        for k in range(len(t['ts'])):
            if t['l'][k] <= stop_level:
                px = float(t['o'][k]) if t['o'][k] < stop_level else stop_level
                return (px / entry - 1.0) * 1e4, t['day'], 'stop'
        if held == hold:
            if j + 1 < len(sessions):
                nx = float(sessions[j + 1]['o'][0])
                return (nx / entry - 1.0) * 1e4, sessions[j + 1]['day'], 'hold'
            return (float(t['c'][-1]) / entry - 1.0) * 1e4, t['day'], 'data_end'
        # daily close below the 20-day low of prior session lows
        prior = sessions[max(0, j - LOW_LOOKBACK):j]
        if len(prior) >= 5:
            low20 = min(float(min(p['l'])) for p in prior)
            if float(t['c'][-1]) < low20:
                if j + 1 < len(sessions):
                    nx = float(sessions[j + 1]['o'][0])
                    return (nx / entry - 1.0) * 1e4, sessions[j + 1]['day'], 'daily_low'
                return (float(t['c'][-1]) / entry - 1.0) * 1e4, t['day'], 'data_end'
    return None


def market_proxy(lo, hi):
    """Broad market proxy from NSE bhavcopy (see logic2_pairs.market_proxy)."""
    import csv
    out = {}
    if not BHAV.exists():
        return out
    lo_k, hi_k = lo.replace('-', ''), hi.replace('-', '')
    for fn in sorted(os.listdir(BHAV)):
        if not (fn.startswith('sec_bhavdata_full_') and fn.endswith('.csv')):
            continue
        key = fn[len('sec_bhavdata_full_'):-4]
        if not (lo_k <= key <= hi_k):
            continue
        try:
            with open(BHAV / fn, encoding='utf-8', errors='ignore') as fh:
                rets = []
                for raw_row in csv.DictReader(fh):
                    row = {(k or '').strip(): v for k, v in raw_row.items()}
                    if (row.get('SERIES') or '').strip() != 'EQ':
                        continue
                    try:
                        prev = float(row['PREV_CLOSE'])
                        close = float(row['CLOSE_PRICE'])
                        qty = float(row['TTL_TRD_QTY']) if 'TTL_TRD_QTY' in row else float(row['TTL_TRD_QNTY'])
                    except (KeyError, TypeError, ValueError):
                        continue
                    if prev > 0 and close > 0 and qty > 0:
                        rets.append(close / prev - 1.0)
        except OSError:
            continue
        if len(rets) >= 100:
            out['%s-%s-%s' % (key[:4], key[4:6], key[6:8])] = float(np.mean(rets))
    return out


# ---------------------------------------------------------------- judging
def judge(name, trips, day_regime, cost, regime_ok=True):
    n = len(trips)
    if n == 0:
        print('  %-22s n=0' % name)
        return False, 0, None
    nets = np.array([t['net'] for t in trips], dtype=np.float64)
    mean = float(np.mean(nets))
    sd = float(np.std(nets, ddof=1)) if n > 1 else float('nan')
    se = sd / math.sqrt(n) if n > 1 else float('nan')
    tc = t95(n - 1) if n > 1 else float('nan')
    lo = mean - tc * se if n > 1 else float('nan')
    hi = mean + tc * se if n > 1 else float('nan')
    win = float(np.mean([t['net'] > 0 for t in trips])) * 100.0
    gross = float(np.mean([t['gross'] for t in trips]))
    q = {}
    for t in trips:
        q.setdefault(t['quarter'], []).append(t['net'])
    qs = sorted(q)
    q_pos = [x for x in qs if np.mean(q[x]) > 0]
    need_q = len(qs) // 2 + 1
    up = [t['net'] for t in trips if day_regime.get(t['day'], 0.0) > 0]
    dn = [t['net'] for t in trips if day_regime.get(t['day'], 0.0) < 0]
    up_m = float(np.mean(up)) if up else None
    dn_m = float(np.mean(dn)) if dn else None
    both = up_m is not None and dn_m is not None and up_m > 0 and dn_m > 0
    r1, r2, r3 = n >= 200, mean > 0, lo > 0
    r4 = len(q_pos) >= need_q and both
    if not regime_ok and r1 and r2 and r3 and len(q_pos) >= need_q:
        passed, state = False, 'UNDECIDABLE (regime proxy unavailable)'
    else:
        passed = r1 and r2 and r3 and r4
        state = 'PASS' if passed else 'FAIL'
    print('  %-22s n=%6d win=%5.1f%% gross=%8.2f net=%9.2f  CI95[%9.2f,%9.2f]'
          % (name, n, win, gross, mean, lo, hi))
    print('      quarters: %s | up: %s  down: %s' % (
        ', '.join('%s %+.2f' % (x, np.mean(q[x])) for x in qs),
        'n/a' if up_m is None else '%+.2f' % up_m,
        'n/a' if dn_m is None else '%+.2f' % dn_m))
    print('      rules: n>=200 %s | net>0 %s | CI-lo>0 %s | regimes %s   => %s'
          % (r1, r2, r3, r4, state))
    return passed, n, mean


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--split', default='discovery',
                    choices=['discovery', 'heldout', 'authorized'])
    ap.add_argument('--cell', default=None, help='heldout: V=1.5,S=atr15,N=5')
    ap.add_argument('--limit', type=int, default=0, help='debug: first N symbols')
    args = ap.parse_args()

    syms, scanned = authorized_symbols()
    if args.limit:
        syms = syms[:args.limit]
    print('=== SPEC 8.24K - LOGIC 3: DAILY TREND, INTRADAY ENTRY ===')
    print('split=%s | %d authorized 1m symbols (scanned %d corpus files)'
          % (args.split, len(syms), scanned))
    print('daily store data/ohlcv_3y: authorized bars to %s | 1m store: %s..%s'
          % (W.DATA_CUTOFF, WIN_START, W.DATA_CUTOFF))
    print('cost: PASS decided at %.4f bps; %.2f bps shown as sensitivity'
          % (FROZEN_COST, MEASURED_COST))
    print('NOTE: run separately from Logic 1 and Logic 2 - no combination (SPEC 8.24A).')
    print('EXEMPT from 8.24A session-close flat: holds overnight by design (8.24K).')
    print()

    # cell -> trips. One pass over the corpus fills all 8 cells.
    acc = {c: [] for c in CELLS}
    cand = {c: 0 for c in CELLS}
    used = 0
    filtered_days = 0
    for sym in syms:
        d = load_daily(sym)
        if d is None:
            continue
        ss = load_sessions_1m(sym)
        if not ss:
            continue
        ss = [s for s in ss if args.split == 'authorized'
              or W.split_of(s['day']) == args.split]
        if len(ss) < 25:
            continue
        used += 1
        vol_hist = []
        for si, s in enumerate(ss):
            day = s['day']
            # ---- daily filter, evaluated on the PRIOR session's close (8.24K)
            prev = ss[si - 1]['day'] if si > 0 else None
            if prev is None:
                vol_hist.append(s['or_vol'])
                continue
            di = d['index'].get(prev)
            ok = False
            if di is not None:
                m50, m200, cl = d['ma50'][di], d['ma200'][di], d['close'][di]
                if np.isfinite(m50) and np.isfinite(m200):
                    ok = bool(cl > m50 and m50 > m200)
            if not ok:
                filtered_days += 1
                vol_hist.append(s['or_vol'])
                continue
            atr = d['atr'][di] if di is not None else float('nan')
            for v, sm, hold in CELLS:
                fe = find_entry(s, v, vol_hist)
                if fe is None:
                    continue
                sig_i, entry_i = fe
                if sm == 'range_low':
                    stop = float(s['l'][sig_i])
                else:
                    if not np.isfinite(atr):
                        continue
                    stop = float(s['o'][entry_i]) - ATR_MULT * float(atr)
                res = simulate(ss, si, entry_i, stop, hold)
                if res is None:
                    continue
                gross, xday, why = res
                cand[(v, sm, hold)] += 1
                acc[(v, sm, hold)].append({
                    'day': day, 'quarter': quarter(day), 'gross': gross,
                    'net': gross - FROZEN_COST, 'why': why, 'sym': sym})
            vol_hist.append(s['or_vol'])
        if used % 15 == 0:
            print('  ... %d symbols processed, %d cells have trades'
                  % (used, sum(1 for c in CELLS if acc[c])))

    if not used:
        raise SystemExit('no symbols usable on split=%s' % args.split)
    alldays = sorted({t['day'] for c in CELLS for t in acc[c]})
    if not alldays:
        raise SystemExit('no trades at all — nothing to judge')
    reg = market_proxy(alldays[0], alldays[-1])
    print('symbols used: %d | entry days filtered out by the 50>200 rule: %d'
          % (used, filtered_days))
    print('market proxy: %d bhavcopy days | trade days %s .. %s'
          % (len(reg), alldays[0], alldays[-1]))
    print()

    results = []
    best = None
    for v, sm, hold in CELLS:
        nm = 'V=%.1f %s N=%d' % (v, sm, hold)
        if args.cell:
            want = dict(x.split('=') for x in args.cell.split(','))
            if (abs(float(want['V']) - v) > 1e-9 or want['S'] != sm
                    or int(want['N']) != hold):
                continue
        trips = acc[(v, sm, hold)]
        passed, n, mean = judge(nm, trips, reg, FROZEN_COST, regime_ok=bool(reg))
        # exit mix and sensitivity
        if trips:
            ex = {}
            for t in trips:
                ex[t['why']] = ex.get(t['why'], 0) + 1
            print('      exits: %s' % ', '.join('%s %d' % kv for kv in sorted(ex.items())))
            print('      @%.2f bps (measured): mean net %+.2f'
                  % (MEASURED_COST, float(np.mean([t['gross'] - MEASURED_COST
                                                   for t in trips]))))
        results.append({'V': v, 'stop': sm, 'N': hold, 'n': n, 'net': mean,
                        'pass': passed})
        if n >= 200 and (best is None or (mean is not None and mean > best['net'])):
            best = {'V': v, 'stop': sm, 'N': hold, 'n': n, 'net': mean}
        print()

    print('=' * 78)
    if args.cell:
        r = results[0] if results else None
        print('HELD-OUT (%s) - cell %s : %s'
              % (args.split, args.cell, 'PASS' if (r and r['pass']) else 'FAIL'))
    else:
        winners = [r for r in results if r['pass']]
        print('DISCOVERY - %d of %d cells PASS the frozen rule (SPEC 8.24B)'
              % (len(winners), len(results)))
        if winners:
            print('best discovery cell: %s' % json.dumps(best))
            print('run held-out ONCE: --split heldout --cell V=%s,S=%s,N=%s'
                  % (best['V'], best['stop'], best['N']))
        else:
            print('LOGIC 3: FAIL on discovery. Not re-tuned (SPEC 6.2).')
            print('If n is far below 200, this is an UNDERPOWERED result, not a proven '
                  'negative edge - see SPEC 8.24K.')
    print('=' * 78)

    out = HERE / ('logic3_%s.json' % args.split)
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump({'split': args.split, 'symbols': used, 'cells': results,
                   'best': best}, fh, indent=1)
    print('wrote %s' % out)


if __name__ == '__main__':
    main()
