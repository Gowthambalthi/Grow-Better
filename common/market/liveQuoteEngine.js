/**
 * common/market/liveQuoteEngine.js
 *
 * Clean, Fresh Real-Time Market Data Engine.
 * Direct Angel One SmartAPI Batch Quote Integration + Live Commodity Feeds.
 */

const axios = require('axios');
const fs = require('fs');
const path = require('path');
const angelAuth = require('../../angelone/auth');
const env = require('../../config/env');

const SYMBOL_TOKENS = {
  '99926000': { key: 'NIFTY', name: 'NIFTY 50' },
  '99926009': { key: 'BANKNIFTY', name: 'BANK NIFTY' },
  '99926037': { key: 'FINNIFTY', name: 'FIN NIFTY' },
  '99926074': { key: 'MIDCPNIFTY', name: 'MIDCAP NIFTY' },
  // INDIA VIX had NO token here, so the VIX tile could never receive a quote and
  // was showing the hardcoded 100 fallback instead. Token verified against Angel's
  // own OpenAPIScripMaster.json: {'token':'99926017','symbol':'India VIX','exch_seg':'NSE'}.
  '99926017': { key: 'INDIAVIX', name: 'INDIA VIX' },
  '99919000': { key: 'SENSEX', name: 'SENSEX' },
  '483079':   { key: 'GOLD', name: 'MCX GOLD' },
  '471725':   { key: 'SILVER', name: 'MCX SILVER' }
};

let cachedSession = null;
let cachedSessionAt = 0;

async function getAngelSession() {
  // JWTs expire — never trust a cached session older than 3 hours.
  if (cachedSession && cachedSession.jwtToken && (Date.now() - cachedSessionAt) < 3 * 3600e3) return cachedSession;
  cachedSession = null;
  try {
    const authRes = await angelAuth.login();
    if (authRes?.session) {
      cachedSession = authRes.session;
      cachedSessionAt = Date.now();
      return cachedSession;
    }
  } catch (e) {
    console.error('[liveQuoteEngine] Angel One login error:', e.message);
  }
  return null;
}

/**
 * Main function: Fetches live real-time quotes for all symbols.
 * Returns an array of symbol quote objects with exact LTP, change, changePct, and timestamp.
 */
