'use strict';

/**
 * common/market/giftNiftyFeed.js — GIFT NIFTY quote straight from giftnifty.org.
 *
 * WHY THIS EXISTS. The engine's only GIFT NIFTY source was Groww's
 * `__NEXT_DATA__` blob on /indices/global-indices/sgx-nifty. When that blob stops
 * being populated the header silently keeps the NIFTY quote, which reads on screen
 * as "GIFT NIFTY not live".
 *
 * giftnifty.org server-renders the quote, so one GET of the page carries the current
 * price, the day change and the previous close:
 *
 *   <div class="gn-price gn-mono">25,187.50</div>
 *   <div class="gn-chg gn-mono down">▼ −34.50 (−0.14%)</div>
 *   <dt class="gn-sans">Prev. close</dt><dd>25,222.00</dd>
 *   <time class="gn-mono" datetime="2026-11-18T17:18:39">18 Nov 2026, 17:18 IST</time>
 *
 * The change carries U+2212 MINUS, not an ASCII hyphen, so it has to be normalised
 * before parsing — a plain parseFloat would drop the sign and report a fall as a rise.
 *
 *   node -e "require('./common/market/giftNiftyFeed').fetchQuote().then(q=>console.log(q))"
 */

const axios = require('axios');

const URL = 'https://giftnifty.org/';
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36';
const TTL_MS = 900;           // 1s board refresh must not be served a stale cached quote
const ERROR_COOLDOWN_MS = 15000; // after a failure, stop hammering the page
const MIN_PLAUSIBLE = 10000;  // guards against an ad/placeholder number

let cache = { at: 0, quote: null, error: null, errorAt: 0 };
let inFlight = null;

function num(raw) {
  if (raw == null) return null;
  const t = String(raw)
    .replace(/[,\s\u20b9]/g, '')
    .replace(/[\u2212\u2013\u2014]/g, '-');   // U+2212 minus, en/em dash
  const v = parseFloat(t);
  return Number.isFinite(v) ? v : null;
}

function parse(html) {
  const priceM = html.match(/class="gn-price[^"]*"[^>]*>\s*([\d,]+\.\d+)/);
  const price = priceM ? num(priceM[1]) : null;
  if (!price || price < MIN_PLAUSIBLE) return null;

  let change = null;
  let changePct = null;
  const chgM = html.match(/class="gn-chg[^"]*"[^>]*>([\s\S]{0,160}?)</);
  if (chgM) {
    const pm = chgM[1].match(/([\u2212\u2013+-]?\s*[\d,]+\.\d+)\s*\(\s*([\u2212\u2013+-]?\s*[\d.]+)\s*%/);
    if (pm) {
      change = num(pm[1]);
      changePct = num(pm[2]);
    }
  }

  const stat = (label) => {
    const m = html.match(new RegExp('>' + label + '<\\/dt>\\s*<dd[^>]*>\\s*([\\d,]+\\.\\d+)', 'i'));
    return m ? num(m[1]) : null;
  };

  const prevClose = stat('Prev\\.\\s*close');
  const open = stat('Open');
  const high = stat('Day high');
  const low = stat('Day low');

  if (change == null && prevClose != null) change = +(price - prevClose).toFixed(2);
  if (changePct == null && prevClose != null) changePct = +(((price - prevClose) / prevClose) * 100).toFixed(2);

  const tM = html.match(/<time[^>]*datetime="([^"]+)"/);

  return {
    price,
    change: change == null ? 0 : change,
    changePct: changePct == null ? 0 : changePct,
    close: prevClose != null ? prevClose : (change == null ? price : +(price - change).toFixed(2)),
    prevClose,
    open,
    high,
    low,
    asOf: tM ? tM[1] : null,
    source: 'giftnifty.org',
    fetchedAt: Date.now()
  };
}

// SINGLE FLIGHT + BACKOFF. The board refresher asks for this every 500ms while the NSE
// socket is live. Without these two guards, a slow or blocking giftnifty.org turned that
// into ~16 overlapping 8s-timeout requests every second, and the whole server stalled
// (measured: /health answered one probe, then timed out for 8s+). One request is in the
// air at a time; after a failure the page is left alone for 15s.
async function fetchQuote() {
  if (cache.quote && Date.now() - cache.at < TTL_MS) return cache.quote;
  if (inFlight) return inFlight;
  if (cache.errorAt && Date.now() - cache.errorAt < ERROR_COOLDOWN_MS) return cache.quote;

  inFlight = (async () => {
    try {
      const r = await axios.get(URL, {
        headers: { 'User-Agent': UA, Accept: 'text/html,application/xhtml+xml' },
        timeout: 8000
      });
      const q = parse(String(r.data || ''));
      if (!q) throw new Error('gn-price not found in page');
      cache = { at: Date.now(), quote: q, error: null, errorAt: 0 };
      return q;
    } catch (e) {
      cache.error = e.message;
      cache.errorAt = Date.now();
      // Last good quote is better than making the header fall back to NIFTY, but never
      // invent a price: if nothing has ever parsed, the caller gets null.
      return cache.quote;
    } finally {
      inFlight = null;
    }
  })();
  return inFlight;
}

module.exports = { fetchQuote, parse, stats: () => ({ ...cache, ageMs: cache.at ? Date.now() - cache.at : null, inFlight: !!inFlight }) };
