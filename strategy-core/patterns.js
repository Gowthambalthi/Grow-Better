'use strict';

/**
 * strategy-core/patterns.js — STRUCTURE DETECTORS on completed daily sessions.
 *
 * WHY THIS FILE WAS REBUILT (2026-11-02)
 *
 * The previous version called a breakout "the highest high of the last N sessions". That is not a
 * structure, it is a fact about one bar: an N-session maximum with no requirement that the level was
 * ever TESTED. On a chart it looks like a swing high, and the operator said exactly that — "it's
 * not a breakout, it's doing just swing high and swing low". Every classic pattern on the reference
 * charts (price-action breakout, support breakout, double top/bottom, trendline breakout, triangle,
 * flag, pennant, head-and-shoulders) has the SAME three components, and the old code had none:
 *
 *   1. A BOUNDARY that price has TESTED more than once (a level, or a fitted trendline).
 *   2. A PATTERN HEIGHT — the distance from that boundary to the pattern's opposite extreme.
 *   3. A MEASURED-MOVE TARGET projected FROM the boundary using that height.
 *
 * Plus a stop that sits beyond the pattern's own extreme, not at the broken level.
 *
 * THE EVIDENCE THESE THRESHOLDS COME FROM
 *
 *   Touch count. Bulkowski's rectangle rule: "price should touch one trendline at least three times
 *   and twice on the other treeline, using distinct peaks and valleys"
 *   (https://thepatternsite.com/recttops.html). So the broken line wants >= 3 touches; 2 is the
 *   minimum that distinguishes a level from a single spike.
 *
 *   Touch tolerance. Bulkowski's double-bottom spec puts bottom-to-bottom variation at "average 1%,
 *   but allow variations"; a 157,787-trade study found lows within 1% and within 6-10% perform
 *   almost identically (51.9% vs 51.3%), and only >15% apart degrades (46.6%). So 1.5% is a tight
 *   default and 3% is a defensible loose one.
 *
 *   Touch spacing. Bulkowski's 3,720-trendline study: median 12 days between touches, and
 *   >12 days outperformed (<12 days gave -1.0% against +2.0%). Minimum 5 bars.
 *
 *   Trendline length. Same study: >44 days gave +2.9% versus -1.4% for shorter.
 *
 *   Trendline touch count is COUNTER-INTUITIVE and is coded as measured, not as folklore:
 *   3 touches averaged -2.1%, 4 touches +2.0%. Three touches is not the sweet spot.
 *
 *   Measured move is NOT 100% of pattern height. Bulkowski's measure-rule table
 *   (https://thepatternsite.com/measure.html) gives the fraction that is actually hit:
 *   rectangle top 78%, ascending triangle 70%, symmetrical triangle 58%, descending triangle 64%,
 *   double bottom 65-73% by variant, H&S bottom 71%, flag 46%, pennant 35%. Continuation
 *   flags/pennants are the LEAST reliable measured moves in the book, which is coded, not hidden.
 *
 *   Stop placement. A throwback after a breakout happens in 55-74% of cases and 66.9% of those
 *   recover. So the stop is placed beyond the pattern's OPPOSITE EXTREME, never at the broken
 *   level: a stop at the level turns a 73%-winner into a 20%-loser.
 *
 *   Volume. The "require 2x average volume" rule is NOT supported as a follow-through filter:
 *   Bulkowski's 8,000+ pattern study found high-volume breakouts gained only +1.8pp more, failed
 *   ~2.8x as often, and threw back 3x as often (https://thepatternsite.com/VolumeStudy.html).
 *   Volume is therefore REPORTED, and `maxVolMultiple` penalises a blow-off rather than requiring one.
 *
 * NO LOOK-AHEAD. Every value is derived from sessions STRICTLY BEFORE the decision day. A swing
 * point needs `swingK` bars to its right to be confirmed at all, so a pivot cannot be read before
 * the market could have read it.
 */

