#!/usr/bin/env python
"""
research/shadow/or1_frozen.py — FROZEN OR1 implementation (must never be edited after results)

This is the exact logic tested in research/mechanism-discovery/run_i1.py. The shadow phase must
use THIS code unchanged. Any change invalidates the shadow experiment.

Frozen definition:
  OR1 — OPENING-RANGE IMBALANCE -> CONTINUATION
    OR            : 09:15-09:45 IST
    quartile      : OR close in top/bottom 25% (frac >= 0.75 long / <= 0.25 short)
    aggression    : opening signed volume >= 60% one-sided
    materiality   : OR_range >= 0.35 x trailing median daily range (point-in-time)
    liquidity     : point-in-time mean daily turnover >= 25 Cr (applied by the caller)
    breakout      : 5m close outside OR
    hold          : no 5m close back inside OR
    trigger       : new 5m extreme beyond the breakout bar (>= 2 bars after breakout)
    entry         : next 1m bar open; NO new entries after 14:50
    exit          : target = entry +/- 1.0 x OR_range ; stop = OR midpoint ; hard exit 15:00
    intrabar      : STOP assumed first when a bar could hit both
    independence  : one signal per symbol per session (first trigger)
"""
OR_QUARTILE = 0.25
ONESHOT = 0.60
RANGE_MULT = 0.35
NO_ENTRY_AFTER = 14 * 60 + 50
EXIT_TIME = 15 * 60
OR_START = 9 * 60 + 15
OR_END = 9 * 60 + 45


def hhmm_to_min(s):
    h, m = s.split(':')
    return int(h) * 60 + int(m)


def make_5m(one_min):
    out = {}
    for (m, o, h, l, c, v) in one_min:
        b = (m - OR_START) // 5
        if b < 0:
            continue
        k = out.get(b)
        if k is None:
            out[b] = [o, h, l, c, v]
        else:
            k[1] = max(k[1], h); k[2] = min(k[2], l); k[3] = c; k[4] += v
    return out


def evaluate(sym, day, one_min, tr_range):
    """Return a trade dict or None. Exact copy of the tested implementation."""
    or_bars = [b for b in one_min if OR_START <= b[0] < OR_END]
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

    entry_min = OR_START + 5 * (trigger_b + 1)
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
        'gross_bp': gross_bp, 'hold_min': exit_min - entry_min_actual,
    }
