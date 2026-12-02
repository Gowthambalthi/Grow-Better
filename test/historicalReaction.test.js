'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('path');

const learner = require('../news/historicalReactionLearner');
const pmc = require('../news/preMarketCatalysts');
const watchlist = require('../news/tomorrowWatchlist');

test('historicalReactionLearner: category-level reaction accurately reflects empirical event studies', () => {
  // 1. deals | UP (fades intraday, t = -6.53)
  const dealsUp = learner.evaluateHistoricalMove({ category: 'deals', direction: 'UP' });
  assert.equal(dealsUp.categoryStats.agrees, false, 'deals UP must be recognized as historically contradicted');
  assert.ok(dealsUp.categoryStats.movePct < 0, 'deals UP historical return must be negative');
  assert.ok(dealsUp.categoryStats.tStat <= -2.0, 'deals UP t-stat must be statistically significant negative');
  assert.equal(dealsUp.isFade, true);

  // 2. oil | UP (expands intraday, t = +5.71)
  const oilUp = learner.evaluateHistoricalMove({ category: 'oil', direction: 'UP' });
  assert.equal(oilUp.categoryStats.agrees, true, 'oil UP must agree with label');
  assert.ok(oilUp.categoryStats.movePct > 0, 'oil UP move must be positive');
  assert.ok(oilUp.categoryStats.tStat >= 2.0, 'oil UP t-stat must be statistically significant positive');
  assert.equal(oilUp.isRunner, true);

  // 3. results | UP (mean-reverts, t = -6.83, n=2,559)
  const resultsUp = learner.evaluateHistoricalMove({ category: 'results', direction: 'UP' });
  assert.equal(resultsUp.categoryStats.agrees, false);
  assert.ok(resultsUp.categoryStats.movePct < 0);
  assert.ok(resultsUp.categoryStats.n > 2000);
});

test('historicalReactionLearner: company-specific reaction identifies proven runners vs faders', () => {
  // Proven runner: VBL (n=21, win rate 61.9%, mean +1.14%)
  const vbl = learner.evaluateHistoricalMove({ symbol: 'VBL', direction: 'UP' });
  assert.ok(vbl.companyStats, 'VBL must have company stats');
  assert.ok(vbl.companyStats.winRate >= 58.0, 'VBL win rate must be >= 58%');
  assert.ok(vbl.companyStats.meanMove >= 0.50, 'VBL mean move must be >= 0.50%');
  assert.equal(vbl.isRunner, true);

  // Proven fader/dump: COCHINSHIP (n=24, win rate 33.3%, mean -1.002%)
  const cochin = learner.evaluateHistoricalMove({ symbol: 'COCHINSHIP', direction: 'UP' });
  assert.ok(cochin.companyStats, 'COCHINSHIP must have company stats');
  assert.ok(cochin.companyStats.winRate <= 40.0, 'COCHINSHIP win rate must be <= 40%');
  assert.ok(cochin.companyStats.meanMove <= -0.50, 'COCHINSHIP mean move must be negative <= -0.50%');
  assert.equal(cochin.isFade, true);
});

test('historicalReactionLearner: "learn from old" boosts runners and penalizes faders', () => {
  // Combined Runner: ADANIPORTS on oil UP
  const adani = learner.evaluateHistoricalMove({ symbol: 'ADANIPORTS', category: 'oil', direction: 'UP' });
  assert.equal(adani.verdict, 'HISTORICAL_RUNNER');
  assert.ok(adani.confidenceDelta >= 15, 'ADANIPORTS + oil UP must receive strong positive confidence boost');
  assert.equal(adani.badge, '🚀 HISTORICAL RUNNER');

  // Combined Fader: COCHINSHIP on deals UP
  const cochin = learner.evaluateHistoricalMove({ symbol: 'COCHINSHIP', category: 'deals', direction: 'UP' });
  assert.equal(cochin.verdict, 'HISTORICAL_FADE');
  assert.ok(cochin.confidenceDelta <= -20, 'COCHINSHIP + deals UP must receive strong confidence penalty');
  assert.equal(cochin.badge, '⚠️ HISTORICAL FADE');
});

test('historicalReactionLearner: micro detail trajectory measures minute-by-minute curve', () => {
  // 1. ORDER: initial 5m burst followed by 30-60m decay
  const ord = learner.evaluateHistoricalMove({ symbol: 'PTC', category: 'deals', direction: 'UP', materiality: 'ORDER' });
  assert.ok(ord.microTrajectory, 'Micro trajectory must exist for ORDER');
  assert.ok(ord.microTrajectory.jump.mean > 0.30, 'ORDER initial jump must be > +0.30%');
  assert.ok(ord.microTrajectory.f5.win > 60.0, 'ORDER first 5m win rate must exceed 60%');
  assert.ok(ord.microTrajectory.f60.med <= 0.0, 'ORDER 60m median must decay to <= 0');
  assert.ok(ord.optimalHoldingWindow.includes('0 to 5 minutes'), 'Optimal holding window must be 0 to 5 minutes');

  // 2. RESULTS: immediate bleed into close
  const res = learner.evaluateHistoricalMove({ symbol: 'INFY', category: 'results', direction: 'UP', materiality: 'RESULTS' });
  assert.ok(res.microTrajectory, 'Micro trajectory must exist for RESULTS');
  assert.ok(res.microTrajectory.f15.mean < 0, 'RESULTS 15m drift must be negative');
  assert.ok(res.microTrajectory.toClose.mean < 0, 'RESULTS toClose drift must be negative');
  assert.ok(res.optimalHoldingWindow.includes('DO NOT CHASE LONG'), 'Optimal holding window must advise against chasing');
});

