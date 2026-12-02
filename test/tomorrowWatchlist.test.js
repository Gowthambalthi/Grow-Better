'use strict';

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const wlModule = require('../news/tomorrowWatchlist');
const flashNews = require('../news/flashNews');
const filingExclusion = require('../news/filingExclusion');

test('tomorrowWatchlist: grade() gates on leanVerified and relabels unvalidated setups', () => {
  // A-Tier Catalyst: RESULTS or ORDER beat with high confidence (>=80)
  // Because leanVerified.summary().tradeable === false (PF 0.89 < 1.20 floor),
  // grade is labeled WATCH_LONG_UNVALIDATED (never A_BUY) with tradeable: false
  const longTierA = wlModule.grade('RESULTS', 'BULLISH', 85);
  assert.equal(longTierA.grade, 'WATCH_LONG_UNVALIDATED');
  assert.equal(longTierA.legacyGrade, 'A_BUY');
  assert.equal(longTierA.catalystTier, 'A');
  assert.equal(longTierA.tradeable, false);
  assert.ok(longTierA.setupHints.includes('Wait for Dip to VWAP (Anti-Chase)'));
  assert.ok(longTierA.tacticalRule.includes('UNVALIDATED CATALYST'));
  assert.ok(longTierA.tacticalRule.includes('PF 0.89'));

  const longTierAOrder = wlModule.grade('ORDER', 'BULLISH', 82);
  assert.equal(longTierAOrder.grade, 'WATCH_LONG_UNVALIDATED');
  assert.equal(longTierAOrder.catalystTier, 'A');

  // Secondary catalysts (CAPITAL, MANAGEMENT, CORPORATE_ACTION) get Tier B (WATCH_MODERATE_LONG)
  const longTierBCapital = wlModule.grade('CAPITAL', 'BULLISH', 90);
  assert.equal(longTierBCapital.grade, 'WATCH_MODERATE_LONG');
  assert.equal(longTierBCapital.catalystTier, 'B');
  assert.equal(longTierBCapital.tradeable, false);

  const longTierBMgmt = wlModule.grade('MANAGEMENT', 'BULLISH', 75);
  assert.equal(longTierBMgmt.grade, 'WATCH_MODERATE_LONG');
  assert.equal(longTierBMgmt.catalystTier, 'B');

  // Severe risk or results miss with high confidence (>=80) -> WATCH_SHORT_UNVALIDATED
  const shortTierARisk = wlModule.grade('RISK', 'BEARISH', 85);
  assert.equal(shortTierARisk.grade, 'WATCH_SHORT_UNVALIDATED');
  assert.equal(shortTierARisk.legacyGrade, 'A_SELL');
  assert.equal(shortTierARisk.catalystTier, 'A');
  assert.equal(shortTierARisk.tradeable, false);
  assert.ok(shortTierARisk.setupHints.includes('GS15 OR15 Breakdown'));

  const shortTierAResults = wlModule.grade('RESULTS', 'BEARISH', 80);
  assert.equal(shortTierAResults.grade, 'WATCH_SHORT_UNVALIDATED');

  // Moderate bearish catalyst -> WATCH_MODERATE_SHORT
  const shortTierB = wlModule.grade('MANAGEMENT', 'BEARISH', 70);
  assert.equal(shortTierB.grade, 'WATCH_MODERATE_SHORT');
  assert.equal(shortTierB.catalystTier, 'B');

  // Low confidence or neutral -> C_WATCH
  const cWatch = wlModule.grade('ORDER', 'BULLISH', 55);
  assert.equal(cWatch.grade, 'C_WATCH');
  assert.equal(cWatch.catalystTier, 'C');
  assert.equal(cWatch.tradeable, false);
  assert.ok(cWatch.setupHints.includes('Wait for Price Confirmation at 09:30'));
});

