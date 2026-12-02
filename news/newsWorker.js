'use strict';

/**
 * backtest/news_worker.js
 *
 * Dedicated Worker Thread for High-Speed Parallel NSE & BSE Feed Ingestion.
 * Runs off the main Node.js event loop in an isolated background OS thread.
 *
 * Concurrently fetches:
 * 1. NSE Corporate Announcements RSS (nsearchives.nseindia.com)
 * 2. BSE Corporate Announcements RSS (bseindia.com/data/xml/announcements.aspx)
 * 3. BSE Regulatory Notices RSS (bseindia.com/data/xml/notices.xml)
 *
 * Uses persistent HTTP Keep-Alive connections to eliminate TCP/TLS handshake latency.
 */

const { parentPort, workerData } = require('worker_threads');
const https = require('https');
const http = require('http');
const fs = require('fs');
const path = require('path');

const keepAliveAgent = new https.Agent({
  keepAlive: true,
  keepAliveMsecs: 60000,
  maxSockets: 30,
  timeout: 8000
});

const CONFIG = {
  nseRssUrl: 'https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml',
  bseRssUrl: 'https://www.bseindia.com/data/xml/announcements.aspx',
  bseNoticesUrl: 'https://www.bseindia.com/data/xml/notices.xml',
  pollIntervalMs: (workerData && workerData.pollIntervalMs) || 500,
  ...(workerData || {})
};

// Load BSE Scrip Map (Token -> Symbol)
let bseScripMap = {};
try {
  const mapPath = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'bse_scrip_map.json');
  if (fs.existsSync(mapPath)) {
    bseScripMap = JSON.parse(fs.readFileSync(mapPath, 'utf8'));
  }
} catch (_) {}

// Load Company Name Index
const companyMap = new Map();
try {
  const idxPath = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news_symbol_index.json');
  if (fs.existsSync(idxPath)) {
    const symIndex = JSON.parse(fs.readFileSync(idxPath, 'utf8'));
    if (Array.isArray(symIndex.entries)) {
      symIndex.entries.forEach(e => {
        if (e.name && e.name.length >= 4 && e.symbol) {
          companyMap.set(e.name.toUpperCase().trim(), e.symbol.toUpperCase().trim());
        }
      });
    }
  }
} catch (_) {}

let seenIds = new Set();
let isPolling = false;

function fetchUrl(url) {
  return new Promise((resolve, reject) => {
    const client = url.startsWith('https') ? https : http;
    const req = client.request(url, {
      method: 'GET',
      headers: {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36',
        'Accept': 'application/rss+xml, application/xml, text/xml, */*'
      },
      agent: keepAliveAgent,
      timeout: 8000
    }, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => resolve({ status: res.statusCode, data }));
    });
    req.on('error', reject);
    req.on('timeout', () => { req.destroy(); reject(new Error('Timeout')); });
    req.end();
  });
}

function extractTag(xml, tag) {
  const regex = new RegExp(`<${tag}[^>]*>([\\s\\S]*?)<\\/${tag}>`, 'i');
  const match = xml.match(regex);
  return match ? match[1].trim() : null;
}

function cleanHtml(text) {
  return (text || '')
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
    .replace(/<[^>]+>/g, '')
    .replace(/&[a-z]+;/gi, ' ')
    .trim();
}

function parseRssPubDate(s) {
  if (!s) return new Date().toISOString();
  const m = /^(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{1,2}):(\d{2}):(\d{2})/.exec(String(s).trim());
  if (m) {
    const months = { Jan: 0, Feb: 1, Mar: 2, Apr: 3, May: 4, Jun: 5, Jul: 6, Aug: 7, Sep: 8, Oct: 9, Nov: 10, Dec: 11 };
    const mon = months[m[2]];
    if (mon !== undefined) {
      const utcMs = Date.UTC(+m[3], mon, +m[1], +m[4], +m[5], +m[6]) - 330 * 60000;
      return new Date(utcMs).toISOString();
    }
  }
  const d = new Date(s);
  return isFinite(d.getTime()) ? d.toISOString() : new Date().toISOString();
}

function parseRss(xml, sourceName) {
  const items = [];
  const itemRegex = /<item>([\s\S]*?)<\/item>/gi;
  let match;
  while ((match = itemRegex.exec(xml)) !== null) {
    const itemXml = match[1];
    const title = extractTag(itemXml, 'title') || '';
    const link = extractTag(itemXml, 'link') || '';
    const description = extractTag(itemXml, 'description') || '';
    const pubDate = extractTag(itemXml, 'pubDate') || '';
    const guid = extractTag(itemXml, 'guid') || link || (title + pubDate);
    const scripcode = extractTag(itemXml, 'scripcode') || '';

    if (title || description) {
      items.push({
        id: guid,
        title: cleanHtml(title),
        link,
        description: cleanHtml(description),
        pubDate: parseRssPubDate(pubDate),
        scripcode,
        source: sourceName
      });
    }
  }
  return items;
}

async function pollFeedsParallel() {
  if (isPolling) return;
  isPolling = true;
  const t0 = Date.now();

  const sources = [
    { name: 'NSE', url: CONFIG.nseRssUrl },
    { name: 'BSE', url: CONFIG.bseRssUrl },
    { name: 'BSE_NOTICES', url: CONFIG.bseNoticesUrl }
  ];

  try {
    const results = await Promise.allSettled(sources.map(s => fetchUrl(s.url)));
    const elapsed = Date.now() - t0;
    const newItems = [];
    const counts = {};

    results.forEach((res, i) => {
      const src = sources[i];
      if (res.status === 'fulfilled' && res.value && res.value.status === 200) {
        const parsed = parseRss(res.value.data, src.name);
        counts[src.name] = parsed.length;
        for (const item of parsed) {
          if (!seenIds.has(item.id)) {
            seenIds.add(item.id);
            newItems.push(item);
          }
        }
      } else {
        counts[src.name] = 0;
      }
    });

    if (parentPort) {
      parentPort.postMessage({
        type: 'TICK',
        elapsed,
        counts,
        newItems
      });
    }
  } catch (err) {
    if (parentPort) {
      parentPort.postMessage({ type: 'ERROR', error: err.message });
    }
  } finally {
    isPolling = false;
  }
}

// Start worker polling
const timer = setInterval(pollFeedsParallel, CONFIG.pollIntervalMs);
pollFeedsParallel();

if (parentPort) {
  parentPort.on('message', (msg) => {
    if (msg && msg.type === 'STOP') {
      clearInterval(timer);
      process.exit(0);
    }
  });
}

