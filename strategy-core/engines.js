'use strict';

/**
 * strategy-core/engines.js � THE ENGINE REGISTRY. One list, one place.
 */

// Safe loader for legacy/archived engines so missing files do not crash the server
function safeRequire(p) {
  try { return require(p); } catch { return { DEFAULTS: {} }; }
}

const codex = safeRequire('../strategies/mine/archive/institutionalSwingBreakout');
const swing = safeRequire('../strategies/mine/archive/gbUltraStrictSwing');
const swingPoint = safeRequire('../strategies/ai/swingPullbackInTrend');
// GB18 ("Grow18" daily breakout + retest) was REMOVED 2026-11-01 on the operator's instruction
// to delete every Grow18 artefact. The module is gone; do not re-register it.

/** How a candle size is spoken about, in one place. */
const FRAME_LABELS = { 1: '1-minute', 3: '3-minute', 5: '5-minute', 15: '15-minute', 60: '1-hour' };
const frameLabel = (minutes) => FRAME_LABELS[minutes] || (minutes + '-minute');

/** A minute-of-day as HH:MM, so a label can be DERIVED from the constant it describes. */
const hhmm = (minuteOfDay) => String(Math.floor(minuteOfDay / 60)).padStart(2, '0') + ':' +
  String(minuteOfDay % 60).padStart(2, '0');
/** The engines carry clock times as HHMM (e.g. 1230), so labels read that too. */
const hhmmOfClock = (n) => String(Math.floor(n / 100)).padStart(2, '0') + ':' + String(n % 100).padStart(2, '0');

/**
 * SWING-ONLY, AS OF 2026-10-31. The operator's instruction: remove all scalping and intra
 * trade strategies, only keep swing trade � we only work on swing trade.
 */
const ALL_ENGINES = [
  {
    // CODEX � Institutional Swing Breakout (Engine 1)
    key: 'CODEX',
    enabled: false,
    harness: 'daily',
    mod: codex,
    file: 'strategies/mine/archive/institutionalSwingBreakout.js',
    maxHoldBars: 375,
    config: codex.DEFAULTS,
    setups: [
      {
        setup: 'TB01',
        systemName: 'Institutional Swing Breakout (Engine 1)',
        label: 'TB01: Institutional Swing Breakout v3 (15-session level + relative strength + index regime, limit entry at the broken level, 10-session swing-low stop, 8%/10% targets)',
        frameMinutes: 1440,
        frames: [1440],
        needs: 'Daily sessions. A 15-session base defines the breakout level (its RANGE is NOT gated: requiring a tight base removed four fifths of the measured edge), a close inside the buy pocket (above the base, no more than 0.8 ATR above it, so a chased breakout is refused), close location ≥0.75 with an upper wick ≤25%, volatility coiling read before the breakout session, 60-session relative strength ≥10% versus the index, the index above its own 50-session EMA, and a close within 5% of the 250-session high. Trend and volume surge are OPTIONAL and off by default, because each measured negative on top of a breakout. ENTRY is a LIMIT at the broken level, good for 10 sessions, so the overnight gap (0.44% on average) is not paid. STOP is the 10-session swing low before the break. EXIT is 8% / 10% targets with a 30-session cap.',
      },
    ],
  },
  {
    // SWING � GB Ultra Strict Swing v2 (Engine 2)
    key: 'SWING',
    enabled: false,
    harness: 'daily',
    mod: swing,
    file: 'strategies/mine/archive/gbUltraStrictSwing.js',
    maxHoldBars: 375,
    config: swing.DEFAULTS,
    setups: [
      {
        setup: 'SW01',
        systemName: 'GB Ultra Strict Swing v2 (Engine 2)',
        label: 'SW01: GB Ultra Strict Swing v2 � Engine 2 Classic Breakout (thrust + tight base, weekly-confirmed)',
        frameMinutes: 1440,
        frames: [1440],
        needs: 'Daily sessions. Prior thrust ≥28% over 61 sessions, a ≤18% base over 30, a first break inside the buy pocket with an upper wick ≤20%, volume ≥1.5× average, ADX(14) ≥20, RSI 55–80, a bullish EMA ribbon, a weekly close above a rising 20-week EMA, and no bull-trap signature. Entry at the next session open, same exits as TB01.',
      },
    ],
  },
  {
    // SWPT � Swing Pullback in Trend (ported from swing_v2.py, lookahead removed)
    key: 'SWPT',
    enabled: false,
    harness: 'daily',
    mod: swingPoint,
    file: 'strategies/ai/swingPullbackInTrend.js',
    maxHoldBars: 375,
    config: swingPoint.DEFAULTS,
    setups: [
      {
        setup: 'SP01',
        systemName: 'Swing-Point Pullback (swing_v2.py)',
        label: 'SP01: Swing-Point Pullback � swing_v2.py (SMA50 trend � SMA20 pullback � confirmed pivot stop)',
        frameMinutes: 1440,
        frames: [1440],
        needs: 'Daily sessions. Close above the 50-session SMA while within 2% of the 20-session SMA (long; mirrored for short). Stop at the last swing extreme INSIDE the 20-session window that is CONFIRMED before the decision bar � a pivot needs �10 sessions to print, and counting unconfirmed ones is what inflated the source script to PF 1.67. Targets 2R / 3R, hold up to 60 sessions.',
      },
    ],
  },
];