test('historicalReactionLearner: pop-fade hazard detects over-chasing traps (priorMove >= 2.0%)', () => {
  // Even a runner like VBL is penalized if entered after a mega pop >= 2.0%
  const pop = learner.evaluateHistoricalMove({
    symbol: 'VBL',
    category: 'deals',
    direction: 'UP',
    materiality: 'ORDER',
    priorMovePct: 2.5
  });

  assert.equal(pop.verdict, 'HISTORICAL_FADE', 'Overmoved runner must flip to HISTORICAL_FADE');
  assert.ok(pop.jumpBandWarning.includes('MEGA_POP_FADE_RISK'), 'Warning must identify mega pop risk');
  assert.ok(pop.confidenceDelta < 0, 'Net confidence delta must be negative due to over-chasing hazard');
});

test('historicalReactionLearner: predictive discoveries (order sweet spot, margin beat, and pre-leakage)', () => {
  // 1. Mid-cap order sweet spot (₹200 - ₹1,000 Cr) boosts conviction on non-fader
  const midOrder = learner.evaluateHistoricalMove({
    symbol: 'PTC',
    category: 'deals',
    direction: 'UP',
    materiality: 'ORDER',
    title: 'PTC India bags commercial power contract worth Rs 450 Cr'
  });
  assert.ok(midOrder.summary.includes('sweet spot'), 'Mid-order sweet spot must be recognized');

  // 2. Margin expansion quality beat on earnings
  const marginBeat = learner.evaluateHistoricalMove({
    symbol: 'VBL',
    category: 'results',
    direction: 'UP',
    materiality: 'RESULTS',
    title: 'Q2 Net Profit Jumps 25% YoY with 250 bps EBITDA Margin Expansion'
  });
  assert.ok(marginBeat.summary.includes('Quality Earnings Beat'), 'Quality margin expansion must be recognized');

  // 3. Pre-news insider leakage penalty
  const leaked = learner.evaluateHistoricalMove({
    symbol: 'VBL',
    category: 'deals',
    direction: 'UP',
    materiality: 'ORDER',
    preLeakagePct: 1.8
  });
  assert.ok(leaked.summary.includes('Pre-news insider leakage'), 'Insider leakage must trigger penalty');
  assert.equal(leaked.verdict, 'HISTORICAL_FADE');
});

test('preMarketCatalysts: predictCatalyst integrates historical learning into conviction', () => {
  // Test 1: COCHINSHIP order win without active tape breakout -> Trade is REFUSED due to historical fade
  const predCochin = pmc.predictCatalyst({
    symbol: 'COCHINSHIP',
    title: 'Secures New Commercial Defence Shipbuilding Order of Rs 250 Cr',
    materiality: 'ORDER'
  });

  assert.equal(predCochin.historicalVerdict, 'HISTORICAL_FADE');
  assert.ok(predCochin.historicalConfidenceDelta < 0, 'Confidence delta must be negative');
  assert.equal(predCochin.takeTrade, false, 'COCHINSHIP naive order win buy must be refused');
  assert.equal(predCochin.tradeStatus, 'HISTORICAL_FADE');
  assert.ok(predCochin.rationale.includes('Learned from past'), 'Rationale must include learned past findings');

  // Test 2: VBL positive contract / expansion -> Boosts conviction and tags historical runner
  const predVbl = pmc.predictCatalyst({
    symbol: 'VBL',
    title: 'Commences Commercial Production at New Green-field Facility',
    materiality: 'CORPORATE_ACTION'
  });

  assert.ok(predVbl.historicalReaction, 'Historical reaction must be present');
  assert.ok(predVbl.confidence >= 80, 'VBL confidence must be high');
  assert.ok(predVbl.rationale.includes('VBL historically expanded on news'), 'Rationale must cite VBL historical edge');
});

test('tomorrowWatchlist: includes historicalReaction and historicalVerdict for every candidate', () => {
  const wl = watchlist.generate();
  assert.ok(wl && Array.isArray(wl.stocks));
  if (wl.stocks.length > 0) {
    const s = wl.stocks[0];
    assert.ok('historicalReaction' in s, 'Candidate must have historicalReaction field');
    assert.ok('historicalVerdict' in s, 'Candidate must have historicalVerdict field');
  }
});

test('historicalReactionLearner: failure mechanisms & golden confluence discovery tests', () => {
  // 1. Volume Surge Runner vs Vacuum Fade
  const volRunner = learner.evaluateHistoricalMove({
    symbol: 'VBL',
    category: 'corporate_action',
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
    symbol: 'PTC',
    category: 'corporate_action',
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
