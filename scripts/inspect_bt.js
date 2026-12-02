const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/SectorMap-CQXmqoDs.js', 'utf8');

let idx = content.indexOf('function bt(');
if (idx === -1) idx = content.indexOf('const bt=');
if (idx !== -1) {
  console.log('=== bt ===');
  console.log(content.slice(idx, idx + 500));
}
