const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'utf8');

let idx = 0;
while ((idx = content.indexOf('.symbol', idx)) !== -1) {
  console.log(content.slice(Math.max(0, idx - 40), Math.min(content.length, idx + 100)));
  idx += 10;
}
