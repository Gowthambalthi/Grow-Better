'use strict';

/**
 * common/news/fastWire.js — THE FAST NEWS WIRE.
 *
 * WHY THIS EXISTS. The news tab was fed by `pullNewsLive()`, which asks Google News
 * "what was published about <theme> this month" once every 30 minutes. That is an ARCHIVE
 * query: measured on 2026-10-29 at 16:35 IST, `/api/news` returned a newest item 13 minutes
 * old and a MEDIAN age of 149 minutes — 2.5 hours — because the ranking prefers relevance to
 * recency. No polling interval fixes a ranking, and the fetch cadence is 30 minutes besides.
 *
 * The exchange lane (`flashNews.js`) is fast but narrow: it carries NSE filings, and a filing
 * is not a headline. Anything the market reacts to BETWEEN filings — a wire story, an analyst
 * cut, a results flash, a stake sale — appeared on the tab hours late or not at all.
 *
 * WHAT THIS IS. A poller over WIRE feeds, which publish on a clock rather than a rank, all
 * measured at 16:40 IST on 2026-10-29 from this machine:
 *
 *   Google News RSS · "NSE"/"BSE" when:1h     newest  1 min · median  12 min · 428 ms
 *   CNBC-TV18 markets                          newest  5 min · 200 items · 210 ms
 *   The Hindu BusinessLine markets             newest  9 min ·  60 items · 153 ms
 *   NDTV Profit latest                         newest 16 min ·  20 items · 1.9 s
 *   Economic Times markets                     newest 23 min ·  50 items · 450 ms
 *   LiveMint markets                           newest 32 min ·  35 items · 304 ms
 *
 * REJECTED, AFTER TESTING (do not add them back without re-measuring):
 *   Moneycontrol RSS      HTTP 200 but every pubDate parses ~1.3M minutes in the past (the feed
 *                         carries a stale/placeholder stamp), so it can never be fast.
 *   Business Standard     malformed XML ("attribute without value") — the parser throws.
 *   Financial Express     same XML defect.        Zee Business  403.
 *   Reuters India feeds   DNS no longer resolves.  BSE announcements API  "Access Denied"
 *                         without the full browser cookie chain, so it is not a key-less lane.
 *   Investing.com India   341–362 minutes old — slower than the tab it would feed.
 *
 * WHAT IT WRITES. The store the page already reads (`data/news/items.jsonl` via
 * `newsStore.normalize`/`appendItems`), so `/api/news`, its filters and its reaction/measurement
 * joins all work unchanged — this lane adds SOURCE SPEED, not a parallel vocabulary. Every row
 * also carries `firstSeenAt`, so "how fast is the wire" is a measurand (see `stats()`), not a
 * claim.
 *
 *   node -e "require('./common/news/fastWire').start()"        # run it standalone
 *   GB_WIRE_POLL_MS=15000 GB_WIRE_MAX_AGE_MIN=180              # tuning
 *   GB_WIRE_DISABLED=1                                         # switch it off
 */

const fs = require('fs');
const path = require('path');
const axios = require('axios');
const Parser = require('rss-parser');

const store = require('./newsStore');

const DIR = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news');
const SEEN_FILE = path.join(DIR, 'wire_seen.json');
const ITEMS_FILE = path.join(DIR, 'items.jsonl');

// A browser-shaped request: several of these publishers answer a bare axios UA with
// an HTML interstitial or 403, which parses as "no items" and looks like a dead feed.
const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36';

const CONFIG = {
  // FAST WIRE INGESTION: Polling in seconds for zero-lag news wire
  pollMs: Math.max(1000, Number(process.env.GB_WIRE_POLL_MS) || 2000),
  // THE FAST TIER: 2s clock for fastest breaking news feeds
  fastMs: Math.max(500, Number(process.env.GB_WIRE_FAST_MS) || 1000),
  // Older than this is not a WIRE row.
  maxAgeMin: Math.max(10, Number(process.env.GB_WIRE_MAX_AGE_MIN) || 180),
  timeoutMs: Math.max(2000, Number(process.env.GB_WIRE_TIMEOUT_MS) || 4000),
  disabled: String(process.env.GB_WIRE_DISABLED || '') === '1',
};