async function fetchWatchlistQuotes(symbolKeys = ['NIFTY', 'BANKNIFTY', 'SENSEX', 'FINNIFTY', 'MIDCPNIFTY', 'GIFTNIFTY', 'GOLD', 'SILVER', 'CRUDEOIL', 'NATURALGAS']) {
  const result = {};
  const nowIso = new Date().toISOString();

  // NO PRE-FILLED PRICES. This used to seed every index with a hardcoded number
  // (NIFTY 24108.15, BANKNIFTY 57124.80, SENSEX 77098.23, ...) and a 100 fallback
  // for anything not listed, then label the lot `source: 'Live Feed'`. When the
  // Angel batch call below timed out (3.5s) those constants were handed to the
  // page AS a live feed — measured live: NIFTY was really 22579.25 while the
  // hardcoded "live" number said 24108.15, a 6.8% wrong level that looked live.
  // A missing quote now stays missing; the source says so plainly and the UI
  // shows a dash. Only the display NAME is still resolved here.
  const DISPLAY_NAMES = {
    MIDCPNIFTY: 'MIDCAP NIFTY',
    CRUDEOIL: 'MCX CRUDE',
    NATURALGAS: 'MCX NATGAS'
  };

  for (const k of symbolKeys) {
    result[k] = {
      symbol: k,
      name: DISPLAY_NAMES[k] || k,
      ltp: null,
      price: null,
      close: null,
      change: null,
      changePct: null,
      quote: null,
      source: 'no live quote yet',
      lastUpdated: nowIso
    };
  }

  // 1. Fetch Official Live Quotes via Angel One SmartAPI Batch Endpoint
  try {
    const session = await getAngelSession();
    if (session && session.jwtToken) {
      const batchUrl = 'https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/';
      const apiKey = (env.angel && typeof env.angel.apiKey === 'function' ? env.angel.apiKey() : env.angel?.apiKey) || process.env.ANGEL_API_KEY || '0de1184a7c9e9c11a1a6108562aeaf0bb810084fd173be4d';
      const aHeaders = {
        'Authorization': 'Bearer ' + session.jwtToken,
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'X-UserType': 'USER',
        'X-SourceID': 'WEB',
        'X-ClientLocalIP': '127.0.0.1',
        'X-ClientPublicIP': '127.0.0.1',
        'X-MACAddress': 'fe80::1',
        'X-PrivateKey': apiKey
      };

      const batchRes = await axios.post(batchUrl, {
        mode: 'FULL',
        exchangeTokens: {
          NSE: ['99926000', '99926009', '99926037', '99926074', '99926017'],
          BSE: ['99919000'],
          MCX: ['483079', '471725']
        }
      }, { headers: aHeaders, timeout: 2000 });

      const fetched = batchRes.data?.data?.fetched || [];
      for (const item of fetched) {
        const info = SYMBOL_TOKENS[item.symbolToken];
        if (info && result[info.key] && item.ltp != null) {
          const ltp = Number(item.ltp);
          const close = Number(item.close || ltp);
          const chg = item.netChange != null ? Number(item.netChange) : Number((ltp - close).toFixed(2));
          const chgPct = item.percentChange != null ? Number(item.percentChange) : (close > 0 ? Number(((chg / close) * 100).toFixed(2)) : 0);

          result[info.key].ltp = ltp;
          result[info.key].price = ltp;
          result[info.key].close = close;
          result[info.key].change = chg;
          result[info.key].changePct = chgPct;
          result[info.key].quote = { price: ltp, close, change: chg, changePct: chgPct };
          result[info.key].source = 'Angel One SmartAPI Live';
          result[info.key].lastUpdated = new Date().toISOString();
        }
      }
    }
  } catch (err) {
    if (err.response?.status === 401 || /token|session|auth/i.test(err.message)) {
      console.error('[liveQuoteEngine] Token expired, resetting session for next call...');
      cachedSession = null;
    } else {
      if (!global._lastAngelErrTime || Date.now() - global._lastAngelErrTime > 300000) {
        global._lastAngelErrTime = Date.now();
        console.error('[liveQuoteEngine] Angel One batch quote note (throttled):', err.message);
      }
    }
  }

  // 1b. Fallback for Major Indices if Angel One is unauthenticated / keys missing on cloud
  const needsIndexFallback = !result['NIFTY']?.ltp || !result['BANKNIFTY']?.ltp || !result['SENSEX']?.ltp;
  if (needsIndexFallback) {
    try {
      const YAHOO_INDICES = {
        NIFTY: '%5ENSEI',
        BANKNIFTY: '%5ENSEBANK',
        SENSEX: '%5EBSESN',
        INDIAVIX: '%5EINDIAVIX'
      };
      await Promise.all(Object.entries(YAHOO_INDICES).map(async ([key, ySym]) => {
        if (result[key] && !result[key].ltp) {
          try {
            const yRes = await axios.get(`https://query1.finance.yahoo.com/v8/finance/chart/${ySym}?interval=1d&range=1d`, {
              headers: { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)' },
              timeout: 5000
            });
            const meta = yRes.data?.chart?.result?.[0]?.meta;
            if (meta && meta.regularMarketPrice > 0) {
              const price = Number(meta.regularMarketPrice);
              const close = Number(meta.chartPreviousClose || meta.previousClose || price);
              const chg = Number((price - close).toFixed(2));
              const chgPct = close > 0 ? Number(((chg / close) * 100).toFixed(2)) : 0;
              result[key].ltp = price;
              result[key].price = price;
              result[key].close = close;
              result[key].change = chg;
              result[key].changePct = chgPct;
              result[key].quote = { price, close, change: chg, changePct: chgPct };
              result[key].source = 'Live Index Feed (Yahoo)';
              result[key].lastUpdated = new Date().toISOString();
            }
          } catch (_) {}
        }
      }));
    } catch (_) {}
  }

  // 2. GIFT NIFTY from giftnifty.org (server-rendered quote).
  // Groww's __NEXT_DATA__ blob above stopped carrying a price, and when it did the
  // header kept showing NIFTY under the GIFT NIFTY label - i.e. it looked "not live".
  try {
    const gn = await require('./giftNiftyFeed').fetchQuote();
    if (gn && gn.price > 10000 && result['GIFTNIFTY']) {
      result['GIFTNIFTY'].ltp = gn.price;
      result['GIFTNIFTY'].price = gn.price;
      result['GIFTNIFTY'].close = gn.close;
      result['GIFTNIFTY'].change = gn.change;
      result['GIFTNIFTY'].changePct = gn.changePct;
      result['GIFTNIFTY'].pChange = gn.changePct;
      result['GIFTNIFTY'].open = gn.open;
      result['GIFTNIFTY'].high = gn.high;
      result['GIFTNIFTY'].low = gn.low;
      result['GIFTNIFTY'].asOf = gn.asOf;
      result['GIFTNIFTY'].quote = { price: gn.price, close: gn.close, change: gn.change, changePct: gn.changePct };
      result['GIFTNIFTY'].source = 'giftnifty.org';
      result['GIFTNIFTY'].lastUpdated = new Date().toISOString();
    }
  } catch (gnErr) {
    if (!global._lastGnErrTime || Date.now() - global._lastGnErrTime > 300000) {
      global._lastGnErrTime = Date.now();
      console.error('[liveQuoteEngine] giftnifty.org feed note (throttled):', gnErr.message);
    }
  }

  // 3. Fallback only: Groww's SGX-Nifty page, used when the site feed gave nothing.
  const _needGift = () => !(result['GIFTNIFTY'] && Number(result['GIFTNIFTY'].price) > 10000);
  try {
    if (!_needGift()) throw Object.assign(new Error('skipped: giftnifty.org already supplied the quote'), { _skip: true });
    const uHeaders = { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36' };
    const gRes = await axios.get('https://groww.in/indices/global-indices/sgx-nifty', { headers: uHeaders, timeout: 1000 });
    const html = gRes.data;

    const scriptMatches = html.match(/<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)<\/script>/);
    if (scriptMatches && result['GIFTNIFTY']) {
      const data = JSON.parse(scriptMatches[1]);
      const pd = data.props?.pageProps?.globalIndicesData?.priceData;
      if (pd && pd.value > 10000) {
        const price = Number(pd.value);
        const change = pd.dayChange != null ? Number(pd.dayChange) : 0;
        const changePct = pd.dayChangePerc != null ? Number(pd.dayChangePerc) : 0;
        const close = pd.close != null ? Number(pd.close) : Number((price - change).toFixed(2));

        result['GIFTNIFTY'].ltp = price;
        result['GIFTNIFTY'].price = price;
        result['GIFTNIFTY'].close = close;
        result['GIFTNIFTY'].change = change;
        result['GIFTNIFTY'].changePct = changePct;
        result['GIFTNIFTY'].quote = { price, close, change, changePct };
        result['GIFTNIFTY'].source = 'Groww Live GIFT NIFTY';
        result['GIFTNIFTY'].lastUpdated = new Date().toISOString();
      }
    }
  } catch (gErr) {
    if (gErr && gErr._skip) { /* giftnifty.org already answered */ }
    else if (!global._lastGrowwErrTime || Date.now() - global._lastGrowwErrTime > 300000) {
      global._lastGrowwErrTime = Date.now();
      console.error('[liveQuoteEngine] Groww GIFT NIFTY live fetch note (throttled):', gErr.message);
    }
  }

  return symbolKeys.map(k => result[k]).filter(Boolean);
}

