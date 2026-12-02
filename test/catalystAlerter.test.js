'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const ca = require('../common/news/catalystAlerter');
const pmc = require('../common/news/preMarketCatalysts');
const financialComparison = require('../common/news/financialComparison');

test('catalystAlerter: rejects penny stock (< ₹30) and volume 1 (GLFL pattern)', async () => {
  const result = await ca.dispatchNewFilingAlerts([{
    id: 'TEST-GLFL-1',
    symbol: 'GLFL',
    title: 'Gujarat Lease Financing Order Win',
    materiality: 'ORDER',
    ts: Date.now()
  }], {
    getQuote: () => ({ ltp: 4.89, volume: 1, move1mPct: 0, move5mPct: 0, movePct: 0 })
  });

  assert.equal(result, 0, 'GLFL at ₹4.89 with volume 1 must be strictly blocked from alerting');
});

test('catalystAlerter: rejects illiquid stocks with volume < 25,000', async () => {
  const result = await ca.dispatchNewFilingAlerts([{
    id: 'TEST-LOWVOL-1',
    symbol: 'LOWVOLSYM',
    title: 'Major Contract Award',
    materiality: 'ORDER',
    ts: Date.now()
  }], {
    getQuote: () => ({ ltp: 150.0, volume: 500, move1mPct: 0.5, move5mPct: 1.0, movePct: 1.0 })
  });

  assert.equal(result, 0, 'Stock with volume < 25,000 must be strictly blocked');
});

test('preMarketCatalysts: rejects falling tape even with positive contract win', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'TESTSYM',
    title: 'Secures INR 500 Cr Order',
    materiality: 'ORDER',
    ts: Date.now()
  }, {
    price: 250,
    volume: 500000,
    move1mPct: -0.25, // Actively dumping
    move5mPct: -0.60
  });

  assert.equal(pred.bias, 'BEARISH', 'Falling tape must override text and be classified as SELL/FADE');
  assert.equal(pred.prediction, 'SELL / FADE');
});

test('preMarketCatalysts: rejects flat/low momentum post-news as low momentum trap', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'FLATSYM',
    title: 'Signs Strategic Partnership',
    materiality: 'ORDER',
    ts: Date.now() - 10 * 60 * 1000 // Stale news from 10 minutes ago
  }, {
    price: 320,
    volume: 200000,
    move1mPct: 0.02, // Stagnant
    move5mPct: 0.05
  });

  assert.equal(pred.prediction, 'NEUTRAL / LOW MOMENTUM', 'Flat momentum on 10m old news must be flagged as low momentum');
});

test('preMarketCatalysts: micro resting tick (-0.05% 1m) on positive news does NOT trigger fake SELL/FADE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'RESTSYM',
    title: 'Secures INR 300 Cr Order',
    materiality: 'ORDER',
    ts: Date.now()
  }, {
    price: 450,
    volume: 350000,
    move1mPct: -0.05, // Normal 1m tick wiggle
    move5mPct: 0.20
  });

  assert.notEqual(pred.prediction, 'SELL / FADE', 'Minor resting tick must not invert a bullish catalyst to SELL/FADE');
  assert.equal(pred.prediction, 'NEUTRAL / LOW MOMENTUM');
});

test('preMarketCatalysts: confirmed thrust (+0.25% 1m) on positive news triggers BUY/GO UP', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'ROCKETSYM',
    title: 'Q2 Net Profit Surges 85% YoY',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 750,
    volume: 500000,
    move1mPct: 0.25, // Strong thrust
    move5mPct: 0.50
  });

  assert.equal(pred.bias, 'BULLISH');
  assert.equal(pred.prediction, 'BUY / GO UP');
  assert.equal(pred.takeTrade, true);
  assert.equal(pred.tradeStatus, 'TAKE_TRADE');
});

test('preMarketCatalysts: rejects trade if stock already moved (+1.8%) into/after filing', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'MOVEDSYM',
    title: 'Major Solar Contract Win',
    materiality: 'ORDER',
    ts: Date.now()
  }, {
    price: 420,
    volume: 350000,
    movePct: 1.8, // Already moved!
    move1mPct: 0.15,
    move5mPct: 0.8
  });

  assert.equal(pred.prediction, 'DO NOT CHASE / ALREADY MOVED');
  assert.equal(pred.takeTrade, false);
  assert.equal(pred.tradeStatus, 'ALREADY_MOVED');
});

test('preMarketCatalysts: rejects yesterday news during market hours as stale', () => {
  const yesterdayTs = Date.now() - 20 * 3600 * 1000; // 20 hours ago
  const pred = pmc.predictCatalyst({
    symbol: 'OLDNEWS',
    title: 'Q2 Results Announcement',
    materiality: 'RESULTS',
    ts: yesterdayTs
  }, {
    price: 550,
    volume: 150000,
    move1mPct: 0.20,
    move5mPct: 0.35
  });

  // If evaluated during market hours, yesterday filings are refused
  const d = new Date(Date.now() + 330 * 60000);
  const isMarketHours = (d.getUTCDay() >= 1 && d.getUTCDay() <= 5) && (d.getUTCHours() * 100 + d.getUTCMinutes() >= 915 && d.getUTCHours() * 100 + d.getUTCMinutes() < 1530);
  if (isMarketHours) {
    assert.equal(pred.prediction, 'DO NOT TRADE / STALE YESTERDAY');
    assert.equal(pred.takeTrade, false);
  } else {
    // Outside market hours, tape or overnight checks apply
    assert.ok(pred.prediction);
  }
});

test('preMarketCatalysts: routine land purchase (ASHIANA pattern) is rejected as ROUTINE_LAND_ACQUISITION', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'ASHIANA',
    title: 'Ashiana Housing Limited has informed the Exchange regarding Intimation under Regulation 30... about acquisition of Land in Gurugram (Haryana)',
    materiality: 'CORPORATE_ACTION',
    ts: Date.now()
  });

  assert.equal(pred.takeTrade, false);
  assert.equal(pred.tradeStatus, 'ROUTINE_LAND_ACQUISITION');
  assert.equal(pred.badge, '🏞️ ROUTINE LAND (NO M&A)');
});

