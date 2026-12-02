'use strict';

/**
 * common/market/angelMultiFeedManager.js
 *
 * Orchestrates Angel One's 3 concurrent WebSocket 2.0 streaming connections:
 * - Socket 0 (ws_indices_scalp): Spot Indices (NIFTY, BANKNIFTY, SENSEX) & High-frequency Scalpers
 * - Socket 1 (ws_options_strangle): F&O Derivative Options (NSE_FO) - All 4 legs for NIFTY & BANKNIFTY
 * - Socket 2 (ws_universe_catalysts): Stock Universe (NSE_CM) & Live Breaking News Catalysts
 *
 * Provides sub-millisecond in-memory quote dispatch and real-time Strangle MTM calculation
 * eliminating all REST polling delay and multi-second UI lag.
 */

const fs = require('fs');
const path = require('path');
const { MODE, EXCHANGE_TYPE } = require('../../angelone/marketFeed');
const SYMBOL_TOKEN_MAP = require('../../symbol_token_map');

const TOKEN_SYMBOL_MAP = {};
for (const [sym, tok] of Object.entries(SYMBOL_TOKEN_MAP)) {
  if (sym && tok) TOKEN_SYMBOL_MAP[String(tok)] = sym;
}

// In-memory single source of truth for 09:20 strangle tracker
let _liveStrangleTracker = null;
const _strangleTokenMap = new Map(); // tokenStr -> { indexKey, legKey, isSold, lotSize }
let _saveStrangleTimer = null;
let _trackerFileMtime = 0;
let _angelInstance = null;
const _subscribedStockTokens = new Set();

function subscribeStockSymbols(symbols = []) {
  if (!_angelInstance || !Array.isArray(symbols) || symbols.length === 0) return;
  const newTokens = [];
  for (const sym of symbols) {
    if (!sym) continue;
    const cleanSym = String(sym).replace('-EQ', '').trim().toUpperCase();
    const tok = SYMBOL_TOKEN_MAP[cleanSym];
    if (tok) {
      const tokStr = String(tok);
      TOKEN_SYMBOL_MAP[tokStr] = cleanSym;
      if (!_subscribedStockTokens.has(tokStr)) {
        _subscribedStockTokens.add(tokStr);
        newTokens.push(tokStr);
      }
    }
  }
  if (newTokens.length > 0) {
    try {
      _angelInstance.subscribeLiveAngel(newTokens, {
        exchangeType: EXCHANGE_TYPE.NSE_CM,
        mode: MODE.QUOTE,
        correlationId: 'cat_universe',
        socketIndex: 2
      });
      console.log('[angelMultiFeedManager] Subscribed ' + newTokens.length + ' stock tokens to WebSocket 2:', newTokens.slice(0, 10));
    } catch (err) {
      console.warn('[angelMultiFeedManager] Dynamic stock subscribe error:', err.message);
    }
  }
}

// Paths
const TRACKER_PATH = path.join(__dirname, '..', '..', 'data', 'options', 'live_strangle_tracker.json');
const CALLS_PATH = path.join(__dirname, '..', '..', 'data', 'options', 'live_strangle_calls.json');

/**
 * Load or initialize the in-memory strangle tracker and build token lookup map
 */
