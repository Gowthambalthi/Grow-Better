#!/usr/bin/env python
"""
research/ll1/engine.py — LL-1 CROSS-SECTIONAL LEAD-LAG CATCH-UP LEARNING ENGINE.

Hypothesis (LL-1): a strong 5m move in a cross-sectional LEADER factor, combined with a
stock LAGGING that factor and then beginning to catch up on the 1m, predicts a continued
move in the catch-up direction over the next minutes.

Timing contract (NO look-ahead, enforced by construction):
  * context bar   : a COMPLETED 5m bin ending at minute E (bins start 09:15)
  * confirmation  : the 1m bar at minute E+1 must close in the catch-up direction
  * entry         : OPEN of minute E+2     (never the confirmation bar itself)
  * horizon h     : exit at CLOSE of minute entry_min + h - 1 (holds h one-minute bars)
  * forward path  : highs/lows from entry_min..entry_min+maxh-1 for MFE/MAE

Everything the signal uses is available at the close of minute E+1; the entry is strictly
later. Cross-sectional statistics (leader factor) use ONLY the completed bin E.

Parameters are data, not code: every experiment is one dict (see experiments.py).
"""
import collections

OPEN_MIN = 9 * 60 + 15     # 09:15
CLOSE_MIN = 15 * 60 + 29   # last 1m bar
BIN = 5
NBINS = (CLOSE_MIN - OPEN_MIN + 1) // BIN   # 75

DEFAULT_PARAMS = {
    'leader_k': 50,            # top-K by 5m return; or 'median' for the broad eligible median
    'leader_min': 0.0020,      # leader factor 5m return threshold (fraction)
    'lag_min': 0.0040,         # required |stock 5m return - leader 5m return|
    'lag_side': 'both',        # 'both' | 'lag' (stock behind) | 'lead' (stock ahead)
    'confirm': 'close_dir',    # 'close_dir' (1m confirmation closes in catch-up dir) | 'none'
    'window': (10 * 60 + 15, 14 * 60 + 15),   # decision minute range for bin end E
    'min_symbols': 200,        # leader factor needs this many stocks in the bin
    'horizons': (1, 3, 5, 10, 15, 30, 60),
    'max_horizon': 60,
    'invert': False,           # inverse-direction LEARNING version (LONG<->SHORT)
    'max_per_symbol_session': 1,
}


def hm(s):
    h, m = s.split(':')
    return int(h) * 60 + int(m)


def build_5m(bars):
    """bars: [(min,o,h,l,c,v)] sorted. -> {bin_k: (o,h,l,c,v, start_min, end_min)} for
    COMPLETE bins only (all 5 minutes present)."""
    by_min = {b[0]: b for b in bars}
    out = {}
    for k in range(NBINS):
        start = OPEN_MIN + k * BIN
        mins = [start + i for i in range(BIN)]
        if any(mn not in by_min for mn in mins):
            continue
        o = by_min[mins[0]][1]
        h = max(by_min[mn][2] for mn in mins)
        l = min(by_min[mn][3] for mn in mins)
        c = by_min[mins[-1]][4]
        v = sum(by_min[mn][5] for mn in mins)
        out[k] = (o, h, l, c, v, start, start + BIN - 1)
    return out


def _close_at(bars_by_min, minute):
    b = bars_by_min.get(minute)
    return b[4] if b else None


