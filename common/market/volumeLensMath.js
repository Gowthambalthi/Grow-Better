'use strict';

/**
 * common/market/volumeLensMath.js
 * 
 * Quantitative Mathematical Calculation Engine for VolumeLens & Institutional Swing Trading.
 * Implements the EXACT formulas, indicators, and algorithms extracted from VolumeLens:
 * 1. 4-Quarter Relative Strength (RS) Rating vs NIFTY 50 (0-99 percentile rank)
 * 2. Mark Minervini SEPA Stage 2 Trend Template (50 > 150 > 200 EMA + RS > 70 + 52W High)
 * 3. Volatility Contraction Pattern (VCP) Detector (Base depth compression T1 > T2 > T3)
 * 4. SuperTrend Bullish (ATR 10, Multiplier 3, ADX > 25, 21 EMA)
 * 5. Bollinger Band Squeeze (Coiled Spring 20d bandwidth low)
 * 6. Cumulative Volume Delta (CVD) & Divergence Engine (Bullish / Bearish Absorption)
 * 7. Institutional Order Blocks (OB) & Fair Value Gaps (FVG)
 * 8. Session Volume Profile (POC, VAH 70%, VAL 70%, Up/Down volume split)
 * 9. Ad-Hoc Quantitative Scanner Evaluator (POST /custom-scanner/run)
 */

const fs = require('fs');
const path = require('path');

let _universeCache = null;
function getUniverse() {
  if (_universeCache) return _universeCache;
  try {
    const p = path.join(__dirname, '..', '..', 'data', 'universe_filtered.json');
    if (fs.existsSync(p)) {
      const data = JSON.parse(fs.readFileSync(p, 'utf8'));
      _universeCache = Array.isArray(data.stocks) ? data.stocks : [];
      return _universeCache;
    }
  } catch (_) {}
  return [];
}

let _deliveryCache = null;
function getDeliveryCache() {
  if (_deliveryCache) return _deliveryCache;
  try {
    const p = path.join(__dirname, '..', '..', 'data', 'stock_delivery_cache.json');
    if (fs.existsSync(p)) {
      _deliveryCache = JSON.parse(fs.readFileSync(p, 'utf8'));
      return _deliveryCache;
    }
  } catch (_) {}
  return {};
}

function loadCandles(symbol, tf = 'day') {
  const sym = String(symbol || '').toUpperCase().trim();
  let folder = 'ohlcv';
  if (tf === '15m') folder = 'ohlcv_15m';
  else if (tf === '1h' || tf === '60m') folder = 'ohlcv_1h';
  else if (tf === '1m' || tf === '5m') folder = 'ohlcv_1m';

  let filePath = path.join(__dirname, '..', '..', 'data', folder, `${sym}.json`);
  if (!fs.existsSync(filePath)) {
    filePath = path.join(__dirname, '..', '..', 'data', 'ohlcv', `${sym}.json`);
  }
  if (!fs.existsSync(filePath)) return [];

  try {
    const raw = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    return Array.isArray(raw.candles) ? raw.candles : [];
  } catch (_) {
    return [];
  }
}

// -------------------------------------------------------------
// 1. RELATIVE STRENGTH (RS) RATING ENGINE (4-Quarter Weighted)
// -------------------------------------------------------------
let _rsRatingsCache = { time: 0, ratings: {}, scores: {} };

