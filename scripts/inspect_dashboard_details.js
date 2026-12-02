const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

function findSnippet(keyword) {
  let idx = 0;
  console.log('=== SEARCH FOR:', keyword, '===');
  while ((idx = content.indexOf(keyword, idx)) !== -1) {
    console.log(content.slice(Math.max(0, idx - 150), Math.min(content.length, idx + 250)));
    console.log('------------------------');
    idx += keyword.length + 5;
  }
}

findSnippet('missions');
findSnippet('/market/indices');
findSnippet('/desks');
