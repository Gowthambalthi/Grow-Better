const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'utf8');

let idx = 0;
while ((idx = content.indexOf('overview:', idx)) !== -1) {
  console.log(content.slice(Math.max(0, idx - 50), Math.min(content.length, idx + 200)));
  idx += 10;
}
