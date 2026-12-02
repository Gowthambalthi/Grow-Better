'use strict';

/**
 * SWPT — Next-day open entry with 2.0x ATR stop (survives gaps + pullback continuation).
 * Filters: regime, ATR percentile, RSI, RS, volume, SMA20 slope, momentum.
 */

const ind = require('../../strategy-core/indicators');
const planner = require('../../strategy-core/tradePlanner');
const marketCore = require('../../strategy-core/market');
const daily = require('../../strategy-core/dailyBars');
const { T } = ind;

const DEFAULTS = {
  key: 'SWPT',
  setup: 'SP01',
  smaTrend: 50,
  smaPullback: 20,
  pullbackTolPct: 0.8,
  riskReward: 2.0,
  target2R: 3.0,
  decisionMinute: 9 * 60 + 20,
  regimeFilter: true,
  regimeSma: 50,
  atrPercentileMin: 25,
  atrPercentileMax: 85,
  rsiPeriod: 14,
  rsiLongMax: 75,
  rsiShortMin: 25,
  rsLookback: 20,
  rsMin: 0.02,
  volConfirmLookback: 20,
  volConfirmRatio: 0.75,
  useAtrStop: true,
  atrStopMult: 2.0,
  planner: {
    stopBufferPct: 0.05,
    minStopPct: 1.0,
    maxStopPct: 12.0,
    targetMinRoomPct: 2.0,
    minRR1: 1.0,
    minAtrPct: 0.5,
    maxAtrPct: 12,
    requireMeasured: false,
  },
};

const BASIS = 'Trend pullback to 20-SMA, ATR 2.0x, 2R/3R, next-day open';

function sma(values, p) {
  if (!values || values.length < p) return null;
  let sum = 0;
  for (let i = values.length - p; i < values.length; i++) sum += values[i];
  return sum / p;
}

function atrPercentile(sessions, atrPeriod, lookback) {
  if (!Array.isArray(sessions) || sessions.length < atrPeriod + lookback + 1) return null;
  const atrs = [];
  for (let i = sessions.length - lookback - atrPeriod; i < sessions.length - atrPeriod; i++) {
    const atrVal = daily.sessionAtr(sessions.slice(0, i + atrPeriod + 1), atrPeriod);
    if (atrVal != null) atrs.push(atrVal);
  }
  if (atrs.length < lookback * 0.5) return null;
  const currentAtr = daily.sessionAtr(sessions, atrPeriod);
  if (currentAtr == null) return null;
  let below = 0;
  for (const v of atrs) if (v < currentAtr) below++;
  return (below / atrs.length) * 100;
}

function marketRegime(indexSessions, smaPeriod = 50) {
  if (!indexSessions || indexSessions.length < smaPeriod + 1) return 0;
  const closes = indexSessions.map(s => s.close);
  const smaVal = sma(closes, smaPeriod);
  const lastClose = closes[closes.length - 1];
  if (smaVal == null) return 0;
  return lastClose > smaVal ? 1 : -1;
}

function checkRelativeStrength(stockSessions, indexSessions, lookback) {
  if (!stockSessions || !indexSessions) return true;
  if (stockSessions.length < lookback + 1 || indexSessions.length < lookback + 1) return true;
  const stockRet = (stockSessions[stockSessions.length - 1].close / stockSessions[stockSessions.length - 1 - lookback].close) - 1;
  const indexRet = (indexSessions[indexSessions.length - 1].close / indexSessions[indexSessions.length - 1 - lookback].close) - 1;
  return (stockRet - indexRet) > 0.02;
}

function checkVolumeConfirmation(sessions, lookback) {
  if (!sessions || sessions.length < lookback + 1) return true;
  const decisionVol = sessions[sessions.length - 1].volume;
  let sum = 0;
  for (let i = sessions.length - 1 - lookback; i < sessions.length - 1; i++) sum += sessions[i].volume;
  const avgVol = sum / lookback;
  if (!avgVol || avgVol === 0) return true;
  return decisionVol <= avgVol * 0.75;
}

function checkSmaSlope(closes, smaPeriod, lookback = 5) {
  if (!closes || closes.length < smaPeriod + lookback) return true;
  const smaNow = sma(closes.slice(-smaPeriod - lookback), smaPeriod);
  const smaPrev = sma(closes.slice(-smaPeriod - lookback * 2, -lookback), smaPeriod);
  if (smaNow == null || smaPrev == null) return true;
  return smaNow > smaPrev;
}

