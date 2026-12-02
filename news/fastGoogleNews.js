'use strict';

/**
 * common/news/fastGoogleNews.js — FAST REAL-TIME GOOGLE NEWS HARVESTER
 *
 * Pulls live breaking market news from Google News RSS for Indian equities.
 * Runs on a lightweight periodic loop (every 3 minutes), extracts ticker symbols,
 * classifies materiality, and appends fresh stories to data/news/flash.jsonl.
 */

const fs = require('fs');
const path = require('path');
const Parser = require('rss-parser');
const flashNews = require('./flashNews');

const parser = new Parser({
  customFields: { item: [['source', 'source'], ['description', 'desc']] },
  timeout: 12000,
});

const QUERIES = [
  'NSE results OR quarterly profit OR revenue when:2h',
  'NSE order win OR contract award OR acquisition when:2h',
  'NSE dividend OR bonus issue OR share buyback when:2h',
];

// Pre-load known symbol list for fast regex matching
let _knownSymbols = null;
function getKnownSymbols() {
  if (_knownSymbols) return _knownSymbols;
  try {
    const symMapPath = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'symbol_token_map.json');
    if (fs.existsSync(symMapPath)) {
      const data = JSON.parse(fs.readFileSync(symMapPath, 'utf8'));
      _knownSymbols = new Set(Object.keys(data).map(s => s.toUpperCase()));
    }
  } catch (_) {}
  if (!_knownSymbols || _knownSymbols.size === 0) {
    _knownSymbols = new Set([
      'RELIANCE', 'TCS', 'INFY', 'HDFCBANK', 'ICICIBANK', 'SBIN', 'BHARTIARTL',
      'MARUTI', 'TRENT', 'ADANIENT', 'ADANIPORTS', 'HAL', 'BEL', 'LT', 'TITAN',
      'BAJFINANCE', 'TATAMOTORS', 'JSWINFRA', 'INDIAMART', 'SIYSIL', 'SIEMENS',
      'ABB', 'POWERGRID', 'NTPC', 'COALINDIA', 'ITC', 'HINDUNILVR', 'SUNPHARMA'
    ]);
  }
  return _knownSymbols;
}

/**
 * Extracts candidate NSE symbol from a headline string.
 */
function extractSymbol(title, desc) {
  const text = `${title} ${desc || ''}`.toUpperCase();
  const known = getKnownSymbols();

  // 1. Direct word match against known symbols
  const words = text.replace(/[^A-Z0-9\s]/g, ' ').split(/\s+/);
  for (const w of words) {
    if (w.length >= 3 && known.has(w)) {
      return w;
    }
  }

  // 2. Parentheses match like (TATAMOTORS) or (NSE: INFY)
  const parenMatch = /\((?:NSE:\s*)?([A-Z0-9_-]{3,15})\)/i.exec(text);
  if (parenMatch && known.has(parenMatch[1].toUpperCase())) {
    return parenMatch[1].toUpperCase();
  }

  return null;
}

/**
 * Classifies headline into a materiality category.
 */
function classifyMateriality(title) {
  const t = String(title || '').toLowerCase();
  if (t.includes('result') || t.includes('profit') || t.includes('loss') || t.includes('q2') || t.includes('q3') || t.includes('quarter')) {
    return 'RESULTS';
  }
  if (t.includes('order') || t.includes('contract') || t.includes('bag') || t.includes('award')) {
    return 'ORDER';
  }
  if (t.includes('dividend') || t.includes('bonus') || t.includes('buyback') || t.includes('split')) {
    return 'CAPITAL';
  }
  if (t.includes('acquisition') || t.includes('acquire') || t.includes('merger') || t.includes('stake')) {
    return 'CORPORATE_ACTION';
  }
  if (t.includes('fraud') || t.includes('raid') || t.includes('sebi') || t.includes('penalty') || t.includes('inquiry')) {
    return 'RISK';
  }
  return 'OTHER';
}

const seenGuids = new Set();

/**
 * Fetches the latest breaking news from Google News RSS.
 * @returns {Promise<Array>} Array of parsed news items
 */
async function fetchBreakingGoogleNews() {
  const items = [];
  const now = Date.now();

  for (const q of QUERIES) {
    try {
      const url = `https://news.google.com/rss/search?q=${encodeURIComponent(q)}&hl=en-IN&gl=IN&ceid=IN:en`;
      const feed = await parser.parseURL(url);

      for (const entry of (feed.items || []).slice(0, 15)) {
        const id = entry.guid || entry.link || entry.title;
        if (seenGuids.has(id)) continue;
        seenGuids.add(id);

        const sym = extractSymbol(entry.title, entry.contentSnippet || entry.content);
        if (!sym) continue;

        const pubDate = entry.pubDate ? new Date(entry.pubDate).getTime() : now;
        const mat = classifyMateriality(entry.title);

        items.push({
          symbol: sym,
          materiality: mat,
          kind: 'Google News Wire',
          title: entry.title,
          desc: entry.contentSnippet || '',
          source: (entry.source && entry.source._) || 'Google News',
          url: entry.link || '',
          ts: isFinite(pubDate) ? pubDate : now,
          firstSeenAt: now,
          isGoogleNews: true,
        });
      }
    } catch (err) {
      // Quiet fail on network transient
    }
  }

  return items;
}

module.exports = {
  fetchBreakingGoogleNews,
  extractSymbol,
  classifyMateriality,
};