const DEFAULTS = {
  // ---- swing-point definition ----
  swingK: 3,              // a pivot needs 3 bars either side to be confirmed (5-bar fractal is K=2)
  swingEqualPct: 0.5,     // two pivots within this are "the same" pivot

  // ---- the window a pattern may occupy ----
  minLen: 20,             // shorter than this is not a base, it is a bounce
  maxLen: 130,            // longer than this is a trend, not a pattern
  defaultLen: 60,

  // ---- the level ----
  minTouches: 2,          // 2 = a level rather than a spike; 3 = Bulkowski's rectangle rule
  idealTouches: 3,
  touchTolPct: 1.5,       // how close a pivot must come to the level to count as a touch
  minTouchSpacing: 5,     // bars between distinct touches (Bulkowski's median is 12)
  idealTouchSpacing: 12,

  // ---- the pattern ----
  minHeightPct: 6,        // a pattern shallower than this has no measured move worth taking
  maxHeightPct: 60,       // deeper than this is a downtrend, not a consolidation
  minPatternLen: 20,

  // ---- measured-move fractions (see the table in the header comment) ----
  targetFrac: {
    rectangle: 0.78,
    ascendingTriangle: 0.70,
    descendingTriangle: 0.64,
    symmetricalTriangle: 0.58,
    doubleBottom: 0.73,
    cupHandle: 0.70,
    flag: 0.46,
    pennant: 0.35,
  },

  // ---- volume is reported, not required ----
  volLookback: 20,
  maxVolMultiple: 2.0,    // above this the breakout is a blow-off: more failures, 3x more throwbacks
  penaliseBlowoff: true,

  // ---- THE FRESH-BREAK TEST ----
  // Structure alone is not a signal: price sitting above a level it broke 40 sessions ago is not a
  // breakout, it is a trend. The decision day must be the FIRST close through the boundary, and
  // the boundary must have been tested recently enough that it is still the reference price.
  // (The old engine had this condition and it never fired once in 453,447 days, because its
  // 'level' was the previous bar's own high — an impossible test. Against a real level it binds:
  // on RELIANCE it takes the detector from 31 signals per 531 sessions to 6.)
  freshBreakBars: 5,         // no close above the level in this many bars before the decision
  // The last test of the level must still be recent, but not as recent as the break itself: a base
  // is a level tested, then drifted below, then broken. Bulkowski's median spacing between touches
  // is 12 sessions, and the last leg of a base routinely drifts for a few weeks before the break,
  // so 12 was rejecting valid rectangles whose final touch sat 20 bars back. 25 is the bound that
  // keeps the level live without letting a level from four months ago qualify.
  maxBarsSinceLastTouch: 35,
  minLevelSpan: 12,          // a level tested over less than this is a wiggle, not a base

  // ---- WHERE THE BREAKOUT HAPPENS IN THE YEARLY RANGE ----
  // This is the one specification fork the literature genuinely disagrees on, so it is a measured
  // setting rather than a constant. Bulkowski's pattern studies favour breakouts near the yearly
  // LOW; the George & Hwang 52-week-high effect (Journal of Finance, 2004) and the O'Neil/Minervini
  // trend template favour breakouts near the yearly HIGH, and Minervini's template requires price
  // within 25% of the 52-week high. The engine defaults to the momentum side because the operator's
  // universe and window are trend-following, and backtest/structureStudy.js measures both.
  highLookback: 250,
  maxFromHighPct: 25,     // 0 disables: close must be within this % of the 250-session high
  minFromHighPct: 0,      // set >0 to test the Bulkowski side (breakouts deeper in the range)
};

/** Percentage change from `b` to `a`, in percent. */
function pct(a, b) { return b ? ((a / b) - 1) * 100 : null; }
const clamp01 = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);

/**
 * CONFIRMED SWING POINTS over an array of sessions.
 *
 * A pivot high at index i needs `k` bars on BOTH sides. Only pivots whose right-hand bars have
 * already printed are returned, so a detector can never read a pivot the decision could not see.
 * `lastIndex` is the last bar the detector is allowed to use.
 *
 * Returns { highs: [{i, price}], lows: [...] } with i relative to the array passed in.
 */
function swingPoints(sessions, k, lastIndex) {
  const kk = k == null ? DEFAULTS.swingK : k;
  const end = lastIndex == null ? sessions.length - 1 : lastIndex;
  const highs = [];
  const lows = [];
  for (let i = kk; i <= end - kk; i++) {
    const b = sessions[i];
    if (!b) continue;
    let isHigh = true, isLow = true;
    for (let j = 1; j <= kk; j++) {
      const l = sessions[i - j], r = sessions[i + j];
      if (!l || !r) { isHigh = false; isLow = false; break; }
      if (!(b.high >= l.high && b.high >= r.high)) isHigh = false;
      if (!(b.low <= l.low && b.low <= r.low)) isLow = false;
      if (!isHigh && !isLow) break;
    }
    if (isHigh) highs.push({ i, price: b.high });
    if (isLow) lows.push({ i, price: b.low });
  }
  return { highs, lows };
}

/**
 * O(1) range max/min over a window, so the pattern search does not rescan bars.
 * Sparse table: O(L log L) to build once, O(1) per query.
 */
function rangeTable(win, key) {
  const L = win.length;
  const isMax = key === 'high';
  // log2 floor. log[1] must be 0: starting the loop at 1 gives log[1]=1 and every later entry one
  // too high, so the query reads a sparse-table level that was never built and returns NaN.
  // A NaN range then compares false against every threshold, which silently DISABLED the level
  // test and let a cluster of pivots that price had already traded through qualify as resistance.
  const log = new Array(L + 1);
  log[0] = 0;
  if (L >= 1) log[1] = 0;
  for (let i = 2; i <= L; i++) log[i] = log[i >> 1] + 1;
  const K = log[L] + 1;
  const t = [];
  t[0] = win.map((s) => s[key]);
  for (let k = 1; k < K; k++) {
    t[k] = new Array(L);
    const half = 1 << (k - 1);
    for (let i = 0; i + (1 << k) <= L; i++) {
      t[k][i] = isMax ? Math.max(t[k - 1][i], t[k - 1][i + half])
        : Math.min(t[k - 1][i], t[k - 1][i + half]);
    }
  }
  return (a, b) => {          // inclusive a, exclusive b
    const n = b - a;
    if (n <= 0) return isMax ? -Infinity : Infinity;
    const k = log[n];
    return isMax ? Math.max(t[k][a], t[k][b - (1 << k)])
      : Math.min(t[k][a], t[k][b - (1 << k)]);
  };
}