function checkMomentum(day, side) {
  const range = day.high - day.low;
  if (range <= 0) return true;
  const closePos = (day.close - day.low) / range;
  if (side === 'LONG') return closePos > 0.6;
  return closePos < 0.4;
}

function setup({ sessions, config, indexSessions }) {
  const cfg = Object.assign({}, DEFAULTS, config || {});
  const n = sessions.length;
  if (n < cfg.smaTrend + 20) return { rejected: 'INSUFFICIENT_DATA' };

  const day = sessions[n - 1];
  const closes = sessions.map((s) => s.close);
  const trend = sma(closes, cfg.smaTrend);
  const pull = sma(closes, cfg.smaPullback);
  if (trend == null || pull == null) return { rejected: 'SMA_NULL' };

  const atr14 = daily.sessionAtr(sessions, 14);
  if (!(atr14 > 0)) return { rejected: 'ATR_NULL' };

  const tol = cfg.pullbackTolPct / 100;
  let side = null;
  if (day.close > trend && day.close < pull * (1 + tol)) side = 'LONG';
  else if (day.close < trend && day.close > pull * (1 - tol)) side = 'SHORT';
  if (!side) return { rejected: 'NO_SIDE' };

  let filterRejected = null;

  if (cfg.regimeFilter && indexSessions && indexSessions.length >= cfg.regimeSma + 1) {
    const regime = marketRegime(indexSessions, cfg.regimeSma);
    if (side === 'LONG' && regime === -1) filterRejected = 'REGIME_LONG_IN_DOWNTREND';
    if (side === 'SHORT' && regime === 1) filterRejected = 'REGIME_SHORT_IN_UPTREND';
  }

  const atrPct = atrPercentile(sessions, 14, 100);
  if (!filterRejected && atrPct != null) {
    if (atrPct < cfg.atrPercentileMin) filterRejected = 'ATR_PCT_TOO_LOW';
    if (atrPct > cfg.atrPercentileMax) filterRejected = 'ATR_PCT_TOO_HIGH';
  }

  const rsiVal = ind.rsi(closes, cfg.rsiPeriod);
  if (!filterRejected && rsiVal != null) {
    if (side === 'LONG' && rsiVal > cfg.rsiLongMax) filterRejected = 'RSI_OVERBOUGHT';
    if (side === 'SHORT' && rsiVal < cfg.rsiShortMin) filterRejected = 'RSI_OVERSOLD';
  }

  if (!filterRejected && indexSessions && cfg.rsMin > 0 && !checkRelativeStrength(sessions, indexSessions, cfg.rsLookback)) {
    filterRejected = 'WEAK_RELATIVE_STRENGTH';
  }

  if (!filterRejected && cfg.volConfirmLookback > 0 && !checkVolumeConfirmation(sessions, cfg.volConfirmLookback)) {
    filterRejected = 'VOLUME_NOT_CONFIRMING';
  }

  if (!filterRejected && !checkSmaSlope(closes, cfg.smaPullback, 5)) {
    filterRejected = 'SMA20_NOT_SLOPING';
  }

  if (!filterRejected && !checkMomentum(day, side)) {
    filterRejected = 'WEAK_MOMENTUM';
  }

  if (filterRejected) return { rejected: filterRejected };

  let stop;
  if (side === 'LONG') stop = day.close - cfg.atrStopMult * atr14;
  else stop = day.close + cfg.atrStopMult * atr14;

  const risk = Math.abs(day.close - stop);
  if (!(risk > 0)) return { rejected: 'ZERO_RISK' };

  const riskPct = (risk / day.close) * 100;

  const targets = side === 'LONG'
    ? [day.close + risk * cfg.riskReward, day.close + risk * cfg.target2R]
    : [day.close - risk * cfg.riskReward, day.close - risk * cfg.target2R];

  return {
    side,
    decisionDay: day.date,
    entry: day.close,
    invalidation: stop,
    targets,
    market: { atr: atr14, atrPct: (atr14 / day.close) * 100, atrPercentile: atrPct, rsi: rsiVal },
    metrics: { smaTrend: trend, smaPullback: pull, atr14, riskPct: (risk / day.close) * 100, stop, stopType: 'ATR' },
  };
}

