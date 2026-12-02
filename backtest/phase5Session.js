/**
 * backtest/phase5Session.js — the AFTER-SESSION pipeline, in one command.
 *
 * Runs exactly the sequence the Phase 5 process requires, for ONE fresh session:
 *
 *   1. Phase 5 PREFLIGHT — gates A → G → B → C → D → E → F against that
 *      session's capture. A failed gate STOPS the run and prints the exact
 *      primary reason. The session is NOT interpreted as strategy evidence until
 *      every gate passes.
 *   2. Phase 5A — only on a preflight PASS: the frozen detector, baseline branch,
 *      change30 branch, the existing planner and the existing follow(), with the
 *      population and P&L recorded for both branches.
 *
 * It builds no detector and no simulator: it calls the existing harnesses.
 *
 *   node backtest/phase5Session.js --day=2026-10-05 [--symbols=N] [--all] [--cost=0.05]
 */
'use strict';

const fs = require('fs');
const path = require('path');

const preflight = require('./phase5Preflight');
const p5a = require('./phase5aValidation');

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = path.join(ROOT, 'data', 'orderflow');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const DAY = arg('day', null);
const COST = Number(arg('cost', '0.05')) || 0.05;

const REASON_BY_GATE = {
  A: 'CAPTURE_FIDELITY', G: 'CAPTURE_FIDELITY', B: 'DETECTOR_STATE',
  C: 'BRANCH_LOGIC', D: 'FEED_TIMING', E: 'DETECTOR_STATE', F: 'CONFIG_DRIFT',
};

