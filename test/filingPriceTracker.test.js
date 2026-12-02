'use strict';

const test = require('node:test');
const assert = require('node:assert');
const filingPriceTracker = require('../common/news/filingPriceTracker');

test('filingPriceTracker: records baseline price and computes accurate post-news reaction percentage', (t) => {
  const ts = Date.now() - 300000; // 5 minutes ago
  const sym = 'TEST_TICKER_' + Math.random().toString(36).substring(7);

  // 1. Initial price recorded at filing
  const base = filingPriceTracker.recordAndGetFilingPrice(sym, ts, 100.0, 95.0);
  assert.strictEqual(base, 100.0, 'Base price at filing should be 100.0');

  // 2. Querying again with new live LTP should preserve baseline price
  const basePreserved = filingPriceTracker.recordAndGetFilingPrice(sym, ts, 105.0, 95.0);
  assert.strictEqual(basePreserved, 100.0, 'Base price should remain unchanged at 100.0');

  // 3. Positive move: stock rallies to 104.50 -> +4.50%
  const moveUp = filingPriceTracker.computePostNewsMove(sym, ts, 104.50, 95.0);
  assert.strictEqual(moveUp, 4.50, 'Post-news rally should calculate +4.50%');

  // 4. Negative move: stock dumps to 97.20 -> -2.80%
  const moveDown = filingPriceTracker.computePostNewsMove(sym, ts, 97.20, 95.0);
  assert.strictEqual(moveDown, -2.80, 'Post-news dump should calculate -2.80%');

  // 5. Zero move: stock at base price 100.0 -> 0.00%
  const moveZero = filingPriceTracker.computePostNewsMove(sym, ts, 100.0, 95.0);
  assert.strictEqual(moveZero, 0.00, 'Post-news zero move should calculate 0.00%');
});

test('filingPriceTracker: handles overnight filings by anchoring to market open', (t) => {
  // 08:04 AM IST timestamp
  const d = new Date();
  d.setUTCHours(2, 34, 0, 0); // 08:04 AM IST
  const overnightTs = d.getTime();
  const sym = 'TEST_OVERNIGHT_' + Math.random().toString(36).substring(7);

  // When market opened at 200.00 and stock now trades at 205.00
  const base = filingPriceTracker.recordAndGetFilingPrice(sym, overnightTs, 205.0, 200.0, 195.0);
  assert.strictEqual(base, 200.0, 'Overnight filing should anchor baseline to 09:15 market open price 200.0');

  const move = filingPriceTracker.computePostNewsMove(sym, overnightTs, 205.0, 200.0, 195.0);
  assert.strictEqual(move, 2.50, 'Post-news session move should be +2.50% from market open');
});