/**
 * SYMBOL -> NSE TOKEN, from the local price corpus.
 *
 * WHY THIS FALLBACK EXISTS. fetchStockQuotes resolved every token through
 * angelInstruments, which is refreshed once at server start and can fail to load
 * (observed: "stream has been aborted"). When it did, EVERY quote came back {} —
 * no error, no log — and the news panel showed "-" beside a lean instead of
 * "already moved +3.2%, SKIP". The corpus already stores each symbol token, so a
 * missing master degrades to a corpus lookup rather than to silence.
 */
let _corpusTokens = null;
function corpusToken(sym) {
  if (!_corpusTokens) _corpusTokens = new Map();
  if (_corpusTokens.has(sym)) return _corpusTokens.get(sym);
  let tok = null;
  for (const dir of [
    path.join(__dirname, '..', '..', 'data', 'ohlcv_1m_full'),
    path.join(__dirname, '..', '..', 'data', 'ohlcv_1m'),
    path.join(__dirname, '..', '..', 'data', 'ohlcv'),
  ]) {
    try {
      const j = JSON.parse(fs.readFileSync(path.join(dir, sym + '.json'), 'utf8'));
      if (j && j.token) { tok = String(j.token); break; }
    } catch (e) { /* next source */ }
  }
  _corpusTokens.set(sym, tok);
  return tok;
}

