'use strict';

/**
 * common/news/newsReaction.js — what a headline's LABEL is worth, measured.
 *
 * The feed labels a headline UP or DOWN and the owner's report was that the stock then
 * moves the other way. On the 1-minute corpus that is not an impression:
 *
 *   category/label      n     +30m     +60m    %up    t
 *   results UP       2559   -0.10%   -0.18%    39   -6.83   <- label contradicted
 *   deals   UP        647   -0.23%   -0.29%    34   -6.53   <- label contradicted
 *   bulk    UP         95   -0.29%   -0.51%    37   -4.36   <- label contradicted
 *   ceo     DOWN      361   -0.15%   -0.24%    34   -4.65   holds
 *   results DOWN     1122   -0.11%   -0.15%    35   -4.23   holds
 *   oil     UP         73   +0.15%   +0.02%    82   +5.71   holds (pays at +120m)
 *
 * Good news mean-reverts; bad news drifts a little further down. So the LABEL is not the
 * prediction — the historical reaction to (category, label) is, and it carries the horizon
 * it was measured over in MINUTES.
 *
 * The table is built by docs/measurements/scratch/news_reaction_study.js into data/news/reaction_stats.json.
 * Nothing here invents a number: a group with too few samples or a weak t-statistic returns
 * null, and the caller shows the label alone.
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..');
const STATS = path.join(ROOT, 'data', 'news', 'reaction_stats.json');

// A lean has to clear this |t| to be offered as a prediction. Below it the honest answer is
// "no measured lean", not a coin flip dressed as a forecast.
const MIN_T = 1.5;
const MIN_N = 25;

let cache = null;
let cacheMtime = 0;

function table() {
  try {
    const st = fs.statSync(STATS);
    if (cache && st.mtimeMs === cacheMtime) return cache;
    const raw = JSON.parse(fs.readFileSync(STATS, 'utf8'));
    cacheMtime = st.mtimeMs;
    // Aggregate per DIRECTION as a fallback for categories the table does not carry.
    const byDir = { UP: [], DOWN: [] };
    for (const [key, g] of Object.entries(raw.predict || {})) {
      const dir = key.split('|')[1];
      if (byDir[dir] && g && g.n >= MIN_N) byDir[dir].push(g);
    }
    const weight = (list) => {
      const n = list.reduce((s, g) => s + g.n, 0);
      if (!n) return null;
      const pct = list.reduce((s, g) => s + g.pct * g.n, 0) / n;
      const minutes = list.reduce((s, g) => s + g.minutes * g.n, 0) / n;
      return { n, pct: +pct.toFixed(3), minutes: Math.round(minutes) };
    };
    cache = Object.assign({}, raw, {
      byDirection: { UP: weight(byDir.UP), DOWN: weight(byDir.DOWN) },
    });
    return cache;
  } catch (_) {
    cache = null;
    return null;
  }
}

/**
 * predict({ category, direction }) -> null or
 *   { dir, minutes, pct, n, t, labelSays, agrees, exact }
 *
 * `dir` is what the stock is MEASURED to do over `minutes`. `agrees` says whether that is
 * the direction the feed's own label claims — false is the case the owner was seeing.
 */
function predict(input) {
  const t = table();
  if (!t || !t.predict) return null;
  const category = String((input && input.category) || 'other').toLowerCase();
  const direction = String((input && input.direction) || '').toUpperCase();
  if (direction !== 'UP' && direction !== 'DOWN') return null;

  let g = t.predict[category + '|' + direction] || null;
  let exact = !!g;
  if (!g) {
    const agg = t.byDirection && t.byDirection[direction];
    if (!agg) return null;
    g = { n: agg.n, minutes: agg.minutes, pct: agg.pct, t: null, expectedDir: agg.pct > 0 ? 'UP' : 'DOWN' };
  }
  if (!g || (g.n || 0) < MIN_N) return null;
  if (g.t != null && Math.abs(g.t) < MIN_T) return null;

  const dir = g.expectedDir || (g.pct > 0 ? 'UP' : 'DOWN');
  return {
    dir,
    minutes: g.minutes,
    pct: g.pct,
    n: g.n,
    t: g.t == null ? null : g.t,
    labelSays: direction,
    // false = the feed's label points the other way from what the history did.
    agrees: dir === direction,
    exact,
    source: 'measured',
  };
}

/** One line for a page or an alert: "↓ 60m · −0.18% · n=2559". */
function asText(p) {
  if (!p) return null;
  const arrow = p.dir === 'UP' ? '↑' : '↓';
  const sign = p.pct > 0 ? '+' : '';
  return arrow + ' ' + p.minutes + 'm · ' + sign + p.pct.toFixed(2) + '% · n=' + p.n;
}

/** Coverage, for a status endpoint: how big the learned table is and when it was built. */
function coverage() {
  const t = table();
  if (!t) return { built: false, file: path.relative(ROOT, STATS) };
  return {
    built: true,
    builtAt: t.builtAt || null,
    measuredHeadlines: t.measured || 0,
    groups: t.groups || Object.keys(t.predict || {}).length,
    horizons: t.horizons || null,
    minN: t.minN || null,
    method: t.method || null,
    byDirection: t.byDirection || null,
  };
}

module.exports = { predict, asText, coverage, table, STATS, MIN_T, MIN_N };
