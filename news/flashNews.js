'use strict';

/**
 * common/news/flashNews.js — THE EXCHANGE FLASH LANE.
 *
 * WHY THIS EXISTS. The news store is filled by scripts/newsHarvest.js, which asks
 * Google News "what was published about <theme> this month". That is an ARCHIVE
 * query, not a wire: measured on 2026-10-21, a current-month "Q2 results" query
 * returned 100 items whose NEWEST was 129 minutes old and whose median age was
 * 94 HOURS. Rows that old cannot be flash news, and no polling interval fixes a
 * ranking that prefers relevance to recency. It also returned US earnings
 * ("SS&C (SSNC)", "PulteGroup") into an Indian product, and only 17 of the day's
 * 146 items named an NSE stock at all.
 *
 * The primary source for "this Indian company just disclosed something" is the
 * exchange itself. NSE's corporate-announcements feed answers with the ticker,
 * the company name, the filing category, the attachment and a timestamp to the
 * SECOND — the same minute we ask. This module polls it, normalises each row into
 * the store's own vocabulary (category / direction / symbols), and records
 * `firstSeenAt` beside the exchange time so the LAG is a measurement rather than
 * an assumption ("real-time" means nothing until it is measured).
 *
 * WHAT IT IS NOT. This does not trade anything and does not pretend a filing is
 * a signal. Most filings are routine (investor deck, newspaper copy, trading
 * window notice); `materiality()` sorts those out so the panel leads with the
 * ones that can move a stock, and the study harness
 * (docs/measurements/scratch/flash_study.js) measures what the stock did afterwards before any
 * rule is written on top.
 */

const fs = require('fs');
const path = require('path');
const https = require('https');
const axios = require('axios');
const store = require('./newsStore');

const DIR = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news');
const FILE = path.join(DIR, 'flash.jsonl');

const NSE_URL = 'https://www.nseindia.com/api/corporate-announcements?index=equities';
const BSE_URL = 'https://www.bseindia.com/data/xml/announcements.aspx';
const BSE_MAP_PATH = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'bse_scrip_map.json');

let bseScripMap = {};
try {
  if (fs.existsSync(BSE_MAP_PATH)) {
    bseScripMap = JSON.parse(fs.readFileSync(BSE_MAP_PATH, 'utf8'));
  }
} catch (_) {}
// Keep-Alive connection pool: maintains hot TLS pipe to NSE edge servers, eliminating
// repetitive TCP and TLS handshake round-trips for sub-second wire response.
const httpsAgent = new https.Agent({
  keepAlive: true,
  keepAliveMsecs: 60000,
  maxSockets: 10,
  timeout: 10000,
});
// NSE serves the site API only to a browser-looking request; without a UA it
// answers with an HTML block page rather than JSON.
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36';

// How many items to keep on disk. A day of NSE announcements is ~1,500 rows;
// 20,000 is a couple of weeks and a few MB, enough for a study to have a sample.
const MAX_KEPT = 20000;

const MONTHS = { Jan: 0, Feb: 1, Mar: 2, Apr: 3, May: 4, Jun: 5, Jul: 6, Aug: 7, Sep: 8, Oct: 9, Nov: 10, Dec: 11 };

/**
 * NSE stamps "21-Oct-2026 13:27:25" — IST wall clock, no zone. Parsed EXACTLY,
 * never through Date.parse (which reads it as local time on this machine and
 * shifts every filing by the machine's offset).
 */
function parseIstStamp(s) {
  const m = /^(\d{1,2})-([A-Za-z]{3})-(\d{4})\s+(\d{1,2}):(\d{2}):(\d{2})$/.exec(String(s || '').trim());
  if (!m || MONTHS[m[2]] === undefined) return null;
  return Date.UTC(+m[3], MONTHS[m[2]], +m[1], +m[4], +m[5], +m[6]) - 330 * 60000;
}