test('preMarketCatalysts: regulatory orders passed (INDOAMIN/SNOWMAN pattern) rejected as REGULATORY_ORDER', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'INDOAMIN',
    title: 'Indo Amines Limited has informed the Exchange about Action(s) initiated or orders passed',
    materiality: 'OTHER',
    ts: Date.now()
  });

  assert.equal(pred.takeTrade, false);
  assert.equal(pred.tradeStatus, 'REGULATORY_ORDER');
  assert.equal(pred.badge, '⚠️ REGULATORY ORDER (RISK)');
});

test('preMarketCatalysts: uncertain quarterly results without beat metrics rejected as RESULTS_UNCERTAIN', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'MONARCH',
    title: 'Monarch Networth Capital Limited has submitted to the Exchange, the financial results for the period ended September 30, 2026',
    materiality: 'RESULTS',
    ts: Date.now()
  });

  assert.equal(pred.takeTrade, false);
  assert.equal(pred.tradeStatus, 'RESULTS_UNCERTAIN');
  assert.equal(pred.badge, '📊 RESULTS (UNCERTAIN)');
});

test('preMarketCatalysts: getOvernightCatalystBatch does NOT pick low-quality routine filings as topPick', () => {
  const batch = pmc.getOvernightCatalystBatch();
  assert.ok(batch);
  // Low-quality routine land purchases (ASHIANA), penny stocks (GAYAHWS), and uncertain results must NEVER be topPick
  if (batch.topPick) {
    assert.notEqual(batch.topPick.symbol, 'ASHIANA', 'Ashiana routine land must never be topPick');
    assert.notEqual(batch.topPick.symbol, 'GAYAHWS', 'Penny stock must never be topPick');
    assert.notEqual(batch.topPick.symbol, 'ELECTHERM', 'Loan default must never be topPick');
    assert.notEqual(batch.topPick.tradeStatus, 'RESULTS_UNCERTAIN', 'Uncertain results must never be topPick');
    assert.equal(batch.topPick.takeTrade, true, 'Top pick must be an actionable trade');
  }
});

test('preMarketCatalysts: loan/debt default (ELECTHERM pattern) rejected as SELL/FADE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'ELECTHERM',
    title: 'Disclosure of default on payment of interest / repayment of principal amount on loans from Banks / Financial Institutions',
    materiality: 'OTHER',
    kind: 'Defaults on Payment of Interest/Principal',
    ts: Date.now()
  });

  assert.equal(pred.prediction, 'SELL / FADE');
  assert.equal(pred.bias, 'BEARISH');
  assert.ok(pred.confidence >= 80);
});

test('preMarketCatalysts: statutory tax/GST order (DELHIVERY pattern) rejected as REGULATORY_ORDER', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'DELHIVERY',
    title: 'Ecom Express Limited, wholly owned subsidiary of Delhivery Limited has received an order under the Uttar Pradesh Goods and Services Tax Act, 2017',
    materiality: 'OTHER',
    ts: Date.now()
  });

  assert.equal(pred.takeTrade, false);
  assert.equal(pred.tradeStatus, 'REGULATORY_ORDER');
  assert.equal(pred.badge, '⚠️ REGULATORY ORDER (RISK)');
});

test('preMarketCatalysts: scheme of demerger NOC (ASTRAMICRO pattern) is recognized as STRATEGIC M&A', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'ASTRAMICRO',
    title: 'Receipt of Observation letter with no adverse observations/No Objection letter from the Stock Exchanges on the Scheme of Demerger.',
    materiality: 'CORPORATE_ACTION',
    ts: Date.now()
  });

  assert.equal(pred.takeTrade, true);
  assert.equal(pred.tradeStatus, 'TAKE_TRADE');
  assert.equal(pred.badge, '💼 STRATEGIC M&A');
  assert.equal(pred.bias, 'BULLISH');
});

test('preMarketCatalysts: superannuation is classified as routine administrative retirement', () => {
  const item = {
    symbol: 'HEIDELBERG',
    kind: 'Cessation',
    title: 'HeidelbergCement India Limited has informed the Exchange regarding Cessation of Mrs. Poonam Sharma, Director Human Resources, consequent to her superannuation',
    text: 'HeidelbergCement India Limited has informed the Exchange regarding Cessation of Mrs. Poonam Sharma, Director Human Resources, consequent to her superannuation',
    materiality: 'MANAGEMENT',
    ts: Date.UTC(2026, 9, 29, 10, 22, 15)
  };
  const pred = pmc.predictCatalyst(item);
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.equal(pred.takeTrade, false);
});

test('preMarketCatalysts: record date notice is classified as routine administrative disclosure', () => {
  const item = {
    symbol: 'GODREJCP',
    kind: 'Record Date',
    title: 'Godrej Consumer Products Limited has informed the Exchange that Record date for the purpose of Dividend is 04-Nov-2026.',
    text: 'Godrej Consumer Products Limited has informed the Exchange that Record date for the purpose of Dividend is 04-Nov-2026.',
    materiality: 'CAPITAL',
    ts: Date.UTC(2026, 9, 29, 10, 17, 7)
  };
  const pred = pmc.predictCatalyst(item);
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.equal(pred.takeTrade, false);
});

test('preMarketCatalysts: evaluatePreMarketAuction returns AWAITING_AUCTION when market closed and pre-open not yet evaluated', () => {
  const catalyst = {
    symbol: 'ASTRAMICRO',
    bias: 'BULLISH',
    direction: 'UP'
  };
  const assessment = pmc.evaluatePreMarketAuction(catalyst, {});
  assert.equal(assessment.status, 'AWAITING_AUCTION');
  assert.match(assessment.label, /AWAITING 09:08 IEP/);
  assert.match(assessment.plan, /awaiting 09:08 am auction discovery/i);
});

