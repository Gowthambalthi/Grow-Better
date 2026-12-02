'use strict';

/**
 * common/news/leanVerified.js — THE BOARD'S OWN SCORECARD.
 *
 * docs/NEWS-ACCURACY-2026-10-20.md quotes CLASS hit rates measured on the
 * learning window (≤ 2026-05-29). The panel printed those beside per-stock rows,
 * which reads as "this row is right 59% of the time". It is not: that number
 * describes a class of headlines on their news-day session, not the row a
 * reader acts on the next morning.
 *
 * This module reads the walk-forward replay (docs/measurements/scratch/lean_walkforward.js) — the
 * production `computeSignals` re-run every session from 2026-06-01 with only
 * the data that existed that morning, every lean scored against the session's
 * realized open/stop/close — and hands ONE summary to every reader, so the page
 * and any digest can never quote different accuracies for the same board.
 *
 * Its second job is the thing a losing scorecard must be allowed to do: take a
 * feature away. The ML ⭐ was measured WORSE than the base rate out of sample
 * (36.4% profitable vs 40.3%), and the entry gate that survives both halves is
 * "do not chase an open that is already ≥0.3% in the lean's direction" — that
 * threshold comes from the measurement, not from taste.
 */

const fs = require('fs');
const path = require('path');

const FILE = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news', 'lean_walkforward.json');

// Until the replay has been run there is no measurement, and the honest answer
// is to say so rather than print the learning-window numbers as if they were
// this board's record.
const NO_MEASUREMENT = {
  available: false,
  note: 'no walk-forward replay on disk — run node docs/measurements/scratch/lean_walkforward.js',
  entryGatePct: null,
  mkVerdict: 'The board has not been replayed against realized sessions yet; the hit rates beside each row are learning-window class rates, not this board\'s accuracy.',
};

let _cache = { mtime: 0, data: null };

function read() {
  try {
    const st = fs.statSync(FILE);
    if (st.mtimeMs !== _cache.mtime) {
      _cache = { mtime: st.mtimeMs, data: JSON.parse(fs.readFileSync(FILE, 'utf8')) };
    }
    return _cache.data;
  } catch (e) {
    return null;
  }
}

const pick = (s) => (s ? {
  n: s.n, hit: s.hit, meanNet: s.meanNet, pf: s.pf, right: s.right, stopRate: s.stopRate,
} : null);

const pct = (x, d) => (x == null ? '—' : (x * 100).toFixed(d == null ? 1 : d) + '%');
const signed = (x) => (x == null ? '—' : (x >= 0 ? '+' : '') + x.toFixed(3) + '%');
const pf = (x) => (x == null ? '—' : (isFinite(x) ? x.toFixed(2) : '∞'));

/**
 * The summary the panel, the digest and the tests read.
 * Everything quoted in `verdict` is computed from the artifact — no number is
 * typed into a sentence by hand.
 */
function summary() {
  const d = read();
  if (!d || !d.overall || !d.overall.n) return Object.assign({}, NO_MEASUREMENT);

  const overall = pick(d.overall);
  const onBoard = pick(d.onBoard);
  const check = pick(d.check);
  const mlHigh = d.byMl ? pick(d.byMl.high) : null;
  const control = d.control || {};
  const ctrlBest = Object.entries(control)
    .filter(([, s]) => s && s.n >= 500)
    .sort((a, b) => (b[1].meanNet || 0) - (a[1].meanNet || 0))[0];

  const gate = d.entryGap && d.entryGap.chaseSkipPct != null ? d.entryGap.chaseSkipPct : null;
  const buckets = ((d.entryGap && d.entryGap.buckets) || []).map((b) => ({
    label: b.label, n: b.all.n, hit: b.all.hit, meanNet: b.all.meanNet, pf: b.all.pf,
    selectMean: b.select ? b.select.meanNet : null,
    checkMean: b.check ? b.check.meanNet : null,
  }));

  const sessions = (d.perDay || []).length;
  const window = d.window || {};
  const verdict =
    'This board, replayed on its own output (' + sessions + ' sessions, ' +
    String(window.from || '?') + ' → ' + String(window.to || '?') + ', n=' +
    Number(overall.n).toLocaleString() + '): ' + pct(overall.hit) + ' profitable, ' +
    signed(overall.meanNet) + '/trade, PF ' + pf(overall.pf) + '. ' +
    'Entering only on rows the panel shows is the same story (' + pct(onBoard.hit) + ', ' +
    signed(onBoard.meanNet) + ', PF ' + pf(onBoard.pf) + '), and the later half alone is ' +
    pct(check ? check.hit : null) + '. ' +
    'The class hit rates in the table are learning-window event-day rates — they are not this.';

  const mlVerdict = mlHigh && overall
    ? 'The ML ⭐ was measured WORSE than the base rate (' + pct(mlHigh.hit) + ' profitable on n=' +
      Number(mlHigh.n).toLocaleString() + ' versus ' + pct(overall.hit) + ' for every lean), so it no longer earns a star.'
    : null;

  const gateVerdict = gate == null ? null
    : 'Entry gate from the same replay: an open already ≥ ' + gate +
      '% in the lean\'s direction lost money in both halves — the board marks those CHASE.';

  const controlVerdict = ctrlBest
    ? 'Control, no news at all: fading the same opening gaps across the whole universe earned ' +
      signed(ctrlBest[1].meanNet) + '/trade (PF ' + pf(ctrlBest[1].pf) + ', n=' +
      Number(ctrlBest[1].n).toLocaleString() + ' on ' + ctrlBest[0] + ') — the news tag does not beat the gap.'
    : null;

  return {
    available: true,
    generatedAt: d.generatedAt,
    window: { from: window.from || null, to: window.to || null, split: window.split || null },
    sessions,
    rule: d.rule || null,
    overall, onBoard, check,
    select: pick(d.select),
    ml: { high: mlHigh, low: d.byMl ? pick(d.byMl.low) : null },
    control: Object.fromEntries(Object.entries(control).map(([k, v]) => [k, pick(v)])),
    entryGatePct: gate,
    entryGap: buckets,
    verdict, mlVerdict, gateVerdict, controlVerdict,
    // THE ONE THING A LOSING BOARD SHOULD DO: stop recommending. The leans stay
    // on the page — a described tag is still information — but every row is
    // labelled with what the board's own record says about taking it.
    tradeable: !!(overall.pf >= 1.2 && overall.n >= 100),
  };
}

module.exports = { FILE, read, summary, pct, signed, pf };