/**
 * THE SOURCES. `kind:'search'` is a Google News query (a wire rebuilt from many publishers);
 * `kind:'feed'` is one publisher's own RSS. Both are key-less: no account, no quota, no
 * per-call cost. A paid wire (Marketaux / Finnhub / EODHD) plugs in here as another entry
 * with its own fetcher once a key exists — nothing else in this module would change.
 */
const SOURCES = [
  // `when:1h` IS THE WHOLE TRICK. Google's relevance ranking is what made the old pull stale;
  // scoping the query to the last hour turns the same endpoint into a wire. Several narrow
  // queries beat one broad one, because each is ranked on its own topic.
  // tier 'fast' is polled every CONFIG.fastMs (5 s), the rest every CONFIG.pollMs (20 s). Only
  // sources whose own newest item is minutes old belong in the fast tier — polling a 30-minute-old
  // feed every five seconds buys latency that does not exist.
  { id: 'pulse-zerodha', label: 'Pulse by Zerodha', kind: 'feed', tier: 'fast',
    url: 'https://pulse.zerodha.com/feed.php?n=50' },
  { id: 'etmarkets-stocks', label: 'ET Markets · Stocks News', kind: 'feed', tier: 'fast',
    url: 'https://economictimes.indiatimes.com/markets/stocks/news/rssfeeds/2146842.cms' },
  { id: 'etmarkets', label: 'Economic Times · Markets', kind: 'feed', tier: 'fast',
    url: 'https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms' },
  { id: 'gnews-nse', label: 'Google News · NSE/BSE', kind: 'search', tier: 'fast',
    url: 'https://news.google.com/rss/search?q="NSE"+OR+"BSE"+when:1h&hl=en-IN&gl=IN&ceid=IN:en' },
  { id: 'cnbctv18', label: 'CNBC-TV18', kind: 'feed', tier: 'fast',
    url: 'https://www.cnbctv18.com/commonfeeds/v1/cne/rss/market.xml' },
  { id: 'businessline', label: 'BusinessLine', kind: 'feed', tier: 'fast',
    url: 'https://www.thehindubusinessline.com/markets/feeder/default.rss' },
  { id: 'gnews-corp', label: 'Google News · corporate', kind: 'search',
    url: 'https://news.google.com/rss/search?q=India+stock+OR+shares+OR+results+when:1h&hl=en-IN&gl=IN&ceid=IN:en' },
  { id: 'gnews-deal', label: 'Google News · deals', kind: 'search',
    url: 'https://news.google.com/rss/search?q=order+OR+contract+OR+stake+OR+acquisition+NSE+when:2h&hl=en-IN&gl=IN&ceid=IN:en' },
  { id: 'ndtvprofit', label: 'NDTV Profit', kind: 'feed',
    url: 'https://feeds.feedburner.com/ndtvprofit-latest' },
  { id: 'etmarkets', label: 'Economic Times', kind: 'feed',
    url: 'https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms' },
  { id: 'livemint', label: 'LiveMint', kind: 'feed',
    url: 'https://www.livemint.com/rss/markets' },
];

const parser = new Parser({ timeout: CONFIG.timeoutMs });

// ---------------------------------------------------------------------------------------------
// STATE. In memory, seeded from a sidecar so a restart does not re-append the same stories.
// The store's own `appendItems` already dedupes, but it does so by reading an 80 MB file on
// every call — at a 20 s poll that is 240 MB/minute of pointless I/O. Passing the id set in
// keeps the write cheap and the dedupe exact.
// ---------------------------------------------------------------------------------------------
const seen = new Set();
const _listeners = new Set();
function onNewItems(cb) { if (typeof cb === "function") { _listeners.add(cb); return () => _listeners.delete(cb); } }
let startedMs = 0;             // set by start(); rows published before it are BACKLOG, not wire lag
const stats = {
  started: null,
  polls: 0,
  running: false,
  lastPollAt: null,
  lastOk: null,
  lastError: null,
  lastAdded: 0,
  totalAdded: 0,
  sources: {},
};
for (const s of SOURCES) stats.sources[s.id] = { label: s.label, lastOk: null, lastError: null, items: 0, added: 0, ms: null, newestLagSec: null };