test('preMarketCatalysts: evaluatePreMarketAuction flags over-extended gap (> +3.8%) as GAP_FILL_FADE', () => {
  const catalyst = {
    symbol: 'ASTRAMICRO',
    bias: 'BULLISH',
    direction: 'UP',
    preMarketGapPct: 4.8,
    open: 1645.0,
    close: 1569.0,
    isPreMarketEvaluated: true
  };
  const assessment = pmc.evaluatePreMarketAuction(catalyst, { open: 1645.0, close: 1569.0 });
  assert.ok(assessment.status === 'GAP_FILL_FADE' || assessment.status === 'ALREADY_MOVED');
  assert.match(assessment.plan, /gap-fill|avoid buying|extreme gap-up/i);
});

test('preMarketCatalysts: evaluatePreMarketAuction flags sweet spot gap (+0.8% to +3.8%) as SWEET_SPOT_GAP or RUNNER_SWEET_SPOT', () => {
  const catalyst = {
    symbol: 'ASTRAMICRO',
    bias: 'BULLISH',
    direction: 'UP',
    preMarketGapPct: 1.8,
    open: 1597.0,
    close: 1569.0,
    isPreMarketEvaluated: true
  };
  const assessment = pmc.evaluatePreMarketAuction(catalyst, { open: 1597.0, close: 1569.0 });
  assert.ok(['SWEET_SPOT_GAP', 'RUNNER_SWEET_SPOT', 'LIMITED_MOVE_GAP'].includes(assessment.status));
  assert.ok(assessment.targetPrice > 0);
});

test('preMarketCatalysts: evaluatePreMarketAuction flags pre-open trap (< 0%) as PRE_OPEN_FADE_SELL or INSTITUTIONAL_TRAP', () => {
  const catalyst = {
    symbol: 'ASTRAMICRO',
    bias: 'BULLISH',
    direction: 'UP',
    preMarketGapPct: -0.9,
    open: 1555.0,
    close: 1569.0,
    isPreMarketEvaluated: true
  };
  const assessment = pmc.evaluatePreMarketAuction(catalyst, { open: 1555.0, close: 1569.0 });
  assert.ok(assessment.status === 'PRE_OPEN_FADE_SELL' || assessment.status === 'INSTITUTIONAL_TRAP');
  assert.match(assessment.plan, /rejected positive news/i);
});

test('preMarketCatalysts: getOvernightCatalystBatch limits top5Movers to strictly 5 or fewer candidates', () => {
  const batch = pmc.getOvernightCatalystBatch();
  assert.ok(Array.isArray(batch.top5Movers));
  assert.ok(batch.top5Movers.length <= 5);
  for (const mover of batch.top5Movers) {
    assert.ok(mover.price === 0 || mover.price >= 30, `Mover ${mover.symbol} should not be penny stock`);
    assert.notEqual(mover.tradeStatus, 'RESULTS_UNCERTAIN');
    assert.notEqual(mover.tradeStatus, 'ROUTINE_DISCLOSURE');
  }
});


test('preMarketCatalysts: past 5 candles huge run-up (+2.5%) blocks BUY and flags ALREADY_MOVED or SELL/FADE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'FRONT_RUN_SYM',
    title: 'Bagged Major Rs 1200 Cr Railway Contract',
    materiality: 'ORDER',
    ts: Date.now()
  }, {
    price: 450,
    volume: 800000,
    move1mPct: 0.05, // 1m resting
    move5mPct: 2.5,  // Huge 5-candle surge ahead of news!
    range5mPct: 2.8
  });

  assert.notEqual(pred.bias, 'BULLISH', 'Huge 5-candle runup must not trigger a BUY');
  assert.equal(pred.fiveCandleState, 'HUGE_RUNUP');
  assert.match(pred.fiveCandleVerdict, /HUGE/i);
  assert.match(pred.prediction, /ALREADY MOVED|SELL \/ FADE/);
});

test('preMarketCatalysts: past 5 candles tight base (range 0.35%) triggers STRONG BUY with 88% probability & targets', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'COILED_SYM',
    title: 'Q2 Net Profit Surges 95% YoY with Record Margins',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 1200,
    volume: 500000,
    move1mPct: 0.20,
    move5mPct: 0.30,
    range5mPct: 0.35
  });

  assert.equal(pred.bias, 'BULLISH');
  assert.equal(pred.recommendation, 'STRONG BUY');
  assert.ok(pred.probability >= 88);
  assert.equal(pred.fiveCandleState, 'TIGHT_BASE');
  assert.match(pred.fiveCandleVerdict, /TIGHT BASE/i);
  assert.equal(pred.targetPct, 1.8);
  assert.equal(pred.stopLossPct, -0.6);
  assert.equal(pred.rrRatio, '1:3.0');
  assert.equal(pred.targetPrice, 1221.6);
  assert.equal(pred.stopLossPrice, 1192.8);
});

test('preMarketCatalysts: past 5 candles dumping (-0.75%) triggers SELL/FADE with 85% probability & short targets', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'DUMP_SYM',
    title: 'Q2 Revenue misses estimates, margins contract',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 600,
    volume: 300000,
    move1mPct: -0.25,
    move5mPct: -0.75,
    range5mPct: 0.90
  });

  assert.equal(pred.bias, 'BEARISH');
  assert.equal(pred.recommendation, 'STRONG SELL / FADE');
  assert.equal(pred.probability, 85);
  assert.equal(pred.fiveCandleState, 'HEAVY_DUMP');
  assert.match(pred.fiveCandleVerdict, /DUMPING/i);
  assert.equal(pred.targetPct, -1.5);
  assert.equal(pred.stopLossPct, 0.5);
  assert.equal(pred.targetPrice, 591.0);
  assert.equal(pred.stopLossPrice, 603.0);
});


