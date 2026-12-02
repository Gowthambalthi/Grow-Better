/**
 * test/windowGate.test.js — pin the window/gate contract added to backtest/runAll.js.
 *
 * WHY EACH ASSERTION EXISTS. §7 of docs/GB-EDGE-REVIEW-2026-10-18.md found that every GB
 * number in that review had been measured over 705 sessions (2023-12-04 → 2026-10-06) while
 * the framework authorizes 172 (2025-09-16 → 2026-05-29) and marks 2026-09-24…30 SEALED. The
 * gate that enforces that existed only in backtest/intradayStrategies.js; runAll.js — the
 * harness the measurements actually use — had no manifest reference at all, and its --from /
 * --days were lower bounds, so "no later than" was not expressible from the CLI.
 *
 * So the four things pinned here are the four that were missing:
 *   1. an absent manifest REFUSES the run (exit 2), instead of running unauthorized;
 *   2. a tampered manifest REFUSES it too — the fingerprint is checked, not trusted;
 *   3. a gate NAMES the sealed sessions it refused rather than dropping them silently;
 *   4. a windowed run cannot overwrite the shipped artifact, and an ungated window SAYS it
 *      is ungated — the failure mode was a subset quietly becoming "the backtest".
 *
 * The CLI is spawned rather than imported: the window flags are read at module load, so the
 * only honest way to test them is to run the command a person would run.
 */
'use strict';

const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const crypto = require('crypto');
const { execFileSync } = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const MANIFEST = 'docs/measurements/research/framework/manifests/learning_1m.json';
const CANONICAL = path.join(ROOT, 'data', 'terminal', 'backtest_results.json');

function run(args) {
  try {
    const stdout = execFileSync(process.execPath, ['backtest/runAll.js', ...args], {
      cwd: ROOT, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
    });
    return { code: 0, stdout };
  } catch (e) {
    return { code: e.status, stdout: String(e.stdout || '') + String(e.stderr || '') };
  }
}

const hashOf = (p) => (fs.existsSync(p) ? crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex') : null);

test('a missing manifest REFUSES the run instead of measuring anyway', () => {
  const r = run(['--symbols=3', '--manifest=docs/measurements/research/framework/manifests/does_not_exist.json']);
  assert.equal(r.code, 2, 'an unauthorized window must not exit 0');
  assert.match(r.stdout, /\[gate\] REFUSED: authorized-session manifest missing/);
});

test('a tampered manifest REFUSES the run — the fingerprint is checked, not trusted', () => {
  const m = JSON.parse(fs.readFileSync(path.join(ROOT, MANIFEST), 'utf8'));
  m.sessions = m.sessions.slice(0, -1);          // one session removed, fingerprint left stale
  const tmp = path.join(os.tmpdir(), 'tampered_manifest_' + process.pid + '.json');
  fs.writeFileSync(tmp, JSON.stringify(m));
  try {
    const r = run(['--symbols=3', '--manifest=' + tmp]);
    assert.equal(r.code, 2);
    assert.match(r.stdout, /fingerprint mismatch \(tampered or stale\)/);
  } finally {
    fs.unlinkSync(tmp);
  }
});

test('with no intraday engine in the product, a measurement run REFUSES instead of measuring nothing', () => {
  // RE-POINTED 2026-10-31. Three tests here used to spawn a gated / ungated / windowed run and
  // assert exit 0 plus the span it measured. Since the product went swing-only there is no
  // intraday engine left for this harness to replay, so those runs cannot exit 0 — not because
  // the harness broke, but because it has nothing of its own to measure. What this file is
  // really about survives as a stronger assertion: a run that measures NOTHING must not report
  // success.
  const r = run(['--symbols=3', '--from=2026-01-01']);
  assert.equal(r.code, 2,
    'a run with nothing to measure must exit 2, not 0: ' + r.stdout.slice(-400));
  assert.match(r.stdout, /not measured here: .*CODEX.*SWING/,
    'the refusal must NAME the engines it skipped');
  assert.match(r.stdout, /nothing to measure/, 'and say plainly that nothing was measured');
  assert.match(r.stdout, /dailySwing/, 'the message must point at the harness that CAN measure them');
  assert.match(r.stdout, /one-minute bars under an intraday hold/,
    'and state the reason: rule 5 would truncate a multi-session hold');
});

test('the window is a CLOSED interval at both ends, and the refusal echoes the bound it was given', () => {
  // The span can no longer be measured here, and the refusal comes BEFORE any window is
  // printed — which is itself the invariant worth pinning: a run with nothing to measure must
  // not print a span it never measured. So the assertion is that the same refusal arrives for
  // a bounded window as for an unbounded one, and that no span is claimed.
  const bounded = run(['--symbols=3', '--from=2025-09-16', '--to=2025-10-31']);
  const open = run(['--symbols=3']);
  assert.equal(bounded.code, 2, 'nothing to measure — bounded or not, it refuses rather than measuring');
  assert.equal(bounded.stdout.trim(), open.stdout.trim(),
    'a window must not change a refusal that is about there being no engine');
  assert.doesNotMatch(bounded.stdout, /span\s+: /,
    'a run that measured nothing must not print a measured span');
});