/**
 * Dynamic Multi-Source Live Stock Quote Fetcher
 * Tries Angel One SmartAPI first -> Backup to Yahoo Finance NSE feed.
 */
async function fetchStockQuotes(symbolList = []) {
  const quotesMap = {};
  if (!Array.isArray(symbolList) || symbolList.length === 0) return quotesMap;

  const cleanSymbols = Array.from(new Set(symbolList.map(s => (s || '').replace('-EQ', '').trim().toUpperCase()))).filter(Boolean);
  const uHeaders = { 'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36' };

  // 1. Try Angel One SmartAPI Live Quote Fetch
  try {
    const session = await getAngelSession();
    if (session && session.jwtToken) {
      const angelInstruments = require('../instruments/angelInstruments');
      const tokensByExch = {};
      const tokenToSymbol = {};

      for (const cleanSym of cleanSymbols) {
        let rec;
        try {
          rec = angelInstruments.findEquity(cleanSym, 'NSE') || angelInstruments.findEquity(cleanSym, 'BSE');
        } catch (e) {}
        if (rec) {
          (tokensByExch[rec.exch_seg] ||= []).push(rec.token);
          tokenToSymbol[`${rec.exch_seg}:${rec.token}`] = cleanSym;
        } else {
          // The instrument master is not always loaded (it is refreshed once at
          // start and its fetch can fail). Without this, one missing master meant
          // every quote silently empty and the "already moved?" check had nothing
          // to compare — the trader then saw an UP lean on a stock already up 3%.
          const tok = corpusToken(cleanSym);
          if (tok) {
            (tokensByExch.NSE ||= []).push(tok);
            tokenToSymbol[`NSE:${tok}`] = cleanSym;
          }
        }
      }

      if (Object.keys(tokensByExch).length > 0) {
        const batchUrl = 'https://apiconnect.angelone.in/rest/secure/angelbroking/market/v1/quote/';
        const apiKey = (env.angel && typeof env.angel.apiKey === 'function' ? env.angel.apiKey() : env.angel?.apiKey) || process.env.ANGEL_API_KEY || '0de1184a7c9e9c11a1a6108562aeaf0bb810084fd173be4d';
        const aHeaders = {
          'Authorization': 'Bearer ' + session.jwtToken,
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          'X-UserType': 'USER',
          'X-SourceID': 'WEB',
          'X-ClientLocalIP': '127.0.0.1',
          'X-ClientPublicIP': '127.0.0.1',
          'X-MACAddress': 'fe80::1',
          'X-PrivateKey': apiKey
        };

        // Angel One SmartAPI batch quote allows max 50 tokens per call.
        // Chunk tokens into batches of up to 40 per request so large universes never fail.
        const tokenChunks = [];
        let curChunk = {};
        let curCount = 0;
        for (const [exch, toks] of Object.entries(tokensByExch)) {
          for (const tok of toks) {
            (curChunk[exch] ||= []).push(tok);
            curCount++;
            if (curCount >= 40) {
              tokenChunks.push(curChunk);
              curChunk = {};
              curCount = 0;
            }
          }
        }
        if (curCount > 0) tokenChunks.push(curChunk);

        for (const chunk of tokenChunks) {
          try {
            const batchRes = await axios.post(batchUrl, { mode: 'FULL', exchangeTokens: chunk }, { headers: aHeaders, timeout: 8000 });
            const fetched = batchRes.data?.data?.fetched || [];

            for (const item of fetched) {
              const token = item.symbolToken || item.symboltoken;
              const exch = item.exchange || item.exch_seg || 'NSE';
              const sym = tokenToSymbol[`${exch}:${token}`];
              if (sym && item.ltp != null) {
                const ltp = Number(item.ltp);
                const close = item.close != null ? Number(item.close) : ltp;
                const chg = item.netChange != null ? Number(item.netChange) : Number((ltp - close).toFixed(2));
                const chgPct = item.percentChange != null ? Number(item.percentChange) : (close > 0 ? Number(((chg / close) * 100).toFixed(2)) : 0);
                const dayOpen = item.open != null && isFinite(item.open) ? Number(item.open) : null;
                const dayHigh = item.high != null && isFinite(item.high) ? Number(item.high) : null;
                const dayLow = item.low != null && isFinite(item.low) ? Number(item.low) : null;
                const dayVolume = item.tradeVolume != null && isFinite(item.tradeVolume) ? Number(item.tradeVolume) : (item.volume != null && isFinite(item.volume) ? Number(item.volume) : null);
                const dayTurnover = item.totTradedVal != null && isFinite(item.totTradedVal) ? Number(item.totTradedVal) : null;
                const totBuy = Number(item.totalBuyQuantity || item.totBuyQuan || (item.depth?.buy ? item.depth.buy.reduce((a, b) => a + Number(b.quantity || 0), 0) : 0));
                const totSell = Number(item.totalSellQuantity || item.totSellQuan || (item.depth?.sell ? item.depth.sell.reduce((a, b) => a + Number(b.quantity || 0), 0) : 0));
                const bDelta = (totBuy > 0 || totSell > 0) ? (totBuy - totSell) : 0;
                quotesMap[sym] = {
                  ltp, close, open: dayOpen, high: dayHigh, low: dayLow,
                  volume: dayVolume, turnover: dayTurnover,
                  totalBuyQty: totBuy, totalSellQty: totSell, buyerDelta: bDelta,
                  change: chg, changePct: chgPct, source: 'Angel One SmartAPI',
                };
              }
            }
          } catch (_) {}
        }
      }
    }
  } catch (err) {
    console.error('[liveQuoteEngine] Angel One stock quote fetch note:', err.message);
  }

  // 2. Backup to Yahoo Finance for any symbols missing from Angel One
  const missing = cleanSymbols.filter(s => !quotesMap[s] || quotesMap[s].ltp <= 0);
  if (missing.length > 0) {
    try {
      const batchSize = 25;
      for (let i = 0; i < missing.length; i += batchSize) {
        const batch = missing.slice(i, i + batchSize);
        await Promise.all(batch.map(async (sym) => {
          try {
            const url = `https://query1.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(sym)}.NS?interval=1m&range=1d`;
            const yRes = await axios.get(url, { headers: uHeaders, timeout: 3500 });
            const meta = yRes.data?.chart?.result?.[0]?.meta;
            if (meta && meta.regularMarketPrice > 0) {
              const ltp = Number(meta.regularMarketPrice);
              const close = Number(meta.chartPreviousClose || meta.previousClose || ltp);
              const chg = Number((ltp - close).toFixed(2));
              const chgPct = close > 0 ? Number(((chg / close) * 100).toFixed(2)) : 0;
              quotesMap[sym] = {
                ltp,
                close,
                open: Number(meta.regularMarketOpen || close),
                high: Number(meta.regularMarketDayHigh || ltp),
                low: Number(meta.regularMarketDayLow || ltp),
                volume: Number(meta.regularMarketVolume || 0),
                turnover: null,
                change: chg,
                changePct: chgPct,
                source: 'Yahoo Finance Live'
              };
            }
          } catch (_) {}
        }));
      }
    } catch (_) {}
  }

  return quotesMap;
}

/**
 * Drop the cached Angel session so the next getAngelSession() does a fresh
 * TOTP login. Used by the tickBoard feed watchdog: when the WebSocket has
 * been reconnecting with a stale/invalidated JWT, the REST path shares the
 * same cached session, so one invalidation heals both paths.
 */
function invalidateAngelSession() {
  cachedSession = null;
  cachedSessionAt = 0;
}

module.exports = {
  fetchWatchlistQuotes,
  fetchStockQuotes,
  getAngelSession,   // shared live session — tickBoard reuses it instead of a second TOTP login
  invalidateAngelSession
};