test('financialComparison: blowout beat with EBITDA +42% and PAT +85% vs prior year triggers STRONG BUY (92%)', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'TITANIC_BEAT',
    title: 'Q2 net profit jumps 85% YoY at Rs 450 Cr vs Rs 243 Cr; EBITDA surges 42% to Rs 620 Cr vs Rs 436 Cr; EBITDA margin expands 280 bps to 19.4% vs 16.6%',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 850,
    volume: 500000,
    move1mPct: 0.15,
    move5mPct: 0.25,
    range5mPct: 0.35
  });

  assert.equal(pred.bias, 'BULLISH');
  assert.equal(pred.recommendation, 'STRONG BUY');
  assert.ok(pred.probability >= 92, 'Blowout beat should have >= 92% conviction');
  assert.equal(pred.financialComparison.strengthGrade, 'BLOWOUT_BEAT');
  assert.equal(pred.financialComparison.ebitda.current, 620);
  assert.equal(pred.financialComparison.ebitda.prior, 436);
  assert.equal(pred.financialComparison.pat.current, 450);
  assert.equal(pred.financialComparison.pat.prior, 243);
  assert.match(pred.comparisonSummary, /EBITDA: ₹620 Cr vs ₹436 Cr/);
  assert.match(pred.comparisonSummary, /PAT: ₹450 Cr vs ₹243 Cr/);
});

test('financialComparison: turnaround from prior loss into profit triggers STRONG BUY (92%)', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'TURNAROUND_SYM',
    title: 'Posts Net Profit of Rs 120.5 Cr vs loss of Rs 35 Cr YoY; EBITDA rises 110% to Rs 180 Cr',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 320,
    volume: 400000,
    move1mPct: 0.18,
    move5mPct: 0.30
  });

  assert.equal(pred.bias, 'BULLISH');
  assert.equal(pred.recommendation, 'STRONG BUY');
  assert.ok(pred.probability >= 92);
  assert.equal(pred.financialComparison.pat.isTurnaroundProfit, true);
  assert.match(pred.comparisonSummary, /Turnaround into Profit/);
});

test('financialComparison: severe earnings miss (-42% PAT, margins contract 350 bps) triggers STRONG SELL/FADE (88%)', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'CRASH_SYM',
    title: 'Q2 Net Profit down 42% YoY at Rs 115 Cr vs Rs 198 Cr; EBITDA margins contract 350 bps',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 450,
    volume: 500000,
    move1mPct: -0.20,
    move5mPct: -0.40
  });

  assert.equal(pred.bias, 'BEARISH');
  assert.equal(pred.recommendation, 'STRONG SELL / FADE');
  assert.ok(pred.probability >= 88);
  assert.equal(pred.financialComparison.strengthGrade, 'SEVERE_MISS');
  assert.equal(pred.financialComparison.pat.current, 115);
  assert.equal(pred.financialComparison.pat.prior, 198);
  assert.match(pred.comparisonSummary, /PAT: ₹115 Cr vs ₹198 Cr/);
});

test('financialComparison: flat/tepid earnings (+1.2% PAT) blocks buy as FLAT_DISAPPOINTING', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'FLAT_RESULTS',
    title: 'Revenue at Rs 3,200 Cr vs Rs 2,580 Cr; PAT at Rs 85 Cr vs Rs 84 Cr',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 550,
    volume: 200000
  });

  assert.equal(pred.tradeStatus, 'FLAT_DISAPPOINTING');
  assert.equal(pred.takeTrade, false);
  assert.equal(pred.financialComparison.strengthGrade, 'FLAT_DISAPPOINTING');
  assert.ok(pred.probability <= 40);
});

test('financialComparison: mega order win (>= Rs 1000 Cr) triggers STRONG BUY (92%)', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'MEGA_ORDER_SYM',
    title: 'Secures major defence order worth Rs 1,450 Cr from Ministry of Defence',
    materiality: 'ORDER',
    ts: Date.now()
  }, {
    price: 780,
    volume: 600000,
    move1mPct: 0.15,
    move5mPct: 0.25
  });

  assert.equal(pred.bias, 'BULLISH');
  assert.equal(pred.recommendation, 'STRONG BUY');
  assert.ok(pred.probability >= 90);
  assert.equal(pred.financialComparison.order.tier, 'MEGA_ORDER');
  assert.equal(pred.financialComparison.order.valueCrore, 1450);
});

test('financialComparison: extracts all metrics (Sales, EBITDA, Margin, PBT, PAT, EPS, Order Book)', () => {
  const finComp = financialComparison.parseFinancialComparison(
    'Revenues jump 32% to Rs 3,450 Cr vs Rs 2,610 Cr; EBITDA rises 28% to Rs 580 Cr vs Rs 453 Cr; EBIT at Rs 490 Cr vs Rs 380 Cr; PBT up 35% at Rs 420 Cr vs Rs 311 Cr; PAT at Rs 315 Cr vs Rs 230 Cr; Net margin at 9.1% vs 8.8%; EPS at Rs 12.4 vs Rs 9.1; Secures new order worth Rs 850 Cr; Total order book at Rs 14,200 Cr; Declares interim dividend of Rs 6.5 per share',
    'Q2 Results: Revenues surge 32% with Solid Multi-Metric Growth'
  );

  assert.equal(finComp.hasFinancialData, true);
  assert.equal(finComp.sales.current, 3450);
  assert.equal(finComp.sales.prior, 2610);
  assert.equal(finComp.sales.changePct, 32.2);

  assert.equal(finComp.ebitda.current, 580);
  assert.equal(finComp.ebitda.prior, 453);
  assert.equal(finComp.ebitda.changePct, 28);

  assert.equal(finComp.ebit.current, 490);
  assert.equal(finComp.ebit.prior, 380);

  assert.equal(finComp.pbt.current, 420);
  assert.equal(finComp.pbt.prior, 311);
  assert.equal(finComp.pbt.changePct, 35);

  assert.equal(finComp.pat.current, 315);
  assert.equal(finComp.pat.prior, 230);
  assert.equal(finComp.pat.changePct, 37);

  assert.equal(finComp.eps.current, 12.4);
  assert.equal(finComp.eps.prior, 9.1);
  assert.equal(finComp.eps.changePct, 36.3);

  assert.equal(finComp.order.valueCrore, 850);
  assert.equal(finComp.orderBook.totalCrore, 14200);
  assert.equal(finComp.dividend.perShare, 6.5);

  // Check structured metricsList has all fields for UI
  assert.ok(finComp.metricsList.length >= 7, 'Should have at least 7 structured metrics');
  const metricKeys = finComp.metricsList.map(m => m.key);
  assert.ok(metricKeys.includes('sales'));
  assert.ok(metricKeys.includes('ebitda'));
  assert.ok(metricKeys.includes('pbt'));
  assert.ok(metricKeys.includes('pat'));
  assert.ok(metricKeys.includes('eps'));
  assert.ok(metricKeys.includes('order'));
  assert.ok(metricKeys.includes('orderBook'));
  assert.ok(metricKeys.includes('dividend'));

  assert.match(finComp.allMetricsSummary, /Sales \/ Revenue:/);
  assert.match(finComp.allMetricsSummary, /EBITDA/);
  assert.match(finComp.allMetricsSummary, /EPS:/);
  assert.match(finComp.allMetricsSummary, /Total Order Book:/);
});