test('tomorrowWatchlist: getNextTradingSession rolls weekends and exchange holidays', () => {
  // 1. Friday 2026-10-23 rolls to Monday 2026-10-26 (weekend roll)
  assert.equal(wlModule.getNextTradingSession('2026-10-23'), '2026-10-26');

  // 2. Monday 2026-10-26 rolls to Tuesday 2026-10-27 (standard weekday)
  assert.equal(wlModule.getNextTradingSession('2026-10-26'), '2026-10-27');

  // 3. Thursday 2026-10-01 rolls past Friday 2026-10-02 (Mahatma Gandhi Jayanti, CMTR71775) + weekend to Monday 2026-10-05
  assert.equal(wlModule.getNextTradingSession('2026-10-01'), '2026-10-05');

  // 4. Monday 2026-10-19 rolls past Tuesday 2026-10-20 (Dussehra, CMTR71775) to Wednesday 2026-10-21
  assert.equal(wlModule.getNextTradingSession('2026-10-19'), '2026-10-21');
});

test('tomorrowWatchlist: resolveSourceDate boundary tests (00:30, 08:30, 15:29, 15:30, holidays, weekends)', () => {
  // Explicit override is always honored
  assert.equal(wlModule.resolveSourceDate('2026-10-20'), '2026-10-20');

  // Boundary 1: 00:30 IST on Tuesday Oct 27 (19:00 UTC Oct 26) -> rolls back to Monday close Oct 26
  const t0030 = new Date('2026-10-26T19:00:00Z');
  assert.equal(wlModule.resolveSourceDate(null, t0030), '2026-10-26');

  // Boundary 2: 08:30 IST on Tuesday Oct 27 (03:00 UTC Oct 27) -> rolls back to Monday close Oct 26
  const t0830 = new Date('2026-10-27T03:00:00Z');
  assert.equal(wlModule.resolveSourceDate(null, t0830), '2026-10-26');

  // Boundary 3: 15:29 IST on Tuesday Oct 27 (09:59 UTC Oct 27) -> 1 min before cutoff, rolls back to Monday Oct 26
  const t1529 = new Date('2026-10-27T09:59:00Z');
  assert.equal(wlModule.resolveSourceDate(null, t1529), '2026-10-26');

  // Boundary 4: 15:30 IST on Tuesday Oct 27 (10:00 UTC Oct 27) -> exact close cutoff, switches to today Tuesday Oct 27
  const t1530 = new Date('2026-10-27T10:00:00Z');
  assert.equal(wlModule.resolveSourceDate(null, t1530), '2026-10-27');

  // Boundary 5: Holiday Friday Oct 2 at 16:00 IST (10:30 UTC) -> market shut, rolls back to Thursday Oct 1 close
  const tHoliday = new Date('2026-10-02T10:30:00Z');
  assert.equal(wlModule.resolveSourceDate(null, tHoliday), '2026-10-01');

  // Boundary 6: Weekend Saturday Oct 24 at 12:00 IST (06:30 UTC) -> rolls back to Friday Oct 23 close
  const tWeekend = new Date('2026-10-24T06:30:00Z');
  assert.equal(wlModule.resolveSourceDate(null, tWeekend), '2026-10-23');
});

test('tomorrowWatchlist: generate() enforces strictly bounded overnight window (15:30 to 09:15)', () => {
  const wl = wlModule.generate('2026-10-23');
  assert.equal(wl.sourceDate, '2026-10-23');
  assert.equal(wl.date, '2026-10-26'); // Friday close -> Monday session

  // Window bounds check:
  // Lower bound: 2026-10-23 15:30 IST (= 10:00 UTC)
  assert.equal(wl.window.fromIST, '2026-10-23 15:30');
  assert.equal(wl.window.fromMs, Date.UTC(2026, 9, 23, 10, 0, 0));

  // Upper bound: 2026-10-26 09:15 IST (= 03:45 UTC)
  assert.equal(wl.window.toIST, '2026-10-26 09:15');
  assert.equal(wl.window.toMs, Date.UTC(2026, 9, 26, 3, 45, 0));

  assert.ok(wl.window.toMs > wl.window.fromMs);

  for (const s of wl.stocks) {
    assert.ok(s.symbol);
    assert.ok(['WATCH_LONG_UNVALIDATED', 'WATCH_SHORT_UNVALIDATED', 'WATCH_MODERATE_LONG', 'WATCH_MODERATE_SHORT', 'C_WATCH'].includes(s.grade));
    assert.equal(s.tradeable, false);
    assert.equal(s.statisticallyValidated, false);
    assert.ok(s.empiricalCaveat.includes('0.89'));
    // Rigorously enforce that no filing leaks in outside the window
    assert.ok(s.ts >= wl.window.fromMs, `Filing ${s.symbol} ts ${s.ts} is before windowStartMs ${wl.window.fromMs}`);
    assert.ok(s.ts <= wl.window.toMs, `Filing ${s.symbol} ts ${s.ts} is after windowEndMs ${wl.window.toMs}`);
  }
});

