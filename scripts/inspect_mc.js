const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('function Mc');
if (idx !== -1) {
  console.log('=== Mc ===');
  console.log(content.slice(idx, idx + 800));
}