async function main() {
  if (!DAY) { console.error('usage: node backtest/phase5Session.js --day=YYYY-MM-DD'); process.exit(2); }
  const tapePath = path.join(TAPE_DIR, 'ticks-' + DAY + '.jsonl');
  const corpus = preflight.loadCorpus();
  const hasDay = corpus.some((c) => c.candles.some((b) => String(b[0]).slice(0, 10) === DAY));

  console.log('');
  console.log('=== PHASE 5 SESSION PIPELINE · ' + DAY + ' ===');
  console.log('tape      : ' + (fs.existsSync(tapePath) ? path.relative(ROOT, tapePath) : 'MISSING'));
  console.log('corpus day: ' + (hasDay ? 'present' : 'MISSING (run scripts/fetchSessionOhlcv.js --day=' + DAY + ')'));
  console.log('');

  if (!fs.existsSync(tapePath)) {
    console.log('STOP: no capture for ' + DAY + '. Arm GB_TICK_CAPTURE=1 and restart before the session.');
    process.exit(1);
  }
  if (!hasDay) {
    console.log('STOP: no 1-minute corpus for ' + DAY + '. Run scripts/fetchSessionOhlcv.js --day=' + DAY + ' after the close.');
    process.exit(1);
  }

  // ---- 1. PREFLIGHT ---------------------------------------------------------
  const pf = await preflight.runPreflight({ corpus, tapePath, scopeDays: new Set([DAY]), label: 'PHASE 5 PREFLIGHT ' + DAY });
  preflight.printReport(pf);
  if (!pf.pass) {
    const failed = Object.entries(pf.gates).filter(([, g]) => !g.ok).map(([k]) => k);
    const reason = failed.length ? REASON_BY_GATE[failed[0]] : 'CAPTURE_FIDELITY';
    console.log('STOP: preflight failed at gate ' + failed[0] + ' — primary reason ' + reason);
    console.log('Fix only the infrastructure problem, then rerun. This session is NOT strategy evidence.');
    process.exit(1);
  }
  console.log('Preflight PASS — proceeding to Phase 5A for ' + DAY + '.');
  console.log('');

  // ---- 2. PHASE 5A on this session only ------------------------------------
  const session = await p5a.runSession(corpus, DAY, {});
  const report = {
    phase: 'PHASE 5 SESSION PIPELINE',
    day: DAY,
    generatedAt: new Date().toISOString(),
    costPct: COST,
    isValidation: true,
    // THE REQUIRED PREFLIGHT ORDER IS EXACTLY A → G → B → C → D → E → F.
    // Gate G is a SEPARATE required gate and must remain BETWEEN A and B; it is
    // not shorthand for "A–F". `gateOrder` records the order that actually ran.
    gateOrder: ['A', 'G', 'B', 'C', 'D', 'E', 'F'],
    preflight: {
      pass: pf.pass,
      gates: Object.fromEntries(['A', 'G', 'B', 'C', 'D', 'E', 'F'].map((k) => [k, !!(pf.gates[k] && pf.gates[k].ok)])),
      raw: pf.raw,
      hashes: pf.hashes,
    },
    population: session.population,
    // THE POPULATION FUNNEL, THREE CATEGORIES REPORTED SEPARATELY so a shrink in
    // the eligible set is always attributable and never silently dropped:
    //   MICRO_NO_DATA   — an event whose 30s window could not be read from tape
    //   TRIGGER_NOT_MET — change30 branch only: the candidate was measured but the
    //                     change30 condition was not satisfied
    //   FOLLOW_REJECTED — eligible candidates the one execution authority refused
    funnel: {
      MICRO_NO_DATA: {
        eventsWithoutUsableTape: session.population.missingInsufficientTapeWindows,
        change30NotApproved: (session.population.triggerNotMet || {}).MICRO_NO_DATA || 0,
      },
      TRIGGER_NOT_MET: {
        CHANGE30_NOT_MET: (session.population.triggerNotMet || {}).CHANGE30_NOT_MET || 0,
      },
      FOLLOW_REJECTED: session.population.rejectedByFollow,
    },
    characteristics: session.characteristics,
    baseline: session.baseline.metrics,
    change30: session.change30.metrics,
    alignment: session.alignment,
  };

  const line = (m) => 'trades ' + (m.trades || 0) + ' · netPF ' + (m.netPF == null ? 'n/a' : m.netPF.toFixed(3)) +
    ' · exp ' + (m.expectancyR == null ? 'n/a' : m.expectancyR.toFixed(3)) + 'R · netR ' +
    (m.netR == null ? 'n/a' : m.netR.toFixed(3)) + ' · win ' + (m.winPct == null ? 'n/a' : m.winPct.toFixed(1)) +
    '% · maxDD ' + (m.maxDDR == null ? 'n/a' : m.maxDDR.toFixed(2)) + 'R';
  console.log('--- ' + DAY + ' · BASELINE vs CHANGE30 ---');
  console.log('  baseline : ' + line(session.baseline.metrics));
  console.log('  change30 : ' + line(session.change30.metrics));
  console.log('  population: armed ' + session.population.armedEvents + ' · usable tape ' + session.population.eventsWithUsableTape +
    ' · in-window ' + session.population.inWindowSignals + ' · eligible base ' + session.population.eligibleBaseline +
    '/c30 ' + session.population.eligibleChange30 + ' · fills base ' + session.population.baselineFills +
    '/c30 ' + session.population.change30Fills + ' · followRejected ' + JSON.stringify(session.population.rejectedByFollow) +
    ' · insufficientTape(MICRO_NO_DATA) ' + session.population.missingInsufficientTapeWindows +
    ' · disagreement ' + session.population.branchDisagreementInstances);
  console.log('  funnel MICRO_NO_DATA  : eventsWithoutUsableTape ' + report.funnel.MICRO_NO_DATA.eventsWithoutUsableTape +
    ' · change30NotApproved ' + report.funnel.MICRO_NO_DATA.change30NotApproved);
  console.log('  funnel TRIGGER_NOT_MET: ' + JSON.stringify(report.funnel.TRIGGER_NOT_MET));
  console.log('  funnel FOLLOW_REJECTED: ' + JSON.stringify(report.funnel.FOLLOW_REJECTED));
  console.log('  tape: ' + JSON.stringify(session.characteristics.tapeQuality));
  console.log('  hashes: ' + JSON.stringify(report.preflight.hashes));
  console.log('');

  const outAbs = path.join(TERMINAL_DIR, 'phase5-session-' + DAY + '.json');
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));
  console.log('written: ' + path.relative(ROOT, outAbs));
  console.log('');
  console.log('This is ONE independent session. Phase 5A decides on the accumulated set, not one day.');
  return report;
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { REASON_BY_GATE, DAY };
