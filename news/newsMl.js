'use strict';

/**
 * news/newsMl.js — LIVE SCORER for the persisted news-lean model.
 *
 * data/news/ml_model.json holds the gradient-boosted tree model trained on
 * 3,319 historical corporate events across a 23-feature vector.
 *
 * CRITICAL EMPIRICAL LIMITATIONS & OUT-OF-DISTRIBUTION WARNINGS:
 * 1. Constant Zero Features: In production, mkt5 and mktVol20 are set to 0
 *    because index-level factors are not queried on the real-time path.
 * 2. Pre-Open Neutral Gap: gapMove is one of the tree's strongest features.
 *    Before 09:15 open, realized gap does not exist, so gapMove is evaluated as 0.
 *    Pre-open scores are strictly OUT-OF-DISTRIBUTION approximations.
 * 3. Out-of-Sample Performance Degradation & Historical Reconciliation:
 *    An initial exploratory holdout study in docs/NEWS-ML-ACCURACY-2026-10-20.md on a small
 *    pre-May 2026 window reported apparent filter performance (hit 58%, PF 1.58 on n=69;
 *    hit 71.4%, PF 1.95 on n=35). However, when submitted to true out-of-sample walk-forward
 *    replication across 88 sessions (data/news/lean_walkforward.json, June-October 2026, n=3,787),
 *    performance completely collapsed:
 *    - Base lean hit rate: 40.3% (PF 0.89, n=19,241)
 *    - ML high-conviction hit rate: 36.4% (PF 0.79, n=3,787)
 *    The n=35 holdout result was a small-sample overfit that failed to replicate.
 *    Consequently, ML scores do not confer an execution edge and must never override
 *    risk exclusions or gate-down rules.
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..');
const MODEL_FILE = path.join(ROOT, 'data', 'news', 'ml_model.json');
const BARS_DIR = path.join(ROOT, 'data', 'news', '_bars');
const HISTORY_FILE = path.join(ROOT, 'data', 'news', 'class_history.json');
// The daily-bars cache was built for the study's symbols; a mid-cap lean
// (GALLANTT, WAAREERTL, …) has no file and would silently score as null. The
// full 1-minute corpus is the fallback: the bar is aggregated once, cached on
// disk AND in-process, so a request path pays it at most once per symbol.
const CORPUS_FULL = path.join(ROOT, 'data', 'ohlcv_1m_full');

let _model = null, _modelLoaded = false;
function loadModel() {
  if (_modelLoaded) return _model;
  _modelLoaded = true;
  try { _model = JSON.parse(fs.readFileSync(MODEL_FILE, 'utf8')); } catch (e) { _model = null; }
  return _model;
}

let _history = null, _historyLoaded = false;
function loadHistory() {
  if (_historyLoaded) return _history;
  _historyLoaded = true;
  try { _history = JSON.parse(fs.readFileSync(HISTORY_FILE, 'utf8')); } catch (e) { _history = null; }
  return _history;
}

/** The class's history card ({n, mean, median, upOver1, ...}) or null. */
function classHistory(classKey) {
  const h = loadHistory();
  return (h && h.classes && h.classes[classKey]) || null;
}

function buildDaily(candles) {
  const dates = [], o = [], h = [], l = [], c = [], v = [];
  let cur = null;
  for (const row of candles) {
    const day = String(row[0]).slice(0, 10);
    const open = Number(row[1]), high = Number(row[2]), low = Number(row[3]);
    const close = Number(row[4]), vol = Number(row[5]) || 0;
    if (!(close > 0)) continue;
    if (day !== cur) {
      cur = day;
      dates.push(day); o.push(open); h.push(high); l.push(low); c.push(close); v.push(vol);
    } else {
      const k = dates.length - 1;
      h[k] = Math.max(h[k], high); l[k] = Math.min(l[k], low); c[k] = close; v[k] += vol;
    }
  }
  return { dates, o, h, l, c, v };
}

const _barsCache = new Map();
function barsFor(symbol) {
  if (_barsCache.has(symbol)) return _barsCache.get(symbol);
  let b = null;
  try { b = JSON.parse(fs.readFileSync(path.join(BARS_DIR, symbol + '.json'), 'utf8')); } catch (e) { /* no file */ }
  if (!b) {
    try {
      const raw = JSON.parse(fs.readFileSync(path.join(CORPUS_FULL, symbol + '.json'), 'utf8'));
      const d = buildDaily(raw.candles || []);
      d.symbol = symbol;
      // 8 sessions is the FLOOR (ret5 needs 6); below that the features cannot
      // be computed at all. An earlier 25-bar guard silently dropped newly
      // listed mid-caps like GALLANTT (~15 sessions), which is exactly where
      // the leans live — between 8 and 21 sessions the volatility factors use
      // the available window and the score says so.
      if (d.dates.length >= 8) {
        b = d;
        try { fs.writeFileSync(path.join(BARS_DIR, symbol + '.json'), JSON.stringify(d), 'utf8'); } catch (e) { /* read-only cache is fine */ }
      }
    } catch (e) { /* no corpus file either */ }
  }
  _barsCache.set(symbol, b);
  return b;
}

