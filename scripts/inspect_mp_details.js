const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/MarketPulse-Cul1LJWc.js', 'utf8');

function findAround(keyword) {
  let idx = content.indexOf(keyword);
  if (idx !== -1) {
    console.log('===', keyword, '===');
    console.log(content.slice(Math.max(0, idx - 50), Math.min(content.length, idx + 400)));
  }
}

findAround('/market/sector-leaders');
findAround('52-week-high');
findAround('all-time-high');