test('catalystAlerter: getMarketSessionStatus distinguishes pre-market from post-market and continuous', () => {
  const status = ca.getMarketSessionStatus();
  assert.ok(status);
  assert.ok(typeof status.isMarketHours === 'boolean');
  assert.ok(['PRE_MARKET', 'CONTINUOUS', 'POST_MARKET', 'OVERNIGHT', 'WEEKEND'].includes(status.phase));
  assert.ok(typeof status.reason === 'string');
});

test('catalystAlerter: pre-market filings are kept in standby without permanent ledger skip', async () => {
  const sym = 'PRETESTSYM';
  const filingId = 'TEST-PREMARKET-STANDBY-1';
  const result = await ca.dispatchNewFilingAlerts([{
    id: filingId,
    symbol: sym,
    title: 'Wins Major Green Energy Contract of Rs 450 Cr',
    materiality: 'ORDER',
    ts: Date.now()
  }], {
    getQuote: () => ({ ltp: 250, volume: 500000, move1mPct: 0.20, move5mPct: 0.40, movePct: 0.50 })
  });

  const isMarketHours = ca.isMarketHoursNow();
  if (!isMarketHours) {
    assert.equal(result, 0);
  }
});

test('preMarketCatalysts: Syrma Dump Effect triggers SELL/FADE on results with falling tape', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'SYRMA_TEST',
    title: 'Financial Results for the Quarter Ended September 30, 2026',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 450,
    volume: 350000,
    move1mPct: -0.15,
    move5mPct: -0.35,
    movePct: -1.04
  });

  assert.equal(pred.takeTrade, true, 'Syrma Dump must be actionable takeTrade');
  assert.equal(pred.bias, 'BEARISH');
  assert.equal(pred.prediction, 'SELL / FADE');
  assert.ok(pred.badge.includes('SYRMA'));
});

test('preMarketCatalysts: Dixon Relief Breakout triggers BUY on results with buying thrust', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'DIXON_TEST',
    title: 'Financial Results for the Quarter Ended September 30, 2026',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 8500,
    volume: 120000,
    move1mPct: 0.22,
    move5mPct: 0.45,
    movePct: 0.80
  });

  assert.equal(pred.takeTrade, true, 'Dixon Breakout must be actionable takeTrade');
  assert.equal(pred.bias, 'BULLISH');
  assert.equal(pred.prediction, 'BUY / GO UP');
  assert.ok(pred.badge.includes('DIXON'));
});

test('preMarketCatalysts: newspaper publication of results (VIDYAWIRES pattern) is rejected as ROUTINE_DISCLOSURE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'VIDYAWIRES',
    title: 'Newspapers Publication of Extract of Un-Audited Financial Results of the Company for the quarter and half year ended 30th September, 2026',
    materiality: 'ROUTINE',
    ts: Date.now()
  }, {
    price: 79.51,
    volume: 150000,
    movePct: -2.17
  });

  assert.equal(pred.takeTrade, false, 'Newspaper publication must NEVER be actionable trade');
  assert.equal(pred.bias, 'NEUTRAL');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.match(pred.badge, /NEWSPAPER/i);
  assert.match(pred.actionBtnLabel, /Routine/i);
});

test('preMarketCatalysts: board meeting notice to consider results (PANJON pattern) is rejected as ROUTINE_DISCLOSURE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'PANJON',
    title: 'Panjon Ltdhas informed BSE that the meeting of the Board of Directors of the Company is scheduled on 13/11/2026 ,inter alia, to consider and approve 1) The Un-audited Financial Results',
    materiality: 'BOARD',
    ts: Date.now()
  }, {
    price: 3501.50,
    volume: 250000,
    movePct: -0.01,
    move1mPct: -0.20
  });

  assert.equal(pred.takeTrade, false, 'Board meeting scheduling notice must NEVER trigger short call');
  assert.equal(pred.bias, 'NEUTRAL');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.match(pred.badge, /BOARD MEETING/i);
  assert.match(pred.actionBtnLabel, /Routine/i);
});

test('preMarketCatalysts: major expansion catalyst (AMBUJACEM pattern) dipping -1.6% does NOT trigger short', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'AMBUJACEM',
    title: 'Ambuja Cements Firms Up Its Next Growth Phase with ~30 MTPA Expansion',
    materiality: 'OTHER',
    ts: Date.now()
  }, {
    price: 349.00,
    volume: 1200000,
    movePct: -1.61
  });

  assert.equal(pred.takeTrade, false, 'Expansion catalyst dipping in red market must NOT trigger short');
  assert.notEqual(pred.bias, 'BEARISH');
  assert.notEqual(pred.tradeStatus, 'TAKE_TRADE_SHORT');
  assert.equal(pred.tradeStatus, 'AUCTION_REJECTED');
  assert.match(pred.badge, /DIVERGENCE/i);
});

test('preMarketCatalysts: regulatory search/inquiry with green tape (MUTHOOT pattern) avoids short as BEAR_TRAP_AVOID', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'MUTHOOTFIN',
    title: 'Intimation under Regulation 30 - Search operations conducted by GST Department under Section 67',
    materiality: 'RISK',
    ts: Date.now()
  }, {
    price: 1850,
    volume: 600000,
    movePct: 0.85,
    move1mPct: 0.15
  });

  assert.equal(pred.takeTrade, false, 'Green order flow on regulatory notice must avoid shorting');
  assert.equal(pred.tradeStatus, 'BEAR_TRAP_AVOID');
  assert.match(pred.badge, /TAPE ABSORBING/i);
});

