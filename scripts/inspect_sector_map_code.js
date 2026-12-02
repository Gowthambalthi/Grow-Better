const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'utf8');

function findAround(keyword) {
  let idx = content.indexOf(keyword);
  if (idx !== -1) {
    console.log('===', keyword, '===');
    console.log(content.slice(Math.max(0, idx - 100), Math.min(content.length, idx + 600)));
  }
}

findAround('/sector-map/overview');
findAround('/sector-map/today');
