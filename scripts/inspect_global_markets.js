const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/format-D19knQXF.js', 'utf8');

let idx = content.indexOf('/global-markets');
console.log(content.slice(Math.max(0, idx - 200), Math.min(content.length, idx + 500)));