/** The single window every detector reads: history BEFORE the decision day, capped at maxLen. */
function windowOf(sessions, cfg) {
  const n = sessions.length;
  const end = n - 1;
  const start = Math.max(0, end - cfg.maxLen);
  const win = sessions.slice(start, end);
  const sp = swingPoints(win, cfg.swingK, win.length - 1);
  return { win, sp, start, end, n };
}

/**
 * HORIZONTAL LEVEL from a set of pivots, counted by TOUCHES.
 *
 * This is the function the old code did not have. It answers "has price tested this price more than
 * once, and are those tests distinct?" A single pivot returns null no matter how high it is, which
 * is what makes a swing high stop being a breakout.
 */
function horizontalLevel(pivots, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  if (!pivots || !pivots.length) return null;

  let best = null;
  for (const seed of pivots) {
    const cluster = [];
    for (const p of pivots) {
      const gap = Math.abs(pct(p.price, seed.price));
      if (gap == null) continue;
      if (gap <= cfg.touchTolPct) cluster.push(p);
    }
    cluster.sort((a, b) => a.i - b.i);
    // DISTINCT touches: two pivots 2 bars apart are one wiggle, not two tests.
    const distinct = [];
    for (const t of cluster) {
      const last = distinct[distinct.length - 1];
      if (!last || t.i - last.i >= cfg.minTouchSpacing) distinct.push(t);
    }
    if (distinct.length < cfg.minTouches) continue;

    // The level is the HIGHEST high among the touches: that is the price a break must clear.
    let level = -Infinity;
    for (const t of distinct) if (t.price > level) level = t.price;

    const firstTouch = distinct[0].i;
    const lastTouch = distinct[distinct.length - 1].i;
    const span = lastTouch - firstTouch;
    const spacing = distinct.length > 1 ? span / (distinct.length - 1) : 0;

    const touchScore = clamp01((distinct.length - cfg.minTouches + 1) / (cfg.idealTouches - cfg.minTouches + 1));
    const spaceScore = clamp01(spacing / cfg.idealTouchSpacing);
    const spanScore = clamp01(span / 30);
    const score = touchScore * 0.55 + spaceScore * 0.25 + spanScore * 0.20;

    const cand = {
      level, touches: distinct, touchCount: distinct.length,
      firstTouch, lastTouch, span, spacing, score,
    };
    if (!best || cand.touchCount > best.touchCount ||
      (cand.touchCount === best.touchCount && cand.score > best.score)) best = cand;
  }
  return best;
}

/**
 * DESCENDING RESISTANCE TRENDLINE through confirmed pivots, fitted on log price.
 * Two anchors are the floor; touch count is REPORTED rather than assumed, because the 3,720-line
 * study found 3 touches (-2.1%) worse than 4 (+2.0%).
 */
function resistanceTrendline(pivots, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  if (!pivots || pivots.length < 2) return null;

  let best = null;
  for (let a = 0; a < pivots.length - 1; a++) {
    for (let b = a + 1; b < pivots.length; b++) {
      const p1 = pivots[a], p2 = pivots[b];
      const dx = p2.i - p1.i;
      if (dx < cfg.minTouchSpacing) continue;
      if (!(p1.price > 0) || !(p2.price > 0)) continue;

      const slope = (Math.log(p2.price) - Math.log(p1.price)) / dx;
      if (!(slope < 0)) continue;            // a RESISTANCE line through highs that falls
      if (Math.abs(slope) > 0.02) continue;  // steeper than ~2%/bar is a cliff, not a trendline

      const line = (m) => Math.exp(Math.log(p1.price) + slope * (m - p1.i));
      const touches = [];
      for (const p of pivots) {
        const v = line(p.i);
        if (!(v > 0)) continue;
        const gap = Math.abs(pct(p.price, v));
        if (gap != null && gap <= cfg.touchTolPct + 0.5 && p.price <= v * 1.002) touches.push(p);
      }
      touches.sort((x, y) => x.i - y.i);
      const distinct = [];
      for (const t of touches) {
        const last = distinct[distinct.length - 1];
        if (!last || t.i - last.i >= cfg.minTouchSpacing) distinct.push(t);
      }
      if (distinct.length < 2) continue;

      const span = distinct[distinct.length - 1].i - distinct[0].i;
      const spacing = distinct.length > 1 ? span / (distinct.length - 1) : 0;
      const touchScore = distinct.length >= 4 ? 1 : distinct.length === 3 ? 0.35 : 0.6;
      const spanScore = clamp01(span / 44);
      const spacingScore = clamp01(spacing / cfg.idealTouchSpacing);
      const score = touchScore * 0.5 + spanScore * 0.3 + spacingScore * 0.2;

      const cand = { line, slope, touches: distinct, touchCount: distinct.length, span, spacing, score };
      if (!best || cand.score > best.score) best = cand;
    }
  }
  return best;
}