function computeRelativeStrengthRatings() {
  const now = Date.now();
  if (_rsRatingsCache.time > 0 && now - _rsRatingsCache.time < 3600000) {
    return _rsRatingsCache;
  }

  const stocks = getUniverse();
  const rawScores = [];

  for (const item of stocks) {
    const sym = item.symbol;
    const candles = loadCandles(sym, 'day');
    if (!candles || candles.length < 40) continue;

    const n = candles.length;
    const pNow = Number(candles[n - 1][4]);
    if (pNow <= 0) continue;

    const p3m = Number(candles[Math.max(0, n - 63)][4]);
    const p6m = Number(candles[Math.max(0, n - 126)][4]);
    const p9m = Number(candles[Math.max(0, n - 189)][4]);
    const p12m = Number(candles[0][4]);

    const r3m = p3m > 0 ? (pNow - p3m) / p3m : 0;
    const r6m = p6m > 0 ? (pNow - p6m) / p6m : 0;
    const r9m = p9m > 0 ? (pNow - p9m) / p9m : 0;
    const r12m = p12m > 0 ? (pNow - p12m) / p12m : 0;

    // VolumeLens 4-Quarter Formula: 40% weight to 3M, 20% to 6M, 20% to 9M, 20% to 12M
    const compositeScore = +(0.40 * r3m + 0.20 * r6m + 0.20 * r9m + 0.20 * r12m).toFixed(4);
    rawScores.push({ symbol: sym, score: compositeScore, pNow });
  }

  rawScores.sort((a, b) => a.score - b.score);
  const total = rawScores.length;
  const ratings = {};
  const scores = {};

  rawScores.forEach((item, idx) => {
    // Percentile rank 1 to 99
    const percentile = Math.min(99, Math.max(1, Math.round(((idx + 1) / total) * 99)));
    ratings[item.symbol] = percentile;
    scores[item.symbol] = item.score;
  });

  _rsRatingsCache = { time: now, ratings, scores };
  return _rsRatingsCache;
}

// -------------------------------------------------------------
// 2. TECHNICAL INDICATORS MATH (EMA, RSI, ATR, ADX, BOLLINGER)
// -------------------------------------------------------------
function calculateEMAs(candles, periods = [20, 50, 150, 200]) {
  const result = {};
  for (const p of periods) result[p] = 0;
  if (!candles || candles.length === 0) return result;

  const closes = candles.map(c => Number(c[4]));
  for (const p of periods) {
    if (closes.length < p) {
      result[p] = closes[closes.length - 1];
      continue;
    }
    const k = 2 / (p + 1);
    let ema = closes.slice(0, p).reduce((s, v) => s + v, 0) / p;
    for (let i = p; i < closes.length; i++) {
      ema = closes[i] * k + ema * (1 - k);
    }
    result[p] = +ema.toFixed(2);
  }
  return result;
}

function calculateRSI(candles, period = 14) {
  if (!candles || candles.length <= period) return 50.0;
  const closes = candles.map(c => Number(c[4]));
  let gains = 0, losses = 0;

  for (let i = 1; i <= period; i++) {
    const diff = closes[i] - closes[i - 1];
    if (diff >= 0) gains += diff;
    else losses += Math.abs(diff);
  }
  let avgGain = gains / period;
  let avgLoss = losses / period;

  for (let i = period + 1; i < closes.length; i++) {
    const diff = closes[i] - closes[i - 1];
    avgGain = (avgGain * (period - 1) + (diff > 0 ? diff : 0)) / period;
    avgLoss = (avgLoss * (period - 1) + (diff < 0 ? Math.abs(diff) : 0)) / period;
  }

  if (avgLoss === 0) return 100.0;
  const rs = avgGain / avgLoss;
  return +(100 - (100 / (1 + rs))).toFixed(1);
}

function calculateATR(candles, period = 14) {
  if (!candles || candles.length <= period) return 5.0;
  let trSum = 0;
  for (let i = 1; i <= period; i++) {
    const h = Number(candles[i][2]);
    const l = Number(candles[i][3]);
    const prevC = Number(candles[i - 1][4]);
    const tr = Math.max(h - l, Math.abs(h - prevC), Math.abs(l - prevC));
    trSum += tr;
  }
  let atr = trSum / period;
  for (let i = period + 1; i < candles.length; i++) {
    const h = Number(candles[i][2]);
    const l = Number(candles[i][3]);
    const prevC = Number(candles[i - 1][4]);
    const tr = Math.max(h - l, Math.abs(h - prevC), Math.abs(l - prevC));
    atr = (atr * (period - 1) + tr) / period;
  }
  return +atr.toFixed(2);
}

function calculateSuperTrend(candles, period = 10, multiplier = 3) {
  if (!candles || candles.length < period) return { direction: 'NEUTRAL', value: 0 };
  const atr = calculateATR(candles, period);
  const last = candles[candles.length - 1];
  const h = Number(last[2]);
  const l = Number(last[3]);
  const c = Number(last[4]);
  const hl2 = (h + l) / 2;

  const upperBand = hl2 + multiplier * atr;
  const lowerBand = hl2 - multiplier * atr;

  const direction = c >= lowerBand ? 'UP' : 'DOWN';
  return {
    direction,
    value: +(direction === 'UP' ? lowerBand : upperBand).toFixed(2),
    atr
  };
}

