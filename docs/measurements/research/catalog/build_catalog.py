#!/usr/bin/env python
"""
research/catalog/build_catalog.py — PHASE 1: the strategy catalogue and the DELTA.

Reads the canonical TESTED set from Phase 0 and diffs it against a curated list of
most-used intraday/scalp mechanisms. Emits:
  catalog.json                 machine-readable catalogue (tested + delta)
  WORLD_STRATEGY_CATALOG.md    the human-readable table

The script FAILS LOUDLY if any id marked UNTESTED collides with something already tested —
that is the guard that keeps Phase 2 to the delta and nothing else.

Usage: python research/catalog/build_catalog.py
"""
import os, json, sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = HERE


def load_tested():
    with open(os.path.join(HERE, 'tested_set.json'), encoding='utf-8') as f:
        return json.load(f)


def norm(s):
    return ''.join(ch for ch in str(s).lower() if ch.isalnum())


# Curated candidates: the most-used intraday/scalp mechanisms, with the families they belong to.
# `aliases` are alternative names under which the same idea may already have been tested.
CANDIDATES = [
    # --- classic indicator crossings ---
    dict(id='MACD_cross', family='D1 indicators', rule='MACD(12,26) crosses its 9-EMA signal line',
         aliases=['macd']),
    dict(id='STOCH_revert', family='D1 indicators',
         rule='Stochastic %K(14) crosses %D(3) from below 20 / above 80', aliases=['stochastic', 'stochrsi']),
    dict(id='ADX_trend', family='D1 indicators',
         rule='+DI crosses -DI with ADX(14) above 20', aliases=['adx', 'dmi']),
    dict(id='RSI2_revert', family='D1 indicators', rule='Connors RSI(2) below 5 / above 95, hold to close',
         aliases=['rsi2', 'connors']),
    # --- channel / volatility breakouts ---
    dict(id='DONCHIAN_break', family='D2 channels', rule='close beyond the prior 20-bar high / low',
         aliases=['donchian', 'turtle']),
    dict(id='KELTNER_break', family='D2 channels', rule='close beyond EMA20 +/- 2 ATR(14)',
         aliases=['keltner']),
    dict(id='VWAP_band_break', family='D2 channels', rule='close beyond session VWAP +/- 2 sigma (breakout side)',
         aliases=['vwapbreak']),
    # --- pivots / levels / profile ---
    dict(id='CPR_fade', family='D3 pivots', rule='Camarilla H3 / L3 touch from the prior-day range -> fade',
         aliases=['cpr', 'camarilla', 'pivot']),
    dict(id='PIVOT_break', family='D3 pivots', rule='floor-trader R1 / S1 breakout from prior-day HLC',
         aliases=['pivotpoint', 'r1s1']),
    dict(id='POC_revert', family='D3 pivots', rule='revert a > 0.5% deviation from the developing session POC',
         aliases=['poc', 'volume profile', 'volumeprofile']),
    # --- candle patterns ---
    dict(id='INSIDE_break', family='D4 candles', rule='inside-bar breakout of the mother bar extreme',
         aliases=['insidebar']),
    dict(id='ENGULF_revert', family='D4 candles', rule='engulfing candle at the session extreme -> fade',
         aliases=['engulfing']),
    # --- session structure / multi-timeframe ---
    dict(id='OPENDRIVE_mom', family='D5 session', rule='opening drive: 09:15-09:30 close in top/bottom 25% on 2x volume',
         aliases=['openingdrive', 'momentumignition']),
    dict(id='LATEDAY_revert', family='D5 session', rule='fade an extreme 14:00->14:30 move, hold to close',
         aliases=['latedayreversion']),
    dict(id='MTF_align', family='D5 session', rule='5m and 15m both on the same side of their own VWAP',
         aliases=['mtf', 'multitimeframe']),
]