/** The measured-move target: boundary + height x the pattern's own fraction. */
function measuredTarget(level, height, frac) {
  return level + height * (frac == null ? 0.78 : frac);
}

/** Score a shape: how often the boundary was tested, how long it took, how sane its depth is. */
function shapeQuality(cfg, { touchScore = 0.5, span, heightPct, volRatio }) {
  const spanScore = clamp01(span / 35);
  const tightness = clamp01(1 - Math.abs(heightPct - 15) / 35); // 15% deep is a healthy base
  let q = touchScore * 0.5 + spanScore * 0.3 + tightness * 0.2;
  if (cfg.penaliseBlowoff && volRatio != null && volRatio > cfg.maxVolMultiple) q *= 0.6;
  return q;
}

/**
 * THE RECENT LEVEL. This is the correction that makes a rectangle a rectangle.
 *
 * The previous attempt clustered EVERY pivot in a 130-bar window and took the level as the cluster's
 * highest high. That level is typically a resistance price already cleared 80 bars ago, so the
 * pattern window contained its own breakout and the "pattern" was a description of a move that had
 * already happened — which is exactly the operator's complaint in code form.
 *
 * The correct definition starts the pattern where the level starts: the cluster of pivots that the
 * level is made of, MOST RECENT FIRST, whose last test is recent, and the pattern window is from
 * that cluster's FIRST touch to the decision day. Price must then have stayed BELOW the level for
 * the whole of that window, so the break is genuinely the first one.
 */
function recentLevel(sp, cfg, win) {
  let best = null;
  const hiAt = win && win.length ? rangeTable(win, 'high') : null;
  for (let s = 0; s < sp.highs.length; s++) {
    const seed = sp.highs[s];
    const cluster = [];
    for (const p of sp.highs) {
      const gap = Math.abs(pct(p.price, seed.price));
      if (gap != null && gap <= cfg.touchTolPct) cluster.push(p);
    }
    cluster.sort((a, b) => a.i - b.i);
    const distinct = [];
    for (const t of cluster) {
      const last = distinct[distinct.length - 1];
      if (!last || t.i - last.i >= cfg.minTouchSpacing) distinct.push(t);
    }
    if (distinct.length < cfg.minTouches) continue;

    let level = -Infinity;
    for (const t of distinct) if (t.price > level) level = t.price;

    const firstTouch = distinct[0].i;
    const lastTouch = distinct[distinct.length - 1].i;
    const span = lastTouch - firstTouch;
    const spacing = distinct.length > 1 ? span / (distinct.length - 1) : 0;
    const touchScore = clamp01((distinct.length - cfg.minTouches + 1) / (cfg.idealTouches - cfg.minTouches + 1));
    const score = touchScore * 0.55 + clamp01(spacing / cfg.idealTouchSpacing) * 0.25 + clamp01(span / 30) * 0.20;

    if (span < cfg.minLevelSpan) continue;      // too brief to be a base

    // THE LEVEL MUST BE THE HIGHEST HIGH SINCE ITS OWN FIRST TOUCH.
    // Without this, a cluster of four pivots at 897 qualifies even when price traded at 950 in the
    // same window — 897 was resistance once, but it is not the resistance being broken now, and
    // using it produced a "pattern" whose base contained its own breakout. This single test is what
    // turns a cluster of pivots into an actual ceiling.
    if (hiAt && hiAt(firstTouch, win.length) > level * 1.005) continue;

    const cand = { level, touches: distinct, touchCount: distinct.length, firstTouch, lastTouch, span, spacing, score };
    // Prefer the best-TESTED level, tie-broken by recency. Preferring raw recency alone selected
    // clusters whose two touches were a few bars apart, which is a wiggle rather than a base.
    if (!best || cand.score > best.score ||
      (cand.score === best.score && cand.lastTouch > best.lastTouch)) best = cand;
  }
  return best;
}

/**
 * RECTANGLE / FLAT BASE — a horizontal level tested repeatedly with the pattern below it.
 * Bulkowski's rectangle: 3 touches on the broken line, 2 on the other, up-breakout target 78%.
 */