def generate(panel, params=None, eligible=None):
    """panel: {day: {sym: [(min,o,h,l,c,v)]}}. eligible: {day: set(sym)} optional filter.

    Returns a list of trade dicts. Each dict carries the signal inputs and forward outcomes.
    """
    p = dict(DEFAULT_PARAMS)
    if params:
        p.update(params)
    horizons = tuple(p['horizons'])
    maxh = max(p['horizons'])
    trades = []

    for day in sorted(panel):
        syms = panel[day]
        if eligible is not None:
            allow = eligible.get(day, set())
            syms = {s: b for s, b in syms.items() if s in allow}
        if len(syms) < p['min_symbols']:
            continue

        by_min = {s: {b[0]: b for b in bars} for s, bars in syms.items()}
        bins = {s: build_5m(bars) for s, bars in syms.items()}

        per_symbol_count = collections.Counter()
        for k in range(1, NBINS):
            prev_end = OPEN_MIN + (k - 1) * BIN + BIN - 1
            cur_end = OPEN_MIN + k * BIN + BIN - 1
            if not (p['window'][0] <= cur_end <= p['window'][1]):
                continue

            # 5m returns for this completed bin, cross-sectionally
            r5 = {}
            for s in syms:
                b_cur = bins[s].get(k)
                b_prev = bins[s].get(k - 1)
                if not b_cur or not b_prev:
                    continue
                if b_prev[3] <= 0:
                    continue
                r5[s] = b_cur[3] / b_prev[3] - 1.0
            if len(r5) < p['min_symbols']:
                continue

            if p['leader_k'] == 'median':
                vals = sorted(r5.values())
                L = vals[len(vals) // 2]
            else:
                top = sorted(r5.values(), reverse=True)[:int(p['leader_k'])]
                L = sum(top) / len(top) if top else 0.0

            if abs(L) < p['leader_min']:
                continue
            leader_up = L > 0

            for s in syms:
                if s not in r5:
                    continue
                if per_symbol_count[s] >= p['max_per_symbol_session']:
                    continue
                lag = r5[s] - L
                # stock lagging a positive leader -> lag <= -lag_min ; negative leader -> lag >= +lag_min
                want_long = leader_up and lag <= -p['lag_min']
                want_short = (not leader_up) and lag >= p['lag_min']
                if p['lag_side'] == 'lag' and not (want_long or want_short):
                    continue
                if p['lag_side'] == 'lead':
                    # stock ahead of a positive leader (momentum-continuation variant)
                    want_long = leader_up and lag >= p['lag_min']
                    want_short = (not leader_up) and lag <= -p['lag_min']
                if not (want_long or want_short):
                    continue

                signal_side = 'LONG' if want_long else 'SHORT'

                # ---- confirmation: 1m bar at minute cur_end+1 (on the ORIGINAL side) ----
                conf_min = cur_end + 1
                entry_min = cur_end + 2
                cb = by_min[s].get(conf_min)
                eb = by_min[s].get(entry_min)
                if not cb or not eb:
                    continue
                if p['confirm'] == 'close_dir':
                    conf_up = cb[4] >= cb[1]
                    if signal_side == 'LONG' and not conf_up:
                        continue
                    if signal_side == 'SHORT' and conf_up:
                        continue

                # inverse-direction version: identical timestamp/entry, only direction flips
                side = signal_side
                if p['invert']:
                    side = 'SHORT' if side == 'LONG' else 'LONG'

                entry_px = eb[1]   # open of entry minute
                if entry_px <= 0:
                    continue

                fwd = {}
                ok = True
                for h in horizons:
                    exit_min = entry_min + h - 1
                    xb = by_min[s].get(exit_min)
                    if not xb:
                        ok = False
                        break
                    r = xb[4] / entry_px - 1.0
                    fwd[h] = (r if side == 'LONG' else -r) * 1e4   # bp in trade direction
                if not ok:
                    continue
                mfe = mae = None
                hi = lo = None
                for mn in range(entry_min, entry_min + maxh):
                    bb = by_min[s].get(mn)
                    if not bb:
                        continue
                    if hi is None or bb[2] > hi:
                        hi = bb[2]
                    if lo is None or bb[3] < lo:
                        lo = bb[3]
                if hi is not None:
                    if side == 'LONG':
                        mfe = (hi / entry_px - 1) * 1e4
                        mae = (lo / entry_px - 1) * 1e4
                    else:
                        mfe = (entry_px / lo - 1) * 1e4
                        mae = (entry_px / hi - 1) * 1e4

                per_symbol_count[s] += 1
                trades.append({
                    'day': day, 'symbol': s, 'side': side,
                    'bin_end_min': cur_end, 'confirm_min': conf_min, 'entry_min': entry_min,
                    'leader_ret_5m': round(L, 6), 'stock_ret_5m': round(r5[s], 6),
                    'lag_5m': round(lag, 6),
                    'entry_px': entry_px,
                    'fwd_bp': {str(h): round(fwd[h], 3) for h in horizons},
                    'mfe_bp': round(mfe, 2) if mfe is not None else None,
                    'mae_bp': round(mae, 2) if mae is not None else None,
                })
    return trades


def forward_bp(bars_by_min, entry_min, side, h):
    """Directional bp of holding h 1m bars from entry_min OPEN to close of entry_min+h-1.
    Returns None if either bar is absent."""
    eb = bars_by_min.get(entry_min)
    xb = bars_by_min.get(entry_min + h - 1)
    if not eb or not xb or eb[1] <= 0:
        return None
    r = xb[4] / eb[1] - 1.0
    return (r if side == 'LONG' else -r) * 1e4


# ---------------------------------------------------------------------------
def summarize(trades, cost_bp=7.0, primary_h=30):
    """Section-14 rare-event economics for one version."""
    n = len(trades)
    if not n:
        return {'signals': 0, 'sessions': 0, 'symbols': 0}
    gross = [t['fwd_bp'][str(primary_h)] for t in trades]
    net = [g - cost_bp for g in gross]
    wins = [x for x in net if x > 0]
    tos = sum(1 for x in net if x == 0)
    losses = [x for x in net if x < 0]
    gp = sum(wins)
    gl = -sum(losses)
    sessions = len(set(t['day'] for t in trades))
    syms = len(set(t['symbol'] for t in trades))
    day_counts = collections.Counter(t['day'] for t in trades)
    best_day = max(day_counts.values())
    net_sorted = sorted(net)
    return {
        'signals': n,
        'sessions': sessions,
        'symbols': syms,
        'net_expectancy_bp': round(sum(net) / n, 3),
        'gross_expectancy_bp': round(sum(gross) / n, 3),
        'win_rate': round(len(wins) / n, 4),
        'avg_win_bp': round(gp / len(wins), 2) if wins else 0.0,
        'avg_loss_bp': round(-gl / len(losses), 2) if losses else 0.0,
        'profit_factor': round(gp / gl, 3) if gl > 0 else None,
        'median_net_bp': round(net_sorted[n // 2], 2),
        'p10_net_bp': round(net_sorted[int(n * 0.1)], 2) if n >= 10 else None,
        'signals_per_session': round(n / sessions, 3) if sessions else 0,
        'concentration_top_day': round(best_day / n, 3),
        'avg_mfe_bp': round(sum(t['mfe_bp'] for t in trades if t['mfe_bp'] is not None) /
                            max(1, sum(1 for t in trades if t['mfe_bp'] is not None)), 2),
        'avg_mae_bp': round(sum(t['mae_bp'] for t in trades if t['mae_bp'] is not None) /
                            max(1, sum(1 for t in trades if t['mae_bp'] is not None)), 2),
        'long_share': round(sum(1 for t in trades if t['side'] == 'LONG') / n, 3),
        'primary_horizon': primary_h,
        'cost_bp': cost_bp,
    }