// ---------------------------------------------------------------------------
// MATERIALITY. A filing's `desc` is the exchange's own category label, and it
// is the cheapest filter there is: "Investor Presentation" and "Newspaper
// Publication" are routine, while results, order wins, ratings and corporate
// actions are the ones a reader needs to see first. Buckets, not a score — the
// page shows the bucket so nothing is hidden, it is only ordered.
// ---------------------------------------------------------------------------
const MATERIAL_PATTERNS = [
  [/monthly business update|monthly sales|turnover|sales volume|dispatches|production and sales|production and offtake|provisional production|operational update/i, 'SALES_UPDATE'],
  [/financial result|quarterly result|half.?year|annual result|unaudited.*result|audited.*result|\bufr\b|\bafr\b/i, 'RESULTS'],
  // "bagged an order worth Rs 1,200 crore" is how most Indian filings actually
  // phrase a contract win; matching only "bagging" missed every one of them.
  [/order win|bagg?(ed|ing)?\s+(an?\s+)?order|bags?\s+(an?\s+)?order|order worth|award of order|letter of award|contract|work order/i, 'ORDER'],
  [/acquisition|amalgamation|merger|demerger|scheme of|stake|takeover|open offer/i, 'CORPORATE_ACTION'],
  [/credit rating|downgrade|upgrade/i, 'RATING'],
  [/fund rais|qip|rights issue|bonus|split|dividend|interim dividend|special dividend|buyback|delisting/i, 'CAPITAL'],
  [/board meeting|outcome of board/i, 'BOARD'],
  [/resignation|appointment|cessation|managing director|chief executive| CFO /i, 'MANAGEMENT'],
  // `sebi` ALONE is not a risk word. Measured on the first live poll: a "Certificate
  // under SEBI (Depositories and Participants) Regulations" — routine paperwork every
  // listed company files — was stamped RISK and led the "can move a stock" list. The
  // regulator's NAME is context; only its ACTIONS are risk.
  [/penalt|show.?cause notice|sebi.{0,40}(penalt|order|action|notice|fine)|investigation|insolvenc|nclt|wilful default|regulatory action/i, 'RISK'],
  [/trading window|newspaper publication|investor presentation|analyst|transcript|compliance|shareholding pattern|scrutinizer|postal ballot|annual report|certificate under|reconciliation of share|regulation 7\(3\)|regulation 74\(5\)|depositories and participants|secretarial complian|disclosure under regulation 29|insider trading/i, 'ROUTINE'],
];

// THE EXCHANGE'S SUBJECT LINE OUTRANKS ITS OWN FREE TEXT. Every analyst-call
// intimation says "...to discuss the financial results", so a text-first read
// stamped an analyst meet as RESULTS and put a routine notice on the list of
// filings that can move a stock. If the SUBJECT is a routine category, that is
// the answer; the text gets a vote only when the subject is generic ("Press
// Release", "General Updates"), which is exactly where it carries information.
// A DEFINITIVE routine subject — the subject alone settles it, whatever the blurb
// says. "General Updates" and "Updates" are deliberately NOT here: they are
// GENERIC, not routine, so they must let the text decide. Including them hid a
// real risk event: a "Show cause notice" filed under "General Updates" was
// stamped ROUTINE and never reached the panel.
const ROUTINE_SUBJECT = /commercial paper|redemption of|allotment of (?:equity )?shares under esop|esop allotment|loss of share certificate|duplicate share certificate|investor presentation|analyst|investor meet|con\.? ?call|earnings call|trading window|newspaper(?:s)? publication|copy of newspaper|newspaper advertisement|paper cutting|newspaper clipping|transcript|shareholding pattern|scrutinizer|postal ballot|annual report|certificate under|reconciliation|compliance certificate|depositories and participants|secretarial complian|insider trading|regulation 7\(3\)|regulation 74\(5\)|regulation 47|disclosure under reg(?:ulation)?\s*(?:29|10|7)|substantial acquisition of shares|sebi\s*\(\s*sast\s*\)|sebi\s*\(\s*pit\s*\)|scheduled on\s+[0-9/\-]+|board meeting scheduled/i;
const BOARD_MEETING_INTIMATION = /scheduled on|prior intimation|meeting of the board.*scheduled|inter.?alia.*consider|to consider and approve.*financial results|intimation of board meeting|board meeting notice/i;

function materiality(text, kind) {
  const k = String(kind || '');
  const t = String(text || '') + ' ' + k;
  // Routine administrative publications (newspapers, compliance, disclosures) are always ROUTINE
  if (ROUTINE_SUBJECT.test(k) || ROUTINE_SUBJECT.test(t)) return 'ROUTINE';
  // A prior notice of a scheduled future meeting is BOARD intimation, NOT actual earnings RESULTS
  if (BOARD_MEETING_INTIMATION.test(t) && !/outcome of board meeting|submitted to the exchange.*financial results/i.test(t)) {
    return 'BOARD';
  }
  for (const [re, bucket] of MATERIAL_PATTERNS) if (re.test(t)) return bucket;
  return 'OTHER';
}

