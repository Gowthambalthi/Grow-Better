const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let idx = content.indexOf('function Gt');
if (idx === -1) idx = content.indexOf('const Gt=');
if (idx !== -1) {
  console.log('=== Gt ===');
  console.log(content.slice(idx, idx + 500));
} else {
  // search Gt(
  let p = content.indexOf('Gt(');
  console.log('Gt( around:', content.slice(Math.max(0, p - 100), p + 200));
}
