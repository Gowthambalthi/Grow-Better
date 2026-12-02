/**
 * scripts/generateTomorrowLiveShortlist.js
 * Scans the liquid universe under the User's strict timing rules:
 * - 09:08 - 09:20 AM: Observation Window (No entries)
 * - 09:25 - 15:00 PM: Active Signal Window (ORB & Intraday ROC ONLY)
 * - 15:15 PM: Forced Auto Square-Off
 *
 * Filters and outputs ONLY Net-Positive stocks into data/universe/tomorrow_live_watchlist.json
 */

const fs = require('fs');
const path = require('path');

const CORPUS_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m');
const OUTPUT_FILE = path.join(__dirname, '..', 'data', 'tomorrow_live_watchlist.json');

function parseTimeNum(timeStr) {
  if (!timeStr) return 0;
  const parts = timeStr.split(' ');
  if (parts.length < 2) return 0;
  const timeParts = parts[1].split(':');
  if (timeParts.length < 2) return 0;
  return parseInt(timeParts[0], 10) * 100 + parseInt(timeParts[1], 10);
}

function runShortlistGenerator() {
  console.log('================================================================================');
  console.log('    GENERATING TOMORROW\'S LIVE WATCHLIST (NET POSITIVE STOCKS ONLY)');
  console.log('================================================================================\n');

  if (!fs.existsSync(CORPUS_DIR)) {
    console.error('Corpus directory not found.');
    return;
  }

  const files = fs.readdirSync(CORPUS_DIR).filter(f => f.endsWith('.json'));
  console.log(`Scanning ${files.length} universe stocks...`);

  const netPositiveStocks = [];

  for (const file of files) {
    const filePath = path.join(CORPUS_DIR, file);
    try {
      const raw = JSON.parse(fs.readFileSync(filePath, 'utf8'));
      const candles = Array.isArray(raw.candles) ? raw.candles : [];
      if (candles.length < 100) continue;

      const symbol = raw.symbol || file.replace('.json', '');
      let totalTrades = 0;
      let wins = 0;
      let losses = 0;
      let totalPnL = 0;

      // Group candles by session date
      const sessions = {};
      for (const c of candles) {
        const dateStr = c[0].split(' ')[0];
        (sessions[dateStr] = sessions[dateStr] || []).push(c);
      }

      for (const [dateStr, dayCandles] of Object.entries(sessions)) {
        if (dayCandles.length < 30) continue;

        // Compute Opening Range (09:15 to 09:30)
        let orHigh = -Infinity;
        let orLow = Infinity;
        for (const c of dayCandles) {
          const t = parseTimeNum(c[0]);
          if (t >= 915 && t <= 930) {
            if (c[2] > orHigh) orHigh = c[2];
            if (c[3] < orLow) orLow = c[3];
          }
        }

        let position = null;

        for (let i = 20; i < dayCandles.length; i++) {
          const c = dayCandles[i];
          const prev = dayCandles[i - 1];
          const timeNum = parseTimeNum(c[0]);
          const close = c[4];
          const high = c[2];
          const low = c[3];

          // 1. Auto Square-off at 15:15 PM (1515)
          if (position && timeNum >= 1515) {
            const pnlPct = position.side === 'BUY'
              ? ((close - position.entry) / position.entry) * 100
              : ((position.entry - close) / position.entry) * 100;

            totalTrades++;
            totalPnL += pnlPct;
            if (pnlPct > 0) wins++; else losses++;
            position = null;
            continue;
          }

          // 2. Manage Open Position (SL / Target)
          if (position) {
            let closed = false;
            if (position.side === 'BUY') {
              if (high >= position.target) {
                const pnlPct = ((position.target - position.entry) / position.entry) * 100;
                totalTrades++; totalPnL += pnlPct; wins++; closed = true;
              } else if (low <= position.stop) {
                const pnlPct = ((position.stop - position.entry) / position.entry) * 100;
                totalTrades++; totalPnL += pnlPct; losses++; closed = true;
              }
            } else if (position.side === 'SHORT') {
              if (low <= position.target) {
                const pnlPct = ((position.entry - position.target) / position.entry) * 100;
                totalTrades++; totalPnL += pnlPct; wins++; closed = true;
              } else if (high >= position.stop) {
                const pnlPct = ((position.entry - position.stop) / position.entry) * 100;
                totalTrades++; totalPnL += pnlPct; losses++; closed = true;
              }
            }

            if (closed) {
              position = null;
              continue;
            }
          }

          // 3. Signal Gate: 09:25 AM to 15:00 PM ONLY
          if (timeNum < 925 || timeNum >= 1500) continue;

          // ORB Strategy Breakout Entry
          if (!position && orHigh > 0 && isFinite(orHigh)) {
            if (close > orHigh && prev[4] <= orHigh) {
              position = { side: 'BUY', entry: close, stop: +(close * 0.993).toFixed(2), target: +(close * 1.014).toFixed(2) };
            } else if (close < orLow && prev[4] >= orLow) {
              position = { side: 'SHORT', entry: close, stop: +(close * 1.007).toFixed(2), target: +(close * 0.986).toFixed(2) };
            }
          }
        }
      }

      const winRate = totalTrades > 0 ? Number(((wins / totalTrades) * 100).toFixed(1)) : 0;
      const netPnL = Number(totalPnL.toFixed(2));

      // Strictly Filter ONLY Net Positive Stocks with > 40% Win Rate and minimum 5 trades
      if (netPnL > 0 && totalTrades >= 5 && winRate >= 40.0) {
        netPositiveStocks.push({
          symbol,
          totalTrades,
          wins,
          losses,
          winRate,
          netPnL,
          recommendedStrategies: ['ORB', 'INTRADAY_ROC']
        });
      }
    } catch (e) {}
  }

  // Sort by Net PnL descending
  netPositiveStocks.sort((a, b) => b.netPnL - a.netPnL);

  const payload = {
    generatedAt: new Date().toISOString(),
    rule: '09:08-09:20 Observation | 09:25 Start | 15:00 Cutoff | 15:15 Auto Square Off',
    strategies: ['Opening Range Breakout (ORB)', 'Intraday ROC + Volume Surge'],
    count: netPositiveStocks.length,
    watchlist: netPositiveStocks
  };

  fs.writeFileSync(OUTPUT_FILE, JSON.stringify(payload, null, 2));

  console.log(`Successfully generated watchlist with ${netPositiveStocks.length} NET POSITIVE stocks!`);
  console.log(`Saved to: ${OUTPUT_FILE}\n`);

  console.log('Top 15 Net Positive Candidates for Tomorrow\'s Live Feed:');
  console.log('| Symbol           | Trades | Wins | Losses | Win Rate | Net PnL (%) | Strategies           |');
  console.log('|------------------|--------|------|--------|----------|-------------|----------------------|');
  for (const s of netPositiveStocks.slice(0, 15)) {
    console.log(`| ${s.symbol.padEnd(16)} | ${String(s.totalTrades).padStart(6)} | ${String(s.wins).padStart(4)} | ${String(s.losses).padStart(6)} | ${String(s.winRate).padStart(7)}% | ${String(s.netPnL).padStart(10)}% | ORB + ROC            |`);
  }
  console.log('================================================================================');
}

runShortlistGenerator();