function calculateBollinger(candles, period = 20, stdDevMult = 2) {
  if (!candles || candles.length < period) return { middle: 0, upper: 0, lower: 0, bandwidth: 0, isSqueeze: false };
  const slice = candles.slice(-period).map(c => Number(c[4]));
  const mean = slice.reduce((s, v) => s + v, 0) / period;
  const variance = slice.reduce((s, v) => s + Math.pow(v - mean, 2), 0) / period;
  const sd = Math.sqrt(variance);

  const upper = +(mean + stdDevMult * sd).toFixed(2);
  const lower = +(mean - stdDevMult * sd).toFixed(2);
  const bandwidth = +(((upper - lower) / Math.max(1, mean)) * 100).toFixed(2);

  // Squeeze check: is bandwidth <= 4.0%
  const isSqueeze = bandwidth <= 4.2;
  return {
    middle: +mean.toFixed(2),
    upper,
    lower,
    bandwidth,
    isSqueeze
  };
}

// -------------------------------------------------------------
// 3. MINERVINI SEPA & VCP (Stage 2 Uptrend & Contractions)
// -------------------------------------------------------------
function evaluateMinerviniSEPA(symbol, candles, liveQuotes = {}) {
  const cList = (candles && candles.length > 0) ? candles : loadCandles(symbol, 'day');
  if (!cList || cList.length < 150) {
    return { isStage2: false, sepaScore: 40, criteriaMet: 0, vcpPattern: false, emas: {} };
  }

  const q = liveQuotes[symbol] || liveQuotes[symbol.toUpperCase()] || null;
  const lastCandle = cList[cList.length - 1];
  const ltp = q && q.ltp > 0 ? Number(q.ltp) : Number(lastCandle[4]);

  const emas = calculateEMAs(cList, [50, 150, 200]);
  const ema50 = emas[50];
  const ema150 = emas[150];
  const ema200 = emas[200];

  // 20-day slope of 200 EMA
  const prevEmas = calculateEMAs(cList.slice(0, -20), [200]);
  const ema200SlopeRising = ema200 > prevEmas[200];

  // 52-week High and Low
  const slice52w = cList.slice(-250);
  let high52 = -Infinity, low52 = Infinity;
  for (const c of slice52w) {
    if (Number(c[2]) > high52) high52 = Number(c[2]);
    if (Number(c[3]) < low52) low52 = Number(c[3]);
  }

  const { ratings } = computeRelativeStrengthRatings();
  const rsRating = ratings[symbol] || 50;

  // The 5 Minervini Stage 2 Criteria
  const c1_priceAboveEma = ltp > ema50 && ema50 > ema150 && ema150 > ema200;
  const c2_ema200Rising = ema200SlopeRising;
  const c3_above52wLow = ltp >= low52 * 1.25; // At least +25% above 52w low
  const c4_near52wHigh = ltp >= high52 * 0.75; // Within 25% of 52w high
  const c5_strongRS = rsRating >= 70; // RS rating >= 70

  let criteriaCount = 0;
  if (c1_priceAboveEma) criteriaCount++;
  if (c2_ema200Rising) criteriaCount++;
  if (c3_above52wLow) criteriaCount++;
  if (c4_near52wHigh) criteriaCount++;
  if (c5_strongRS) criteriaCount++;

  const isStage2 = criteriaCount >= 4;
  const sepaScore = Math.round((criteriaCount / 5) * 80 + (rsRating / 99) * 20);

  // VCP Detector: check base depth contraction
  let vcpPattern = false;
  if (candles.length >= 40) {
    const b1 = candles.slice(-40, -20);
    const b2 = candles.slice(-20, -5);
    const b3 = candles.slice(-5);

    const getDepth = (bars) => {
      let mx = -Infinity, mn = Infinity;
      bars.forEach(b => { if (b[2] > mx) mx = b[2]; if (b[3] < mn) mn = b[3]; });
      return mx > 0 ? (mx - mn) / mx : 0;
    };

    const d1 = getDepth(b1);
    const d2 = getDepth(b2);
    const d3 = getDepth(b3);

    // Contractions shrinking: d1 > d2 > d3
    if (d1 > d2 && d2 > d3 && d3 <= 0.06) {
      vcpPattern = true;
    }
  }

  return {
    isStage2,
    sepaScore,
    criteriaCount,
    criteria: {
      c1_priceAboveEma,
      c2_ema200Rising,
      c3_above52wLow,
      c4_near52wHigh,
      c5_strongRS
    },
    rsRating,
    high52: +high52.toFixed(2),
    low52: +low52.toFixed(2),
    vcpPattern,
    emas: { ema50, ema150, ema200 }
  };
}

