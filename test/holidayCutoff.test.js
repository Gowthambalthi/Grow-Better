'use strict';

/**
 * HOLIDAY-AWARE CUTOFF — "calculate holidays": after a holiday Monday the last
 * real close is FRIDAY 15:30, because Monday had no session and Monday-morning
 * news never moved anything. Both walks (NSE 15:30 IST, US 16:00 ET) skip
 * exchange holidays exactly like weekends, from the curated calendar in
 * common/market/tradingHolidays.json (official NSE/NYSE circulars).
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const { lastMarketClose, lastUsClose, isHoliday } = require('../common/market/sessionTiming');

test('the calendar itself carries the days that matter', () => {
  assert.ok(isHoliday('2026-10-20', 'india'), 'Dussehra Tuesday is an NSE holiday');
  assert.ok(isHoliday('2026-12-25', 'india') && isHoliday('2026-12-25', 'usa'), 'Christmas both sides');
  assert.ok(isHoliday('2026-07-03', 'usa'), 'Jul 4 2026 is a Saturday — NYSE observes Friday');
  assert.ok(!isHoliday('2026-10-19', 'india'), 'Monday 2026-10-19 WAS a trading day');
});

test('NSE close walk skips holidays like weekends', () => {
  const cases = [
    // Dussehra Tuesday evening — the last close is Monday's, not Tuesday's
    ['2026-10-20T16:30:00Z', '2026-10-19', '2026-10-19 15:30 IST'],
    // Wednesday pre-open after the holiday Tuesday — still Monday's close
    ['2026-10-20T21:30:00Z', '2026-10-19', '2026-10-19 15:30 IST'],
    // Christmas-week chain: Mon Dec 28 → Fri 25 holiday → Sat/Sun → Thu 24
    ['2026-12-28T03:30:00Z', '2026-12-24', '2026-12-24 15:30 IST'],
    // Year boundary: Sat Jan 2 2027 → Fri Jan 1 holiday → Thu Dec 31 2026
    ['2027-01-02T06:30:00Z', '2026-12-31', '2026-12-31 15:30 IST'],
    // ordinary week, no holiday: regression guard
    ['2026-10-13T03:30:00Z', '2026-10-12', '2026-10-12 15:30 IST'],
  ];
  for (const [iso, wantDate, wantLabel] of cases) {
    const c = lastMarketClose(new Date(iso));
    assert.equal(c.date, wantDate, iso);
    assert.equal(c.label, wantLabel, iso);
  }
});

test('US close walk skips NYSE holidays', () => {
  // Thanksgiving Thursday pre-close → Wednesday's close
  const thu = lastUsClose(new Date('2026-11-26T20:00:00Z')); // 15:00 EST Thu
  assert.equal(thu.instant, Date.UTC(2026, 10, 25, 21), 'Wed 16:00 EST');
  assert.equal(thu.label, '2026-11-26 02:30 IST');
  // Friday Jul 3 2026 (Jul 4 observed) after its close → Thursday Jul 2
  const jul = lastUsClose(new Date('2026-07-03T21:00:00Z')); // 17:00 EDT Fri
  assert.equal(jul.instant, Date.UTC(2026, 6, 2, 20), 'Thu 16:00 EDT');
  assert.equal(jul.label, '2026-07-03 01:30 IST');
});