function createEngine(config) {
  const cfg = Object.assign({}, DEFAULTS, config || {}, {
    planner: Object.assign({}, DEFAULTS.planner, (config && config.planner) || {}),
  });
  const sessions = daily.createDailyBars();
  const indexSessions = config.indexSessions || [];
  let signalledFor = null;

  function onBar(bars, index) {
    const bar = bars[index];
    if (!bar) return null;
    sessions.push(bar);
    const m = /(\d{2}):(\d{2})/.exec(String(bar[T.TIME]));
    if (!m) return null;
    const minute = Number(m[1]) * 60 + Number(m[2]);
    if (minute < cfg.decisionMinute) return null;

    const done = sessions.completed();
    if (done.length < cfg.smaTrend + 20) return null;
    const decisionDay = done[done.length - 1].date;
    if (signalledFor === decisionDay) return null;

    let indexDone = [];
    if (indexSessions.length > 0) {
      indexDone = daily.indexThrough(indexSessions, decisionDay);
    }

    const found = setup({ sessions: done, config: cfg, indexSessions: indexDone });
    if (!found) { signalledFor = decisionDay; return null; }
    if (found.rejected) { signalledFor = decisionDay; return { ok: false, gate: found.rejected }; }

    const entry = found.entry;
    if (!(entry > 0)) return null;

    const base = marketCore.signalBase({
      engine: 'SWPT',
      setup: cfg.setup,
      side: found.side,
      bar,
      index,
      setupId: cfg.setup + '-' + found.decisionDay,
      market: found.market,
      targetCandidates: found.targets,
      setupData: Object.assign({ basis: BASIS, decisionDay: found.decisionDay, atr: found.market.atr }, found.metrics),
      extra: { invalidationForFill: found.invalidation, decisionDay: found.decisionDay },
    });

    const built = planner.plan({
      side: found.side,
      entry: found.entry,
      invalidation: found.invalidation,
      targets: found.targets,
      market: found.market,
      config: cfg.planner,
    });

    if (!built.ok) return Object.assign(base, { ok: false, gate: built.gate, reject: built.reject });

    signalledFor = decisionDay;
    const withPlan = marketCore.withPlan(base, built, cfg);
    withPlan.reason = [
      'TREND close ' + found.entry.toFixed(2) + ' vs SMA' + cfg.smaTrend + ' ' + found.metrics.smaTrend.toFixed(2),
      'PULLBACK to SMA' + cfg.smaPullback + ' ' + found.metrics.smaPullback.toFixed(2) + ' (within ' + cfg.pullbackTolPct + '%)',
      'STOP ' + found.invalidation.toFixed(2) + ' — ATR 2.0x (' + found.metrics.riskPct.toFixed(2) + '% risk)',
      'ATR pct: ' + (found.market.atrPercentile != null ? found.market.atrPercentile.toFixed(1) : 'N/A'),
      'RSI: ' + (found.market.rsi != null ? found.market.rsi.toFixed(1) : 'N/A'),
      'TARGETS ' + cfg.riskReward + 'R / ' + cfg.target2R + 'R',
      'RR1 = ' + built.plan.rr1.toFixed(2) + 'R',
    ];
    return withPlan;
  }

  return { onBar, evaluate: (bars, idx) => onBar(bars, idx), cfg, sessions, state: () => ({ completed: sessions.completed().length, signalledFor }) };
}

function evaluate(bars1m, index, config) {
  const cfg = Object.assign({}, DEFAULTS, config || {});
  const eng = createEngine(cfg);
  let last = null;
  for (let i = 0; i <= index; i++) { const s = eng.onBar(bars1m, i); if (i === index) last = s; }
  return last;
}

module.exports = { id: 'SWPT', setup: 'SP01', name: 'Swing Pullback in Trend (ATR 2x, 2R/3R)', families: [{ setup: 'SP01', label: 'SWPT: Trend pullback to 20-SMA, ATR 2x, 2R/3R' }], BASIS, DEFAULTS, evaluate, createEngine, setup, atrPercentile, marketRegime, checkRelativeStrength, checkVolumeConfirmation, checkSmaSlope, checkMomentum };