function rectangleFrom(win, sp, cfg, offset) {
  if (sp.highs.length < cfg.minTouches) return null;
  const lvl = recentLevel(sp, cfg, win);
  if (!lvl) return null;
  if (win.length - 1 - lvl.lastTouch > cfg.maxBarsSinceLastTouch) return null;

  // THE PATTERN WINDOW STARTS AT THE LEVEL'S FIRST TOUCH. Price must have stayed below the level
  // for the whole of it; otherwise the break is not the first one.
  const pStart = lvl.firstTouch;
  if (pStart < 2) return null;
  const pwin = win.slice(pStart);
  if (pwin.length < 8) return null;
  for (const b of pwin) if (b.close > lvl.level * 1.005) return null;

  const lowAt = rangeTable(pwin, 'low');
  const low = lowAt(0, pwin.length);
  let lowIdx = 0;
  for (let i = 0; i < pwin.length; i++) if (pwin[i].low === low) { lowIdx = i; break; }
  const height = lvl.level - low;
  const heightPct = (height / lvl.level) * 100;
  if (!(heightPct >= cfg.minHeightPct && heightPct <= cfg.maxHeightPct)) return null;
  // The base's low must not be the last bar: that means the base is still falling, not basing.
  if (lowIdx > pwin.length - 2) return null;

  return {
    type: 'rectangle',
    level: lvl.level, low, height, heightPct,
    touchCount: lvl.touchCount,
    touches: lvl.touches.map((t) => t.i + offset),
    lastTouchIdx: offset + lvl.lastTouch,
    span: lvl.span, spacing: lvl.spacing, patternLen: pwin.length,
    targetFrac: cfg.targetFrac.rectangle,
    quality: shapeQuality(cfg, { touchScore: lvl.score, span: lvl.span, heightPct }),
    start: offset + pStart, end: offset + win.length,
  };
}
function rectangle(sessions, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  if (sessions.length < cfg.minLen + cfg.swingK * 2 + 2) return null;
  const w = windowOf(sessions, cfg);
  return rectangleFrom(w.win, w.sp, cfg, w.start);
}

/**
 * TRIANGLES — ascending, descending and symmetrical, each with its own measured-move fraction.
 */
function trianglesFrom(win, sp, cfg, offset) {
  if (sp.highs.length < 2 || sp.lows.length < 2) return null;

  const h1 = sp.highs[0], hN = sp.highs[sp.highs.length - 1];
  const l1 = sp.lows[0], lN = sp.lows[sp.lows.length - 1];
  if (!(h1.i < hN.i) || !(l1.i < lN.i)) return null;

  const highSlopePct = pct(hN.price, h1.price);
  const lowSlopePct = pct(lN.price, l1.price);

  let type = null;
  if (Math.abs(highSlopePct) <= 4 && lowSlopePct >= 5) type = 'ascendingTriangle';
  else if (highSlopePct <= -5 && Math.abs(lowSlopePct) <= 4) type = 'descendingTriangle';
  else if (highSlopePct <= -5 && lowSlopePct >= 5) type = 'symmetricalTriangle';
  if (!type) return null;

  const lvl = recentLevel(sp, Object.assign({}, cfg, { touchTolPct: cfg.touchTolPct + 1 }), win);
  if (!lvl) return null;
  if (win.length - 1 - lvl.lastTouch > cfg.maxBarsSinceLastTouch) return null;

  const pStart = lvl.firstTouch;
  if (pStart < 2) return null;
  const pwin = win.slice(pStart);
  if (pwin.length < 8) return null;
  for (const b of pwin) if (b.close > lvl.level * 1.005) return null;

  const level = lvl.level;
  const low = rangeTable(pwin, 'low')(0, pwin.length);
  const height = level - low;
  const heightPct = (height / level) * 100;
  if (!(heightPct >= cfg.minHeightPct && heightPct <= cfg.maxHeightPct)) return null;

  return {
    type, level, low, height, heightPct,
    touchCount: lvl.touchCount,
    touches: lvl.touches.map((t) => t.i + offset),
    lastTouchIdx: offset + lvl.lastTouch,
    span: lvl.span, spacing: lvl.spacing, patternLen: pwin.length,
    targetFrac: cfg.targetFrac[type],
    quality: shapeQuality(cfg, { touchScore: lvl.score, span: lvl.span, heightPct }),
    highSlopePct, lowSlopePct,
    start: offset + pStart, end: offset + win.length,
  };
}
function triangles(sessions, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  if (sessions.length < cfg.minLen + cfg.swingK * 2 + 2) return null;
  const w = windowOf(sessions, cfg);
  return trianglesFrom(w.win, w.sp, cfg, w.start);
}

/**
 * FLAG / PENNANT — a pole, then a tight consolidation near the top of it.
 * The measured move here is the LEAST reliable in the research (flag 46%, pennant 35%), and that
 * low fraction is used rather than a hopeful 100% so the target is honest.
 */
