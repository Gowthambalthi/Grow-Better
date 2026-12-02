const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/index-BoKXV38K.js', 'utf8');
let idx = 0;
while ((idx = content.indexOf('baseURL', idx)) !== -1) {
  console.log('--- FOUND baseURL at', idx, '---');
  console.log(content.slice(Math.max(0, idx - 120), Math.min(content.length, idx + 150)));
  idx += 7;
}