test('preMarketCatalysts: earnings conference call transcript (SHARDACROP pattern) is rejected as ROUTINE_DISCLOSURE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'SHARDACROP',
    title: 'Transcript for conference call for Q2 FY 2026-27 financial results',
    materiality: 'ROUTINE',
    ts: Date.now()
  }, {
    price: 685.50,
    volume: 350000,
    movePct: 3.07,
    move1mPct: 0.05
  });

  assert.equal(pred.takeTrade, false, 'Earnings conference call transcript must NEVER trigger short call or Syrma fade');
  assert.equal(pred.bias, 'NEUTRAL');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.match(pred.badge, /TRANSCRIPT/i);
  assert.match(pred.actionBtnLabel, /Routine/i);
});

test('preMarketCatalysts: SEBI SAST Reg 29 share disclosure (AEROFLEX pattern) is rejected as ROUTINE_DISCLOSURE', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'AEROFLEX',
    title: 'The Exchange has received the disclosure under Reg 29(1) of SEBI (Substantial Acquisition of Shares and Takeovers) Regulations, 2011',
    materiality: 'CORPORATE_ACTION',
    ts: Date.now()
  }, {
    price: 538.35,
    volume: 1800000,
    movePct: 9.37,
    move1mPct: 0.00
  });

  assert.equal(pred.takeTrade, false, 'SEBI SAST Reg 29 disclosure must NEVER trigger short call (5M EXHAUSTION)');
  assert.equal(pred.bias, 'NEUTRAL');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.match(pred.badge, /SAST/i);
  assert.match(pred.actionBtnLabel, /Routine/i);
});

test('preMarketCatalysts: positive catalyst already pumped +2.5% (ALREADY_MOVED) avoids BUY and NEVER triggers short', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'RUNNERSYM',
    title: 'Secures Mega Solar Contract worth INR 1200 Cr',
    materiality: 'ORDER',
    ts: Date.now()
  }, {
    price: 450,
    volume: 800000,
    movePct: 2.80,
    move1mPct: 0.02,
    range5mPct: 2.60
  });

  assert.equal(pred.takeTrade, false, 'Already moved stock must NOT trigger trade');
  assert.notEqual(pred.bias, 'BEARISH', 'Positive news runner must NEVER be shorted when momentum pauses');
  assert.notEqual(pred.tradeStatus, 'TAKE_TRADE_SHORT');
  assert.equal(pred.tradeStatus, 'ALREADY_MOVED');
  assert.match(pred.badge, /ALREADY MOVED/i);
});

test('preMarketCatalysts: evaluatePreMarketAuction blocks LIVE SHORT on intraday newspaper clipping (VIDYAWIRES pattern)', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'VIDYAWIRES',
    title: 'Newspapers Publication of Extract of Un-Audited Financial Results of the Company for the quarter and half year ended... 30th September 2026',
    materiality: 'RESULTS',
    ts: Date.now()
  }, {
    price: 79.51,
    volume: 50000,
    movePct: 0.00,
    move1mPct: 0.00
  });

  const auc = pmc.evaluatePreMarketAuction(Object.assign({
    symbol: 'VIDYAWIRES',
    title: 'Newspapers Publication of Extract of Un-Audited Financial Results of the Company for the quarter and half year ended... 30th September 2026',
    materiality: 'RESULTS',
    ts: Date.now(),
    filingTime: '11:15 IST'
  }, pred), {
    price: 79.51,
    volume: 50000,
    movePct: 0.00
  });

  assert.equal(auc.takeTrade, false, 'Newspaper publication must NEVER trigger an actionable trade in auction evaluator');
  assert.equal(auc.status, 'ROUTINE_WATCH');
  assert.match(auc.label, /NEWSPAPER/i);
  assert.match(auc.actionBtnLabel, /Routine/i);
  assert.equal(/Sell/i.test(auc.actionBtnLabel), false, 'Auction actionBtnLabel must not contain Sell');
});

test('preMarketCatalysts: evaluatePreMarketAuction blocks LIVE SHORT on scheduled board meeting notice (PANJON pattern)', () => {
  const pred = pmc.predictCatalyst({
    symbol: 'PANJON',
    title: 'Panjon Ltdhas informed BSE that the meeting of the Board of Directors of the Company is scheduled on 13/11/2026 ,inter alia, to consider and approve 1) The Un-audited Financial Results',
    materiality: 'BOARD',
    ts: Date.now()
  }, {
    price: 3501.50,
    volume: 250000,
    movePct: -0.01,
    move1mPct: -0.20
  });

  const auc = pmc.evaluatePreMarketAuction(Object.assign({
    symbol: 'PANJON',
    title: 'Panjon Ltdhas informed BSE that the meeting of the Board of Directors of the Company is scheduled on 13/11/2026 ,inter alia, to consider and approve 1) The Un-audited Financial Results',
    materiality: 'BOARD',
    ts: Date.now(),
    filingTime: '13:31 IST'
  }, pred), {
    price: 3501.50,
    volume: 250000,
    movePct: -0.01
  });

  assert.equal(auc.takeTrade, false, 'Scheduled board meeting notice must NEVER trigger an actionable short trade');
  assert.equal(auc.status, 'ROUTINE_WATCH');
  assert.match(auc.label, /BOARD MEETING/i);
  assert.match(auc.actionBtnLabel, /Routine/i);
  assert.equal(/Sell/i.test(auc.actionBtnLabel), false, 'Auction actionBtnLabel must not contain Sell');
});

test('cleanSubject: newspaper extract preserves newspaper label in title (POWERGRID pattern)', () => {
  const { cleanSubject } = require('../news/cleanSubject');
  const cleaned = cleanSubject(
    'Power Grid Corporation of India Ltd — Newspaper Publication of Unaudited Financial Results for quarter and half year ended 30.09.2026.',
    'Newspaper Publication of Unaudited Financial Results for quarter and half year ended 30.09.2026.',
    'POWERGRID',
    'RESULTS'
  );
  assert.match(cleaned, /Newspaper Publication/i, 'Headline must clearly show Newspaper Publication so user is not deceived');
});

