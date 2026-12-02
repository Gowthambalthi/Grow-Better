const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('Al({');
if (idx !== -1) {
  console.log('=== Al({ ===');
  console.log(content.slice(Math.max(0, idx - 100), idx + 200));
  // find definition of Al
  const funcName = content.slice(idx - 10, idx).match(/[a-zA-Z0-9_$]+/)?.[0];
  console.log('name:', funcName);
}