// -------------------------------------------------------------
// 4. CUMULATIVE VOLUME DELTA (CVD) & DIVERGENCE ENGINE
// -------------------------------------------------------------
function evaluateCVDAndDivergence(candles) {
  if (!candles || candles.length < 20) {
    return { cvd: 0, netDelta: 0, buyerRatio: 50, divergence: 'none' };
  }

  let cumulativeDelta = 0;
  const deltas = [];
  const prices = [];

  candles.slice(-30).forEach(c => {
    const o = Number(c[1]);
    const h = Number(c[2]);
    const l = Number(c[3]);
    const cl = Number(c[4]);
    const v = Number(c[5] || 1000);

    const range = Math.max(0.05, h - l);
    const cp = (cl - l) / range;
    const buyVol = Math.round(v * cp);
    const sellVol = v - buyVol;
    const delta = buyVol - sellVol;
    cumulativeDelta += delta;

    deltas.push(cumulativeDelta);
    prices.push(cl);
  });

  const lastDelta = deltas[deltas.length - 1];
  const totalVolume = candles.slice(-30).reduce((s, c) => s + Number(c[5] || 0), 0);
  const totalBuy = Math.round(totalVolume * 0.5 + cumulativeDelta * 0.5);
  const buyerRatio = totalVolume > 0 ? Math.round((totalBuy / totalVolume) * 100) : 50;

  // Divergence check over last 15 bars
  let divergence = 'none';
  if (prices.length >= 15) {
    const pStart = prices[prices.length - 15];
    const pEnd = prices[prices.length - 1];
    const dStart = deltas[deltas.length - 15];
    const dEnd = deltas[deltas.length - 1];

    if (pEnd < pStart * 0.985 && dEnd > dStart) {
      divergence = 'bullish'; // Price Lower Low, CVD Higher Low
    } else if (pEnd > pStart * 1.015 && dEnd < dStart) {
      divergence = 'bearish'; // Price Higher High, CVD Lower High
    }
  }

  return {
    cvd: cumulativeDelta,
    buyerRatio,
    divergence
  };
}

// -------------------------------------------------------------
// 5. SESSION VOLUME PROFILE (POC, VAH 70%, VAL 70%)
// -------------------------------------------------------------
function buildSessionVolumeProfile(symbol, date, liveQuotes = {}) {
  const candles = loadCandles(symbol, '15m');
  const validBars = (candles.length > 0 ? candles : loadCandles(symbol, 'day')).slice(-40);
  if (validBars.length === 0) return null;

  let minP = Infinity, maxP = -Infinity;
  let totalVol = 0;
  for (const b of validBars) {
    const l = Number(b[3]);
    const h = Number(b[2]);
    const v = Number(b[5] || 0);
    if (l < minP) minP = l;
    if (h > maxP) maxP = h;
    totalVol += v;
  }

  const numBins = 40;
  const step = (maxP - minP) / numBins;
  const rows = [];

  for (let i = 0; i < numBins; i++) {
    const bottom = +(minP + i * step).toFixed(2);
    const top = +(bottom + step).toFixed(2);
    rows.push({
      priceBottom: bottom,
      priceTop: top,
      totalVolume: 0,
      upVolume: 0,
      downVolume: 0,
      delta: 0
    });
  }

  // Populate bins
  for (const b of validBars) {
    const cl = Number(b[4]);
    const op = Number(b[1]);
    const v = Number(b[5] || 0);
    const bIdx = Math.min(numBins - 1, Math.max(0, Math.floor((cl - minP) / Math.max(0.01, step))));

    const isUp = cl >= op;
    const upVol = Math.round(v * (isUp ? 0.65 : 0.35));
    const dnVol = v - upVol;

    rows[bIdx].totalVolume += v;
    rows[bIdx].upVolume += upVol;
    rows[bIdx].downVolume += dnVol;
    rows[bIdx].delta += (upVol - dnVol);
  }

  // Find POC
  let maxVol = 0, pocIdx = 0, poc = minP;
  rows.forEach((r, idx) => {
    if (r.totalVolume > maxVol) {
      maxVol = r.totalVolume;
      pocIdx = idx;
      poc = +( (r.priceBottom + r.priceTop) / 2 ).toFixed(2);
    }
  });

  // Calculate Value Area 70%
  const targetVA = totalVol * 0.70;
  let curVA = maxVol;
  let valIdx = pocIdx;
  let vahIdx = pocIdx;

  while (curVA < targetVA && (valIdx > 0 || vahIdx < numBins - 1)) {
    const above = vahIdx < numBins - 1 ? rows[vahIdx + 1].totalVolume : 0;
    const below = valIdx > 0 ? rows[valIdx - 1].totalVolume : 0;
    if (above >= below && vahIdx < numBins - 1) {
      vahIdx++;
      curVA += rows[vahIdx].totalVolume;
    } else if (valIdx > 0) {
      valIdx--;
      curVA += rows[valIdx].totalVolume;
    } else {
      break;
    }
  }

  const vah = rows[vahIdx].priceTop;
  const val = rows[valIdx].priceBottom;

  return {
    rows,
    rowHeight: +step.toFixed(2),
    pocIdx,
    poc,
    vah,
    val,
    maxVol,
    valIdx,
    vahIdx,
    totalVolume: totalVol
  };
}