test('tomorrowWatchlist: getSymbolGrade enforces fail-closed pricing, stale session protection, and exact gap boundaries', () => {
  const testWl = {
    date: '2026-10-30',
    sourceDate: '2026-10-29',
    window: { fromIST: '2026-10-29 15:30', toIST: '2026-10-30 09:15' },
    count: 1,
    stocks: [
      {
        symbol: 'TESTLONG',
        grade: 'WATCH_LONG_UNVALIDATED',
        legacyGrade: 'A_BUY',
        catalystTier: 'A',
        tradeable: false,
        bias: 'BULLISH',
        materiality: 'RESULTS',
        confidence: 85,
        setupHints: ['Wait for Dip to VWAP (Anti-Chase)'],
        tacticalRule: 'UNVALIDATED CATALYST: Bare news entries have PF 0.89.'
      }
    ]
  };

  const originalContent = fs.existsSync(wlModule.OUT_FILE) ? fs.readFileSync(wlModule.OUT_FILE, 'utf8') : null;
  try {
    fs.writeFileSync(wlModule.OUT_FILE, JSON.stringify(testWl, null, 2), 'utf8');

    // 1. Stale Session: OMITS grade completely so caller cannot act on stale data
    const staleCheck = wlModule.getSymbolGrade('TESTLONG', { expectedDate: '2029-01-01' });
    assert.ok(staleCheck);
    assert.equal(staleCheck.stale, true);
    assert.equal(staleCheck.grade, undefined); // Grade deliberately omitted
    assert.equal(staleCheck.tradeable, false);

    // 2. Stale Session with throwOnStale: throws Error
    assert.throws(() => {
      wlModule.getSymbolGrade('TESTLONG', { expectedDate: '2029-01-01', throwOnStale: true });
    }, /Stale watchlist data/);

    // 3. FAIL-CLOSED: Caller omits openPrice at 09:30 -> fails closed to REFUSE_BUY (no bypass)
    const missingPrice = wlModule.getSymbolGrade('TESTLONG', { ignoreDateCheck: true });
    assert.equal(missingPrice.grade, 'REFUSE_BUY');
    assert.equal(missingPrice.tradeable, false);
    assert.equal(missingPrice.excluded, true);
    assert.equal(missingPrice.exclusionCode, 'MISSING_OPEN_PRICE');
    assert.ok(missingPrice.tacticalRule.includes('FAIL-CLOSED'));

    // 4. FAIL-CLOSED: Caller omits openPrice with throwOnMissingPrice -> throws Error
    assert.throws(() => {
      wlModule.getSymbolGrade('TESTLONG', { ignoreDateCheck: true, throwOnMissingPrice: true });
    }, /Missing openPrice\/prevClose/);

    // 5. Deep gap-down (-3.5% gap down <= -3.0%) -> triggers NEWS_GAPDOWN_DEEP -> REFUSE_BUY
    const gap35 = wlModule.getSymbolGrade('TESTLONG', {
      ignoreDateCheck: true,
      openPrice: 96.5,
      prevClose: 100.0
    });
    assert.equal(gap35.grade, 'REFUSE_BUY');
    assert.equal(gap35.tradeable, false);
    assert.equal(gap35.excluded, true);
    assert.equal(gap35.exclusionCode, 'NEWS_GAPDOWN_DEEP');
    assert.ok(gap35.tacticalRule.includes('-1.29%'));

    // 6. EXACT BOUNDARY: Exactly -3.000% gap down -> triggers NEWS_GAPDOWN_DEEP (gapPct <= -3.0) -> REFUSE_BUY
    const gap30 = wlModule.getSymbolGrade('TESTLONG', {
      ignoreDateCheck: true,
      openPrice: 97.0,
      prevClose: 100.0
    });
    assert.equal(gap30.grade, 'REFUSE_BUY');
    assert.equal(gap30.exclusionCode, 'NEWS_GAPDOWN_DEEP');

    // 7. EXACT BOUNDARY: -2.990% gap down -> triggers NEWS_GAPDOWN_MODERATE (-3.0 < gapPct <= -1.0) -> REFUSE_BUY
    const gap299 = wlModule.getSymbolGrade('TESTLONG', {
      ignoreDateCheck: true,
      openPrice: 97.01,
      prevClose: 100.0
    });
    assert.equal(gap299.grade, 'REFUSE_BUY');
    assert.equal(gap299.exclusionCode, 'NEWS_GAPDOWN_MODERATE');

    // 8. Safe shallow dip: -0.5% (above -1.0% threshold) -> NOT excluded by gap-down filter
    const safeDip = wlModule.getSymbolGrade('TESTLONG', {
      ignoreDateCheck: true,
      openPrice: 99.5,
      prevClose: 100.0
    });
    assert.equal(safeDip.grade, 'WATCH_LONG_UNVALIDATED');
    assert.equal(safeDip.excluded, undefined);
    assert.equal(safeDip.tradeable, false); // Gated because leanVerified.tradeable is false

    // 9. Gap-up: +0.5% -> NOT excluded by gap-down filter
    const gapUp = wlModule.getSymbolGrade('TESTLONG', {
      ignoreDateCheck: true,
      openPrice: 100.5,
      prevClose: 100.0
    });
    assert.equal(gapUp.grade, 'WATCH_LONG_UNVALIDATED');
    assert.equal(gapUp.excluded, undefined);
    assert.equal(gapUp.gapPct, 0.5);

  } finally {
    if (originalContent) {
      fs.writeFileSync(wlModule.OUT_FILE, originalContent, 'utf8');
    }
  }
});

