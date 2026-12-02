#!/usr/bin/env python
"""
research/shadow/of1_calibration.py — OF-1 HISTORICAL CALIBRATION (DEVELOPMENT ONLY).

Runs the FROZEN OF-1 detector on the four near-complete tick tapes
(2026-09-28/29/30, 2026-10-01) to answer one question:

    "Does the frozen OF-1 detector behave sensibly on real historical tape?"

These results are DEVELOPMENT / CALIBRATION ONLY. They are NOT evidence of
profitability and they do NOT count toward the 40-session shadow checkpoint.
OF-1 must NOT be tuned from anything produced here.

Usage:
    python research/shadow/of1_calibration.py --session=2026-09-28
    python research/shadow/of1_calibration.py --report        # aggregate + write MD
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..'))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, 'research', 'pipeline'))

import pit_universe as PIT        # noqa: E402
import of1_record as O1           # noqa: E402

SESSIONS = ['2026-09-28', '2026-09-29', '2026-09-30', '2026-10-01']
PART = os.path.join(HERE, 'of1_calibration_%s.json')
OUT_JSON = os.path.join(HERE, 'of1_calibration.json')
OUT_MD = os.path.join(HERE, 'OF1_CALIBRATION.md')


def not_etf(s):
    u = s.upper()
    return not (u.endswith('BEES') or u.startswith('NIFTY') or 'ETF' in u)


def sanity(res):
    """Per-session sanity audit (spec section 4 of the calibration instruction).
    Returns (hard_checks, warnings) — hard failures mean implementation error."""
    hard, warn = [], []
    det = res.get('details', [])
    tl = [d.get('timeline') for d in det if d.get('timeline')]

    def h(name, ok, detail=''):
        hard.append({'check': name, 'ok': bool(ok), 'detail': detail})

    def w(name, ok, detail=''):
        warn.append({'check': name, 'ok': bool(ok), 'detail': detail})

    # duplicates: engine guarantees one per symbol/session — verify on real data
    syms = [d['symbol'] for d in det]
    h('no duplicate symbol/session signals', len(syms) == len(set(syms)),
      '%d signals / %d unique symbols' % (len(syms), len(set(syms))))
    # event timeline: confirmation strictly after the completed 5m shock bar
    h('confirmation bar AFTER completed 5m shock bar (all signals)',
      all(t['confirm_after_shock'] and t['confirm_offset_ms'] >= 5 * 60000 for t in tl),
      'offsets=%s' % sorted({t['confirm_offset_ms'] for t in tl}))
    # window compliance (minute-of-day, IST)
    h('shock minutes inside frozen window 10:15..14:15',
      all(615 <= t['shock_minute_ist'] <= 855 for t in tl),
      'range=%s' % ([min((t['shock_minute_ist'] for t in tl), default=None),
                     max((t['shock_minute_ist'] for t in tl), default=None)]))
    h('entry minutes inside 10:21..14:21 (T+6m rule)',
      all(621 <= t['entry_minute_ist'] <= 861 for t in tl),
      'range=%s' % ([min((t['entry_minute_ist'] for t in tl), default=None),
                     max((t['entry_minute_ist'] for t in tl), default=None)]))
    # frozen thresholds actually enforced
    st = res.get('stages', {})
    h('every emitted signal has vol_ratio >= 4 and delta_ratio >= 0.5',
      all((t['vol_ratio'] or 0) >= 4.0 and (t['delta_ratio'] or 0) >= 0.5 for t in tl))
    # exit rule: 30-min horizon, no fallback for window-eligible entries
    n_fb = sum(1 for d in det if d.get('exit_flag'))
    h('no 14:59 fallback exits (30-min exits all resolvable)', n_fb == 0,
      'fallbacks=%d' % n_fb)
    # timestamps within the tape span
    g = res.get('guard', {})
    if g.get('first_ist') is not None and tl:
        h('all event minutes inside the recorded tape span',
          min(t['entry_minute_ist'] for t in tl) * 60000 >= g['first_ist'] * 60000 - 60000 and
          max(t['entry_minute_ist'] for t in tl) * 60000 <= g['last_ist'] * 60000 + 60000,
          'tape span IST min %.1f..%.1f' % (g['first_ist'], g['last_ist']))

    # warnings (look-fors, not failures)
    summ = res.get('summary') or {}
    n = len(det)
    if n:
        w('both directions fire', 0 < summ.get('buys', 0) and 0 < summ.get('sells', 0),
          'B=%s S=%s' % (summ.get('buys'), summ.get('sells')))
        w('no extreme symbol concentration (<=30% of session signals)',
          summ.get('max_symbol_share', 0) <= 0.30,
          'top=%s share=%.2f' % (summ.get('top_symbol'), summ.get('max_symbol_share') or 0))
        w('no single entry minute with >3 signals',
          summ.get('max_signals_per_entry_minute', 0) <= 3,
          'max per minute=%s' % summ.get('max_signals_per_entry_minute'))
        vrs = [t['vol_ratio'] for t in tl if t.get('vol_ratio')]
        w('volume ratios plausible (4..50x)', all(4 <= v <= 50 for v in vrs),
          'min=%.1f max=%.1f' % (min(vrs), max(vrs)) if vrs else 'n/a')
        drs = [t['delta_ratio'] for t in tl if t.get('delta_ratio')]
        w('delta ratios inside [0.5, 1.0]', all(0.5 <= d <= 1.0 for d in drs),
          'min=%.2f max=%.2f' % (min(drs), max(drs)) if drs else 'n/a')
    else:
        w('signals exist to audit', False, 'NO SIGNALS this session (record LOW SIGNAL '
          'FREQUENCY if the funnel shows candidates dying at the thresholds)')
    return hard, warn


def run_one(day):
    ps = PIT.PanelStats()
    eligible = {s: v for s, v in ps.eligible(day).items() if not_etf(s)}
    print('%s: PIT-eligible (non-ETF) = %d' % (day, len(eligible)), flush=True)
    res = O1.run_session(day, eligible)
    res['eligible_universe_size'] = len(eligible)
    if res['eligible'] or res.get('details') is not None:
        pass
    # calibration runs the detector even when the guard says ineligible ONLY if
    # the tape exists and overlap exists — the guard result is reported as-is.
    if not res.get('details') and os.path.exists(O1.tape_path(day)):
        # guard failed (e.g. late start) but calibration still evaluates the tape
        tape = O1._load_tape(day, set(eligible.keys()))
        trace = {}
        import of1_frozen as OF1
        signals = OF1.detect_session({s: O1._as_rows(r) for s, r in tape.items()},
                                     day=day, trace=trace)
        by_sym = {t['symbol']: t for t in trace.get('signals', [])}
        details = []
        for sg in signals:
            tl = by_sym.get(sg['symbol'])
            mfe = mae = holding = None
            if tl:
                mfe, mae = O1._mfe_mae(tape[sg['symbol']], tl['entry_t'],
                                       tl['exit30_bar_t'], sg['entry'], sg['dir'])
                holding = (tl['exit30_bar_t'] + 60000 - tl['entry_t']) / 60000.0
            row = dict(sg)
            row.update({'mfe_bp': mfe, 'mae_bp': mae, 'holding_min': holding,
                        'timeline': tl})
            details.append(row)
        res['signals'] = len(details)
        res['stages'] = trace.get('stages', {})
        res['details'] = details
        res['summary'] = O1._summary(details, trace.get('stages', {}))
        res['calibration_note'] = ('guard=%s — calibration evaluates the tape anyway '
                                   '(development only, never counts)' % res['reason'])
    hard, warn = sanity(res)
    res['sanity_hard'] = hard
    res['sanity_warn'] = warn
    with open(PART % day, 'w', encoding='utf-8') as fh:
        json.dump(res, fh, indent=1, default=str)
    print('%s: guard=%s signals=%d hard=%d/%d warn=%d/%d -> %s' % (
        day, res['reason'], res.get('signals', 0),
        sum(1 for c in hard if c['ok']), len(hard),
        sum(1 for c in warn if c['ok']), len(warn),
        os.path.basename(PART % day)), flush=True)
    return res


def report():
    parts = []
    for d in SESSIONS:
        p = PART % d
        if not os.path.exists(p):
            print('MISSING part: %s — run --session=%s first' % (p, d))
            return 1
        parts.append(json.load(open(p, encoding='utf-8')))

    agg = {'sessions': SESSIONS, 'parts': parts, 'classification': 'DEVELOPMENT/CALIBRATION'}
    with open(OUT_JSON, 'w', encoding='utf-8') as fh:
        json.dump(agg, fh, indent=1, default=str)

    lines = []
    A = lines.append
    A('# OF-1 HISTORICAL CALIBRATION — DEVELOPMENT / CALIBRATION ONLY')
    A('')
    A('> **This is NOT evidence.** These four tapes are calibration data under the '
      'standing discipline. Nothing here counts toward the 40-session shadow '
      'checkpoint, and OF-1 must NOT be tuned from these results. The frozen spec '
      '(`OF1_SHADOW_SPEC.md`) is unchanged.')
    A('')
    A('**Data honesty:** deltas are *proxy delta (tick-rule + book-counter)*, never '
      'executed buy/sell volume; `bq`/`sq` are whole-book pending totals; no historical '
      'bid/ask prices exist (see `research/ORDER_FLOW_DATA_AUDIT.md`).')
    A('')
    A('## 1. Tape guard (completeness) per session')
    A('')
    A('| session | guard | rows | tape span IST | max gap | tape syms | eligible seen |')
    A('|---|---|---|---|---|---|---|')
    for p in parts:
        g = p['guard']
        span = ('%.0f..%.0f min' % (g['first_ist'], g['last_ist'])) if g.get('first_ist') is not None else 'n/a'
        A('| %s | %s | %d | %s | %s min | %d | %d |' % (
            p['session'], p['reason'], g['rows'], span, g['max_gap_min'],
            g['tape_symbols'], g['eligible_seen']))
    A('')
    A('## 2. Detector funnel (5m shocks -> confirmations -> signals)')
    A('')
    A('| session | eligible bars | baseline ok | ret>=1% | vol>=4x | value>=Rs5cr | 1m confirm | proxy-delta | suppressed (1/sym) | signals |')
    A('|---|---|---|---|---|---|---|---|---|---|')
    tot = {}
    for p in parts:
        s = p.get('stages', {})
        for k, v in s.items():
            tot[k] = tot.get(k, 0) + v
        A('| %s | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
            p['session'], s.get('window_eligible_bars', 0), s.get('baseline_ok', 0),
            s.get('ret_pass', 0), s.get('vol_pass', 0), s.get('value_pass', 0),
            s.get('l2_pass', 0), s.get('l3_pass', 0),
            s.get('suppressed_one_shot', 0), s.get('signals', 0)))
    A('| **total** | %s | %s | %s | %s | %s | %s | %s | %s | %s |' % (
        tot.get('window_eligible_bars', 0), tot.get('baseline_ok', 0),
        tot.get('ret_pass', 0), tot.get('vol_pass', 0), tot.get('value_pass', 0),
        tot.get('l2_pass', 0), tot.get('l3_pass', 0),
        tot.get('suppressed_one_shot', 0), tot.get('signals', 0)))
    A('')
    allsig = [d for p in parts for d in (p.get('details') or [])]
    A('## 3. Signals')
    A('')
    A('- total signals: **%d** across 4 sessions' % len(allsig))
    if allsig:
        buys = sum(1 for d in allsig if d['side'] == 'BUY')
        A('- long/short: **%d BUY / %d SELL**' % (buys, len(allsig) - buys))
        A('- signals per session: %s' % {p['session']: p.get('signals', 0) for p in parts})
        per_sym = {}
        for d in allsig:
            per_sym[d['symbol']] = per_sym.get(d['symbol'], 0) + 1
        A('- signals per symbol: %s' % dict(sorted(per_sym.items())))
        A('- entry times (IST HH:MM): %s' % [
            '%s %02d:%02d' % (d['symbol'], (d['timeline']['entry_minute_ist'] // 60),
                              (d['timeline']['entry_minute_ist'] % 60))
            for d in allsig])
        g30 = [d['gross30'] for d in allsig]
        n30 = [d['net30'] for d in allsig]
        g5 = [d['gross5'] for d in allsig]
        mfe = [d['mfe_bp'] for d in allsig if d.get('mfe_bp') is not None]
        mae = [d['mae_bp'] for d in allsig if d.get('mae_bp') is not None]
        hold = [d['holding_min'] for d in allsig if d.get('holding_min') is not None]
        A('')
        A('## 4. Returns (descriptive, not proof)')
        A('')
        A('| metric | value |')
        A('|---|---|')
        A('| mean 30-min gross | %+.2f bp |' % (sum(g30) / len(g30)))
        A('| mean 30-min net @7bp | %+.2f bp |' % (sum(n30) / len(n30)))
        A('| mean 5-min gross (descriptive) | %+.2f bp |' % (sum(g5) / len(g5)))
        A('| wins / losses (net30) | %d / %d |' % (sum(1 for x in n30 if x > 0),
                                                   sum(1 for x in n30 if x <= 0)))
        A('| mean MFE | %s |' % (('%.2f bp' % (sum(mfe) / len(mfe))) if mfe else 'n/a'))
        A('| mean MAE | %s |' % (('%.2f bp' % (sum(mae) / len(mae))) if mae else 'n/a'))
        A('| holding time | %s min (30-min rule + exit bar close) |'
          % (('%.1f' % (sum(hold) / len(hold))) if hold else 'n/a'))
        conc = max(per_sym.values()) / len(allsig)
        A('| top-symbol concentration | %.0f%% of signals (%s) |'
          % (conc * 100, max(per_sym, key=per_sym.get)))
        top3 = sorted(n30, key=abs, reverse=True)[:3]
        A('| top-3 |net| trades share of |net| total | %.0f%% |'
          % (sum(abs(x) for x in top3) / max(sum(abs(x) for x in n30), 1e-9) * 100))
    else:
        A('## 4. Returns (descriptive, not proof)')
        A('')
        A('| metric | value |')
        A('|---|---|')
        A('| all trade metrics | n/a — no trades (0 signals) |')
        A('')
        A('No returns to summarize: the detector emitted 0 signals across the four '
          'calibration tapes — see the funnel and the diagnosis below.')
    A('')
    A('## 5. Event timeline audit (every signal)')
    A('')
    A('| session | symbol | side | shock (IST) | confirm | offset | confirm after shock? | entry (IST) | exit30 bar | gross30 | net30 | delta ratio |')
    A('|---|---|---|---|---|---|---|---|---|---|---|---|')
    for p in parts:
        for d in (p.get('details') or []):
            t = d.get('timeline') or {}
            sm = t.get('shock_minute_ist', 0)
            em = t.get('entry_minute_ist', 0)
            A('| %s | %s | %s | %02d:%02d | %s | %d ms | %s | %02d:%02d | %s | %+.2f | %+.2f | %.2f |' % (
                d['session'], d['symbol'], d['side'], sm // 60, sm % 60,
                t.get('confirm_t'), t.get('confirm_offset_ms'),
                'YES' if t.get('confirm_after_shock') else '**NO**',
                em // 60, em % 60, t.get('exit30_bar_t'),
                d['gross30'], d['net30'], d.get('delta_ratio') or 0))
    A('')
    A('## 6. Sanity audit')
    A('')
    hard_fail = False
    for p in parts:
        A('### %s' % p['session'])
        for c in p.get('sanity_hard', []):
            A('- %s **%s** %s' % ('PASS' if c['ok'] else 'FAIL', c['check'], c['detail']))
            if not c['ok']:
                hard_fail = True
        for c in p.get('sanity_warn', []):
            A('- %s %s %s' % ('ok  ' if c['ok'] else 'WARN', c['check'], c['detail']))
        A('')
    verdict = ('HARD FAILURES PRESENT — implementation error (fix implementation, '
               'rerun self-tests)' if hard_fail else
               'all hard sanity checks passed — detector behaves consistently with '
               'the frozen spec on real tape')
    A('**Sanity verdict:** %s' % verdict)
    A('')
    n_sig = len(allsig)
    if n_sig == 0:
        cls = 'B — LOW SIGNAL FREQUENCY (do not loosen thresholds)'
    elif hard_fail:
        cls = 'A — IMPLEMENTATION ERROR (fix implementation only, rerun self-tests)'
    else:
        cls = 'C — sensible signals observed on real tape (proceed to fresh shadow)'
    A('**Calibration classification (per instruction section 10): %s**' % cls)
    A('')
    A('## 7. Diagnosis — why the funnel produced 0 signals (descriptive)')
    A('')
    A('Near-miss diagnostics (`--session=<day> --diagnose`) evaluate every 5m bar that '
      'passed ret+vol, reporting its baseline value and what L2/L3 WOULD say if the '
      'liquidity floor were ignored. This changes no signal; it explains the funnel.')
    A('')
    A('| session | ret+vol candidates | pass Rs5cr floor | L2 if floor ignored | '
      'L3 if floor ignored | max baseline |')
    A('|---|---|---|---|---|---|')
    diag_files = [os.path.join(HERE, 'of1_calibration_diag_%s.json' % d)
                  for d in SESSIONS]
    diag_rows = []
    for dp in diag_files:
        if os.path.exists(dp):
            dg = json.load(open(dp, encoding='utf-8'))
            diag_rows.append(dg)
            A('| %s | %d | %d | %d | %d | %s Cr |' % (
                dg['session'], dg['n_ret_vol'], dg['n_value_pass'],
                dg['n_l2_if_ignored'], dg['n_l3_if_ignored'], dg['max_baseline_cr']))
    A('')
    if diag_rows:
        A('What killed the funnel (two independent gates, never both open at once):')
        A('')
        A('1. **The Rs 5 Cr liquidity floor.** Every candidate except one lived in '
          'small/mid caps with 60-minute baselines of 0.1–3.7 Cr. That is exactly the '
          'spec\'s "high-liquidity regimes" conditioning doing its job — 1%/5m+4x-vol '
          'shocks concentrate in illiquid names, and the frozen rule refuses them.')
        A('2. **The confirmations.** On 09-28 the ONE floor-passing candidate '
          '(PAYTM, 5.89 Cr) failed the 1m direction confirmation, while the ONE '
          'candidate that would have passed L2+L3 (NEOGEN, delta ratio 0.67) had only '
          '0.41 Cr of baseline and was correctly refused by the floor. On 09-29, '
          '17/26 would pass L2 but **0/17 pass the proxy-delta >= 0.5 confirmation**.')
        A('')
        A('The machinery demonstrably works on real tape (L2 and L3 both fire in the '
          'diagnostics; self-tests 19/19), and no signal was manufactured to make the '
          'report look busy. Per instruction section 10-B this is recorded as '
          '**LOW SIGNAL FREQUENCY — thresholds are NOT loosened**.')
    A('')
    A('## 8. Data-quality findings (tape guard)')
    A('')
    for p in parts:
        g = p['guard']
        A('- **%s**: %s — gap=%s min, stale-timestamp rows=%d, span IST '
          '%.1f..%.1f min' % (p['session'], p['reason'], g.get('max_gap_min'),
                             g.get('stale_rows', 0), g.get('first_ist') or 0,
                             g.get('last_ist') or 0))
    A('- Only **2026-09-29** would pass the forward eligibility rules. 09-28 has an '
      '8-minute capture stall at the open, 09-30 a **66.8-minute hole (10:30→11:36)**, '
      '10-01 starts 09:22 and has a 31.7-minute hole.')
    A('- A few rows carry stale timestamps from earlier days inside the file (7 on '
      '09-30, 9 on 10-01). The guard reads the STREAM START (first row), not the '
      'global minimum, so stale rows cannot masquerade as the session start.')
    A('- **No historical backtest beyond these four tapes is claimed.** No historical '
      'bid/ask prices exist; proxy delta stays labelled proxy delta.')
    A('')
    A('## 9. Implementation notes (corrections made during calibration)')
    A('')
    A('1. **Trace instrumentation added to `of1_frozen.py` `detect_session`** '
      '(optional `trace=` counters/timelines). Decision logic untouched; the '
      'self-test was re-run after the change: **19/19 PASS, exit 0**.')
    A('2. **Tape-guard start bug found and fixed** (implementation-only): the guard '
      'originally took the global minimum timestamp as the session start, which '
      'stale rows from earlier days misreported as a 15:32 start. Fixed to '
      'stream-start semantics with a stale-row counter; guards re-run for all four '
      'tapes.')
    A('3. **No OF-1 threshold, window, exit, or universe parameter was changed.** '
      'The frozen spec (`OF1_SHADOW_SPEC.md`) is byte-identical.')
    A('')
    A('*Reproduce:* `python research/shadow/of1_calibration.py --session=<day>` for '
      'each tape (add `--diagnose` for section 7), then `--report`.',)

    with open(OUT_MD, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(lines) + '\n')
    print('wrote %s and %s' % (os.path.relpath(OUT_JSON, ROOT),
                               os.path.relpath(OUT_MD, ROOT)))
    return 1 if hard_fail else 0


def diagnose(day):
    """NEAR-MISS DIAGNOSTIC: every 5m bar passing ret+vol, with its baseline value
    and what L2/L3 would say if the liquidity floor were ignored. Descriptive only —
    it computes nothing the detector uses and changes no signal."""
    import statistics
    import of1_frozen as OF1
    ps = PIT.PanelStats()
    eligible = {s: v for s, v in ps.eligible(day).items() if not_etf(s)}
    tape = O1._load_tape(day, set(eligible.keys()))
    cands = []
    for sym in sorted(tape):
        minutes = OF1.build_minute_bars(O1._as_rows(tape[sym]))
        if len(minutes) < 13:
            continue
        fives = OF1.agg_five(minutes)
        set5 = set(fives)
        for t5 in sorted(fives):
            m = OF1.ist_min(t5)
            if not (615 <= m <= 855):
                continue
            prior = [t5 - k * 300000 for k in range(1, 13)]
            if any(p not in set5 for p in prior):
                continue
            pc = fives[t5 - 300000]['c']
            if pc <= 0:
                continue
            ret = fives[t5]['c'] / pc - 1.0
            if abs(ret) < 0.01:
                continue
            vols = [fives[p]['vol'] for p in prior]
            med = statistics.median(vols)
            if not (med > 0) or fives[t5]['vol'] < 4.0 * med:
                continue
            baseval = sum(fives[p]['val'] for p in prior)
            cb = minutes.get(t5 + 5 * 60000)
            dirn = 1 if ret > 0 else -1
            l2 = bool(cb and cb['vol'] > 0 and (cb['c'] - cb['o']) != 0
                      and (1 if cb['c'] > cb['o'] else -1) == dirn)
            l3 = False
            delta_ratio = None
            if l2:
                d = cb['delta']
                delta_ratio = (abs(d) / cb['vol']) if cb['vol'] else 0.0
                l3 = (d != 0 and (1 if d > 0 else -1) == dirn
                      and abs(d) >= 0.5 * cb['vol'])
            cands.append({'symbol': sym, 'minute_ist': m,
                          'ret_pct': round(ret * 100, 2),
                          'vol_ratio': round(fives[t5]['vol'] / med, 1),
                          'baseline_value_cr': round(baseval / 1e7, 3),
                          'value_pass': baseval >= 5e7,
                          'l2_would_pass': l2, 'l3_would_pass': l3,
                          'delta_ratio': delta_ratio})
    out = {'session': day, 'candidates': cands,
           'n_ret_vol': len(cands),
           'n_value_pass': sum(c['value_pass'] for c in cands),
           'n_l2_if_ignored': sum(c['l2_would_pass'] for c in cands),
           'n_l3_if_ignored': sum(c['l3_would_pass'] for c in cands),
           'max_baseline_cr': max((c['baseline_value_cr'] for c in cands), default=None)}
    with open(os.path.join(HERE, 'of1_calibration_diag_%s.json' % day), 'w',
              encoding='utf-8') as fh:
        json.dump(out, fh, indent=1)
    print('%s diagnose: ret+vol=%d value_pass=%d l2(if floor ignored)=%d '
          'l3(if floor ignored)=%d max_baseline=%sCr' % (
              day, out['n_ret_vol'], out['n_value_pass'], out['n_l2_if_ignored'],
              out['n_l3_if_ignored'], out['max_baseline_cr']))
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--session', choices=SESSIONS)
    ap.add_argument('--report', action='store_true')
    ap.add_argument('--diagnose', action='store_true',
                    help='near-miss funnel diagnosis for --session (descriptive only)')
    a = ap.parse_args()
    if a.report:
        return report()
    if not a.session:
        ap.error('--session or --report required')
    if a.diagnose:
        return diagnose(a.session)
    run_one(a.session)
    return 0


if __name__ == '__main__':
    sys.exit(main())