function loadStrangleTracker() {
  // IN-MEMORY TICKS BEAT THE LAST SAVED FILE. Every board request calls this, and it
  // used to re-read the JSON and overwrite the tracker the option WebSocket had just
  // updated â€” so the LTP on screen was whatever the 400ms debounced save last wrote
  // instead of the tick that arrived 50ms ago. The file is now re-read only when it
  // really changed on disk (e.g. the 09:20 engine writing the entry), and our own saves
  // update the stamp so they can never rewind a fresher in-memory state.
  let mtime = 0;
  try { mtime = fs.statSync(TRACKER_PATH).mtimeMs || 0; } catch (_) {}
  if (_liveStrangleTracker && mtime && mtime === _trackerFileMtime) {
    return _liveStrangleTracker;
  }
  try {
    if (mtime) {
      _liveStrangleTracker = JSON.parse(fs.readFileSync(TRACKER_PATH, 'utf8'));
    }
  } catch (err) {
    console.warn('[angelMultiFeedManager] Failed to read tracker json:', err.message);
  }
  _trackerFileMtime = mtime;

  // Fallback or backfill tokens from live_strangle_calls.json if needed
  let callsData = null;
  try {
    if (fs.existsSync(CALLS_PATH)) {
      callsData = JSON.parse(fs.readFileSync(CALLS_PATH, 'utf8'));
    }
  } catch (_) {}

  _strangleTokenMap.clear();

  if (_liveStrangleTracker) {
    for (const idxKey of ['nifty', 'bankNifty']) {
      const idx = _liveStrangleTracker[idxKey];
      if (!idx) continue;
      const lot = idx.lotSize || (idxKey === 'nifty' ? 65 : 30);

      if (idx.callLeg && idx.callLeg.token) {
        _strangleTokenMap.set(String(idx.callLeg.token), { indexKey: idxKey, legKey: 'callLeg', isSold: true, lotSize: lot });
      }
      if (idx.putLeg && idx.putLeg.token) {
        _strangleTokenMap.set(String(idx.putLeg.token), { indexKey: idxKey, legKey: 'putLeg', isSold: true, lotSize: lot });
      }
      if (idx.callHedge && idx.callHedge.token) {
        _strangleTokenMap.set(String(idx.callHedge.token), { indexKey: idxKey, legKey: 'callHedge', isSold: false, lotSize: lot });
      }
      if (idx.putHedge && idx.putHedge.token) {
        _strangleTokenMap.set(String(idx.putHedge.token), { indexKey: idxKey, legKey: 'putHedge', isSold: false, lotSize: lot });
      }
    }
  }

  if (global._lastLoggedLegTokenCount !== _strangleTokenMap.size) {
    global._lastLoggedLegTokenCount = _strangleTokenMap.size;
    console.log(`[angelMultiFeedManager] Registered ${_strangleTokenMap.size} option leg tokens for live WebSocket 2 tracking.`);
  }
  return _liveStrangleTracker;
}

/**
 * Schedule debounced atomic write to disk
 */
function debounceSaveTracker() {
  if (_saveStrangleTimer) return;
  _saveStrangleTimer = setTimeout(() => {
    _saveStrangleTimer = null;
    if (!_liveStrangleTracker) return;
    try {
      const tmpPath = TRACKER_PATH + '.' + process.pid + '.tmp';
      fs.writeFileSync(tmpPath, JSON.stringify(_liveStrangleTracker, null, 2), 'utf8');
      try {
        fs.renameSync(tmpPath, TRACKER_PATH);
      } catch (_) {
        // Fallback for Windows file lock
        try { fs.copyFileSync(tmpPath, TRACKER_PATH); fs.unlinkSync(tmpPath); } catch (_) {}
      }
      // Our own write must not be mistaken for an external update on the next read.
      try { _trackerFileMtime = fs.statSync(TRACKER_PATH).mtimeMs || _trackerFileMtime; } catch (_) {}
    } catch (_) {
      // In-memory state remains intact even if atomic file sync is temporarily busy
    }
  }, 400);
}

/**
 * Instantaneous in-memory update for option leg ticks
 */