// The buckets whose filings historically move a price are the ones the panel
// leads with; ROUTINE stays visible but last.
const MATERIAL_WEIGHT = {
  SALES_UPDATE: 5, RESULTS: 5, ORDER: 4, CORPORATE_ACTION: 4, CAPITAL: 4, RISK: 4, RATING: 3,
  BOARD: 3, MANAGEMENT: 2, OTHER: 1, ROUTINE: 0,
};

// THE STORE'S CATEGORY, FROM THE EXCHANGE'S OWN LABEL. store.categoryOf() reads
// a HEADLINE's vocabulary ("profit jumps", "wins order"), and a filing says
// "Outcome of Board Meeting" instead — every row came back 'other' until this
// map existed, which would have made the lane show nine categories of nothing.
const CATEGORY_BY_MATERIALITY = {
  SALES_UPDATE: 'results',
  RESULTS: 'results',
  ORDER: 'deals',
  CORPORATE_ACTION: 'deals',
  CAPITAL: 'deals',
  RATING: 'results',
  MANAGEMENT: 'ceo',
  RISK: 'other',
  BOARD: 'results',
  OTHER: 'other',
  ROUTINE: 'other',
};

// ---------------------------------------------------------------------------
// NORMALISE one NSE row into the store's own vocabulary.
// ---------------------------------------------------------------------------
function normalise(row, seenAt) {
  const ts = parseIstStamp(row.an_dt || row.exchdisstime);
  if (!ts) return null;
  const symbol = String(row.symbol || '').trim().toUpperCase();
  if (!symbol) return null;
  const name = String(row.sm_name || '').trim();
  const kind = String(row.desc || '').trim();
  // The exchange's own free-text description is the headline: it is longer and
  // more specific than `desc`, and it is what the disclosure actually says.
  const text = String(row.attchmntText || '').replace(/\s+/g, ' ').trim();
  const title = (text || (name + ' — ' + kind)).slice(0, 300);
  const catText = kind + ' ' + text;
  const mat = materiality(catText, kind);
  let dir = store.directionOf(text) || 'NEUTRAL';
  if (mat === 'SALES_UPDATE' && dir === 'NEUTRAL') {
    if (/record|highest|surge|growth|jump|increase|up\s+\d+|soar/i.test(catText + ' ' + text)) dir = 'UP';
    else if (/drop|decline|down\s+\d+|fall|slump|weak/i.test(catText + ' ' + text)) dir = 'DOWN';
  }
  return {
    id: 'NSE:' + (row.seq_id || (symbol + ':' + row.an_dt)),
    source: 'NSE',
    lane: 'flash',
    symbol,
    name,
    kind,
    title,
    text: text.slice(0, 600),
    url: String(row.attchmntFile || '').slice(0, 600),
    ts,
    firstSeenAt: seenAt,
    lagMs: Math.max(0, seenAt - ts),
    date: new Date(ts + 330 * 60000).toISOString().slice(0, 10),
    isin: row.sm_isin || null,
    industry: row.smIndustry || null,
    xbrl: !!row.hasXbrl,
    materiality: mat,
    category: store.categoryOf(catText) !== 'other'
      ? store.categoryOf(catText)
      : (CATEGORY_BY_MATERIALITY[mat] || 'other'),
    direction: dir,
    // The ticker is already known from the exchange, so tagging is exact rather
    // than inferred from the text — the failure mode that left 129 of the day's
    // 146 Google-News items untagged.
    symbols: [symbol],
    harvestedAt: new Date(seenAt).toISOString(),
  };
}

