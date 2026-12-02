'use strict';

/**
 * test/newsReaction.test.js — the prediction must come from the measured table, and it must
 * be allowed to contradict the feed's own label.
 *
 * Measured on 1-minute candles (docs/measurements/scratch/news_reaction_study.js, 5,494 headlines joined to
 * bars): "results UP" is −0.18% over 60 minutes with 39% of cases up (t = −6.83), while
 * "oil UP" is +0.02% at 60m but +0.43% at 120m with 82% up (t = +5.71). So a predictor that
 * merely echoed the label would be wrong on the largest group in the corpus.
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const STATS = path.join(ROOT, 'data', 'news', 'reaction_stats.json');
const reaction = require('../common/news/newsReaction');

const hasTable = fs.existsSync(STATS);

test('the reaction table exists and carries a horizon in minutes', { skip: !hasTable }, () => {
  const cov = reaction.coverage();
  assert.equal(cov.built, true);
  assert.ok(cov.measuredHeadlines > 100, 'the table is built from measured headlines, not guesses');
  assert.deepEqual(cov.horizons, [15, 30, 60, 120]);
  const t = reaction.table();
  for (const [key, g] of Object.entries(t.predict)) {
    assert.ok(g.minutes > 0, key + ': a prediction without a horizon is not a prediction');
    assert.ok(g.n >= reaction.MIN_N, key + ': thin groups must not be offered');
    assert.ok(Math.abs(g.t) >= reaction.MIN_T, key + ': weak t-statistic must not be offered');
  }
});

test('a label the history contradicts is predicted the other way', { skip: !hasTable }, () => {
  const p = reaction.predict({ category: 'results', direction: 'UP' });
  assert.ok(p, 'results|UP is the largest measured group');
  assert.equal(p.dir, 'DOWN', 'the measured reaction is down, not up');
  assert.equal(p.agrees, false, 'the predictor says the feed label points the wrong way');
  assert.ok(p.minutes >= 15, 'the call carries the horizon it was measured over');
  assert.ok(p.pct < 0);
  assert.ok(p.n > 1000);
});

test('a label the history supports keeps its direction', { skip: !hasTable }, () => {
  const p = reaction.predict({ category: 'results', direction: 'DOWN' });
  assert.ok(p);
  assert.equal(p.dir, 'DOWN');
  assert.equal(p.agrees, true);
});

test('oil UP is a 120-minute call, not a 15-minute one', { skip: !hasTable }, () => {
  const p = reaction.predict({ category: 'oil', direction: 'UP' });
  assert.ok(p);
  assert.equal(p.dir, 'UP');
  assert.equal(p.minutes, 120, 'the measured horizon, not a default');
  assert.ok(p.pct > 0);
});

test('nothing is predicted for an unlabelled or unmeasured headline', { skip: !hasTable }, () => {
  assert.equal(reaction.predict({ category: 'results', direction: 'NEUTRAL' }), null);
  assert.equal(reaction.predict({ category: 'results', direction: '' }), null);
  assert.equal(reaction.predict(null), null);
});

test('asText states direction, horizon and samples in one line', { skip: !hasTable }, () => {
  const p = reaction.predict({ category: 'deals', direction: 'UP' });
  const txt = reaction.asText(p);
  assert.match(txt, /[↓↑] \d+m · [+-]?\d+\.\d{2}% · n=\d+/);
});