test('preMarketCatalysts: RTA / corporate office address change with negative price action (BPCL pattern) is rejected as ROUTINE_DISCLOSURE', () => {
  const c = {
    symbol: 'BPCL',
    title: 'Change in Corporate Office Address of Registrar and Share Transfer Agent',
    description: 'Bharat Petroleum Corporation Limited has informed the Exchange regarding change in Corporate Office Address of Registrar and Share Transfer Agent',
    materiality: 'OTHER',
    ts: Date.now()
  };
  const pred = pmc.predictCatalyst(c, {
    price: 284.25,
    volume: 2500000,
    movePct: -1.71,
    move1mPct: -0.10
  });
  assert.equal(pred.takeTrade, false, 'Routine address change must never trigger a trade');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.equal(pred.prediction, 'NEUTRAL / ROUTINE');

  const auc = pmc.evaluatePreMarketAuction(Object.assign({}, c, pred), {
    price: 284.25,
    volume: 2500000,
    movePct: -1.71
  });
  assert.equal(auc.takeTrade, false);
  assert.equal(auc.status, 'ROUTINE_WATCH');
  assert.match(auc.actionBtnLabel, /Routine/i);
  assert.equal(/Sell/i.test(auc.actionBtnLabel), false);
});

test('preMarketCatalysts: newspaper clipping even with RESULTS materiality (VIDYAWIRES pattern) is strictly ROUTINE and never sells or buys', () => {
  const c = {
    symbol: 'VIDYAWIRES',
    title: 'Newspapers Publication of Extract of Un-Audited Financial Results of the Company for the quarter and half year ended 30th September 2026',
    description: 'Newspapers Publication of Extract of Un-Audited Financial Results of the Company for the quarter and half year ended 30th September 2026',
    materiality: 'RESULTS', // Exchange feed tagged as RESULTS
    ts: Date.now() - 4 * 60000
  };
  const pred = pmc.predictCatalyst(c, {
    price: 79.51,
    volume: 50000,
    movePct: -0.50, // Down from morning open
    postNewsMovePct: 0.00,
    move1mPct: 0.00,
    move5mPct: 0.00
  });

  assert.equal(pred.takeTrade, false, 'Newspaper publication must never trigger trade');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.match(pred.prediction, /ROUTINE/i);
  assert.notEqual(pred.prediction, 'SELL / FADE');

  const auc = pmc.evaluatePreMarketAuction(Object.assign({}, c, pred), {
    price: 79.51,
    volume: 50000,
    movePct: -0.50
  });
  assert.equal(auc.takeTrade, false);
  assert.equal(auc.status, 'ROUTINE_WATCH');
  assert.match(auc.actionBtnLabel, /Routine/i);
  assert.equal(/Sell|Buy/i.test(auc.actionBtnLabel), false);
});

test('preMarketCatalysts: post-news results surge (POWERGRID pattern) is recognized as TAKE_TRADE_BUY, not routine', () => {
  const c = {
    symbol: 'POWERGRID',
    title: 'Q2 FY27 Unaudited Financial Results',
    description: 'Q2 FY27 Unaudited Financial Results',
    materiality: 'RESULTS',
    ts: Date.now() - 60000
  };
  const pred = pmc.predictCatalyst(c, {
    price: 260.0,
    open: 251.4,
    volume: 1500000,
    movePct: 3.42,
    postNewsMovePct: 2.10, // Stock surged post-filing!
    move1mPct: 0.25,
    move5mPct: 0.60
  });

  assert.equal(pred.takeTrade, true, 'Surging results tape must trigger takeTrade');
  assert.equal(pred.tradeStatus, 'TAKE_TRADE_BUY');
  assert.equal(pred.prediction, 'BUY / GO UP');
  assert.match(pred.actionBtnLabel, /Buy/i);

  const auc = pmc.evaluatePreMarketAuction(Object.assign({}, c, pred), {
    price: 260.0,
    volume: 1500000,
    movePct: 3.42
  });
  assert.equal(auc.takeTrade, true);
  assert.equal(auc.status, 'LIVE_MOMENTUM_BUY');
  assert.match(auc.actionBtnLabel, /Buy/i);
  assert.equal(auc.actionBtnLabel.includes('Routine'), false);
});

test('preMarketCatalysts: monitoring agency report with negative price action (MANIKA pattern) is rejected as ROUTINE_DISCLOSURE', () => {
  const c = {
    symbol: 'MANIKA',
    title: 'Monitoring agency Report for the quarter ended September 30, 2026',
    description: 'Monitoring agency Report for the quarter ended September 30, 2026',
    materiality: 'OTHER',
    ts: Date.now()
  };
  const pred = pmc.predictCatalyst(c, {
    price: 45.0,
    volume: 50000,
    movePct: -2.1,
    move1mPct: -0.05
  });
  assert.equal(pred.takeTrade, false, 'Monitoring agency report must never trigger a trade');
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.equal(pred.prediction, 'NEUTRAL / ROUTINE');

  const auc = pmc.evaluatePreMarketAuction(Object.assign({}, c, pred), {
    price: 45.0,
    volume: 50000,
    movePct: -2.1
  });
  assert.equal(auc.takeTrade, false);
  assert.equal(auc.status, 'ROUTINE_WATCH');
  assert.match(auc.actionBtnLabel, /Routine/i);
  assert.equal(/Sell/i.test(auc.actionBtnLabel), false);
});

test('cleanSubject: cleans Panjon BSE board meeting disclosure properly', () => {
  const { cleanSubject } = require('../news/cleanSubject');
  const raw = 'Panjon Ltdhas informed BSE that the meeting of the Board of Directors of the Company is scheduled on 05/11/2026 ,inter alia, to consider and approve 1) un-audited financial results for quarter ended 30th September 2026';
  const cleaned = cleanSubject(raw, 'PANJON');
  assert.equal(cleaned, 'Board Meeting on 05/11/2026 to Consider Q2 FY27 Unaudited Results');
});