function normaliseBse(row, seenAt) {
  const ts = parseIstStamp(row.pubDate);
  if (!ts) return null;
  const scrip = String(row.scripcode || '').trim();
  let symbol = bseScripMap[scrip] || '';
  if (!symbol) {
    const m = String(row.title || '').match(/\((\d{5,6})\)/);
    if (m && m[1] && bseScripMap[m[1]]) symbol = bseScripMap[m[1]];
  }
  symbol = symbol ? symbol.toUpperCase().trim() : '';
  if (!symbol) return null;
  // Exclude non-equity / debt instruments and Mutual Funds / ETF NAVs
  if (/^\d/.test(symbol) || /-(RE|BE|BZ|SM|NC|N\d)$/i.test(symbol) || symbol.endsWith('ETF') || symbol.endsWith('IETF') || symbol.endsWith('AXIS')) return null;

  const name = String(row.title || '').replace(/\(\d+\)/, '').trim();
  const text = String(row.description || '').replace(/\s+/g, ' ').trim();
  if (/mirae\s+asset|fixed\s+maturity|mutual\s+fund|growth\s+fund|debt\s+fund|index\s+fund|isif\s+nav|nav\s+as\s+on|exchange\s+traded\s+fund/i.test(name + ' ' + text)) return null;

  // Exchange tickers (BSE, NSE, MCX) appear in filing boilerplate ("informed BSE that...")
  // Only allow if company itself is the exchange operator!
  if (symbol === 'BSE' && !/^bse\s+limited/i.test(name + ' ' + text)) return null;
  if (symbol === 'NSE' && !/national\s+stock\s+exchange/i.test(name + ' ' + text)) return null;
  if (symbol === 'MCX' && !/multi\s+commodity\s+exchange/i.test(name + ' ' + text)) return null;
  const kind = 'BSE Announcement';
  const title = (name + ' — ' + (text || kind)).slice(0, 300);
  const catText = kind + ' ' + text;
  const mat = materiality(catText, kind);
  let dir = store.directionOf(text) || 'NEUTRAL';
  if (mat === 'SALES_UPDATE' && dir === 'NEUTRAL') {
    if (/record|highest|surge|growth|jump|increase|up\s+\d+|soar/i.test(catText + ' ' + text)) dir = 'UP';
    else if (/drop|decline|down\s+\d+|fall|slump|weak/i.test(catText + ' ' + text)) dir = 'DOWN';
  }
  return {
    id: 'BSE:' + (row.guid || row.link || (symbol + ':' + row.pubDate)),
    source: 'BSE',
    lane: 'flash',
    symbol,
    name,
    kind,
    title,
    text: text.slice(0, 600),
    url: String(row.link || '').slice(0, 600),
    ts,
    firstSeenAt: seenAt,
    lagMs: Math.max(0, seenAt - ts),
    date: new Date(ts + 330 * 60000).toISOString().slice(0, 10),
    isin: null,
    industry: null,
    xbrl: false,
    materiality: mat,
    category: store.categoryOf(catText) !== 'other'
      ? store.categoryOf(catText)
      : (CATEGORY_BY_MATERIALITY[mat] || 'other'),
    direction: dir,
    symbols: [symbol],
    harvestedAt: new Date(seenAt).toISOString(),
  };
}

// ---------------------------------------------------------------------------
// I/O
// ---------------------------------------------------------------------------
let _cache = { mtime: 0, items: null };
let _seenIds = null;

// WHEN THIS PROCESS FIRST ASKED. Every row already on the exchange when we
// started is a BACKLOG: we saw it late because we were not there yet, not
// because the lane is slow. Counting those inflated the first measurement to a
// 23-minute median purely from cold start. Latency is only meaningful over rows
// that were FILED after we began polling, so that is where it is measured.
let _armedAt = null;

function readAll() {
  try {
    const st = fs.statSync(FILE);
    if (_cache.items && st.mtimeMs === _cache.mtime) return _cache.items;
    const items = [];
    for (const line of fs.readFileSync(FILE, 'utf8').split('\n')) {
      if (!line.trim()) continue;
      try { items.push(JSON.parse(line)); } catch (e) { /* skip a half-written line */ }
    }
    _cache = { mtime: st.mtimeMs, items };
    return items;
  } catch (e) {
    return [];
  }
}

function append(items) {
  if (!items.length) return 0;
  fs.mkdirSync(DIR, { recursive: true });
  if (!_seenIds) {
    _seenIds = new Set(readAll().map((i) => i.id));
  }
  const fresh = items.filter((i) => i && !_seenIds.has(i.id));
  if (!fresh.length) return 0;
  for (const f of fresh) _seenIds.add(f.id);
  fs.appendFileSync(FILE, fresh.map((i) => JSON.stringify(i)).join('\n') + '\n', 'utf8');
  if (_cache.items) {
    _cache.items.push(...fresh);
    try { _cache.mtime = fs.statSync(FILE).mtimeMs; } catch (_) {}
  } else {
    _cache = { mtime: 0, items: null };
  }
  return fresh.length;
}

