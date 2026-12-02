/**
 * backtest/test_manifest_gate.js — PROVE THE GATE HOLDS (no framework, no deps).
 *
 *   node backtest/test_manifest_gate.js
 *
 * These tests assert the property the old sweep violated: given a LEARNING-stage
 * authorized-session manifest, the harness CANNOT emit or consider a VALIDATION, FINAL
 * or SEALED session even though the corpus physically contains those dates. It also
 * proves that a missing, stale or hand-edited manifest is refused rather than trusted.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const SWEEP = require('./intradayStrategies.js');
const { loadManifest, fingerprintOf, authorizedFilter } = SWEEP;

// The authorization manifest now lives in the frozen archive (see docs/measurements/README.md).
const MANIFEST = path.join(ROOT, 'docs', 'measurements', 'research', 'framework', 'manifests', 'learning_1m.json');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');

let pass = 0, fail = 0;
function ok(cond, msg) {
  if (cond) { pass++; console.log('  PASS  ' + msg); }
  else { fail++; console.log('  FAIL  ' + msg); }
}
function throws(fn, msg) {
  let threw = false, err = null;
  try { fn(); } catch (e) { threw = true; err = e; }
  ok(threw, msg + (threw ? '' : ' (did not throw)'));
  return err;
}

// --- 0. load the manifest produced by the framework gate ----------------------------
// This is intentionally a Node-only test: it verifies the harness boundary without
// requiring a Python executable on every machine that runs the JavaScript test suite.
// Regenerate and check manifests separately with:
//   python docs/measurements/research/framework/authorize.py --stage=learning --resolution=1m
//   python docs/measurements/research/framework/authorize.py --check
console.log('[gate-test] loading the framework-produced learning manifest');

const m = loadManifest(MANIFEST);

// --- 1. fingerprint + stage self-consistency ---------------------------------------
console.log('\n[1] manifest integrity');
ok(m.fingerprint === fingerprintOf(m), 'stored fingerprint matches recomputed payload');
ok(m.stage === 'learning', 'manifest stage is learning');
ok(m.sessions.every((d) => m.period.start <= d && d <= m.period.end), 'every session is inside the learning period');
ok(m.sessions.every((d) => !(m.sealed.start <= d && d <= m.sealed.end)), 'no sealed session is authorized');

// --- 2. the corpus CONTAINS validation/final/sealed dates (so the guard is the reason) --
console.log('\n[2] the corpus really does contain later dates');
let corpusDays = new Set();
for (const f of fs.readdirSync(CORPUS).filter((x) => x.endsWith('.json')).slice(0, 40)) {
  try {
    const j = JSON.parse(fs.readFileSync(path.join(CORPUS, f), 'utf8'));
    for (const c of j.candles || []) corpusDays.add(String(c[0]).slice(0, 10));
  } catch (_) { /* skip */ }
}
const presentFinal = [...corpusDays].filter((d) => d >= '2026-09-01');
const presentSealed = [...corpusDays].filter((d) => d >= '2026-09-24' && d <= '2026-09-30');
ok(presentFinal.length > 0, 'corpus holds FINAL dates (e.g. ' + presentFinal.slice(0, 2).join(', ') + ')');
ok(presentSealed.length > 0, 'corpus holds SEALED dates (e.g. ' + presentSealed.slice(0, 2).join(', ') + ')');

// --- 3. authorizedFilter rejects every non-authorized candidate --------------------
console.log('\n[3] authorizedFilter drops VALIDATION / FINAL / SEALED candidates');
const candidates = [
  m.sessions[m.sessions.length - 1],  // valid learning
  '2026-06-10',                        // VALIDATION
  '2026-09-10',                        // FINAL (unsealed)
  '2026-09-25',                        // SEALED
  '2026-10-01',                        // FINAL tail
];
const kept = authorizedFilter(candidates, m);
ok(kept.length === 1 && kept[0] === m.sessions[m.sessions.length - 1],
  'only the authorized learning session survives; got ' + JSON.stringify(kept));

// --- 4. missing manifest is refused -------------------------------------------------
console.log('\n[4] missing / stale manifests are refused');
throws(() => loadManifest(path.join(ROOT, 'docs', 'measurements', 'research', 'framework', 'manifests', 'nope.json')),
  'missing manifest throws (harness must not fall back to deriving sessions)');

// --- 5. tampered session list is refused (fingerprint) ------------------------------
console.log('\n[5] tampered manifest is refused');
const tampered = JSON.parse(JSON.stringify(m));
tampered.sessions = tampered.sessions.concat(['2026-09-10']);   // try to smuggle a FINAL date
fs.writeFileSync(MANIFEST + '.tampered.tmp', JSON.stringify(tampered));
throws(() => loadManifest(MANIFEST + '.tampered.tmp'), 'appended FINAL date breaks the fingerprint');
fs.unlinkSync(MANIFEST + '.tampered.tmp');

// --- 6. forged fingerprint still blocked by the independent stage guard -------------
console.log('\n[6] a recomputed fingerprint cannot smuggle a SEALED session');
const forged = JSON.parse(JSON.stringify(m));
forged.sessions = forged.sessions.concat(['2026-09-25']);      // sealed date
forged.fingerprint = fingerprintOf(forged);                     // attacker fixes the hash
fs.writeFileSync(MANIFEST + '.forged.tmp', JSON.stringify(forged));
const err = throws(() => loadManifest(MANIFEST + '.forged.tmp'),
  'stage guard rejects a sealed session even with a valid fingerprint');
ok(err && /SEALED/.test(String(err.message)), 'refusal names the SEALED violation');
fs.unlinkSync(MANIFEST + '.forged.tmp');

// --- 7. a manifest that claims learning but spans into FINAL is refused -------------
console.log('\n[7] period violation is refused');
const spanned = JSON.parse(JSON.stringify(m));
spanned.sessions = ['2026-09-10'];                              // outside learning period
spanned.fingerprint = fingerprintOf(spanned);
fs.writeFileSync(MANIFEST + '.spanned.tmp', JSON.stringify(spanned));
throws(() => loadManifest(MANIFEST + '.spanned.tmp'), 'session outside the learning period is refused');
fs.unlinkSync(MANIFEST + '.spanned.tmp');

console.log('\n[gate-test] ' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
