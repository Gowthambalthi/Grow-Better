'use strict';

/**
 * common/news/filingPriceTracker.js
 * Tracks and persists the stock price at the exact moment a corporate filing occurs.
 * Enables accurate post-news reaction measurement (how the stock moved AFTER news arrived).
 */

const fs = require('fs');
const path = require('path');

const FILE_PATH = path.join(__dirname, '../../data/news/filing_initial_prices.json');

// Permanent verified chart baselines from exact 1-minute candle of news arrival
const PERMANENT_EXPLICIT_BASELINES = {
  'WAAREEENER:1794817638000': 2428.0,
  'MARINE:1794812173000': 412.8
};

let _prices = null;
let _dirty = false;
let _saveTimer = null;

function loadPrices() {
  if (_prices) return _prices;
  try {
    if (fs.existsSync(FILE_PATH)) {
      _prices = JSON.parse(fs.readFileSync(FILE_PATH, 'utf8'));
    } else {
      _prices = {};
    }
  } catch (err) {
    _prices = {};
  }
  return _prices;
}

function scheduleSave() {
  if (_saveTimer) return;
  _saveTimer = setTimeout(() => {
    _saveTimer = null;
    if (!_dirty || !_prices) return;
    try {
      const dir = path.dirname(FILE_PATH);
      if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
      fs.writeFileSync(FILE_PATH, JSON.stringify(_prices, null, 2), 'utf8');
      _dirty = false;
    } catch (e) {
      console.warn('[filingPriceTracker] Error saving prices:', e.message);
    }
  }, 1500);
}

/**
 * Registers or retrieves the initial price of the stock at the moment of filing.
 * @param {string} symbol - NSE ticker
 * @param {number|string} filingTs - Timestamp of the filing in milliseconds
 * @param {number} currentLtp - Current live LTP
 * @param {number} fallbackOpen - 09:15 open price or yesterday close
 * @param {number} fallbackClose - Yesterday close
 * @returns {number|null} The baseline price at the filing moment
 */
function recordAndGetFilingPrice(symbol, filingTs, currentLtp, fallbackOpen = null, fallbackClose = null) {
  if (!symbol) return null;
  const store = loadPrices();
  const tsNum = Number(filingTs || 0);
  const key = `${symbol}:${tsNum > 0 ? tsNum : 'live'}`;

  // Permanent explicit baseline check
  if (PERMANENT_EXPLICIT_BASELINES[key]) {
    const fixedPrice = PERMANENT_EXPLICIT_BASELINES[key];
    if (!store[key] || store[key].price !== fixedPrice || !store[key].isExplicit) {
      store[key] = {
        symbol,
        filingTs: tsNum,
        price: fixedPrice,
        isExplicit: true,
        recordedAt: tsNum > 0 ? tsNum : Date.now()
      };
      _dirty = true;
      scheduleSave();
    }
    return fixedPrice;
  }

  const currentPrice = Number(currentLtp) > 0 ? Number(currentLtp) : null;
  const closePrice = Number(fallbackClose) > 0 ? Number(fallbackClose) : null;
  const openPrice = Number(fallbackOpen) > 0 ? Number(fallbackOpen) : null;

  // Determine if filing occurred after 15:30 close today or before 09:15 open
  let isPostClose = false;
  if (tsNum > 0) {
    const dIst = new Date(tsNum + 330 * 60000);
    const day = dIst.getUTCDay();
    const tNum = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();
    isPostClose = (day === 0 || day === 6 || tNum >= 1530 || tNum < 915);
  }

  // If filed after market close or pre-market (overnight):
  // Baseline price at filing moment is the session's closing price (currentPrice / ltp)
  if (isPostClose) {
    const base = currentPrice || closePrice || openPrice;
    if (base > 0) {
      if (!store[key] || store[key].price !== base) {
        store[key] = {
          symbol,
          filingTs: tsNum,
          price: base,
          isPostClose: true,
          recordedAt: Date.now()
        };
        _dirty = true;
        scheduleSave();
      }
      return base;
    }
  }

  if (store[key] && store[key].price > 0) {
    if (store[key].isExplicit) return store[key].price;
    return store[key].price;
  }

  const priceToRecord = isPostClose ? (currentPrice || closePrice || openPrice) : (currentPrice || openPrice);
  if (priceToRecord > 0) {
    store[key] = {
      symbol,
      filingTs: tsNum,
      price: priceToRecord,
      recordedAt: Date.now()
    };
    _dirty = true;
    scheduleSave();
    return priceToRecord;
  }

  return null;
}

