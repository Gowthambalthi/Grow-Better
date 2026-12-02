#!/usr/bin/env python
"""
research/framework/authorize.py — AUTHORIZED-SESSION MANIFEST (framework sections 4 / 25).

The Node backtesters used to decide which sessions to read by themselves (e.g. "every
session with >=800 symbols"), which silently pulled VALIDATION and FINAL rows into a
LEARNING result. Session selection is a GATE decision, not a harness decision.

This tool asks the DataGate for a stage's session calendar and writes a small, tamper-
evident JSON manifest that the Node side MUST consume and may not extend:

    research/framework/manifests/<stage>_<resolution>.json

Manifest shape
    {
      "stage": "learning",
      "resolution": "1m",
      "period": {"start": "...", "end": "..."},
      "sealed": {"start": "...", "end": "..."},
      "sessions": ["YYYY-MM-DD", ...],          # exactly DataGate.session_calendar()
      "generated_at": "...",
      "fingerprint": "<sha256 of the canonical payload>"
    }

The fingerprint is sha256 over a NEWLINE-JOINED string whose exact form is shared with
the Node verifier, so a hand-edited session list (or a stale manifest left behind by a
different stage) is rejected:

    stage \n resolution \n period.start \n period.end \n
    sealed.start \n sealed.end \n sessions.join(',')

Usage
    python research/framework/authorize.py --stage=learning --resolution=1m
    python research/framework/authorize.py --stage=validation --resolution=1m   # needs a freeze
    python research/framework/authorize.py --check      # verify every existing manifest
"""
import argparse
import hashlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import PERIODS, SEALED, FRAMEWORK_DIR, STAGES  # noqa: E402
from gate import DataGate, GateError  # noqa: E402

MANIFEST_DIR = os.path.join(FRAMEWORK_DIR, 'manifests')


def fingerprint_of(stage, resolution, period, sealed, sessions):
    payload = '\n'.join([
        str(stage), str(resolution), str(period['start']), str(period['end']),
        str(sealed['start']), str(sealed['end']), ','.join(sessions),
    ])
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def build(stage, resolution, strategy_id=None, version='V1'):
    """Ask the gate for the stage's calendar and package it as a manifest dict."""
    if resolution not in ('1m', 'daily'):
        raise GateError('resolution must be 1m or daily, got %r' % (resolution,))
    gate = DataGate(stage, strategy_id=strategy_id, version=version)
    sessions = gate.session_calendar(resolution)
    period = dict(PERIODS[stage])
    sealed = dict(SEALED)
    return {
        'stage': stage,
        'resolution': resolution,
        'period': period,
        'sealed': sealed,
        'sessions': sessions,
        'generated_at': __import__('time').strftime('%Y-%m-%dT%H:%M:%S%z'),
        'fingerprint': fingerprint_of(stage, resolution, period, sealed, sessions),
    }


def write(stage, resolution, strategy_id=None, version='V1', out=None):
    m = build(stage, resolution, strategy_id, version)
    if out is None:
        out = os.path.join(MANIFEST_DIR, '%s_%s.json' % (stage, resolution))
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, 'w', encoding='utf-8') as fh:
        json.dump(m, fh, indent=1)
    return out, m


def check(path):
    """Re-derive the fingerprint from the stored fields; report any mismatch."""
    m = json.load(open(path, encoding='utf-8'))
    want = fingerprint_of(m['stage'], m['resolution'], m['period'], m['sealed'], m['sessions'])
    ok = (m.get('fingerprint') == want)
    # independent stage guard: every stored session must obey the stored stage contract
    for d in m['sessions']:
        if not (m['period']['start'] <= d <= m['period']['end']):
            return False, 'session %s outside %s period' % (d, m['stage'])
        if m['stage'] != 'final' and m['sealed']['start'] <= d <= m['sealed']['end']:
            return False, 'session %s is SEALED and unreadable by %s' % (d, m['stage'])
    return ok, ('fingerprint mismatch' if not ok else 'ok (%d sessions)' % len(m['sessions']))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--stage', default='learning', choices=list(STAGES))
    ap.add_argument('--resolution', default='1m', choices=['1m', 'daily'])
    ap.add_argument('--strategy-id', default=None)
    ap.add_argument('--version', default='V1')
    ap.add_argument('--out', default=None)
    ap.add_argument('--check', action='store_true')
    a = ap.parse_args()

    if a.check:
        rc = 0
        if not os.path.isdir(MANIFEST_DIR):
            print('no manifests directory at %s' % MANIFEST_DIR)
            return 1
        for fn in sorted(os.listdir(MANIFEST_DIR)):
            if not fn.endswith('.json'):
                continue
            p = os.path.join(MANIFEST_DIR, fn)
            ok, msg = check(p)
            print('%s %s: %s' % ('OK  ' if ok else 'FAIL', fn, msg))
            rc |= 0 if ok else 1
        return rc

    try:
        out, m = write(a.stage, a.resolution, a.strategy_id, a.version, a.out)
    except GateError as e:
        print('REFUSED: %s' % e, file=sys.stderr)
        return 2
    print('wrote %s' % out)
    print('  stage=%s resolution=%s sessions=%d  %s..%s'
          % (m['stage'], m['resolution'], len(m['sessions']),
             m['sessions'][0] if m['sessions'] else '-',
             m['sessions'][-1] if m['sessions'] else '-'))
    print('  fingerprint=%s' % m['fingerprint'][:16])
    return 0


if __name__ == '__main__':
    sys.exit(main())