/** The newest items first, only ones seen (or filed) within `minutes`. */
function readRecent(minutes) {
  const cutoff = Date.now() - (Number(minutes) || 240) * 60000;
  return readAll()
    .filter((i) => i.ts >= cutoff || i.firstSeenAt >= cutoff)
    .sort((a, b) => b.ts - a.ts);
}

/**
 * MEASURED LATENCY of this lane: median and 95th-percentile gap between the
 * exchange's own timestamp and the moment this process first saw the row.
 *
 * ONLY STEADY-STATE ROWS COUNT. Anything filed before `_armedAt` was already
 * sitting on the exchange when polling began; including it would report the age
 * of a backlog as if it were dispatch lag. `backlogN` says how many rows were
 * excluded so the number on the page can never be quietly flattered.
 */
function latencyStats(items) {
  const all = items || readAll();
  const armed = _armedAt || (all.length ? Math.min.apply(null, all.map((i) => Number(i.firstSeenAt) || Infinity)) : null);
  const rows = all.filter((i) => isFinite(Number(i.lagMs)) && Number(i.lagMs) >= 0);
  const steady = armed ? rows.filter((i) => Number(i.ts) >= armed) : rows;
  const list = steady.map((i) => Number(i.lagMs)).sort((a, b) => a - b);
  if (!list.length) {
    return {
      n: 0,
      backlogN: rows.length - steady.length,
      note: rows.length
        ? 'only backlog so far — no filing has been made since polling began; latency is measured from the next one'
        : 'no measured flash yet — run node scripts/flashNewsPoller.js',
    };
  }
  const at = (p) => list[Math.min(list.length - 1, Math.floor(p * list.length))];
  return {
    n: list.length,
    backlogN: rows.length - steady.length,
    medianSec: Math.round(at(0.5) / 1000),
    p95Sec: Math.round(at(0.95) / 1000),
    maxSec: Math.round(list[list.length - 1] / 1000),
    basis: 'exchange timestamp → first seen by this process, only filings made after polling began (poll interval included)',
  };
}

// ---------------------------------------------------------------------------
// FETCH
// ---------------------------------------------------------------------------
function formatIstDate(offsetDays = 0) {
  const d = new Date(Date.now() + 330 * 60000 + offsetDays * 86400000);
  const dd = String(d.getUTCDate()).padStart(2, '0');
  const mm = String(d.getUTCMonth() + 1).padStart(2, '0');
  const yyyy = d.getUTCFullYear();
  return `${dd}-${mm}-${yyyy}`;
}

let _lastNseSyncAt = 0;

async function fetchNse(isFullSync = false) {
  const now = Date.now();
  // Every 60 seconds (or on cold start), query yesterday + today to catch all overnight/evening filings
  // In between (every 1-2s), query today only for sub-second wire speed (120ms roundtrip)
  const shouldSyncYesterday = isFullSync || (now - _lastNseSyncAt) > 60000;
  if (shouldSyncYesterday) _lastNseSyncAt = now;

  const fromDate = shouldSyncYesterday ? formatIstDate(-1) : formatIstDate(0);
  const toDate = formatIstDate(0);
  const cacheBustUrl = `${NSE_URL}&from_date=${fromDate}&to_date=${toDate}&_=${now}`;

  const res = await axios.get(cacheBustUrl, {
    httpsAgent,
    headers: {
      'User-Agent': UA,
      Accept: 'application/json, text/plain, */*',
      'Accept-Language': 'en-IN,en;q=0.9',
      'Cache-Control': 'no-cache, no-store, must-revalidate',
      Pragma: 'no-cache',
      Expires: '0',
    },
    timeout: 10000,
    validateStatus: () => true,
  });
  if (res.status !== 200) throw new Error('NSE answered ' + res.status);
  if (!Array.isArray(res.data)) throw new Error('NSE answered a non-array (block page?)');
  return res.data;
}

