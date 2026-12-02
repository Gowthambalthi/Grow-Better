'use strict';

const pmc = require('../common/news/preMarketCatalysts');
const autoLearner = require('../common/news/autoCatalystLearner');

const testCases = [
  { symbol: 'JSWSTEEL', title: 'JSW Steel reports Consolidated Crude Steel Production of 25.73 Lakh Tonnes for October 2026' },
  { symbol: 'HEG', title: 'TACC Receives Approval Letter for Rs 609.50 Crore Incentive under ECMS for its Synthetic Graphite Anode Material Project in Dewas' },
  { symbol: 'ASTEC', title: 'Significant increase in volume has been observed in Astec LifeSciences Limited. Company submitted response to exchange.' },
  { symbol: 'PETRONET', title: 'Communication to shareholders regarding deduction of tax at source (TDS) on interim dividend' },
  { symbol: 'KALYANKJIL', title: 'Outcome of Board Meeting for Q2 Results: Net profit jumps 64% YoY to Rs 477 crore, revenue up 31%' }
];

console.log('--- TESTING AUTO-LEARNED FAILURE GUARDRAILS ---');
testCases.forEach(tc => {
  const p = pmc.predictCatalyst(tc, { movePct: 0 });
  console.log('[' + tc.symbol + ']');
  console.log('  TakeTrade: ' + p.takeTrade);
  console.log('  Badge:     ' + p.badge);
  console.log('  Rationale: ' + p.rationale);
  console.log('');
});

console.log('--- TESTING LIVE FAILURE OBSERVATION & DIAGNOSIS ---');
// Simulate live observation where JSWSTEEL failed to move
const obs = autoLearner.recordLiveCatalystObservation(
  { symbol: 'JSWSTEEL', title: testCases[0].title, ts: Date.now() - 30 * 60000, takeTrade: true, badge: '⚡ BULLISH BUY' },
  720.0, 0.0, 0.0, 0.8, 12.0
);
console.log('Diagnosed Result:', obs);
console.log('Learner Stats:', autoLearner.getLearnerStats());
