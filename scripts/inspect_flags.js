const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/index-BoKXV38K.js', 'utf8');

const regex = /N\(["']([a-zA-Z0-9_-]+)["']\)/g;
const flags = new Set();
let match;
while ((match = regex.exec(content)) !== null) {
  flags.add(match[1]);
}
console.log('Feature flags in index:', Array.from(flags));
