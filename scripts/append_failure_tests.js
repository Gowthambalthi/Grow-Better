const fs = require('fs');
const path = require('path');

const testPath = path.join(__dirname, '..', 'test', 'historicalReaction.test.js');
let content = fs.readFileSync(testPath, 'utf8');

const additionalTests = `
test('historicalReactionLearner: failure mechanisms & golden confluence discovery tests', () => {
  // 1. Volume Surge Runner vs Vacuum Fade
  const volRunner = learner.evaluateHistoricalMove({
    symbol: 'TMB',
    category: 'results',
    direction: 'UP',
    volSurgeRatio: 3.5
  });
  assert.ok(volRunner.summary.includes('Massive volume surge'), 'Vol surge must be recognized');
  assert.equal(volRunner.verdict, 'HISTORICAL_RUNNER');

  const volVacuum = learner.evaluateHistoricalMove({
    symbol: 'INFY',
    category: 'deals',
    direction: 'UP',
    volSurgeRatio: 0.5
  });
  assert.ok(volVacuum.summary.includes('Volume vacuum'), 'Volume vacuum must be detected');
  assert.equal(volVacuum.verdict, 'HISTORICAL_FADE');

  // 2. Gap-Down Trap on Good News
  const gapDownTrap = learner.evaluateHistoricalMove({
    symbol: 'RELIANCE',
    category: 'deals',
    direction: 'UP',
    openGapPct: -1.2
  });
  assert.ok(gapDownTrap.summary.includes('Gap-down trap'), 'Gap down trap must be detected');
  assert.equal(gapDownTrap.verdict, 'HISTORICAL_FADE');

  // 3. Pre-event Runup Exhaustion
  const exhausted = learner.evaluateHistoricalMove({
    symbol: 'TCS',
    category: 'results',
    direction: 'UP',
    prior5dRunup: 9.5
  });
  assert.ok(exhausted.summary.includes('Severe pre-event runup'), 'Severe pre-event runup must be penalized');

  // 4. Institutional Golden Confluence
  const golden = learner.evaluateHistoricalMove({
    symbol: 'PTCIL',
    category: 'deals',
    direction: 'UP',
    isStage2: true,
    prior5dRunup: 1.5,
    openGapPct: 1.8,
    volSurgeRatio: 2.5
  });
  assert.equal(golden.badge, '⭐ INSTITUTIONAL GOLDEN CONFLUENCE');
  assert.equal(golden.verdict, 'HISTORICAL_RUNNER');

  // 5. Executive Resignation Short Edge
  const execResign = learner.evaluateHistoricalMove({
    symbol: 'ZEEL',
    category: 'ceo',
    direction: 'DOWN',
    title: 'Managing Director and CEO resigns with immediate effect'
  });
  assert.ok(execResign.summary.includes('Executive Resignation Short Edge'), 'Resignation short edge must be flagged');
  assert.equal(execResign.verdict, 'HISTORICAL_RUNNER');
});
`;

if (!content.includes('failure mechanisms & golden confluence discovery tests')) {
  content += additionalTests;
  fs.writeFileSync(testPath, content);
  console.log('Appended deep empirical tests to test/historicalReaction.test.js');
} else {
  console.log('Tests already present.');
}
