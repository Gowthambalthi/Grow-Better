const fs = require('fs');
const content = fs.readFileSync('data/volumelens_dump/assets/index-BoKXV38K.js', 'utf8');

const regex = /path:\s*["']([^"']+)["']/g;
const paths = new Set();
let match;
while ((match = regex.exec(content)) !== null) {
  paths.add(match[1]);
}
console.log('React Router paths in index:', Array.from(paths));