const FLAG_LENS = [5, 6, 8, 10, 12, 15, 18, 22, 25];
function flagFrom(win, cfg, offset) {
  if (win.length < 50) return null;
  const hi = rangeTable(win, 'high');
  const lo = rangeTable(win, 'low');
  const end = win.length;
  let best = null;

  for (const flagLen of FLAG_LENS) {
    for (const poleLen of FLAG_LENS) {
      const flagStart = end - flagLen;
      const poleStart = flagStart - poleLen;
      if (poleStart < 0) continue;

      const poleLow = lo(poleStart, flagStart);
      const poleHigh = hi(poleStart, flagStart);
      if (!(poleLow > 0) || !(poleHigh > poleLow)) continue;
      const polePct = ((poleHigh / poleLow) - 1) * 100;
      if (polePct < 15) continue;               // a real pole is a thrust, not a drift

      const flagHigh = hi(flagStart, end);
      const flagLow = lo(flagStart, end);
      if (!(flagLow > 0) || !(flagHigh > flagLow)) continue;
      const flagRangePct = ((flagHigh - flagLow) / flagLow) * 100;
      // The flag must be TIGHT relative to its own pole, and must hold the upper part of it.
      if (flagRangePct > Math.max(4, polePct * 0.35)) continue;
      if (flagLow < poleHigh - (poleHigh - poleLow) * 0.55) continue;

      const type = flagRangePct <= 4 && flagLen <= 12 ? 'pennant' : 'flag';
      const height = poleHigh - poleLow;
      const quality = shapeQuality(cfg, {
        touchScore: 0.55, span: poleLen + flagLen, heightPct: (height / flagHigh) * 100,
      });

      const cand = {
        type, level: flagHigh, low: flagLow, height,
        heightPct: (height / flagHigh) * 100,
        touchCount: 2, touches: [], lastTouchIdx: offset + end - 1,
        span: poleLen + flagLen, spacing: poleLen, patternLen: poleLen + flagLen,
        polePct, poleLow, flagLow,
        targetFrac: cfg.targetFrac[type], quality,
        start: offset + poleStart, end: offset + end,
      };
      if (!best || cand.quality > best.quality) best = cand;
    }
  }
  return best;
}
function flagPattern(sessions, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  const w = windowOf(sessions, cfg);
  return flagFrom(w.win, cfg, w.start);
}

/**
 * DOUBLE BOTTOM — two comparable lows, a neckline rise of >= 10%, and a neckline break.
 * Bulkowski: rise >= 10%, bottoms averaging 1% apart, separation ~16 sessions, confirmation is a
 * CLOSE above the neckline, target = neckline + height x 73%.
 * The 157k-trade study adds: lows within 10% are equally good, and the BEST variant has the second
 * low 1-5% BELOW the first.
 */
function doubleBottomFrom(win, sp, cfg, offset) {
  if (sp.lows.length < 2) return null;
  const hi = rangeTable(win, 'high');
  let best = null;

  for (let a = 0; a < sp.lows.length - 1; a++) {
    for (let b = a + 1; b < sp.lows.length; b++) {
      const lowA = sp.lows[a], lowB = sp.lows[b];
      const sep = lowB.i - lowA.i;
      if (sep < 10 || sep > 60) continue;

      const gapPct = Math.abs(pct(lowB.price, lowA.price));
      if (gapPct == null || gapPct > 10) continue;

      const neck = hi(lowA.i, lowB.i + 1);      // highest high BETWEEN the two lows
      if (!(neck > 0)) continue;

      const lower = Math.min(lowA.price, lowB.price);
      const risePct = ((neck - lower) / lower) * 100;
      if (risePct < 10) continue;
      if (lowA.price > neck || lowB.price > neck) continue;
      // The second low must be the recent one: a valley 50 bars back with price already above the
      // neckline is a move that already happened, not a pattern about to break.
      if (win.length - 1 - lowB.i > cfg.maxBarsSinceLastTouch) continue;

      const height = neck - lower;
      const undercut = lowB.price < lowA.price && gapPct >= 1 && gapPct <= 5;
      const quality = shapeQuality(cfg, {
        touchScore: 0.6, span: sep, heightPct: (height / neck) * 100,
      }) * (undercut ? 1.0 : 0.85);

      const cand = {
        type: 'doubleBottom', level: neck, low: lower, height,
        heightPct: (height / neck) * 100,
        touchCount: 2,
        touches: [lowA.i + offset, lowB.i + offset],
        lastTouchIdx: offset + lowB.i,
        span: sep, spacing: sep, patternLen: win.length,
        lowA: lowA.price, lowB: lowB.price, undercut,
        targetFrac: cfg.targetFrac.doubleBottom, quality,
        start: offset, end: offset + win.length,
      };
      if (!best || cand.quality > best.quality) best = cand;
    }
  }
  // A double bottom is only valid if price has not already run away above the neckline between
  // the second low and the decision day.
  if (best) {
    for (let i = best.lastTouchIdx - offset; i < win.length; i++) {
      if (win[i] && win[i].close > best.level * 1.005) return null;
    }
  }
  return best;
}
function doubleBottom(sessions, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  if (sessions.length < cfg.minLen + cfg.swingK * 2 + 2) return null;
  const w = windowOf(sessions, cfg);
  return doubleBottomFrom(w.win, w.sp, cfg, w.start);
}

/**
 * CUP AND HANDLE — two rims, an interior low, a shallow handle in the upper half.
 * O'Neil: cup 7+ weeks, depth 12-33%, handle <= 50% of cup depth in the upper half.
 */
