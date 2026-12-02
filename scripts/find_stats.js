const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/index-BoKXV38K.js', 'utf8');

let idx = content.indexOf('"/auth/dashboard-stats"');
console.log(content.slice(Math.max(0, idx - 150), Math.min(content.length, idx + 400)));
