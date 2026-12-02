const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('oe=S=>');
if (idx !== -1) {
  console.log('=== BEFORE oe ===');
  console.log(content.slice(Math.max(0, idx - 1000), idx + 100));
}