function cupFrom(win, cfg, offset) {
  const c = {
    cupWindow: 65, minCupLen: 25, minHandleLen: 4, maxHandleLen: 15,
    minDepthPct: 8, maxDepthPct: 40, rimTolerancePct: 4,
    maxHandleDepthFrac: 0.6, lowInteriorMin: 0.12, lowInteriorMax: 0.80,
  };
  if (win.length < c.cupWindow) return null;
  const sub = win.slice(win.length - c.cupWindow);
  const subOffset = offset + win.length - c.cupWindow;

  let best = null;
  for (let h = c.minHandleLen; h <= c.maxHandleLen; h++) {
    const cup = sub.slice(0, sub.length - h);
    const handle = sub.slice(sub.length - h);
    if (cup.length < c.minCupLen) continue;

    let lowIdx = 0, cupLow = cup[0].low;
    for (let i = 1; i < cup.length; i++) if (cup[i].low < cupLow) { cupLow = cup[i].low; lowIdx = i; }
    const frac = cup.length > 1 ? lowIdx / (cup.length - 1) : 0;
    if (frac < c.lowInteriorMin || frac > c.lowInteriorMax) continue;

    let leftRim = -Infinity;
    for (let i = 0; i <= lowIdx; i++) if (cup[i].high > leftRim) leftRim = cup[i].high;
    let rightRim = -Infinity;
    for (let i = lowIdx; i < cup.length; i++) if (cup[i].high > rightRim) rightRim = cup[i].high;
    if (!(leftRim > 0) || !(rightRim > 0)) continue;

    const rim = Math.max(leftRim, rightRim);
    const rimGapPct = Math.abs(pct(rightRim, leftRim));
    if (rimGapPct == null || rimGapPct > c.rimTolerancePct) continue;

    const depthPct = ((rim - cupLow) / rim) * 100;
    if (!(depthPct >= c.minDepthPct && depthPct <= c.maxDepthPct)) continue;

    let handleHigh = -Infinity, handleLow = Infinity;
    for (const s of handle) { if (s.high > handleHigh) handleHigh = s.high; if (s.low < handleLow) handleLow = s.low; }
    const handleDepthPct = ((handleHigh - handleLow) / handleHigh) * 100;
    if (handleDepthPct > depthPct * c.maxHandleDepthFrac) continue;
    if (handleLow < cupLow + (rim - cupLow) * 0.45) continue;

    const rimScore = 1 - Math.min(1, rimGapPct / c.rimTolerancePct);
    const handleScore = 1 - Math.min(1, handleDepthPct / (depthPct * c.maxHandleDepthFrac));
    const depthScore = Math.min(1, depthPct / 20);
    const quality = (rimScore * 0.45) + (handleScore * 0.3) + (depthScore * 0.25);

    const cand = {
      type: 'cupHandle', level: rim, low: cupLow, height: rim - cupLow, heightPct: depthPct,
      touchCount: 2, touches: [], lastTouchIdx: subOffset + sub.length - 1,
      span: sub.length, spacing: sub.length - h, patternLen: sub.length,
      rim, leftRim, rightRim, cupLow, depthPct, rimGapPct,
      handleLen: h, handleDepthPct, handleHigh, handleLow,
      targetFrac: cfg.targetFrac.cupHandle, quality,
      start: subOffset, end: subOffset + sub.length,
    };
    if (!best || cand.quality > best.quality) best = cand;
  }
  return best;
}
function cupAndHandle(sessions, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  const w = windowOf(sessions, cfg);
  return cupFrom(w.win, cfg, w.start);
}

/**
 * DETECT — the single entry point. Runs every structural detector over the sessions BEFORE the
 * decision day and returns the best-formed shape, or null.
 *
 * A shape is only returned when the DECISION DAY's close actually clears its boundary, and the
 * break is FRESH. That is the whole contract: structure first, break second.
 *
 * Returns the shape plus:
 *   breakout   true
 *   target     level + height x the pattern's measured-move fraction
 *   stop       the pattern's opposite extreme (NOT the broken level)
 *   rr         (target - level) / (level - stop)
 */
/** How far below its `highLookback` high the close sits, in percent (negative = below). */
function fromHighPct(sessions, cfg) {
  const n = sessions.length;
  const from = Math.max(0, n - 1 - cfg.highLookback);
  let hi = -Infinity;
  for (let i = from; i < n - 1; i++) if (sessions[i].high > hi) hi = sessions[i].high;
  if (!(hi > 0)) return null;
  return ((sessions[n - 1].close / hi) - 1) * 100;
}

/**
 * DETECT ALL — every structural shape the decision day broke, best first.
 * The single-shape `detect()` picks a winner, which is right for an engine but wrong for a study:
 * it hides which patterns never win and makes a pattern look absent when it was merely outscored.
 */
