const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/format-D19knQXF.js', 'utf8');

let idx = content.indexOf('const v=[');
console.log(content.slice(idx, idx + 1500));