test('preMarketCatalysts: blowout earnings with unreacted tape at 4m age (HONASA pattern) triggers LIVE BUY, not low momentum or routine', () => {
  const c = {
    symbol: 'HONASA',
    title: 'HONASA CONSUMER CLOCKS APPROX 36% REVENUE GROWTH IN Q2FY27, ITS HIGHEST SINCE LISTING, EBITDA NEARLY DOUBLES TO INR 93 CRORE',
    materiality: 'RESULTS',
    ts: Date.now() - 4 * 60000
  };
  const pred = pmc.predictCatalyst(c, {
    price: 447.35,
    open: 449.8,
    changePct: -0.5,
    movePct: -0.5,
    postNewsMovePct: 0.0,
    move1mPct: 0.0,
    move5mPct: 0.0,
    volume: 250000
  });

  assert.equal(pred.takeTrade, true, 'Beat earnings at 0.00% post-news move must trigger takeTrade');
  assert.equal(pred.tradeStatus, 'TAKE_TRADE');
  assert.equal(pred.bias, 'BULLISH');
  assert.match(pred.badge, /LIVE BUY/i);
  assert.match(pred.actionBtnLabel, /Buy/i);
});

test('preMarketCatalysts: Q2 results with morning runup but flat post-news tape (WANBURY pattern) observes tape and never triggers already dumped', () => {
  const c = {
    symbol: 'WANBURY',
    title: 'Q2 FY27 Financial Results (Press Release)',
    materiality: 'RESULTS',
    ts: Date.now() - 4 * 60000
  };
  const pred = pmc.predictCatalyst(c, {
    price: 188.48,
    open: 183.7,
    changePct: 2.6,
    movePct: 2.6,
    postNewsMovePct: 0.0,
    move1mPct: 0.0,
    move5mPct: 0.0,
    volume: 150000,
    isMarketHours: true
  });

  assert.equal(pred.takeTrade, false, 'Unconfirmed results without thrust must await tape');
  assert.equal(pred.tradeStatus, 'OBSERVING_POST_NEWS_TAPE');
  assert.notEqual(pred.tradeStatus, 'ALREADY_MOVED', 'General day drift must not brand fresh filing as ALREADY_MOVED');
  assert.match(pred.actionBtnLabel, /Tape Watch/i);
});

test('preMarketCatalysts & cleanSubject: newspaper advertisement (BHARTIARTL pattern) is classified as routine newspaper', () => {
  const { cleanSubject } = require('../news/cleanSubject');
  const raw = 'Publication of Newspaper Advertisements w.r.t Audited Financial Results for the second quarter (Q2) and six months ended September 30, 2026';
  const cleaned = cleanSubject(raw, raw, 'BHARTIARTL', 'RESULTS');
  assert.equal(cleaned, 'Newspaper Publication of Financial Results (Reg. 47)');

  const pred = pmc.predictCatalyst({
    symbol: 'BHARTIARTL',
    title: cleaned,
    materiality: 'RESULTS',
    ts: Date.now() - 5 * 60000
  }, {
    price: 1972.10,
    open: 1972.10,
    volume: 500000,
    movePct: 0.0,
    postNewsMovePct: 0.0,
    move1mPct: 0.0,
    move5mPct: 0.0
  });

  assert.equal(pred.takeTrade, false);
  assert.equal(pred.tradeStatus, 'ROUTINE_DISCLOSURE');
  assert.equal(pred.actionBtnLabel, 'Routine (Newspaper)');
});

test('preMarketCatalysts: overnight dividend and Q2 results (ONGC pattern) is active for opening window and never stale', () => {
  const istNow = new Date(Date.now() + 330 * 60000);
  // Simulate filing yesterday at 17:32 IST (post-market close)
  const yesterday1732 = Date.UTC(istNow.getUTCFullYear(), istNow.getUTCMonth(), istNow.getUTCDate() - 1, 12, 2, 0); // 17:32 IST
  
  const c = {
    symbol: 'ONGC',
    title: 'Oil & Natural Gas Corporation Limited has informed the Exchange that Board of Directors at its meeting held on November 05, 2026, declared Interim Dividend of Rs. 8 per equity share.',
    description: 'Interim Dividend of Rs. 8 per equity share',
    materiality: 'CAPITAL',
    kind: 'Dividend',
    ts: yesterday1732,
    filingTime: '17:32 IST'
  };

  // 1. Evaluated at market open with moderate +0.5% opening tick: must be active BUY / Pre-Move Runway
  const predOpen = pmc.predictCatalyst(c, {
    price: 260.0,
    open: 259.0,
    volume: 1500000,
    movePct: 0.50,
    move1mPct: 0.05,
    move5mPct: 0.10,
    range5mPct: 0.15,
    isOpeningWindow: true
  });

  assert.notEqual(predOpen.tradeStatus, 'STALE_YESTERDAY', 'Overnight filing must NOT be marked STALE_YESTERDAY before 09:30');
  assert.notEqual(predOpen.tradeStatus, 'DO_NOT_TRADE_LOW_MOMENTUM', 'Overnight dividend must NOT be blocked as low momentum');
  assert.equal(predOpen.takeTrade, true, 'Unpriced dividend must be actionable takeTrade');
  assert.equal(predOpen.bias, 'BULLISH');

  // 2. Evaluated after +3.6% expansion: must transition to ALREADY_MOVED and NEVER trigger short
  const predSurge = pmc.predictCatalyst(c, {
    price: 268.0,
    open: 259.0,
    volume: 8500000,
    movePct: 3.60,
    move1mPct: 0.10,
    move5mPct: 2.20,
    range5mPct: 2.50,
    isOpeningWindow: true
  });

  assert.equal(predSurge.takeTrade, false, 'Surged stock must not be chased');
  assert.equal(predSurge.tradeStatus, 'ALREADY_MOVED');
  assert.equal(predSurge.bias, 'NEUTRAL');
  assert.match(predSurge.badge, /ALREADY MOVED/i);
});