/** THE PRODUCT LIST � SWING ONLY. */
const ENGINES = ALL_ENGINES.filter((e) => e.harness === 'daily');

/**
 * THE SECOND LIVE ENGINE � SWEEP_FVG � AND WHY IT HAS ITS OWN SWITCH. (Off since 2026-10-31:
 * it is an intraday scanner, and intraday is out of scope for this product.)
 */
const SWEEP_FVG_LIVE = false;

/** key -> engine, built once, over ALL_ENGINES. */
const BY_KEY = {};
for (const e of ALL_ENGINES) BY_KEY[e.key] = e;

/** The keys the PRODUCT runs. Anything outside this set is retired, not merely disarmed. */
const PRODUCT_KEYS = new Set(ENGINES.map((e) => e.key));

/**
 * liveEnabled(key) � may this engine emit live calls?
 */
function liveEnabled(key) {
  if (BY_KEY[key] && !PRODUCT_KEYS.has(key)) return false;
  const e = BY_KEY[key];
  return e ? e.enabled !== false : true;
}

/** The hold cap the harness and the board's live record both obey. */
const MAX_HOLD = {};
for (const e of ENGINES) MAX_HOLD[e.key] = e.maxHoldBars;

/**
 * THE MEASURED RECORD � one implementation, four readers.
 */
const MIN_NET_PF = 1.5;
const MIN_TRADES_FOR_SAMPLE = 30;

/** THE FRICTION LADDER � THE SAME TRADES REPRICED, NOT A DIFFERENT RUN. */
const COST_LADDER_PCT = [0, 0.02, 0.05, 0.10, 0.15];

/** costLadderOf(rec) � the ladder carried by a measurement record. */
function costLadderOf(rec) {
  if (!rec) return null;
  let rows = Array.isArray(rec.costLadder) ? rec.costLadder : null;
  if (!rows && rec.byCost) {
    rows = Object.keys(rec.byCost).map((k) => Object.assign({ costPct: Number(k) }, rec.byCost[k]));
  }
  if (!rows || !rows.length) return null;
  const ladder = rows
    .filter((r) => r && Number.isFinite(Number(r.costPct)))
    .map((r) => ({
      costPct: Number(r.costPct),
      trades: r.trades || 0,
      netPF: r.netPF == null ? null : r.netPF,
      netR: r.netR == null ? null : r.netR,
      expectancyR: r.expectancyR == null ? null : r.expectancyR,
    }))
    .sort((a, b) => a.costPct - b.costPct);
  if (!ladder.length) return null;
  const broke = ladder.find((r) => r.netPF != null && r.netPF < 1);
  return {
    levels: ladder,
    breaksAtPct: broke ? broke.costPct : null,
    complete: COST_LADDER_PCT.every((c) => ladder.some((r) => Math.abs(r.costPct - c) < 1e-9)),
    ladderPct: COST_LADDER_PCT,
  };
}

/** measuredRules(backtest) � the catalogue /api/terminal/strategies serves. */
function measuredRules(backtest) {
  return ENGINES.map((e) => {
    const r = backtest && backtest.engines ? backtest.engines[e.key] : null;
    const at05 = r && r.byCost ? r.byCost['0.05'] : null;
    const trades = at05 ? at05.trades : 0;
    const netPF = at05 ? at05.netPF : null;
    return {
      costLadder: costLadderOf(r),
      engine: e.key,
      name: e.mod.name,
      trades,
      winPct: at05 ? at05.winPct : null,
      netPF,
      expectancyR: at05 ? at05.expectancyR : null,
      netR: at05 ? at05.netR : null,
      maxDDR: at05 ? at05.maxDDR : null,
      measuredAt: backtest ? backtest.generatedAt : null,
      corpusSymbols: backtest && backtest.corpus ? backtest.corpus.symbols : null,
      costPct: 0.05,
      thin: trades < MIN_TRADES_FOR_SAMPLE,
      speak: netPF != null && netPF >= MIN_NET_PF && trades >= MIN_TRADES_FOR_SAMPLE,
      minNetPF: MIN_NET_PF,
      thinBelowTrades: MIN_TRADES_FOR_SAMPLE,
    };
  });
}

/** The catalogue /api/terminal/strategies serves. */
function catalogue() {
  return ENGINES.map((e) => ({
    key: e.key,
    name: e.mod.name,
    file: e.file,
    enabled: e.enabled !== false,
    maxHoldBars: e.maxHoldBars,
    basis: e.mod.BASIS || null,
    families: e.setups.map((s) => ({
      setup: s.setup,
      label: s.label,
      frameMinutes: s.frameMinutes,
      frameLabel: frameLabel(s.frameMinutes),
      frames: s.frames,
      needs: s.needs,
      disabled: !!s.disabled || e.enabled === false,
    })),
  }));
}

module.exports = {
  ENGINES, ALL_ENGINES, BY_KEY, PRODUCT_KEYS, MAX_HOLD, FRAME_LABELS, frameLabel, hhmm, hhmmOfClock,
  MIN_NET_PF, MIN_TRADES_FOR_SAMPLE, COST_LADDER_PCT, costLadderOf, measuredRules, catalogue,
  liveEnabled, SWEEP_FVG_LIVE,
};