function handleOptionTick(tokenStr, ltp) {
  if (!_liveStrangleTracker || !_strangleTokenMap.has(tokenStr)) return null;
  const meta = _strangleTokenMap.get(tokenStr);
  const idx = _liveStrangleTracker[meta.indexKey];
  if (!idx) return null;
  const leg = idx[meta.legKey];
  if (!leg) return null;

  const currentLtp = +Number(ltp).toFixed(1);
  leg.currentPrem = currentLtp;
  leg.ltp = currentLtp;
  const entry = Number(leg.entryPrem || leg.prem || 0);
  if (entry <= 0) {
    // Wait until entry price is locked at 09:20 before computing PnL / SL
    return _liveStrangleTracker;
  }

  // Institutional Combined Basket Stop-Loss (+35% of total sold entry premium)
  // In institutional options desks, short strangles are governed by the total basket premium,
  // preventing false double stop-outs on normal intraday whipsaws where one leg decays while the other expands.
  const cLeg = idx.callLeg;
  const pLeg = idx.putLeg;
  const cEntry = Number(cLeg?.entryPrem || cLeg?.prem || 0);
  const pEntry = Number(pLeg?.entryPrem || pLeg?.prem || 0);
  const soldEntryTotal = +(cEntry + pEntry).toFixed(1);
  const basketSlPts = +(soldEntryTotal * 1.35).toFixed(1);

  const cCur = Number(cLeg?.currentPrem ?? cEntry);
  const pCur = Number(pLeg?.currentPrem ?? pEntry);
  const soldCurTotal = +(cCur + pCur).toFixed(1);

  idx.soldEntryTotal = soldEntryTotal;
  idx.soldCurTotal = soldCurTotal;
  idx.basketSlPts = basketSlPts;

  // Basket Stop Loss: Triggers ONLY if total combined sold premium expands beyond +35%
  const basketSlHitNow = Boolean(soldEntryTotal > 0 && soldCurTotal >= basketSlPts);
  // LATCHED FOR THE SESSION. Measured 2026-11-19: the basket printed "Hit" at 13:55:37 IST
  // and "Not Hit" again 13s later as the premium wobbled around 1.35x. A stop you can
  // un-hit is not a stop, and the flip-flop reads on screen as the feed being broken.
  if (basketSlHitNow && !idx.basketSlHitAt) idx.basketSlHitAt = new Date().toISOString();
  const basketSlHit = basketSlHitNow || Boolean(idx.basketSlHitAt);
  idx.basketSlHit = basketSlHit;

  // Exchange lots from Angel's own master: NIFTY 65, BANKNIFTY 30. The old 25/15 fallbacks
  // were not even valid order quantities (a quantity must be a multiple of the lot).
  const lot = meta.lotSize || idx.lotSize || (meta.indexKey === 'nifty' ? 65 : 30);

  const cSl = +(cEntry * 1.25).toFixed(1);
  if (cLeg) {
    cLeg.sl = cSl;
    const isCallSlHit = Boolean(cLeg.slHit || (cEntry > 0 && cSl > 0 && cCur >= cSl) || basketSlHit);
    if (isCallSlHit) {
      cLeg.slHit = true;
      if (!cLeg.exitPrice) cLeg.exitPrice = cSl;
      if (!cLeg.slHitTime) cLeg.slHitTime = new Date().toISOString();
      cLeg.pnl = +((cEntry - Number(cLeg.exitPrice || cSl)) * lot).toFixed(1);
    } else {
      cLeg.slHit = false;
      cLeg.exitPrice = null;
      cLeg.slHitTime = null;
      cLeg.pnl = +((cEntry - cCur) * lot).toFixed(1);
    }
  }

  const pSl = +(pEntry * 1.25).toFixed(1);
  if (pLeg) {
    pLeg.sl = pSl;
    const isPutSlHit = Boolean(pLeg.slHit || (pEntry > 0 && pSl > 0 && pCur >= pSl) || basketSlHit);
    if (isPutSlHit) {
      pLeg.slHit = true;
      if (!pLeg.exitPrice) pLeg.exitPrice = pSl;
      if (!pLeg.slHitTime) pLeg.slHitTime = new Date().toISOString();
      pLeg.pnl = +((pEntry - Number(pLeg.exitPrice || pSl)) * lot).toFixed(1);
    } else {
      pLeg.slHit = false;
      pLeg.exitPrice = null;
      pLeg.slHitTime = null;
      pLeg.pnl = +((pEntry - pCur) * lot).toFixed(1);
    }
  }

  // Hedge wings (Bought Legs)
  if (idx.callHedge) {
    const chEntry = Number(idx.callHedge.entryPrem || idx.callHedge.prem || 0);
    const chCur = Number(idx.callHedge.currentPrem || chEntry);
    idx.callHedge.pnl = +((chCur - chEntry) * lot).toFixed(1);
  }
  if (idx.putHedge) {
    const phEntry = Number(idx.putHedge.entryPrem || idx.putHedge.prem || 0);
    const phCur = Number(idx.putHedge.currentPrem || phEntry);
    idx.putHedge.pnl = +((phCur - phEntry) * lot).toFixed(1);
  }

  // Recalculate 4-leg total basket P&L
  const pnlOf = (l) => {
    const v = Number(l && l.pnl);
    return Number.isFinite(v) ? v : 0;
  };
  const leg1Pnl = pnlOf(idx.callLeg);
  const leg2Pnl = pnlOf(idx.putLeg);
  const leg3Pnl = pnlOf(idx.callHedge);
  const leg4Pnl = pnlOf(idx.putHedge);
  idx.netPnl = +(leg1Pnl + leg2Pnl + leg3Pnl + leg4Pnl).toFixed(1);

  const soldPts = ((idx.callLeg?.entryPrem || 0) - (idx.callLeg?.currentPrem || 0)) +
                  ((idx.putLeg?.entryPrem || 0) - (idx.putLeg?.currentPrem || 0));
  const hedgePts = ((idx.callHedge?.currentPrem || 0) - (idx.callHedge?.entryPrem || 0)) +
                   ((idx.putHedge?.currentPrem || 0) - (idx.putHedge?.entryPrem || 0));
  idx.netPoints = +(soldPts + hedgePts).toFixed(1);

  const cap = meta.indexKey === 'nifty' ? 48500 : 55000;
  idx.roiPct = +((idx.netPnl / cap) * 100).toFixed(2);

  _liveStrangleTracker.lastUpdated = new Date().toISOString();
  const comb = Number(_liveStrangleTracker.nifty?.netPnl || 0) + Number(_liveStrangleTracker.bankNifty?.netPnl || 0);
  _liveStrangleTracker.combinedRunningPnl = Number.isFinite(comb) ? +comb.toFixed(1) : 0;
  _liveStrangleTracker.combinedPnl = _liveStrangleTracker.combinedRunningPnl;

  debounceSaveTracker();
  return _liveStrangleTracker;
}