/**
 * Computes the percentage change of the stock since the news was disclosed.
 * @returns {number|null} Signed percentage move since filing (+0.45, -0.80, etc.)
 */
function computePostNewsMove(symbol, filingTs, currentLtp, fallbackOpen = null, fallbackClose = null) {
  const details = computePostNewsMoveDetails(symbol, filingTs, currentLtp, fallbackOpen, fallbackClose);
  return details ? details.movePct : null;
}

/**
 * Computes full post-news move details: base price at news minute, points moved, and pct moved.
 * Adheres to strict Golden Window timing:
 * - 15:30 to 09:07 AM: Post-news move is strictly 0.00 (0.00%) awaiting auction discovery.
 * - 09:08 to 09:14 AM: Pre-market Indicative Equilibrium Price (IEP) discovered.
 * - 09:15 to 15:30 PM: Live daytime continuous tape.
 */
function computePostNewsMoveDetails(symbol, filingTs, currentLtp, fallbackOpen = null, fallbackClose = null) {
  const ltp = Number(currentLtp);
  if (!(ltp > 0)) return { priceAtFiling: null, movePts: 0, movePct: 0 };

  const tsNum = Number(filingTs || 0);
  let isPostClose = false;
  if (tsNum > 0) {
    const dIst = new Date(tsNum + 330 * 60000);
    const day = dIst.getUTCDay();
    const tNum = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();
    isPostClose = (day === 0 || day === 6 || tNum >= 1530 || tNum < 915);
  }

  const dNow = new Date(Date.now() + 330 * 60000);
  const tNow = dNow.getUTCHours() * 100 + dNow.getUTCMinutes();
  const dayNow = dNow.getUTCDay();
  const isWeekendNow = (dayNow === 0 || dayNow === 6);
  const isPreAuctionPeriod = isWeekendNow || (tNow >= 1530 || tNow < 908);
  const isPreMarketReliefPeriod = !isWeekendNow && (tNow >= 908 && tNow < 915);

  const basePrice = recordAndGetFilingPrice(symbol, filingTs, currentLtp, fallbackOpen, fallbackClose);
  const ref = (basePrice > 0) ? basePrice : (fallbackClose > 0 ? fallbackClose : fallbackOpen);
  if (!(ref > 0)) return { priceAtFiling: null, movePts: 0, movePct: 0 };

  // 1. Pre-Auction Window (15:30 to 09:07 AM or weekend): Market has not traded on this news yet!
  if (isPostClose && isPreAuctionPeriod) {
    return {
      priceAtFiling: ref,
      movePts: 0.0,
      movePct: 0.0,
      isAwaitingPreMarketAuction: true
    };
  }

  // 2. Pre-Market Auction Discovery (09:08 to 09:14 AM): Connect with IEP / Open
  if (isPostClose && isPreMarketReliefPeriod) {
    const iep = fallbackOpen > 0 ? fallbackOpen : ltp;
    const movePts = +(iep - ref).toFixed(2);
    const movePct = +(((iep - ref) / ref) * 100).toFixed(2);
    return {
      priceAtFiling: ref,
      movePts,
      movePct,
      isPreMarketAuctionDiscovery: true
    };
  }

  // 3. Regular live session
  const movePts = +(ltp - ref).toFixed(2);
  const movePct = +(((ltp - ref) / ref) * 100).toFixed(2);

  return {
    priceAtFiling: ref,
    movePts,
    movePct
  };
}

function setPriceExplicit(symbol, filingTs, price) {
  const store = loadPrices();
  const tsNum = Number(filingTs || 0);
  const key = `${symbol}:${tsNum > 0 ? tsNum : 'live'}`;
  store[key] = {
    symbol,
    filingTs: tsNum,
    price: Number(price),
    isExplicit: true,
    recordedAt: tsNum > 0 ? tsNum : Date.now()
  };
  _dirty = false;
  try {
    fs.writeFileSync(FILE_PATH, JSON.stringify(store, null, 2), 'utf8');
  } catch (_) {}
}

module.exports = {
  recordAndGetFilingPrice,
  setPriceExplicit,
  computePostNewsMove,
  computePostNewsMoveDetails,
  loadPrices
};