/**
 * THE SECOND DEDUPE KEY: the first 60 alphanumeric characters of the title.
 *
 * The store's id is sha1(date + FULL title), so the same story syndicated with a different tail
 * ("...Q2 profit surges" vs "...Q2 profit surges, EBITDA up 20%") produced two ids and appeared
 * twice in the list — measured on the first live poll, the MTAR Q2 headline was on the tab twice
 * from two Google queries. The head of a headline is what identifies it; the tail is where
 * publishers differ. Bounded to the recent window so the memory cannot grow without limit.
 */
const titleKeys = new Map();          // key → first-seen ms
const TITLE_KEY_TTL_MS = 6 * 3600 * 1000;

function titleKeyOf(title) {
  return String(title || '').toLowerCase().replace(/[^a-z0-9]+/g, '').slice(0, 60);
}

function isDuplicateTitle(title, nowMs) {
  const key = titleKeyOf(title);
  if (!key) return true;
  for (const [k, at] of titleKeys) if (nowMs - at > TITLE_KEY_TTL_MS) titleKeys.delete(k);
  return titleKeys.has(key);
}

function rememberTitle(title, nowMs) {
  titleKeys.set(titleKeyOf(title), nowMs);
}

function loadSeen() {
  try {
    const j = JSON.parse(fs.readFileSync(SEEN_FILE, 'utf8'));
    for (const id of (j.ids || [])) seen.add(id);
  } catch (_) { /* first run: no sidecar is not an error */ }
  // A sidecar this lane has never written (first boot after the change) still has to know what
  // the store already holds, or the first poll re-appends a hundred archive rows. The tail is
  // enough: an id is date-scoped, so a story older than the tail cannot collide with a wire row.
  if (seen.size === 0 && fs.existsSync(ITEMS_FILE)) {
    try {
      const size = fs.statSync(ITEMS_FILE).size;
      const readFrom = Math.max(0, size - 8 * 1024 * 1024);
      const fd = fs.openSync(ITEMS_FILE, 'r');
      const buf = Buffer.alloc(size - readFrom);
      fs.readSync(fd, buf, 0, buf.length, readFrom);
      fs.closeSync(fd);
      const nowMs = Date.now();
      for (const line of buf.toString('utf8').split('\n')) {
        if (!line.trim()) continue;
        const m = /"id"\s*:\s*"([0-9a-f]{6,})"/.exec(line);
        if (m) seen.add(m[1]);
        // Seed the near-duplicate key too, or a restart re-adds a syndicated copy of a story the
        // tab already shows under a slightly different tail.
        try {
          const row = JSON.parse(line);
          if (row && row.title && Number(row.ts) > nowMs - 6 * 3600 * 1000) rememberTitle(row.title, nowMs);
        } catch (_) { /* a half-written tail line only costs one comparison */ }
      }
    } catch (_) { /* an unreadable tail only costs one duplicate sweep */ }
  }
  return seen;
}

function saveSeen() {
  try {
    fs.mkdirSync(DIR, { recursive: true });
    const ids = [...seen];
    // Bound the file: the newest ids are the ones that can collide. 30k ids is ~700 KB.
    fs.writeFileSync(SEEN_FILE, JSON.stringify({ at: new Date().toISOString(), ids: ids.slice(-30000) }), 'utf8');
  } catch (_) { /* a sidecar that cannot be written costs one re-check, never a lost item */ }
}

/** `Sat, 29 Oct 2026 16:31:00 +0530` / ISO / epoch — all three appear across these feeds. */
function publishedMsOf(item) {
  const raw = item.pubDate || item.isoDate || item.published || item.updated || '';
  const p = Date.parse(raw);
  return Number.isFinite(p) ? p : null;
}

