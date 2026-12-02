const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/index-BoKXV38K.js', 'utf8');

let idx = content.indexOf('o(c.flags||{})');
console.log(content.slice(Math.max(0, idx - 200), Math.min(content.length, idx + 400)));