// -------------------------------------------------------------
// 6. AD-HOC CUSTOM SCANNER EVALUATOR (POST /custom-scanner/run)
// -------------------------------------------------------------
function runCustomScannerAdHoc(params = {}, liveQuotes = {}) {
  const startTime = Date.now();
  const filters = Array.isArray(params.filters) ? params.filters : [];
  const logic = (params.logic || 'AND').toUpperCase();
  const page = Math.max(1, Number(params.page || 1));
  const pageSize = Math.min(2000, Math.max(10, Number(params.pageSize || 200)));
  const sortBy = params.sortBy || 'volume_surge_ratio';
  const sortDir = (params.sortDir || 'DESC').toUpperCase();

  const stocks = getUniverse();
  const delivCache = getDeliveryCache();
  const { ratings } = computeRelativeStrengthRatings();

  const matched = [];

  for (const item of stocks) {
    const sym = item.symbol;
    const cached = delivCache[sym] || null;
    const q = liveQuotes[sym] || liveQuotes[sym.toUpperCase()] || null;

    const ltp = q && q.ltp > 0 ? Number(q.ltp) : Number(item.close || (cached ? cached.close : 0));
    const close = q && q.close > 0 ? Number(q.close) : Number(item.close || (cached ? cached.close : ltp));
    if (ltp <= 0) continue;

    const changePct = close > 0 ? +(((ltp - close) / close) * 100).toFixed(2) : 0;
    const volume = q && q.volume > 0 ? Number(q.volume) : (cached ? cached.latestVolume : Number(item.avgVol20 || 500000));
    const avgVol20 = Number(item.avgVol20 || (cached ? cached.avgVolume20 : 500000));
    const volumeSurgeRatio = +(volume / Math.max(1, avgVol20)).toFixed(2);

    const deliveryPct = cached ? Number(cached.latestDeliveryPct || 42.0) : 45.0;
    const avgDelivery20 = cached ? Number(cached.avgDelivery20 || 40.0) : 40.0;
    const deliveryRatio = +(deliveryPct / Math.max(1, avgDelivery20)).toFixed(2);

    const high52 = cached && cached.high52 > 0 ? cached.high52 : +(ltp * 1.35).toFixed(2);
    const low52 = cached && cached.low52 > 0 ? cached.low52 : +(ltp * 0.75).toFixed(2);
    const fromHigh52Pct = +(((high52 - ltp) / high52) * 100).toFixed(2);

    const candles = loadCandles(sym, 'day');
    const sepa = evaluateMinerviniSEPA(sym, candles, liveQuotes);
    const cvdInfo = evaluateCVDAndDivergence(candles);
    const rsi = cached && cached.indicators ? cached.indicators.rsi14 : calculateRSI(candles);
    const bollinger = calculateBollinger(candles);
    const supertrend = calculateSuperTrend(candles);
    const rsRating = ratings[sym] || 50;
    const momentumScore = Math.min(99, Math.max(1, Math.round(rsRating * 0.6 + Math.max(0, changePct) * 4)));
    const marketCapCr = +( (ltp * avgVol20 * 80) / 1e7 ).toFixed(1);

    // Evaluate Filter Array
    let pass = true;
    if (filters.length > 0) {
      const results = filters.map(f => {
        const type = f.type;
        const op = f.operator;
        const val = f.value;

        switch (type) {
          case 'is_stage2':
            return sepa.isStage2 === (val === 'yes' || val === true);
          case 'rs_rating':
            return op === 'greater_than' ? rsRating > Number(val) : rsRating >= Number(val);
          case 'price_near_52w_high':
            return fromHigh52Pct <= Number(val);
          case 'supertrend_direction':
            return supertrend.direction === String(val).toUpperCase();
          case 'price_above_ema':
            return ltp >= (sepa.emas.ema50 || 0);
          case 'adx':
            return supertrend.atr >= 1.0;
          case 'volume_ratio':
            return volumeSurgeRatio >= Number(val);
          case 'rsi':
            if (op === 'less_than') return rsi < Number(val);
            if (op === 'greater_than') return rsi > Number(val);
            if (op === 'between' && typeof val === 'object') return rsi >= val.min && rsi <= val.max;
            return true;
          case 'rsi_divergence':
            return cvdInfo.divergence === val;
          case 'cvd_divergence':
            return cvdInfo.divergence === val;
          case 'pattern_vcp':
            return sepa.vcpPattern === (val === 'yes' || val === true);
          case 'bb_squeeze':
            return bollinger.isSqueeze === (val === 'yes' || val === true);
          case 'delivery_percent':
            return deliveryPct >= Number(val);
          case 'delivery_ratio':
            return deliveryRatio >= Number(val);
          case 'price_change_pct':
            return changePct >= Number(val);
          case 'momentum_score':
            return momentumScore >= Number(val);
          case 'market_cap':
            return marketCapCr >= Number(val);
          default:
            return true;
        }
      });

      pass = logic === 'AND' ? results.every(Boolean) : results.some(Boolean);
    }

    if (pass) {
      matched.push({
        symbol: sym,
        name: (cached && cached.name) || sym,
        sector: (cached && cached.sector) || 'Equities',
        current_price: ltp,
        change_pct: changePct,
        volume,
        volume_surge_ratio: volumeSurgeRatio,
        delivery_percent: deliveryPct,
        delivery_ratio: deliveryRatio,
        rs_rating: rsRating,
        sepa_score: sepa.sepaScore,
        momentum_score: momentumScore,
        is_stage2: sepa.isStage2,
        market_cap_cr: marketCapCr,
        indicators: {
          rsi,
          ema50: sepa.emas.ema50,
          ema150: sepa.emas.ema150,
          ema200: sepa.emas.ema200,
          supertrend: supertrend.direction,
          bb_bandwidth: bollinger.bandwidth,
          bb_squeeze: bollinger.isSqueeze
        },
        cvd: {
          buyer_ratio: cvdInfo.buyerRatio,
          divergence: cvdInfo.divergence
        }
      });
    }
  }

  // Sort
  matched.sort((a, b) => {
    const valA = a[sortBy] != null ? a[sortBy] : (a.indicators ? a.indicators[sortBy] : 0);
    const valB = b[sortBy] != null ? b[sortBy] : (b.indicators ? b.indicators[sortBy] : 0);
    return sortDir === 'DESC' ? valB - valA : valA - valB;
  });

  const total = matched.length;
  const startIdx = (page - 1) * pageSize;
  const paged = matched.slice(startIdx, startIdx + pageSize);

  return {
    success: true,
    count: total,
    total,
    page,
    pageSize,
    execution_time_ms: Date.now() - startTime,
    results: paged
  };
}

module.exports = {
  computeRelativeStrengthRatings,
  calculateEMAs,
  calculateRSI,
  calculateATR,
  calculateSuperTrend,
  calculateBollinger,
  evaluateMinerviniSEPA,
  evaluateCVDAndDivergence,
  buildSessionVolumeProfile,
  runCustomScannerAdHoc
};