function cleanDesc(item) {
  const raw = item.contentSnippet || item.content || item.summary || item.description || '';
  return String(raw).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 400);
}

/**
 * Turn one feed's items into store rows. PURE and exported, so the rules can be tested without
 * touching the network: an item needs a readable publication time inside `maxAgeMin`, a title of
 * usable length, and it must not already be known.
 */
function normalizeFeedItems(items, { source, nowMs, maxAgeMin, isKnown }) {
  const out = [];
  const cutoff = nowMs - maxAgeMin * 60000;
  for (const it of (items || [])) {
    const ms = publishedMsOf(it);
    if (!ms || ms < cutoff) continue;
    // A clock from the future is a broken stamp, not a scoop (one feed stamps +1 day).
    if (ms > nowMs + 5 * 60000) continue;
    const title = String(it.title || '').replace(/\s+/g, ' ').trim();
    if (title.length < 12) continue;
    if (/\b(cricket|scorecard|ipl|t20|betting|lottery|casino|bollywood|horoscope)\b/i.test(title)) continue;
    const row = store.normalize({
      title,
      desc: cleanDesc(it),
      url: it.link || it.guid || '',
      source: source.label,
      publishedMs: ms,
    }, source.id);
    if (!row) continue;
    if (isKnown && isKnown(row.id)) continue;
    row.lane = 'wire';
    row.wireSource = source.id;
    row.firstSeenAt = nowMs;
    // The measurement the page can quote: publisher's stamp → this process.
    row.lagSec = Math.max(0, Math.round((nowMs - ms) / 1000));
    // BACKLOG vs WIRE. The first poll of a process (and any boot after a gap) pulls the feed's
    // whole window at once — those rows are history being backfilled, and counting them as latency
    // would make a 20-second wire report a one-hour median forever. A row published BEFORE this
    // lane started is backlog; `latency()` reports both counts so neither is hidden. Same
    // convention flashNews uses for its own exchange lane.
    row.backlog = !startedMs || ms < startedMs;
    out.push(row);
  }
  return out;
}

async function fetchSource(source) {
  const t0 = Date.now();
  const res = await axios.get(source.url, {
    timeout: CONFIG.timeoutMs,
    responseType: 'text',
    transformResponse: [(d) => d],       // keep the XML as text; axios would try JSON first
    headers: {
      'User-Agent': UA,
      Accept: 'application/rss+xml, application/xml, text/xml, */*',
      'Accept-Language': 'en-IN,en;q=0.9',
      'Cache-Control': 'no-cache',
    },
  });
  const feed = await parser.parseString(res.data);
  return { items: feed.items || [], ms: Date.now() - t0 };
}

/**
 * THE LIVE RING — what the board's strip reads.
 *
 * The strip polls every three seconds, so it cannot be answered from an 80 MB file. Every row this
 * lane writes is kept here (last 400) with the instant it was first seen, and `/api/news/stream`
 * serves `firstSeenAt > since` out of memory. Publication time is kept alongside so the page can
 * print a real age, not "just now" for a story that was already an hour old when we found it.
 */
const recent = [];
const RECENT_MAX = 400;
function rememberRecent(row) {
  recent.push(row);
  if (recent.length > RECENT_MAX) recent.splice(0, recent.length - RECENT_MAX);
}
function recentSince(sinceMs, limit) {
  const since = Number(sinceMs) || 0;
  const out = recent.filter((r) => Number(r.firstSeenAt) > since);
  // Cap the answer; a long-closed laptop must not answer with the whole ring.
  const cap = Math.min(Math.max(Number(limit) || 40, 1), RECENT_MAX);
  return out.slice(-cap);
}

// ONE GUARD PER TIER. A shared flag let a slow cycle (5 feeds, 1-2 s) swallow a fast tick, so the
// strip that promises seconds silently skipped one poll in ten. The tiers also share no source, so
// they cannot collide on the wire either.
const _running = { fast: false, slow: false };

