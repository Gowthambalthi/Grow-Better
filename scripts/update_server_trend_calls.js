const fs = require('fs');

let code = fs.readFileSync('Server.js', 'utf8');
const isCrlf = code.includes('\r\n');
if (isCrlf) code = code.replace(/\r\n/g, '\n');

const target = `        const supportCalls = bounces.map(formatSupportCall);
        board.supportBounces = supportCalls;
        board.activeCalls = supportCalls.length > 0 ? supportCalls : currentCalls;
        board.swingCallsTomorrow = rawCalls;`;

const rep = `        const supportCalls = bounces.map(formatSupportCall);
        board.supportBounces = supportCalls;

        // Load Institutional Trend Follow Calls
        function formatTrendCall(tf) {
          return {
            id: \`TREND-\${tf.symbol}\`,
            symbol: tf.symbol,
            action: 'BUY / RIDE TREND',
            setup: 'TREND_FOLLOW',
            patternName: 'Institutional Trend Follow (Stage 2)',
            stage: tf.status === 'TRIGGERED' ? 'Trend Base Breakout' : 'Coiling in High-Tight Base',
            status: 'TREND_FOLLOW',
            entryPrice: tf.ltp,
            pivot: tf.baseHigh,
            baseLow: tf.baseLow,
            stopLoss: tf.stopLoss,
            target1: tf.target1,
            target2: tf.target2,
            riskPct: tf.riskPct || 3.5,
            ltp: tf.ltp,
            volumeSurge: tf.volumeSurge || 1.5,
            dayChange: tf.dayChange || 0,
            distTo52w: tf.distTo52wPct,
            perf3m: tf.perf3m,
            upDnVolRatio: tf.upDnVolRatio,
            adxPdiMdi: tf.adxPdiMdi,
            timeframe: 'Daily / Multi-Week Trend',
            conviction: 'HIGH CONVICTION TREND LEADER',
            catalyst: \`Stage 2 Leader [-\${tf.distTo52wPct}% 52wH] [3M +\${tf.perf3m}%] [Vol \${tf.volumeSurge}x]\`,
            scannedAt: rawCalls.generatedAt || new Date().toISOString(),
            sessionDate: rawCalls.sessionDate || new Date().toISOString().slice(0, 10)
          };
        }

        let rawTrends = [];
        try {
          if (fs.existsSync('data/live_trend_follow_calls.json')) {
            rawTrends = JSON.parse(fs.readFileSync('data/live_trend_follow_calls.json', 'utf8'));
          }
        } catch (_) {}
        const trendCalls = (rawTrends || []).map(formatTrendCall);
        board.trendFollowCalls = trendCalls;

        // Prioritize Trend Follow calls when available
        board.activeCalls = trendCalls.length > 0 ? trendCalls : (supportCalls.length > 0 ? supportCalls : currentCalls);
        board.swingCallsTomorrow = rawCalls;`;

if (!code.includes(target)) {
  console.error('Target not found in Server.js');
  process.exit(1);
}

code = code.replace(target, rep);
if (isCrlf) code = code.replace(/\n/g, '\r\n');
fs.writeFileSync('Server.js', code, 'utf8');
console.log('Successfully updated Server.js with Trend Follow integration!');
