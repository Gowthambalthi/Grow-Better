'use strict';

/**
 * THE US CLOSE → INDIA TODAY RECAP — "night US market closes, so we take the
 * information from it."
 *
 *   * lastUsClose() finds the boundary: NYSE/Nasdaq regular close 16:00 ET =
 *     01:30 IST on EDT (Mar→Nov) and 02:30 IST on EST, walking back over the
 *     US weekend to Friday's close;
 *   * the digest counts the headlines that arrived during tonight's US
 *     session (09:30–16:00 ET) and maps gate-passing themes through the SAME
 *     measured Global→India bridge the board and morning digest quote;
 *   * the 6-hour freshness guard makes the 03:15 IST schedule safe: weekends
 *     send nothing instead of a stale "US close".
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const { lastUsClose } = require('../common/market/sessionTiming');
const { formatUsSessionDigest, sendUsCloseDigest } = require('../common/scheduler/cronJobs');

test('lastUsClose handles EDT, EST and the US weekend', () => {
  // [instant (UTC), expected {instantUtc, label}]
  const cases = [
    // Mon 2026-10-19 23:00 IST = 13:30 EDT Mon → before 16:00 → Friday close
    ['2026-10-19T17:30:00Z', Date.UTC(2026, 9, 16, 20), '2026-10-17 01:30 IST'],
    // Tue 2026-10-20 03:00 IST = 17:30 EDT Mon → Monday's close, 01:30 IST
    ['2026-10-19T21:30:00Z', Date.UTC(2026, 9, 19, 20), '2026-10-20 01:30 IST'],
    // Thu 2026-12-10 03:00 IST = 16:30 EST Wed → EST close lands 02:30 IST
    ['2026-12-09T21:30:00Z', Date.UTC(2026, 11, 9, 21), '2026-12-10 02:30 IST'],
    // Sat 2026-10-24 03:00 IST = 17:30 EDT Fri → Friday's close
    ['2026-10-23T21:30:00Z', Date.UTC(2026, 9, 23, 20), '2026-10-24 01:30 IST'],
    // Sat midday IST = 02:30 EDT Sat → still Friday
    ['2026-10-24T06:30:00Z', Date.UTC(2026, 9, 23, 20), '2026-10-24 01:30 IST'],
  ];
  for (const [iso, wantInstant, wantLabel] of cases) {
    const c = lastUsClose(new Date(iso));
    assert.equal(c.instant, wantInstant, iso + ' instant');
    assert.equal(c.label, wantLabel, iso + ' label');
  }
});

test('the recap counts the session, names the headlines, maps the bridge', () => {
  const recap = {
    close: { label: '2026-10-20 01:30 IST' },
    n: 2,
    counts: [{ category: 'ai', direction: 'DOWN', n: 1 }, { category: 'oil', direction: 'UP', n: 1 }],
    headlines: [
      { category: 'ai', direction: 'DOWN', title: 'Nasdaq slides as AI capex fears bite' },
      { category: 'oil', direction: 'UP', title: 'Brent tops $111' },
    ],
  };
  // real repo bridge → ai_DOWN must map to it-services
  const global = {
    available: true,
    themes: [{
      key: 'ai_DOWN', category: 'ai', direction: 'DOWN',
      baskets: [{
        id: 'it-services', members: ['TCS', 'INFY'], nMembers: 2, expectedMove: 'DOWN',
        rightRate: 0.68, n: 56, meanAr: -0.0051, t: -2.68,
      }],
    }],
  };
  const txt = formatUsSessionDigest(recap, global);
  assert.ok(txt.includes('US CLOSE → INDIA TODAY'));
  assert.ok(txt.includes('2026-10-20 01:30 IST'), 'the close time must be stated');
  assert.ok(txt.includes('ai▲' + ' 1') || txt.includes('ai▼ 1'), 'theme counts must be present');
  assert.ok(txt.includes('Nasdaq slides'), 'session headlines must be listed');
  assert.ok(txt.includes('TCS, INFY') && txt.includes('lean DOWN'), 'bridge mapping must be present');

  const none = formatUsSessionDigest(Object.assign({}, recap, { headlines: [] }), { available: true, themes: [] });
  assert.ok(none.includes('backdrop only'), 'no measured move must say so plainly');
});

test('the freshness guard: weekends skip, tonight sends', async () => {
  // Sunday noon IST — the last US close is a day and a half old: skip, no send.
  let sent = [];
  const skipped = await sendUsCloseDigest({
    now: new Date('2026-10-25T06:30:00Z'), // Sun 12:00 IST
    notify: async (text, o) => { sent.push(text); return { success: true }; },
  });
  assert.equal(skipped, null);
  assert.equal(sent.length, 0, 'a stale close must not produce a recap');

  // Wed 03:15 IST — 1.75h after Monday's EDT close: the session is fresh.
  const items = [
    { ts: Date.UTC(2026, 9, 20, 19, 0), date: '2026-10-20', category: 'ai', direction: 'DOWN', title: 'US AI stocks fall after hours' },
    { ts: Date.UTC(2026, 9, 20, 12, 0), date: '2026-10-20', category: 'oil', direction: 'UP', title: 'pre-open, must be excluded', symbols: [] },
  ];
  const text = await sendUsCloseDigest({
    now: new Date('2026-10-20T21:45:00Z'), // Wed 03:15 IST
    store: { readItems: () => items },
    notify: async (t) => { sent.push(t); return { success: true }; },
  });
  assert.ok(text && text.includes('US CLOSE → INDIA TODAY'), 'a fresh close must produce a recap');
  assert.ok(text.includes('2026-10-21 01:30 IST'), 'close labelled in IST');
  assert.ok(text.includes('US AI stocks fall after hours'), 'the in-session headline must appear');
  assert.ok(!text.includes('must be excluded'), 'pre-session news must not');
  assert.ok(text.includes('ai▼ 1'), 'the in-session theme counted once');
});
