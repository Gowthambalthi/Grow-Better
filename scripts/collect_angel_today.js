/**
 * scripts/collect_angel_today.js
 *
 * Connects to Angel One SmartAPI, fetches live EOD/real-time session quotes
 * for all liquid universe stocks for today (05-11-2026), and saves them to data/
 */

const fs = require('fs');
const path = require('path');
const { login } = require('../angelone/auth');
const { getQuote } = require('../angelone/marketQuote');

const UNIVERSE_PATH = path.join(__dirname, '../data/universe_filtered.json');
const MASTER_PATH = path.join(__dirname, '../.freebuff/angel_master.json');
const OUTPUT_PATH = path.join(__dirname, '../data/today_angel_quotes_2026-11-05.json');

async function main() {
  console.log('=' .repeat(80));
  console.log(' ANGEL ONE LIVE MARKET DATA COLLECTOR: SESSION 05-11-2026');
  console.log('='.repeat(80));

  if (!fs.existsSync(UNIVERSE_PATH) || !fs.existsSync(MASTER_PATH)) {
    console.error('Missing universe or master file!');
    process.exit(1);
  }

  const universe = JSON.parse(fs.readFileSync(UNIVERSE_PATH, 'utf8')).stocks;
  const master = JSON.parse(fs.readFileSync(MASTER_PATH, 'utf8'));

  const tokenMap = new Map();
  for (const m of master) {
    if (m.exch_seg === 'NSE') {
      const base = m.symbol.replace('-EQ', '');
      tokenMap.set(base, { token: m.token, tradingSymbol: m.symbol });
    }
  }

  const targets = [];
  for (const s of universe) {
    const meta = tokenMap.get(s.symbol);
    if (meta) {
      targets.push({ symbol: s.symbol, token: meta.token, tradingSymbol: meta.tradingSymbol });
    }
  }

  console.log(`Universe symbols to fetch: ${targets.length}`);

  console.log('Authenticating with Angel One...');
  const { session } = await login();
  console.log(`Authenticated successfully! Client: ${session.clientCode}`);

  const BATCH_SIZE = 50;
  const allQuotes = [];
  const t0 = Date.now();

  for (let i = 0; i < targets.length; i += BATCH_SIZE) {
    const batch = targets.slice(i, i + BATCH_SIZE);
    const tokens = batch.map(b => b.token);
    const batchNum = Math.floor(i / BATCH_SIZE) + 1;
    const totalBatches = Math.ceil(targets.length / BATCH_SIZE);

    try {
      const quotes = await getQuote(session, { NSE: tokens }, 'FULL');
      for (const q of quotes) {
        const matchingTarget = batch.find(b => b.token === q.symbolToken);
        if (matchingTarget) {
          allQuotes.push({
            symbol: matchingTarget.symbol,
            tradingSymbol: q.tradingSymbol,
            token: q.symbolToken,
            open: q.open,
            high: q.high,
            low: q.low,
            close: q.close, // previous close
            ltp: q.ltp,     // today's last price / close
            volume: q.tradeVolume,
            percentChange: q.percentChange,
            feedTime: q.exchFeedTime
          });
        }
      }
      process.stdout.write(`\rFetched batch ${batchNum}/${totalBatches} (${allQuotes.length} quotes)...`);
    } catch (err) {
      console.error(`\nError fetching batch ${batchNum}:`, err.message);
    }

    if (i + BATCH_SIZE < targets.length) {
      await new Promise(r => setTimeout(r, 1100)); // Respect Angel rate limits
    }
  }

  console.log(`\n\nFetched total ${allQuotes.length} quotes in ${((Date.now() - t0)/1000).toFixed(1)}s`);

  fs.writeFileSync(OUTPUT_PATH, JSON.stringify({
    date: '2026-11-05',
    timestamp: new Date().toISOString(),
    count: allQuotes.length,
    quotes: allQuotes
  }, null, 2));

  console.log(`Saved live quotes to ${OUTPUT_PATH}`);
}

main().catch(err => {
  console.error('Fatal collector error:', err);
  process.exit(1);
});