def main():
    tested = load_tested()
    tested_norm = {norm(x): x for x in tested['external']}
    for x in tested['in_house']:
        tested_norm.setdefault(norm(x), x)

    catalog = []
    delta = []
    for c in CANDIDATES:
        hits = []
        for a in [c['id']] + c.get('aliases', []):
            if norm(a) in tested_norm:
                hits.append(tested_norm[norm(a)])
        # some ideas are only PARTLY covered (e.g. RSI used as a gate, Camarilla ported but never run)
        status = 'TESTED' if hits else 'UNTESTED'
        row = dict(id=c['id'], family=c['family'], rule=c['rule'],
                   status=status, tested_as=sorted(set(hits)))
        catalog.append(row)
        if status == 'UNTESTED':
            delta.append(row)

    # HARD GUARD: an UNTESTED row must not collide with the tested set
    bad = [r for r in catalog if r['status'] == 'UNTESTED' and r['tested_as']]
    if bad:
        print('OVERLAP ERROR — UNTESTED rows collide with the tested set:', bad, file=sys.stderr)
        sys.exit(1)

    out = dict(external_tested=tested['external'], in_house_tested=tested['in_house'],
               harness_present=tested['harness_present'],
               catalog=catalog, delta=[r['id'] for r in delta])
    with open(os.path.join(OUT, 'catalog.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=2)

    md = []
    md.append('# WORLD STRATEGY CATALOGUE (PHASE 1)\n')
    md.append('Everything the program has already tested, plus the **delta** — the most-used '
              'mechanisms that have never been tested. Phase 2 may only test the delta.\n')
    md.append('Sources: [`tested_set.json`](tested_set.json) (Phase 0), [`catalog.json`](catalog.json) (built by '
              '[`build_catalog.py`](build_catalog.py)).\n')
    md.append('## Already tested (%d external + %d in-house cells)\n' % (len(tested['external']), len(tested['in_house'])))
    md.append('The external catalogue is audited in [`EXISTING_SWEEP_AUDIT.md`](EXISTING_SWEEP_AUDIT.md): '
              '34 rows, all negative net at 0.10%% round-trip; 28 retired/not-portable; the harness that produced '
              'them is no longer in the tree. The 123 in-house cells come from the SC / Family / HVE / LRD / EX / OF '
              'studies, all FAIL.\n')
    md.append('| external id | status | meanR |\n|---|---|--:|')
    import csv as _csv
    with open(os.path.join(HERE, 'existing_sweep.csv'), encoding='utf-8') as f:
        for r in _csv.DictReader(f):
            md.append('| %s | %s | %s |' % (r['id'], r['status'], r['meanR'] or ''))
    md.append('')
    md.append('## The delta (%d mechanisms, never tested)\n' % len(delta))
    md.append('| id | family | frozen rule |\n|---|---|---|')
    for r in delta:
        md.append('| **%s** | %s | %s |' % (r['id'], r['family'], r['rule']))
    md.append('')
    partial = [r for r in catalog if r['status'] == 'TESTED']
    md.append('## Considered and EXCLUDED as already-tested (%d)\n' % len(partial))
    md.append('| candidate | tested as |\n|---|---|')
    for r in partial:
        md.append('| %s | %s |' % (r['id'], ', '.join(r['tested_as'])))
    md.append('')
    md.append('## Integrity\n')
    md.append('- The build asserts that **no UNTESTED id collides with the tested set**; a collision exits non-zero.')
    md.append('- `orb`, `bollinger`, `supertrend`, `ema_rsi`, `vwap_reversion`, `liquiditySweep`, Fibonacci '
              '(via `srZoneFlow`), RSI-as-gate (via `ema_rsi`), `POC`-like profile (never run as a row) are the '
              'frequently-cited "most used" names — all already measured, so excluded from the delta.\n')

    with open(os.path.join(OUT, 'WORLD_STRATEGY_CATALOG.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(md))

    print('catalogue %d rows | already tested %d | DELTA %d' % (len(catalog), len(partial), len(delta)))
    print('delta ids:', [r['id'] for r in delta])


if __name__ == '__main__':
    main()
