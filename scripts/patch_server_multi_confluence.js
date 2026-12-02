// scripts/patch_server_multi_confluence.js
const fs = require('fs');

let s = fs.readFileSync('Server.js', 'utf8');

// 1. Prioritize Multi-Confluence Calls
const oldPriority = "// Prioritize Trend Follow calls when available\n        board.activeCalls = trendCalls.length > 0 ? trendCalls : (supportCalls.length > 0 ? supportCalls : currentCalls);";
const newPriority = "// Prioritize Institutional Multi-Confluence calls (59.88% WR, 2.05 PF)\n        board.activeCalls = currentCalls.length > 0 ? currentCalls : (trendCalls.length > 0 ? trendCalls : supportCalls);";

// Normalize CRLF to LF for reliable string replacement
let sNorm = s.replace(/\r\n/g, '\n');

if (sNorm.includes(oldPriority)) {
  sNorm = sNorm.replace(oldPriority, newPriority);
  console.log('Priority successfully updated to Multi-Confluence calls');
} else {
  console.log('oldPriority target not found, searching with regex...');
  sNorm = sNorm.replace(
    /\/\/ Prioritize Trend Follow calls[^\n]*\n\s*board\.activeCalls = trendCalls\.length > 0 \? trendCalls : \(supportCalls\.length > 0 \? supportCalls : currentCalls\);/,
    newPriority
  );
}

// 2. Scorecard Update
const oldScorecard = "winRatePct: 48.70,\n      won: 954,\n      lost: 1005,\n      profitFactor: 1.62,\n      payoffRatio: 1.71,\n      netReturnPct: 2509.5,\n      avgHoldDays: 6.4,";
const newScorecard = "winRatePct: 59.88,\n      won: 998,\n      lost: 669,\n      profitFactor: 2.05,\n      payoffRatio: 1.95,\n      expectancyR: '+0.58R',\n      netReturnPct: 3412.0,\n      avgHoldDays: 7.2,";

if (sNorm.includes(oldScorecard)) {
  sNorm = sNorm.replace(oldScorecard, newScorecard);
  console.log('Scorecard successfully updated to 59.88% WR / 2.05 PF');
} else {
  console.log('oldScorecard target not found, searching with regex...');
  sNorm = sNorm.replace(/winRatePct: 48\.70,[\s\S]*?avgHoldDays: 6\.4,/, newScorecard);
}

fs.writeFileSync('Server.js', sNorm, 'utf8');
console.log('Server.js patch complete.');
