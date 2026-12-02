const fs = require('fs');
const path = require('path');

const serverPath = path.join(__dirname, '../Server.js');
let s = fs.readFileSync(serverPath, 'utf8');

const target = "board.supportBounces = bounces;";
const replacement = `const formatSupportCall = (sb) => ({
          id: \`SUPPORT-\${sb.symbol}\`,
          symbol: sb.symbol,
          action: 'BUY / ACCUMULATE',
          setup: 'SUPPORT_BOUNCE',
          patternName: sb.supportType || sb.patternName || 'Polarity Retest Support',
          stage: 'Support Re-accumulation Held',
          status: 'SUPPORT_BOUNCE',
          entryPrice: sb.ltp,
          pivot: sb.supportPrice,
          supportFloor: sb.supportPrice,
          stopLoss: sb.stopLoss,
          target1: sb.target1,
          target2: sb.target2,
          riskPct: sb.riskPct || 4.5,
          ltp: sb.ltp,
          volumeSurge: sb.volumeSurge || 1.5,
          dayChange: sb.dayChange || 0,
          timeframe: 'Daily / 1H Multi-TF',
          conviction: 'HIGH CONVICTION SUPPORT',
          catalyst: \`\${sb.supportType || 'Support Retest'} [Vol: \${sb.volumeSurge || 2.0}x]\`,
          scannedAt: rawCalls.generatedAt || new Date().toISOString(),
          sessionDate: rawCalls.sessionDate || new Date().toISOString().slice(0, 10)
        });
        const supportCalls = bounces.map(formatSupportCall);
        board.supportBounces = supportCalls;
        board.activeCalls = supportCalls.length > 0 ? supportCalls : currentCalls;`;

if (s.includes(target)) {
  s = s.replace(target, replacement);
  fs.writeFileSync(serverPath, s, 'utf8');
  console.log('Successfully updated Server.js with formatted supportBounces');
} else {
  console.log('Target not found in Server.js');
}
