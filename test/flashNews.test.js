'use strict';

/**
 * THE FLASH LANE'S CONTRACT — the four things that must not drift:
 *
 *   * the exchange's IST stamp is parsed EXACTLY, never through Date.parse (which
 *     would read "21-Oct-2026 13:27:25" as machine-local time and shift every
 *     filing by the laptop's offset);
 *   * a ROUTINE subject outranks its own free text — an analyst-call intimation
 *     that mentions "financial results" is still a routine notice, and a
 *     regulatory *certificate* is not a RISK because it names SEBI;
 *   * a row with no ticker or no parsable time is dropped rather than stored with
 *     a fabricated one;
 *   * latency statistics exclude backlog — rows already on the exchange when
 *     polling began were seen late because nobody was watching, and counting them
 *     would report the age of a backlog as dispatch lag.
 *
 * Everything here is offline: the parser, the classifier and the store are pure.
 * fetchNse() is the only network call and is never invoked by these tests.
 */

const test = require('node:test');
const assert = require('node:assert/strict');

const flash = require('../common/news/flashNews');

test('the IST stamp is read as IST, not as machine-local time', () => {
  // 2026-10-21 13:27:25 IST == 07:57:25 UTC.
  const ts = flash.parseIstStamp('21-Oct-2026 13:27:25');
  assert.equal(new Date(ts).toISOString(), '2026-10-21T07:57:25.000Z');
  // Independently: the epoch for that wall clock in IST.
  assert.equal(ts, Date.UTC(2026, 9, 21, 7, 57, 25));
});

test('a stamp that is not the exchange format is refused, not guessed', () => {
  for (const bad of ['', null, undefined, '2026-10-21 13:27:25', '21-10-2026 13:27:25', '21-Xyz-2026 13:27:25', '21-Oct-2026']) {
    assert.equal(flash.parseIstStamp(bad), null, `expected null for ${JSON.stringify(bad)}`);
  }
});

test('a routine SUBJECT outranks free text that mentions results', () => {
  // Measured false positive from the first live poll: the analyst meet's blurb
  // says "...to discuss the unaudited financial results", which used to stamp it
  // RESULTS and put a routine notice on the "can move a stock" list.
  assert.equal(
    flash.materiality(
      'Analysts/Institutional Investor Meet/Con. Call Updates The Company will discuss the unaudited financial results for Q2',
      'Analysts/Institutional Investor Meet/Con. Call Updates',
    ),
    'ROUTINE',
  );
  assert.equal(
    flash.materiality('Intimation of Investor Presentation', 'Investor Presentation'),
    'ROUTINE',
  );
});

test('naming the regulator is not a risk; its actions are', () => {
  // The exact row that led the live panel as RISK: routine paperwork.
  assert.equal(
    flash.materiality(
      'PTC Industries Limited has informed the Exchange about Certificate under SEBI (Depositories and Participants) Regulations, 2018',
      'Certificate under SEBI (Depositories and Participants) Regulations, 2018',
    ),
    'ROUTINE',
  );
  assert.equal(flash.materiality('SEBI imposed a penalty of Rs 25 lakh', 'Regulatory Action'), 'RISK');
  assert.equal(flash.materiality('Show cause notice received from the Exchange', 'General Updates'), 'RISK');
  assert.equal(flash.materiality('Company admitted to insolvency proceedings', 'General Updates'), 'RISK');
});

test('a generic subject lets the text decide', () => {
  assert.equal(
    flash.materiality('The Board approved the unaudited financial results for the quarter', 'Press Release'),
    'RESULTS',
  );
  assert.equal(
    flash.materiality('Company has bagged an order worth Rs 1,200 crore from NTPC', 'Press Release'),
    'ORDER',
  );
  // A GENERIC subject is not a routine verdict — "General Updates" carries no
  // information, so with no signal in the text the honest answer is OTHER, not
  // ROUTINE. Calling it ROUTINE is how a show-cause notice would get hidden.
  assert.equal(flash.materiality('Updates', 'General Updates'), 'OTHER');
  assert.equal(flash.materiality('', 'General Updates'), 'OTHER');
  // ...but a generic subject with risk language in the text IS a risk event.
  assert.equal(flash.materiality('Show cause notice received from the Exchange', 'General Updates'), 'RISK');
});

test('normalise keeps the exchange stamp, the ticker, and the measured lag', () => {
  const row = {
    symbol: 'abc',
    sm_name: 'ABC Limited',
    desc: 'Outcome of Board Meeting',
    attchmntText: 'The Board approved the unaudited financial results and declared a dividend.',
    attchmntFile: 'https://nsearchives.nseindia.com/corporate/x.pdf',
    an_dt: '21-Oct-2026 13:27:25',
    seq_id: '999',
  };
  const seenAt = flash.parseIstStamp('21-Oct-2026 13:27:31');
  const it = flash.normalise(row, seenAt);

  assert.equal(it.symbol, 'ABC', 'the ticker is uppercased');
  assert.equal(it.source, 'NSE');
  assert.equal(it.lane, 'flash');
  assert.equal(it.ts, flash.parseIstStamp('21-Oct-2026 13:27:25'));
  assert.equal(it.firstSeenAt, seenAt);
  assert.equal(it.lagMs, 6000, 'lag is the exchange stamp → first sight, measured');
  assert.deepEqual(it.symbols, ['ABC'], 'tagging is exact, not inferred from text');
  assert.equal(it.materiality, 'RESULTS');
  assert.equal(it.category, 'results');
});

test('a row with no ticker or no parsable time is dropped', () => {
  const ok = { symbol: 'X', an_dt: '21-Oct-2026 10:00:00', seq_id: '1' };
  assert.ok(flash.normalise(ok, Date.now()));
  assert.equal(flash.normalise({ ...ok, symbol: '' }, Date.now()), null);
  assert.equal(flash.normalise({ ...ok, an_dt: 'yesterday' }, Date.now()), null);
});

test('latency never counts backlog as dispatch lag', () => {
  // A backlog row: filed long before this process ever asked.
  const armed = flash.parseIstStamp('21-Oct-2026 13:00:00');
  const backlog = {
    ts: flash.parseIstStamp('21-Oct-2026 09:00:00'),
    firstSeenAt: armed,
    lagMs: 4 * 3600 * 1000,
  };
  // A steady-state row: filed after polling began.
  const steady = {
    ts: flash.parseIstStamp('21-Oct-2026 13:00:00'),
    firstSeenAt: flash.parseIstStamp('21-Oct-2026 13:00:20'),
    lagMs: 20000,
  };
  const s = flash.latencyStats([backlog, steady, { ...backlog, lagMs: null }]);

  // Only the steady row is in the distribution; the 4-hour backlog is reported
  // as excluded rather than averaged in.
  assert.equal(s.n, 1);
  assert.equal(s.medianSec, 20);
  assert.ok(s.backlogN >= 1, 'the backlog row is counted as excluded');
  assert.ok(s.basis.includes('after polling began'));
});

test('a cold start says so instead of reporting a flattering number', () => {
  const s = flash.latencyStats([]);
  assert.equal(s.n, 0);
  assert.ok(typeof s.note === 'string' && s.note.length > 0);
  assert.equal(s.medianSec, undefined, 'no fabricated median when nothing is measured');
});
