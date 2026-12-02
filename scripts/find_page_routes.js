const fs = require('fs');
const content = fs.readFileSync('Server.js', 'utf8');
const lines = content.split('\n');
lines.forEach((line, idx) => {
  if (/app\.get\([^\)]*(dashboard|market-pulse|sector-map|scanner|order-flow)/.test(line)) {
    console.log(`Line ${idx+1}: ${line}`);
  }
});