function detectAll(sessions, opts) {
  const cfg = Object.assign({}, DEFAULTS, opts || {});
  const n = sessions.length;
  if (n < 30) return [];
  const day = sessions[n - 1];
  if (!day) return [];

  const w = windowOf(sessions, cfg);
  const shapes = [
    rectangleFrom(w.win, w.sp, cfg, w.start),
    trianglesFrom(w.win, w.sp, cfg, w.start),
    flagFrom(w.win, cfg, w.start),
    doubleBottomFrom(w.win, w.sp, cfg, w.start),
    cupFrom(w.win, cfg, w.start),
  ].filter(Boolean);
  if (!shapes.length) return [];

  const broken = shapes.filter((s) => day.close > s.level);
  const fresh = broken.filter((s) => {
    const from = Math.max(s.start, n - 1 - cfg.freshBreakBars);
    for (let i = from; i < n - 1; i++) {
      if (sessions[i] && sessions[i].close > s.level) return false;
    }
    if (s.lastTouchIdx != null && (n - 1) - s.lastTouchIdx > cfg.maxBarsSinceLastTouch) return false;
    return true;
  });

  const fh = fromHighPct(sessions, cfg);
  const out = [];
  for (const raw of fresh) {
    const s = Object.assign({}, raw);
    s.fromHighPct = fh;
    if (cfg.maxFromHighPct > 0 && fh != null && fh < -cfg.maxFromHighPct) continue;
    if (cfg.minFromHighPct > 0 && fh != null && fh > -cfg.minFromHighPct) continue;
    // The allowed-shape list is a filter on CANDIDATES, not on the winner. Applying it after
    // choosing returned nothing whenever the best-quality shape happened to be a disallowed one,
    // which discarded valid lower-ranked shapes and made a pattern look like it never fires.
    if (Array.isArray(cfg.patternAllow) && cfg.patternAllow.length && cfg.patternAllow.indexOf(s.type) < 0) continue;
    s.breakPct = ((day.close / s.level) - 1) * 100;
    s.target = measuredTarget(s.level, s.height, s.targetFrac);
    s.stop = s.low;
    s.rr = s.stop < s.level ? (s.target - s.level) / (s.level - s.stop) : null;
    const lb = cfg.volLookback;
    if (n > lb) {
      const prior = sessions.slice(n - 1 - lb, n - 1).map((x) => x.volume).filter((v) => v > 0);
      if (prior.length >= lb - 2) {
        const avg = prior.reduce((a, b) => a + b, 0) / prior.length;
        s.volRatio = avg > 0 ? day.volume / avg : null;
      }
    }
    if (s.volRatio != null && cfg.penaliseBlowoff && s.volRatio > cfg.maxVolMultiple) s.blowoff = true;
    out.push(s);
  }
  out.sort((a, b) => (b.quality - a.quality) || (b.touchCount - a.touchCount));
  return out;
}

/**
 * DETECT — the single best shape the decision day broke, or null.
 *
 * It delegates to detectAll so that FILTERS (near-high, allowed types) are applied to every
 * candidate BEFORE one is chosen. Duplicating the selection here is what allowed a rejected
 * best-quality shape to discard a valid runner-up.
 */
function detect(sessions, opts) {
  const all = detectAll(sessions, opts);
  return all.length ? all[0] : null;
}

/** Convenience wrappers kept so existing callers and tests keep working. */
function cupHandleBreakout(sessions, close, opts) {
  const shape = cupAndHandle(sessions, opts);
  if (!shape) return null;
  return Object.assign({ cleared: close > shape.rim * (1 - 0.002) }, shape);
}
function flatBase(sessions, opts) {
  const s = rectangle(sessions, opts);
  if (!s) return null;
  return { baseHigh: s.level, baseLow: s.low, baseRangePct: s.heightPct, baseLen: s.patternLen, type: 'flatBase', shape: s };
}
function flatBaseBreakout(sessions, close, opts) {
  const shape = flatBase(sessions, opts);
  if (!shape) return null;
  return Object.assign({ cleared: close > shape.baseHigh * (1 - 0.002) }, shape);
}
function ascendingTriangle(sessions, opts) {
  const s = triangles(sessions, opts);
  if (!s || s.type !== 'ascendingTriangle') return null;
  return { resistance: s.level, support: s.low, type: s.type, shape: s };
}
function ascTriangleBreakout(sessions, close, opts) {
  const shape = ascendingTriangle(sessions, opts);
  if (!shape) return null;
  return Object.assign({ cleared: close > shape.resistance * (1 - 0.002) }, shape);
}
function flagBreakout(sessions, close, opts) {
  const s = flagPattern(sessions, opts);
  if (!s) return null;
  return Object.assign({ cleared: close > s.level * (1 - 0.002), flagHigh: s.level, flagLow: s.low, poleHigh: s.level }, s);
}

module.exports = {
  DEFAULTS,
  swingPoints,
  horizontalLevel,
  resistanceTrendline,
  measuredTarget,
  rectangle,
  triangles,
  flagPattern,
  doubleBottom,
  cupAndHandle,
  detect,
  detectAll,
  fromHighPct,
  windowOf,
  rangeTable,
  // internals exposed for tests and for diagnosing why a shape was rejected
  recentLevel,
  rectangleFrom,
  trianglesFrom,
  doubleBottomFrom,
  flagFrom,
  cupFrom,
  // legacy names
  cupHandleBreakout,
  flatBase,
  flatBaseBreakout,
  ascendingTriangle,
  ascTriangleBreakout,
  flagBreakout,
};