async function fetchBse() {
  const url = `${BSE_URL}?_=${Date.now()}`;
  const res = await axios.get(url, {
    insecureHTTPParser: true,
    httpsAgent,
    headers: {
      'User-Agent': UA,
      Accept: 'application/rss+xml, application/xml, text/xml, */*',
      'Cache-Control': 'no-cache, no-store, must-revalidate',
      Pragma: 'no-cache',
      Expires: '0',
    },
    timeout: 10000,
    validateStatus: () => true,
  });
  if (res.status !== 200 || !res.data) return [];
  const itemRegex = /<item>([\s\S]*?)<\/item>/gi;
  const items = [];
  let m;
  while ((m = itemRegex.exec(res.data)) !== null && items.length < 1000) {
    const xml = m[1];
    const getTag = (t) => {
      const reg = new RegExp('<' + t + '[^>]*>([\\s\\S]*?)<\\/' + t + '>', 'i');
      const mat = xml.match(reg);
      return mat ? mat[1].trim() : '';
    };
    const title = getTag('title');
    const link = getTag('link');
    const scripcode = getTag('scripcode');
    const description = getTag('description');
    const pubDate = getTag('pubDate');
    const guid = getTag('guid');
    if (title || description) {
      items.push({ title, link, scripcode, description, pubDate, guid });
    }
  }
  return items;
}

/**
 * ONE POLL. Concurrently polls BOTH NSE and BSE corporate announcement endpoints.
 * Never throws: if one exchange blips, the other still lands.
 */
async function poll(opts) {
  const seenAt = Date.now();
  if (_armedAt === null) _armedAt = seenAt;

  const [nseRes, bseRes] = await Promise.allSettled([
    fetchNse(opts && opts.fullSync),
    fetchBse()
  ]);

  const nseRows = nseRes.status === 'fulfilled' && Array.isArray(nseRes.value) ? nseRes.value : [];
  const bseRows = bseRes.status === 'fulfilled' && Array.isArray(bseRes.value) ? bseRes.value : [];

  const nseItems = nseRows.map((r) => normalise(r, seenAt)).filter(Boolean);
  const bseItems = bseRows.map((r) => normaliseBse(r, seenAt)).filter(Boolean);

  const items = [...nseItems, ...bseItems];
  const added = append(items);
  const all = readAll();
  if (all.length > MAX_KEPT) {
    const keep = all.slice(-MAX_KEPT);
    try { fs.writeFileSync(FILE, keep.map((i) => JSON.stringify(i)).join('\n') + '\n', 'utf8'); _cache = { mtime: 0, items: null }; } catch (e) { /* trimming is housekeeping */ }
  }
  return {
    ok: (nseRes.status === 'fulfilled' || bseRes.status === 'fulfilled'),
    at: new Date(seenAt).toISOString(),
    fetched: items.length,
    nseCount: nseItems.length,
    bseCount: bseItems.length,
    added,
    newest: items.length ? { symbol: items[0].symbol, kind: items[0].kind, ts: items[0].ts, lagMs: items[0].lagMs, source: items[0].source } : null,
    latency: latencyStats(),
  };
}

/**
 * RE-DERIVE materiality for rows already on disk. The bucket is a pure function of
 * `kind + text`, both of which are stored, so a pattern fix can be applied to the
 * archive without re-fetching — and without waiting for those rows to age out. Run
 * it whenever MATERIAL_PATTERNS changes; the counts it prints are the check that the
 * fix did what it was supposed to.
 */
function reclassify() {
  const all = readAll();
  if (!all.length) return { n: 0, changed: 0 };
  let changed = 0;
  const before = {};
  const after = {};
  for (const it of all) {
    before[it.materiality] = (before[it.materiality] || 0) + 1;
    const mat = materiality(String(it.kind || '') + ' ' + String(it.text || ''), String(it.kind || ''));
    if (mat !== it.materiality) changed++;
    it.materiality = mat;
    after[mat] = (after[mat] || 0) + 1;
  }
  fs.writeFileSync(FILE, all.map((i) => JSON.stringify(i)).join('\n') + '\n', 'utf8');
  _cache = { mtime: 0, items: null };
  return { n: all.length, changed, before, after };
}

module.exports = {
  FILE, NSE_URL, BSE_URL, MAX_KEPT, MATERIAL_WEIGHT, MATERIAL_PATTERNS,
  parseIstStamp, materiality, normalise, normaliseBse, fetchNse, fetchBse, poll,
  readAll, readRecent, latencyStats, append, reclassify, bseScripMap,
};
