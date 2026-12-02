#!/usr/bin/env python
"""
research/ll1/selftest.py — SYNTHETIC SELF-TESTS for the LL-1 engine.

Runs without the market corpus: builds controlled 1m panels and asserts the timing and
no-look-ahead contract. Exits non-zero on any failure.

  python research/ll1/selftest.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import engine as E  # noqa: E402

OPEN = E.OPEN_MIN

PASS = FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  ' + name)
    else:
        FAIL += 1
        print('  FAIL  ' + name)


def flat_session(sym, px=100.0, n=375):
    return [(OPEN + i, px, px, px, px, 1000.0) for i in range(n)]


def make_panel(n_syms=60, lagger='LAG0', leader_move=0.01, lagger_r5=0.0,
               conf_up=True, entry_open=None, exit_close=None):
    """One session. All symbols flat; a top-K leader factor is created by giving the
    first K symbols a positive 5m move in bin k=12 (10:15..10:19); the named lagger gets
    lagger_r5 in the same bin. Confirmation bar and entry bar are controlled."""
    panel = {}
    day = '2026-01-02'
    syms = {}
    for j in range(n_syms):
        syms['S%02d' % j] = flat_session('S%02d' % j)
    # leader block: symbols S00..S09 move up in bin 12
    for j in range(10):
        s = 'S%02d' % j
        bars = syms[s]
        for i in range(375):
            mn = OPEN + i
            if 10 * 60 + 15 <= mn <= 10 * 60 + 19:
                # rising closes within bin 12
                px = 100.0 * (1 + leader_move * ((mn - (10 * 60 + 15) + 1) / 5.0))
                bars[i] = (mn, px, px, px, px, 1000.0)
    # lagger: bin 12 return = lagger_r5, then confirmation + entry
    lb = syms[lagger]
    for i in range(375):
        mn = OPEN + i
        if 10 * 60 + 15 <= mn <= 10 * 60 + 19:
            px = 100.0 * (1 + lagger_r5 * ((mn - (10 * 60 + 15) + 1) / 5.0))
            lb[i] = (mn, px, px, px, px, 1000.0)
    conf_min = 10 * 60 + 20
    entry_min = 10 * 60 + 21
    ci = conf_min - OPEN
    ei = entry_min - OPEN
    if conf_up:
        lb[ci] = (conf_min, 100.0 * (1 + lagger_r5), 100.0 * (1 + lagger_r5) + 0.05,
                  100.0 * (1 + lagger_r5), 100.0 * (1 + lagger_r5) + 0.04, 1000.0)
    else:
        lb[ci] = (conf_min, 100.0 * (1 + lagger_r5), 100.0 * (1 + lagger_r5),
                  100.0 * (1 + lagger_r5) - 0.05, 100.0 * (1 + lagger_r5) - 0.04, 1000.0)
    ep = entry_open if entry_open is not None else 100.0 * (1 + lagger_r5) + 0.02
    lb[ei] = (entry_min, ep, ep + 0.10, ep - 0.10, ep, 1000.0)
    if exit_close is not None:
        xi = exit_min = entry_min + 30 - 1
        lb[xi - OPEN] = (exit_min, ep, ep + max(0.5, 0.0), ep - 0.1, exit_close, 1000.0)
    syms = {s: sorted(b) for s, b in syms.items()}
    panel[day] = syms
    return panel


def main():
    print('LL-1 engine self-test')
    # 1. build_5m completeness
    bars = flat_session('X')
    del bars[3]  # remove a minute inside bin 0
    b5 = E.build_5m(bars)
    check('build_5m omits incomplete bin', 0 not in b5)
    check('build_5m keeps later complete bins', 1 in b5)

    # 2. timing: lagger behind a positive leader triggers a LONG
    panel = make_panel(lagger='S59', lagger_r5=0.0)
    tr = E.generate(panel, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                            'min_symbols': 20, 'window': (610, 630)})
    hits = [t for t in tr if t['symbol'] == 'S59' and t['side'] == 'LONG']
    check('lagger behind positive leader -> LONG signal', len(hits) >= 1)
    if hits:
        t = hits[0]
        check('entry is 2 minutes after bin end', t['entry_min'] == t['bin_end_min'] + 2)
        check('confirmation is 1 minute after bin end', t['confirm_min'] == t['bin_end_min'] + 1)
        check('entry price is the entry-minute OPEN',
              abs(t['entry_px'] - panel['2026-01-02']['S59'][t['entry_min'] - OPEN][1]) < 1e-9)

    # 3. forward return correctness for a known exit
    entry_open = 101.0
    exit_close = 102.0
    panel = make_panel(lagger='S59', lagger_r5=0.0, entry_open=entry_open, exit_close=exit_close)
    tr = E.generate(panel, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                            'min_symbols': 20, 'window': (610, 630)})
    hits = [t for t in tr if t['symbol'] == 'S59' and t['side'] == 'LONG']
    check('forward-return trade generated', len(hits) >= 1)
    if hits:
        exp = (exit_close / entry_open - 1.0) * 1e4
        check('fwd_bp[30] matches close/entry - 1',
              abs(hits[0]['fwd_bp']['30'] - exp) < 1e-3)

    # 4. confirmation direction is enforced
    panel = make_panel(lagger='S59', lagger_r5=0.0, conf_up=False)
    tr = E.generate(panel, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                            'min_symbols': 20, 'window': (610, 630)})
    check('down confirmation blocks the LONG',
          not any(t['symbol'] == 'S59' and t['side'] == 'LONG' for t in tr))

    # 5. invert flips the side, same timing
    panel = make_panel(lagger='S59', lagger_r5=0.0)
    tr_n = E.generate(panel, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                              'min_symbols': 20, 'window': (610, 630)})
    tr_i = E.generate(panel, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                              'min_symbols': 20, 'window': (610, 630), 'invert': True})
    hn = [t for t in tr_n if t['symbol'] == 'S59']
    hi = [t for t in tr_i if t['symbol'] == 'S59']
    check('invert keeps same entry minute',
          hn and hi and hn[0]['entry_min'] == hi[0]['entry_min'])
    check('invert flips the side', hn and hi and hn[0]['side'] != hi[0]['side'])

    # 6. no-look-ahead: future bars after entry must not change the signal decision
    panel_a = make_panel(lagger='S59', lagger_r5=0.0)
    panel_b = make_panel(lagger='S59', lagger_r5=0.0)
    # mutate everything AFTER the entry minute in panel_b
    bt = panel_b['2026-01-02']['S59']
    for i, bar in enumerate(bt):
        if bar[0] > 10 * 60 + 21:
            bt[i] = (bar[0], 50.0, 60.0, 40.0, 55.0, 9.0)
    pa = [t for t in E.generate(panel_a, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                                          'min_symbols': 20, 'window': (610, 630)})
          if t['symbol'] == 'S59']
    pb = [t for t in E.generate(panel_b, {'leader_k': 10, 'leader_min': 0.0005, 'lag_min': 0.0030,
                                          'min_symbols': 20, 'window': (610, 630)})
          if t['symbol'] == 'S59']
    check('post-entry bars do not change the signal (no look-ahead)',
          len(pa) and len(pb) and (pa[0]['side'], pa[0]['entry_min'], pa[0]['entry_px'])
          == (pb[0]['side'], pb[0]['entry_min'], pb[0]['entry_px']))

    # 7. summarize handles empty
    check('summarize(empty) is safe', E.summarize([])['signals'] == 0)

    print('\n%d passed, %d failed' % (PASS, FAIL))
    return 1 if FAIL else 0


if __name__ == '__main__':
    sys.exit(main())
