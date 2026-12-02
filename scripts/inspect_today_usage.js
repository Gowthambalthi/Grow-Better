const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'utf8');

let idx = 0;
while ((idx = content.indexOf('today', idx)) !== -1) {
  const snippet = content.slice(Math.max(0, idx - 30), Math.min(content.length, idx + 80));
  if (snippet.includes('today') && !snippet.includes('breakout-feed')) {
    console.log(snippet);
  }
  idx += 20;
}
