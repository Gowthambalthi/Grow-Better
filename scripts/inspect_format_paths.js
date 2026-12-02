const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/format-D19knQXF.js', 'utf8');

// Find all api endpoints in format-D19knQXF.js
const regex = /["'](\/[^"']+)["']/g;
const paths = new Set();
let match;
while ((match = regex.exec(content)) !== null) {
  if (match[1].startsWith('/') && match[1].length > 1 && !match[1].startsWith('//')) {
    paths.add(match[1]);
  }
}
console.log('Paths in format-D19knQXF.js:', Array.from(paths));