test('tomorrowWatchlist: compound deduplication enforces precedence (Risk Veto > Recency > Base Bias)', () => {
  const origReadAll = flashNews.readAll;
  const mockDate = '2026-10-21';
  const ts1540 = Date.UTC(2026, 9, 21, 10, 10, 0); // 15:40 IST
  const ts1700 = Date.UTC(2026, 9, 21, 11, 30, 0); // 17:00 IST

  // Case A: Earlier ORDER at 15:40, later RISK at 17:00
  // Recency + Risk: latest filing is RISK -> evaluates to WATCH_SHORT_UNVALIDATED
  flashNews.readAll = () => [
    {
      symbol: 'STOCK_A',
      title: 'Company bags major contract order worth Rs 500 Cr',
      materiality: 'ORDER',
      ts: ts1540
    },
    {
      symbol: 'STOCK_A',
      title: 'SEBI issues penalty notice and regulatory investigation order',
      materiality: 'RISK',
      ts: ts1700
    },
    // Case B: Earlier RISK at 15:40, later ORDER at 17:00
    // Risk Veto Rule: latest filing is ORDER (bullish), but concurrent RISK in window VETOES bullish lean to C_WATCH
    {
      symbol: 'STOCK_B',
      title: 'SEBI issues penalty notice and regulatory investigation order',
      materiality: 'RISK',
      ts: ts1540
    },
    {
      symbol: 'STOCK_B',
      title: 'Company bags major contract order worth Rs 500 Cr',
      materiality: 'ORDER',
      ts: ts1700
    }
  ];

  try {
    const wl = wlModule.generate(mockDate);

    // Verify Case A: Latest filing (RISK) wins over earlier ORDER
    const stockA = wl.stocks.find(s => s.symbol === 'STOCK_A');
    assert.ok(stockA);
    assert.equal(stockA.filingsInWindow, 2);
    assert.equal(stockA.hasConcurrentRisk, true);
    assert.equal(stockA.grade, 'WATCH_SHORT_UNVALIDATED');
    assert.notEqual(stockA.grade, 'WATCH_LONG_UNVALIDATED');

    // Verify Case B: Later ORDER vetoed by earlier RISK in same window -> neutralized to C_WATCH
    const stockB = wl.stocks.find(s => s.symbol === 'STOCK_B');
    assert.ok(stockB);
    assert.equal(stockB.filingsInWindow, 2);
    assert.equal(stockB.hasConcurrentRisk, true);
    assert.equal(stockB.grade, 'C_WATCH'); // Risk Veto neutralizes bias
    assert.equal(stockB.bias, 'NEUTRAL');
    assert.notEqual(stockB.grade, 'WATCH_LONG_UNVALIDATED');
  } finally {
    flashNews.readAll = origReadAll;
  }
});
