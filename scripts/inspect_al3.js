const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/Dashboard-C6sAq_Vs.js', 'utf8');

let p = content.indexOf('Al({enabled:');
if (p !== -1) {
  // let's look at preceding 500 characters
  console.log(content.slice(Math.max(0, p - 300), p + 50));
}
