/**
 * backtest/metrics.js — THE trade accounting. One implementation, two readers.
 *
 * WHY THIS FILE EXISTS. The harness (`backtest/runAll.js`) and the board builder
 * (`scripts/buildBoard.js`) both had to turn a list of followed trades into the
 * same measurements — win rate, profit factors, expectancy, the outcome mix, the
 * LONG/SHORT split, the drawdown. They each had their own copy, and the copies
 * had already drifted apart: the board's version computed `netPF` as
 * `gross ÷ |loss|`, which is the GROSS profit factor wearing the net one's name
 * — it ignored the cost it had just subtracted. Two implementations of one
 * measurement is how a page and a backtest end up disagreeing while both look
 * self-consistent, so there is now one implementation and both of them call it.
 *
 * COST IS CHARGED IN R, ON BOTH LEGS. A round trip of `costPct` of price, taken
 * over a stop that is `|entry − stop| / entry` of price wide, costs
 * `costPct / stopWidthPct` in R. A tight stop therefore pays proportionally
 * more, which is the honest direction: it is the stop that sets position size.
 *
 * `grossPF` is deliberately measured on UNCOSTED R and `netPF` on costed R, so
 * a rule's edge and what survives the broker can be read apart.
 */
'use strict';

/** Cost of one round trip, in R, for a trade of this geometry. */
function costR(trade, costPct) {
  if (!trade.entry) return 0;
  const stopWidthPct = Math.abs(trade.entry - trade.stop) / trade.entry;
  return stopWidthPct ? ((costPct / 100) / stopWidthPct) : 0;
}

/**
 * `metrics(trades, costPct)` — the full measurement of a set of followed trades.
 * Every trade must carry: entry, stop, r, outcome, barsHeld, side, day, and
 * `sessionEnded` (set by backtest/follow.js when the hold ended at its session
 * close rather than at a level).
 *
 * The LONG/SHORT split is computed HERE rather than by each caller filtering
 * first, so the two subsets can never be measured under a different cost than
 * the whole.
 */
function metrics(trades, costPct, withSides) {
  const cost = Number(costPct) || 0;
  if (!trades || !trades.length) return { trades: 0 };

  const withNet = trades.map((t) => {
    const c = costR(t, cost);
    return Object.assign({}, t, { net: t.r - c, costR: c });
  });
  const n = withNet.length;
  const wins = withNet.filter((t) => t.net > 0);
  const losers = withNet.filter((t) => t.net <= 0);
  const gross = withNet.reduce((s, t) => s + Math.max(t.r, 0), 0);
  const rawLoss = Math.abs(withNet.reduce((s, t) => s + Math.min(t.r, 0), 0));
  const net = withNet.reduce((s, t) => s + t.net, 0);
  const netGain = withNet.reduce((s, t) => s + Math.max(t.net, 0), 0);
  const netLoss = Math.abs(withNet.reduce((s, t) => s + Math.min(t.net, 0), 0));

  const rs = withNet.map((t) => t.net).sort((a, b) => a - b);
  const med = n % 2 ? rs[(n - 1) / 2] : (rs[n / 2 - 1] + rs[n / 2]) / 2;
  const share = (k) => (withNet.filter((t) => t.outcome === k).length / n) * 100;

  // equity curve in R, on the COSTED result — the drawdown a rule actually
  // produced, not the one it would have produced for free.
  let eq = 0, peak = 0, dd = 0;
  for (const t of withNet) { eq += t.net; if (eq > peak) peak = eq; if (peak - eq > dd) dd = peak - eq; }

  // The side records are FULL measurements of the subset, at the same cost, so a
  // LONG line can be read next to the whole without wondering whether the two
  // were charged the same way. `withSides` is false on the recursive call, which
  // is what stops LONG-from-LONG-from-LONG.
  const side = (s) => {
    const set = withNet.filter((t) => t.side === s);
    if (!set.length) return { trades: 0 };
    return metrics(set, cost, false);
  };

  return {
    trades: n,
    winPct: (wins.length / n) * 100,
    sessionEndPct: (withNet.filter((t) => t.sessionEnded).length / n) * 100,
    sessions: new Set(withNet.map((t) => t.day)).size,
    grossPF: rawLoss ? gross / rawLoss : null,
    netPF: netLoss ? netGain / netLoss : null,
    netR: net,
    expectancyR: net / n,
    medianR: med,
    avgWinR: wins.length ? wins.reduce((s, t) => s + t.net, 0) / wins.length : null,
    avgLossR: losers.length ? losers.reduce((s, t) => s + t.net, 0) / losers.length : null,
    t1Pct: share('T1'), t2Pct: share('T2'), stopPct: share('STOP'), expiredPct: share('EXPIRED'),
    avgHoldBars: withNet.reduce((s, t) => s + t.barsHeld, 0) / n,
    maxDDR: dd,
    ...(withSides === false ? {} : { long: side('LONG'), short: side('SHORT') }),
  };
}

/**
 * The same trades, split into the four blocks of the entry window. The blocks
 * follow the WINDOW, not the raw session: the first starts at 09:20 because no
 * entry can exist before it, and the last starts at 14:00 so a hold that runs
 * into 15:00-15:30 is attributed to the decision that made it.
 */
const BLOCKS = [
  ['09:20-10:00', 560, 600],
  ['10:00-12:00', 600, 720],
  ['12:00-14:00', 720, 840],
  ['14:00-15:00', 840, 901],
];

function bySessionBlock(trades) {
  return BLOCKS.map(([label, from, to]) => {
    const set = (trades || []).filter((t) => {
      const m = /(\d+):(\d+)$/.exec(String(t.time));
      const mins = m ? Number(m[1]) * 60 + Number(m[2]) : -1;
      return mins >= from && mins < to;
    });
    return { block: label, trades: set.length, expectancyR: set.length ? metrics(set, 0).expectancyR : null };
  });
}

module.exports = { metrics, costR, bySessionBlock, BLOCKS };