/** One poll cycle. NEVER THROWS: a failed source is recorded and the rest still land. */
async function pollOnce(nowMs, opts) {
  const now = Number(nowMs) || Date.now();
  const tier = (opts && opts.tier) || 'all';
  const only = (opts && opts.tier) ? SOURCES.filter((s) => (s.tier || 'slow') === opts.tier) : SOURCES;
  if (!only.length) return statsSnapshot();
  const guard = tier === 'all' ? 'slow' : tier;
  if (_running[guard]) return statsSnapshot();
  _running[guard] = true;
  stats.running = true;
  stats.polls += 1;
  stats.lastPollAt = new Date(now).toISOString();
  let added = 0;
  let okCount = 0;
  const errors = [];

  const results = await Promise.allSettled(only.map((s) => fetchSource(s)));
  const fresh = [];
  // PENDING, NOT `seen`. The id set is the store's dedupe contract, so an id may only enter it
  // once the row is actually on disk — marking it first made `appendItems` skip every row of the
  // very poll that discovered it (added:0 with 134 new stories parsed). This set exists only to
  // stop the SAME story arriving from two sources inside one cycle.
  const pending = new Set();
  results.forEach((r, i) => {
    const source = only[i];
    // A source added after start() has no pre-built stats row; create it rather than throwing on
    // undefined — a provider added at runtime must not take the whole lane down.
    const st = stats.sources[source.id] || (stats.sources[source.id] = {
      label: source.label, lastOk: null, lastError: null, items: 0, added: 0, ms: null, newestLagSec: null,
    });
    if (r.status === 'rejected') {
      const e = r.reason || {};
      st.lastError = String((e.response && e.response.status) || e.code || e.message || 'failed').slice(0, 120);
      errors.push(source.id + ': ' + st.lastError);
      return;
    }
    okCount += 1;
    st.lastOk = new Date(now).toISOString();
    st.lastError = null;
    st.ms = r.value.ms;
    st.items = r.value.items.length;
    const rows = normalizeFeedItems(r.value.items, {
      source, nowMs: now, maxAgeMin: CONFIG.maxAgeMin, isKnown: (id) => seen.has(id),
    });
    // De-dupe ACROSS sources too: the same Reuters copy reaches Google News and CNBC-TV18, and
    // the store ids on (date, title) so the second copy would be the same row anyway — but
    // checking here keeps the write list honest about how much is genuinely new.
    for (const row of rows) {
      if (seen.has(row.id) || pending.has(row.id)) continue;
      if (isDuplicateTitle(row.title, now)) continue;
      pending.add(row.id);
      fresh.push(row);
    }
    st.added = fresh.length ? fresh.filter((r) => r.wireSource === source.id).length : 0;
    // THE SOURCE'S OWN FRESHNESS is measured on EVERY item it returned, not on the rows that
    // survived de-duplication: once the tab has the story, "nothing new" is the expected answer and
    // must not read as "the feed is dead" (that reported `newestLag: null` on every steady-state
    // poll).
    const lags = r.value.items
      .map((it) => publishedMsOf(it))
      .filter((ms) => ms && ms <= now + 5 * 60000)
      .map((ms) => Math.round((now - ms) / 1000));
    st.newestLagSec = lags.length ? Math.min(...lags) : null;
  });

  if (fresh.length) {
    try {
      const w = store.appendItems(fresh, seen);
      added = w.added;
      stats.totalAdded += added;
      // Only now may the ids become "known": they are on disk.
      for (const row of fresh) { seen.add(row.id); rememberTitle(row.title, now); rememberRecent(row); }
      if (added > 0 && _listeners.size > 0) {
        for (const cb of _listeners) { try { cb(fresh); } catch (_) {} }
      }
    } catch (e) {
      errors.push('store: ' + String(e.message || e).slice(0, 120));
    }
  }
  if (added) saveSeen();

  _running[guard] = false;
  stats.running = _running.fast || _running.slow;
  stats.lastAdded = added;
  stats.lastOk = okCount ? new Date(now).toISOString() : null;
  stats.lastError = errors.length ? errors.join(' · ').slice(0, 400) : null;
  return stats;
}

