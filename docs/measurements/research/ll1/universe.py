#!/usr/bin/env python
"""
research/ll1/universe.py — LL-1 POINT-IN-TIME BROAD UNIVERSE.

Given a panel {day: {sym: bars}} loaded through the stage DataGate, build per-session
eligible symbol sets using ONLY prior sessions (no look-ahead):

  * session turnover  = sum(close * volume) over the day's 1m bars
  * PIT baseline      = trailing mean session turnover over the prior LOOKBACK sessions
                        in which the symbol traded (>= MIN_PRIOR such sessions required)
  * eligible(day)     = symbols with baseline >= turnover_floor and >= MIN_BARS bars that day

This mirrors research/shadow/pit_universe.py but is LL-1-local and parameterised by a
liquidity floor so breadth can be measured at several floors.
"""
import collections

LOOKBACK = 20
MIN_PRIOR = 5
MIN_BARS = 200


def day_turnover(bars):
    return sum(float(b[4]) * float(b[5]) for b in bars)


def baseline_map(panel, lookback=LOOKBACK, min_prior=MIN_PRIOR):
    """-> {day: {sym: trailing_mean_turnover_inr}} using prior days present in the panel."""
    days = sorted(panel)
    per_sym_days = collections.defaultdict(list)
    turn = {}
    for d in days:
        for s, bars in panel[d].items():
            if len(bars) < MIN_BARS:
                continue
            per_sym_days[s].append(d)
            turn[(s, d)] = day_turnover(bars)
    base = {}
    for i, d in enumerate(days):
        idx = i - 1
        row = {}
        for s in panel[d]:
            if len(panel[d][s]) < MIN_BARS:
                continue
            prior = [p for p in per_sym_days[s] if p < d][-lookback:]
            if len(prior) < min_prior:
                continue
            row[s] = sum(turn[(s, p)] for p in prior) / len(prior)
        base[d] = row
    return base


def eligible_sets(panel, turnover_floor_cr=5.0, lookback=LOOKBACK, min_prior=MIN_PRIOR):
    """-> {day: set(sym)} with trailing mean turnover >= floor (crore)."""
    base = baseline_map(panel, lookback, min_prior)
    floor = turnover_floor_cr * 1e7
    return {d: {s for s, v in row.items() if v >= floor} for d, row in base.items()}


def eligible_sets_from_turnover(turn, sessions, turnover_floor_cr=5.0,
                                lookback=LOOKBACK, min_prior=MIN_PRIOR):
    """Same screen but from a prebuilt {sym: {day: turnover_inr}} index, so bars need
    never be resident for the whole calendar at once. sessions must be the ordered
    calendar (oldest first); baselines use only prior sessions."""
    sessions = sorted(sessions)
    floor = turnover_floor_cr * 1e7
    out = {}
    for i, d in enumerate(sessions):
        prior = sessions[max(0, i - lookback):i]
        row = set()
        for sym, dd in turn.items():
            vals = [dd[p] for p in prior if p in dd]
            if len(vals) < min_prior:
                continue
            if sum(vals) / len(vals) >= floor:
                row.add(sym)
        out[d] = row
    return out
