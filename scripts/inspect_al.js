const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('function Al');
if (idx === -1) idx = content.indexOf('const Al=');
if (idx !== -1) {
  console.log('=== Al ===');
  console.log(content.slice(idx, idx + 800));
}