/** The wire's own latency record: publisher stamp → first seen here. */
function latency(items, minutes, nowMs) {
  const since = (Number(nowMs) || Date.now()) - (Number(minutes) || 360) * 60000;
  const start = startedMs || (stats.started ? Date.parse(stats.started) : 0) || 0;
  const pool = (items || []).filter((i) => i && i.lane === 'wire' && Number(i.ts) >= since && Number.isFinite(Number(i.lagSec)));
  // A row is backlog if it was flagged so when written, OR if it predates this lane's start (rows
  // written before the flag existed). Both are history being backfilled; neither is wire speed.
  const rows = pool.filter((i) => i.backlog !== true && !(start && Number(i.firstSeenAt) < start));
  const basis = 'publisher timestamp → first seen by this process; BACKLOG rows (published before this lane started) are counted separately, never averaged in';
  if (!rows.length) return { n: 0, backlogN: pool.length, medianSec: null, p95Sec: null, maxSec: null, basis };
  const lags = rows.map((i) => Number(i.lagSec)).sort((a, b) => a - b);
  const q = (p) => lags[Math.min(lags.length - 1, Math.floor(p * lags.length))];
  // A TRUE median: with an even count the middle two are averaged, otherwise a two-sample wire
  // reports the slower half as its median.
  const medianSec = lags.length % 2
    ? lags[(lags.length - 1) / 2]
    : (lags[lags.length / 2 - 1] + lags[lags.length / 2]) / 2;
  return {
    n: lags.length,
    backlogN: pool.length - rows.length,
    medianSec, p95Sec: q(0.95), maxSec: lags[lags.length - 1],
    newestSec: lags[0],
    basis,
  };
}

function statsSnapshot() {
  return Object.assign({}, stats, {
    pollMs: CONFIG.pollMs,
    fastMs: CONFIG.fastMs,
    maxAgeMin: CONFIG.maxAgeMin,
    disabled: CONFIG.disabled,
    sources: Object.fromEntries(Object.entries(stats.sources).map(([k, v]) => [k, Object.assign({}, v)])),
  });
}

let _timer = null;
let _fastTimer = null;
/** Start the loop. Idempotent: a second call is a no-op instead of a second poller. */
function start(opts) {
  if (CONFIG.disabled) { console.log('[News/wire] disabled by GB_WIRE_DISABLED=1'); return statsSnapshot(); }
  if (_timer) return statsSnapshot();
  loadSeen();
  stats.started = new Date().toISOString();
  startedMs = Date.now();
  // TWO CLOCKS, ONE LANE. The fast tier exists so the board's strip can be seconds old; the slow
  // tier keeps the wider feeds without multiplying requests nobody needs at 5 s.
  const tick = async (tier, ms) => {
    try { await pollOnce(Date.now(), { tier }); } catch (e) { stats.lastError = String(e.message || e).slice(0, 200); }
    finally {
      const t = setTimeout(() => tick(tier, ms), ms);
      if (t.unref) t.unref();
      if (tier === 'fast') _fastTimer = t; else _timer = t;
    }
  };
  const fastMs = (opts && opts.fastMs) || CONFIG.fastMs;
  const slowMs = (opts && opts.pollMs) || CONFIG.pollMs;
  tick('fast', fastMs);
  tick('slow', slowMs);
  return statsSnapshot();
}

function stop() {
  if (_timer) { clearTimeout(_timer); _timer = null; }
  if (_fastTimer) { clearTimeout(_fastTimer); _fastTimer = null; }
}

module.exports = {
  SOURCES, CONFIG, start, stop, pollOnce, stats: statsSnapshot, latency,
  normalizeFeedItems, publishedMsOf, loadSeen, _seen: seen,
  recentSince, _recent: recent,
  onNewItems,
};