/**
 * Configure all 3 WebSockets on the Angel One broker instance:
 * - Socket 0 (ws_indices_scalp): Spot Indices (NIFTY 50, BANKNIFTY, SENSEX)
 * - Socket 1 (ws_options_strangle): F&O Derivatives (NSE_FO) - Dedicated 100% to all 8 Strangle Legs
 * - Socket 2 (ws_universe_catalysts): Stock Universe (NSE_CM) - Dedicated to Catalyst & Watchlist Stocks
 */
function setupAngelMultiStream(angel, callbacks = {}) {
  if (!angel || typeof angel.subscribeLiveAngel !== 'function') {
    throw new Error('Valid Angel One broker instance required');
  }

  loadStrangleTracker();

  const optionTokens = Array.from(_strangleTokenMap.keys());
  console.log(`[angelMultiFeedManager] ðŸš€ Configuring Angel One 3 Dedicated WebSockets (Indices, ${optionTokens.length} Option Legs, Universe Stocks)`);

  // 1. DEDICATED WEBSOCKET 1 (Socket 0, ws_indices_scalp): Spot Indices ONLY
  try {
    angel.subscribeLiveAngel(['99926000', '99926009', '99919000', '58072'], {
      exchangeType: EXCHANGE_TYPE.NSE_CM,
      mode: MODE.QUOTE,
      correlationId: 'idx_spot',
      socketIndex: 0
    });
    console.log('[angelMultiFeedManager] âœ… WebSocket 1 (ws_indices_scalp): Subscribed NIFTY, BANKNIFTY, SENSEX & GIFTNIFTY Spot.');
  } catch (err0) {
    console.error('[angelMultiFeedManager] WebSocket 1 Spot subscribe error:', err0.message);
  }

  // 2. DEDICATED WEBSOCKET 2 (Socket 1, ws_options_strangle): All 8 Strangle Option Legs ONLY (staggered 600ms)
  setTimeout(() => {
    if (optionTokens.length > 0) {
      try {
        angel.subscribeLiveAngel(optionTokens, {
          exchangeType: EXCHANGE_TYPE.NSE_FO,
          mode: MODE.QUOTE,
          correlationId: 'opt_strangle',
          socketIndex: 1
        });
        console.log(`[angelMultiFeedManager] âœ… WebSocket 2 (ws_options_strangle): Subscribed ${optionTokens.length} Strangle Option Legs on Dedicated Options Feed.`);
      } catch (err1) {
        console.error('[angelMultiFeedManager] WebSocket 2 Options subscribe error:', err1.message);
      }
    }
  }, 600);

  _angelInstance = angel;

  // 3. DEDICATED WEBSOCKET 3 (Socket 2, ws_universe_catalysts): Equities Universe & News Catalysts (staggered 1200ms)
  setTimeout(() => {
    const stockSymbols = new Set([
      'DBL', 'DIACABS', 'JKCEMENT', 'VOLTAS', 'PNB',
      'RELIANCE', 'HDFCBANK', 'ICICIBANK', 'INFY', 'TCS', 'LT', 'SBIN', 'BHARTIARTL', 'KOTAKBANK',
      'COALINDIA', 'JWL', 'ARVIND', 'HFCL', 'TATATECH', 'ZOMATO', 'MCX', 'BLS', 'SYRMA', 'LTFOODS', 'DALBHARAT'
    ]);
    try {
      const top5File = path.join(__dirname, '..', '..', 'data', 'news', 'top5_catalysts_verified.json');
      if (fs.existsSync(top5File)) {
        const t5 = JSON.parse(fs.readFileSync(top5File, 'utf8'));
        for (const c of (t5.catalysts || [])) {
          if (c && c.symbol) stockSymbols.add(c.symbol.toUpperCase());
        }
      }
    } catch (_) {}
    try {
      const pmcFile = path.join(__dirname, '..', '..', 'data', 'news', 'pre_market_catalysts.json');
      if (fs.existsSync(pmcFile)) {
        const pmc = JSON.parse(fs.readFileSync(pmcFile, 'utf8'));
        const list = Array.isArray(pmc) ? pmc : Object.values(pmc);
        for (const c of list.slice(0, 100)) {
          if (c && c.symbol) stockSymbols.add(c.symbol.toUpperCase());
        }
      }
    } catch (_) {}
    subscribeStockSymbols(Array.from(stockSymbols));
  }, 1200);

  // =========================================================================
  // SUB-MILLISECOND DIRECT TICK DISPATCH FROM ALL 3 WEBSOCKETS (0ms latency to SSE)
  // =========================================================================
  angel.on('tick', (tick) => {
    if (!tick || !tick.token || !tick.lastTradedPrice) return;
    const tokenStr = String(tick.token);
    const ltp = tick.lastTradedPrice;

    // A. Strangle Option Leg (Dedicated WebSocket 2)
    if (_strangleTokenMap.has(tokenStr)) {
      const updatedTracker = handleOptionTick(tokenStr, ltp);
      if (callbacks.onOptionTick && updatedTracker) {
        callbacks.onOptionTick(tokenStr, tick, updatedTracker);
      }
      return;
    }

    // B. NIFTY 50 Spot (Dedicated WebSocket 1)
    if (tokenStr === '99926000') {
      if (_liveStrangleTracker && _liveStrangleTracker.nifty) {
        _liveStrangleTracker.nifty.currentSpot = ltp;
      }
      if (callbacks.onIndexTick) callbacks.onIndexTick('NIFTY', tick);
      return;
    }

    // C. BANKNIFTY Spot (Dedicated WebSocket 1)
    if (tokenStr === '99926009') {
      if (_liveStrangleTracker && _liveStrangleTracker.bankNifty) {
        _liveStrangleTracker.bankNifty.currentSpot = ltp;
      }
      if (callbacks.onIndexTick) callbacks.onIndexTick('BANKNIFTY', tick);
      return;
    }

    // C. SENSEX Spot (Dedicated WebSocket 1)
    if (tokenStr === '99919000') {
      if (callbacks.onIndexTick) callbacks.onIndexTick('SENSEX', tick);
      return;
    }

    // D. GIFT NIFTY Spot (Dedicated WebSocket 1)
    if (tokenStr === '58072') {
      if (callbacks.onIndexTick) callbacks.onIndexTick('GIFTNIFTY', tick);
      return;
    }

    // D. Equities Universe / Catalysts (Dedicated WebSocket 3)
    const sym = TOKEN_SYMBOL_MAP[tokenStr];
    if (sym && callbacks.onStockTick) {
      callbacks.onStockTick(sym, tick);
    }
  });
}

function getLiveStrangleTracker() {
  loadStrangleTracker();
  return _liveStrangleTracker;
}

module.exports = {
  loadStrangleTracker,
  setupAngelMultiStream,
  handleOptionTick,
  getLiveStrangleTracker,
  subscribeStockSymbols,
  TOKEN_SYMBOL_MAP
};