const mean = (xs) => (xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : 0);
const stdev = (xs) => {
  if (xs.length < 2) return 0;
  const m = mean(xs);
  return Math.sqrt(xs.reduce((s, x) => s + (x - m) * (x - m), 0) / (xs.length - 1));
};

function evalTree(node, x) {
  if (node.leaf !== undefined) return node.leaf;
  return x[node.j] <= node.t ? evalTree(node.l, x) : evalTree(node.r, x);
}

/**
 * @param {Object} lean  one row from computeSignals().stocks (symbol, lean,
 *                       category, title, date, classN, ...)
 * @param {Object} opts  { gapMove: number|null — the real entry gap if known,
 *                        asOf: 'YYYY-MM-DD' — score as if that were the last
 *                        session (walk-forward replays must not read the bars
 *                        of the session they are predicting) }
 * @returns {Object|null} { p, threshold, highConviction, gapMoveUsed, note }
 */
function scoreLean(lean, opts) {
  const model = loadModel();
  if (!model) return null;
  const b = barsFor(lean.symbol);
  // 8 sessions is the feature floor (ret5 needs 6 + 2); see barsFor.
  if (!b || !b.dates || b.dates.length < 8) return null;

  // The last session in the cache is the news session for a fresh lean. With
  // `asOf`, it is the last session ON OR BEFORE that date instead — the same
  // features the scorer would have built on that morning, so a historical
  // replay cannot quietly read the bar it is trying to predict.
  let last = b.dates.length - 1;
  if (opts && opts.asOf) {
    last = -1;
    for (let i = b.dates.length - 1; i >= 0; i--) {
      if (b.dates[i] <= opts.asOf) { last = i; break; }
    }
    if (last < 7) return null;
  }
  const li = last;
  const cs = classHistory(lean.category + '_' + lean.lean) || { posRate: 0.5, mean: 0 };
  const c2c = [];
  for (let j = Math.max(1, li - 19); j < li; j++) c2c.push(b.c[j] / b.c[j - 1] - 1);
  const vol = [];
  for (let j = Math.max(1, li - 20); j < li; j++) vol.push(b.v[j]);
  const avgVol = mean(vol);
  const magMatch = /(\d+(?:\.\d+)?)\s*%/.exec(lean.title || '');
  const gapMove = (opts && opts.gapMove != null && isFinite(opts.gapMove)) ? opts.gapMove : 0;

  const x = {
    classHit: cs.posRate != null ? cs.posRate : 0.5,
    classMean: cs.mean || 0,
    gapMove,
    newsMove: b.c[li - 1] > 0 ? (b.c[li] / b.c[li - 1] - 1) : 0,
    volRatio: Math.min(avgVol > 0 ? b.v[li] / avgVol : 1, 8),
    ret5: b.c[li - 5] > 0 ? (b.c[li - 1] / b.c[li - 5] - 1) : 0,
    vol20: stdev(c2c),
    mkt5: 0, mktVol20: 0,   // market factors are unavailable cheaply here; the
                            // model's gain table shows they carry <9% each, and
                            // the neutral value (0 after standardisation) is the
                            // honest "no information" answer.
    mag: (magMatch ? Math.max(-50, Math.min(50, Number(magMatch[1]))) : 0) / 50,
    nSyms: (lean.headlines ? lean.headlines.length : 1) / 3,
    len: String(lean.title || '').length / 120,
    dow: new Date(lean.date + 'T00:00:00Z').getUTCDay() / 6,
  };
  const catId = lean.category;
  for (const n of model.names) {
    if (n.startsWith('cat:')) x[n] = n === 'cat:' + catId ? 1 : 0;
  }
  x.dirUP = lean.lean === 'UP' ? 1 : 0;

  const z = model.names.map((n) => (x[n] - model.stdMu[n]) / (model.stdSd[n] || 1));
  let s = 0;
  for (const t of model.trees) s += model.lr * evalTree(t, z);
  const p = 1 / (1 + Math.exp(-s));
  const lastBar = b.dates[li];
  const refDate = (opts && opts.asOf) ? opts.asOf : lean.date;
  const staleDays = refDate ? Math.round((Date.parse(refDate) - Date.parse(lastBar)) / 86400000) : 0;
  const notes = [];
  if (!(opts && opts.gapMove != null)) notes.push('gapMove=0 (pre-open; rescore after the open for the real gap)');
  if (staleDays > 3) notes.push('daily bars end ' + lastBar + ' — score uses the latest available session');
  if (li < 20) notes.push('thin history (' + (li + 1) + ' sessions) — volatility factors use the available window');
  return {
    p,
    threshold: model.threshold,
    highConviction: p >= model.threshold,
    gapMoveUsed: gapMove,
    isOutOfDistribution: !(opts && opts.gapMove != null),
    marketFactorsImputed: true,
    statisticallyValidated: false,
    note: notes.length ? notes.join('; ') : null,
  };
}

module.exports = { scoreLean, classHistory, loadModel };
